"""Your stream's rules. Edit this file — it is reloaded every time you start.

``setup(bot)`` is called once at startup.  Rules are "when -> then" pairs:
a trigger (when) and an action (then).  The helpers below cover the classics.

Docs: DOCUMENTATION.md
"""

from itc.actions import (
    ban_author,
    callback,
    send_chat,
    sequence,
    set_obs_text,
    show_alert,
    show_text,
    timeout_author,
)
from itc.media import MediaItem
from itc.triggers import CooldownTrigger, KeywordTrigger


def setup(bot) -> None:
    # ------------------------------------------------------------------
    # 1) THE CLASSIC: ban whoever sends the 1000th message.
    #    Swap 1000 for any number. `EveryNthMessage` instead of `nth` would
    #    repeat every 1000 messages.
    # ------------------------------------------------------------------
    bot.rules.nth(
        1000,
        sequence(
            send_chat("Message #{count} from {name}. The rules are the rules."),
            show_alert("{name} sent message #1000", duration=8, title="BAN HAMMER"),
            ban_author(reason="Sent the 1000th message"),
        ),
        name="ban-1000th-message",
    )

    # ------------------------------------------------------------------
    # 2) Ambient overlay counter: every 10th message pops up on stream.
    #    `{count}` comes from the trigger, `{name}`/`{content}` from chat.
    # ------------------------------------------------------------------
    bot.rules.every_nth(
        10,
        show_text("Message #{count}!", duration=2, position="top"),
        name="message-counter",
    )

    # ------------------------------------------------------------------
    # 3) Keyword rule with custom Python. Play media if it exists,
    #    otherwise show an overlay alert.
    # ------------------------------------------------------------------
    async def dance(ctx):
        path = ctx.bot.resolve_media_path("dance.mp4")
        if path:
            await ctx.bot.media.enqueue(MediaItem(str(path), title="dance.mp4"))
        else:
            await ctx.bot.overlay.show_alert(
                "DANCE PARTY", duration=3, title=ctx.display_name
            )

    bot.rules.keyword("!dance", callback(dance), name="dance-clip")

    # ------------------------------------------------------------------
    # 4) Keyword + cooldown: chat spamming "hype" at most every 8 seconds.
    # ------------------------------------------------------------------
    bot.rules.add(
        CooldownTrigger(KeywordTrigger("hype", whole_word=True), seconds=8),
        sequence(
            show_text("HYPE {name} 🔥", duration=3, position="top"),
            send_chat("HYPE {name} 🔥"),
        ),
        name="hype-train",
    )

    # ------------------------------------------------------------------
    # 5) OBS text source updated every 25 messages (no-op if OBS is off).
    # ------------------------------------------------------------------
    bot.rules.every_nth(
        25,
        set_obs_text("{count} messages in chat"),
        name="obs-message-counter",
    )

    # ------------------------------------------------------------------
    # 6) A tiny custom command. Anyone can use it.
    # ------------------------------------------------------------------
    @bot.command("hype", help="Hype the chat!")
    async def hype_command(ctx):
        await bot.overlay.show_alert(f"{ctx.display_name} is HYPED", duration=3)
        await ctx.reply("HYPE 🔥")

    # ------------------------------------------------------------------
    # More ideas (uncomment and adapt):
    #
    #   # Time out the author of every 5000th message for 10 minutes:
    #   bot.rules.every_nth(5000, timeout_author(600, "Message #{count}"))
    #
    #   # Spam burst: 15 messages within 5 seconds -> alert.
    #   from itc.triggers import BurstTrigger
    #   bot.rules.add(BurstTrigger(15, 5),
    #                 show_alert("CHAT IS SPAMMING", duration=3))
    #
    #   # 2% chance per message to play a clip with OBS:
    #   bot.rules.random(0.02, play_media("surprise.mp4"))
    #
    #   # React to a specific VIP/mod keyword from a regex:
    #   bot.rules.keyword(r"^!clip\\s+\\w+", ..., regex=True)
    # ------------------------------------------------------------------
