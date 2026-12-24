import asyncio
import html
import json
import os
import random
import re
import tempfile
import urllib.request
from aiohttp import web
import feedparser
from bs4 import BeautifulSoup

loop = asyncio.new_event_loop()
asyncio.set_event_loop(loop)

from pyrogram import Client, filters
from pyrogram.enums import ParseMode
from pyrogram.errors import FloodWait

API_ID = int(os.environ.get("API_ID", "39689169"))
API_HASH = os.environ.get("API_HASH", "de063bec4d4c50debd6ba806b6143787")
SESSION_STRING = os.environ["SESSION_STRING"].strip()
BOT_TOKEN = os.environ.get(
    "BOT_TOKEN", "9253101395:AAHDD83rH-RCjT8ZGabajWD4kIG4FVuS8nE"
).strip()
OWNER_ID = int(os.environ["OWNER_ID"])
PORT = int(os.environ.get("PORT", "8080"))

CONFIG_FILE = "channels.json"
MAP_FILE = "msg_map.json"
BRAND_FOOTER = (
    "\n\n📢 Channel: @zyphorkagex\n"
    "💬 Don't miss any update, share with your friends!"
)

MAL_RSS_URL = "https://myanimelist.net/rss/news.xml"
MAL_POLL_SECONDS = int(os.environ.get("MAL_POLL_SECONDS", "600"))
MAL_STATE_FILE = "mal_seen.json"
mal_enabled = os.environ.get("MAL_NEWS_ENABLED", "true").lower() == "true"


def load_config() -> dict:
    if os.path.exists(CONFIG_FILE):
        with open(CONFIG_FILE, "r") as f:
            data = json.load(f)
            data.setdefault("sources", [])
            data.setdefault("target", None)
            return data

    default_sources = [
        int(x.strip())
        for x in os.environ.get("SOURCE_CHANNELS", "").split(",")
        if x.strip()
    ]
    default_target = os.environ.get("TARGET_CHANNEL")
    return {
        "sources": default_sources,
        "target": int(default_target) if default_target else None,
    }


def save_config(cfg: dict):
    with open(CONFIG_FILE, "w") as f:
        json.dump(cfg, f)


config = load_config()


def load_msg_map() -> dict:
    if os.path.exists(MAP_FILE):
        with open(MAP_FILE, "r") as f:
            return json.load(f)
    return {}


def save_msg_map(mapping: dict):
    if len(mapping) > 2000:
        keys = list(mapping.keys())[-2000:]
        mapping = {k: mapping[k] for k in keys}
    with open(MAP_FILE, "w") as f:
        json.dump(mapping, f)


msg_map: dict[str, dict] = load_msg_map()


def load_seen_mal() -> set[str]:
    if os.path.exists(MAL_STATE_FILE):
        with open(MAL_STATE_FILE, "r") as f:
            return set(json.load(f))
    return set()


def save_seen_mal(seen: set[str]):
    with open(MAL_STATE_FILE, "w") as f:
        json.dump(list(seen)[-300:], f)


seen_mal_links = load_seen_mal()

user_app = Client(
    "zk_user_forwarder",
    api_id=API_ID,
    api_hash=API_HASH,
    session_string=SESSION_STRING,
    in_memory=True,
)

ctrl_bot = Client(
    "zk_control_bot",
    api_id=API_ID,
    api_hash=API_HASH,
    bot_token=BOT_TOKEN,
    in_memory=True,
)

queue: asyncio.Queue = asyncio.Queue()
album_buffers: dict[str, list] = {}
album_timers: dict[str, asyncio.Task] = {}


