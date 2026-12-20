from pyrogram import filters
from pyrogram.handlers import CallbackQueryHandler, ChatMemberUpdatedHandler, MessageHandler

import config
import pipeline

from . import admin, channels, post, router, settings, start  # noqa: F401  (importing registers the callbacks)

COMMANDS = ["start", "help", "about", "channels", "settings", "post", "stats", "broadcast", "cancel", "addchannel"]


async def _addchannel(client, message):
    import state
    import ui
    if not config.is_owner(message.from_user.id):
        await message.reply_text(router.LOCKED)
        return
    state.set_(message.from_user.id, "addchan")
    await message.reply_text(ui.bq(ui.sc("➕ send the channel id, @username or forward a post from it (i must be admin there).")))


def register(app) -> None:
    private = filters.private
    cmd = lambda name: filters.command(name) & private  # noqa: E731
    app.add_handler(MessageHandler(start.on_start, cmd("start")), 0)
    app.add_handler(MessageHandler(start.on_help, cmd("help")), 0)
    app.add_handler(MessageHandler(start.on_about, cmd("about")), 0)
    app.add_handler(MessageHandler(start.on_cancel, cmd("cancel")), 0)
    app.add_handler(MessageHandler(channels.on_channels_cmd, cmd("channels")), 0)
    app.add_handler(MessageHandler(settings.on_settings_cmd, cmd("settings")), 0)
    app.add_handler(MessageHandler(post.on_post_cmd, cmd("post")), 0)
    app.add_handler(MessageHandler(admin.on_stats, cmd("stats")), 0)
    app.add_handler(MessageHandler(admin.on_broadcast, cmd("broadcast")), 0)
    app.add_handler(MessageHandler(_addchannel, cmd("addchannel")), 0)
    app.add_handler(CallbackQueryHandler(router.on_callback), 0)
    app.add_handler(ChatMemberUpdatedHandler(channels.on_my_member), 0)
    # files uploaded to the database channel
    app.add_handler(MessageHandler(pipeline.on_db_file, filters.channel & filters.chat(config.DB_CHANNEL) &
                                   (filters.document | filters.video)), 0)
    # whatever the owner types while a flow is waiting for it (never commands)
    app.add_handler(MessageHandler(router.on_input, private & ~filters.command(COMMANDS)), 1)
