import asyncio
import html
import logging
import random
import os
import re
import math
import time
from datetime import datetime, timezone, timedelta

from aiogram import Bot, Dispatcher, F, Router
from aiogram.filters import Command, CommandStart, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.base import StorageKey
from aiogram.types import (
    Message, CallbackQuery, ChatMemberUpdated, FSInputFile, InputMediaPhoto, BufferedInputFile,
    LabeledPrice, PreCheckoutQuery, LinkPreviewOptions,
    BotCommand, BotCommandScopeChat, MenuButtonCommands, MenuButtonWebApp, WebAppInfo, MessageEntity,
    InlineKeyboardMarkup, InlineKeyboardButton,
)
from aiogram.exceptions import TelegramRetryAfter
from aiogram.filters import ChatMemberUpdatedFilter, JOIN_TRANSITION, LEAVE_TRANSITION

import config
import database as db
import platega
import extras
import web_api
import tunnel
import premium
import dbsafe
from fsm_storage import SQLiteStorage
from keyboards import (
    main_menu_kb, catalog_kb, product_kb, admin_menu_kb, admins_kb, bcast_confirm_kb,
    buy_donate_kb, format_review_post, review_preview_kb, _site_chat_button,
    user_found_kb, giveaway_kb, order_admin_kb, order_confirm_kb,
    admin_orders_kb, admin_order_view_kb, order_wait_kb, order_paid_admin_kb, order_chat_kb, review_offer_kb, my_orders_kb,
    cancel_kb, game_menu_kb, sections_kb, clash_placeholder_kb, category_pick_kb,
    reviews_kb, product_settings_kb, admin_categories_kb, admin_users_kb,
    category_game_pick_kb, category_settings_kb, promo_admin_kb, promo_settings_kb,
    purchase_promo_kb, pay_notice_kb, pay_methods_kb, pay_done_kb, pay_auto_kb, PAY_METHODS,
    docs_kb, doc_back_kb, DOC_TITLES, admin_payments_kb, admin_pay_method_kb,
    admin_docs_kb, admin_doc_edit_kb,
    cart_kb, profile_kb, queue_kb, GAME_LABELS, GAME_NAMES,
)

logging.basicConfig(level=logging.INFO)

if not config.BOT_TOKEN:
    raise RuntimeError("BOT_TOKEN не задан. Создай .env по примеру .env.example и укажи токен бота.")

bot = Bot(token=config.BOT_TOKEN)
dp = Dispatcher(storage=SQLiteStorage())
router = Router()
dp.include_router(router)


@router.message(lambda m: extras.GROUP and m.chat.id == extras.GROUP)
async def group_message(message):
    if (message.message_thread_id and message.from_user and is_admin(message.from_user.id)
            and not (message.text or "").startswith("/") and not message.forum_topic_created):
        await extras.topic_to_buyer(message)

MSK = timezone(timedelta(hours=3))


def is_shop_open():
    now = datetime.now(MSK)
    return config.WORK_HOURS_START <= now.hour < config.WORK_HOURS_END


def slugify_category(name):
    table = str.maketrans({
        "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "e",
        "ж": "zh", "з": "z", "и": "i", "й": "y", "к": "k", "л": "l", "м": "m",
        "н": "n", "о": "o", "п": "p", "р": "r", "с": "s", "т": "t", "у": "u",
        "ф": "f", "х": "h", "ц": "c", "ч": "ch", "ш": "sh", "щ": "sch", "ъ": "",
        "ы": "y", "ь": "", "э": "e", "ю": "yu", "я": "ya",
    })
    slug = name.lower().translate(table)
    slug = re.sub(r"[^a-z0-9]+", "_", slug).strip("_")
    return slug or "cat"


ADMIN_CACHE = set()


def admin_ids():
    ids = list(config.ADMIN_IDS)
    ids.extend(i for i in ADMIN_CACHE if i not in ids)
    return ids


def is_admin(user_id):
    return user_id in config.ADMIN_IDS or user_id in ADMIN_CACHE


def state_for(user_id):
    return FSMContext(
        storage=dp.storage,
        key=StorageKey(bot_id=bot.id, chat_id=user_id, user_id=user_id),
    )


def game_photo():
    return FSInputFile("assets/choose_game.jpg") if os.path.exists("assets/choose_game.jpg") else None


def welcome_photo():
    return FSInputFile(WELCOME_IMAGE) if os.path.exists(WELCOME_IMAGE) else None


CAPTION_LIMIT = 1024
REVIEW_MAX = 700
PHOTO_IDS = {}


