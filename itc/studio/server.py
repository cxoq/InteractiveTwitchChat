"""Local HTTP server for the Studio UI and its JSON API."""

from __future__ import annotations

import asyncio
import json
import logging
import mimetypes
from pathlib import Path
from typing import Any, Awaitable, Callable

from aiohttp import web

from .external import open_url
from .paths import docs_dir
from .runtime import StudioRuntime

log = logging.getLogger(__name__)

KEEPALIVE = 15.0
MAX_UPLOAD = 300 * 1024 * 1024  # 300 MB per file


@web.middleware
async def _errors(request: web.Request,
                  handler: Callable[[web.Request], Awaitable[web.StreamResponse]]
                  ) -> web.StreamResponse:
    try:
        return await handler(request)
    except web.HTTPException:
        raise
    except asyncio.CancelledError:
        raise
    except Exception as exc:  # noqa: BLE001
        log.exception("API error on %s %s", request.method, request.path)
        return web.json_response({"ok": False, "error": str(exc)}, status=500)


class StudioServer:
    def __init__(self, runtime: StudioRuntime, assets_dir: Path) -> None:
        self.runtime = runtime
        self.assets_dir = Path(assets_dir)
        self.host = "127.0.0.1"
        self.port = 0
        self._runner: web.AppRunner | None = None
        self._site: web.TCPSite | None = None

    # ------------------------------------------------------------------
    async def start(self, host: str = "127.0.0.1", port: int = 8766) -> int:
        self.host = host
        app = web.Application(middlewares=[_errors])
        app.router.add_get("/", self._index)
        app.router.add_get("/favicon.svg", self._favicon)
        app.router.add_get("/ui/{path:.*}", self._ui_file)
        app.router.add_get("/media/{path:.*}", self._media_file)
        app.router.add_get("/docs", self._docs_index)
        app.router.add_get("/docs/", self._docs_index)
        app.router.add_get("/docs/{path:.*}", self._docs_file)
        app.router.add_get("/health", self._health)

        app.router.add_get("/api/state", self._state)
        app.router.add_get("/api/logs", self._logs)
        app.router.add_get("/api/config", self._get_config)
        app.router.add_post("/api/config", self._post_config)
        app.router.add_get("/api/program", self._get_program)
        app.router.add_post("/api/program", self._post_program)
        app.router.add_post("/api/program/validate", self._validate_program)
        app.router.add_post("/api/program/test", self._test_program)
        app.router.add_post("/api/agent", self._agent_generate)
        app.router.add_get("/api/code", self._get_code)
        app.router.add_post("/api/code", self._post_code)
        app.router.add_post("/api/code/validate", self._validate_code)
        app.router.add_post("/api/dsl/blocks", self._dsl_blocks)
        app.router.add_post("/api/mode", self._post_mode)
        app.router.add_get("/api/presets", self._get_presets)
        app.router.add_post("/api/rules/enabled", self._post_rules_enabled)
        app.router.add_post("/api/rules/toggle", self._post_rule_toggle)
        app.router.add_get("/api/dicts", self._get_dicts)
        app.router.add_post("/api/dicts/clear", self._post_dicts_clear)
        app.router.add_post("/api/bot/start", self._start_bot)
        app.router.add_post("/api/bot/stop", self._stop_bot)
        app.router.add_get("/api/media", self._list_media)
        app.router.add_post("/api/media/upload", self._upload_media)
        app.router.add_post("/api/media/delete", self._delete_media)
        app.router.add_post("/api/ui", self._post_ui)
        app.router.add_post("/api/overlay/test", self._overlay_test)
        app.router.add_post("/api/obs/test", self._obs_test)
        app.router.add_post("/api/simulate/message", self._simulate_message)
        app.router.add_post("/api/open", self._open)
        app.router.add_post("/api/quit", self._quit)
        app.router.add_get("/api/events", self._events)

        # Serve the interface from the app root too, so index.html can use
        # plain relative paths (css/app.css, js/app.js, vendor/...).
        app.router.add_get("/{path:.*}", self._ui_file)

        self._runner = web.AppRunner(app, access_log=None, shutdown_timeout=1.0)
        await self._runner.setup()
        try:
            self._site = web.TCPSite(self._runner, host, port)
            await self._site.start()
            self.port = port
        except OSError:
            log.warning("Studio port %s is busy; using a free port instead", port)
            self._site = web.TCPSite(self._runner, host, 0)
            await self._site.start()
            sockets = getattr(self._site._server, "sockets", None) or []
            self.port = sockets[0].getsockname()[1] if sockets else 0
        log.info("Studio UI: http://%s:%s", host, self.port)
        return self.port

    async def stop(self) -> None:
        if self._runner:
            await self._runner.cleanup()
        self._runner = None
        self._site = None

    # ------------------------------------------------------------------
    # Static files
    # ------------------------------------------------------------------
    async def _index(self, request: web.Request) -> web.StreamResponse:
        index = self.assets_dir / "index.html"
        if not index.is_file():
            return web.Response(
                text="Studio UI files are missing. Reinstall the app.", status=500,
            )
        return web.FileResponse(index, headers={"Cache-Control": "no-store"})

    async def _favicon(self, request: web.Request) -> web.StreamResponse:
        path = self.assets_dir / "favicon.svg"
        if not path.is_file():
            return web.Response(status=404)
        return web.FileResponse(path, headers={"Content-Type": "image/svg+xml"})

    async def _ui_file(self, request: web.Request) -> web.StreamResponse:
        relative = request.match_info.get("path", "")
        safe = _safe_file(self.assets_dir, relative)
        if safe is None:
            return web.Response(text="not found", status=404)
        headers = {"Cache-Control": "no-store" if safe.suffix in (".js", ".css", ".html")
                   else "public, max-age=86400"}
        content_type = mimetypes.guess_type(safe.name)[0]
        if content_type:
            headers["Content-Type"] = content_type
        return web.FileResponse(safe, headers=headers)

    async def _media_file(self, request: web.Request) -> web.StreamResponse:
        relative = request.match_info.get("path", "")
        safe = _safe_file(self.runtime.data_dir / "media", relative)
        if safe is None:
            return web.Response(text="not found", status=404)
        headers = {"Cache-Control": "no-store"}
        content_type = mimetypes.guess_type(safe.name)[0]
        if content_type:
            headers["Content-Type"] = content_type
        return web.FileResponse(safe, headers=headers)

    async def _docs_index(self, request: web.Request) -> web.StreamResponse:
        index = docs_dir() / "index.html"
        if not index.is_file():
            return web.Response(
                text="Documentation files are missing. Reinstall the app.",
                status=404,
            )
        return web.FileResponse(index, headers={"Cache-Control": "no-store"})

    async def _docs_file(self, request: web.Request) -> web.StreamResponse:
        relative = request.match_info.get("path", "") or "index.html"
        safe = _safe_file(docs_dir(), relative)
        if safe is None:
            return web.Response(text="not found", status=404)
        headers = {"Cache-Control": "no-store"}
        content_type = mimetypes.guess_type(safe.name)[0]
        if content_type:
            headers["Content-Type"] = content_type
        return web.FileResponse(safe, headers=headers)

    async def _health(self, request: web.Request) -> web.Response:
        return web.json_response({"ok": True, "port": self.port})

    # ------------------------------------------------------------------
    # JSON helpers
    # ------------------------------------------------------------------
    @staticmethod
    async def _json(request: web.Request) -> dict[str, Any]:
        try:
            data = await request.json()
        except (json.JSONDecodeError, ValueError):
            raise web.HTTPBadRequest(text=json.dumps(
                {"ok": False, "error": "invalid JSON"}),
                content_type="application/json") from None
        if not isinstance(data, dict):
            raise web.HTTPBadRequest(text=json.dumps(
                {"ok": False, "error": "expected a JSON object"}),
                content_type="application/json")
        return data

    async def _state(self, request: web.Request) -> web.Response:
        return web.json_response({"ok": True, "state": self.runtime.state()})

    async def _logs(self, request: web.Request) -> web.Response:
        return web.json_response({
            "ok": True,
            "logs": list(self.runtime.log_buffer),
            "feed": list(self.runtime.feed),
        })

    # ------------------------------------------------------------------
    # Config / UI
    # ------------------------------------------------------------------
    async def _get_config(self, request: web.Request) -> web.Response:
        return web.json_response({"ok": True, "config": self.runtime.get_config()})

    async def _post_config(self, request: web.Request) -> web.Response:
        payload = await self._json(request)
        result = await self.runtime.update_config(payload)
        return web.json_response(result, status=200 if result.get("ok") else 400)

    async def _post_ui(self, request: web.Request) -> web.Response:
        payload = await self._json(request)
        return web.json_response(await self.runtime.update_ui(payload))

    # ------------------------------------------------------------------
    # Program
    # ------------------------------------------------------------------
    async def _get_program(self, request: web.Request) -> web.Response:
        program = self.runtime.get_program()
        state = self.runtime.state()
        return web.json_response({
            "ok": True, "program": program,
            "issues": state["program"]["issues"],
            "ruleCount": state["program"]["ruleCount"],
        })

    async def _post_program(self, request: web.Request) -> web.Response:
        payload = await self._json(request)
        workspace = payload.get("workspace", payload)
        result = await self.runtime.save_program_workspace(workspace)
        status = 200 if result.get("ok") else 400
        return web.json_response(result, status=status)

    async def _validate_program(self, request: web.Request) -> web.Response:
        payload = await self._json(request)
        workspace = payload.get("workspace", payload)
        return web.json_response(
            await self.runtime.program_validate(workspace)
        )

    async def _test_program(self, request: web.Request) -> web.Response:
        payload = await self._json(request)
        return web.json_response(await self.runtime.test_message(payload))

    async def _agent_generate(self, request: web.Request) -> web.Response:
        payload = await self._json(request)
        result = await self.runtime.agent_generate(payload.get("prompt", ""))
        return web.json_response(result, status=200 if result.get("ok") else 400)

    # ------------------------------------------------------------------
    # Simple language ("code") editor
    # ------------------------------------------------------------------
    async def _get_code(self, request: web.Request) -> web.Response:
        return web.json_response(self.runtime.get_code())

    async def _post_code(self, request: web.Request) -> web.Response:
        payload = await self._json(request)
        source = payload.get("source", "")
        result = await self.runtime.save_code_source(str(source))
        return web.json_response(result, status=200 if result.get("ok") else 400)

    async def _validate_code(self, request: web.Request) -> web.Response:
        payload = await self._json(request)
        source = str(payload.get("source", ""))
        return web.json_response(self.runtime.validate_code_source(source))

    async def _dsl_blocks(self, request: web.Request) -> web.Response:
        """Return the Blockly workspace JSON for a piece of DSL source.

        The Examples page uses this to render a read-only block preview and to
        append the example's blocks to the visual editor.
        """
        from types import SimpleNamespace

        from .blockify import program_to_workspace
        from .dsl import compile_dsl

        payload = await self._json(request)
        source = str(payload.get("source", ""))
        bot = SimpleNamespace(
            config=self.runtime.config,
            ai_enabled=True,
            vars={},
            dicts=None,
        )
        program = compile_dsl(bot, source)
        workspace = program_to_workspace(program)
        return web.json_response({
            "ok": not program.has_errors,
            "workspace": workspace,
            "issues": [issue.to_dict() for issue in program.issues],
        })

    async def _post_mode(self, request: web.Request) -> web.Response:
        payload = await self._json(request)
        mode = str(payload.get("mode", "blocks"))
        if mode == "blocks":
            return web.json_response(await self.runtime.use_blocks_mode())
        if mode == "dsl":
            source = self.runtime.get_code().get("source", "")
            return web.json_response(await self.runtime.save_code_source(source))
        return web.json_response({"ok": False, "error": "unknown mode"},
                                 status=400)

    # ------------------------------------------------------------------
    # Presets, rule switches and dictionaries
    # ------------------------------------------------------------------
    async def _get_presets(self, request: web.Request) -> web.Response:
        return web.json_response(self.runtime.get_presets())

    async def _post_rules_enabled(self, request: web.Request) -> web.Response:
        payload = await self._json(request)
        enabled = bool(payload.get("enabled", True))
        return web.json_response(await self.runtime.set_rules_enabled(enabled))

    async def _post_rule_toggle(self, request: web.Request) -> web.Response:
        payload = await self._json(request)
        key = str(payload.get("key", "") or "")
        name = str(payload.get("name", "") or "")
        if not key and not name:
            return web.json_response(
                {"ok": False, "error": "missing rule key"}, status=400)
        enabled = bool(payload.get("enabled", True))
        return web.json_response(
            await self.runtime.set_rule_enabled(key, enabled, name))

    async def _get_dicts(self, request: web.Request) -> web.Response:
        return web.json_response(self.runtime.dicts_snapshot())

    async def _post_dicts_clear(self, request: web.Request) -> web.Response:
        payload = await self._json(request)
        name = str(payload.get("name", "") or "") or None
        return web.json_response(await self.runtime.clear_dicts(name))

    # ------------------------------------------------------------------
    # Bot
    # ------------------------------------------------------------------
    async def _start_bot(self, request: web.Request) -> web.Response:
        payload = await self._json(request)
        mode = str(payload.get("mode", "live"))
        messages = int(payload.get("messages", 1000) or 1000)
        delay = float(payload.get("delay", 0.03) or 0.03)
        result = await self.runtime.start_bot(mode, messages=messages, delay=delay)
        return web.json_response(result, status=200 if result.get("ok") else 400)

    async def _stop_bot(self, request: web.Request) -> web.Response:
        return web.json_response(await self.runtime.stop_bot())

    # ------------------------------------------------------------------
    # Media
    # ------------------------------------------------------------------
    async def _list_media(self, request: web.Request) -> web.Response:
        return web.json_response({"ok": True, "items": self.runtime.list_media()})

    async def _upload_media(self, request: web.Request) -> web.Response:
        if not request.content_type.startswith("multipart/"):
            return web.json_response(
                {"ok": False, "error": "multipart/form-data expected"}, status=400)
        saved = []
        reader = await request.multipart()
        while True:
            part = await reader.next()
            if part is None:
                break
            if part.name not in ("file", "files"):
                await part.release()
                continue
            filename = part.filename or "file"
            chunks = bytearray()
            while True:
                chunk = await part.read_chunk(64 * 1024)
                if not chunk:
                    break
                chunks.extend(chunk)
                if len(chunks) > MAX_UPLOAD:
                    return web.json_response(
                        {"ok": False, "error": "file is too large"}, status=413)
            if chunks:
                saved.append(self.runtime.save_media(filename, bytes(chunks)))
        return web.json_response({"ok": True, "items": saved,
                                  "all": self.runtime.list_media()})

    async def _delete_media(self, request: web.Request) -> web.Response:
        payload = await self._json(request)
        relative = str(payload.get("path", ""))
        if not relative:
            return web.json_response({"ok": False, "error": "missing path"}, status=400)
        ok = self.runtime.delete_media(relative)
        return web.json_response({"ok": ok, "items": self.runtime.list_media()},
                                 status=200 if ok else 404)

    # ------------------------------------------------------------------
    # Misc
    # ------------------------------------------------------------------
    async def _overlay_test(self, request: web.Request) -> web.Response:
        payload = await self._json(request)
        result = await self.runtime.test_overlay_media(payload)
        return web.json_response(result,
                                 status=200 if result.get("ok") else 500)

    async def _obs_test(self, request: web.Request) -> web.Response:
        result = await self.runtime.test_obs()
        return web.json_response(result,
                                 status=200 if result.get("ok") else 500)

    async def _simulate_message(self, request: web.Request) -> web.Response:
        payload = await self._json(request)
        result = await self.runtime.simulate_message(payload)
        return web.json_response(result,
                                 status=200 if result.get("ok") else 400)

    async def _open(self, request: web.Request) -> web.Response:
        payload = await self._json(request)
        target = str(payload.get("target", ""))
        if target == "data":
            self.runtime.open_data_dir()
            return web.json_response({"ok": True})
        if target == "media":
            self.runtime.open_media_dir()
            return web.json_response({"ok": True})
        if target == "overlay":
            result = await self.runtime.open_overlay(
                open_browser=bool(payload.get("open", True))
            )
            return web.json_response(result,
                                     status=200 if result.get("ok") else 500)
        if target == "docs":
            origin = str(request.url.origin())
            url = f"{origin}/docs/"
            opened = open_url(url)
            return web.json_response({"ok": opened, "url": url,
                                      "error": "" if opened
                                      else "Could not open a browser"})
        return web.json_response({"ok": False, "error": "unknown target"}, status=400)

    async def _quit(self, request: web.Request) -> web.Response:
        asyncio.get_running_loop().call_later(0.25, self.runtime.request_quit)
        return web.json_response({"ok": True})

    # ------------------------------------------------------------------
    # Server-sent events
    # ------------------------------------------------------------------
    async def _events(self, request: web.Request) -> web.StreamResponse:
        response = web.StreamResponse(
            status=200,
            headers={
                "Content-Type": "text/event-stream; charset=utf-8",
                "Cache-Control": "no-cache, no-transform",
                "Connection": "keep-alive",
                "X-Accel-Buffering": "no",
            },
        )
        await response.prepare(request)
        queue = self.runtime.subscribe()
        try:
            hello = {
                "type": "hello",
                "state": self.runtime.state(),
                "logs": list(self.runtime.log_buffer)[-200:],
                "feed": list(self.runtime.feed)[-100:],
            }
            await _sse_write(response, hello)
            while True:
                try:
                    message = await asyncio.wait_for(queue.get(), KEEPALIVE)
                except asyncio.TimeoutError:
                    await response.write(b": keepalive\n\n")
                    continue
                if message.get("type") == "bye":
                    break
                await _sse_write(response, message)
        except (asyncio.CancelledError, ConnectionResetError, BrokenPipeError):
            pass
        finally:
            self.runtime.unsubscribe(queue)
        return response


async def _sse_write(response: web.StreamResponse, payload: dict[str, Any]) -> None:
    data = json.dumps(payload, ensure_ascii=False)
    await response.write(f"data: {data}\n\n".encode("utf-8"))


def _safe_file(root: Path, relative: str) -> Path | None:
    try:
        root = root.resolve()
        candidate = (root / relative).resolve()
        candidate.relative_to(root)
    except (ValueError, OSError):
        return None
    return candidate if candidate.is_file() else None
