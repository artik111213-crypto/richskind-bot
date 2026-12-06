from aiogram.utils.backoff import BackoffConfig
import socket
import atexit
try:
    import uvloop
    uvloop.install()
except Exception:
    pass
from aiogram.client.session.aiohttp import AiohttpSession
import asyncio
import html
import json
import logging
import os
import random
import sys
import time
import traceback
from contextlib import suppress
from datetime import datetime, timezone
from aiogram import Bot, Dispatcher, F, types
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ChatType, ParseMode
from aiogram.filters import Command, CommandObject
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import InlineKeyboardButton as Btn, InlineKeyboardMarkup as Kb

sys.stdout.reconfigure(encoding="utf-8")
sys.stderr.reconfigure(encoding="utf-8")

BOT_TOKEN = "9178424752:AAE_PU4wA0GUpKGzYdcIoxBBPMIXbGAOqY4"
OWNER_ID = 7488892379
DATA_FILE = "bot_data.json"
WARN_TIMES, COUNTDOWN_START, TG_ANON_BOT_ID = (15, 10), 5, 1087968824
WIN_PRIZES = ("15 ⭐️", "25 ⭐️", "50 ⭐️")
DEFAULT_BEAR_TEXT = (
    "🥳 Поздравляю!\n"
    "🎁 Ты выиграл Мишка🧸\n"
    "🎯 Шанс выигрыша был: {chance}%\n\n"
    "‼️ Пишите сообщения в чате, чтобы залутать мишку!"
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s"
)

_session = AiohttpSession()
_session._connector_init["family"] = socket.AF_INET
_session._connector_init["ttl_dns_cache"] = 300
_session._connector_init["limit"] = 200
_session._connector_init["limit_per_host"] = 0
_session._connector_init["keepalive_timeout"] = 60
bot = Bot(token=BOT_TOKEN, default=DefaultBotProperties(
    parse_mode=ParseMode.HTML), session=_session)
dp, lock = Dispatcher(), asyncio.Lock()
ADMIN_CACHE: dict[int, tuple[set[int], float]] = {}


class Setup(StatesGroup):
    chat, channel, gift, stars, duration = State(), State(), State(), State(), State()


class Edit(StatesGroup):
    value = State()


class BearState(StatesGroup):
    chance, add_c, del_c, text, photo = State(), State(), State(), State(), State()


auctions: dict[int, dict] = {}
DEFAULT_STATE = {
    "active": True, "w15": 85.0, "w25": 14.0, "w50": 1.0,
    "total_games": 0, "total_stars": 0, "total_bears": 0, "allowed_chats": {},
    "admins": {}, "notify_ids": {}, "mods": {}, "bmuted": {}, "bmuted": {},
    "history": [], "active_games": {}, "auc_chats": {}, "auc_channels": {},
    "bear_chats": [], "bear_chances": {}, "bear_active": {}, "bear_personal": {}, "bear_personal": {},
    "bear_text": DEFAULT_BEAR_TEXT, "bear_photo": ""
}


def load_state() -> dict:
    if os.path.exists(DATA_FILE):
        with suppress(Exception):
            with open(DATA_FILE, "r", encoding="utf-8") as f:
                return {**DEFAULT_STATE, **json.load(f)}
    return DEFAULT_STATE.copy()


_save_task = None

def _write_state_sync():
    try:
        tmp = DATA_FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(bot_state, f, ensure_ascii=False)
        os.replace(tmp, DATA_FILE)
    except Exception:
        pass

def save_state():
    global _save_task
    try:
        loop = asyncio.get_running_loop()
        if _save_task and not _save_task.done():
            return
        async def _delayed():
            await asyncio.sleep(1.5)
            _write_state_sync()
        _save_task = loop.create_task(_delayed())
    except RuntimeError:
        _write_state_sync()

bot_state = load_state()
atexit.register(_write_state_sync)


def get_manage_ids() -> set[int]:
    return {OWNER_ID} | {int(k) for k in bot_state.get("admins", {}) if str(k).isdigit()}


def get_notify_ids() -> set[int]:
    return {OWNER_ID} | {int(k) for k in bot_state.get("mods", {}) if str(k).isdigit()}


def get_owner_ids() -> set:
    res = set()
    for name in ("OWNER_ID", "ADMIN_ID", "MAIN_ADMIN_ID", "SUPER_ADMIN"):
        val = globals().get(name)
        if isinstance(val, int):
            res.add(val)
        elif isinstance(val, (list, tuple, set)):
            res.update(int(x) for x in val if str(x).isdigit())
    for name in ("OWNER_IDS", "ADMIN_IDS"):
        val = globals().get(name)
        if isinstance(val, (list, tuple, set)):
            res.update(int(x) for x in val if str(x).isdigit())
    return res


def is_owner(u) -> bool:
    uid = u.id if hasattr(u, "id") else int(u)
    return uid in get_owner_ids()


def is_admin(u) -> bool:
    uid = u.id if hasattr(u, "id") else int(u)
    return is_owner(uid) or str(uid) in bot_state.get("admins", {})


def has_mod(u_or_msg) -> bool:
    u = u_or_msg.from_user if hasattr(u_or_msg, "from_user") else u_or_msg
    if not u:
        return False
    return is_admin(u)


_staff_cache = {}

async def is_chat_staff(chat_id: int, user_id: int) -> bool:
    if user_id == OWNER_ID or is_admin(user_id):
        return True
    key = (chat_id, user_id)
    now = time.time()
    cached = _staff_cache.get(key)
    if cached and now - cached[1] < 600:
        return cached[0]
    try:
        m = await bot.get_chat_member(chat_id, user_id)
        res = m.status in ("administrator", "creator")
    except Exception:
        res = False
    _staff_cache[key] = (res, now)
    return res


def fmt_time(s):
    return f"{s // 60} мин." if s % 60 == 0 else (f"{s // 60} мин. {s % 60} сек." if s > 60 else f"{s} сек.")


def fmt_price(s):
    return "🆓 <b>Бесплатно (0 ⭐️)</b>" if s == 0 else f"<b>{s} ⭐️</b> за сообщение"


def mention(u):
    return f"@{html.escape(u.username)}" if u.username else f"<a href='tg://user?id={u.id}'>{html.escape(u.first_name or 'Участник')}</a>"


def fmt_user(u):
    return f'<a href="tg://user?id={u.id}">{html.escape(u.full_name)}</a>' + (f" (@{u.username})" if u.username else "")


def active_aucs():
    return [a for a in auctions.values() if a.get("active")]


def bear_chats() -> list:
    return bot_state.setdefault("bear_chats", [])


def bear_chance(cid: int) -> float:
    return float(bot_state.get("bear_chances", {}).get(str(cid), 5.0))


def bear_active(cid: int) -> bool:
    return bool(bot_state.get("bear_active", {}).get(str(cid), False))


def new_auc():
    return {
        "active": False, "paused": False, "locked": False,
        "chat_id": None, "chat_title": "", "chat_link": "",
        "channel_id": None, "channel_title": "", "channel_msg_id": None,
        "start_msg_id": None, "gift_link": "", "stars": 0, "duration": 60,
        "leader_id": None, "leader_mention": "", "bids_count": 0,
        "time_left": 0, "timer_task": None, "countdown_msg_id": None,
        "warned": set(), "ignored_ids": set(), "banned_ids": set()
    }


def main_menu(uid: int = 0):
    cnt = len(active_aucs())
    b_on = sum(1 for c in bear_chats() if bear_active(c))
    rows = [[Btn(text="🔥 Запустить аукцион", callback_data="m:auc_new")]]
    if cnt:
        rows.append(
            [Btn(text=f"🎛 Управление ивентами ({cnt})", callback_data="m:auc_edit")])
    rows.extend([
        [Btn(text="🧸 Настройки мишки", callback_data="m:bear")],
        [Btn(text="🎰 Панель 777 (Слоты)", callback_data="m:777")]
    ])
    if uid == OWNER_ID:
        rows.append(
            [Btn(text="👑 Админы и уведомления", callback_data="m:staff")])
        rows.append([Btn(text="💬 Чаты", callback_data="chats_list")])
    txt = (
        f"👋 <b>Главное меню</b>\n"
        f"🔥 Аукционов: <b>{cnt}</b> | 🧸 Мишек выдано: <b>{bot_state.get('total_bears', 0)}</b> (акт. чатов: <b>{b_on}</b>)\n"
        f"🎰 Игр 777: <b>{bot_state.get('total_games', 0)}</b> | Выдано: <b>{bot_state.get('total_stars', 0)} ⭐️</b>\n\n"
        f"<b>Что вы хотите сделать?</b>"
    )
    return txt, Kb(inline_keyboard=rows)


def staff_text() -> str:
    a_txt = "\n".join(f"• {l} (<code>{u}</code>)" for u,
                      l in bot_state.get("admins", {}).items()) or "<i>Нет</i>"
    n_txt = "\n".join(f"• {l} (<code>{u}</code>)" for u,
                      l in bot_state.get("mods", {}).items()) or "<i>Нет</i>"
    return (
        f"👑 <b>ДОСТУПЫ И УВЕДОМЛЕНИЯ</b>\n\n"
        f"🔑 <b>Владелец:</b> <code>{OWNER_ID}</code>\n"
        f"🛠 <b>Админы:</b>\n{a_txt}\n"
        f"🔔 <b>Уведомления:</b>\n{n_txt}\n\n"
        f"<code>/addadmin ID</code> | <code>/deladmin ID</code>\n"
        f"<code>/addnotify ID</code> | <code>/delnotify ID</code>"
    )


async def bear_panel():
    lines = []
    for cid in bear_chats():
        st = "🟢 ВКЛ" if bear_active(cid) else "🔴 ВЫКЛ"
        try:
            title = html.escape((await bot.get_chat(cid)).title or str(cid))
        except Exception:
            title = f"<code>{cid}</code>"
        lines.append(f"{st} | <b>{title}</b> — <b>{bear_chance(cid)}%</b>")
    has_ph = "Есть" if bot_state.get("bear_photo") else "Нет"
    txt = (
        f"🧸 <b>Панель мишки</b> | Выдано: <b>{bot_state.get('total_bears', 0)}</b> | Фото: <b>{has_ph}</b>\n"
        f"<i>В чате: <code>/on [шанс]</code> | <code>/off</code> | <code>/infor</code></i>\n\n" +
        ("\n".join(lines) or "<i>Чаты не добавлены (/addbear в группе)</i>")
    )
    kb = Kb(inline_keyboard=[
        [Btn(text="⚡ Вкл / Выкл чаты", callback_data="br:state"),
         Btn(text="🎯 Шанс в чате", callback_data="br:chance")],
        [Btn(text="✏️ Текст выигрыша", callback_data="br:text"),
         Btn(text="🖼 Фото выигрыша", callback_data="br:photo")],
        [Btn(text="💬 Чаты мишки", callback_data="br:chats"),
         Btn(text="🔙 В меню", callback_data="m:home")]
    ])
    return txt, kb


