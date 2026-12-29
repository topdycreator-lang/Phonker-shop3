"""Темы заказов в группе и обязательная подписка."""
import logging
import os

import aiosqlite

import database as db

GROUP = int(os.getenv("ORDERS_CHAT_ID", "0") or 0)  # id группы с темами (-100...)
# New staff forum replaces the old buyer relay. Don't send orders twice, even if
# a deploy still contains the legacy room ID or the new configuration is invalid.
LEGACY_RELAY = os.getenv("ORDER_WORKFLOW_ENABLED", "0") != "1"
CHANNEL = os.getenv("SUB_CHANNEL", "@Phonker_Shop")


async def _q(sql, args=()):
    async with aiosqlite.connect(db.DB_PATH) as con:
        await con.execute("CREATE TABLE IF NOT EXISTS order_topics "
                          "(order_id INTEGER PRIMARY KEY, user_id INTEGER, thread_id INTEGER)")
        row = await (await con.execute(sql, args)).fetchone()
        await con.commit()
        return row


async def open_topic(bot, order_id, user_id, text, kb):
    if not LEGACY_RELAY or not GROUP:
        return
    try:
        topic = await bot.create_forum_topic(GROUP, f"Заказ №{order_id}")
        await _q("INSERT OR REPLACE INTO order_topics VALUES (?,?,?)",
                 (order_id, user_id, topic.message_thread_id))
        await bot.send_message(GROUP, text, message_thread_id=topic.message_thread_id, reply_markup=kb)
        await bot.send_message(user_id, f"💬 По заказу №{order_id} можно писать прямо сюда, продавец всё увидит. "
                                        "Если почту ещё не указывал, пришли её.")
    except Exception:
        logging.exception("Не удалось создать тему заказа %s", order_id)


async def buyer_to_topic(bot, message):
    """True, если сообщение покупателя ушло в тему его открытого заказа."""
    if not LEGACY_RELAY or not GROUP:
        return False
    row = await _q("SELECT t.thread_id FROM order_topics t JOIN orders o ON o.id=t.order_id "
                   "WHERE t.user_id=? AND o.status='confirmed' ORDER BY t.order_id DESC", (message.from_user.id,))
    if not row:
        return False
    try:
        await message.copy_to(GROUP, message_thread_id=row[0])
        return True
    except Exception:
        logging.exception("Не удалось переслать в тему")
        return False


async def topic_to_buyer(message):
    if not LEGACY_RELAY or not GROUP or message.chat.id!=GROUP:return
    row = await _q("SELECT user_id FROM order_topics WHERE thread_id=?", (message.message_thread_id,))
    if row:
        try:
            await message.copy_to(row[0])
        except Exception:
            await message.reply("⚠️ Не доставлено покупателю")


async def subscribed(bot, user_id):
    try:
        m = await bot.get_chat_member(CHANNEL, user_id)
        return m.status not in ("left", "kicked")
    except Exception:
        logging.exception("Проверка подписки не работает: бот должен быть админом %s", CHANNEL)
        return True


def sub_text():
    return f"Чтобы продолжить, подпишись на наш канал: https://t.me/{CHANNEL.lstrip('@')}\nПотом нажми кнопку ещё раз."


async def review_number(order_id):
    """Следующий номер отзыва по порядку."""
    last = await db.get_setting("review_no")
    if last is None:
        row = await _q("SELECT MAX(order_id) FROM reviews WHERE order_id<>?", (order_id,))
        last = row[0] or 0
    return int(last) + 1
