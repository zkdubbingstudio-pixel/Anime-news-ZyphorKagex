import asyncio
import json
import os
import re
from difflib import SequenceMatcher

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


def parse_channel(raw: str):
    val = raw.strip()
    if not val:
        return None
    if val.lstrip("-").isdigit():
        return int(val)
    return val.lstrip("@").lower()


def parse_channel_list(raw: str):
    items = []
    for part in raw.split(","):
        parsed = parse_channel(part)
        if parsed is not None and parsed not in items:
            items.append(parsed)
    return items


# Pyrogram negative channel ID fallback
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

HINDI_TARGET = -1005665035817
GENERAL_TARGET = -1005917934194

CONFIG_FILE = "news_sources_config.json"

HINDI_KEYWORDS = [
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


def load_sources() -> list:
    sources = parse_channel_list(get_env("SOURCE_CHANNELS", ""))
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data.get("sources"), list):
                    for s in data["sources"]:
                        if s not in sources:
                            sources.append(s)
        except Exception as exc:
            print(f"Load sources warning: {exc}")
    return sources


def save_sources(sources: list) -> None:
    try:
        with open(CONFIG_FILE, "w", encoding="utf-8") as f:
            json.dump({"sources": sources}, f, indent=2)
    except Exception as exc:
        print(f"Save sources warning: {exc}")


SOURCE_CHANNELS = load_sources()
recent_hindi = []
recent_general = []
resolved_owner_id = OWNER_ID

userbot = Client(
    "zk_news_userbot",
    api_id=API_ID,
    api_hash=API_HASH,
    session_string=SESSION_STRING,
    in_memory=True,
)

