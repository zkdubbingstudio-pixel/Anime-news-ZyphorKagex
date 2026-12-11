print("=== NEW BOT.PY STARTED ===")

import asyncio
import json
import os
import re
from difflib import SequenceMatcher

# Python 3.14+ event-loop compatibility (must run before importing pyrogram)
try:
    asyncio.get_event_loop()
except RuntimeError:
    asyncio.set_event_loop(asyncio.new_event_loop())

from pyrogram import Client, filters, idle, utils


def get_env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


def get_required_env(name: str) -> str:
    val = get_env(name, "")
    if not val:
        raise ValueError(f"Missing required environment variable: {name}")
    return val


def parse_channel_id_or_name(raw: str):
    val = raw.strip()
    if not val:
        return None
    if val.startswith("http://") or val.startswith("https://"):
        return None
    if val.lstrip("-").isdigit():
        return int(val)
    return val.lstrip("@").lower()


def parse_channel_list(raw: str):
    channels = []
    for item in raw.split(","):
        parsed = parse_channel_id_or_name(item)
        if parsed is not None and parsed not in channels:
            channels.append(parsed)
    return channels


def parse_reply_target(chat_or_link: str, msg_id_str: str | None = None):
    """
    Support karta hai:
    - https://t.me/c/1234567890/45 (ya .../45/67)
    - https://t.me/username/45 (ya .../45/67)
    - Seedha chat_id + msg_id
    """
    token = chat_or_link.strip()

    m_priv = re.match(r"^https?://t\.me/c/(\d+)/(\d+)(?:/(\d+))?", token)
    if m_priv:
        internal_id = m_priv.group(1)
        target_msg_id = int(m_priv.group(3) or m_priv.group(2))
        return int(f"-100{internal_id}"), target_msg_id

    m_pub = re.match(r"^https?://t\.me/([A-Za-z0-9_]+)/(\d+)(?:/(\d+))?", token)
    if m_pub:
        username = m_pub.group(1).lower()
        if username != "c":
            target_msg_id = int(m_pub.group(3) or m_pub.group(2))
            return username, target_msg_id

    target_chat = parse_channel_id_or_name(token)
    if not target_chat or not msg_id_str:
        return None, None

    try:
        target_msg_id = int(msg_id_str.strip())
    except ValueError:
        return None, None

    return target_chat, target_msg_id


# Safe fallback for Pyrogram peer resolution on unusual negative channel IDs
_orig_get_peer_type = utils.get_peer_type


def _safe_get_peer_type(peer_id: int) -> str:
    try:
        return _orig_get_peer_type(peer_id)
    except ValueError:
        if isinstance(peer_id, int) and peer_id < 0:
            return "channel"
        raise


utils.get_peer_type = _safe_get_peer_type


API_ID = int(get_required_env("API_ID"))
API_HASH = get_required_env("API_HASH")
SESSION_STRING = get_required_env("SESSION_STRING")
BOT_TOKEN = get_required_env("BOT_TOKEN")

PORT_RAW = get_env("PORT", "")
PORT = int(PORT_RAW) if PORT_RAW.isdigit() else 0

OWNER_ID_RAW = get_env("OWNER_ID", "")
OWNER_ID = int(OWNER_ID_RAW) if OWNER_ID_RAW.lstrip("-").isdigit() else None

ALERT_CHAT_RAW = get_env("ALERT_CHAT_ID", "")
ALERT_CHAT_ID = int(ALERT_CHAT_RAW) if ALERT_CHAT_RAW.lstrip("-").isdigit() else None

CONFIG_FILE = "zk_userbot_config.json"

DEFAULT_SOURCES = parse_channel_list(get_env("SOURCE_CHANNELS", ""))
DEFAULT_WATCH_CHATS = parse_channel_list(get_env("COMMENT_WATCH_CHATS", ""))
DEFAULT_GENERAL_TARGET = parse_channel_id_or_name(get_env("GENERAL_TARGET_CHANNEL", ""))
DEFAULT_HINDI_TARGET = parse_channel_id_or_name(get_env("HINDI_TARGET_CHANNEL", ""))

