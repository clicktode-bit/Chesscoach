"""The desktop window.

The interface is loaded straight from disk and calls the program directly. There is no web
server and nothing listens on the network.
"""

from __future__ import annotations

import argparse
import ctypes
import hashlib
import logging
import os
import re
import sys
import time
from logging.handlers import RotatingFileHandler
from pathlib import Path

from . import __version__, maia
from .db import DatabaseTooNew
from .engine import APP_DIR, unpack_engine

TITLE = "Chess Coach"
PAGE = APP_DIR / "web" / "index.html"
log = logging.getLogger("coach")


class Bridge:
    """The only thing the page can reach. Underscored attributes stay hidden from it."""

    def __init__(self, router):
        self._router = router

    def call(self, method: str, path: str, body: dict | None = None) -> dict:
        status, data = self._router.call(method, path, body)
        return {"status": status, "data": data}


def default_data_dir() -> Path:
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    return Path(base) / "ChessCoach"


def profile_folder(name: str) -> Path:
    """The data folder of a named profile, so several people can share one PC with their own games and history."""
    name = name.strip()
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 _-]{0,29}", name):
        raise ValueError("A profile name has 1-30 letters, numbers, spaces, underscores or hyphens.")
    return default_data_dir() / "profiles" / name


def fatal(message: str) -> None:
    log.error(message)
    if sys.platform == "win32":
        ctypes.windll.user32.MessageBoxW(0, message, TITLE, 0x10)
    elif sys.stderr is not None:
        print(message, file=sys.stderr)
    sys.exit(1)


def claim_instance(data: Path):
    """A handle to hold while running, or None if this data folder is already open."""
    if sys.platform != "win32":
        return True
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateMutexW.restype = ctypes.c_void_p
    key = hashlib.sha1(str(data.resolve()).lower().encode()).hexdigest()[:16]
    handle = kernel32.CreateMutexW(None, False, f"Local\\ChessCoach-{key}")
    if ctypes.get_last_error() == 183:  # already exists
        kernel32.CloseHandle(ctypes.c_void_p(handle))
        return None
    return handle or True


def show_running_window() -> bool:
    user32 = ctypes.windll.user32
    hwnd = user32.FindWindowW(None, TITLE)
    if not hwnd:
        return False
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, 9)  # restore
    user32.SetForegroundWindow(hwnd)
    return True


def claim_or_hand_over(data: Path, attempts: int = 30):
    """Claim the data folder, or bring up the copy that has it (returning None).

    A copy that is starting or closing has no window for a moment, so wait for it.
    """
    for _ in range(attempts):
        handle = claim_instance(data)
        if handle is not None:
            return handle
        if show_running_window():
            return None
        time.sleep(0.5)
    fatal("Chess Coach is still closing. Wait a moment and open it again.")


def setup_logging(data: Path) -> None:
    handlers = [RotatingFileHandler(data / "coach.log", maxBytes=500_000, backupCount=1, encoding="utf-8")]
    if sys.stderr is not None:
        handlers.append(logging.StreamHandler())
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s", handlers=handlers)
    logging.getLogger("asyncio").setLevel(logging.WARNING)
    logging.getLogger("chess.engine").setLevel(logging.ERROR)  # lc0 writes a banner to stderr on every start


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(prog="ChessCoach", description="Chess Coach")
    parser.add_argument("--data", help="folder for your games and training history")
    parser.add_argument("--profile", help="a name for your own games and history on a PC that several people use "
                                          "(kept under profiles\\ in the data folder)")
    parser.add_argument("--no-sync", action="store_true", help="do not check for new games at start")
    args = parser.parse_args(argv)

    try:
        import webview
    except ImportError:
        fatal("A required library is missing (pywebview).\n\nUse ChessCoach.exe, or run:\n    pip install -r requirements.txt")

    if args.data and args.profile:
        parser.error("use either --data or --profile, not both")
    try:
        data = Path(args.data) if args.data else profile_folder(args.profile) if args.profile else default_data_dir()
    except ValueError as exc:
        fatal(str(exc))
    try:
        data.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        fatal(f"Chess Coach cannot use the folder for its data:\n{data}\n\n{exc.strerror or exc}\n\n"
              "Start it with --data and the path of a folder you can write to.")
    instance = claim_or_hand_over(data)
    if instance is None:
        return
    setup_logging(data)
    if getattr(sys, "frozen", False):
        unpack_engine(data)
        maia.unpack(data)

    from .api import App, Router

    app = None
    try:
        app = App(data)
        webview.create_window(TITLE, PAGE.as_uri(), js_api=Bridge(Router(app)), width=1320, height=900,
                              min_size=(480, 600), text_select=True, zoomable=True)
        app.jobs.start(sync=not args.no_sync)
        log.info("started, version %s, data in %s", __version__, data)
        webview.start(gui="edgechromium", private_mode=False, storage_path=str(data / "webview"))
    except DatabaseTooNew as exc:
        log.error("%s", exc)
        fatal(f"Chess Coach could not start.\n\n{exc}")
    except Exception as exc:
        log.exception("window")
        fatal(f"Chess Coach could not start: {exc}\n\nIt needs the Microsoft Edge WebView2 runtime, "
              f"which Windows 11 includes. Details are in {data / 'coach.log'}.")
    finally:
        if app is not None:
            app.close()
            log.info("closed")
