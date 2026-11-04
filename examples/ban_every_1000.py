"""Punish chat for every 1000th message.

Run it with:

    python run.py --rules examples/ban_every_1000.py

Uses `every_nth`, so it fires on messages 1000, 2000, 3000, ...
Swap in `bot.rules.nth(1000, ...)` to do it only once.

Safe to test first with:

    python run.py --rules examples/ban_every_1000.py --simulate 3000 --speed 0
"""

from itc.actions import ban_author, send_chat, sequence, show_alert


def setup(bot) -> None:
    bot.rules.every_nth(
        1000,
        sequence(
            send_chat(
                "Message #{count} from {name}! That is a banning."
            ),
            show_alert("{name} sent message #{count}", duration=8,
                       title="BAN HAMMER"),
            ban_author(reason="Sent message #{count}"),
        ),
        name="ban-every-1000th",
    )
