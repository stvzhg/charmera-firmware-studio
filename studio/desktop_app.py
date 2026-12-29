"""Standalone desktop application entrypoint for Charmera Firmware Studio (macOS .app)."""
from __future__ import annotations

import argparse
import json
import signal
import socket
import sys
import threading
import time
import urllib.request
import webbrowser

import uvicorn

from studio.server import app


def _is_port_free(host: str, port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            s.bind((host, port))
            return True
        except OSError:
            return False


def _pick_port(host: str, preferred: int, strict: bool) -> int:
    if strict or _is_port_free(host, preferred):
        return preferred
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind((host, 0))
        return int(s.getsockname()[1])


def _wait_for_health(url: str, timeout_s: float = 15.0) -> bool:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(f"{url}/api/health", timeout=1.0) as resp:
                if resp.status == 200:
                    data = json.loads(resp.read().decode("utf-8"))
                    if data.get("ok"):
                        return True
        except Exception:
            time.sleep(0.15)
    return False


def main() -> None:
    ap = argparse.ArgumentParser(description="Charmera Firmware Studio Desktop App")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8408)
    ap.add_argument("--strict-port", action="store_true", help="Fail instead of picking a free port if busy")
    ap.add_argument("--headless", action="store_true", help="Run API/UI server only without opening a window")
    ap.add_argument("--browser", action="store_true", help="Open default web browser instead of native window")
    args = ap.parse_args()

    port = _pick_port(args.host, args.port, args.strict_port)
    url = f"http://{args.host}:{port}"

    config = uvicorn.Config(app, host=args.host, port=port, log_level="warning", access_log=False)
    server = uvicorn.Server(config)

    thread = threading.Thread(target=server.run, name="charmera-uvicorn", daemon=True)
    thread.start()

    if not _wait_for_health(url, timeout_s=15.0):
        print(f"ERROR: Charmera Firmware Studio server failed to start on {url}", file=sys.stderr, flush=True)
        server.should_exit = True
        thread.join(timeout=3.0)
        sys.exit(1)

    stop_event = threading.Event()

    def _handle_signal(_signum: int, _frame: object) -> None:
        stop_event.set()
        server.should_exit = True

    signal.signal(signal.SIGINT, _handle_signal)
    signal.signal(signal.SIGTERM, _handle_signal)

    if args.headless:
        print(f"READY {url}", flush=True)
        try:
            while not stop_event.is_set() and thread.is_alive():
                stop_event.wait(0.25)
        finally:
            server.should_exit = True
            thread.join(timeout=5.0)
        return

    use_webview = not args.browser
    if use_webview:
        try:
            import webview  # type: ignore

            webview.create_window(
                "Charmera Firmware Studio",
                url,
                width=1380,
                height=900,
                min_size=(1024, 700),
            )
            webview.start()
            server.should_exit = True
            thread.join(timeout=5.0)
            return
        except Exception as exc:
            print(f"Native window unavailable ({exc}); falling back to browser at {url}", file=sys.stderr, flush=True)

    webbrowser.open(url)
    print(f"Charmera Firmware Studio running at {url} (press Ctrl+C to quit)", flush=True)
    try:
        while not stop_event.is_set() and thread.is_alive():
            stop_event.wait(0.25)
    finally:
        server.should_exit = True
        thread.join(timeout=5.0)


if __name__ == "__main__":
    main()