GENERAL_USERNAME = get_env("GENERAL_USERNAME", "zyphorkagex").lstrip("@")
HINDI_USERNAME = get_env("HINDI_USERNAME", "zyphorkagex").lstrip("@")

GENERAL_FOOTER = get_env("GENERAL_FOOTER", f"\n\n❗𝕁𝕠𝕚𝕟 ℕ𝕠𝕨:-@{GENERAL_USERNAME}")
HINDI_FOOTER = get_env("HINDI_FOOTER", f"\n\n❗𝕁𝕠𝕚𝕟 ℕ𝕠𝕨:-@{HINDI_USERNAME}")

LIVE_COMMENT_ALERTS = get_env("LIVE_COMMENT_ALERTS", "true").lower() == "true"

MIN_WORDS = int(get_env("MIN_WORDS", "8"))
SIMILARITY_THRESHOLD = float(get_env("SIMILARITY_THRESHOLD", "0.65"))
MAX_RECENT_POSTS = int(get_env("MAX_RECENT_POSTS", "25"))

DEFAULT_CUT_KEYWORDS = [
    "join now",
    "rainbet",
    "crypto casino",
    "sportsbook",
]

HARD_SPAM_KEYWORDS = [
    "paid promotion",
    "sponsored post",
    "buy now",
    "dm to buy",
    "giveaway",
]

HINDI_NEWS_KEYWORDS = [
    "hindi dub",
    "hindi dubbed",
    "in hindi",
    "hindi trailer",
    "hindi teaser",
    "hindi release",
    "hindi voice",
    "hindi cast",
    "hindi me",
    "hindi mein",
    "crunchyroll hindi",
    "muse india",
    "sony yay",
    "cartoon network india",
]


def load_config() -> dict:
    data = {
        "sources": DEFAULT_SOURCES,
        "watch_chats": DEFAULT_WATCH_CHATS,
        "general_target": DEFAULT_GENERAL_TARGET,
        "hindi_target": DEFAULT_HINDI_TARGET,
        "cut_keywords": DEFAULT_CUT_KEYWORDS.copy(),
    }
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                saved = json.load(f)
                if isinstance(saved.get("sources"), list):
                    data["sources"] = saved["sources"]
                if isinstance(saved.get("watch_chats"), list):
                    data["watch_chats"] = saved["watch_chats"]
                if saved.get("general_target"):
                    data["general_target"] = saved["general_target"]
                if saved.get("hindi_target"):
                    data["hindi_target"] = saved["hindi_target"]
                if isinstance(saved.get("cut_keywords"), list):
                    data["cut_keywords"] = saved["cut_keywords"]
        except Exception as exc:
            print(f"Config load warning: {exc}")
    return data


def save_config(cfg: dict) -> None:
    try:
        with open(CONFIG_FILE, "w", encoding="utf-8") as f:
            json.dump(cfg, f, indent=2)
    except Exception as exc:
        print(f"Config save warning: {exc}")


config = load_config()
recent_general_posts = []
recent_hindi_posts = []
stats = {
    "general_sent": 0,
    "hindi_sent": 0,
    "replies_sent": 0,
    "alerts_sent": 0,
}
resolved_owner_id = OWNER_ID
userbot_ready = False

userbot = Client(
    "zk_anime_userbot",
    api_id=API_ID,
    api_hash=API_HASH,
    session_string=SESSION_STRING,
    in_memory=True,
)

controller_bot = Client(
    "zk_controller_bot",
    api_id=API_ID,
    api_hash=API_HASH,
    bot_token=BOT_TOKEN,
    in_memory=True,
)


def is_owner(message) -> bool:
    if resolved_owner_id is None:
        return True
    if not message.from_user:
        return True
    return message.from_user.id == resolved_owner_id


def get_alert_target():
    return ALERT_CHAT_ID or resolved_owner_id


def normalize_text(text: str) -> str:
    return re.sub(r"\W+", " ", text.lower()).strip()


def clean_line_for_match(line: str) -> str:
    return " ".join(re.sub(r"[^A-Za-z0-9\s]", " ", line).lower().split())