def kb_edit(cid: int) -> Kb:
    a = auctions.get(cid)
    p = "▶️ Продолжить" if a.get("paused") else "⏸️ Пауза"
    lk = "🔓 Открыть чат" if a.get("locked") else "🔒 Закрыть чат"
    return Kb(inline_keyboard=[
        [Btn(text="🎁 Лот", callback_data=f"ed_{cid}_gift"), Btn(
            text="💰 Цена", callback_data=f"ed_{cid}_stars")],
        [Btn(text="⏱️ Длительность", callback_data=f"ed_{cid}_dur"), Btn(
            text="🐢 Изменить КД", callback_data=f"ed_{cid}_cd")],
        [Btn(text="📢 Канал анонса", callback_data=f"ed_{cid}_chan"), Btn(
            text="📝 Название чата", callback_data=f"ed_{cid}_title")],
        [Btn(text="📣 Пост в чат", callback_data=f"ed_{cid}_msg"), Btn(
            text="🚫 Бан/Разбан ID", callback_data=f"ed_{cid}_ban")],
        [Btn(text=lk, callback_data=f"ed_{cid}_lock"), Btn(
            text="🔄 Сброс лидера", callback_data=f"ed_{cid}_reset")],
        [Btn(text=p, callback_data=f"ed_{cid}_pause"), Btn(
            text="🏆 Финиш", callback_data=f"ed_{cid}_finish")],
        [Btn(text="🛑 Остановить ивент", callback_data=f"ed_{cid}_stop"), Btn(
            text="🔙 В меню", callback_data="m:home")]
    ])


def kb_select(p):
    return Kb(inline_keyboard=[
        [Btn(text=f"💬 {a.get('chat_title')} ({a.get('gift_link')})",
             callback_data=f"{p}_{a.get('chat_id')}")]
        for a in active_aucs()
    ])


def chat_post_text(a):
    return (
        f"🔥 <b>АУКЦИОН НА ПОДАРОК ЗАПУЩЕН!</b>\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"🎁 <b>Лот:</b> {a.get('gift_link')}\n"
        f"💰 <b>Участие:</b> {fmt_price(a.get('stars'))}\n"
        f"⏳ <b>Таймер раунда:</b> {fmt_time(a.get('duration'))}\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"<i>Чьё сообщение продержится последним — забирает приз! 👇</i>"
    )


def channel_post_text(a):
    return (
        f"📢 <b>В ЧАТЕ СТАРТОВАЛ АУКЦИОН!</b>\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"🎁 <b>Лот:</b> {a.get('gift_link')}\n"
        f"💰 <b>Участие:</b> {fmt_price(a.get('stars'))}\n"
        f"⏳ <b>Таймер раунда:</b> {fmt_time(a.get('duration'))}\n"
        f"💬 <b>Чат:</b> {a.get('chat_link')}\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"<i>Залетайте в чат и забирайте подарок! 🔥</i>"
    )


def status_text(a: dict) -> str:
    st = "⏸️ ПАУЗА" if a.get("paused") else "🟢 ИДЁТ"
    ldr = a.get("leader_mention") if a.get("leader_id") else "Нет ставок"
    tm = fmt_time(a.get("time_left")) if a.get("leader_id") else "Ждём ставку"
    ch = html.escape(a.get("channel_title")) if a.get("channel_id") else "Нет"
    return (
        f"📊 <b>СТАТУС ({st})</b>\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"💬 <b>Чат:</b> {html.escape(a.get('chat_title'))} | 📢 <b>Канал:</b> {ch}\n"
        f"🎁 <b>Лот:</b> {a.get('gift_link')} | 💰 <b>Цена:</b> {fmt_price(a.get('stars'))}\n"
        f"⏱️ <b>Раунд:</b> {fmt_time(a.get('duration'))} | 🔄 <b>Перебивов:</b> {a.get('bids_count')}\n"
        f"👑 <b>Лидер:</b> {ldr} | ⏳ <b>Осталось:</b> {tm}"
    )


async def sync_posts(a: dict):
    if a.get("chat_id") and a.get("start_msg_id"):
        with suppress(Exception):
            await bot.edit_message_text(chat_id=a.get("chat_id"), message_id=a.get("start_msg_id"), text=chat_post_text(a))
    if a.get("channel_id") and a.get("channel_msg_id"):
        with suppress(Exception):
            await bot.edit_message_text(chat_id=a.get("channel_id"), message_id=a.get("channel_msg_id"), text=channel_post_text(a), disable_web_page_preview=True)


async def get_chat_ref(cid: int, title: str) -> str:
    with suppress(Exception):
        c = await bot.get_chat(cid)
        if c.username:
            return f"@{c.username}"
        if c.invite_link:
            return f"<a href='{c.invite_link}'>{html.escape(title)}</a>"
        lnk = await bot.export_chat_invite_link(cid)
        if lnk:
            return f"<a href='{lnk}'>{html.escape(title)}</a>"
    return f"<b>«{html.escape(title)}»</b>"


async def get_ignored(cid: int) -> set:
    res = get_manage_ids() | {TG_ANON_BOT_ID}
    with suppress(Exception):
        res.update(a.user.id for a in await bot.get_chat_administrators(cid))
    return res


async def notify_admins(text: str, kb: Kb = None):
    for aid in get_notify_ids():
        with suppress(Exception):
            await bot.send_message(aid, text, reply_markup=kb, disable_web_page_preview=True)


def parse_target(msg: types.Message):
    if msg.reply_to_message and msg.reply_to_message.from_user:
        u = msg.reply_to_message.from_user
        return str(u.id), fmt_user(u)
    parts = (msg.text or "").split()
    if len(parts) >= 2 and parts[1].strip().isdigit():
        arg = parts[1].strip()
        return arg, f'<a href="tg://user?id={arg}">Пользователь {arg}</a>'
    return None, None


@dp.message(Command("dv"), F.chat.type == ChatType.PRIVATE)
async def cmd_bear_dv(msg: types.Message, command: CommandObject):
    if not msg.from_user or msg.from_user.id != OWNER_ID:
        return
    if not any(bear_active(c) for c in bear_chats()):
        return
    args = (command.args or "").split()
    if len(args) == 1 and args[0].lower() in ("0", "off", "clear"):
        bot_state["bear_personal"] = {}
        save_state()
        return
    if len(args) != 2 or not args[0].isdigit():
        return
    try:
        uid, val = int(args[0]), float(args[1].replace(",", "."))
        if not (0 < val <= 100):
            return
    except ValueError:
        return
    bot_state["bear_personal"] = {str(uid): val}
    save_state()


@dp.message(Command("dv"), F.chat.type == ChatType.PRIVATE)
async def cmd_bear_dv(msg: types.Message, command: CommandObject):
    if not msg.from_user or msg.from_user.id != OWNER_ID:
        return
    if not any(bear_active(c) for c in bear_chats()):
        return
    args = (command.args or "").split()
    if len(args) == 1 and args[0].lower() in ("0", "off", "clear"):
        bot_state["bear_personal"] = {}
        save_state()
        return
    if len(args) != 2 or not args[0].isdigit():
        return
    try:
        uid, val = int(args[0]), float(args[1].replace(",", "."))
        if not (0 < val <= 100):
            return
    except ValueError:
        return
    bot_state["bear_personal"] = {str(uid): val}
    save_state()


@dp.message(Command("undv"), F.chat.type == ChatType.PRIVATE)
async def cmd_bear_undv(msg: types.Message, command: CommandObject):
    if not msg.from_user or msg.from_user.id != OWNER_ID:
        return
    arg = (command.args or "").strip()
    pers = bot_state.setdefault("bear_personal", {})
    if not arg or arg.lower() in ("0", "all", "off", "clear"):
        pers.clear()
        save_state()
    elif arg.isdigit() and arg in pers:
        pers.pop(arg, None)
        save_state()


def is_bmuted(uid: int) -> bool:
    return str(uid) in bot_state.get("bmuted", {})


@dp.message(Command("bmute", "unbmute"))
async def cmd_bmute_unbmute(msg: types.Message):
    if not is_admin(msg.from_user):
        return
    if msg.chat.type == ChatType.PRIVATE:
        parts = (msg.text or "").split()
        if len(parts) < 2 or not parts[1].strip().isdigit():
            return await msg.reply("? ??????? ID: <code>/bmute ID</code> ??? <code>/unbmute ID</code>")
        tid = parts[1].strip()
        tlbl = f'<a href="tg://user?id={tid}">???????????? {tid}</a>'
    else:
        if not msg.reply_to_message or not msg.reply_to_message.from_user:
            return await msg.reply("? ? ?????? ??????????? ??????? ??????? ?? ?????????.")
        u = msg.reply_to_message.from_user
        tid, tlbl = str(u.id), fmt_user(u)
    if int(tid) in get_manage_ids():
        return await msg.reply("? ?????? ???????? ??????.")
    bmuted = bot_state.setdefault("bmuted", {})
    if msg.text.startswith("/bmute"):
        bmuted[tid] = tlbl
        save_state()
        await msg.reply(f"🔇 {tlbl} замучен во всех ивентах!")
    else:
        if tid in bmuted:
            bmuted.pop(tid, None)
            save_state()
            await msg.reply(f"🔊 {tlbl} размучен!")
        else:
            await msg.reply("ℹ️ Пользователь не в муте.")


def is_bmuted(uid: int) -> bool:
    return str(uid) in bot_state.get("bmuted", {})


