"""Start a raffle automatically every 200 messages.

    python run.py --rules examples/auto_raffle.py

Try it without credentials:

    python run.py --rules examples/auto_raffle.py --simulate 1000 --speed 0

The simulator types the raffle keyword, so winners are drawn at the end.
"""

from itc.actions import callback, send_chat, sequence
from itc.triggers import EveryNthMessage


def setup(bot) -> None:
    async def start_raffle(ctx):
        # 2 minutes to enter, winners announced in chat + on the overlay.
        await ctx.bot.start_raffle(duration=120, keyword="!join", winners=1)

    bot.rules.add(
        EveryNthMessage(200),
        sequence(
            send_chat("Raffle time! Type !join to enter."),
            callback(start_raffle),
        ),
        name="auto-raffle",
    )

    # Reward the winner with a shoutout or a clip.
    @bot.command("winnerclip")
    async def winner_clip(ctx):
        await ctx.reply("winners get a clip! 🎬")