def strip_promo_blocks(raw_text: str) -> str:
    text = raw_text

    promo_patterns = [
        r"(?im)^.*⟣━+⟢.*$",
        r"(?im)^.*[!❗]?\s*𝕁𝕠𝕚𝕟\s*ℕ𝕠𝕨\s*:?-?\s*@?\S*.*$",
        r"(?im)^.*(?:telegram|telegrarm|instagram|whatsapp)\s*(?:chatting\s*)?(?:channel|join\s*now)?\s*:?-?\s*.*$",
        r"(?im)^https?://(?:t\.me|telegram\.me|www\.instagram\.com|instagram\.com|whatsapp\.com|chat\.whatsapp\.com)/\S+\s*$",
    ]
    for pat in promo_patterns:
        text = re.sub(pat, "", text)

    text = re.sub(r"(?i)https?://\S+|t\.me/\S+|@\w+", "", text)
    text = re.sub(r"(?im)^[\s➡️•\-:|]+$", "", text)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    return text


def is_schedule_message(text: str) -> bool:
    upper = text.upper()
    return (
        "TODAY'S ANIME SCHEDULE" in upper
        or "TODAYS ANIME SCHEDULE" in upper
        or "END OF TODAY'S LIST" in upper
        or ("╟─" in text and "╙─" in text)
    )


def restyle_schedule(raw_text: str) -> str:
    cleaned = strip_promo_blocks(raw_text)
    lines = [ln.strip() for ln in cleaned.splitlines() if ln.strip()]

    entries: list[dict] = []
    current: dict | None = None

    for ln in lines:
        if (
            "ANIME SCHEDULE" in ln.upper()
            or "END OF TODAY" in ln.upper()
            or re.match(r"^[╔╚═《✦]+.*$", ln)
        ):
            continue

        item = re.sub(r"^[╟╙]─\s*", "", ln).strip()

        if "❖" in item:
            if current:
                entries.append(current)
            title = item.split("❖", 1)[1].strip()
            current = {"title": title, "ep": "", "sub": "", "dub": ""}
        elif current is not None:
            if "✎" in item:
                current["ep"] = item.split("✎", 1)[1].strip()
            elif "SUB:" in item.upper():
                current["sub"] = re.sub(r"(?i)^.*?sub:\s*", "", item).strip()
            elif "DUB:" in item.upper():
                current["dub"] = re.sub(r"(?i)^.*?dub:\s*", "", item).strip()

    if current:
        entries.append(current)

    if not entries:
        return f"{cleaned}{BRAND_FOOTER}" if cleaned else BRAND_FOOTER.strip()

    out = ["🎬 <b>DAILY ANIME LINEUP • ZYPHORKAGEX</b>", ""]
    for idx, item in enumerate(entries, start=1):
        out.append(f"<b>{idx}. {html.escape(item['title'])}</b>")
        if item["ep"]:
            out.append(f"   ▸ <i>{html.escape(item['ep'])}</i>")
        times = []
        if item["sub"]:
            times.append(f"Sub <code>{html.escape(item['sub'])}</code>")
        if item["dub"]:
            times.append(f"Dub <code>{html.escape(item['dub'])}</code>")
        if times:
            out.append(f"   ▸ {' • '.join(times)}")
        out.append("")

    out.append("━━━━━━━━━━━━━━━━━━━━")
    out.append("📢 Channel: @zyphorkagex")
    out.append("💬 Don't miss any update, share with your friends!")
    return "\n".join(out)


def format_outgoing_text(raw_text: str | None) -> tuple[str, ParseMode | None]:
    if not raw_text:
        return BRAND_FOOTER.strip(), None

    if is_schedule_message(raw_text):
        return restyle_schedule(raw_text), ParseMode.HTML

    cleaned = strip_promo_blocks(raw_text)
    body = f"{cleaned}{BRAND_FOOTER}" if cleaned else BRAND_FOOTER.strip()
    return body, None


def get_message_body(msg) -> str | None:
    if msg.text:
        return msg.text
    if msg.caption:
        return msg.caption
    return None


async def warmup_peers():
    count = 0
    async for _ in user_app.get_dialogs(limit=100):
        count += 1
    print(f"Warmup complete: loaded {count} dialogs.")

    for cid in list(config["sources"]) + ([config["target"]] if config["target"] else []):
        try:
            chat = await user_app.get_chat(cid)
            print(f"Resolved chat {cid}: {chat.title or chat.first_name}")
        except Exception as e:
            print(f"WARN: could not resolve chat {cid}: {e}")