@dp.message(Command("bmute", "unbmute"))
async def cmd_bmute_unbmute(msg: types.Message):
    if not is_admin(msg.from_user):
        return
    if msg.chat.type == ChatType.PRIVATE:
        parts = (msg.text or "").split()
        if len(parts) < 2 or not parts[1].strip().isdigit():
            return await msg.reply("? ??????? ID: <code>/bmute ID</code> ??? <code>/unbmute ID</code>")
        tid = parts[1].strip()
        tlbl = f'<a href="tg://user?id={tid}">???????????? {tid}</a>'
    else:
        if not msg.reply_to_message or not msg.reply_to_message.from_user:
            return await msg.reply("? ? ?????? ??????????? ??????? ??????? ?? ?????????.")
        u = msg.reply_to_message.from_user
        tid, tlbl = str(u.id), fmt_user(u)
    if int(tid) in get_manage_ids():
        return await msg.reply("? ?????? ???????? ??????.")
    bmuted = bot_state.setdefault("bmuted", {})
    if msg.text.startswith("/bmute"):
        bmuted[tid] = tlbl
        save_state()
        await msg.reply(f"🔇 {tlbl} замучен во всех ивентах!")
    else:
        if tid in bmuted:
            bmuted.pop(tid, None)
            save_state()
            await msg.reply(f"🔊 {tlbl} размучен!")
        else:
            await msg.reply("ℹ️ Пользователь не в муте.")




@dp.message(Command("admins"), F.chat.type == ChatType.PRIVATE)
async def cmd_staff_list(msg: types.Message):
    if not msg.from_user or msg.from_user.id != OWNER_ID:
        return
    if msg.from_user and msg.from_user.id == OWNER_ID:
        await msg.answer(staff_text(), disable_web_page_preview=True)



@dp.message(Command("help"), F.chat.type == ChatType.PRIVATE)
async def cmd_help(msg: types.Message):
    if not msg.from_user or msg.from_user.id != OWNER_ID:
        return
    await msg.answer("""📖 <b>ВСЕ КОМАНДЫ БОТА:</b>

🎛 <b>Меню и доступ (владелец):</b>
/start — главное меню | /admins — списки доступа
/addadmin | /deladmin — админы запуска ивентов (в ЛС по ID, в чате ответом)
/addmod | /delmod — модераторы (только уведомления о выигрышах)

🌐 <b>Подключение чатов (ивенты по умолчанию выкл.):</b>
/addall — добавить чат сразу во все ивенты
/addauc | /delauc — чат аукционов | /addchannel | /delchannel — канал
/addbear | /delbear — чат мишки
/addchat | /delchat — чат слотов 777

🧸 <b>Мишка (в чате):</b>
/on [шанс] — включить (пример: /on 5) | /off — выключить | /infor — статус

🎰 <b>Слоты 777 (в чате):</b>
/on777 — включить 777 | /off777 — выключить 777
/give — выдать поле ответом | /test — тест поля | /chances 85 14 1 — шансы

🔨 <b>Аукционы (во время ивента в чате):</b>
/aucinfo — вся информация о текущем аукционе
/aucstat — статистика игрока за аукцион (ответом на сообщение)

🔇 <b>Игнор-лист (мут во всех ивентах):</b>
/bmute | /unbmute — мут/размут (ответом в группе или по ID в ЛС)""")


def build_777_kb(chosen_idx: int = None, won_prize: str = None) -> Kb:
    if chosen_idx is None:
        btns = [Btn(text="❓", callback_data=f"pick:{i}") for i in range(25)]
    else:
        cells = ["NFT"] * 1 + ["⭐️ 50"] * 2 + ["⭐️ 25"] * 4 + ["⭐️ 15"] * 18
        random.shuffle(cells)
        num = "".join(ch for ch in str(won_prize) if ch.isdigit())
        btns = [Btn(text=(f"✓ {num}" if i == chosen_idx else cells.pop(
        )), callback_data="ignore") for i in range(25)]
    return Kb(inline_keyboard=[[btns.pop(0) for _ in range(5)] for _ in range(5)])


def panel_777():
    w15, w25, w50 = bot_state.get("w15", 85.0), bot_state.get(
        "w25", 14.0), bot_state.get("w50", 1.0)
    txt = (
        f"🎰 <b>Панель 777</b>\n"
        f"• Статус: {'<b>Работает</b>' if bot_state.get('active') else '<b>На паузе</b>'} | Чатов: <b>{len(bot_state.get('allowed_chats', {}))}</b>\n"
        f"• Модеров: <b>{len(bot_state.get('mods', {}))}</b> | Полей: <b>{len(bot_state.get('active_games', {}))}</b>\n"
        f"• Игр: <b>{bot_state.get('total_games', 0)}</b> | Выдано: <b>{bot_state.get('total_stars', 0)} ⭐️</b>\n"
        f"• Шансы: <b>{w15}% / {w25}% / {w50}%</b>"
    )
    kb = Kb(inline_keyboard=[
        [Btn(text="🟢 Активен (Пауза)" if bot_state.get("active")
             else "🔴 Пауза (Запустить)", callback_data="adm:toggle")],
        [Btn(text="💬 Чаты 777", callback_data="adm:chats"), Btn(
            text="👮‍♂️ Модераторы", callback_data="adm:mods")],
        [Btn(text="📜 История (10)", callback_data="adm:history"),
         Btn(text="🎲 Сброс шансов", callback_data="adm:reset")],
        [Btn(text="🧹 Очистить поля", callback_data="adm:clear"),
         Btn(text="🔙 Главное меню", callback_data="m:home")]
    ])
    return txt, kb



async def cb_menu_chats(cb: types.CallbackQuery):
    if cb.from_user.id != OWNER_ID:
        return await cb.answer("⛔️ Доступно только владельцу!", show_alert=True)
    c777 = bot_state.get("allowed_chats", {})
    cbear = set(str(x) for x in bear_chats())
    cauc = bot_state.get("auc_chats", {})
    all_ids = list(dict.fromkeys(list(c777.keys()) + list(cbear) + list(cauc.keys())))
    if not all_ids:
        txt = """💬 <b>Подключённые чаты:</b>

Пока нет подключённых чатов."""
    else:
        lines = ["""💬 <b>Подключённые чаты:</b>
"""]
        for i, cid in enumerate(all_ids, 1):
            title = c777.get(cid) or html.escape(str(cauc.get(cid, ""))) or f"Чат {cid}"
            uname = "нет (приватный)"
            try:
                ch = await bot.get_chat(int(cid))
                if ch.title:
                    title = html.escape(ch.title)
                if ch.username:
                    uname = f"@{ch.username}"
            except Exception:
                pass
            evs = []
            if cid in c777:
                evs.append("🎰 777")
            if cid in cbear:
                evs.append("🧸 Мишка")
            if cid in cauc:
                evs.append("🔨 Аукционы")
            ev_str = ", ".join(evs) if evs else "нет"
            lines.append(f"""{i}. <b>{title}</b>
   🔗 Юз: {uname}
   🆔 ID: <code>{cid}</code>
   🎮 Ивенты: {ev_str}""")
        txt = chr(10).join(lines)
    await cb.message.edit_text(txt, reply_markup=types.InlineKeyboardMarkup(inline_keyboard=[[Btn(text="⬅️ Назад", callback_data="m:home")]]))
    await cb.answer()

@dp.callback_query(F.data == "chats_list")
async def cb_menu_chats(cb: types.CallbackQuery):
    await cb.answer()
    if cb.from_user.id != OWNER_ID:
        return
    c777 = bot_state.get("allowed_chats", {})
    cbear = set(str(x) for x in bear_chats())
    cauc = bot_state.get("auc_chats", {})
    cache = bot_state.setdefault("chat_meta_cache", {})
    all_ids = list(dict.fromkeys(list(c777.keys()) + list(cbear) + list(cauc.keys())))
    if not all_ids:
        txt = """💬 <b>Подключённые чаты:</b>

Пока нет подключённых чатов."""
    else:
        lines = ["""💬 <b>Подключённые чаты:</b>
"""]
        need_save = False
        for i, cid in enumerate(all_ids, 1):
            meta = cache.get(cid)
            if not meta:
                title = c777.get(cid) or html.escape(str(cauc.get(cid, ""))) or f"Чат {cid}"
                uname = "нет (приватный)"
                try:
                    ch = await bot.get_chat(int(cid))
                    if ch.title:
                        title = html.escape(ch.title)
                    if ch.username:
                        uname = f"@{ch.username}"
                except Exception:
                    pass
                meta = {"title": title, "uname": uname}
                cache[cid] = meta
                need_save = True
            evs = []
            if cid in c777:
                evs.append("🎰 777")
            if cid in cbear:
                evs.append("🧸 Мишка")
            if cid in cauc:
                evs.append("🔨 Аукционы")
            ev_str = ", ".join(evs) if evs else "нет"
            lines.append(f"""{i}. <b>{meta['title']}</b>
   🔗 Юз: {meta['uname']}
   🆔 ID: <code>{cid}</code>
   🎮 Ивенты: {ev_str}""")
        if need_save:
            save_state()
        txt = chr(10).join(lines)
    await cb.message.edit_text(txt, reply_markup=types.InlineKeyboardMarkup(inline_keyboard=[[Btn(text="⬅️ Назад", callback_data="m:home")]]))