def banner(name):
    """Картинка раздела assets/<name>.jpg. После первой отправки берём готовый file_id из Telegram."""
    path = f"assets/{name}.jpg"
    if path in PHOTO_IDS:
        return PHOTO_IDS[path]
    return FSInputFile(path) if os.path.exists(path) else None


def _remember_photo(photo, msg):
    try:
        if isinstance(photo, FSInputFile) and msg is not None and getattr(msg, "photo", None):
            PHOTO_IDS[str(photo.path)] = msg.photo[-1].file_id
    except Exception:
        pass


SCREEN_LOCKS: dict[int, asyncio.Lock] = {}


def _screen_lock(user_id):
    lock = SCREEN_LOCKS.get(user_id)
    if lock is None:
        lock = asyncio.Lock()
        SCREEN_LOCKS[user_id] = lock
    return lock


PREMIUM = {"buttons": False, "text": False}
PREMIUM_MAP = getattr(config, "PREMIUM_EMOJI", {"🎮": "5938413566624272793"})
ICON_FIELD = "icon_custom_emoji_id" in InlineKeyboardButton.model_fields


def premium_entities(text):
    if not PREMIUM["text"] or not text:
        return None
    spans = premium.find_spans(text, PREMIUM_MAP)
    if not spans:
        return None
    return [MessageEntity(type="custom_emoji", offset=o, length=l, custom_emoji_id=i) for o, l, i in spans]


def premium_markup(markup):
    if not PREMIUM["buttons"] or not ICON_FIELD or markup is None:
        return markup
    rows = []
    for row in markup.inline_keyboard:
        new_row = []
        for btn in row:
            found = premium.split_button_text(btn.text, PREMIUM_MAP)
            if found:
                btn = btn.model_copy(update={"text": found[0], "icon_custom_emoji_id": found[1]})
            new_row.append(btn)
        rows.append(new_row)
    return InlineKeyboardMarkup(inline_keyboard=rows)


async def probe_premium():
    if not PREMIUM_MAP or not admin_ids():
        return
    char, emoji_id = next(iter(PREMIUM_MAP.items()))
    target = admin_ids()[0]
    if ICON_FIELD:
        try:
            kb = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(
                text="ok", callback_data="noop", icon_custom_emoji_id=emoji_id)]])
            msg = await bot.send_message(target, ".", reply_markup=kb, disable_notification=True)
            shown = msg.reply_markup.inline_keyboard[0][0]
            PREMIUM["buttons"] = getattr(shown, "icon_custom_emoji_id", None) == emoji_id
            await bot.delete_message(target, msg.message_id)
        except Exception:
            logging.info("premium icons on buttons are not available")
    try:
        length = len(char.encode("utf-16-le")) // 2
        ent = MessageEntity(type="custom_emoji", offset=0, length=length, custom_emoji_id=emoji_id)
        msg = await bot.send_message(target, char, entities=[ent], disable_notification=True)
        PREMIUM["text"] = any(e.type == "custom_emoji" for e in (msg.entities or []))
        await bot.delete_message(target, msg.message_id)
    except Exception:
        logging.info("premium emoji in text are not available")
    logging.info("premium emoji: %s", PREMIUM)


async def show(user_id, text, reply_markup=None, photo=None, parse_mode=None, no_preview=False):
    async with _screen_lock(user_id):
        reply_markup = premium_markup(reply_markup)
        ents = premium_entities(text) if parse_mode is None else None
        if photo is not None and len(text) > CAPTION_LIMIT:
            photo = None  # подпись к картинке не длиннее 1024 символов, тогда показываем просто текст
        preview = LinkPreviewOptions(is_disabled=True) if no_preview else None
        msg_id = await db.get_screen(user_id)
        if msg_id:
            try:
                if photo is not None:
                    media = InputMediaPhoto(media=photo, caption=text, parse_mode=parse_mode, caption_entities=ents)
                    edited = await bot.edit_message_media(
                        media=media, chat_id=user_id, message_id=msg_id, reply_markup=reply_markup
                    )
                    _remember_photo(photo, edited)
                else:
                    await bot.edit_message_text(
                        text, chat_id=user_id, message_id=msg_id,
                        reply_markup=reply_markup, parse_mode=parse_mode, entities=ents,
                        link_preview_options=preview,
                    )
                return
            except Exception as e:
                if "message is not modified" in str(e):
                    return
                try:
                    await bot.delete_message(chat_id=user_id, message_id=msg_id)
                except Exception:
                    pass
                await db.clear_screen(user_id)

        try:
            if photo is not None:
                m = await bot.send_photo(
                    user_id, photo, caption=text, reply_markup=reply_markup, parse_mode=parse_mode,
                    caption_entities=ents,
                )
                _remember_photo(photo, m)
            else:
                m = await bot.send_message(
                    user_id, text, reply_markup=reply_markup, parse_mode=parse_mode, entities=ents,
                    link_preview_options=preview,
                )
            await db.set_screen(user_id, m.message_id)
        except Exception:
            logging.exception("show(): failed to send screen to user_id=%s", user_id)
            if photo is not None:
                try:
                    m = await bot.send_message(
                        user_id, text, reply_markup=reply_markup, parse_mode=parse_mode, entities=ents,
                        link_preview_options=preview,
                    )
                    await db.set_screen(user_id, m.message_id)
                except Exception:
                    logging.exception("show(): text fallback failed for user_id=%s", user_id)


