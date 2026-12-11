import asyncio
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


def parse_id_or_name(raw: str):
    val = raw.strip()
    if not val:
        return None
    if val.lstrip("-").isdigit():
        return int(val)
    return val.lstrip("@").lower()


def parse_list(raw: str):
    items = []
    for part in raw.split(","):
        parsed = parse_id_or_name(part)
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

SOURCE_CHANNELS = parse_list(get_env("SOURCE_CHANNELS", ""))
TARGET_CHANNEL = parse_id_or_name(get_env("TARGET_CHANNEL", ""))
FOOTER_TEXT = get_env("FOOTER_TEXT", "")

PORT_RAW = get_env("PORT", "")
PORT = int(PORT_RAW) if PORT_RAW.isdigit() else 0

recent_posts = []

userbot = Client(
    "simple_news_forwarder",
    api_id=API_ID,
    api_hash=API_HASH,
    session_string=SESSION_STRING,
    in_memory=True,
)


def is_source_chat(chat) -> bool:
    if not chat or not SOURCE_CHANNELS:
        return False
    if chat.id in SOURCE_CHANNELS:
        return True
    if chat.username and chat.username.lower() in [str(x).lower() for x in SOURCE_CHANNELS]:
        return True
    return False


def normalize_text(text: str) -> str:
    return re.sub(r"\W+", " ", text.lower()).strip()


def is_duplicate(text: str) -> bool:
    clean_new = normalize_text(text)
    if not clean_new:
        return True
    for old in recent_posts:
        if SequenceMatcher(None, clean_new, old).ratio() >= 0.70:
            return True
    return False


def remember_post(text: str) -> None:
    cleaned = normalize_text(text)
    if cleaned:
        recent_posts.append(cleaned)
        while len(recent_posts) > 30:
            recent_posts.pop(0)


def build_text(raw_text: str) -> str:
    cleaned = raw_text.strip()
    if FOOTER_TEXT:
        return f"{cleaned}{FOOTER_TEXT}" if cleaned else FOOTER_TEXT.strip()
    return cleaned


@userbot.on_message(filters.channel)
async def forward_news(client, message):
    if not TARGET_CHANNEL or not is_source_chat(message.chat):
        return

    raw_text = message.text or message.caption or ""
    if is_duplicate(raw_text):
        return

    final_text = build_text(raw_text)

    try:
        if message.photo:
            await client.send_photo(
                chat_id=TARGET_CHANNEL,
                photo=message.photo.file_id,
                caption=final_text or None,
            )
        elif message.video:
            await client.send_video(
                chat_id=TARGET_CHANNEL,
                video=message.video.file_id,
                caption=final_text or None,
            )
        elif message.animation:
            await client.send_animation(
                chat_id=TARGET_CHANNEL,
                animation=message.animation.file_id,
                caption=final_text or None,
            )
        elif final_text:
            await client.send_message(
                chat_id=TARGET_CHANNEL,
                text=final_text,
            )
        else:
            return

        remember_post(raw_text)
        print(f"Forwarded news from {message.chat.id} -> {TARGET_CHANNEL}")
    except Exception as exc:
        print(f"Forward error: {exc}")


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
    print(f"Health server on 0.0.0.0:{PORT}")
    return server


async def main():
    server = await start_health()
    await userbot.start()
    me = await userbot.get_me()
    print(f"SIMPLE NEWS FORWARDER STARTED as @{me.username or me.id}")

    try:
        await idle()
    finally:
        if userbot.is_connected:
            await userbot.stop()
        if server is not None:
            server.close()
            await server.wait_closed()


if __name__ == "__main__":
    asyncio.run(main())
