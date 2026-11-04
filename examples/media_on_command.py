"""Play clips when chat asks for them.

    python run.py --rules examples/media_on_command.py

Put the files in the `media/` folder (or use full URLs). Missing files are
skipped with a warning, so it is safe to try without them.

`play_media` sends the clip to OBS when OBS is connected, and to the browser
overlay otherwise.
"""

from itc.actions import callback, play_media
from itc.media import MediaItem
from itc.triggers import CooldownTrigger, KeywordTrigger

CLIPS = {
    "!dance": "dance.mp4",
    "!fail": "fail.mp4",
    "!airhorn": "airhorn.mp3",
}


def setup(bot) -> None:
    for command, filename in CLIPS.items():
        bot.rules.add(
            # One clip per command per 15 seconds, shared by all viewers.
            CooldownTrigger(KeywordTrigger(command), seconds=15),
            play_media(filename, volume=0.7),
            name=f"clip-{command.lstrip('!')}",
        )

    # Remote media works too (no local file needed).
    async def cat(ctx):
        await ctx.bot.media.enqueue(
            MediaItem("https://cataas.com/cat", kind="image", duration=4,
                      source="overlay", title="cat")
        )

    # `!cat` is rate limited per user instead of globally.
    bot.rules.add(
        CooldownTrigger(KeywordTrigger("!cat"), seconds=30, global_cooldown=False),
        callback(cat),
        name="cat-picture",
    )