# ---------------- BOT DM COMMANDS ----------------

@ctrl_bot.on_message(filters.private & filters.user(OWNER_ID) & filters.command("start"))
async def start_cmd(client, message):
    await message.reply_text(
        "ZK Forward Controller Ready.\n\n"
        "/addsource -100...\n"
        "/remsource -100...\n"
        "/settarget -100...\n"
        "/channels\n"
        "/status\n"
        "/maltest"
    )


@ctrl_bot.on_message(filters.private & filters.user(OWNER_ID) & filters.command("addsource"))
async def add_source_cmd(client, message):
    if len(message.command) < 2:
        return await message.reply_text("Usage: /addsource -1001234567890")
    try:
        cid = int(message.command[1])
    except ValueError:
        return await message.reply_text("Valid numeric ID daalein (-100...).")

    if cid not in config["sources"]:
        config["sources"].append(cid)
        save_config(config)
        try:
            await user_app.get_chat(cid)
        except Exception as e:
            await message.reply_text(f"Added source: {cid}\nWARN userbot access: {e}")
            return
        await message.reply_text(f"Added source: {cid}")
    else:
        await message.reply_text(f"Source {cid} pehle se list mein hai.")


@ctrl_bot.on_message(filters.private & filters.user(OWNER_ID) & filters.command("remsource"))
async def rem_source_cmd(client, message):
    if len(message.command) < 2:
        return await message.reply_text("Usage: /remsource -1001234567890")
    try:
        cid = int(message.command[1])
    except ValueError:
        return await message.reply_text("Valid numeric ID daalein.")

    if cid in config["sources"]:
        config["sources"].remove(cid)
        save_config(config)
        await message.reply_text(f"Removed source: {cid}")
    else:
        await message.reply_text(f"Source {cid} list mein nahi mila.")


@ctrl_bot.on_message(filters.private & filters.user(OWNER_ID) & filters.command("settarget"))
async def set_target_cmd(client, message):
    if len(message.command) < 2:
        return await message.reply_text("Usage: /settarget -1009876543210")
    try:
        cid = int(message.command[1])
    except ValueError:
        return await message.reply_text("Valid numeric ID daalein.")

    config["target"] = cid
    save_config(config)
    try:
        await user_app.get_chat(cid)
    except Exception as e:
        await message.reply_text(f"Target set to: {cid}\nWARN userbot access: {e}")
        return
    await message.reply_text(f"Target set to: {cid}")


@ctrl_bot.on_message(filters.private & filters.user(OWNER_ID) & filters.command("channels"))
async def list_channels_cmd(client, message):
    sources_text = "\n".join(f"- {s}" for s in config["sources"]) or "None"
    target_text = str(config["target"]) if config["target"] else "Not set"
    await message.reply_text(f"Target: {target_text}\n\nSources:\n{sources_text}")


@ctrl_bot.on_message(filters.private & filters.user(OWNER_ID) & filters.command("status"))
async def status_cmd(client, message):
    me = await user_app.get_me()
    await message.reply_text(
        f"Userbot: {me.first_name} ({me.id})\n"
        f"Queue size: {queue.qsize()}\n"
        f"Target: {config['target']}\n"
        f"Sources count: {len(config['sources'])}\n"
        f"Mapped edits: {len(msg_map)}\n"
        f"MAL Watcher: {'ON' if mal_enabled else 'OFF'}"
    )