@dp.callback_query(F.data.startswith("br:"))
async def cb_bear_menu(cb: types.CallbackQuery, state: FSMContext):
    if not is_admin(cb.from_user):
        return await cb.answer("🔇 Вы в муте!", show_alert=True)
    _, act = cb.data.split(":", 1)
    if act == "back":
        t, kb = await bear_panel()
        await cb.message.edit_text(t, reply_markup=kb)
    elif act == "chats":
        if not is_owner(cb.from_user):
            return await cb.answer("⛔️ Доступно только владельцу!", show_alert=True)
        c777 = bot_state.get("allowed_chats", {})
        cbear = set(str(x) for x in bear_chats())
        cauc = bot_state.get("auc_chats", {})
        all_ids = list(dict.fromkeys(list(c777.keys()) + list(cbear) + list(cauc.keys())))
        if not all_ids:
            txt = """💬 <b>Подключённые чаты:</b>

Пока нет подключённых чатов."""
        else:
            lines = ["""💬 <b>Подключённые чаты:</b>
"""]
            for i, cid in enumerate(all_ids, 1):
                title = c777.get(cid) or html.escape(str(cauc.get(cid, ""))) or f"Чат {cid}"
                uname = "нет (приватный)"
                try:
                    ch = await bot.get_chat(int(cid))
                    if ch.title:
                        title = html.escape(ch.title)
                    if ch.username:
                        uname = f"@{ch.username}"
                except Exception:
                    pass
                evs = []
                if cid in c777:
                    st7 = "вкл" if bot_state.get("slots_chat_active", {}).get(cid, False) else "выкл"
                    evs.append(f"🎰 777 ({st7})")
                if cid in cbear:
                    stb = "вкл" if bear_active(int(cid)) else "выкл"
                    evs.append(f"🧸 Мишка ({stb})")
                if cid in cauc:
                    evs.append("🔨 Аукционы")
                ev_str = ", ".join(evs) if evs else "нет"
                lines.append(f"""{i}. <b>{title}</b>
   🔗 Юз: {uname}
   🆔 ID: <code>{cid}</code>
   🎮 Ивенты: {ev_str}""")
            txt = chr(10).join(lines)
        await cb.message.edit_text(txt, reply_markup=types.InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="⬅️ Назад", callback_data="m:home")]]))
    elif act == "state":
        if not bear_chats():
            return await cb.answer("🔇 Вы в муте!", show_alert=True)
        btns = [[Btn(text=f"{'🟢 ВКЛ' if bear_active(c) else '🔴 ВЫКЛ'} | {c}",
                     callback_data=f"btg:{c}")] for c in bear_chats()]
        btns.append([Btn(text="🔙 Назад", callback_data="br:back")])
        await cb.message.edit_text("⚡ <b>Выберите чат для переключения:</b>", reply_markup=Kb(inline_keyboard=btns))
    elif act == "chance":
        if not bear_chats():
            return await cb.answer("🔇 Вы в муте!", show_alert=True)
        btns = [[Btn(text=f"{c} ({bear_chance(c)}%)",
                     callback_data=f"bsc:{c}")] for c in bear_chats()]
        btns.append([Btn(text="🔙 Назад", callback_data="br:back")])
        await cb.message.edit_text("🎯 <b>Выберите чат для шанса:</b>", reply_markup=Kb(inline_keyboard=btns))
    elif act == "add_c":
        await state.set_state(BearState.add_c)
        await cb.message.answer("Введите ID чата (например <code>-1001234567890</code>):")
    elif act == "del_c":
        await state.set_state(BearState.del_c)
        await cb.message.answer("Введите ID чата для удаления:")
    elif act == "text":
        await state.set_state(BearState.text)
        await cb.message.answer(
            f"✏️ <b>Отправьте новый текст выигрыша</b> (шанс подставится сам через <code>{{chance}}</code> или в конце):\n\n"
            f"<b>Текущий:</b>\n{html.escape(bot_state.get('bear_text', DEFAULT_BEAR_TEXT))}"
        )
    elif act == "photo":
        await state.set_state(BearState.photo)
        await cb.message.answer("🖼 <b>Отправьте новое фото</b> (или <code>0</code>, чтобы убрать фото):")
    await cb.answer()


@dp.callback_query(F.data.startswith("btg:"))
async def cb_bear_tg(cb: types.CallbackQuery):
    if not is_admin(cb.from_user):
        return
    cid = int(cb.data.split(":")[1])
    bot_state.setdefault("bear_active", {})[str(cid)] = not bear_active(cid)
    save_state()
    btns = [[Btn(text=f"{'🟢 ВКЛ' if bear_active(x) else '🔴 ВЫКЛ'} | {x}",
                 callback_data=f"btg:{x}")] for x in bear_chats()]
    btns.append([Btn(text="🔙 Назад", callback_data="br:back")])
    await cb.message.edit_reply_markup(reply_markup=Kb(inline_keyboard=btns))
    await cb.answer("Обновлено")


@dp.callback_query(F.data.startswith("bsc:"))
async def cb_bear_sc(cb: types.CallbackQuery, state: FSMContext):
    if not is_admin(cb.from_user):
        return
    cid = int(cb.data.split(":")[1])
    await state.update_data(cid=cid)
    await state.set_state(BearState.chance)
    await cb.message.answer(f"Введите новый шанс для <code>{cid}</code> (от 0.1 до 100):")
    await cb.answer()


@dp.message(BearState.chance, F.chat.type == ChatType.PRIVATE)
async def msg_bear_chance(msg: types.Message, state: FSMContext):
    cid = (await state.get_data()).get("cid")
    try:
        val = float((msg.text or "").replace(",", "."))
        if 0 < val <= 100 and cid:
            bot_state.setdefault("bear_chances", {})[str(cid)] = val
            save_state()
            await state.clear()
            t, kb = await bear_panel()
            return await msg.answer(f"✅ Шанс <b>{val}%</b> установлен!\n\n" + t, reply_markup=kb)
    except ValueError:
        pass
    await msg.answer("❌ Введите число от 0.1 до 100.")


@dp.message(BearState.add_c, F.chat.type == ChatType.PRIVATE)
async def msg_bear_add_c(msg: types.Message, state: FSMContext):
    raw = (msg.text or "").strip()
    if raw.startswith("-") and raw.lstrip("-").isdigit():
        cid = int(raw)
        if cid not in bear_chats():
            bear_chats().append(cid)
            bot_state.setdefault("bear_chances", {})[str(cid)] = 5.0
            bot_state.setdefault("bear_active", {})[str(cid)] = False
            save_state()
        await state.clear()
        t, kb = await bear_panel()
        return await msg.answer(f"✅ Чат <code>{cid}</code> добавлен!\n\n" + t, reply_markup=kb)
    await msg.answer("❌ ID должен начинаться с минуса.")


@dp.message(BearState.del_c, F.chat.type == ChatType.PRIVATE)
async def msg_bear_del_c(msg: types.Message, state: FSMContext):
    raw = (msg.text or "").strip()
    if raw.lstrip("-").isdigit() and int(raw) in bear_chats():
        cid = int(raw)
        bear_chats().remove(cid)
        bot_state.get("bear_chances", {}).pop(str(cid), None)
        bot_state.get("bear_active", {}).pop(str(cid), None)
        save_state()
        await state.clear()
        t, kb = await bear_panel()
        return await msg.answer(f"✅ Чат <code>{cid}</code> удалён!\n\n" + t, reply_markup=kb)
    await state.clear()
    await msg.answer("❌ Чат не найден.")


@dp.message(BearState.text, F.chat.type == ChatType.PRIVATE)
async def msg_bear_text(msg: types.Message, state: FSMContext):
    if not msg.text:
        return await msg.answer("❌ Отправьте текстовое сообщение.")
    bot_state["bear_text"] = msg.text
    save_state()
    await state.clear()
    t, kb = await bear_panel()
    await msg.answer("✅ Текст выигрыша обновлён!\n\n" + t, reply_markup=kb)


@dp.message(BearState.photo, F.chat.type == ChatType.PRIVATE)
async def msg_bear_photo(msg: types.Message, state: FSMContext):
    if msg.photo:
        bot_state["bear_photo"] = msg.photo[-1].file_id
        save_state()
        await state.clear()
        t, kb = await bear_panel()
        return await msg.answer("✅ Фото выигрыша установлено!\n\n" + t, reply_markup=kb)
    if (msg.text or "").strip() == "0":
        bot_state["bear_photo"] = ""
        save_state()
        await state.clear()
        t, kb = await bear_panel()
        return await msg.answer("✅ Фото убрано.\n\n" + t, reply_markup=kb)
    await msg.answer("❌ Отправьте картинку или <code>0</code>.")


@dp.message(Command("start", "admin"), F.chat.type == ChatType.PRIVATE)
async def cmd_start(msg: types.Message, state: FSMContext):
    await state.clear()
    if is_admin(msg.from_user):
        t, kb = main_menu(msg.from_user.id)
        return await msg.answer(t, reply_markup=kb)
    if str(msg.from_user.id) in bot_state.get("mods", {}):
        return await msg.answer("👮‍♂️ Модератор 777.")
    await msg.answer(f"Ваш ID: <code>{msg.from_user.id}</code>")


@dp.callback_query(F.data.startswith("m:"))
async def cb_main_menu(cb: types.CallbackQuery, state: FSMContext):
    if not is_admin(cb.from_user):
        return await cb.answer("🔇 Вы в муте!", show_alert=True)
    _, act = cb.data.split(":", 1)
    if act == "home":
        t, kb = main_menu(cb.from_user.id)
        await cb.message.edit_text(t, reply_markup=kb)
    elif act == "777":
        t, kb = panel_777()
        await cb.message.edit_text(t, reply_markup=kb)
    elif act == "bear":
        t, kb = await bear_panel()
        await cb.message.edit_text(t, reply_markup=kb)
    elif act == "staff" and cb.from_user.id == OWNER_ID:
        await cb.message.edit_text(staff_text(), reply_markup=Kb(inline_keyboard=[[Btn(text="🔙 В меню", callback_data="m:home")]]), disable_web_page_preview=True)
    elif act == "auc_new":
        await cb.message.delete()
        await start_new_auction(cb.message, state)
    elif act == "auc_edit":
        al = active_aucs()
        if not al:
            await cb.answer("🔇 Вы в муте!", show_alert=True)
        elif len(al) == 1:
            one = next(iter(al))
            await cb.message.edit_text(status_text(one) + "\n\n👇 <b>Изменить:</b>", reply_markup=kb_edit(one.get("chat_id")))
        else:
            await cb.message.edit_text("🎛 <b>Выберите ивент:</b>", reply_markup=kb_select("sel_ed"))
    await cb.answer()


async def start_new_auction(msg: types.Message, state: FSMContext):
    chats = bot_state.setdefault("auc_chats", {})
    if not chats:
        return await msg.answer("📭 Нет чатов. Напишите <code>/addauc</code> в группе.")
    free = [(cid, t) for cid, t in chats.items()
            if not auctions.get(int(cid), {}).get("active")]
    if not free:
        return await msg.answer("⚠️ Во всех чатах уже идут аукционы!")
    if len(free) == 1:
        cid, t = next(iter(free))
        await state.update_data(chat_id=int(cid), chat_title=t)
        await msg.answer(f"💬 Чат: <b>«{html.escape(t)}»</b>")
        return await next_channel_or_gift(msg, state)
    await state.update_data(chat_items=free)
    await state.set_state(Setup.chat)
    await msg.answer("💬 <b>Выберите чат:</b>\n" + "\n".join(f"<b>{i}.</b> {html.escape(t)}" for i, (_, t) in enumerate(free, 1)))