def matches_channel_list(chat, target_list: list) -> bool:
    if not chat or not target_list:
        return False
    if chat.id in target_list:
        return True
    if chat.username and chat.username.lower() in [str(c).lower() for c in target_list]:
        return True
    return False


def strip_promo_and_join_lines(text: str) -> str:
    lines = text.splitlines()
    kept_lines = []
    cut_words = config.get("cut_keywords", DEFAULT_CUT_KEYWORDS)

    for line in lines:
        norm_line = clean_line_for_match(line)
        if not norm_line:
            kept_lines.append(line)
            continue
        if any(kw in norm_line for kw in cut_words):
            break
        kept_lines.append(line)

    return "\n".join(kept_lines)


def is_hindi_anime_news(text: str) -> bool:
    if re.search(r"[\u0900-\u097F]", text):
        return True
    text_lower = text.lower()
    return any(keyword in text_lower for keyword in HINDI_NEWS_KEYWORDS)


def is_duplicate(new_text: str, history_list: list) -> bool:
    clean_new = normalize_text(new_text)
    if not clean_new:
        return True
    for old_text in history_list:
        if SequenceMatcher(None, clean_new, old_text).ratio() >= SIMILARITY_THRESHOLD:
            return True
    return False


def remember_post(raw_text: str, history_list: list) -> None:
    cleaned = normalize_text(raw_text)
    if not cleaned:
        return
    history_list.append(cleaned)
    while len(history_list) > MAX_RECENT_POSTS:
        history_list.pop(0)


def is_low_quality_or_hard_spam(text: str) -> bool:
    without_promo = strip_promo_and_join_lines(text)
    if not without_promo or len(without_promo.split()) < MIN_WORDS:
        return True
    lower_clean = clean_line_for_match(without_promo)
    return any(word in lower_clean for word in HARD_SPAM_KEYWORDS)


def format_caption(text: str, footer: str) -> str:
    cut_text = strip_promo_and_join_lines(text)
    cleaned = re.sub(r"@[A-Za-z0-9_]+", "", cut_text)
    cleaned = re.sub(r"https?://\S+|www\.\S+", "", cleaned)
    cleaned = re.sub(r"[ \t]{2,}", " ", cleaned)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned).strip()
    return f"{cleaned}{footer}"


async def send_clean_post(client, target_chat, message, caption_text: str) -> bool:
    if not target_chat:
        return False
    if message.photo:
        await client.send_photo(
            chat_id=target_chat,
            photo=message.photo.file_id,
            caption=caption_text,
        )
        return True
    if message.video:
        await client.send_video(
            chat_id=target_chat,
            video=message.video.file_id,
            caption=caption_text,
        )
        return True
    if message.animation:
        await client.send_animation(
            chat_id=target_chat,
            animation=message.animation.file_id,
            caption=caption_text,
        )
        return True
    if message.text:
        await client.send_message(
            chat_id=target_chat,
            text=caption_text,
        )
        return True
    return False


WELCOME_AND_COMMANDS_TEXT = (
    "🌸 **Swagat Hai Ani Zyphor Control Panel Mein!** 🌸\n\n"
    "Yahan se aap apne **Anime News Router** aur **Live Comments / Replies** ko "
    "seedha is Bot DM se manage kar sakte hain.\n\n"
    "📋 **Saare Commands:**\n"
    "• `/start` ya `/help` — Welcome message aur commands list\n"
    "• `/status` — Bot, channels, keywords aur stats dekhein\n"
    "• `/setgeneral <id_ya_@username>` — General anime news channel set karein\n"
    "• `/sethindi <id_ya_@username>` — Hindi anime news channel set karein\n"
    "• `/addsource <id_ya_@username>` — News source channel add karein\n"
    "• `/delsource <id_ya_@username>` — News source channel hatayein\n"
    "• `/listsources` — Saare sources aur watch chats dekhein\n"
    "• `/addwatch <id_ya_@username>` — Comment/chat monitor list mein add karein\n"
    "• `/delwatch <id_ya_@username>` — Comment/chat monitor list se hatayein\n"
    "• `/addad <keyword>` — Promo/ad cut keyword add karein\n"
    "• `/delad <keyword>` — Promo/ad cut keyword hatayein\n"
    "• `/comments <chat_id_ya_@username>` — Kisi chat/group ke latest messages dekhein\n"
    "• `/reply <link_ya_chat_id> [msg_id] <text>` — Userbot ke zariye reply/comment bhejein\n"
    "• `/delreply <chat_id_ya_link> [msg_id]` — Userbot ka bheja message delete karein"
)


