"""Actions: the "then" half of a chat rule.

Every action is an object with ``async def run(ctx)``.  The factory functions
at the bottom are the ones you normally use::

    from itc.actions import send_chat, ban_author, play_media

    rule = Rule(KeywordTrigger("!oof"), play_media("oof.mp4"))
"""

from __future__ import annotations

import logging
import random
import re
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Awaitable, Callable

from .dicts import format_value
from .media import MediaItem

if TYPE_CHECKING:  # pragma: no cover
    from .bot import InteractiveBot
    from .events import ChatMessage
    from .rules import Rule
    from .triggers import Trigger

log = logging.getLogger(__name__)


class _SafeDict(dict):
    """Placeholder map: unknown keys stay visible, ``dict.*`` reads the store."""

    store: Any = None

    def __missing__(self, key: str) -> str:
        if key.startswith("dict."):
            parts = key.split(".", 2)
            if len(parts) == 3 and self.store is not None:
                return format_value(self.store.get(parts[1], parts[2], ""))
        return "{" + key + "}"


def message_arguments(content: str, bot: Any = None,
                      command: str = "") -> dict[str, Any]:
    """Expose the words after a command as ``{args}`` and ``{arg1}`` ….

    ``buy 3 hats`` and ``!buy 3 hats`` both give ``{args}`` = ``3 hats``,
    ``{arg1}`` = ``3`` and ``{arg2}`` = ``hats``.  Plain messages keep the
    whole text in ``{args}`` so keyword rules can still read every word.
    """
    text = str(content or "").strip()
    prefix = "!"
    try:
        prefix = getattr(getattr(getattr(bot, "config", None), "commands", None),
                         "prefix", "!") or "!"
    except Exception:  # noqa: BLE001
        prefix = "!"
    rest = text
    if prefix and text.startswith(prefix):
        parts = text.split(None, 1)
        rest = parts[1] if len(parts) > 1 else ""
    elif command:
        parts = text.split(None, 1)
        if parts and parts[0].lower() == command.lower():
            rest = parts[1] if len(parts) > 1 else ""
    tokens = rest.split()
    values: dict[str, Any] = {
        "args": rest,
        "arguments": rest,
        "arg_count": len(tokens),
        "argcount": len(tokens),
    }
    for index, token in enumerate(tokens[:20], start=1):
        values[f"arg{index}"] = token
    return values


@dataclass
class ActionContext:
    """Everything an action can use: the bot, the triggering message, etc."""

    bot: "InteractiveBot"
    message: "ChatMessage | None" = None
    trigger: "Trigger | None" = None
    rule: "Rule | None" = None
    extra: dict[str, Any] = field(default_factory=dict)

    @property
    def user(self) -> str:
        return self.message.user_login if self.message else ""

    @property
    def display_name(self) -> str:
        return self.message.display_name if self.message else ""

    @property
    def content(self) -> str:
        return self.message.content if self.message else ""

    def render(self, text: str) -> str:
        """Substitute ``{user}``, ``{content}``, ``{count}``, ``{extra keys}``.

        Unknown placeholders are left untouched, and malformed templates are
        returned verbatim instead of raising mid-stream.
        """
        content = self.content
        try:
            prefix = getattr(
                getattr(self.bot.config, "commands", None), "prefix", "!"
            ) or ""
        except Exception:  # noqa: BLE001
            prefix = "!"
        bits = 0
        event_value: Any = ""
        event_data: dict[str, Any] = {}
        if self.message is not None:
            bits = int(getattr(self.message, "bits", 0) or 0)
            event_value = getattr(self.message, "event_value", "") or ""
            event_data = dict(getattr(self.message, "event_data", None) or {})
        data = {
            "prefix": prefix,
            "bits": bits,
            "cheer_bits": bits,
            "amount": bits or event_value,
            "value": event_value,
            "user": self.user,
            "name": self.display_name,
            "display_name": self.display_name,
            "content": content,
            "message": content,
            "channel": getattr(self.bot, "channel", ""),
            "count": getattr(self.trigger, "count", ""),
            "n": getattr(self.trigger, "n", ""),
            "words": len(content.split()) if content else 0,
            "chars": len(content) if content else 0,
        }
        for key, value in event_data.items():
            if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", str(key)):
                data.setdefault(str(key), value)
        data.update(message_arguments(
            content, self.bot, str(getattr(self.trigger, "command", "") or "")))
        # Function parameters may deliberately shadow the built-in names
        # (for example a parameter called "message").
        data.update(self.extra)
        values = _SafeDict(data)
        store = getattr(self.bot, "dicts", None)
        values.store = store
        if store is not None and "{dict." in text:
            # Also accept a templated key inside a dict placeholder, e.g.
            # ``{dict.budget.{user}}``.
            text = re.sub(
                r"\{dict\.([A-Za-z0-9_-]+)\.\{([A-Za-z0-9_]+)\}\}",
                lambda match: format_value(store.get(
                    match.group(1), str(values.get(match.group(2), "")), "")),
                text,
            )
        try:
            return text.format_map(values)
        except (ValueError, IndexError):
            return text