class AddProduct(StatesGroup):
    name = State()
    description = State()
    price = State()
    stock = State()
    category = State()
    photo = State()


class DelProduct(StatesGroup):
    product_id = State()


class EditProduct(StatesGroup):
    product_id = State()
    field = State()
    value = State()
    photo = State()


class Broadcast(StatesGroup):
    text = State()
    confirm = State()
    button = State()


class AdminAdd(StatesGroup):
    who = State()


class EmojiId(StatesGroup):
    wait = State()


class FindUser(StatesGroup):
    query = State()


class AdminChat(StatesGroup):
    text = State()


class BuyerChat(StatesGroup):
    active = State()


class LeaveReview(StatesGroup):
    text = State()
    photo = State()
    confirm = State()


class Purchase(StatesGroup):
    notice = State()
    promocode = State()
    method = State()


class SetPayLink(StatesGroup):
    value = State()


class SetDoc(StatesGroup):
    value = State()


class AddCategory(StatesGroup):
    game = State()
    name = State()


class RenameCategory(StatesGroup):
    name = State()


class AddPromo(StatesGroup):
    code = State()
    discount = State()


KEEP_STATES = {Broadcast.text.state, Broadcast.confirm.state, AdminChat.text.state, BuyerChat.active.state, LeaveReview.text.state,
               LeaveReview.photo.state, LeaveReview.confirm.state}


async def cleanup_user_messages(handler, event, data):
    result = await handler(event, data)
    try:
        if event.chat.type != "private" or not event.from_user or event.from_user.is_bot:
            return result
        state = data.get("state")
        current = await state.get_state() if state else None
        is_command = bool(event.text and event.text.startswith("/"))
        if event.text == "/endchat" or event.successful_payment:
            return result
        if is_command or (current and current not in KEEP_STATES):
            await event.delete()
    except Exception:
        pass
    return result


router.message.outer_middleware(cleanup_user_messages)


LAST_ACTION = {}
NOTIFY_PREFIXES = ("order_ok:", "order_no:", "order_chat:", "order_deliv:", "order_cancel:", "chat_admin")


def _is_repeat(user_id, key, window):
    now = time.monotonic()
    last = LAST_ACTION.get(user_id)
    LAST_ACTION[user_id] = (key, now)
    return bool(last and last[0] == key and now - last[1] < window)


async def track_user_message(handler, event, data):
    u = event.from_user
    if u and not u.is_bot and event.chat.type == "private":
        try:
            await db.touch_user(u.id, u.username, u.first_name)
        except Exception:
            logging.exception("touch_user failed")
        if not (event.text or "").startswith("/") and not event.successful_payment:
            state = data.get("state")
            if not (state and await state.get_state()) and not is_admin(u.id):
                if await extras.buyer_to_topic(bot, event):
                    return
        parts = event.text.split() if event.text else []
        if parts and parts[0] == "/start" and _is_repeat(u.id, "msg:/start", 1.5):
            return
    return await handler(event, data)


async def track_user_callback(handler, event, data):
    u = event.from_user
    if u and not u.is_bot:
        try:
            await db.touch_user(u.id, u.username, u.first_name)
        except Exception:
            logging.exception("touch_user failed")
        if _is_repeat(u.id, "cb:" + str(event.data), 1.0):
            try:
                await event.answer()
            except Exception:
                pass
            return
        msg = event.message
        if msg is not None and msg.chat.type == "private" and event.data and not event.data.startswith(NOTIFY_PREFIXES):
            async with _screen_lock(u.id):
                await db.set_screen(u.id, msg.message_id)
    return await handler(event, data)


