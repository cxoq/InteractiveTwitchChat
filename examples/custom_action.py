"""Custom actions, triggers, commands and event handlers.

    python run.py --rules examples/custom_action.py

This file is a tour of the extension points — copy the parts you need into
your own `rules.py`.
"""

from itc.actions import Action, callback, send_chat
from itc.triggers import KeywordTrigger, Trigger


class ConfettiBurst(Action):
    """A custom action: sends an alert + text + chat message."""

    name = "ConfettiBurst"

    def __init__(self, message: str = "🎉 CONFETTI 🎉") -> None:
        self.message = message

    async def run(self, ctx) -> None:
        text = ctx.render(self.message)
        await ctx.bot.overlay.show_alert(text, duration=3, title="PARTY")
        await ctx.bot.overlay.show_text(
            f"{ctx.display_name} started a party!", duration=5, position="top"
        )
        await ctx.bot.send(text)


class ChattyUserTrigger(Trigger):
    """A custom trigger: fires for users who have chatted a lot this session."""

    name = "ChattyUserTrigger"

    def __init__(self, threshold: int = 5) -> None:
        self.threshold = threshold
        self.counts: dict[str, int] = {}

    async def check(self, message) -> bool:
        count = self.counts.get(message.user_login, 0) + 1
        self.counts[message.user_login] = count
        return count == self.threshold


def setup(bot) -> None:
    # 1) Custom action class.
    bot.rules.keyword("!party", ConfettiBurst("🎉 {name} PARTY 🎉"),
                      name="party")

    # 2) Function action with render + direct bot access.
    async def echo(ctx):
        await send_chat("You said: {content}").run(ctx)

    bot.rules.keyword("!echo", callback(echo), name="echo")

    # 3) Custom trigger: welcome a viewer on their 5th message.
    bot.rules.add(
        ChattyUserTrigger(5),
        callback(lambda ctx: ctx.bot.send(f"Welcome back, {ctx.display_name}!")),
        name="chatty-welcome",
    )

    # 4) Custom command (admin only).
    @bot.command("shout", admin=True, usage="shout <text>", help="Shout on overlay")
    async def shout(ctx):
        if not ctx.raw_args:
            await ctx.reply("usage: !shout <text>")
            return
        await bot.overlay.show_alert(ctx.raw_args.upper(), duration=3)

    # 5) Raw event handlers.
    async def on_message(message):
        if "cheese" in message.content.lower():
            await bot.overlay.show_text("🧀", duration=2, position="center")

    bot.events.on("message", on_message)
    bot.events.on(
        "raffle_ended",
        lambda raffle: bot.send(f"Raffle closed with {raffle.entry_count} entries"),
    )

    # 6) A "consecutive messages" rule.  State lives in the closure, because a
    #    fresh ActionContext is created for every message.
    streak_state = {"name": "", "length": 0}

    async def streak_alert(ctx):
        user = ctx.message.user_login
        if user == streak_state["name"]:
            streak_state["length"] += 1
        else:
            streak_state["name"] = user
            streak_state["length"] = 1
        length = streak_state["length"]
        if length in (3, 10):
            await bot.overlay.show_text(
                f"{ctx.display_name} x{length} in a row!", duration=3
            )

    bot.rules.on_message(callback(streak_alert), name="chat-streak")