@controller_bot.on_message(filters.private & filters.command(["start", "help"], prefixes=["/", "."]))
async def bot_cmd_help(client, message):
    if not is_owner(message):
        return
    await message.reply_text(WELCOME_AND_COMMANDS_TEXT)


@controller_bot.on_message(filters.private & filters.command(["addsource"], prefixes=["/", "."]))
async def bot_cmd_add_source(client, message):
    if not is_owner(message):
        return
    parts = message.text.split(maxsplit=1)
    if len(parts) < 2:
        await message.reply_text("❌ Use: `/addsource -1001234567890` ya `/addsource @channel`")
        return
    items = parse_channel_list(parts[1])
    if not items:
        await message.reply_text("❌ Valid channel ID ya `@username` daalen.")
        return
    added = []
    for ch in items:
        if ch not in config["sources"]:
            config["sources"].append(ch)
            added.append(str(ch))
    save_config(config)
    await message.reply_text(
        f"✅ Sources added: {', '.join(added) if added else 'Already added'}\n"
        f"📡 Total Sources: `{len(config['sources'])}`"
    )


@controller_bot.on_message(filters.private & filters.command(["delsource"], prefixes=["/", "."]))
async def bot_cmd_del_source(client, message):
    if not is_owner(message):
        return
    parts = message.text.split(maxsplit=1)
    if len(parts) < 2:
        await message.reply_text("❌ Use: `/delsource -1001234567890`")
        return
    target = parse_channel_id_or_name(parts[1])
    if target in config["sources"]:
        config["sources"].remove(target)
        save_config(config)
        await message.reply_text(f"🗑️ Source removed: `{target}`")
    else:
        await message.reply_text(f"⚠️ `{target}` source list mein nahi mila.")


@controller_bot.on_message(filters.private & filters.command(["listsources"], prefixes=["/", "."]))
async def bot_cmd_list_sources(client, message):
    if not is_owner(message):
        return
    sources = config.get("sources", [])
    watch_chats = config.get("watch_chats", [])
    src_txt = "\n".join(f"• `{s}`" for s in sources) if sources else "None"
    cmt_txt = "\n".join(f"• `{c}`" for c in watch_chats) if watch_chats else "All groups/discussions"
    await message.reply_text(
        f"📡 **Source Channels ({len(sources)}):**\n{src_txt}\n\n"
        f"💬 **Comment Watch Chats ({len(watch_chats)}):**\n{cmt_txt}"
    )


@controller_bot.on_message(filters.private & filters.command(["addwatch"], prefixes=["/", "."]))
async def bot_cmd_add_watch(client, message):
    if not is_owner(message):
        return
    parts = message.text.split(maxsplit=1)
    if len(parts) < 2:
        await message.reply_text("❌ Use: `/addwatch -1001234567890`")
        return
    items = parse_channel_list(parts[1])
    added = []
    for ch in items:
        if ch not in config["watch_chats"]:
            config["watch_chats"].append(ch)
            added.append(str(ch))
    save_config(config)
    await message.reply_text(f"✅ Watch chat added: {', '.join(added) if added else 'Already added'}")


@controller_bot.on_message(filters.private & filters.command(["delwatch"], prefixes=["/", "."]))
async def bot_cmd_del_watch(client, message):
    if not is_owner(message):
        return
    parts = message.text.split(maxsplit=1)
    if len(parts) < 2:
        await message.reply_text("❌ Use: `/delwatch -1001234567890`")
        return
    target = parse_channel_id_or_name(parts[1])
    if target in config["watch_chats"]:
        config["watch_chats"].remove(target)
        save_config(config)
        await message.reply_text(f"🗑️ Watch chat removed: `{target}`")
    else:
        await message.reply_text("⚠️ Watch chat list mein nahi mila.")