router.message.outer_middleware(track_user_message)
router.callback_query.outer_middleware(track_user_callback)


WELCOME_IMAGE = "assets/welcome.jpg"
GAME_IMAGE = "assets/choose_game.jpg"
WELCOME_TEXT = (
    "Привет! 👋 Рад видеть тебя в магазине.\n"
    "Тут можно глянуть каталог и купить то, что нужно - быстро и без гемора.\n\n"
    "Что делаем?"
)

@router.message(CommandStart(deep_link=True))
async def cmd_start_link(message, command):
    arg = command.args or ""
    if arg.startswith("login_"):
        await db.get_or_create_user(message.from_user.id, message.from_user.username)
        ok = web_api.bind_login(arg[6:], message.from_user.id)
        await message.answer("✅ Готово! Вернись на сайт - ты вошёл в свой профиль." if ok
                             else "Ссылка для входа устарела. Вернись на сайт и нажми «Войти» ещё раз.")
        return
    await cmd_start(message)


@router.message(CommandStart())
async def cmd_start(message):
    await db.get_or_create_user(message.from_user.id, message.from_user.username)
    admin = is_admin(message.from_user.id)
    uid = message.from_user.id
    if await db.get_setting(f"started:{uid}") and not admin and not await extras.subscribed(bot, uid):
        await message.answer(extras.sub_text())
        return
    await db.set_setting(f"started:{uid}", "1")
    async with _screen_lock(message.from_user.id):
        old_id = await db.get_screen(message.from_user.id)
        await db.clear_screen(message.from_user.id)
        if old_id:
            try:
                await bot.delete_message(chat_id=message.from_user.id, message_id=old_id)
            except Exception:
                pass
        try:
            m = await message.answer_photo(
                FSInputFile(WELCOME_IMAGE), caption=WELCOME_TEXT,
                reply_markup=premium_markup(main_menu_kb(admin)),
                caption_entities=premium_entities(WELCOME_TEXT),
            )
        except Exception:
            m = await message.answer(WELCOME_TEXT, reply_markup=main_menu_kb(admin))
        await db.set_screen(message.from_user.id, m.message_id)


@router.callback_query(F.data == "miniapp_wait")
async def miniapp_wait(call: CallbackQuery):
    await call.answer("Мини-приложение запускается, попробуй открыть меню через минуту: /start", show_alert=True)


@router.callback_query(F.data == "menu")
async def cb_menu(call):
    admin = is_admin(call.from_user.id)
    await show(call.from_user.id, WELCOME_TEXT, reply_markup=main_menu_kb(admin), photo=welcome_photo())
    await call.answer()


@router.callback_query(F.data == "cancel")
async def cb_cancel(call, state):
    await state.clear()
    admin = is_admin(call.from_user.id)
    await show(call.from_user.id, WELCOME_TEXT, reply_markup=main_menu_kb(admin), photo=welcome_photo())
    await call.answer("Отменено")


@router.callback_query(F.data == "support")
async def cb_support(call):
    await show(
        call.from_user.id,
        "Пиши прямо сюда, что случилось - сообщение сразу улетит мне, отвечу как только увижу 🙌",
        reply_markup=main_menu_kb(is_admin(call.from_user.id)),
        photo=banner("support"),
    )
    await call.answer()


def order_status_label(status, delivered):
    if status == "confirmed":
        return "📬 выдан, подтверди получение" if delivered else "📦 оплачен, жди товар"
    return {
        "pending": "⏳ ждёт подтверждения оплаты",
        "completed": "✅ завершён",
        "rejected": "❌ отклонён",
    }.get(status, status)


@router.callback_query(F.data == "my_orders")
async def cb_my_orders(call):
    user_id = call.from_user.id
    admin = is_admin(user_id)
    orders = await db.user_orders_ext(user_id, limit=20)
    photo = banner("my_orders")
    if not orders:
        await show(user_id, "Пока пусто - ты ещё ничего не покупал(а) 🙂", reply_markup=main_menu_kb(admin), photo=photo)
        await call.answer()
        return
    text = "🧾 Твои покупки:\n"
    shown = 0
    confirm_actions = []
    review_actions = []
    for order_id, name, price, _created, status, delivered, reviewed in orders:
        line = f"№{order_id} - {name} ({price}{config.CURRENCY}) - {order_status_label(status, delivered)}"
        if len(text) + len(line) + 1 > CAPTION_LIMIT - 40:
            break
        text += "\n" + line
        shown += 1
        if status == "confirmed" and delivered:
            confirm_actions.append((f"✅ Получил заказ №{order_id}", f"order_done:{order_id}"))
        elif status == "completed" and not reviewed:
            review_actions.append((f"⭐ Отзыв по заказу №{order_id}", f"review_start:{order_id}"))
    if shown < len(orders):
        text += f"\n... и ещё {len(orders) - shown}"
    actions = (confirm_actions + review_actions[:3])[:5]
    await show(user_id, text, reply_markup=my_orders_kb(actions, admin), photo=photo)
    await call.answer()


