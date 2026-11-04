"""Chat command system and the built-in admin/user commands."""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Awaitable, Callable

from .events import ChatMessage
from .media import MediaItem
from .utils import human_duration

if TYPE_CHECKING:  # pragma: no cover
    from .bot import InteractiveBot

log = logging.getLogger(__name__)

CommandHandler = Callable[["CommandContext"], Awaitable[None] | None]


@dataclass
class Command:
    name: str
    handler: CommandHandler
    admin: bool = False
    help: str = ""
    usage: str = ""
    aliases: tuple[str, ...] = ()

    def usage_line(self, prefix: str) -> str:
        return f"{prefix}{self.usage or self.name}"


@dataclass
class CommandContext:
    bot: "InteractiveBot"
    message: ChatMessage
    command: Command
    args: list[str] = field(default_factory=list)
    raw_args: str = ""

    @property
    def user(self) -> str:
        return self.message.user_login

    @property
    def display_name(self) -> str:
        return self.message.display_name

    async def send(self, text: str) -> bool:
        return await self.bot.send(text)

    async def reply(self, text: str) -> bool:
        return await self.bot.send(f"@{self.display_name} {text}")


class CommandRegistry:
    def __init__(self, bot: "InteractiveBot") -> None:
        self.bot = bot
        self._commands: dict[str, Command] = {}

    # ------------------------------------------------------------------
    def register(
        self,
        name: str,
        handler: CommandHandler,
        *,
        admin: bool = False,
        help: str = "",
        usage: str = "",
        aliases: tuple[str, ...] | list[str] = (),
    ) -> Command:
        name = name.lower().lstrip("!")
        command = Command(name=name, handler=handler, admin=admin, help=help,
                          usage=usage, aliases=tuple(a.lower().lstrip("!") for a in aliases))
        if name in self._commands:
            log.warning("Overriding existing command !%s", name)
        self._commands[name] = command
        for alias in command.aliases:
            self._commands[alias] = command
        return command

    def unregister(self, name: str) -> None:
        command = self._commands.pop(name.lower().lstrip("!"), None)
        if command:
            for key, value in list(self._commands.items()):
                if value is command:
                    self._commands.pop(key, None)

    def get(self, name: str) -> Command | None:
        return self._commands.get(name.lower().lstrip("!"))

    def all(self, *, admin: bool) -> list[Command]:
        seen: set[str] = set()
        result = []
        for command in self._commands.values():
            if command.name in seen:
                continue
            seen.add(command.name)
            if command.admin and not admin:
                continue
            result.append(command)
        return sorted(result, key=lambda c: c.name)

    # ------------------------------------------------------------------
    async def handle(self, message: ChatMessage) -> bool:
        config = self.bot.config.commands
        if not config.enabled:
            return False
        prefix = config.prefix
        content = message.content.strip()
        if not content.startswith(prefix):
            return False

        body = content[len(prefix):].strip()
        if not body:
            return False
        name, _, rest = body.partition(" ")
        command = self.get(name)
        if command is None:
            return False

        if command.admin and not self.bot.is_admin(message):
            log.debug("Denied !%s for %s", command.name, message.user_login)
            self.bot.events.emit("command_denied", (command, message))
            return True

        args = rest.split() if rest.strip() else []
        ctx = CommandContext(bot=self.bot, message=message, command=command,
                             args=args, raw_args=rest.strip())
        log.info("!%s from %s (args=%r)", command.name, message.user_login, rest)
        try:
            result = command.handler(ctx)
            if result is not None and hasattr(result, "__await__"):
                await result
        except Exception:
            log.exception("Command !%s failed", command.name)
            try:
                await ctx.reply("that command failed — check the bot console.")
            except Exception:
                pass
        self.bot.events.emit("command", (command, message))
        return True


# ---------------------------------------------------------------------------
# Built-in commands
# ---------------------------------------------------------------------------