@controller_bot.on_message(filters.private & filters.command(["addad"], prefixes=["/", "."]))
async def bot_cmd_add_ad(client, message):
    if not is_owner(message):
        return
    parts = message.text.split(maxsplit=1)
    if len(parts) < 2:
        await message.reply_text("❌ Use: `/addad rainbet`")
        return
    kw = clean_line_for_match(parts[1])
    if kw and kw not in config["cut_keywords"]:
        config["cut_keywords"].append(kw)
        save_config(config)
        await message.reply_text(f"✅ Cut keyword added: `{kw}`")
    else:
        await message.reply_text("⚠️ Keyword pehle se hai ya invalid hai.")


@controller_bot.on_message(filters.private & filters.command(["delad"], prefixes=["/", "."]))
async def bot_cmd_del_ad(client, message):
    if not is_owner(message):
        return
    parts = message.text.split(maxsplit=1)
    if len(parts) < 2:
        await message.reply_text("❌ Use: `/delad rainbet`")
        return
    kw = clean_line_for_match(parts[1])
    if kw in config["cut_keywords"]:
        config["cut_keywords"].remove(kw)
        save_config(config)
        await message.reply_text(f"🗑️ Cut keyword removed: `{kw}`")
    else:
        await message.reply_text("⚠️ Keyword nahi mila.")


@controller_bot.on_message(filters.private & filters.command(["setgeneral"], prefixes=["/", "."]))
async def bot_cmd_set_general(client, message):
    if not is_owner(message):
        return
    parts = message.text.split(maxsplit=1)
    if len(parts) < 2:
        await message.reply_text("❌ Use: `/setgeneral -1001234567890` ya `/setgeneral @username`")
        return
    parsed = parse_channel_id_or_name(parts[1])
    if not parsed:
        await message.reply_text("❌ Valid ID ya `@username` daalen.")
        return
    config["general_target"] = parsed
    save_config(config)
    await message.reply_text(f"✅ General target updated: `{parsed}`")


@controller_bot.on_message(filters.private & filters.command(["sethindi"], prefixes=["/", "."]))
async def bot_cmd_set_hindi(client, message):
    if not is_owner(message):
        return
    parts = message.text.split(maxsplit=1)
    if len(parts) < 2:
        await message.reply_text("❌ Use: `/sethindi -1001234567890` ya `/sethindi @username`")
        return
    parsed = parse_channel_id_or_name(parts[1])
    if not parsed:
        await message.reply_text("❌ Valid ID ya `@username` daalen.")
        return
    config["hindi_target"] = parsed
    save_config(config)
    await message.reply_text(f"✅ Hindi target updated: `{parsed}`")


@controller_bot.on_message(filters.private & filters.command(["comments"], prefixes=["/", "."]))
async def bot_cmd_recent_comments(client, message):
    if not is_owner(message):
        return
    if not userbot_ready:
        await message.reply_text("⚠️ Userbot abhi connect nahi hua.")
        return
    parts = message.text.split(maxsplit=1)
    if len(parts) < 2:
        await message.reply_text("❌ Use: `/comments -1001234567890`")
        return

    target_chat = parse_channel_id_or_name(parts[1])
    if not target_chat:
        await message.reply_text("❌ Valid chat/discussion ID ya username daalen.")
        return

    try:
        items = []
        async for m in userbot.get_chat_history(target_chat, limit=6):
            user_label = (
                m.from_user.first_name
                if m.from_user
                else (m.sender_chat.title if m.sender_chat else "Unknown")
            )
            snippet = (m.text or m.caption or "[Media]").replace("\n", " ")[:90]
            items.append(f"• `ID:{m.id}` | **{user_label}**: {snippet}")

        if not items:
            await message.reply_text(f"📭 `{target_chat}` mein koi messages nahi mile.")
            return

        await message.reply_text(
            f"💬 **Latest Messages in `{target_chat}`:**\n\n"
            + "\n".join(items)
            + f"\n\nReply ke liye: `/reply {target_chat} <ID> Aapka text`"
        )
    except Exception as exc:
        await message.reply_text(f"❌ Fetch error: `{exc}`")