def reviews_channel():
    return (config.REVIEWS_CHANNEL or "").strip()


async def render_reviews(user_id, offset=0):
    url = (await db.get_setting("reviews_url", None)) or config.REVIEWS_URL or ""
    uname = (await db.get_setting("reviews_username", None)) or config.REVIEWS_USERNAME or ""
    reviews_line = ""
    if url.startswith("http"):
        reviews_line = f'\n\nВсе отзывы: <a href="{url}">{html.escape(uname or "здесь")}</a>'
    header = (
        "<b>Почему стоит выбирать именно нас?</b>\n\n"
        "• Огромный опыт работы.\n"
        "• Низкие цены.\n"
        "• Быстрая выдача товаров."
    )
    text = header + reviews_line
    parts = []
    for r in await db.list_reviews(limit=3):
        # review_id, order_id, username, product_name, price, text, created_at
        parts.append(f"• <b>{html.escape(str(r[2] or 'Покупатель'))}</b> - {html.escape(str(r[3]))}: {html.escape(str(r[5])[:120])}")
        candidate = header + "\n\n<b>Последние отзывы:</b>\n" + "\n".join(parts) + reviews_line
        if len(candidate) > CAPTION_LIMIT - 40:
            parts.pop()
            break
        text = candidate
    await show(user_id, text, reply_markup=reviews_kb(), parse_mode="HTML", no_preview=True, photo=banner("reviews"))


@router.callback_query(F.data == "reviews")
async def cb_reviews(call):
    await render_reviews(call.from_user.id)
    await call.answer()


@router.callback_query(F.data.startswith("reviews:"))
async def cb_reviews_page(call):
    await render_reviews(call.from_user.id)
    await call.answer()


@router.callback_query(F.data == "admin_open")
async def cb_admin_open(call):
    if not is_admin(call.from_user.id):
        await call.answer("Это не для тебя 😉", show_alert=True)
        return
    await show(call.from_user.id, "Админка. Погнали:", reply_markup=admin_menu_kb())
    await call.answer()


@router.message(StateFilter(None), F.text & ~F.text.startswith("/"))
async def forward_support_message(message, state):
    if is_admin(message.from_user.id):
        return
    for admin_id in admin_ids():
        try:
            await bot.send_message(
                admin_id,
                f"✉️ Новое сообщение от @{message.from_user.username or message.from_user.id} "
                f"(id {message.from_user.id}):\n\n{message.text}",
            )
        except Exception:
            pass
    await message.answer("Принял, передал 👌 Скоро отвечу.")



async def resolve_product(product_id):
    """Обычный товар или снимок корзины (product_id < 0). Формат как у db.get_product."""
    if product_id >= 0:
        return await db.get_product(product_id)
    snap = await db.snap_get(-product_id)
    if not snap:
        return None
    return (product_id, snap["name"], "", snap["price"], -1, 1, None, None)


async def answer_text(message, text, reply_markup=None):
    await message.answer(
        text, reply_markup=premium_markup(reply_markup), entities=premium_entities(text),
    )


# ---------------- Корзина ----------------
def cart_text(items):
    if not items:
        return "🛒 Корзина пуста.\n\nДобавь товары из каталога кнопкой «🛒 В корзину»."
    lines = ["🛒 Твоя корзина:", ""]
    total = 0
    for n, (_pid, name, price, qty, _stock, active) in enumerate(items, 1):
        mark = "" if active else " (недоступен)"
        lines.append(f"{n}. {name} × {qty} - {price * qty}{config.CURRENCY}{mark}")
        total += price * qty
    lines += ["", f"Итого: {total}{config.CURRENCY}"]
    return "\n".join(lines)


async def show_cart(user_id):
    items = await db.cart_items(user_id)
    await show(user_id, cart_text(items), reply_markup=cart_kb(items))


@router.callback_query(F.data == "noop")
async def cb_noop(call):
    await call.answer()


@router.callback_query(F.data == "cart")
async def cb_cart(call):
    await show_cart(call.from_user.id)
    await call.answer()