@ctrl_bot.on_message(filters.private & filters.user(OWNER_ID) & filters.command("maltest"))
async def mal_test_cmd(client, message):
    target = config.get("target")
    if not target:
        return await message.reply_text("Pehle /settarget -100... set karein.")

    parsed = await asyncio.to_thread(feedparser.parse, MAL_RSS_URL)
    if not parsed.entries:
        return await message.reply_text("MAL RSS feed se koi news nahi mili.")

    entry = parsed.entries[0]
    link = getattr(entry, "link", "https://myanimelist.net/news")
    title = getattr(entry, "title", "Anime News")
    raw_html = getattr(entry, "summary", "")
    soup = BeautifulSoup(raw_html, "html.parser")
    summary = soup.get_text(" ", strip=True)

    rss_img = None
    img_tag = soup.find("img")
    if img_tag and img_tag.get("src"):
        rss_img = img_tag["src"].strip()

    caption = format_mal_card(title, summary, link)
    img_path = await asyncio.to_thread(fetch_mal_image, link, rss_img)
    try:
        if img_path:
            await ctrl_bot.send_photo(
                chat_id=target,
                photo=img_path,
                caption=caption,
                parse_mode=ParseMode.HTML,
            )
        else:
            await ctrl_bot.send_message(
                chat_id=target,
                text=caption,
                parse_mode=ParseMode.HTML,
                disable_web_page_preview=False,
            )
        await message.reply_text(f"MAL preview posted to {target}.")
    except Exception as e:
        await message.reply_text(f"MAL preview failed: {e}")
    finally:
        if img_path and os.path.exists(img_path):
            os.remove(img_path)


# ---------------- USERBOT CLEAN AUTO-COPY & EDIT SYNC ----------------

async def flush_album(group_id: str, from_chat_id: int):
    await asyncio.sleep(1.5)
    messages = album_buffers.pop(group_id, [])
    album_timers.pop(group_id, None)
    if messages:
        await queue.put(("album", from_chat_id, messages))


@user_app.on_message(filters.channel)
async def on_channel_message(client, message):
    chat_id = message.chat.id
    if chat_id not in config["sources"]:
        return

    if message.sticker:
        print(f"[SKIP] Sticker ignored in {chat_id} msg_id={message.id}")
        return

    via_bot = message.via_bot.username if message.via_bot else None
    reply_id = message.reply_to_message_id
    print(
        f"[INCOMING] source={chat_id} msg_id={message.id} "
        f"via_bot={via_bot} reply_to={reply_id} protected={message.has_protected_content}"
    )

    if not config["target"]:
        print("[SKIP] Target channel not set.")
        return

    if message.has_protected_content:
        print(f"[SKIP] Protected content in {chat_id} msg_id={message.id}")
        return

    if message.media_group_id:
        gid = f"{chat_id}_{message.media_group_id}"
        album_buffers.setdefault(gid, []).append(message)
        if gid not in album_timers:
            album_timers[gid] = asyncio.create_task(flush_album(gid, chat_id))
        return

    await queue.put(("single", chat_id, message))


@user_app.on_edited_message(filters.channel)
async def on_edited_channel_message(client, message):
    chat_id = message.chat.id
    target = config.get("target")
    if chat_id not in config["sources"] or not target:
        return

    if message.sticker:
        return

    key = f"{chat_id}:{message.id}"
    mapped = msg_map.get(key)
    if not mapped:
        print(f"[EDIT SKIP] No target mapping for {key}")
        return

    target_chat_id = mapped["target_chat_id"]
    target_msg_id = mapped["target_msg_id"]
    kind = mapped.get("kind", "text")
    body = get_message_body(message)
    new_text, parse_mode = format_outgoing_text(body)

    try:
        if kind == "text":
            await user_app.edit_message_text(
                chat_id=target_chat_id,
                message_id=target_msg_id,
                text=new_text,
                parse_mode=parse_mode,
                disable_web_page_preview=True,
            )
        else:
            await user_app.edit_message_caption(
                chat_id=target_chat_id,
                message_id=target_msg_id,
                caption=new_text,
                parse_mode=parse_mode,
            )
        print(f"[EDITED SYNC] {key} -> {target_chat_id}:{target_msg_id}")
    except Exception as err:
        print(f"[EDIT ERROR] {key} -> {target_chat_id}:{target_msg_id}: {err}")


