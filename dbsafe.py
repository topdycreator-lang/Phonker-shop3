"""Защита базы: копии уходят в Telegram, а если хостинг стёр файл - бот сам восстанавливает последнюю копию."""
import asyncio
import logging
import os
import shutil
import sqlite3
import tempfile
import time
from datetime import datetime, timezone, timedelta
from urllib.request import pathname2url

from aiogram.types import FSInputFile

MSK = timezone(timedelta(hours=3))
BACKUP_PREFIX = "shop_backup_"
REF_LANG = "eo"            # служебный язык: описание на нём обычные пользователи не видят
REF_PREFIX = "dbref1|"
CHECK_EVERY = 2            # detect committed changes quickly
QUICK_GAP = 15             # coalesce bursts; minimum interval between attempts
RETRY_GAP = 30             # do not flood Telegram when unavailable


_SEND_LOCK = asyncio.Lock()  # serialize snapshots and reference updates


def _run(fn, *args):
    return asyncio.get_running_loop().run_in_executor(None, fn, *args)


def _open_ro(path):
    return sqlite3.connect("file:" + pathname2url(os.path.abspath(path)) + "?mode=ro", uri=True)


def counts(path):
    """Счётчики из файла базы или None, если файла или таблиц нет."""
    if not path or not os.path.exists(path):
        return None
    try:
        con = _open_ro(path)
    except Exception:
        return None
    try:
        def one(q):
            return con.execute(q).fetchone()[0]
        return {
            "users": one("SELECT COUNT(*) FROM users"),
            "orders": one("SELECT COUNT(*) FROM orders"),
            "completed": one("SELECT COUNT(*) FROM orders WHERE status = 'completed'"),
            "confirmed": one("SELECT COUNT(*) FROM orders WHERE status = 'confirmed'"),
            "reviews": one("SELECT COUNT(*) FROM reviews"),
            "products": one("SELECT COUNT(*) FROM products"),
            "design_votes": one("SELECT COUNT(*) FROM design_votes") if one("SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name='design_votes'") else 0,
        }
    except Exception:
        return None
    finally:
        con.close()


def is_empty(path):
    c = counts(path)
    return c is None or (c["users"] == 0 and c["orders"] == 0)


def signature(path):
    c = counts(path)
    if not c:
        return None
    return (c["users"], c["orders"], c["completed"], c["confirmed"], c["reviews"], c["products"], c["design_votes"])


def make_copy(src_path, dst_path):
    src = _open_ro(src_path)
    out = sqlite3.connect(dst_path)
    try:
        src.backup(out)
    finally:
        out.close()
        src.close()


def check_backup(path):
    """Файл - целая база магазина? Возвращает счётчики или None."""
    c = counts(path)
    if not c:
        return None
    try:
        con = _open_ro(path)
        try:
            ok = con.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        finally:
            con.close()
    except Exception:
        return None
    return c if ok else None


def adopt_legacy_db(db_path, legacy="shop.db"):
    """База переехала на постоянный диск, а старый shop.db лежит рядом с ботом - переносим его."""
    try:
        if os.path.abspath(db_path) == os.path.abspath(legacy):
            return False
        if os.path.exists(db_path) or not os.path.exists(legacy):
            return False
        os.makedirs(os.path.dirname(os.path.abspath(db_path)), exist_ok=True)
        make_copy(legacy, db_path)
        logging.info("старая база %s перенесена в %s", legacy, db_path)
        return True
    except Exception:
        logging.exception("не получилось перенести старую базу")
        return False


# ---------- ссылка на последнюю копию (хранится в Telegram, переживает стирание файлов) ----------

async def save_ref(bot, chat_id, message_id, file_id):
    ref = f"{REF_PREFIX}{chat_id}|{message_id}|{int(time.time())}|{file_id}"
    try:
        await bot.set_my_description(description=ref, language_code=REF_LANG)
        return True
    except Exception:
        logging.exception("не удалось запомнить ссылку на копию базы в описании бота")
    try:
        await bot.pin_chat_message(chat_id, message_id, disable_notification=True)
        return True
    except Exception:
        logging.exception("не удалось закрепить копию базы")
    return False


def _parse_ref(text):
    if not text or not text.startswith(REF_PREFIX):
        return None
    parts = text[len(REF_PREFIX):].split("|", 3)
    if len(parts) != 4:
        return None
    try:
        return {"chat_id": int(parts[0]), "message_id": int(parts[1]), "ts": int(parts[2]), "file_id": parts[3]}
    except ValueError:
        return None


