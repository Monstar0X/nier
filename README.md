# Auto Post Maker Bot

Upload episodes to a **database channel** → the bot builds the post with **quality buttons** (480p / 720p / 1080p / HD-RIP) in the
anime's own channel, plus a second post (different thumbnail) in the **main channel** that links to that channel.
The download buttons are private deep links (file-store style), so users get the file from the bot.

Built on Kurigram like your three bots: menu style and deep links from *Galaxy Rin*, coloured buttons and channel posting from
*Poster*, caption/metadata ideas from *Auto Anime*. **No leeching / RSS / encoding** — it only works with files you upload.

## Setup
1. `cp .env.sample .env` and fill it in (`OWNER_ID`, `DB_CHANNEL`, `MAIN_CHANNEL`, bot token, API id/hash).
2. Add the bot as **admin** to the database channel, the main channel (post + edit rights) and every anime channel.
3. `pip install -r requirements.txt && python3 main.py` (or `docker build`).

## How it works
* Add the bot as admin to a channel (e.g. *Overgeared*) → it reads the channel name and creates the entry itself (you get a DM).
  Manual fallback: **Channels → Add Channel**.
* Upload files to the database channel named like `[S01EP12] overgeared [Hdrip] [Dual].mkv`
  * `S01` season · `EP12` / `E12` episode · name · quality `480p 720p 1080p HDRip` · audio `Dual` / `Multi` / `Sub`
  * Dual → **Dual Audio**, Multi → **Multi Audio**, Sub → **Japanese [English Sub]**
  * `Name.S01E12.720p.Dual.mkv` and `[Group] Name - 12 (1080p).mkv` work too.
* The file is matched to its channel by name (emoji / `| Dual Audio` / `Season 2` decorations are ignored). If nothing matches,
  you get a DM with the channel list — pick one and the bot remembers that name as an alias.
* The bot waits `POST_DELAY` seconds for the other qualities, then posts. A quality that arrives later **edits** the post (adds its
  button); the main-channel post is made once per episode.
* Genres and artwork come from AniList (cached). Everything can be overridden per channel.

### Posting options (Settings, except Batch which is per channel)
* **Sequence** (default ON): posts are published in order — S01 1,2,3… then S02 1,2,3… — once uploads pause for `Delay` seconds,
  no matter in which order the files were uploaded. OFF = each episode posts on its own timer.
* **Batch** (per channel: open the channel → `📚 Batch`, default OFF): ON = one post per season (`Episodes: 01-12`) whose buttons (`480p • 12 Eps`, `720p • 12 Eps`…) send
  *all* episodes of that quality in order. The post and its main-channel twin update their range when more episodes arrive.
  OFF = one post per episode.
* **AniList Art**: `16:9` (default) = the trailer frame if AniList has a YouTube trailer, otherwise the cover composed into a
  1280×720 frame (needs Pillow) · `Banner` = AniList's wide banner (≈4.7:1) · `Poster` = the portrait cover.
* **Same Thumb** (global, and per channel): the main-channel post reuses the channel post's thumbnail.
* **Sticker**: sent right after every *new* post (not after edits). On/Off, where (Both / Channel / Main) and `Set Sticker`.
  The default is the id from `STICKER` in `.env` — Telegram file ids can be bot-specific, so if it fails the bot DMs you; just send it a new sticker.

## Menus (everyone can look, only `OWNER_ID` can use)
* **/start** → Channels · Settings · Create Post · Stats · About · Help
* **Channels** → Add / Remove / Channels List → open a channel:
  Thumbnail · Caption · **Create Post** · Main Thumbnail · Main Caption · Title · Genres · Link · Aliases · Auto/Main toggles
* **/post** → **Create Post** (2-column channel list, 8 per page, Next/Back) or **Edit Posts**
  * send one or many messages of any type; each gets *Add URL Buttons* (`Text - url - style:green | Text 2 - url`),
    *Send Silently / Notify*, *Delete Message*; then **Preview / Send / Delete / Back**
  * **Edit Posts** lists the posts the bot made (auto and custom): edit text/caption, edit or remove buttons, delete
* **Settings** → auto/main post, delay, buttons per row, file size on buttons, button colour, default thumbnails/captions,
  community name + link, main-button text, protect files, auto-delete, owner alerts, force-subscribe channels

### Caption placeholders
`{title} {season} {episode} {audio} {genres} {community} {channel}` — a line whose placeholder is empty is dropped.
Thumbnail order: channel custom → AniList artwork (cover for the channel post, banner for the main post) → global default.

## Notes
* Poster's "custom posters" are not needed here: thumbnails are AniList art or **your own image** per channel / globally.
* Restarting is safe: unposted episodes are re-queued and auto-delete timers are restored.
* Existing Galaxy Rin links keep working (same payload format) as long as `DB_CHANNEL` is the same.
* Run the tests: `python3 -m pytest` (uses a stub of pyrogram, no network).