@router.message(Command("cart"))
async def cmd_cart(message):
    await show_cart(message.from_user.id)


@router.callback_query(F.data.startswith("cart_add:"))
async def cb_cart_add(call):
    product_id = int(call.data.split(":")[1])
    p = await db.get_product(product_id)
    if not p or not p[5] or p[4] == 0:
        await call.answer("Товар недоступен", show_alert=True)
        return
    res = await db.cart_add(call.from_user.id, product_id)
    if res == "max_qty":
        await call.answer(f"Максимум {db.CART_MAX_QTY} шт. одного товара", show_alert=True)
    elif res == "max_lines":
        await call.answer(f"В корзине максимум {db.CART_MAX_LINES} разных товаров", show_alert=True)
    else:
        await call.answer("🛒 Добавлено в корзину")


@router.callback_query(F.data.startswith("cart_inc:"))
async def cb_cart_inc(call):
    product_id = int(call.data.split(":")[1])
    p = await db.get_product(product_id)
    in_cart = {row[0]: row[3] for row in await db.cart_items(call.from_user.id)}
    if p and p[4] >= 0 and in_cart.get(product_id, 0) >= p[4]:
        await call.answer("Больше нет в наличии", show_alert=True)
        return
    await db.cart_change(call.from_user.id, product_id, +1)
    await show_cart(call.from_user.id)
    await call.answer()


@router.callback_query(F.data.startswith("cart_dec:"))
async def cb_cart_dec(call):
    await db.cart_change(call.from_user.id, int(call.data.split(":")[1]), -1)
    await show_cart(call.from_user.id)
    await call.answer()


@router.callback_query(F.data == "cart_clear")
async def cb_cart_clear(call):
    await db.cart_clear(call.from_user.id)
    await show_cart(call.from_user.id)
    await call.answer("Корзина очищена")


@router.callback_query(F.data == "cart_checkout")
async def cb_cart_checkout(call, state):
    if not is_admin(call.from_user.id) and not await extras.subscribed(bot, call.from_user.id):
        await bot.send_message(call.from_user.id, extras.sub_text())
        await call.answer()
        return
    user_id = call.from_user.id
    items = await db.cart_items(user_id)
    if not items:
        await show_cart(user_id)
        await call.answer("Корзина пуста", show_alert=True)
        return
    if not is_admin(user_id) and not is_shop_open():
        await call.answer(
            f"Магазин сейчас закрыт, работаем с {config.WORK_HOURS_START}:00 до "
            f"{config.WORK_HOURS_END}:00 по МСК. Загляни в это время 🙂",
            show_alert=True,
        )
        return
    bad = [n for _pid, n, _pr, qty, stock, active in items if not active or stock == 0 or (stock > 0 and qty > stock)]
    if bad:
        for pid, _n, _pr, qty, stock, active in items:
            if not active or stock == 0:
                await db.cart_remove(user_id, pid)
            elif stock > 0 and qty > stock:
                await db.cart_change(user_id, pid, stock - qty)
        await show_cart(user_id)
        await call.answer("Часть товаров закончилась или недоступна - я поправил корзину, проверь и оформи ещё раз", show_alert=True)
        return
    total = sum(price * qty for _pid, _n, price, qty, _s, _a in items)
    name = "🛒 " + ", ".join(f"{n} ×{qty}" if qty > 1 else n for _pid, n, _pr, qty, _s, _a in items)
    name = name if len(name) <= 180 else name[:179] + "…"
    snap_id = await db.snap_create(
        user_id, name, total, [(pid, n, price, qty) for pid, n, price, qty, _s, _a in items],
    )
    await state.clear()
    await state.update_data(product_id=-snap_id)
    await state.set_state(Purchase.notice)
    await show_pay_notice(user_id, name, total)
    await call.answer()


# ---------------- Профиль и очередь ----------------
def queue_text(total, mine, pending=None):
    lines = [f"🕒 Всего в очереди заказов: {total}"]
    for order_id, name, pos in mine:
        if pos == 1:
            lines.append(f"\n№{order_id} «{name}»: ты первый, выдаём прямо сейчас 🚀")
        else:
            lines.append(f"\n№{order_id} «{name}»: ты {pos}-й, перед тобой {pos - 1}")
    for order_id, name in (pending or []):
        lines.append(f"\n№{order_id} «{name}»: ждёт подтверждения оплаты ⏳")
    if not mine and not pending:
        lines.append("\nУ тебя сейчас нет заказов в очереди.")
    return "\n".join(lines)