def register_builtin_commands(bot: "InteractiveBot") -> None:
    commands = bot.commands
    prefix = bot.config.commands.prefix

    # ---------------------------------------------------------- basic
    @bot.command("commands", aliases=("help",), help="List available commands")
    async def _commands(ctx: CommandContext) -> None:
        admin = bot.is_admin(ctx.message)
        lines = [
            f"{c.usage_line(prefix)} — {c.help}" if c.help else c.usage_line(prefix)
            for c in commands.all(admin=admin)
        ]
        chunk = "Commands: "
        for line in lines:
            if len(chunk) + len(line) + 3 > 480:
                await ctx.send(chunk)
                chunk = ""
            chunk += line + " | "
        if chunk.strip():
            await ctx.send(chunk.rstrip(" |"))

    @bot.command("ping", help="Check that the bot is alive")
    async def _ping(ctx: CommandContext) -> None:
        await ctx.reply("pong 🏓")

    @bot.command("count", help="Messages seen this session")
    async def _count(ctx: CommandContext) -> None:
        uptime = human_duration(time.time() - bot.started_at)
        await ctx.reply(
            f"{bot.message_count} messages seen, uptime {uptime}"
            + (f", {bot.active_raffle.entry_count} raffle entries"
               if bot.active_raffle and bot.active_raffle.active else "")
        )

    @bot.command("status", admin=True, help="Bot/OBS/overlay status")
    async def _status(ctx: CommandContext) -> None:
        parts = [
            f"chat={'sim' if bot.simulating else ('on' if bot.chat and bot.chat.connected else 'off')}",
            f"obs={'on' if bot.obs.connected else 'off'}",
            f"overlay={'on' if bot.overlay.started else 'off'}",
            f"media_queue={bot.media.size}",
            f"messages={bot.message_count}",
        ]
        await ctx.reply(" | ".join(parts))

    # ---------------------------------------------------------- raffle
    @bot.command("raffle", admin=True, usage="raffle [seconds] [keyword] [winners]",
                 help="Start a raffle")
    async def _raffle(ctx: CommandContext) -> None:
        duration, keyword, winners = 120.0, "!join", 1
        remaining = list(ctx.args)
        if remaining and remaining[0].replace(".", "", 1).isdigit():
            duration = float(remaining.pop(0))
        if remaining and not remaining[0].replace(".", "", 1).isdigit():
            keyword = remaining.pop(0)
        if remaining and remaining[0].isdigit():
            winners = max(1, int(remaining.pop(0)))
        raffle = await bot.start_raffle(duration=duration, keyword=keyword,
                                        winners=winners)
        await ctx.reply(f"raffle live for {human_duration(duration)} "
                        f"(keyword {keyword})")

    @bot.command("draw", admin=True, help="Draw raffle winner(s) now")
    async def _draw(ctx: CommandContext) -> None:
        if not bot.active_raffle or not bot.active_raffle.active:
            await ctx.reply("no raffle is running (use !raffle).")
            return
        await bot.active_raffle.draw()

    @bot.command("cancelraffle", admin=True, help="Cancel the current raffle")
    async def _cancelraffle(ctx: CommandContext) -> None:
        if bot.active_raffle and bot.active_raffle.active:
            await bot.active_raffle.cancel()
        else:
            await ctx.reply("no raffle is running.")

    # ---------------------------------------------------------- poll
    @bot.command("poll", admin=True, usage="poll [seconds] question | option | option",
                 help="Start a chat poll")
    async def _poll(ctx: CommandContext) -> None:
        raw = ctx.raw_args
        duration = 120.0
        first, _, rest = raw.partition(" ")
        if first.replace(".", "", 1).isdigit():
            duration = float(first)
            raw = rest
        parts = [part.strip() for part in raw.split("|") if part.strip()]
        if len(parts) < 3:
            await ctx.reply("usage: !poll [seconds] question | option1 | option2 ...")
            return
        question, options = parts[0], parts[1:8]
        await bot.start_poll(question, options, duration=duration)
        await ctx.reply(f"poll started with {len(options)} options for "
                        f"{human_duration(duration)} — !vote <option>")

    @bot.command("vote", usage="vote <option>", help="Vote in the active poll")
    async def _vote(ctx: CommandContext) -> None:
        poll = bot.active_poll
        if not poll or not poll.active:
            return  # silent: no poll running
        if not ctx.raw_args:
            await ctx.reply("usage: !vote <option>")
            return
        option = poll.vote(ctx.message, ctx.raw_args)
        if option is None:
            await ctx.reply("that's not one of the poll options.")

    @bot.command("endpoll", admin=True, help="End the poll now and show results")
    async def _endpoll(ctx: CommandContext) -> None:
        if not bot.active_poll or not bot.active_poll.active:
            await ctx.reply("no poll is running.")
            return
        await bot.active_poll.finish()

    # ---------------------------------------------------------- media
    @bot.command("play", admin=True, usage="play <file or URL>",
                 help="Queue a video/audio file in the media folder")
    async def _play(ctx: CommandContext) -> None:
        if not ctx.raw_args:
            await ctx.reply("usage: !play <file or URL>")
            return
        ok = await bot.media.enqueue(MediaItem(ctx.raw_args))
        await ctx.reply("queued 🎬" if ok else "could not queue that (queue full?)")

    @bot.command("image", admin=True, usage="image <file or URL> [seconds]",
                 help="Show an image on the overlay")
    async def _image(ctx: CommandContext) -> None:
        if not ctx.args:
            await ctx.reply("usage: !image <file or URL> [seconds]")
            return
        duration = 5.0
        if ctx.args[-1].replace(".", "", 1).isdigit() and len(ctx.args) > 1:
            duration = float(ctx.args[-1])
            source = " ".join(ctx.args[:-1])
        else:
            source = ctx.raw_args
        await bot.media.enqueue(MediaItem(source, kind="image", source="overlay",
                                         duration=duration))
        await ctx.reply("showing image 🖼️")

    @bot.command("text", admin=True, usage="text <message>",
                 help="Show text on the overlay")
    async def _text(ctx: CommandContext) -> None:
        if not ctx.raw_args:
            await ctx.reply("usage: !text <message>")
            return
        await bot.overlay.show_text(ctx.raw_args, duration=5, position="bottom")

    @bot.command("alert", admin=True, usage="alert <message>",
                 help="Show a big alert on the overlay")
    async def _alert(ctx: CommandContext) -> None:
        if not ctx.raw_args:
            await ctx.reply("usage: !alert <message>")
            return
        await bot.overlay.show_alert(ctx.raw_args, duration=4)

    @bot.command("tts", admin=True, usage="tts <message>", help="Speak text aloud")
    async def _tts(ctx: CommandContext) -> None:
        if not ctx.raw_args:
            return
        await bot.speak(ctx.raw_args)

    @bot.command("clear", admin=True, help="Clear the overlay and media queue")
    async def _clear(ctx: CommandContext) -> None:
        await bot.media.clear()
        await bot.overlay.clear()
        await ctx.reply("cleared")

    @bot.command("stopmedia", admin=True, help="Stop current OBS media and clear queue")
    async def _stopmedia(ctx: CommandContext) -> None:
        await bot.media.clear()
        await bot.obs.stop_media()
        await ctx.reply("media stopped")

    @bot.command("reload", admin=True, help="Reload connected overlay pages")
    async def _reload(ctx: CommandContext) -> None:
        await bot.overlay.send("reload")
        await ctx.reply("overlay reloading")

    @bot.command("overlay", admin=True, help="Post the overlay URL in chat")
    async def _overlay(ctx: CommandContext) -> None:
        await ctx.send(f"Overlay: {bot.config.overlay.browser_source_url}")

    # ---------------------------------------------------------- OBS
    @bot.command("scene", admin=True, usage="scene <name>", help="Switch OBS scene")
    async def _scene(ctx: CommandContext) -> None:
        if not ctx.raw_args:
            await ctx.reply("usage: !scene <name>")
            return
        ok = await bot.obs.set_scene(ctx.raw_args)
        await ctx.reply("scene switched" if ok else "could not switch scene (OBS off?)")

    @bot.command("source", admin=True, usage="source <name> <on|off> [scene]",
                 help="Show/hide an OBS source")
    async def _source(ctx: CommandContext) -> None:
        if len(ctx.args) < 2:
            await ctx.reply("usage: !source <name> <on|off> [scene]")
            return
        name, state = ctx.args[0], ctx.args[1].lower()
        visible = state in ("on", "true", "1", "show", "yes")
        scene = ctx.args[2] if len(ctx.args) > 2 else None
        ok = await bot.obs.set_source_visible(name, visible, scene=scene)
        await ctx.reply(f"{name} {'shown' if visible else 'hidden'}"
                        if ok else f"could not find source '{name}'")

    # ---------------------------------------------------------- moderation
    @bot.command("ban", admin=True, usage="ban <user> [reason]",
                 help="Ban a user")
    async def _ban(ctx: CommandContext) -> None:
        if not ctx.args:
            await ctx.reply("usage: !ban <user> [reason]")
            return
        user = ctx.args[0].lstrip("@")
        reason = " ".join(ctx.args[1:]) or "Chat rules"
        await bot.ban(user, reason=reason)
        await bot.overlay.show_alert(user, duration=4, title="BANNED")

    @bot.command("timeout", admin=True, usage="timeout <user> [seconds] [reason]",
                 help="Time a user out")
    async def _timeout(ctx: CommandContext) -> None:
        if not ctx.args:
            await ctx.reply("usage: !timeout <user> [seconds] [reason]")
            return
        user = ctx.args[0].lstrip("@")
        seconds = 600
        rest = ctx.args[1:]
        if rest and rest[0].isdigit():
            seconds = int(rest.pop(0))
        reason = " ".join(rest) or "Chat rules"
        await bot.ban(user, reason=reason, duration=seconds)
        await ctx.reply(f"{user} timed out for {human_duration(seconds)}")

    @bot.command("unban", admin=True, usage="unban <user>", help="Unban a user")
    async def _unban(ctx: CommandContext) -> None:
        if not ctx.args:
            await ctx.reply("usage: !unban <user>")
            return
        await bot.unban(ctx.args[0].lstrip("@"))
        await ctx.reply(f"{ctx.args[0].lstrip('@')} unbanned")

    @bot.command("announce", admin=True, usage="announce <message>",
                 help="Send a highlighted announcement")
    async def _announce(ctx: CommandContext) -> None:
        if ctx.raw_args:
            await bot.announce(ctx.raw_args)

    @bot.command("so", aliases=("shoutout",), admin=True, usage="so <user>",
                 help="Shout out a streamer")
    async def _so(ctx: CommandContext) -> None:
        if not ctx.args:
            await ctx.reply("usage: !so <user>")
            return
        await bot.shoutout(ctx.args[0].lstrip("@"))

    # ---------------------------------------------------------- rules
    @bot.command("rules", admin=True, help="List rules")
    async def _rules(ctx: CommandContext) -> None:
        items = bot.rules.describe()
        if not items:
            await ctx.reply("no custom rules loaded.")
            return
        lines = [f"{i + 1}. {r['name']} [{'on' if r['enabled'] else 'off'}, "
                 f"{r['fires']} fires]" for i, r in enumerate(items[:10])]
        await ctx.send("Rules: " + " | ".join(lines)
                       + (" | ..." if len(items) > 10 else ""))

    @bot.command("enable", admin=True, usage="enable <rule number or name>",
                 help="Enable a rule")
    async def _enable(ctx: CommandContext) -> None:
        await _toggle_rule(ctx, True)

    @bot.command("disable", admin=True, usage="disable <rule number or name>",
                 help="Disable a rule")
    async def _disable(ctx: CommandContext) -> None:
        await _toggle_rule(ctx, False)

    async def _toggle_rule(ctx: CommandContext, enabled: bool) -> None:
        if not ctx.raw_args:
            await ctx.reply(f"usage: !{'enable' if enabled else 'disable'} <rule>")
            return
        rule = None
        if ctx.raw_args.isdigit():
            index = int(ctx.raw_args) - 1
            if 0 <= index < len(bot.rules.rules):
                rule = bot.rules.rules[index]
        if rule is None:
            rule = bot.rules.get(ctx.raw_args)
        if rule is None:
            await ctx.reply("rule not found (use !rules).")
            return
        rule.enabled = enabled
        await ctx.reply(f"rule '{rule.name}' {'enabled' if enabled else 'disabled'}")

    # ---------------------------------------------------------- chat
    @bot.command("say", admin=True, usage="say <message>", help="Send a chat message")
    async def _say(ctx: CommandContext) -> None:
        if ctx.raw_args:
            await bot.send(ctx.raw_args)

    log.debug("Registered %d built-in commands", len(commands.all(admin=True)))