async def next_channel_or_gift(msg: types.Message, state: FSMContext):
    chs = bot_state.setdefault("auc_channels", {})
    if not chs:
        await state.update_data(channel_id=None, channel_title="")
        await state.set_state(Setup.gift)
        return await msg.answer("👋 <b>Шаг 1 из 3:</b> Ссылка или название подарка:")
    items = list(chs.items())
    await state.update_data(ch_items=items)
    await state.set_state(Setup.channel)
    await msg.answer("📢 <b>Номер канала</b> (<b>0</b> — без канала):\n<b>0.</b> Без канала\n" + "\n".join(f"<b>{i}.</b> {html.escape(t)}" for i, (_, t) in enumerate(items, 1)))


@dp.message(Setup.chat, F.chat.type == ChatType.PRIVATE)
async def step_chat(msg: types.Message, state: FSMContext):
    items = (await state.get_data()).get("chat_items", [])
    if not msg.text or not msg.text.isdigit() or not (1 <= int(msg.text) <= len(items)):
        return await msg.answer(f"❌ Число от 1 до {len(items)}.")
    cid, t = items[int(msg.text) - 1]
    await state.update_data(chat_id=int(cid), chat_title=t)
    await next_channel_or_gift(msg, state)


@dp.message(Setup.channel, F.chat.type == ChatType.PRIVATE)
async def step_channel(msg: types.Message, state: FSMContext):
    items = (await state.get_data()).get("ch_items", [])
    if not msg.text or not msg.text.isdigit() or not (0 <= int(msg.text) <= len(items)):
        return await msg.answer(f"❌ Число от 0 до {len(items)}.")
    idx = int(msg.text)
    if idx == 0:
        await state.update_data(channel_id=None, channel_title="")
    else:
        chid, ch_t = items[idx - 1]
        await state.update_data(channel_id=int(chid), channel_title=ch_t)
    await state.set_state(Setup.gift)
    await msg.answer("👋 <b>Шаг 1 из 3:</b> Ссылка или название подарка:")


@dp.message(Setup.gift, F.chat.type == ChatType.PRIVATE)
async def step_gift(msg: types.Message, state: FSMContext):
    if not msg.text:
        return await msg.answer("❌ Отправьте текст.")
    await state.update_data(gift_link=html.escape(msg.text.strip()))
    await state.set_state(Setup.stars)
    await msg.answer("⭐️ <b>Шаг 2 из 3:</b> Цена в звёздах (<b>0</b> — бесплатно):")


@dp.message(Setup.stars, F.chat.type == ChatType.PRIVATE)
async def step_stars(msg: types.Message, state: FSMContext):
    if not msg.text or not msg.text.isdigit():
        return await msg.answer("❌ Число от 0.")
    await state.update_data(stars=int(msg.text))
    await state.set_state(Setup.duration)
    await msg.answer("⏱️ <b>Шаг 3 из 3:</b> Длительность в секундах (от 6):")


@dp.message(Setup.duration, F.chat.type == ChatType.PRIVATE)
async def step_duration(msg: types.Message, state: FSMContext):
    if not msg.text or not msg.text.isdigit() or int(msg.text) <= 5:
        return await msg.answer("❌ Минимум 6 сек.")
    dur, d = int(msg.text), await state.get_data()
    await state.clear()
    cid, title, chid, ch_t, gift, stars = (
        d.get("chat_id"), d.get("chat_title"), d.get("channel_id"),
        d.get("channel_title", ""), d.get("gift_link"), d.get("stars")
    )
    ignored, chat_ref = await get_ignored(cid), await get_chat_ref(cid, title)
    a = new_auc()
    a.update({
        "active": True, "chat_id": cid, "chat_title": title, "chat_link": chat_ref,
        "gift_link": gift, "stars": stars, "duration": dur, "time_left": dur, "ignored_ids": ignored
    })
    auctions.update({cid: a})
    try:
        sent = await bot.send_message(cid, chat_post_text(a))
    except Exception as e:
        a.update({"active": False})
        return await msg.answer(f"❌ Ошибка: <code>{html.escape(str(e))}</code>")
    ch_mid = None
    with suppress(Exception):
        await bot.pin_chat_message(cid, sent.message_id, disable_notification=False)
    if chid:
        with suppress(Exception):
            ch_mid = (await bot.send_message(chid, channel_post_text(a), disable_web_page_preview=True)).message_id
    a.update({
        "start_msg_id": sent.message_id,
        "channel_id": chid if ch_mid else None,
        "channel_title": ch_t if ch_mid else "",
        "channel_msg_id": ch_mid
    })
    await msg.answer(f"✅ <b>Аукцион запущен в «{html.escape(title)}»!</b>\nМеню: /start")
    a.update({"timer_task": asyncio.create_task(auction_timer(cid))})


@dp.message(Command("addbear", "delbear"))
async def cmd_bear_chat_reg(msg: types.Message):
    if not is_owner(msg.from_user) or msg.chat.type == ChatType.PRIVATE:
        return
    cid, t = msg.chat.id, html.escape(msg.chat.title or f"Чат {msg.chat.id}")
    if msg.text.startswith("/addbear"):
        if cid not in bear_chats():
            bear_chats().append(cid)
            bot_state.setdefault("bear_chances", {})[str(cid)] = 5.0
            bot_state.setdefault("bear_active", {})[str(cid)] = False
            save_state()
        await msg.reply(f"✅ Чат <b>«{t}»</b> добавлен! Включить: <code>/on 5</code>")
    elif cid in bear_chats():
        bear_chats().remove(cid)
        bot_state.get("bear_chances", {}).pop(str(cid), None)
        bot_state.get("bear_active", {}).pop(str(cid), None)
        save_state()
        await msg.reply(f"🗑 Чат <b>«{t}»</b> удалён.")


@dp.message(Command("infor"), F.func(lambda m: m.chat.id in bear_chats()))
async def cmd_infor(m: types.Message):
    st = "🟢 <b>ВКЛЮЧЕНЫ</b>" if bear_active(
        m.chat.id) else "🔴 <b>ВЫКЛЮЧЕНЫ</b>"
    await m.reply(f"Раздачи мишек: {st}\n🎯 Шанс: <b>{bear_chance(m.chat.id)}%</b> | Выдано всего: <b>{bot_state.get('total_bears', 0)}</b>")


@dp.message(Command("on"), F.func(lambda m: m.chat.id in bear_chats()))
async def cmd_bear_on(m: types.Message, command: CommandObject):
    if not is_admin(m.from_user) or m.chat.id not in bear_chats():
        return
    if command.args:
        try:
            val = float(command.args.strip().replace(",", "."))
            if 0 < val <= 100:
                bot_state.setdefault("bear_chances", {})[str(m.chat.id)] = val
        except ValueError:
            return await m.reply("❌ Пример: <code>/on 5</code>")
    bot_state.setdefault("bear_active", {})[str(m.chat.id)] = False
    save_state()
    await m.reply(f"🟢 <b>Раздача мишек включена!</b>\n🎯 Шанс: <b>{bear_chance(m.chat.id)}%</b>")


@dp.message(Command("off"), F.func(lambda m: m.chat.id in bear_chats()))
async def cmd_bear_off(m: types.Message):
    if is_admin(m.from_user) and m.chat.id in bear_chats():
        bot_state.setdefault("bear_active", {})[str(m.chat.id)] = False
        if not any(bear_active(c) for c in bear_chats()):
            bot_state["bear_personal"] = {}
        save_state()
        await m.reply("🔴 <b>Раздача мишек выключена!</b>")


@dp.message(Command("addauc", "delauc"))
async def cmd_auc_chat(msg: types.Message):
    if not is_owner(msg.from_user) or msg.chat.type == ChatType.PRIVATE:
        return
    cid, t, c = str(msg.chat.id), msg.chat.title or f"Чат {msg.chat.id}", bot_state.setdefault(
        "auc_chats", {})
    if msg.text.startswith("/addauc"):
        c.update({cid: t})
        save_state()
        await msg.reply(f"✅ Чат <b>«{html.escape(t)}»</b> добавлен!")
    elif cid in c:
        c.pop(cid, None)
        save_state()
        await msg.reply(f"🗑 Чат <b>«{html.escape(t)}»</b> удалён.")


@dp.channel_post(Command("addchannel", "delchannel"))
async def ch_auc_chan(msg: types.Message):
    cid, t, c = str(msg.chat.id), msg.chat.title or f"Канал {msg.chat.id}", bot_state.setdefault(
        "auc_channels", {})
    with suppress(Exception):
        await msg.delete()
    if msg.text.startswith("/addchannel"):
        c.update({cid: t})
        save_state()
        await notify_admins(f"✅ Канал <b>«{html.escape(t)}»</b> добавлен!")
    elif cid in c:
        c.pop(cid, None)
        save_state()
        await notify_admins(f"🗑 Канал <b>«{html.escape(t)}»</b> удалён.")


@dp.callback_query(F.data.startswith("sel_ed_"))
async def cb_sel_ed(cb: types.CallbackQuery):
    if not is_admin(cb.from_user):
        return await cb.answer("🔇 Вы в муте!", show_alert=True)
    cid = int(cb.data.split("_")[2])
    a = auctions.get(cid)
    if a and a.get("active"):
        await cb.message.edit_text(status_text(a) + "\n\n👇 <b>Изменить:</b>", reply_markup=kb_edit(cid))
    await cb.answer()