async def build_queue_text(user_id, with_pending=False):
    pending = await db.user_pending_orders(user_id) if with_pending else None
    return queue_text(await db.queue_total(), await db.user_queue(user_id), pending)


async def build_profile_text(user_id):
    count, spent = await db.user_profile_stats(user_id)
    mine = await db.user_queue(user_id)
    text = (
        "👤 Твой профиль:\n\n"
        f"• Количество заказов: {count}\n"
        f"• Потрачено: {spent}{config.CURRENCY}\n"
        f"• Заказов в очереди: {len(mine)}"
    )
    if mine:
        text += f" (ближайший - {mine[0][2]}-й)"
    return text


@router.callback_query(F.data == "profile")
async def cb_profile(call):
    await show(call.from_user.id, await build_profile_text(call.from_user.id),
               reply_markup=profile_kb(), photo=banner("profile"))
    await call.answer()


@router.message(Command("profile"))
async def cmd_profile(message):
    await show(message.from_user.id, await build_profile_text(message.from_user.id),
               reply_markup=profile_kb(), photo=banner("profile"))


@router.callback_query(F.data == "queue")
async def cb_queue(call):
    await show(call.from_user.id, await build_queue_text(call.from_user.id, with_pending=True),
               reply_markup=queue_kb())
    await call.answer("Обновлено")


@router.message(Command("queue"))
async def cmd_queue(message):
    await answer_text(message, await build_queue_text(message.from_user.id))


@router.message(Command("orders"))
async def cmd_orders(message):
    user_id = message.from_user.id
    orders = await db.user_orders_ext(user_id, limit=5)
    if not orders:
        await answer_text(message, "Пока пусто - ты ещё ничего не покупал(а) 🙂")
        return
    queue = {oid: pos for oid, _n, pos in await db.user_queue(user_id)}
    lines = ["🧾 Твои последние заказы:", ""]
    for order_id, name, price, _created, status, delivered, _reviewed in orders:
        label = order_status_label(status, delivered)
        if order_id in queue:
            label += f", в очереди {queue[order_id]}-й"
        lines.append(f"№{order_id} - {name} ({price}{config.CURRENCY}) - {label}")
    await answer_text(message, "\n".join(lines))


@router.callback_query(F.data == "catalog")
async def cb_catalog(call):
    await show(call.from_user.id, "🛍 Каталог - выбери игру:", reply_markup=game_menu_kb(), photo=game_photo())
    await call.answer()


@router.callback_query(F.data.startswith("game:"))
async def cb_game(call):
    game = call.data.split(":", 1)[1]
    categories = await db.list_categories(game=game, active_only=True)
    game_label = GAME_LABELS.get(game, game)
    if not categories:
        await show(
            call.from_user.id,
            f"{game_label}\n\nРаздел пока пустой, скоро подвезём товары 👀",
            reply_markup=clash_placeholder_kb(),
        )
        await call.answer()
        return
    await show(call.from_user.id, f"{game_label} - выбери раздел:", reply_markup=sections_kb(categories, game))
    await call.answer()


@router.callback_query(F.data.startswith("section:"))
async def cb_section(call):
    category = call.data.split(":", 1)[1]
    cat = await db.get_category(category)
    game = cat[1] if cat else "bs"
    label = cat[2] if cat else "Раздел"
    products = await db.list_products(category=category)
    categories = await db.list_categories(game=game, active_only=True)
    if not products:
        await show(
            call.from_user.id, f"{label} - пока пусто, скоро подвезём 🙁",
            reply_markup=sections_kb(categories, game),
        )
        await call.answer()
        return
    short = [(p[0], p[1], p[3]) for p in products]
    await show(call.from_user.id, f"{label}:", reply_markup=catalog_kb(short, back_cb=f"game:{game}"))
    await call.answer()


@router.callback_query(F.data.startswith("product:"))
async def cb_product(call):
    product_id = int(call.data.split(":")[1])
    p = await db.get_product(product_id)
    if not p or not p[5]:
        await call.answer("Товар недоступен", show_alert=True)
        return
    _, name, desc, price, stock, _, photo, category = p
    stock_text = "неограничено" if stock < 0 else f"{stock} шт."
    text = f"<b>{name}</b>\n{desc or ''}\n\nЦена: {price}{config.CURRENCY}\nОстаток: {stock_text}"
    display_photo = photo if photo else welcome_photo()
    back_cb = f"section:{category}" if category else "catalog"
    admin = is_admin(call.from_user.id)
    await show(
        call.from_user.id, text,
        reply_markup=product_kb(product_id, back_cb=back_cb, show_settings=admin),
        photo=display_photo, parse_mode="HTML",
    )
    await call.answer()