async def load_refs(bot, admin_ids):
    """Где может лежать ссылка на копию: описание бота и закреплённые сообщения у админов. Новые первыми."""
    refs = []
    try:
        d = await bot.get_my_description(language_code=REF_LANG)
        r = _parse_ref(getattr(d, "description", None))
        if r:
            refs.append(r)
    except Exception:
        logging.exception("не удалось прочитать описание бота")
    for admin_id in admin_ids:
        try:
            chat = await bot.get_chat(admin_id)
            pm = getattr(chat, "pinned_message", None)
            doc = getattr(pm, "document", None) if pm else None
            if doc and (doc.file_name or "").startswith(BACKUP_PREFIX):
                ts = int(pm.date.timestamp()) if getattr(pm, "date", None) else 0
                refs.append({"chat_id": admin_id, "message_id": pm.message_id, "ts": ts, "file_id": doc.file_id})
        except Exception:
            pass
    refs.sort(key=lambda r: r["ts"], reverse=True)
    return refs


SEED_FILE = "seed_shop.db"


def restore_from_seed(db_path, seed=SEED_FILE):
    """Если рядом с ботом лежит seed_shop.db и база пустая - берём данные из него (непустую базу не трогаем)."""
    try:
        if not os.path.exists(seed):
            return None
        c = check_backup(seed)
        if not c or (c["users"] == 0 and c["orders"] == 0):
            return None
        os.makedirs(os.path.dirname(os.path.abspath(db_path)), exist_ok=True)
        part = db_path + ".restoring"
        shutil.copyfile(seed, part)
        os.replace(part, db_path)
        logging.info("база восстановлена из %s: %s", seed, c)
        return {**c, "ts": int(os.path.getmtime(seed))}
    except Exception:
        logging.exception("не получилось взять базу из %s", seed)
        return None


def _score(c):
    return (c["orders"], c["users"], c["reviews"]) if c else (-1, -1, -1)


async def restore_if_empty(bot, db_path, admin_ids):
    """Если база пустая (хостинг стёр файл), берём САМУЮ ПОЛНУЮ копию: последнюю из Telegram или seed_shop.db,
    смотря где данных больше. Раньше seed брался первым и затирал свежие заказы старым снимком.
    Непустую базу не трогаем никогда. Возвращает счётчики восстановленной базы или None."""
    if os.getenv("NO_DB_RESTORE") == "1":
        return None
    if not await _run(is_empty, db_path):
        return None
    seed_c = await _run(lambda: check_backup(SEED_FILE) if os.path.exists(SEED_FILE) else None)
    if seed_c and seed_c["users"] == 0 and seed_c["orders"] == 0:
        seed_c = None
    tg_path = tg_c = tg_ts = None
    try:
        refs = await load_refs(bot, admin_ids)
    except Exception:
        logging.exception("не удалось получить ссылки на копии базы")
        refs = []
    for ref in refs:
        tmp = os.path.join(tempfile.gettempdir(), f"restore_{int(time.time())}.db")
        try:
            await bot.download(ref["file_id"], destination=tmp)
            c = await _run(check_backup, tmp)
            if c and not (c["users"] == 0 and c["orders"] == 0):
                tg_path, tg_c, tg_ts = tmp, c, ref["ts"]
                break
        except Exception:
            logging.exception("не получилось скачать копию базы из Telegram")
        try:
            os.remove(tmp)
        except OSError:
            pass
    try:
        use_tg = tg_c is not None and _score(tg_c) >= _score(seed_c)
        src, c, ts = (tg_path, tg_c, tg_ts) if use_tg else (SEED_FILE, seed_c, None)
        if not c:
            logging.info("копий базы нет, восстанавливать нечего")
            return None
        os.makedirs(os.path.dirname(os.path.abspath(db_path)), exist_ok=True)
        part = db_path + ".restoring"
        await _run(shutil.copyfile, src, part)
        os.replace(part, db_path)
        logging.info("база восстановлена из %s: %s", "Telegram" if use_tg else SEED_FILE, c)
        return {**c, "ts": ts or int(os.path.getmtime(SEED_FILE))}
    except Exception:
        logging.exception("не получилось восстановить базу")
        return None
    finally:
        if tg_path:
            try:
                os.remove(tg_path)
            except OSError:
                pass


# ---------- отправка копий ----------

async def send_backup(bot, db_path, admin_ids, reason, *, everyone=True, silent=True,
                      set_ref=True, allow_empty=False, require_all=False):
    """Serialize sends so older snapshots cannot overwrite newer references."""
    async with _SEND_LOCK:
        return await _send_backup(bot, db_path, admin_ids, reason, everyone=everyone,
                                  silent=silent, set_ref=set_ref, allow_empty=allow_empty, require_all=require_all)