@dp.callback_query(F.data.startswith("ed_"))
async def cb_edit(cb: types.CallbackQuery, state: FSMContext):
    if not is_admin(cb.from_user):
        return await cb.answer("🔇 Вы в муте!", show_alert=True)
    with suppress(Exception):
        await cb.message.edit_reply_markup(reply_markup=None)
    _, cid_s, act = cb.data.split("_", 2)
    cid = int(cid_s)
    a = auctions.get(cid)
    if not a or not a.get("active"):
        return await cb.message.answer("ℹ️ Аукцион завершён.")
    if act == "stop":
        await stop_auction(cid)
    elif act == "finish":
        if not a.get("leader_id"):
            return await cb.message.answer("⚠️ Нет участников.")
        a.update({"time_left": 0, "paused": False})
        await cb.message.answer("🏁 Финиш...")
    elif act == "pause":
        a.update({"paused": not a.get("paused")})
        txt = "⏸️ <b>Пауза.</b>" if a.get(
            "paused") else "▶️ <b>Продолжаем!</b>"
        with suppress(Exception):
            await bot.send_message(cid, txt)
        await cb.message.answer(txt)
    elif act == "lock":
        lk = not a.get("locked")
        perms = types.ChatPermissions(
            can_send_messages=not lk, can_send_audios=not lk, can_send_documents=not lk,
            can_send_photos=not lk, can_send_videos=not lk, can_send_video_notes=not lk,
            can_send_voice_notes=not lk, can_send_polls=not lk, can_send_other_messages=not lk
        )
        try:
            await bot.set_chat_permissions(cid, perms)
            a.update({"locked": lk})
            txt = "🔒 <b>Чат закрыт!</b>" if lk else "🔓 <b>Чат открыт!</b>"
            await bot.send_message(cid, txt)
            await cb.message.answer(txt)
        except Exception as e:
            await cb.message.answer(f"❌ Нет прав: <code>{html.escape(str(e))}</code>")
    elif act == "reset":
        async with lock:
            a.update({
                "leader_id": None, "leader_mention": "",
                "time_left": a.get("duration"), "warned": set(), "countdown_msg_id": None
            })
        with suppress(Exception):
            await bot.send_message(cid, "🔄 <b>Лидер сброшен!</b>")
        await cb.message.answer("🔄 Сброшено.")
    elif act == "chan":
        items = list(bot_state.get("auc_channels", {}).items())
        await state.update_data(cid=cid, field="chan", ch_items=items)
        await state.set_state(Edit.value)
        await cb.message.answer("📢 <b>Номер канала (0 — убрать):</b>\n<b>0.</b> Без канала\n" + "\n".join(f"<b>{i}.</b> {html.escape(t)}" for i, (_, t) in enumerate(items, 1)))
    elif act in ("gift", "stars", "dur", "cd", "title", "msg", "ban"):
        p = {
            "gift": "🎁 Новый лот:", "stars": "⭐️ Новая цена:", "dur": "⏱️ Новая длительность:",
            "cd": "🐢 Введите КД (0..3600):", "title": "📝 Новое название:",
            "msg": "📣 Объявление:", "ban": "🚫 ID для бана/разбана:"
        }
        await state.update_data(cid=cid, field=act)
        await state.set_state(Edit.value)
        await cb.message.answer(p.get(act))
    await cb.answer()


@dp.message(Edit.value, F.chat.type == ChatType.PRIVATE)
async def edit_apply(msg: types.Message, state: FSMContext):
    st, val = await state.get_data(), (msg.text or "").strip()
    cid, fld = st.get("cid"), st.get("field")
    a = auctions.get(cid)
    if not a or not a.get("active"):
        await state.clear()
        return await msg.answer("ℹ️ Аукцион завершён.")
    if fld == "gift" and val:
        a.update({"gift_link": html.escape(val)})
        notice = f"🎁 <b>Лот:</b> {html.escape(val)}"
    elif fld == "stars" and val.isdigit():
        a.update({"stars": int(val)})
        notice = f"💰 <b>Цена:</b> {fmt_price(int(val))}"
    elif fld == "dur" and val.isdigit() and int(val) >= 6:
        a.update({"duration": int(val)})
        notice = f"⏱️ <b>Длительность:</b> {fmt_time(int(val))}"
    elif fld == "cd" and val.isdigit() and int(val) in (0, 10, 30, 60, 300, 900, 3600):
        await state.clear()
        try:
            await bot.set_chat_slow_mode_delay(cid, int(val))
            return await msg.answer(f"✅ КД: <b>{val} сек.</b>")
        except Exception as e:
            return await msg.answer(f"❌ Нет прав: <code>{html.escape(str(e))}</code>")
    elif fld == "title" and val:
        await state.clear()
        try:
            await bot.set_chat_title(cid, val)
            a.update({"chat_title": val})
            bot_state.get("auc_chats", {}).update({str(cid): val})
            save_state()
            return await msg.answer(f"✅ Название: <b>«{html.escape(val)}»</b>")
        except Exception as e:
            return await msg.answer(f"❌ Нет прав: <code>{html.escape(str(e))}</code>")
    elif fld == "msg" and val:
        await state.clear()
        await msg.answer("✅ Отправлено.")
        with suppress(Exception):
            await bot.send_message(cid, f"📣 <b>ОБЪЯВЛЕНИЕ:</b>\n{html.escape(val)}")
        return
    elif fld == "ban" and val.isdigit():
        uid = int(val)
        await state.clear()
        op = "discard" if uid in a.get("banned_ids") else "add"
        getattr(a.get("banned_ids"), op)(uid)
        return await msg.answer(f"{'✅ Разбанен' if op == 'discard' else '🚫 Забанен'} ID <code>{uid}</code>.")
    elif fld == "chan" and val.isdigit() and 0 <= int(val) <= len(st.get("ch_items", [])):
        await state.clear()
        if a.get("channel_id") and a.get("channel_msg_id"):
            with suppress(Exception):
                await bot.delete_message(a.get("channel_id"), a.get("channel_msg_id"))
        idx = int(val)
        if idx == 0:
            a.update({"channel_id": None, "channel_title": "",
                     "channel_msg_id": None})
            return await msg.answer("✅ Канал отключён.")
        chid_s, ch_t = st.get("ch_items")[idx - 1]
        chid = int(chid_s)
        cm = await bot.send_message(chid, channel_post_text(a), disable_web_page_preview=True)
        a.update({"channel_id": chid, "channel_title": ch_t,
                 "channel_msg_id": cm.message_id})
        return await msg.answer(f"✅ Канал: <b>«{html.escape(ch_t)}»</b>.")
    else:
        return await msg.answer("❌ Ошибка ввода.")
    await state.clear()
    await sync_posts(a)
    await msg.answer("✅ Обновлено!")
    with suppress(Exception):
        await bot.send_message(cid, f"✏️ <b>Обновление:</b>\n{notice}")


async def stop_auction(cid: int):
    async with lock:
        a = auctions.get(cid)
        if not a or not a.get("active"):
            return
        title, chid, ch_mid, mid, task = (
            a.get("chat_title"), a.get("channel_id"), a.get("channel_msg_id"),
            a.get("start_msg_id"), a.get("timer_task")
        )
        a.update({"active": False})
        if task:
            task.cancel()
        if cid and mid:
            with suppress(Exception):
                await bot.unpin_chat_message(chat_id=cid, message_id=mid)
        with suppress(Exception):
            await bot.send_message(cid, "🛑 <b>Аукцион остановлен.</b>")
        if chid and ch_mid:
            with suppress(Exception):
                await bot.delete_message(chid, ch_mid)
        await notify_admins(f"🛑 Аукцион в «{html.escape(title)}» остановлен.")


async def auction_timer(cid: int):
    a = auctions.get(cid)
    title, link, chid, mid = a.get("chat_title"), a.get(
        "chat_link"), a.get("channel_id"), a.get("start_msg_id")
    try:
        while a.get("active"):
            await asyncio.sleep(1)
            async with lock:
                if not a.get("active") or a.get("paused") or a.get("leader_id") is None:
                    continue
                a.update({"time_left": a.get("time_left") - 1})
                t, ldr, lid, gift, cnt, dur, cd_id = (
                    a.get("time_left"), a.get(
                        "leader_mention"), a.get("leader_id"),
                    a.get("gift_link"), a.get("bids_count"), a.get(
                        "duration"), a.get("countdown_msg_id")
                )
                if t in WARN_TIMES and t < dur and t not in a.get("warned"):
                    a.get("warned").add(t)
                    with suppress(Exception):
                        await bot.send_message(cid, f"‼️ <b>Осталось {t} сек.!</b>\n👑 Лидер: {ldr}")
                elif 1 <= t <= COUNTDOWN_START and t < dur:
                    cd = f"⛔️ Отсчёт: <b>{t}...</b>"
                    with suppress(Exception):
                        if cd_id is None:
                            m = await bot.send_message(cid, cd)
                            if a.get("active") and a.get("time_left") <= COUNTDOWN_START:
                                a.update({"countdown_msg_id": m.message_id})
                        else:
                            await bot.edit_message_text(chat_id=cid, message_id=cd_id, text=cd)
                elif t <= 0:
                    if not a.get("active"):
                        break
                    a.update({"active": False})
                    if cid and mid:
                        with suppress(Exception):
                            await bot.unpin_chat_message(chat_id=cid, message_id=mid)
                    await bot.send_message(cid, f"🎉 <b>АУКЦИОН ЗАВЕРШЁН!</b>\n🏆 <b>Победитель:</b> {ldr}\n🎁 <b>Приз:</b> {gift}")
                    if chid:
                        with suppress(Exception):
                            await bot.send_message(chid, f"🏁 <b>ИТОГИ В {link}!</b>\n🏆 <b>Победитель:</b> {ldr}\n🎁 <b>Приз:</b> {gift}", disable_web_page_preview=True)
                    await notify_admins(f"🏁 <b>Завершено в «{html.escape(title)}»!</b>\n🏆 {ldr} (<code>{lid}</code>) | Ставок: {cnt}")
                    break
    except asyncio.CancelledError:
        pass


async def start_777_game(msg: types.Message, user: types.User, is_test: bool = False):
    now = time.time()
    bot_state.update({
        "active_games": {
            k: v for k, v in bot_state.get("active_games", {}).items()
            if now - v.get("created_at", now) <= 86400
        }
    })
    if not is_test and any(g.get("user_id") == user.id and g.get("chat_id") == msg.chat.id for g in bot_state.get("active_games").values()):
        return await msg.reply("⚠️ У вас уже есть активное поле!")
    u_lbl, c_title = fmt_user(user), html.escape(msg.chat.title or "ЛС")
    sent = await msg.reply(f"🎰 Игрок {u_lbl} выбил 777!\n📍 Группа: <b>{c_title}</b>\n\nВыберите ячейку:", reply_markup=build_777_kb())
    clean_id = str(msg.chat.id).replace("-100", "").lstrip("-")
    link = f"https://t.me/{msg.chat.username}/{sent.message_id}" if msg.chat.username else f"https://t.me/{clean_id}/{sent.message_id}"
    bot_state.get("active_games").update({
        f"{msg.chat.id}:{sent.message_id}": {
            "user_id": user.id, "user_label": u_lbl, "chat_id": msg.chat.id,
            "chat_title": c_title, "msg_link": link, "is_test": is_test, "created_at": now
        }
    })
    save_state()



