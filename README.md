# ZK Anime News Userbot

In-memory Pyrogram userbot for routing anime news into General and Hindi channels, stripping promo/join/casino lines, deduplicating posts, and viewing/replying to discussion comments via userbot commands.

## Environment Variables
- `API_ID`
- `API_HASH`
- `SESSION_STRING`
- `SOURCE_CHANNELS` (optional comma-separated IDs/usernames)
- `GENERAL_TARGET_CHANNEL` (default: `-1005917934194`)
- `HINDI_TARGET_CHANNEL` (default: `-1005665035817`)
- `GENERAL_USERNAME` (default: `zyphorkagex`)
- `HINDI_USERNAME` (default: `zyphorkagex`)

## Commands (Saved Messages / Self)
- `.addsource <id_or_username>`
- `.delsource <id_or_username>`
- `.listsources`
- `.addwatch <id_or_username>`
- `.delwatch <id_or_username>`
- `.addad <keyword>`
- `.delad <keyword>`
- `.setgeneral <id_or_username>`
- `.sethindi <id_or_username>`
- `.comments <chat_id>`
- `.reply <t.me_link_or_chat_id> [msg_id] <text>`
- `.status`