controller_bot = Client(
    "zk_news_bot",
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


def is_source_chat(chat) -> bool:
    if not chat or not SOURCE_CHANNELS:
        return False
    if chat.id in SOURCE_CHANNELS:
        return True
    if chat.username and chat.username.lower() in [str(c).lower() for c in SOURCE_CHANNELS]:
        return True
    return False


def is_hindi_news(text: str) -> bool:
    if re.search(r"[\u0900-\u097F]", text):
        return True
    low = text.lower()
    return any(k in low for k in HINDI_KEYWORDS)


def normalize_text(text: str) -> str:
    return re.sub(r"\W+", " ", text.lower()).strip()


def is_duplicate(text: str, history: list) -> bool:
    norm = normalize_text(text)
    if not norm:
        return True
    for old in history:
        if SequenceMatcher(None, norm, old).ratio() >= 0.70:
            return True
    return False


def remember(text: str, history: list) -> None:
    norm = normalize_text(text)
    if norm:
        history.append(norm)
        while len(history) > 30:
            history.pop(0)


@controller_bot.on_message(filters.private & filters.command(["start", "help"], prefixes=["/", "."]))
async def cmd_start(client, message):
    if not is_owner(message):
        return
    await message.reply_text(
        "🤖 **Anime News Forwarder Commands**\n\n"
        "• `/addsource <id_ya_@username>` — Source channel add karein\n"
        "• `/delsource <id_ya_@username>` — Source channel hatayein\n"
        "• `/listsources` — Saare source channels dekhein\n"
        "• `/status` — Targets aur sources ka status dekhein\n\n"
        f"🇮🇳 Hindi News: `{HINDI_TARGET}`\n"
        f"📰 Baaki Saari News: `{GENERAL_TARGET}`"
    )


@controller_bot.on_message(filters.private & filters.command(["addsource"], prefixes=["/", "."]))
async def cmd_add_source(client, message):
    if not is_owner(message):
        return
    parts = message.text.split(maxsplit=1)
    if len(parts) < 2:
        await message.reply_text("❌ Use: `/addsource -1001234567890` ya `/addsource @channel`")
        return
    new_items = parse_channel_list(parts[1])
    if not new_items:
        await message.reply_text("❌ Valid channel ID ya `@username` daalen.")
        return
    added = []
    for item in new_items:
        if item not in SOURCE_CHANNELS:
            SOURCE_CHANNELS.append(item)
            added.append(str(item))
    save_sources(SOURCE_CHANNELS)
    await message.reply_text(
        f"✅ Added: {', '.join(added) if added else 'Already in list'}\n"
        f"📡 Total Sources: `{len(SOURCE_CHANNELS)}`"
    )


@controller_bot.on_message(filters.private & filters.command(["delsource"], prefixes=["/", "."]))
async def cmd_del_source(client, message):
    if not is_owner(message):
        return
    parts = message.text.split(maxsplit=1)
    if len(parts) < 2:
        await message.reply_text("❌ Use: `/delsource -1001234567890`")
        return
    target = parse_channel(parts[1])
    if target in SOURCE_CHANNELS:
        SOURCE_CHANNELS.remove(target)
        save_sources(SOURCE_CHANNELS)
        await message.reply_text(f"🗑️ Removed: `{target}`")
    else:
        await message.reply_text(f"⚠️ `{target}` list mein nahi mila.")


@controller_bot.on_message(filters.private & filters.command(["listsources"], prefixes=["/", "."]))
async def cmd_list_sources(client, message):
    if not is_owner(message):
        return
    if not SOURCE_CHANNELS:
        await message.reply_text("📭 Abhi koi source channel add nahi hai. `/addsource` se add karein.")
        return
    lines = "\n".join(f"• `{s}`" for s in SOURCE_CHANNELS)
    await message.reply_text(f"📡 **Source Channels ({len(SOURCE_CHANNELS)}):**\n{lines}")


@controller_bot.on_message(filters.private & filters.command(["status"], prefixes=["/", "."]))
async def cmd_status(client, message):
    if not is_owner(message):
        return
    await message.reply_text(
        f"✅ **Status**\n"
        f"📡 Sources: `{len(SOURCE_CHANNELS)}`\n"
        f"🇮🇳 Hindi Target: `{HINDI_TARGET}`\n"
        f"📰 General/All Target: `{GENERAL_TARGET}`"
    )


@userbot.on_message(filters.channel)
async def on_channel_news(client, message):
    if not is_source_chat(message.chat):
        return

    raw_text = (message.text or message.caption or "").strip()
    if is_hindi_news(raw_text):
        target = HINDI_TARGET
        history = recent_hindi
    else:
        target = GENERAL_TARGET
        history = recent_general

    if is_duplicate(raw_text, history):
        return

    try:
        if message.photo:
            await client.send_photo(
                chat_id=target,
                photo=message.photo.file_id,
                caption=raw_text or None,
            )
        elif message.video:
            await client.send_video(
                chat_id=target,
                video=message.video.file_id,
                caption=raw_text or None,
            )
        elif message.animation:
            await client.send_animation(
                chat_id=target,
                animation=message.animation.file_id,
                caption=raw_text or None,
            )
        elif raw_text:
            await client.send_message(chat_id=target, text=raw_text)
        else:
            return

        remember(raw_text, history)
        print(f"Sent news from {message.chat.id} -> {target}")
    except Exception as exc:
        print(f"Send error to {target}: {exc}")


async def _handle_health(reader, writer):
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


async def start_health():
    if PORT <= 0:
        return None
    server = await asyncio.start_server(_handle_health, "0.0.0.0", PORT)
    return server


async def main():
    global resolved_owner_id
    server = await start_health()
    await controller_bot.start()
    print("BOT_STARTED")

    try:
        await userbot.start()
        me = await userbot.get_me()
        if resolved_owner_id is None and me:
            resolved_owner_id = me.id
        print(f"USERBOT_STARTED (@{me.username or me.id})")
    except Exception as exc:
        print(f"USERBOT_ERROR: {exc}")

    try:
        await idle()
    finally:
        for c in (controller_bot, userbot):
            try:
                if c.is_connected:
                    await c.stop()
            except Exception:
                pass
        if server is not None:
            server.close()
            await server.wait_closed()


if __name__ == "__main__":
    asyncio.run(main())
