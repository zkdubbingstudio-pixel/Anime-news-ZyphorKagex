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
BRAND_FOOTER = "\n\n❗𝕁𝕠𝕚𝕟 ℕ𝕠𝕨 :- @zyphorkagex"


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
        return BRAND_FOOTER.strip()
    cleaned = re.sub(r"(?i)https?://\S+|t\.me/\S+|@\w+", "", raw_caption).strip()
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return f"{cleaned}{BRAND_FOOTER}".strip() if cleaned else BRAND_FOOTER.strip()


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
        "/status"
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
        f"Sources count: {len(config['sources'])}"
    )


# ---------------- USERBOT CLEAN AUTO-COPY ----------------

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

    print(f"[INCOMING] source={chat_id} msg_id={message.id} protected={message.has_protected_content}")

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
                first_caption = clean_caption(
                    next((m.caption for m in messages if m.caption), None)
                )
                copied = await user_app.copy_media_group(
                    chat_id=target,
                    from_chat_id=from_chat_id,
                    message_ids=[m.id for m in messages],
                )
                if copied and first_caption:
                    try:
                        await user_app.edit_message_caption(
                            chat_id=target,
                            message_id=copied[0].id,
                            caption=first_caption,
                        )
                    except Exception as edit_err:
                        print(f"[ALBUM CAPTION WARN] {edit_err}")
                print(f"[COPIED ALBUM] {from_chat_id} -> {target} ({len(messages)} items)")
            else:
                msg = payload
                if msg.text:
                    await user_app.send_message(
                        target,
                        clean_caption(msg.text),
                        disable_web_page_preview=True,
                    )
                else:
                    await user_app.copy_message(
                        chat_id=target,
                        from_chat_id=from_chat_id,
                        message_id=msg.id,
                        caption=clean_caption(msg.caption),
                    )
                print(f"[COPIED MSG] {from_chat_id}:{msg.id} -> {target}")
        except FloodWait as e:
            print(f"[FLOODWAIT] sleeping {e.value + 5}s")
            await asyncio.sleep(e.value + 5)
            await queue.put((kind, from_chat_id, payload))
        except Exception as err:
            print(f"[COPY ERROR] {from_chat_id} -> {target}: {err}")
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
    await warmup_peers()
    await ctrl_bot.start()
    asyncio.create_task(worker())
    print("Userbot + Control Bot running...")
    await asyncio.Event().wait()


if __name__ == "__main__":
    loop.run_until_complete(main())
