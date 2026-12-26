"""One shared poll between Telegram bot and web; one-shot release announcement."""
import asyncio
import re
import contextlib
import logging
import sqlite3
from urllib.parse import urlsplit, urlunsplit, parse_qsl, urlencode
from pathlib import Path
from theme_vote import DesignPoll, CHOICES, format_score

ANNOUNCEMENT = '🔥 <b>Ребят, у нас большая обнова!</b>\n\nПолностью обновили дизайн магазина, добавили 3д витрины для всех игр, новый кейс, анимации товаров и тактильную отдачу\n\nЩас есть два варианта оформления, старый и новый, и мы хотим чтобы вы сами выбрали какой оставить\n\nЗалетайте на сайт через кнопку ниже, потестите оба дизайна и проголосуйте за тот который вам больше зашёл\n\nГолосование продлится 2 дня, после этого оставим дизайн который наберёт больше голосов\n\nЕсли есть вопросы или предложения по дизайну, пишите @topdyzavarka'

LOG = logging.getLogger(__name__)


def result_text(state):
    if state.get('archived'):
        return 'Голосование закрыто. Оставили новый дизайн магазина.'
    title = "Выбираем новый дизайн Phonker Shop" if state["open"] else "Голосование завершено"
    text = f"{title}\n\n{format_score(state['counts'])}"
    if state["open"]:
        text += "\n\nВыбери одно оформление. Администраторы бота увидят твоё имя и выбор."
    else:
        text += f"\n\nПобедитель: {CHOICES[state['winner']]}"
    if state.get("my_vote"):
        text += f"\nТвой голос: {CHOICES[state['my_vote']]}"
    return text


class AnnouncementQueue:
    """Reserve before sending. A restart cannot resend an attempted message."""
    def __init__(self, path):
        self.path = str(path)
        self.lock = asyncio.Lock()

    def _conn(self):
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self.path, timeout=10)
        conn.executescript("""
        CREATE TABLE IF NOT EXISTS design_campaign (id INTEGER PRIMARY KEY CHECK(id=1), created INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS design_recipients (uid INTEGER PRIMARY KEY, status TEXT NOT NULL DEFAULT 'pending');
        CREATE TABLE IF NOT EXISTS design_review_post (id INTEGER PRIMARY KEY CHECK(id=1), status TEXT NOT NULL);
        """)
        return conn

    def _enqueue(self, ids):
        with contextlib.closing(self._conn()) as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            cur = conn.execute("INSERT OR IGNORE INTO design_campaign VALUES (1,strftime('%s','now'))")
            if cur.rowcount != 1:
                return False
            conn.executemany("INSERT INTO design_recipients(uid) VALUES (?)", [(i,) for i in sorted(set(int(x) for x in ids if int(x)>0))])
            return True

    def _claim(self):
        with contextlib.closing(self._conn()) as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute("SELECT uid FROM design_recipients WHERE status='pending' ORDER BY uid LIMIT 1").fetchone()
            if row:
                conn.execute("UPDATE design_recipients SET status='attempted' WHERE uid=?",row)
                return row[0]

    def _mark(self, uid, status):
        with contextlib.closing(self._conn()) as conn, conn:
            conn.execute("UPDATE design_recipients SET status=? WHERE uid=?", (status, uid))

    def _summary(self):
        with contextlib.closing(self._conn()) as conn:
            return dict(conn.execute("SELECT status,count(*) FROM design_recipients GROUP BY status"))

    def _reserve_review(self):
        with contextlib.closing(self._conn()) as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            return conn.execute("INSERT OR IGNORE INTO design_review_post VALUES (1,'attempted')").rowcount == 1

    def _mark_review(self, status):
        with contextlib.closing(self._conn()) as conn, conn:
            conn.execute("UPDATE design_review_post SET status=? WHERE id=1",(status,))

    async def send_review(self, bot, channel, keyboard):
        if not channel:return False
        if not await asyncio.to_thread(self._reserve_review):return False
        channel=int(channel) if str(channel).lstrip('-').isdigit() else channel
        try:
            await bot.send_message(channel, ANNOUNCEMENT, reply_markup=keyboard, parse_mode="HTML")
            await asyncio.to_thread(self._mark_review,'sent')
            return True
        except Exception:
            await asyncio.to_thread(self._mark_review,'failed_or_uncertain')
            LOG.warning("Design review-channel announcement failed or uncertain")
            return False

    async def enqueue(self, ids):
        return await asyncio.to_thread(self._enqueue, ids)

    async def summary(self):
        return await asyncio.to_thread(self._summary)

    async def run(self, bot, keyboard, poll, admin_ids, interval=.10):
        async with self.lock:
            while (await poll.status(None, admin_ids()))["open"]:
                uid = await asyncio.to_thread(self._claim)
                if uid is None: return
                try:
                    await bot.send_message(uid, ANNOUNCEMENT, reply_markup=keyboard, parse_mode="HTML")
                    await asyncio.to_thread(self._mark, uid, 'sent')
                except Exception:
                    # Do not retry an uncertain Telegram send: avoids duplicate announcements.
                    await asyncio.to_thread(self._mark, uid, 'failed_or_uncertain')
                await asyncio.sleep(interval)