async def worker():
    while True:
        kind, from_chat_id, payload = await queue.get()
        target = config["target"]
        if not target:
            queue.task_done()
            continue

        try:
            await asyncio.sleep(random.uniform(2.5, 5.5))

            if kind == "album":
                messages = sorted(payload, key=lambda m: m.id)
                raw_first = next((m.caption for m in messages if m.caption), None)
                first_caption, parse_mode = format_outgoing_text(raw_first)
                copied = await user_app.copy_media_group(
                    chat_id=target,
                    from_chat_id=from_chat_id,
                    message_ids=[m.id for m in messages],
                )
                if copied:
                    msg_map[f"{from_chat_id}:{messages[0].id}"] = {
                        "target_chat_id": target,
                        "target_msg_id": copied[0].id,
                        "kind": "media",
                    }
                    save_msg_map(msg_map)

                    if first_caption:
                        try:
                            await user_app.edit_message_caption(
                                chat_id=target,
                                message_id=copied[0].id,
                                caption=first_caption,
                                parse_mode=parse_mode,
                            )
                        except Exception as edit_err:
                            print(f"[ALBUM CAPTION WARN] {edit_err}")
                print(f"[COPIED ALBUM] {from_chat_id} -> {target} ({len(messages)} items)")
            else:
                msg = payload
                reply_target_id = None
                if msg.reply_to_message_id:
                    parent = msg_map.get(f"{from_chat_id}:{msg.reply_to_message_id}")
                    if parent and parent["target_chat_id"] == target:
                        reply_target_id = parent["target_msg_id"]

                if msg.text:
                    text_out, parse_mode = format_outgoing_text(msg.text)
                    sent = await user_app.send_message(
                        target,
                        text_out,
                        parse_mode=parse_mode,
                        reply_to_message_id=reply_target_id,
                        disable_web_page_preview=True,
                    )
                    msg_map[f"{from_chat_id}:{msg.id}"] = {
                        "target_chat_id": target,
                        "target_msg_id": sent.id,
                        "kind": "text",
                    }
                    save_msg_map(msg_map)
                else:
                    caption_out, parse_mode = format_outgoing_text(msg.caption)
                    copied_id = await user_app.copy_message(
                        chat_id=target,
                        from_chat_id=from_chat_id,
                        message_id=msg.id,
                        caption=caption_out,
                        reply_to_message_id=reply_target_id,
                    )
                    target_msg_id = getattr(copied_id, "id", copied_id)
                    msg_map[f"{from_chat_id}:{msg.id}"] = {
                        "target_chat_id": target,
                        "target_msg_id": target_msg_id,
                        "kind": "media",
                    }
                    save_msg_map(msg_map)
                    if parse_mode == ParseMode.HTML:
                        try:
                            await user_app.edit_message_caption(
                                chat_id=target,
                                message_id=target_msg_id,
                                caption=caption_out,
                                parse_mode=parse_mode,
                            )
                        except Exception:
                            pass
                print(f"[COPIED MSG] {from_chat_id}:{msg.id} -> {target}")
        except FloodWait as e:
            print(f"[FLOODWAIT] sleeping {e.value + 5}s")
            await asyncio.sleep(e.value + 5)
            await queue.put((kind, from_chat_id, payload))
        except Exception as err:
            print(f"[COPY ERROR] {from_chat_id} -> {target}: {err}")
        finally:
            queue.task_done()


# ---------------- MYANIMELIST AUTO-NEWS WATCHER ----------------

def extract_release_line(summary_text: str) -> str:
    m = re.search(
        r"\b(release|premieres?|coming|winter|spring|summer|fall|autumn|january|february|march|april|may|june|july|august|september|october|november|december|\d{4})\b.*",
        summary_text,
        re.IGNORECASE,
    )
    if not m:
        return ""
    return m.group(0).strip()[:90]