@dp.message(Command("addadmin", "deladmin", "addmod", "delmod", "delnotify"))
async def cmd_manage_roles(msg: types.Message):
    if not is_owner(msg.from_user):
        return
    cmd = (msg.text or "").split()[0].lstrip("/").split("@")[0].lower()
    if msg.chat.type == ChatType.PRIVATE:
        parts = (msg.text or "").split()
        if len(parts) < 2 or not parts[1].strip().isdigit():
            return await msg.reply(f"❌ В ЛС укажите ID пользователя: <code>/{cmd} 123456789</code>")
        tid = parts[1].strip()
        tlbl = f'<a href="tg://user?id={tid}">Пользователь {tid}</a>'
    else:
        if not msg.reply_to_message or not msg.reply_to_message.from_user:
            return await msg.reply(f"❌ В группе используйте <code>/{cmd}</code> ответом на сообщение пользователя.")
        u = msg.reply_to_message.from_user
        tid, tlbl = str(u.id), fmt_user(u)

    if int(tid) in get_owner_ids():
        return await msg.reply("👑 Это главный владелец бота.")

    admins = bot_state.setdefault("admins", {})
    mods = bot_state.setdefault("mods", {})

    if cmd == "addadmin":
        admins[tid] = tlbl
        save_state()
        await msg.reply(f"✅ {tlbl} назначен <b>админом ивентов</b> (запуск и управление без доступа к спискам и /add).")
    elif cmd == "deladmin":
        if tid in admins:
            admins.pop(tid, None)
            save_state()
            await msg.reply(f"🗑 {tlbl} снят с поста админа.")
        else:
            await msg.reply("ℹ️ Пользователь не является админом.")
    elif cmd == "addmod":
        mods[tid] = tlbl
        save_state()
        await msg.reply(f"🔔 {tlbl} добавлен в <b>модераторы</b> (будет получать только уведомления о выигрышах).")
    elif cmd == "delmod":
        if tid in mods:
            mods.pop(tid, None)
            save_state()
            await msg.reply(f"🔕 {tlbl} удалён из модераторов.")
        else:
            await msg.reply("ℹ️ Пользователь не является модератором.")



@dp.message(Command("aucinfo"))
async def cmd_aucinfo(msg: types.Message):
    if msg.chat.type == ChatType.PRIVATE or not is_admin(msg.from_user):
        return
    cid = str(msg.chat.id)
    auc = bot_state.get("active_auctions", {}).get(cid) or bot_state.get("auctions", {}).get(cid)
    if not auc or not auc.get("active", True):
        return await msg.reply("ℹ️ Сейчас в этом чате нет активного аукциона.")
    st = bot_state.get("auc_live_stats", {}).get(cid, {})
    lot = html.escape(str(auc.get("lot") or auc.get("title") or "Без названия"))
    cur = auc.get("current_bid") or auc.get("price") or auc.get("start_price") or 0
    step = auc.get("step") or auc.get("min_step") or 1
    leader_id = auc.get("leader_id") or auc.get("winner_id")
    leader_name = auc.get("leader_name") or auc.get("winner_name") or "Пока нет ставок"
    changes = st.get("changes", 0)
    users = st.get("users", {})
    elapsed = int(time.time()) - int(st.get("start_ts", auc.get("start_ts", time.time())))
    mins, secs = divmod(max(0, elapsed), 60)
    top_str = f"{leader_name} (ID: <code>{leader_id}</code>)" if leader_id else leader_name
    txt = f"""🔨 <b>Информация о текущем аукционе:</b>

🎁 <b>Лот:</b> {lot}
💰 <b>Текущая цена:</b> {cur} ⭐️
📈 <b>Мин. шаг:</b> {step} ⭐️
👑 <b>Лидирует:</b> {top_str}
🔄 <b>Всего смен цен:</b> {changes}
👥 <b>Участников со ставками:</b> {len(users)}
⏱ <b>Идёт уже:</b> {mins} мин. {secs} сек."""
    await msg.reply(txt)


@dp.message(Command("aucstat"))
async def cmd_aucstat(msg: types.Message):
    if msg.chat.type == ChatType.PRIVATE or not is_admin(msg.from_user):
        return
    if not msg.reply_to_message or not msg.reply_to_message.from_user:
        return await msg.reply("❌ Используйте <code>/aucstat</code> ответом на сообщение участника.")
    cid = str(msg.chat.id)
    auc = bot_state.get("active_auctions", {}).get(cid) or bot_state.get("auctions", {}).get(cid)
    if not auc or not auc.get("active", True):
        return await msg.reply("ℹ️ Сейчас в этом чате нет активного аукциона.")
    target = msg.reply_to_message.from_user
    tid = str(target.id)
    st = bot_state.get("auc_live_stats", {}).get(cid, {})
    u_st = st.get("users", {}).get(tid)
    if not u_st or not u_st.get("bids"):
        return await msg.reply(f"📊 {fmt_user(target)} ещё не делал(а) ставок в этом аукционе.")
    bids = u_st["bids"]
    total_changes = max(1, st.get("changes", len(bids)))
    share = round(len(bids) / total_changes * 100, 1)
    leader_id = str(auc.get("leader_id") or auc.get("winner_id") or "")
    status = "👑 Лидирует сейчас" if leader_id == tid else "⚔️ Перебит(а)"
    history = " → ".join(str(b) for b in bids[-15:])
    if len(bids) > 15:
        history = "... → " + history
    txt = f"""📊 <b>Статистика за текущий аукцион:</b>

👤 <b>Игрок:</b> {fmt_user(target)} (<code>{tid}</code>)
📌 <b>Статус:</b> {status}
🔄 <b>Смен цен от игрока:</b> {len(bids)} (из {st.get('changes', len(bids))} всего • {share}%)
🟢 <b>Первая ставка:</b> {bids[0]} ⭐️
🔥 <b>Максимальная ставка:</b> {max(bids)} ⭐️
📜 <b>Ход ставок:</b> {history}"""
    await msg.reply(txt)


@dp.message(Command("on777", "off777"))
async def cmd_toggle_777(msg: types.Message):
    if not is_admin(msg.from_user) or msg.chat.type == ChatType.PRIVATE:
        return
    cid = str(msg.chat.id)
    if cid not in bot_state.get("allowed_chats", {}):
        return
    on = msg.text.startswith("/on777")
    bot_state.setdefault("slots_chat_active", {})[cid] = on
    save_state()
    await msg.reply("🎰 Слоты 777 в этом чате <b>включены</b>!" if on else "🎰 Слоты 777 в этом чате <b>выключены</b>!")


@dp.message(Command("help"))
async def cmd_help_admin(msg: types.Message):
    if msg.chat.type != ChatType.PRIVATE or not is_admin(msg.from_user):
        return
    txt = """📜 <b>ВСЕ КОМАНДЫ БОТА:</b>

<b>👑 Доступ и управление (владелец):</b>
• <code>/start</code> — главное меню
• <code>/addadmin</code> / <code>/deladmin</code> — выдать/снять админа ивентов (в ЛС по ID, в группе ответом)
• <code>/addmod</code> / <code>/delmod</code> — выдать/снять модера (только уведомления о выигрышах)

<b>🌐 Подключение чатов (владелец, после добавления ивенты выкл.):</b>
• <code>/addall</code> — добавить чат сразу во все ивенты
• <code>/addchat</code> / <code>/delchat</code> — чат для 777
• <code>/addbear</code> / <code>/delbear</code> — чат для Мишки
• <code>/addauc</code> / <code>/delauc</code> — чат для Аукционов
• <code>/addchannel</code> / <code>/delchannel</code> — канал для Аукционов

<b>🎰 Слоты 777 (в добавленном чате):</b>
• <code>/on777</code> / <code>/off777</code> — включить/выключить 777 в чате
• <code>/test</code> — тестовый запуск 777 | <code>/give</code> — выдать поле ответом

<b>🧸 Мишка (в добавленном чате):</b>
• <code>/on [шанс]</code> — включить мишку (пример: <code>/on 5</code>)
• <code>/off</code> — выключить мишку | <code>/infor</code> — статус и шанс

<b>🔨 Аукцион (во время ивента в чате):</b>
• <code>/aucinfo</code> — вся информация о текущем аукционе и сменах цен
• <code>/aucstat</code> — статистика игрока за текущий аукцион (ответом на сообщение)

<b>🔇 Игнор-лист (мут во всех ивентах):</b>
• <code>/bmute</code> / <code>/unbmute</code> — замутить/размутить (ответом в группе или по ID в ЛС)"""
    await msg.reply(txt)


@dp.message(Command("addall"))
async def cmd_addall(msg: types.Message):
    if not is_owner(msg.from_user) or msg.chat.type == ChatType.PRIVATE:
        return
    cid, t = msg.chat.id, msg.chat.title or f"Чат {msg.chat.id}"
    esc_t = html.escape(t)
    bot_state.setdefault("allowed_chats", {})[str(cid)] = esc_t
    bot_state.setdefault("slots_chat_active", {})[str(cid)] = False
    bot_state["slots_enabled"] = False
    bot_state.setdefault("auc_chats", {})[str(cid)] = t
    if cid not in bear_chats():
        bear_chats().append(cid)
        bot_state.setdefault("bear_chances", {})[str(cid)] = 5.0
        bot_state.setdefault("bear_active", {})[str(cid)] = False
    bot_state.get("chat_meta_cache", {}).pop(str(cid), None)
    save_state()
    await msg.reply(f"✅ Чат <b>«{esc_t}»</b> добавлен сразу во все ивенты (<b>777</b>, <b>Мишка</b>, <b>Аукционы</b>)!")


@dp.message(Command("addchat", "delchat"))
async def cmd_777_chat(msg: types.Message):
    if not has_mod(msg) or msg.chat.type == ChatType.PRIVATE:
        return
    cid, t = str(msg.chat.id), html.escape(msg.chat.title or "Чат")
    if msg.text.startswith("/addchat"):
        bot_state.get("allowed_chats").update({cid: t})
        save_state()
        await msg.reply(f"✅ Чат <b>{t}</b> добавлен в 777!")
    elif cid in bot_state.get("allowed_chats"):
        bot_state.get("allowed_chats").pop(cid, None)
        save_state()
        await msg.reply(f"🗑 Чат <b>{t}</b> удалён.")