def install(router, *, database_path, admin_ids, is_admin, list_recipients, site_url, reviews_channel=lambda:None, fixed_start=None, previously_announced=False, backup_callback=None, retired=True):
    """Call once when wiring the aiogram router. No external send from install()."""
    from aiogram import F
    from aiogram.filters import Command
    from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton, WebAppInfo
    poll = DesignPoll(database_path, fixed_start=fixed_start, retired=retired)
    queue = AnnouncementQueue(database_path)
    task = None

    def vote_url():
        u=urlsplit(site_url())
        query=dict(parse_qsl(u.query,keep_blank_values=True));query['design']='1'
        return urlunsplit((u.scheme,u.netloc,u.path or '/',urlencode(query),u.fragment))

    def keyboard(state=None, announce=False, channel=False):
        if retired:
            url=site_url()
            button=InlineKeyboardButton(text='Открыть магазин',url=url) if channel else InlineKeyboardButton(text='Открыть магазин',web_app=WebAppInfo(url=url))
            return InlineKeyboardMarkup(inline_keyboard=[[button]])
        url=vote_url()
        open_shop=InlineKeyboardButton(text="Открыть магазин и проголосовать",url=url) if channel else InlineKeyboardButton(text="Открыть магазин и проголосовать",web_app=WebAppInfo(url=url))
        rows=[[open_shop]]
        if not channel:
            if announce:
                rows.append([InlineKeyboardButton(text="Голосование и итоги",callback_data="design:refresh")])
            else:
                counts=state['counts']; per=state['percentages']
                labels=[f"{label} · {counts[k]} ({per[k]:g}%)" for k,label in [('md3','Новый'),('glass','Старый')]]
                actions=['design:md3','design:glass'] if state['open'] and not state['my_vote'] else ['design:refresh','design:refresh']
                rows.append([InlineKeyboardButton(text=lab,callback_data=act) for lab,act in zip(labels,actions)])
                rows.append([InlineKeyboardButton(text="Обновить итоги",callback_data="design:refresh")])
        return InlineKeyboardMarkup(inline_keyboard=rows)

    async def show(message):
        if message.chat.type != "private":return
        state = await poll.status(message.from_user.id,admin_ids())
        await message.answer(result_text(state),reply_markup=keyboard(state),parse_mode=None)

    async def send_poll(message):
        await show(message)

    async def callback(call):
        if not call.message or call.message.chat.type != "private":
            await call.answer("Голосование доступно в личном чате с ботом",show_alert=True);return
        uid=call.from_user.id
        choice=call.data.split(":",1)[1]
        if choice not in ("refresh","md3","glass"):
            await call.answer();return
        if choice=="refresh":
            state=await poll.status(uid,admin_ids())
            await call.answer()
        else:
            u=call.from_user
            author=("@"+u.username) if u.username else (u.first_name or "Пользователь")
            status,state=await poll.vote(uid,author.replace("\n"," ")[:100],choice,"",admin_ids())
            await call.answer("Голос учтён" if status==200 else state.get("error","Голосование завершено"),show_alert=status!=200)
        try:
            await call.message.edit_text(result_text(state),reply_markup=keyboard(state),parse_mode=None)
        except Exception as e:
            if not retired and "message is not modified" not in str(e).lower():
                await call.message.answer(result_text(state),reply_markup=keyboard(state),parse_mode=None)

    def launch(bot):
        nonlocal task
        if task is None or task.done():
            task=asyncio.create_task(queue.run(bot,keyboard(announce=True),poll,admin_ids))
        return task

    async def preview(message):
        if message.chat.type!="private" or not is_admin(message.from_user.id):return
        state=await poll.status(message.from_user.id,admin_ids())
        if not state["open"]:
            await message.answer("Голосование уже завершено.");return
        stats=await queue.summary()
        if stats:
            await message.answer("Рассылка уже подготовлена: "+str(stats));return
        ids=await list_recipients()
        text=f"Предпросмотр рассылки {len(set(ids))} пользователям, ранее открывавшим бот:\n\n"+ANNOUNCEMENT
        kb=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="Разослать один раз",callback_data="design_announce:confirm"),InlineKeyboardButton(text="Отмена",callback_data="design_announce:cancel")]])
        await message.answer(text,reply_markup=kb,parse_mode="HTML")

    async def confirm(call):
        if not call.message or call.message.chat.type!="private" or not is_admin(call.from_user.id):
            await call.answer("Только для администраторов",show_alert=True);return
        if call.data.endswith(":cancel"):
            await call.answer("Отменено");await call.message.edit_reply_markup(reply_markup=None);return
        if not (await poll.status(None,admin_ids()))["open"]:
            await call.answer("Голосование закрыто",show_alert=True);return
        created=await queue.enqueue(await list_recipients())
        if created:
            launch(call.bot)
        await call.answer("Рассылка запущена" if created else "Рассылка уже была запущена",show_alert=True)
        await call.message.edit_reply_markup(reply_markup=None)

    router.message.register(send_poll,Command("design"))
    router.message.register(preview,Command("design_announce"))
    router.callback_query.register(callback,F.data.in_({"design:refresh","design:md3","design:glass"}))
    router.callback_query.register(confirm,F.data.in_({"design_announce:confirm","design_announce:cancel"}))
    async def recover(message):
        if message.chat.type!="private" or not is_admin(message.from_user.id):return
        reply=getattr(message,"reply_to_message",None)
        bot=message.bot
        if not reply or not reply.from_user or reply.from_user.id!=bot.id:
            await message.answer("Ответь командой /design_recover на оригинальный отчёт самого бота о голосе.");return
        raw=reply.text or ""
        m=re.fullmatch(r"Голосование за дизайн\nКто: ([^\n]+)\s*\(ID (\d+)\)\nВыбор: ([^\n]+)\nКомментарий: (.*?)\nСч[её]т:\n.*",raw,re.S)
        if not m:
            await message.answer("Это не оригинальный отчёт о голосе.");return
        author,uid,label,comment=m.groups();lookup={"MD3":"md3","Жидкое стекло":"glass","Новый дизайн (V25)":"md3","Старый дизайн (25.11)":"glass",**{v:k for k,v in CHOICES.items()}}
        if label not in lookup:
            await message.answer("Неизвестный вариант.");return
        try:
            added,state=await poll.restore_report(int(uid),author.strip()[:100],lookup[label],"" if comment=="без комментария" else comment[:400],int(reply.date.timestamp()),admin_ids())
        except ValueError:
            await message.answer("Отчёт вне исходного голосования или неверен.");return
        await message.answer(("Восстановлен голос" if added else "Этот голос уже сохранён")+"\n"+result_text(state),parse_mode=None)

    async def backup_votes(message):
        if message.chat.type!="private" or not is_admin(message.from_user.id):return
        if backup_callback is None:
            await message.answer("Резервная копия не настроена.");return
        ok=await backup_callback(message.bot)
        await message.answer("Резервная копия голосов сохранена вместе с магазином." if ok else "Резервная копия не подтверждена.")

    router.message.register(recover,Command("design_recover"))
    router.message.register(backup_votes,Command("design_backup"))
    async def on_release(bot,auto=False):
        if retired:
            return  # No new release or poll messages.
        # V25 owner explicitly approved one release announcement and one reviews-channel post.
        if previously_announced:
            await queue.enqueue([]) # Never re-send this completed campaign after a cold deploy.
            return
        if auto and (await poll.status(None,admin_ids()))["open"]:
            await queue.enqueue(await list_recipients())
            await queue.send_review(bot,reviews_channel(),keyboard(announce=True,channel=True))
        if (await queue.summary()).get("pending",0):
            launch(bot)
    return show,on_release
