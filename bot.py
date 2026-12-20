import asyncio
import json
import os
import random
import re
from aiohttp import web

loop = asyncio.new_event_loop()
asyncio.set_event_loop(loop)

from pyrogram import Client, filters
from pyrogram.errors import FloodWait

API_ID = int(os.environ["API_ID"])
API_HASH = os.environ["API_HASH"]
SESSION_STRING = os.environ["SESSION_STRING"]
BOT_TOKEN = os.environ["BOT_TOKEN"]
OWNER_ID = int(os.environ["OWNER_ID"])
PORT = int(os.environ.get("PORT", "8080"))

CONFIG_FILE = "channels.json"
BRAND_FOOTER = "\n\n— @ZyphorKagex | ZK Dubbing Studio"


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


def clean_caption(raw_caption: str | None) -> str:
    if not raw_caption:
        return ""
    cleaned = re.sub(r"(?i)https?://\S+|t\.me/\S+|@\w+", "", raw_caption).strip()
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return (cleaned + BRAND_FOOTER).strip() if cleaned else BRAND_FOOTER.strip()


# ---------------- BOT DM COMMANDS (NO SAVED MESSAGES) ----------------

@ctrl_bot.on_message(filters.private & filters.user(OWNER_ID) & filters.command("start"))
async def start_cmd(client, message):
    await message.reply_text(
        "ZK Forward Controller Ready.\n\n"
        "/addsource -100...\n"
        "/remsource -100...\n"
        "/settarget -100...\n"
        "/channels"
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
    await message.reply_text(f"Target set to: {cid}")


@ctrl_bot.on_message(filters.private & filters.user(OWNER_ID) & filters.command("channels"))
async def list_channels_cmd(client, message):
    sources_text = "\n".join(f"- {s}" for s in config["sources"]) or "None"
    target_text = str(config["target"]) if config["target"] else "Not set"
    await message.reply_text(f"Target: {target_text}\n\nSources:\n{sources_text}")


# ---------------- USERBOT CLEAN AUTO-COPY (NO FORWARD TAG) ----------------

async def flush_album(group_id: str, from_chat_id: int):
    await asyncio.sleep(1.5)
    messages = album_buffers.pop(group_id, [])
    album_timers.pop(group_id, None)
    if messages:
        await queue.put(("album", from_chat_id, messages))


@user_app.on_message(filters.channel)
async def on_channel_message(client, message):
    if message.chat.id not in config["sources"]:
        return
    if not config["target"] or message.has_protected_content:
        return

    if message.media_group_id:
        gid = f"{message.chat.id}_{message.media_group_id}"
        album_buffers.setdefault(gid, []).append(message)
        if gid not in album_timers:
            album_timers[gid] = asyncio.create_task(flush_album(gid, message.chat.id))
        return

    await queue.put(("single", message.chat.id, message))


async def worker():
    while True:
        kind, from_chat_id, payload = await queue.get()
        target = config["target"]
        if not target:
            queue.task_done()
            continue

        try:
            await asyncio.sleep(random.uniform(3.0, 7.0))

            if kind == "album":
                messages = sorted(payload, key=lambda m: m.id)
                first_caption = clean_caption(
                    next((m.caption for m in messages if m.caption), None)
                )
                await user_app.copy_media_group(
                    chat_id=target,
                    from_chat_id=from_chat_id,
                    message_ids=[m.id for m in messages],
                )
                if first_caption:
                    await user_app.send_message(
                        target,
                        first_caption,
                        disable_web_page_preview=True,
                    )
            else:
                msg = payload
                if msg.text:
                    await user_app.send_message(
                        target,
                        clean_caption(msg.text),
                        disable_web_page_preview=True,
                    )
                else:
                    await msg.copy(
                        target,
                        caption=clean_caption(msg.caption),
                    )
        except FloodWait as e:
            await asyncio.sleep(e.value + 5)
            await queue.put((kind, from_chat_id, payload))
        except Exception as err:
            print(f"Copy error from {from_chat_id}: {err}")
        finally:
            queue.task_done()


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
    await ctrl_bot.start()
    asyncio.create_task(worker())
    print("Userbot + Control Bot running...")
    await asyncio.Event().wait()


if __name__ == "__main__":
    loop.run_until_complete(main())