async def pay_urls():
    urls = {}
    for key in ("account_check", "terms", "privacy", "support"):
        val = await db.get_setting(f"doc_{key}")
        if val and val.strip().lower().startswith("http"):
            urls[key] = val.strip()
    return urls


def build_pay_notice_text(urls):
    def link(key, label):
        u = urls.get(key)
        return f'<a href="{html.escape(u, quote=True)}">{label}</a>' if u else label

    return (
        "❗️ <b>Перед покупкой обязательно проверьте</b> ❗️:\n"
        f"• Можно ли донатить на ваш аккаунт - {link('account_check', 'проверка аккаунта')}.\n\n"
        "По желанию можете ознакомиться:\n"
        f"• {link('terms', 'Пользовательское соглашение')}.\n"
        f"• {link('privacy', 'Политика конфиденциальности')}.\n\n"
        "⚠️ Шанс на откат доната составляет 15%."
    )


@router.callback_query(F.data.startswith("buy:"))
async def cb_buy(call, state):
    if not is_admin(call.from_user.id) and not await extras.subscribed(bot, call.from_user.id):
        await bot.send_message(call.from_user.id, extras.sub_text())
        await call.answer()
        return
    product_id = int(call.data.split(":")[1])
    p = await db.get_product(product_id)
    if not p or not p[5]:
        await call.answer("Товар недоступен", show_alert=True)
        return
    _, name, desc, price, stock, _, photo, category = p
    if stock == 0:
        await call.answer("Товара нет в наличии", show_alert=True)
        return
    if not is_admin(call.from_user.id) and not is_shop_open():
        await call.answer(
            f"Магазин сейчас закрыт, работаем с {config.WORK_HOURS_START}:00 до "
            f"{config.WORK_HOURS_END}:00 по МСК. Загляни в это время 🙂",
            show_alert=True,
        )
        return

    await state.clear()
    await state.update_data(product_id=product_id)
    await state.set_state(Purchase.notice)
    await show_pay_notice(call.from_user.id, name, price)
    await call.answer()


async def show_pay_notice(user_id, name, price):
    urls = await pay_urls()
    await show(
        user_id,
        f"🧾 «{html.escape(name)}» - {price}{config.CURRENCY}\n\n{build_pay_notice_text(urls)}",
        reply_markup=pay_notice_kb(urls),
        parse_mode="HTML",
        no_preview=True,
    )


@router.callback_query(F.data == "pay_notice_back", StateFilter(Purchase.notice))
async def cb_pay_notice_back(call, state):
    data = await state.get_data()
    p = await resolve_product(data["product_id"])
    if not p:
        await call.answer("Товар недоступен", show_alert=True)
        return
    await show_pay_notice(call.from_user.id, p[1], p[3])
    await call.answer()


@router.callback_query(F.data == "pay_continue", StateFilter(Purchase.notice))
async def cb_pay_continue(call, state):
    data = await state.get_data()
    p = await resolve_product(data["product_id"])
    if not p or not p[5]:
        await call.answer("Товар недоступен", show_alert=True)
        return
    await state.set_state(Purchase.promocode)
    await show(
        call.from_user.id,
        f"Есть промокод на скидку? Введи его текстом, или жми «Без промокода».",
        reply_markup=purchase_promo_kb(),
    )
    await call.answer()


def apply_discount(price, promo):
    _, discount_type, value, _ = promo
    if discount_type == "percent":
        return max(round(price * (100 - value) / 100), 0)
    return max(price - value, 0)


def stars_for_price(rub):
    return max(math.ceil(rub / config.STARS_TO_RUB), 1)


async def available_pay_methods():
    methods = []
    if (await db.get_setting("pay_stars_on", "1")) == "1":
        methods.append(("stars", PAY_METHODS["stars"]))
    if await db.get_setting("pay_crypto_url"):
        methods.append(("crypto", PAY_METHODS["crypto"]))
    if await db.get_setting("pay_sbp_url"):
        methods.append(("sbp", PAY_METHODS["sbp"]))
    methods.extend(platega.methods())
    return methods


async def go_to_methods(user_id, state, promo=None):
    data = await state.get_data()
    p = await resolve_product(data["product_id"])
    if not p or not p[5]:
        await state.clear()
        await show(user_id, "Этот товар уже недоступен 🙁", reply_markup=main_menu_kb(is_admin(user_id)))
        return