class Action:
    """Base class. Subclass and override :meth:`run` for custom actions."""

    name = "Action"

    async def run(self, ctx: ActionContext) -> None:
        raise NotImplementedError

    async def __call__(self, ctx: ActionContext) -> None:
        await self.run(ctx)

    def __repr__(self) -> str:
        return f"<{self.name}>"


class FunctionAction(Action):
    def __init__(self, fn: Callable[[ActionContext], Awaitable[None] | None],
                 name: str | None = None) -> None:
        self.fn = fn
        self.name = name or getattr(fn, "__name__", "FunctionAction")

    async def run(self, ctx: ActionContext) -> None:
        result = self.fn(ctx)
        if result is not None and hasattr(result, "__await__"):
            await result


class SequenceAction(Action):
    """Run several actions in order."""

    name = "SequenceAction"

    def __init__(self, *actions: Action) -> None:
        self.actions = actions

    async def run(self, ctx: ActionContext) -> None:
        for action in self.actions:
            await action.run(ctx)

    def __repr__(self) -> str:
        return "<Sequence " + " -> ".join(a.name for a in self.actions) + ">"


class RandomChoiceAction(Action):
    """Pick one action at random each time the rule fires."""

    name = "RandomChoiceAction"

    def __init__(self, *actions: Action, seed: int | None = None) -> None:
        self.actions = actions
        self._random = random.Random(seed)

    async def run(self, ctx: ActionContext) -> None:
        if self.actions:
            await self._random.choice(self.actions).run(ctx)


class CallbackAction(Action):
    """Wrap an async/sync function ``fn(ctx)``."""

    def __init__(self, fn: Callable[[ActionContext], Any], name: str | None = None):
        self.fn = fn
        self.name = name or getattr(fn, "__name__", "CallbackAction")

    async def run(self, ctx: ActionContext) -> None:
        result = self.fn(ctx)
        if result is not None and hasattr(result, "__await__"):
            await result


# ---------------------------------------------------------------------------
# Action factories
# ---------------------------------------------------------------------------

def send_chat(text: str) -> Action:
    """Send a chat message (supports ``{user}`` etc. placeholders)."""
    async def _run(ctx: ActionContext) -> None:
        await ctx.bot.send(ctx.render(text))

    return CallbackAction(_run, name="send_chat")


def reply(text: str) -> Action:
    """Reply in chat, mentioning the message author."""
    return send_chat("@" + "{user} " + text)


def ban_author(reason: str = "Chat chaos", duration: int | None = None) -> Action:
    """Ban (or time out, if ``duration`` is set) the author of the message."""
    async def _run(ctx: ActionContext) -> None:
        if not ctx.message:
            log.warning("ban_author fired without a message")
            return
        await ctx.bot.ban(
            ctx.message.user_login,
            reason=ctx.render(reason),
            duration=duration,
            user_id=ctx.message.user_id,
        )

    return CallbackAction(_run, name="ban_author")


def ban_user(user: str, reason: str = "Chat chaos") -> Action:
    async def _run(ctx: ActionContext) -> None:
        await ctx.bot.ban(ctx.render(user), reason=ctx.render(reason))

    return CallbackAction(_run, name="ban_user")


def timeout_author(seconds: int = 600, reason: str = "Chat chaos") -> Action:
    async def _run(ctx: ActionContext) -> None:
        if not ctx.message:
            return
        await ctx.bot.ban(
            ctx.message.user_login,
            reason=ctx.render(reason),
            duration=seconds,
            user_id=ctx.message.user_id,
        )

    return CallbackAction(_run, name="timeout_author")


def timeout_user(user: str, seconds: int = 600, reason: str = "Chat chaos") -> Action:
    async def _run(ctx: ActionContext) -> None:
        await ctx.bot.ban(ctx.render(user), reason=ctx.render(reason),
                          duration=seconds)

    return CallbackAction(_run, name="timeout_user")


def unban_user(user: str) -> Action:
    async def _run(ctx: ActionContext) -> None:
        await ctx.bot.unban(ctx.render(user))

    return CallbackAction(_run, name="unban_user")


def delete_message() -> Action:
    async def _run(ctx: ActionContext) -> None:
        if ctx.message and ctx.message.message_id:
            await ctx.bot.delete_message(ctx.message.message_id)

    return CallbackAction(_run, name="delete_message")


def announce(text: str, color: str = "primary") -> Action:
    async def _run(ctx: ActionContext) -> None:
        await ctx.bot.announce(ctx.render(text), color=color)

    return CallbackAction(_run, name="announce")


def shoutout(user: str) -> Action:
    async def _run(ctx: ActionContext) -> None:
        await ctx.bot.shoutout(ctx.render(user))

    return CallbackAction(_run, name="shoutout")