@controller_bot.on_message(filters.private & filters.command(["reply"], prefixes=["/", "."]))
async def bot_cmd_reply_comment(client, message):
    if not is_owner(message):
        return
    if not userbot_ready:
        await message.reply_text("⚠️ Userbot abhi connect nahi hua.")
        return
    raw_parts = message.text.split()
    if len(raw_parts) < 3:
        await message.reply_text(
            "❌ Use:\n"
            "• `/reply https://t.me/channel/45 Aapka comment`\n"
            "• `/reply -1001234567890 45 Aapka comment`"
        )
        return

    first_arg = raw_parts[1]
    if first_arg.startswith("http://") or first_arg.startswith("https://"):
        target_chat, msg_id = parse_reply_target(first_arg)
        reply_text = " ".join(raw_parts[2:]).strip()
    else:
        if len(raw_parts) < 4:
            await message.reply_text("❌ Use: `/reply -1001234567890 45 Aapka comment`")
            return
        target_chat, msg_id = parse_reply_target(first_arg, raw_parts[2])
        reply_text = " ".join(raw_parts[3:]).strip()

    if not target_chat or not msg_id:
        await message.reply_text("❌ Link ya chat ID + Msg ID galat hai.")
        return

    if not reply_text:
        await message.reply_text("❌ Comment/reply text khali nahi ho sakta.")
        return

    try:
        sent_msg = await userbot.send_message(
            chat_id=target_chat,
            text=reply_text,
            reply_to_message_id=msg_id,
        )
        stats["replies_sent"] += 1
        await message.reply_text(
            f"✅ Reply sent in `{target_chat}` (To Msg `{msg_id}`, Sent ID `{sent_msg.id}`)."
        )
    except Exception as exc:
        await message.reply_text(f"❌ Reply error: `{exc}`")


@controller_bot.on_message(filters.private & filters.command(["delreply"], prefixes=["/", "."]))
async def bot_cmd_del_reply(client, message):
    if not is_owner(message):
        return
    if not userbot_ready:
        await message.reply_text("⚠️ Userbot abhi connect nahi hua.")
        return
    raw_parts = message.text.split()
    if len(raw_parts) < 2:
        await message.reply_text(
            "❌ Use:\n"
            "• `/delreply https://t.me/c/1234567890/45/67`\n"
            "• `/delreply -1001234567890 67`"
        )
        return

    first_arg = raw_parts[1]
    if first_arg.startswith("http://") or first_arg.startswith("https://"):
        target_chat, msg_id = parse_reply_target(first_arg)
    else:
        if len(raw_parts) < 3:
            await message.reply_text("❌ Use: `/delreply -1001234567890 67`")
            return
        target_chat, msg_id = parse_reply_target(first_arg, raw_parts[2])

    if not target_chat or not msg_id:
        await message.reply_text("❌ Link ya chat ID + Msg ID galat hai.")
        return

    try:
        await userbot.delete_messages(chat_id=target_chat, message_ids=[msg_id])
        await message.reply_text(f"🗑️ Deleted message `{msg_id}` in `{target_chat}`.")
    except Exception as exc:
        await message.reply_text(f"❌ Delete error: `{exc}`")


@controller_bot.on_message(filters.private & filters.command(["status"], prefixes=["/", "."]))
async def bot_cmd_status(client, message):
    if not is_owner(message):
        return
    await message.reply_text(
        f"🤖 **Ani Zyphor Status**\n\n"
        f"🟢 Bot DM: `Online`\n"
        f"👤 Userbot: `{'Connected' if userbot_ready else 'Limited/Error'}`\n"
        f"📡 Sources: `{len(config['sources'])}`\n"
        f"💬 Watch Chats: `{len(config['watch_chats'])}`\n"
        f"🌐 General Channel: `{config['general_target'] or 'Not Set'}`\n"
        f"🇮🇳 Hindi Channel: `{config['hindi_target'] or 'Not Set'}`\n"
        f"✂️ Cut Keywords: `{', '.join(config['cut_keywords'])}`\n"
        f"📤 Sent: General `{stats['general_sent']}` | Hindi `{stats['hindi_sent']}` | Replies `{stats['replies_sent']}`\n"
        f"🔔 Bot Alerts: `{stats['alerts_sent']}`"
    )