async def _send_backup(bot, db_path, admin_ids, reason, *, everyone=True, silent=True,
                       set_ref=True, allow_empty=False, require_all=False):
    """Send consistent snapshots, acknowledging only after the reference is saved."""
    # Snapshot before counting, so captions always describe the uploaded file.
    stamp = datetime.now(MSK).strftime("%Y-%m-%d_%H-%M-%S")
    fd, tmp = tempfile.mkstemp(prefix=f"{BACKUP_PREFIX}{stamp}_", suffix=".db")
    os.close(fd)
    try:
        await _run(make_copy, db_path, tmp)
        c = await _run(check_backup, tmp)
        if not c or (not allow_empty and c["users"] == 0 and c["orders"] == 0):
            return False
        caption = (f"💾 {reason}\nПользователей: {c['users']}, заказов: {c['orders']}\n"
                   "Сохрани этот файл - это копия всей базы.")
        file_id = None
        sent_any = False
        delivered = set()
        ref_saved = not set_ref
        for admin_id in admin_ids:
            try:
                doc = file_id or FSInputFile(tmp, filename=os.path.basename(tmp))
                msg = await bot.send_document(admin_id, doc, caption=caption, disable_notification=silent)
            except Exception:
                logging.exception("копия базы не ушла админу %s", admin_id)
                continue
            sent_any = True
            delivered.add(admin_id)
            if file_id is None:
                file_id = msg.document.file_id
            if set_ref and not ref_saved:
                ref_saved = await save_ref(bot, admin_id, msg.message_id, file_id)
            # Never delete the previous good snapshot, even after a successful send.
            if not everyone and ref_saved:
                break
        return sent_any and ref_saved and (not require_all or delivered == set(admin_ids))
    finally:
        try:
            os.remove(tmp)
        except OSError:
            pass


class BackupWatch:
    """Track every commit, including changes that leave all row counts unchanged."""
    def __init__(self, path):
        self.path = path
        self.con = None
        self.identity = None
        self.version = None
        self.generation = 0

    def close(self):
        if self.con is not None:
            self.con.close()
        self.con = None
        self.identity = self.version = None

    def poll(self):
        try:
            st = os.stat(self.path)
            identity = (st.st_dev, st.st_ino)
            if self.con is None or identity != self.identity:
                self.close()
                self.con = _open_ro(self.path)
                self.con.execute("PRAGMA busy_timeout=100")
                self.identity = identity
            version = self.con.execute("PRAGMA data_version").fetchone()[0]
            if self.version is None or version != self.version:
                self.generation += 1
                self.version = version
            return self.generation
        except (OSError, sqlite3.Error):
            self.close()
            return None


def configured_backup_recipients(admin_ids):
    """Only explicit existing admins may receive the complete database."""
    admins = tuple(dict.fromkeys(int(a) for a in admin_ids))
    override = os.getenv("PHONKER_BACKUP_RECIPIENTS", "").strip()
    if not override:
        return admins[:1]
    recipients = tuple(dict.fromkeys(int(a.strip()) for a in override.split(",") if a.strip()))
    if not recipients or any(a not in admins for a in recipients):
        raise RuntimeError("Backup recipients must be existing configured administrators")
    return recipients


async def backup_loop(bot, db_path, admin_ids):
    """Snapshot on startup and after committed changes; retry until acknowledged.
    Bursts are combined in one consistent snapshot; no older backups are deleted.
    """
    recipients = configured_backup_recipients(admin_ids)
    watch = BackupWatch(db_path)
    saved_generation = None
    next_attempt = 0.0
    try:
        while True:
            try:
                generation = watch.poll()
                now = time.monotonic()
                if generation is not None and generation != saved_generation and now >= next_attempt:
                    reason = ("Копия базы после запуска бота" if saved_generation is None
                              else "Автокопия после изменения базы")
                    next_attempt = now + RETRY_GAP
                    ok = await send_backup(bot, db_path, recipients, reason, everyone=True, require_all=True)
                    if ok:
                        saved_generation = generation
                        next_attempt = time.monotonic() + QUICK_GAP
            except asyncio.CancelledError:
                raise
            except Exception:
                logging.exception("auto backup failed")
                next_attempt = time.monotonic() + RETRY_GAP
            await asyncio.sleep(CHECK_EVERY)
    finally:
        watch.close()
