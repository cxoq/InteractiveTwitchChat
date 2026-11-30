"""Optional AI helpers for Studio (OpenAI, Anthropic and local Ollama).

The bot stays fully local by default: if no provider is configured, actions
that ask the AI log a short warning and do nothing.  Keys are read from
``ai.json`` in the data directory or from the environment, never from
``config.yaml`` (which is easy to share by accident).

    {
      "provider": "ollama",              # auto | openai | anthropic | ollama
      "model": "llama3.2",
      "base_url": "http://127.0.0.1:11434",
      "api_key": "",                     # or OPENAI_API_KEY / ANTHROPIC_API_KEY
      "timeout": 30,
      "max_tokens": 400
    }
"""

from __future__ import annotations

import json
import logging
import os
from dataclasses import dataclass, fields
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

PROVIDERS = ("auto", "openai", "anthropic", "ollama")

DEFAULT_MODELS = {
    "openai": "gpt-4o-mini",
    "anthropic": "claude-opus-5-5",
    "ollama": "llama3.2",
}

DEFAULT_BASE_URLS = {
    "openai": "https://api.openai.com/v1",
    "anthropic": "https://api.anthropic.com/v1",
    "ollama": "http://127.0.0.1:11434",
}

ANTHROPIC_VERSION = "2023-06-01"


class AIError(Exception):
    """Raised when the configured provider cannot answer."""


