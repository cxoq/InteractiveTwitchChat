"""Twitch Helix API wrapper for the things IRC alone cannot do.

IRC gives us chat; Helix gives us moderation (ban/timeout/unban/delete),
announcements and shoutouts.  Everything degrades gracefully: if no Client ID
is configured, ``dry_run`` actions are logged instead of executed.
"""

from __future__ import annotations

import logging
import time
from typing import Any

import aiohttp

log = logging.getLogger(__name__)

HELIX = "https://api.twitch.tv/helix"
OAUTH = "https://id.twitch.tv/oauth2"

REQUIRED_SCOPES = {
    "ban": "moderator:manage:banned_users",
    "unban": "moderator:manage:banned_users",
    "delete_message": "moderator:manage:chat_messages",
    "announce": "moderator:manage:announcements",
    "shoutout": "moderator:manage:shoutouts",
}


class TwitchAPIError(RuntimeError):
    def __init__(self, message: str, status: int = 0, payload: Any = None) -> None:
        super().__init__(message)
        self.status = status
        self.payload = payload


class TwitchAPI:
    """Minimal Helix client with caching and clear error messages."""

    def __init__(
        self,
        client_id: str = "",
        client_secret: str = "",
        user_token: str = "",
        *,
        dry_run: bool = False,
    ) -> None:
        self.client_id = client_id
        self.client_secret = client_secret
        self.user_token = user_token.strip().removeprefix("oauth:")
        self.dry_run = dry_run or not (client_id and self.user_token)

        self.session: aiohttp.ClientSession | None = None
        self.login = ""
        self.user_id = ""
        self.broadcaster_id = ""
        self.scopes: list[str] = []
        self.app_token = ""
        self._app_token_expires = 0.0
        self._user_cache: dict[str, str] = {}

    # ------------------------------------------------------------------
    # Lifecycle / auth
    # ------------------------------------------------------------------
    async def start(self) -> None:
        self.session = aiohttp.ClientSession()
        if self.dry_run:
            log.warning(
                "Twitch API running in DRY-RUN mode: bans, timeouts and shoutouts "
                "will only be logged. Set twitch.client_id + twitch.oauth_token "
                "(and client_secret) to enable them."
            )
            return
        try:
            info = await self.validate()
        except TwitchAPIError as exc:
            log.error("OAuth token is invalid: %s", exc)
            self.dry_run = True
            return

        self.login = info.get("login", "")
        self.user_id = info.get("user_id", "")
        self.scopes = list(info.get("scopes", []))
        log.info("Twitch API ready as %s (scopes: %s)", self.login,
                 ", ".join(self.scopes) or "none")

        missing = sorted({scope for scope in REQUIRED_SCOPES.values()
                          if scope not in self.scopes})
        if missing:
            log.warning("Token is missing scopes: %s. Regenerate it with those "
                        "scopes to use the related features.", ", ".join(missing))

        if self.client_secret:
            try:
                await self._ensure_app_token()
            except TwitchAPIError as exc:
                log.warning("Could not get an app token: %s", exc)

    async def close(self) -> None:
        if self.session and not self.session.closed:
            await self.session.close()

    async def validate(self) -> dict[str, Any]:
        assert self.session
        async with self.session.get(
            f"{OAUTH}/validate",
            headers={"Authorization": f"OAuth {self.user_token}"},
        ) as resp:
            data = await resp.json()
            if resp.status != 200:
                raise TwitchAPIError(
                    data.get("message", "token validation failed"), resp.status, data
                )
            return data

    async def _ensure_app_token(self) -> str:
        if self.app_token and time.time() < self._app_token_expires - 60:
            return self.app_token
        assert self.session
        async with self.session.post(
            f"{OAUTH}/token",
            params={
                "client_id": self.client_id,
                "client_secret": self.client_secret,
                "grant_type": "client_credentials",
            },
        ) as resp:
            data = await resp.json()
            if resp.status != 200:
                raise TwitchAPIError(
                    data.get("message", "app token request failed"), resp.status, data
                )
        self.app_token = data["access_token"]
        self._app_token_expires = time.time() + int(data.get("expires_in", 3600))
        return self.app_token

    # ------------------------------------------------------------------
    # HTTP
    # ------------------------------------------------------------------
    async def _request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        json: dict[str, Any] | None = None,
        app_auth: bool = False,
    ) -> dict[str, Any]:
        if self.dry_run:
            log.info("[DRY-RUN] %s %s params=%s body=%s", method, path, params, json)
            return {}
        if not self.session:
            self.session = aiohttp.ClientSession()

        token = self.user_token
        if app_auth and self.client_secret:
            token = await self._ensure_app_token()

        headers = {
            "Client-Id": self.client_id,
            "Authorization": f"Bearer {token}",
        }
        url = path if path.startswith("http") else f"{HELIX}{path}"

        async with self.session.request(method, url, params=params, json=json,
                                        headers=headers) as resp:
            text = await resp.text()
            data: Any = {}
            if text:
                try:
                    import json as _json
                    data = _json.loads(text)
                except ValueError:
                    data = {"raw": text}

            if resp.status == 401:
                raise TwitchAPIError(
                    "Twitch rejected the token (401). Regenerate twitch.oauth_token "
                    "and make sure it belongs to the bot account.",
                    resp.status, data,
                )
            if resp.status == 429:
                retry = resp.headers.get("Ratelimit-Reset")
                raise TwitchAPIError(
                    f"Twitch rate limit hit (429). Try again after {retry}.",
                    resp.status, data,
                )
            if resp.status >= 400:
                message = (data.get("message") if isinstance(data, dict) else None) \
                    or f"HTTP {resp.status}"
                raise TwitchAPIError(message, resp.status, data)
            return data

    async def get_user_id(self, login: str) -> str | None:
        """Resolve a login name to a user ID (cached)."""
        login = login.lower().lstrip("@")
        if not login:
            return None
        if login in self._user_cache:
            return self._user_cache[login]
        if self.dry_run:
            return None
        data = await self._request("GET", "/users", params={"login": login},
                                   app_auth=True)
        users = data.get("data", [])
        if not users:
            return None
        user_id = users[0]["id"]
        self._user_cache[login] = user_id
        return user_id

    async def get_broadcaster_id(self, channel: str) -> str:
        if self.broadcaster_id:
            return self.broadcaster_id
        user_id = await self.get_user_id(channel)
        self.broadcaster_id = user_id or ""
        return self.broadcaster_id

    # ------------------------------------------------------------------
    # Moderation & chat actions
    # ------------------------------------------------------------------
    async def ban(
        self,
        user_login: str,
        *,
        reason: str = "",
        duration: int | None = None,
        broadcaster_id: str = "",
        moderator_id: str = "",
        user_id: str = "",
    ) -> bool:
        """Ban a user, or time them out when ``duration`` is set (seconds)."""
        user_id = user_id or await self.get_user_id(user_login)
        broadcaster = broadcaster_id or self.broadcaster_id
        moderator = moderator_id or self.user_id

        if self.dry_run or not user_id or not broadcaster or not moderator:
            log.info("[DRY-RUN] ban %s (id=%s) duration=%s reason=%s",
                     user_login, user_id, duration, reason or "-")
            return True

        body: dict[str, Any] = {"user_id": user_id}
        if duration:
            body["duration"] = int(duration)
        if reason:
            body["reason"] = reason[:500]

        await self._request(
            "POST", "/moderation/bans",
            params={"broadcaster_id": broadcaster, "moderator_id": moderator},
            json={"data": body},
        )
        action = f"timed out for {duration}s" if duration else "banned"
        log.info("Moderation: %s %s", user_login, action)
        return True

    async def unban(self, user_login: str, *, broadcaster_id: str = "",
                    moderator_id: str = "") -> bool:
        user_id = await self.get_user_id(user_login)
        broadcaster = broadcaster_id or self.broadcaster_id
        moderator = moderator_id or self.user_id
        if self.dry_run or not user_id or not broadcaster or not moderator:
            log.info("[DRY-RUN] unban %s", user_login)
            return True
        await self._request(
            "DELETE", "/moderation/bans",
            params={"broadcaster_id": broadcaster, "moderator_id": moderator,
                    "user_id": user_id},
        )
        log.info("Moderation: unbanned %s", user_login)
        return True

    async def delete_message(self, message_id: str, *,
                             broadcaster_id: str = "",
                             moderator_id: str = "") -> bool:
        broadcaster = broadcaster_id or self.broadcaster_id
        moderator = moderator_id or self.user_id
        if self.dry_run or not message_id or not broadcaster or not moderator:
            log.info("[DRY-RUN] delete message %s", message_id)
            return True
        await self._request(
            "DELETE", "/moderation/chat",
            params={"broadcaster_id": broadcaster, "moderator_id": moderator,
                    "message_id": message_id},
        )
        log.info("Moderation: deleted message %s", message_id)
        return True

    async def announce(self, message: str, *, color: str = "primary",
                       broadcaster_id: str = "",
                       moderator_id: str = "") -> bool:
        broadcaster = broadcaster_id or self.broadcaster_id
        moderator = moderator_id or self.user_id
        if self.dry_run or not broadcaster or not moderator:
            log.info("[DRY-RUN] announce: %s", message)
            return True
        await self._request(
            "POST", "/chat/announcements",
            params={"broadcaster_id": broadcaster, "moderator_id": moderator},
            json={"message": message[:500], "color": color},
        )
        return True

    async def get_streams(self, user_login: str) -> dict[str, Any] | None:
        """Return the live stream info for a channel, or None when offline."""
        if self.dry_run:
            return None
        data = await self._request(
            "GET", "/streams", params={"user_login": user_login},
            app_auth=True,
        )
        rows = data.get("data", []) if isinstance(data, dict) else []
        return rows[0] if rows else None

    async def create_eventsub_subscription(
        self, session_id: str, subscription_type: str, version: str,
        condition: dict[str, Any],
    ) -> dict[str, Any]:
        """Create one EventSub WebSocket subscription for this session."""
        return await self._request(
            "POST", "/eventsub/subscriptions",
            json={
                "type": subscription_type,
                "version": version,
                "condition": condition,
                "transport": {"method": "websocket", "session_id": session_id},
            },
        )

    async def shoutout(self, user_login: str, *, broadcaster_id: str = "",
                       moderator_id: str = "") -> bool:
        target = await self.get_user_id(user_login)
        broadcaster = broadcaster_id or self.broadcaster_id
        moderator = moderator_id or self.user_id
        if self.dry_run or not target or not broadcaster or not moderator:
            log.info("[DRY-RUN] shoutout %s", user_login)
            return True
        await self._request(
            "POST", "/chat/shoutouts",
            params={"from_broadcaster_id": broadcaster,
                    "to_broadcaster_id": target,
                    "moderator_id": moderator},
        )
        log.info("Shoutout: %s", user_login)
        return True
