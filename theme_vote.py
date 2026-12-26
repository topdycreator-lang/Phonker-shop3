"""48-hour design poll. Namespaced tables backed up with the shop database; existing order tables untouched."""
import asyncio
import contextlib
import logging
import sqlite3
import time
from pathlib import Path
from aiohttp import web

DURATION = 48 * 3600
CHOICES = {"md3": "Новый", "glass": "Старый"}
LOG = logging.getLogger(__name__)

def percentages(counts):
    total = sum(counts.values())
    if not total:
        return {"md3": 0.0, "glass": 0.0}
    md3 = round(100 * counts["md3"] / total, 1)
    return {"md3": md3, "glass": round(100 - md3, 1)}

def format_score(counts):
    perc = percentages(counts)
    return f"Новый: {counts['md3']} чел. ({perc['md3']:.1f}%)\nСтарый: {counts['glass']} чел. ({perc['glass']:.1f}%)\nВсего голосов: {sum(counts.values())}"


class DesignPoll:
    def __init__(self, path, clock=time.time, fixed_start=None, retired=False):
        self.path, self.clock = str(path), clock
        self.fixed_start = fixed_start
        self.retired = retired
        self.send_lock = asyncio.Lock()

    def _conn(self):
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self.path, timeout=10)
        conn.execute("PRAGMA busy_timeout=10000")
        return conn

    def _init(self, conn):
        conn.executescript("""
        CREATE TABLE IF NOT EXISTS design_poll (id INTEGER PRIMARY KEY CHECK(id=1), starts_at INTEGER NOT NULL, ends_at INTEGER NOT NULL, winner TEXT);
        CREATE TABLE IF NOT EXISTS design_votes (uid INTEGER PRIMARY KEY, choice TEXT NOT NULL CHECK(choice IN ('md3','glass')), author TEXT NOT NULL, comment TEXT NOT NULL, voted_at INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS design_vote_outbox (id INTEGER PRIMARY KEY AUTOINCREMENT, event TEXT NOT NULL, recipient INTEGER NOT NULL, message TEXT NOT NULL, delivered INTEGER NOT NULL DEFAULT 0, UNIQUE(event,recipient));
        """)
        start = int(self.fixed_start if self.fixed_start is not None else self.clock())
        conn.execute("INSERT OR IGNORE INTO design_poll (id,starts_at,ends_at) VALUES (1,?,?)", (start, start + DURATION))
        conn.commit()

    @staticmethod
    def _score(conn):
        counts = {"md3": 0, "glass": 0}
        counts.update(dict(conn.execute("SELECT choice,count(*) FROM design_votes GROUP BY choice")))
        return counts

    @staticmethod
    def _queue(conn, event, admins, text):
        conn.executemany("INSERT OR IGNORE INTO design_vote_outbox (event,recipient,message) VALUES (?,?,?)",
                         [(event, int(a), text) for a in set(admins)])

    def _state(self, conn, uid, admins):
        start, end, winner = conn.execute("SELECT starts_at,ends_at,winner FROM design_poll WHERE id=1").fetchone()
        counts = self._score(conn)
        if self.retired:
            # Owner closed the poll early. Keep the original deadline, votes and outbox for audit.
            if winner != 'md3':
                conn.execute("UPDATE design_poll SET winner='md3' WHERE id=1")
            winner = 'md3'
        elif int(self.clock()) >= end and winner is None:
            winner = "glass" if counts["glass"] > counts["md3"] else "md3"
            conn.execute("UPDATE design_poll SET winner=? WHERE id=1", (winner,))
            self._queue(conn, "final", admins, f"Голосование за дизайн завершено.\n{format_score(counts)}\nПобедитель: {CHOICES[winner]}"+("\nПри равенстве остаётся новый дизайн." if counts["md3"]==counts["glass"] else ""))
        row = conn.execute("SELECT choice FROM design_votes WHERE uid=?", (uid,)).fetchone() if uid is not None else None
        return {"ok": True, "open": winner is None, "starts_at": start, "ends_at": end, "server_time": int(self.clock()), "counts": counts, "percentages": percentages(counts), "total": sum(counts.values()), "winner": winner, "archived": self.retired, "my_vote": row[0] if row else None, "default": winner or "md3"}

    def _status(self, uid, admins):
        with contextlib.closing(self._conn()) as conn:
            self._init(conn)
            with conn:
                conn.execute("BEGIN IMMEDIATE")
                return self._state(conn, uid, admins)

    def _vote(self, uid, author, choice, comment, admins):
        with contextlib.closing(self._conn()) as conn:
            self._init(conn)
            with conn:
                conn.execute("BEGIN IMMEDIATE")
                state = self._state(conn, uid, admins)
                if not state["open"]:
                    return 409, {**state, "ok": False, "error": "Голосование завершено"}
                if state["my_vote"]:
                    return 409, {**state, "ok": False, "error": "Голос уже учтён"}
                conn.execute("INSERT INTO design_votes VALUES (?,?,?,?,?)", (uid, choice, author, comment, int(self.clock())))
                state = self._state(conn, uid, admins)
                counts = state["counts"]
                msg = f"Голосование за дизайн\nКто: {author} (ID {uid})\nВыбор: {CHOICES[choice]}\nКомментарий: {comment or 'без комментария'}\nСчёт:\n{format_score(counts)}"
                self._queue(conn, f"vote:{uid}", admins, msg)
                return 200, state

    def _restore_report(self, uid, author, choice, comment, voted_at, admins):
        if choice not in CHOICES or uid <= 0:
            raise ValueError("Invalid report")
        with contextlib.closing(self._conn()) as conn:
            self._init(conn)
            with conn:
                conn.execute("BEGIN IMMEDIATE")
                start,end,winner=conn.execute("SELECT starts_at,ends_at,winner FROM design_poll WHERE id=1").fetchone()
                if not start <= voted_at < end:
                    raise ValueError("Report does not belong to this poll")
                if winner is not None:
                    raise ValueError("Poll already closed")
                previous=conn.execute("SELECT choice,voted_at FROM design_votes WHERE uid=?",(uid,)).fetchone()
                if previous is None:
                    conn.execute("INSERT INTO design_votes VALUES (?,?,?,?,?)",(uid,choice,author,comment,voted_at))
                    added=True
                elif voted_at < previous[1]:
                    conn.execute("UPDATE design_votes SET choice=?,author=?,comment=?,voted_at=? WHERE uid=?",(choice,author,comment,voted_at,uid))
                    added=True
                else:
                    added=False
                return added,self._state(conn,None,admins)

    async def restore_report(self, uid, author, choice, comment, voted_at, admins):
        return await asyncio.to_thread(self._restore_report,uid,author,choice,comment,voted_at,admins)

    async def status(self, uid, admins):
        return await asyncio.to_thread(self._status, uid, admins)

    async def vote(self, uid, author, choice, comment, admins):
        return await asyncio.to_thread(self._vote, uid, author, choice, comment, admins)

    def _pending(self):
        with contextlib.closing(self._conn()) as conn:
            return conn.execute("SELECT id,recipient,message FROM design_vote_outbox WHERE delivered=0 ORDER BY id LIMIT 100").fetchall()

    def _done(self, oid):
        with contextlib.closing(self._conn()) as conn:
            with conn:
                conn.execute("UPDATE design_vote_outbox SET delivered=1 WHERE id=?", (oid,))

    async def flush(self, bot):
        if self.retired:
            return  # No pending or final poll announcements after the owner closed it.
        async with self.send_lock:
            for oid, recipient, message in await asyncio.to_thread(self._pending):
                try:
                    await bot.send_message(recipient, message, parse_mode=None)
                    await asyncio.to_thread(self._done, oid)
                except Exception:
                    LOG.warning("Design poll notice pending; retry in next cycle")


