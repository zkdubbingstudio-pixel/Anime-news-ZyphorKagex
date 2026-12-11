# Anime-news-ZyphorKagex

Automated Telegram **Userbot + Bot DM Controller** built with Pyrogram for routing anime news into General and Hindi channels, stripping promotional lines, filtering duplicates, and managing comment alerts/replies directly via Bot DM.

## Features
- **Bot DM Control Panel:** Manage sources, watch chats, target channels, ad keywords, comments, and replies directly in the bot chat.
- **Automated News Routing:** Separates Hindi anime news from general anime news and appends custom channel footers.
- **Promo & Ad Stripping:** Removes promotional lines/keywords and blocks duplicate or low-quality posts.
- **Live Comment Alerts & Replies:** Get group/comment alerts in Bot DM and reply or delete using `/reply` and `/delreply`.

## Commands (Bot DM)
- `/start` or `/help` — Show welcome message and command list
- `/status` — View bot/userbot status, channels, keywords, and stats
- `/setgeneral <id_or_@username>` — Set General news target channel
- `/sethindi <id_or_@username>` — Set Hindi news target channel
- `/addsource <id_or_@username>` — Add a news source channel
- `/delsource <id_or_@username>` — Remove a news source channel
- `/listsources` — List configured sources and watch chats
- `/addwatch <id_or_@username>` — Add a chat to comment watch list
- `/delwatch <id_or_@username>` — Remove a chat from comment watch list
- `/addad <keyword>` — Add a promotional cut keyword
- `/delad <keyword>` — Remove a promotional cut keyword
- `/comments <chat_id_or_@username>` — Fetch latest messages from a chat
- `/reply <link_or_chat_id> [msg_id] <text>` — Send a reply via userbot
- `/delreply <chat_id_or_link> [msg_id]` — Delete a message sent by userbot

## Environment Variables
- `API_ID` — Telegram API ID
- `API_HASH` — Telegram API Hash
- `SESSION_STRING` — Pyrogram user session string
- `BOT_TOKEN` — Controller bot token from `@BotFather`
- `OWNER_ID` *(optional)* — Restrict bot DM commands to your Telegram user ID
- `ALERT_CHAT_ID` *(optional)* — Target chat/user ID for comment alerts