def play_media(path: str, *, kind: str = "auto", source: str = "auto",
               volume: float | None = None, duration: float = 0.0,
               position: str = "center", title: str = "") -> Action:
    """Queue a video/audio/image. ``path`` can be a URL or a media-folder file."""
    async def _run(ctx: ActionContext) -> None:
        item = MediaItem(
            ctx.render(path), kind=kind, source=source, volume=volume,
            duration=duration, position=ctx.render(position), title=ctx.render(title or path),
        )
        await ctx.bot.media.enqueue(item)

    return CallbackAction(_run, name=f"play_media({path})")


def show_image(url: str, *, duration: float = 5.0, position: str = "center",
               size: str = "contain") -> Action:
    """Show an image on the browser overlay."""
    async def _run(ctx: ActionContext) -> None:
        await ctx.bot.overlay.show_media(
            url=ctx.bot.media_url(ctx.render(url)), kind="image",
            duration=duration, position=ctx.render(position), size=size,
        )

    return CallbackAction(_run, name="show_image")


def show_video(url: str, *, duration: float = 0.0, position: str = "center",
               volume: float | None = None) -> Action:
    """Play a video directly in the overlay (bypasses the OBS media source)."""
    async def _run(ctx: ActionContext) -> None:
        await ctx.bot.media.enqueue(
            MediaItem(ctx.render(url), kind="video", source="overlay",
                      volume=volume, duration=duration, position=ctx.render(position))
        )

    return CallbackAction(_run, name="show_video")


def show_text(text: str, *, duration: float = 4.0, position: str = "bottom",
              style: str = "caption") -> Action:
    async def _run(ctx: ActionContext) -> None:
        await ctx.bot.overlay.show_text(
            ctx.render(text), duration=duration, position=ctx.render(position), style=style,
        )

    return CallbackAction(_run, name="show_text")


def show_alert(text: str, *, duration: float = 3.0, title: str = "") -> Action:
    """Big pop-up alert on the overlay (bans, raffle winners, ...)."""
    async def _run(ctx: ActionContext) -> None:
        await ctx.bot.overlay.show_alert(
            ctx.render(text), duration=duration, title=ctx.render(title),
        )

    return CallbackAction(_run, name="show_alert")


def speak(text: str, *, voice: str = "") -> Action:
    """Read text out loud with the operating system's TTS voice."""
    async def _run(ctx: ActionContext) -> None:
        await ctx.bot.speak(ctx.render(text), voice=voice)

    return CallbackAction(_run, name="speak")


def obs_scene(scene_name: str) -> Action:
    async def _run(ctx: ActionContext) -> None:
        await ctx.bot.obs.set_scene(ctx.render(scene_name))

    return CallbackAction(_run, name=f"obs_scene({scene_name})")


def show_source(source_name: str, scene: str | None = None) -> Action:
    return set_source_visibility(source_name, True, scene)


def hide_source(source_name: str, scene: str | None = None) -> Action:
    return set_source_visibility(source_name, False, scene)


def set_source_visibility(source_name: str, visible: bool,
                          scene: str | None = None) -> Action:
    async def _run(ctx: ActionContext) -> None:
        await ctx.bot.obs.set_source_visible(
            ctx.render(source_name), visible, scene=scene,
        )

    verb = "show" if visible else "hide"
    return CallbackAction(_run, name=f"{verb}_source({source_name})")


def set_obs_text(text: str, source: str | None = None) -> Action:
    async def _run(ctx: ActionContext) -> None:
        await ctx.bot.obs.set_text(ctx.render(text), source=source)

    return CallbackAction(_run, name="set_obs_text")


def wait(seconds: float) -> Action:
    async def _run(ctx: ActionContext) -> None:
        import asyncio

        await asyncio.sleep(seconds)

    return CallbackAction(_run, name=f"wait({seconds})")


def log_message(template: str = "{name}: {content}", level: int = logging.INFO) -> Action:
    def _run(ctx: ActionContext) -> None:
        log.log(level, ctx.render(template))

    return CallbackAction(_run, name="log_message")


def run_method(method_name: str, *args: Any, **kwargs: Any) -> Action:
    """Call ``ctx.bot.<method_name>(*args, **kwargs)``.

    An escape hatch for bot helpers like ``start_raffle`` or ``clear_media``.
    """
    async def _run(ctx: ActionContext) -> None:
        method = getattr(ctx.bot, method_name)
        result = method(*args, **kwargs)
        if hasattr(result, "__await__"):
            await result

    return CallbackAction(_run, name=f"run_method({method_name})")


def callback(fn: Callable[[ActionContext], Any]) -> Action:
    """Wrap any function taking an :class:`ActionContext`."""
    return CallbackAction(fn)


def sequence(*actions: Action) -> Action:
    return SequenceAction(*actions)


def random_choice(*actions: Action) -> Action:
    return RandomChoiceAction(*actions)
