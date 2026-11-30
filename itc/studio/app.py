"""Desktop entry point for the visual Studio.

The Studio is a local web app: an aiohttp server (``server.py``) serves the
bundled ``studio_ui`` folder and a small JSON API.  This module starts that
server and opens the interface in either

* a native window (pywebview), when available — the default for the packaged
  ``.exe``, or
* an app-mode browser window (Edge / Chrome ``--app=``), or
* the user's normal browser.

Run it with ``python studio.py`` (or ``python run.py --studio``).
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import multiprocessing
import os
import subprocess
import sys
import threading
import webbrowser
from pathlib import Path
from typing import Any

from . import VERSION
from .paths import default_data_dir, prepare_data_dir, studio_assets_dir
from .runtime import StudioRuntime
from .server import StudioServer

log = logging.getLogger(__name__)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="interactive-twitch-chat-studio",
        description="Visual block editor for InteractiveTwitchChat.",
    )
    parser.add_argument("--data-dir", default=None,
                        help="Folder that stores config, program, media and logs "
                             "(default: %s)" % default_data_dir())
    parser.add_argument("--host", default="127.0.0.1",
                        help="Address to listen on (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8766,
                        help="Port for the Studio UI (default: 8766)")
    parser.add_argument("--browser", action="store_true",
                        help="Use the browser instead of a native window")
    parser.add_argument("--no-window", action="store_true",
                        help="Do not open a native window")
    parser.add_argument("--no-browser", action="store_true",
                        help="Do not open any window (print the URL instead)")
    parser.add_argument("--version", action="version",
                        version=f"InteractiveTwitchChat Studio {VERSION}")
    return parser


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    multiprocessing.freeze_support()
    args = build_parser().parse_args(argv)

    try:
        data_dir = prepare_data_dir(
            Path(args.data_dir).expanduser() if args.data_dir else default_data_dir()
        )
    except OSError as exc:
        _fatal("The Studio could not find a writable data folder.\n\n"
               f"{exc}\n\nChoose a different folder with --data-dir.")
        return 1
    # pythonnet picks the .NET Framework loader on Windows by default, which
    # fails for the bundled Python.Runtime.dll on modern Python builds.  The
    # CoreCLR loader works both in the virtualenv and in the frozen app, but it
    # needs a runtime config that also exposes System.Windows.Forms to
    # pywebview's WinForms backend.
    _configure_dotnet(data_dir)
    _install_crash_logging(data_dir)
    _startup_marker(data_dir, "main: crash logging installed")
    assets = studio_assets_dir()
    if not (assets / "index.html").is_file():
        _fatal("The Studio interface files are missing.\n"
               f"Expected: {assets / 'index.html'}")
        return 1

    use_native = not (args.browser or args.no_window)
    if use_native:
        _startup_marker(data_dir, "main: importing pywebview")
        try:
            import webview  # noqa: F401
        except Exception as exc:  # noqa: BLE001
            import traceback

            detail = traceback.format_exc()
            _startup_marker(
                data_dir,
                f"main: pywebview import failed: {exc!r}\n{detail}",
            )
            log.warning("pywebview is not installed; using the browser instead")
            use_native = False
        _startup_marker(data_dir, f"main: pywebview import finished "
                                  f"(use_native={use_native})")

    if use_native:
        return _run_native(args, data_dir, assets)
    _startup_marker(data_dir, "main: browser mode")
    return _run_browser(args, data_dir, assets)


def _configure_dotnet(data_dir: Path) -> None:
    """Point pythonnet at CoreCLR with the Windows Desktop framework.

    The default CoreCLR config only references ``Microsoft.NETCore.App``, which
    does not contain ``System.Windows.Forms``; pywebview's WinForms backend
    therefore fails with ``FileNotFoundException``.  A tiny runtimeconfig that
    asks for ``Microsoft.WindowsDesktop.App`` fixes it.  If no desktop runtime
    is installed the native window fails later and the app falls back to an
    Edge/Chrome app window, so this is best-effort.
    """
    if sys.platform != "win32" or os.environ.get("PYTHONNET_RUNTIME"):
        return
    os.environ["PYTHONNET_RUNTIME"] = "coreclr"
    config_dir = data_dir / ".dotnet"
    try:
        config_dir.mkdir(parents=True, exist_ok=True)
        config = config_dir / "runtimeconfig.json"
        if not config.is_file() or config.stat().st_size == 0:
            config.write_text(
                "{\n"
                '  "runtimeOptions": {\n'
                '    "tfm": "net8.0",\n'
                '    "framework": {\n'
                '      "name": "Microsoft.WindowsDesktop.App",\n'
                '      "version": "8.0.0"\n'
                "    },\n"
                '    "rollForward": "LatestMajor"\n'
                "  }\n"
                "}\n",
                encoding="utf-8",
            )
        os.environ["PYTHONNET_CORECLR_RUNTIME_CONFIG"] = str(config)
    except OSError:
        log.debug("Could not write the .NET runtime config", exc_info=True)


def _startup_marker(data_dir: Path, text: str) -> None:
    """Append a diagnostic stage line the user can send when the window is blank."""
    candidates = []
    try:
        candidates.append(data_dir / "logs" / "startup-error.log")
    except Exception:  # noqa: BLE001
        pass
    # If the data folder is not writable (often the case for an unsigned build
    # under an antivirus "protected folders" rule) still leave a trace the user
    # can find: next to the executable and in the temp folder.
    try:
        candidates.append(Path(sys.executable).resolve().parent / "startup-error.log")
    except Exception:  # noqa: BLE001
        pass
    try:
        import tempfile

        candidates.append(Path(tempfile.gettempdir()) / "itc-studio-startup.log")
    except Exception:  # noqa: BLE001
        pass
    for path in candidates:
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            with open(path, "a", encoding="utf-8") as fh:
                fh.write(f"[startup] {text}\n")
            return
        except OSError:
            continue


# ---------------------------------------------------------------------------
# Server lifecycle
# ---------------------------------------------------------------------------

class _Session:
    """One Studio server running in a background thread."""

    def __init__(self) -> None:
        self.stop = threading.Event()
        self.ready = threading.Event()
        self.url = ""
        self.error = ""
        self.thread: threading.Thread | None = None
        self._loop: asyncio.AbstractEventLoop | None = None

    def start(self, data_dir: Path, assets: Path, host: str,
              port: int) -> None:
        self.thread = threading.Thread(
            target=self._run, name="studio-server", daemon=False,
            args=(data_dir, assets, host, port),
        )
        self.thread.start()

    def _run(self, data_dir: Path, assets: Path, host: str, port: int) -> None:
        loop = asyncio.new_event_loop()
        self._loop = loop
        asyncio.set_event_loop(loop)
        try:
            loop.run_until_complete(
                self._serve(data_dir, assets, host, port)
            )
        except Exception as exc:  # noqa: BLE001
            self.error = str(exc) or exc.__class__.__name__
            log.exception("Studio server failed")
        finally:
            try:
                loop.run_until_complete(loop.shutdown_asyncgens())
            except Exception:  # noqa: BLE001
                pass
            loop.close()
            self.ready.set()

    async def _serve(self, data_dir: Path, assets: Path, host: str,
                     port: int) -> None:
        _startup_marker(data_dir, "_serve: building StudioRuntime")
        runtime = StudioRuntime(data_dir)
        server = StudioServer(runtime, assets)
        await runtime.start()
        runtime.on_quit = self.stop.set
        actual_port = await server.start(host, port)
        shown_host = "127.0.0.1" if host in ("0.0.0.0", "::") else host
        self.url = f"http://{shown_host}:{actual_port}/"
        self.ready.set()
        print(f"Studio is running at {self.url}", flush=True)
        try:
            while not self.stop.is_set():
                await asyncio.sleep(0.15)
        finally:
            log.info("Shutting down the Studio...")
            await server.stop()
            await runtime.shutdown()

    def wait_ready(self, timeout: float = 45.0) -> bool:
        return self.ready.wait(timeout) and bool(self.url) and not self.error

    def close(self, timeout: float = 20.0) -> None:
        self.stop.set()
        if self.thread is not None:
            self.thread.join(timeout)


def _run_native(args: argparse.Namespace, data_dir: Path, assets: Path) -> int:
    import webview  # imported here so browser mode has no dependency

    _startup_marker(data_dir, "_run_native: starting server")
    os.environ["ITC_NATIVE_WINDOW"] = "1"
    session = _Session()
    session.start(data_dir, assets, args.host, args.port)
    if not session.wait_ready():
        _startup_marker(data_dir, "_run_native: server did not become ready")
        _fatal("The Studio could not start.\n" + (session.error or
               "The local server did not respond in time."))
        session.close()
        return 1
    _startup_marker(data_dir, f"_run_native: server ready at {session.url}")

    try:
        _startup_marker(data_dir, "_run_native: creating window")
        window = webview.create_window(
            "InteractiveTwitchChat Studio",
            session.url,
            width=1440,
            height=920,
            min_size=(1040, 680),
            background_color="#141619",
        )

        def _on_closed() -> None:
            session.stop.set()

        try:
            window.events.closed += _on_closed
        except Exception:  # noqa: BLE001
            log.debug("Could not attach the window close handler", exc_info=True)

        # Keep the webview profile inside the app data folder instead of relying
        # on a writable temp location (a common failure on locked-down machines).
        storage = data_dir / "webview"
        try:
            storage.mkdir(parents=True, exist_ok=True)
        except OSError:
            storage = None

        _startup_marker(data_dir, "_run_native: calling webview.start")
        if storage is not None:
            webview.start(storage_path=str(storage))
        else:
            webview.start()
        _startup_marker(data_dir, "_run_native: webview.start returned")
    except Exception as exc:  # noqa: BLE001
        _startup_marker(data_dir, f"_run_native: native failed: {exc!r}")
        log.exception("Native window failed: %s", exc)
        return _browser_fallback(session, args, data_dir)
    finally:
        session.close()
    return 0


def _browser_fallback(session: "_Session", args: argparse.Namespace,
                      data_dir: Path) -> int:
    """Open the already-running Studio in a browser if the native window fails."""
    log.warning("Falling back to a browser window for %s", session.url)
    process = _open_app_window(session.url, data_dir) if not args.no_browser else None
    if process is None and not args.no_browser:
        _open_system_browser(session.url)
    try:
        _hold_open(process, session.url, session)
    finally:
        session.close()
    return 0


def _open_system_browser(url: str) -> None:
    try:
        webbrowser.open(url)
    except Exception:  # noqa: BLE001
        log.warning("Could not open a browser; use %s", url)


def _hold_open(process: "subprocess.Popen[Any] | None", url: str,
               session: "_Session") -> None:
    """Keep the Studio running until its window closes.

    If an app-mode browser exits within a few seconds (for example because its
    profile folder is locked by another instance), reopen the Studio in the
    user's normal browser instead of quitting silently.
    """
    try:
        if process is not None:
            try:
                process.wait(timeout=4)
            except subprocess.TimeoutExpired:
                process.wait()
                session.stop.set()
                return
            log.warning("App window closed immediately; opening the default browser")
            _open_system_browser(url)
        while session.thread is not None and session.thread.is_alive():
            session.thread.join(0.4)
    except KeyboardInterrupt:
        print("\nStopping...", flush=True)
        session.stop.set()


def _run_browser(args: argparse.Namespace, data_dir: Path, assets: Path) -> int:
    session = _Session()
    session.start(data_dir, assets, args.host, args.port)
    if not session.wait_ready():
        _fatal("The Studio could not start.\n" + (session.error or
               "The local server did not respond in time."))
        session.close()
        return 1

    process: subprocess.Popen[Any] | None = None
    if not args.no_browser:
        process = _open_app_window(session.url, data_dir)
        if process is None:
            _open_system_browser(session.url)

    try:
        _hold_open(process, session.url, session)
    finally:
        session.close()
    return 0


# ---------------------------------------------------------------------------
# Browser helpers
# ---------------------------------------------------------------------------

_CHROMIUM_CANDIDATES = (
    r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe",
    r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe",
    r"%LocalAppData%\Microsoft\Edge\Application\msedge.exe",
    r"%ProgramFiles%\Google\Chrome\Application\chrome.exe",
    r"%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe",
    r"%LocalAppData%\Google\Chrome\Application\chrome.exe",
)


def _find_chromium() -> str | None:
    if sys.platform != "win32":
        return None
    for raw in _CHROMIUM_CANDIDATES:
        path = Path(os.path.expandvars(raw))
        if path.is_file():
            return str(path)
    return None


def _open_app_window(url: str,
                     data_dir: Path | None = None
                     ) -> "subprocess.Popen[Any] | None":
    """Open ``url`` in a chromeless browser window and return its process."""
    executable = _find_chromium()
    if not executable:
        return None
    # Keep the profile next to the Studio data, which we know is writable.
    # A profile under a protected AppData folder makes Edge exit immediately.
    profile = (data_dir or default_data_dir()) / "browser-profile"
    try:
        profile.mkdir(parents=True, exist_ok=True)
        return subprocess.Popen(
            [
                executable,
                f"--app={url}",
                f"--user-data-dir={profile}",
                "--no-first-run",
                "--no-default-browser-check",
                "--disable-features=Translate",
                "--window-size=1440,900",
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except OSError:
        log.debug("Could not launch %s", executable, exc_info=True)
        return None


def _install_crash_logging(data_dir: Path) -> None:
    """Write unexpected startup errors to a file the user can send us.

    A frozen windowed build has no console: if something fails before (or
    outside) the Studio's own log handler, the app would otherwise vanish with
    no trace.  This records the traceback in ``logs/startup-error.log`` and
    shows a message box, so "the .exe does not open" becomes diagnosable.
    """
    log_path = data_dir / "logs" / "startup-error.log"

    def _write(text: str) -> None:
        try:
            log_path.parent.mkdir(parents=True, exist_ok=True)
            if log_path.is_file() and log_path.stat().st_size > 200_000:
                log_path.unlink()
            with open(log_path, "a", encoding="utf-8") as fh:
                fh.write(text.rstrip() + "\n\n")
        except OSError:
            pass

    def _handle(exc_type: type[BaseException], exc: BaseException,
                tb: Any) -> None:
        if issubclass(exc_type, KeyboardInterrupt):
            return
        import traceback

        detail = "".join(traceback.format_exception(exc_type, exc, tb))
        _write(detail)
        if getattr(sys, "frozen", False):
            _fatal("The Studio stopped because of an unexpected error.\n\n"
                   f"{exc.__class__.__name__}: {exc}\n\n"
                   f"Details were saved to:\n{log_path}")

    sys.excepthook = _handle
    threading.excepthook = (  # type: ignore[assignment]
        lambda info: _handle(info.exc_type, info.exc_value, info.exc_traceback)
    )
    _write(f"--- Studio {VERSION} starting ---\n"
           f"frozen={getattr(sys, 'frozen', False)} "
           f"python={sys.version.split()[0]} data_dir={data_dir}")


def _fatal(message: str) -> None:
    log.error(message)
    print(message, file=sys.stderr, flush=True)
    if sys.platform == "win32" and (getattr(sys, "frozen", False) or
                                    not sys.stderr or not sys.stderr.isatty()):
        try:
            import ctypes

            ctypes.windll.user32.MessageBoxW(  # type: ignore[attr-defined]
                None, message, "InteractiveTwitchChat Studio", 0x10,
            )
        except Exception:  # noqa: BLE001
            pass


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