def setup(app, auth_user, user_card, ctx, database_path, fixed_start=None, retired=True):
    poll = DesignPoll(database_path, fixed_start=fixed_start, retired=retired)
    def admins():
        return list(ctx["admin_ids"]()) if ctx.get("admin_ids") else []

    async def get_poll(request):
        a = auth_user(request)
        return web.json_response(await poll.status(a[0] if a else None, admins()), headers={"Cache-Control": "no-store"})

    async def post_vote(request):
        a = auth_user(request)
        if not a:
            return web.json_response({"ok": False, "error": "Войди через Telegram, чтобы проголосовать"}, status=401)
        if request.content_length is not None and request.content_length > 4096:
            return web.json_response({"ok": False, "error": "Слишком длинный запрос"}, status=413)
        try:
            body = await request.json()
            if not isinstance(body, dict): raise ValueError()
            choice = body.get("choice")
            comment = body.get("comment", "")
            if choice not in CHOICES or not isinstance(comment, str) or len(comment) > 400: raise ValueError()
        except (ValueError, TypeError):
            return web.json_response({"ok": False, "error": "Некорректный выбор или комментарий"}, status=400)
        uid = int(a[0])
        card = a[1] or await user_card(uid)
        label = ("@" + card["username"]) if card.get("username") else (card.get("first_name") or "Пользователь")
        label = str(label).replace("\n", " ")[:100]
        status, result = await poll.vote(uid, label, choice, comment.strip(), admins())
        return web.json_response(result, status=status, headers={"Cache-Control": "no-store"})

    async def worker():
        while True:
            try:
                await poll.status(None, admins())
                if ctx.get("bot"):
                    await poll.flush(ctx["bot"])
            except asyncio.CancelledError:
                raise
            except Exception:
                LOG.exception("Design poll worker failed")
            await asyncio.sleep(5)

    async def lifecycle(_app):
        await poll.status(None, admins())  # starts at first deployment, never restarts the 48 h clock
        task = asyncio.create_task(worker())
        try:
            yield
        finally:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task
    app.router.add_get("/api/theme-vote", get_poll)
    app.router.add_post("/api/theme-vote", post_vote)
    app.cleanup_ctx.append(lifecycle)
    return poll