def fetch_mal_image(article_url: str, fallback_url: str | None) -> str | None:
    img_url = fallback_url
    try:
        req = urllib.request.Request(article_url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=12) as resp:
            soup = BeautifulSoup(resp.read().decode("utf-8", errors="ignore"), "html.parser")
            og = soup.find("meta", property="og:image")
            if og and og.get("content"):
                img_url = og["content"].strip()
    except Exception:
        pass

    if not img_url:
        return None

    try:
        ext = ".jpg"
        if ".png" in img_url.lower():
            ext = ".png"
        elif ".webp" in img_url.lower():
            ext = ".webp"
        tmp = tempfile.NamedTemporaryFile(delete=False, suffix=ext)
        req = urllib.request.Request(img_url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=15) as resp:
            tmp.write(resp.read())
        tmp.close()
        return tmp.name
    except Exception:
        return None


def format_mal_card(title: str, summary: str, link: str) -> str:
    clean_title = html.escape(title.strip())
    clean_summary = html.escape(re.sub(r"\s+", " ", summary).strip())[:240]
    release_hint = extract_release_line(summary)
    release_block = (
        f"\n📅 <b>Release:</b> {html.escape(release_hint)}" if release_hint else ""
    )

    return (
        f"📣 <b>{clean_title}</b>\n\n"
        f"<blockquote>{clean_summary}</blockquote>"
        f"{release_block}\n"
        f"🔗 <a href=\"{html.escape(link)}\">Read on MyAnimeList</a>\n"
        f"━━━━━━━━━━━━━━━━━━━━━━━━\n"
        f"📢 <b>Channel:</b> @zyphorkagex\n"
        f"💬 Don't miss any update, share with your friends!"
    )


async def mal_news_watcher():
    if not seen_mal_links:
        parsed = await asyncio.to_thread(feedparser.parse, MAL_RSS_URL)
        for entry in parsed.entries[:25]:
            link = getattr(entry, "link", None)
            if link:
                seen_mal_links.add(link)
        save_seen_mal(seen_mal_links)

    while True:
        try:
            target = config.get("target")
            if mal_enabled and target:
                parsed = await asyncio.to_thread(feedparser.parse, MAL_RSS_URL)
                entries = list(reversed(parsed.entries[:15]))

                for entry in entries:
                    link = getattr(entry, "link", None)
                    if not link or link in seen_mal_links:
                        continue

                    title = getattr(entry, "title", "Anime News")
                    raw_html = getattr(entry, "summary", "")
                    soup = BeautifulSoup(raw_html, "html.parser")
                    summary = soup.get_text(" ", strip=True)

                    rss_img = None
                    img_tag = soup.find("img")
                    if img_tag and img_tag.get("src"):
                        rss_img = img_tag["src"].strip()

                    caption = format_mal_card(title, summary, link)
                    img_path = await asyncio.to_thread(fetch_mal_image, link, rss_img)

                    try:
                        if img_path:
                            await ctrl_bot.send_photo(
                                chat_id=target,
                                photo=img_path,
                                caption=caption,
                                parse_mode=ParseMode.HTML,
                            )
                        else:
                            await ctrl_bot.send_message(
                                chat_id=target,
                                text=caption,
                                parse_mode=ParseMode.HTML,
                                disable_web_page_preview=False,
                            )
                        seen_mal_links.add(link)
                        save_seen_mal(seen_mal_links)
                        await asyncio.sleep(4)
                    finally:
                        if img_path and os.path.exists(img_path):
                            os.remove(img_path)
        except Exception as e:
            print(f"[MAL WATCHER ERROR] {e}")

        await asyncio.sleep(MAL_POLL_SECONDS)


# ---------------- RENDER HEALTH CHECK ----------------

async def health_handler(request):
    return web.Response(text="OK")


async def start_web_server():
    web_app = web.Application()
    web_app.router.add_get("/", health_handler)
    runner = web.AppRunner(web_app)
    await runner.setup()
    site = web.TCPSite(runner, "0.0.0.0", PORT)
    await site.start()


async def main():
    await start_web_server()
    await user_app.start()
    await warmup_peers()
    await ctrl_bot.start()
    asyncio.create_task(worker())
    asyncio.create_task(mal_news_watcher())
    print("Userbot + Control Bot + MAL Watcher running...")
    await asyncio.Event().wait()


if __name__ == "__main__":
    loop.run_until_complete(main())