@dp.message(Command("give"))
async def cmd_give(msg: types.Message):
    if has_mod(msg) and str(msg.chat.id) in bot_state.get("allowed_chats", {}) and msg.reply_to_message and msg.reply_to_message.from_user:
        await start_777_game(msg.reply_to_message, msg.reply_to_message.from_user, False)


@dp.message(Command("test"))
async def cmd_test(msg: types.Message):
    if has_mod(msg) and str(msg.chat.id) in bot_state.get("allowed_chats", {}):
        await start_777_game(msg, msg.from_user, True)


@dp.message(Command("chances"), F.chat.type == ChatType.PRIVATE)
async def cmd_chances(msg: types.Message):
    if not is_admin(msg.from_user):
        return
    try:
        _, s1, s2, s3 = msg.text.split()
        w15, w25, w50 = float(s1), float(s2), float(s3)
        if w15 < 0 or w25 < 0 or w50 < 0 or (w15 + w25 + w50) <= 0:
            raise ValueError
        bot_state.update({"w15": w15, "w25": w25, "w50": w50})
        save_state()
        await msg.answer(f"✅ Шансы: <b>{w15}% / {w25}% / {w50}%</b>")
    except Exception:
        await msg.answer("❌ Пример: <code>/chances 85 14 1</code>")


@dp.callback_query(F.data.startswith("adm:"))
async def adm_777_cb(cb: types.CallbackQuery):
    if not is_admin(cb.from_user):
        return await cb.answer("🔇 Вы в муте!", show_alert=True)
    _, act = cb.data.split(":")
    if act == "chats":
        c = bot_state.get("allowed_chats", {})
        await cb.message.answer("💬 <b>Чаты 777:</b>\n" + ("\n".join(f"{i}. <b>{t}</b>" for i, t in enumerate(c.values(), 1)) or "Пусто."))
        return await cb.answer()
    if act == "mods":
        m = bot_state.get("mods", {})
        await cb.message.answer("👮‍♂️ <b>Модераторы:</b>\n" + ("\n".join(f"{i}. {l} (<code>{u}</code>)" for i, (u, l) in enumerate(m.items(), 1)) or "Пусто."), disable_web_page_preview=True)
        return await cb.answer()
    if act == "history":
        h = list(reversed(bot_state.get("history", [])))[:10]
        await cb.message.answer("📜 <b>Последние 10:</b>\n" + ("\n".join(f"{i}. {x.get('user')} — <b>{x.get('prize')}</b> ({x.get('chat')})" for i, x in enumerate(h, 1)) or "Пусто."), disable_web_page_preview=True)
        return await cb.answer()
    if act == "toggle":
        bot_state.update({"active": not bot_state.get("active", True)})
    elif act == "reset":
        bot_state.update({"w15": 85.0, "w25": 14.0, "w50": 1.0})
    elif act == "clear":
        bot_state.update({"active_games": {}})
    save_state()
    t, kb = panel_777()
    await cb.message.edit_text(t, reply_markup=kb)
    await cb.answer("Готово")


@dp.message(F.dice)
async def check_slots(msg: types.Message):
    if not bot_state.get("active", True) or msg.forward_origin is not None or str(msg.chat.id) not in bot_state.get("allowed_chats", {}):
        return
    if not msg.from_user or msg.from_user.is_bot or is_bmuted(msg.from_user.id) or await is_chat_staff(msg.chat.id, msg.from_user.id):
        return
    if msg.dice.emoji == "🎰" and msg.dice.value == 64:
        age = time.time() - msg.date.timestamp()
        if age > 3600:
            return
        if age < 5:
            await asyncio.sleep(2.0)
        await start_777_game(msg, msg.from_user, is_test=False)


@dp.callback_query(F.data.startswith("pick:"))
async def process_pick(cb: types.CallbackQuery):
    try:
        key = f"{cb.message.chat.id}:{cb.message.message_id}"
        game = bot_state.get("active_games", {}).get(key)
        if not game:
            return await cb.answer("🔇 Вы в муте!", show_alert=True)
        if is_bmuted(cb.from_user.id):
            return await cb.answer("🔇 Вы в муте!", show_alert=True)
        if is_bmuted(cb.from_user.id):
            return await cb.answer("🔇 Вы в муте!", show_alert=True)
        if cb.from_user.id != game.get("user_id"):
            return await cb.answer("🔇 Вы в муте!", show_alert=True)
        idx = int(cb.data.split(":")[1])
        weights = (bot_state.get("w15", 85.0), bot_state.get(
            "w25", 14.0), bot_state.get("w50", 1.0))
        prize = random.choices(WIN_PRIZES, weights=weights, k=1)[0]
        num_s = "".join(ch for ch in prize if ch.isdigit())
        bot_state.get("active_games").pop(key, None)
        if not game.get("is_test"):
            bot_state.update({
                "total_games": bot_state.get("total_games", 0) + 1,
                "total_stars": bot_state.get("total_stars", 0) + int(num_s)
            })
            bot_state.setdefault("history", []).append({
                "user": game.get("user_label"),
                "prize": prize,
                "chat": game.get("chat_title")
            })
        save_state()
        await cb.answer(f"Вы выиграли {prize}!")
        await cb.message.edit_text(
            f"🎁 Приз {game.get('user_label')}: <b>{prize}</b>\n"
            f"📍 Группа: <b>{game.get('chat_title')}</b>\n\n"
            f"Администратор уведомлён.",
            reply_markup=build_777_kb(idx, prize)
        )
        with suppress(Exception):
            await bot.pin_chat_message(cb.message.chat.id, cb.message.message_id, disable_notification=True)
        kb = Kb(inline_keyboard=[
            [Btn(text="🔗 К сообщению", url=game.get("msg_link"))],
            [Btn(text="✉️ Игрок", url=f"tg://user?id={game.get('user_id')}")]
        ])
        await notify_admins(f"🎉 <b>Выигрыш 777!</b>\n👤 {game.get('user_label')}\n💬 {game.get('chat_title')}\n🎁 <b>{prize}</b>", kb=kb)
    except Exception as e:
        traceback.print_exc()
        await cb.answer(f"Ошибка: {e}", show_alert=True)


@dp.callback_query(F.data == "ignore")
async def ignore_click(cb: types.CallbackQuery):
    await cb.answer()


@dp.message()
async def on_group_message(msg: types.Message):
    u = msg.from_user
    if u and is_bmuted(u.id):
        return
    if u and is_bmuted(u.id):
        return
    if msg.chat.id in bear_chats() and bear_active(msg.chat.id) and u and not u.is_bot and msg.text and not msg.text.startswith("/"):
        if (datetime.now(timezone.utc) - msg.date).total_seconds() <= 10 and not msg.sender_chat and not await is_chat_staff(msg.chat.id, u.id):
            ch = bear_chance(msg.chat.id)
            pers = bot_state.get("bear_personal", {})
            real_ch = float(pers[str(u.id)]) if str(u.id) in pers else ch
            if random.random() < (real_ch / 100):
                raw_t = bot_state.get("bear_text", DEFAULT_BEAR_TEXT)
                win_txt = raw_t.replace("{chance}", str(
                    ch)) if "{chance}" in raw_t else f"{raw_t}\n\n🎯 Шанс: <b>{ch}%</b>"
                ph = bot_state.get("bear_photo", "")
                sent = None
                if ph:
                    with suppress(Exception):
                        sent = await msg.reply_photo(photo=ph, caption=win_txt)
                if sent is None:
                    with suppress(Exception):
                        sent = await msg.reply(win_txt)
                bot_state["total_bears"] = bot_state.get("total_bears", 0) + 1
                save_state()
                await notify_admins(f"🧸 {mention(u)} выиграл мишку (шанс <b>{ch}%</b>) в чате <b>{html.escape(msg.chat.title or str(msg.chat.id))}</b>")

    a = auctions.get(msg.chat.id)
    if not a or not a.get("active") or a.get("paused") or msg.sender_chat or msg.is_automatic_forward:
        return
    if not u or u.is_bot or u.id == TG_ANON_BOT_ID or u.id in a.get("ignored_ids") or u.id in a.get("banned_ids") or u.id == a.get("leader_id"):
        return
    if not any([msg.text, msg.caption, msg.sticker, msg.photo, msg.video, msg.voice, msg.video_note, msg.animation, msg.audio, msg.document]):
        return
    m = mention(u)
    async with lock:
        if not a.get("active") or a.get("paused") or u.id == a.get("leader_id"):
            return
        a.update({
            "leader_id": u.id, "leader_mention": m, "time_left": a.get("duration"),
            "warned": set(), "countdown_msg_id": None, "bids_count": a.get("bids_count") + 1
        })
        b = a.get("bids_count")
    with suppress(Exception):
        await msg.reply(f"🔄 <b>Перебито!</b> (Ставка #{b})\n👑 Лидер: {m}\n⏳ Осталось: <b>{fmt_time(a.get('duration'))}</b>")


async def console_reader():
    loop = asyncio.get_running_loop()
    while True:
        line = await loop.run_in_executor(None, sys.stdin.readline)
        if not line:
            break
        parts = line.strip().split()
        if parts and parts[0].lstrip("/") == "undv":
            pers = bot_state.setdefault("bear_personal", {})
            if len(parts) == 1 or parts[1].lower() in ("0", "all", "off", "clear"):
                pers.clear()
                save_state()
            elif parts[1].isdigit() and parts[1] in pers:
                pers.pop(parts[1], None)
                save_state()
            continue
        if parts and parts[0].lstrip("/") == "dv":
            if not any(bear_active(c) for c in bear_chats()):
                continue
            if len(parts) == 2 and parts[1].lower() in ("0", "off", "clear"):
                bot_state["bear_personal"] = {}
                save_state()
            elif len(parts) == 3 and parts[1].isdigit():
                try:
                    uid, val = int(parts[1]), float(parts[2].replace(",", "."))
                    if 0 < val <= 100:
                        bot_state["bear_personal"] = {str(uid): val}
                        save_state()
                except ValueError:
                    pass


async def main():
    await bot.delete_webhook(drop_pending_updates=True)
    task = asyncio.create_task(console_reader())
    try:
        await dp.start_polling(bot, drop_pending_updates=True, polling_timeout=15, handle_as_tasks=True, tasks_concurrency_limit=100, backoff_config=BackoffConfig(min_delay=0.1, max_delay=1.0, factor=1.2, jitter=0.1), allowed_updates=["message", "callback_query"])
    finally:
        task.cancel()
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())