@userbot.on_message(filters.channel)
async def route_anime_news(client, message):
    if not matches_channel_list(message.chat, config.get("sources", [])):
        return

    raw_text = message.text or message.caption or ""
    if is_low_quality_or_hard_spam(raw_text):
        return

    if is_hindi_anime_news(raw_text):
        target_chat = config.get("hindi_target")
        footer = HINDI_FOOTER
        history = recent_hindi_posts
        stat_key = "hindi_sent"
    else:
        target_chat = config.get("general_target")
        footer = GENERAL_FOOTER
        history = recent_general_posts
        stat_key = "general_sent"

    if not target_chat:
        return

    if is_duplicate(raw_text, history):
        return

    final_text = format_caption(raw_text, footer)

    try:
        sent = await send_clean_post(client, target_chat, message, final_text)
        if sent:
            remember_post(raw_text, history)
            stats[stat_key] += 1
    except Exception as exc:
        print(f"Upload error ({target_chat}): {exc}")


@userbot.on_message(filters.group & ~filters.me)
async def live_comment_alert_to_bot(client, message):
    if not LIVE_COMMENT_ALERTS:
        return
    watch_list = config.get("watch_chats", [])
    if watch_list and not matches_channel_list(message.chat, watch_list):
        return

    target = get_alert_target()
    if not target:
        return

    sender = (
        message.from_user.first_name
        if message.from_user
        else (message.sender_chat.title if message.sender_chat else "Unknown")
    )
    txt = (message.text or message.caption or "[Media]").replace("\n", " ")[:140]
    chat_title = message.chat.title or str(message.chat.id)

    try:
        await controller_bot.send_message(
            chat_id=target,
            text=(
                f"💬 **{chat_title}** (`{message.chat.id}`)\n"
                f"🆔 Msg: `{message.id}` | **{sender}**: {txt}\n"
                f"Reply: `/reply {message.chat.id} {message.id} Aapka comment`"
            ),
        )
        stats["alerts_sent"] += 1
    except Exception as exc:
        print(f"Bot alert error: {exc}")


async def _handle_health_client(reader, writer):
    try:
        await reader.read(1024)
        writer.write(
            b"HTTP/1.1 200 OK\r\nContent-Type: text/plain\r\nContent-Length: 2\r\n\r\nOK"
        )
        await writer.drain()
    except Exception:
        pass
    finally:
        try:
            writer.close()
            await writer.wait_closed()
        except Exception:
            pass


async def start_health_server():
    if PORT <= 0:
        return None
    server = await asyncio.start_server(_handle_health_client, "0.0.0.0", PORT)
    print(f"Health port listener active on 0.0.0.0:{PORT}")
    return server


async def main():
    global resolved_owner_id, userbot_ready
    server = await start_health_server()

    await controller_bot.start()
    print("BOT_POLLING_STARTED")

    try:
        await userbot.start()
        me = await userbot.get_me()
        if resolved_owner_id is None and me:
            resolved_owner_id = me.id
        try:
            async for _ in userbot.get_dialogs(limit=20):
                pass
        except Exception as dialog_exc:
            print(f"Dialog warmup note: {dialog_exc}")
        userbot_ready = True
        print(f"USERBOT_CONNECTED (@{me.username or me.id})")
    except Exception as exc:
        userbot_ready = False
        print(f"USERBOT_WARNING: {exc}")

    try:
        await idle()
    finally:
        for client in (controller_bot, userbot):
            try:
                if client.is_connected:
                    await client.stop()
            except Exception as exc:
                print(f"Stop warning: {exc}")

        if server is not None:
            server.close()
            await server.wait_closed()

        loop = asyncio.get_running_loop()
        pending = [
            t
            for t in asyncio.all_tasks(loop)
            if t is not asyncio.current_task(loop) and not t.done()
        ]
        for task in pending:
            task.cancel()
        if pending:
            await asyncio.gather(*pending, return_exceptions=True)


if __name__ == "__main__":
    asyncio.run(main())