@dataclass
class AISettings:
    """Resolved AI configuration (keys included - never log this object)."""

    provider: str = "auto"
    model: str = ""
    base_url: str = ""
    api_key: str = ""
    timeout: float = 30.0
    max_tokens: int = 400
    system: str = "You are the helpful co-host of a Twitch stream. Keep answers short."

    # -- loading --------------------------------------------------------
    @classmethod
    def from_file(cls, path: Path | str | None) -> "AISettings":
        """Load ``ai.json`` if it exists, otherwise fall back to the env."""
        settings = cls.from_env()
        if path is None:
            return settings
        candidate = Path(path)
        if not candidate.is_file():
            return settings
        try:
            raw = json.loads(candidate.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            log.warning("Could not read AI settings from %s: %s", candidate, exc)
            return settings
        if not isinstance(raw, dict):
            log.warning("AI settings in %s must be a JSON object", candidate)
            return settings
        return cls.from_dict(raw, base=settings)

    @classmethod
    def from_env(cls) -> "AISettings":
        settings = cls()
        settings.provider = os.environ.get("ITC_AI_PROVIDER", "").strip() or "auto"
        settings.model = os.environ.get("ITC_AI_MODEL", "").strip()
        settings.base_url = os.environ.get("ITC_AI_BASE_URL", "").strip()
        settings.api_key = os.environ.get("ITC_AI_API_KEY", "").strip()
        return settings

    @classmethod
    def from_dict(cls, data: dict[str, Any],
                  base: "AISettings | None" = None) -> "AISettings":
        settings = base or cls()
        known = {f.name for f in fields(cls)}
        for key, value in data.items():
            if key not in known or value is None:
                continue
            if key == "timeout":
                try:
                    value = float(value)
                except (TypeError, ValueError):
                    continue
            elif key == "max_tokens":
                try:
                    value = int(value)
                except (TypeError, ValueError):
                    continue
            else:
                value = str(value)
            setattr(settings, key, value)
        provider = settings.provider.strip().lower()
        settings.provider = provider if provider in PROVIDERS else "auto"
        return settings

    # -- resolution -----------------------------------------------------
    def env_key(self, provider: str) -> str:
        if provider == "openai":
            return os.environ.get("OPENAI_API_KEY", "").strip()
        if provider == "anthropic":
            return os.environ.get("ANTHROPIC_API_KEY", "").strip()
        return ""

    def resolve_provider(self) -> str:
        """Turn ``auto`` into a concrete provider name."""
        if self.provider in ("openai", "anthropic", "ollama"):
            return self.provider
        if self.api_key.startswith("sk-ant-"):
            return "anthropic"
        if self.api_key:
            return "openai"
        if self.env_key("openai"):
            return "openai"
        if self.env_key("anthropic"):
            return "anthropic"
        if self.base_url:
            return "ollama"
        return "ollama"

    def resolved_key(self) -> str:
        provider = self.resolve_provider()
        return self.api_key or self.env_key(provider)

    def resolved_model(self) -> str:
        provider = self.resolve_provider()
        return self.model.strip() or DEFAULT_MODELS.get(provider, "")

    def resolved_base_url(self) -> str:
        provider = self.resolve_provider()
        base = self.base_url.strip() or DEFAULT_BASE_URLS.get(provider, "")
        return base.rstrip("/")

    def describe(self) -> dict[str, Any]:
        """Safe summary for settings screens (no key)."""
        return {
            "provider": self.provider,
            "resolved_provider": self.resolve_provider(),
            "model": self.resolved_model(),
            "base_url": self.resolved_base_url(),
            "has_key": bool(self.resolved_key()),
            "timeout": self.timeout,
            "max_tokens": self.max_tokens,
        }


def build_request(provider: str, model: str, prompt: str, *, system: str = "",
                  max_tokens: int = 400, api_key: str = "",
                  base_url: str = "") -> tuple[str, dict[str, str], dict[str, Any]]:
    """Return ``(url, headers, payload)`` for one completion request.

    Pure function so the wire shape can be tested without a network.
    """
    provider = provider.lower()
    if provider == "anthropic":
        url = f"{base_url.rstrip('/')}/messages"
        headers = {
            "content-type": "application/json",
            "x-api-key": api_key,
            "anthropic-version": ANTHROPIC_VERSION,
        }
        payload: dict[str, Any] = {
            "model": model,
            "max_tokens": max(1, int(max_tokens)),
            "messages": [{"role": "user", "content": prompt}],
        }
        if system:
            payload["system"] = system
        return url, headers, payload

    if provider == "ollama":
        url = f"{base_url.rstrip('/')}/api/generate"
        headers = {"content-type": "application/json"}
        payload = {
            "model": model,
            "prompt": f"{system}\n\n{prompt}" if system else prompt,
            "stream": False,
            "options": {"num_predict": max(1, int(max_tokens))},
        }
        return url, headers, payload

    url = f"{base_url.rstrip('/')}/chat/completions"
    headers = {
        "content-type": "application/json",
        "authorization": f"Bearer {api_key}",
    }
    messages = []
    if system:
        messages.append({"role": "system", "content": system})
    messages.append({"role": "user", "content": prompt})
    payload = {
        "model": model,
        "messages": messages,
        "max_tokens": max(1, int(max_tokens)),
    }
    return url, headers, payload


def extract_text(provider: str, data: Any) -> str:
    """Pull the assistant text out of a provider response body."""
    if not isinstance(data, dict):
        raise AIError("The AI provider returned an unexpected response.")
    provider = provider.lower()
    try:
        if provider == "anthropic":
            blocks = data.get("content") or []
            parts = [str(block.get("text", "")) for block in blocks
                     if isinstance(block, dict) and block.get("type") == "text"]
            text = "".join(parts)
        elif provider == "ollama":
            text = str(data.get("response", ""))
        else:
            text = str(data["choices"][0]["message"]["content"])
    except (KeyError, IndexError, TypeError) as exc:
        raise AIError("The AI provider returned an unexpected response.") from exc
    text = text.strip()
    if not text:
        raise AIError("The AI provider returned an empty answer.")
    return text


class AIClient:
    """Tiny async completion client shared by the bot and Studio."""

    def __init__(self, settings: AISettings | None = None,
                 settings_path: Path | str | None = None) -> None:
        self.settings_path = settings_path
        self.settings = settings or AISettings.from_file(settings_path)

    def reload(self) -> AISettings:
        self.settings = AISettings.from_file(self.settings_path)
        return self.settings

    @property
    def enabled(self) -> bool:
        provider = self.settings.resolve_provider()
        if provider == "ollama":
            return True
        return bool(self.settings.resolved_key())

    def describe(self) -> dict[str, Any]:
        return self.settings.describe()

    async def generate(self, prompt: str, *, system: str = "",
                       max_tokens: int | None = None) -> str:
        """Ask the configured provider for a short answer."""
        import aiohttp

        prompt = str(prompt or "").strip()
        if not prompt:
            raise AIError("The prompt is empty.")
        settings = self.settings
        provider = settings.resolve_provider()
        api_key = settings.resolved_key()
        if provider != "ollama" and not api_key:
            raise AIError(
                f"No API key for {provider}. Put one in ai.json or the "
                f"{provider.upper()}_API_KEY environment variable.")

        url, headers, payload = build_request(
            provider, settings.resolved_model(), prompt,
            system=system or settings.system,
            max_tokens=settings.max_tokens if max_tokens is None else max_tokens,
            api_key=api_key, base_url=settings.resolved_base_url(),
        )
        timeout = aiohttp.ClientTimeout(total=max(1.0, settings.timeout))
        try:
            async with aiohttp.ClientSession(timeout=timeout) as session:
                async with session.post(url, headers=headers, json=payload) as response:
                    body = await response.text()
                    if response.status >= 400:
                        raise AIError(
                            f"{provider} returned HTTP {response.status}: "
                            f"{body[:200]}")
                    try:
                        data = json.loads(body)
                    except json.JSONDecodeError as exc:
                        raise AIError(
                            f"{provider} returned invalid JSON.") from exc
        except AIError:
            raise
        except Exception as exc:
            raise AIError(f"Could not reach {provider}: {exc}") from exc
        return extract_text(provider, data)


__all__ = [
    "AIError",
    "AIClient",
    "AISettings",
    "DEFAULT_BASE_URLS",
    "DEFAULT_MODELS",
    "PROVIDERS",
    "build_request",
    "extract_text",
]
