"""Launcher: start the local server on 127.0.0.1, open the browser, stop when closed.

    python -m src.app            (from source)
    PriceChangeExplainer.exe     (installed)

Uses port 8765, or the next free one if it is busy. Closing this window stops the system.
"""
from __future__ import annotations

import socket
import sys
import webbrowser

from .web.server import make_server

PREFERRED_PORT = 8765


def free_port(start: int = PREFERRED_PORT, tries: int = 50) -> int:
    for port in range(start, start + tries):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind(("127.0.0.1", port))
                return port
            except OSError:
                continue
    raise SystemExit("No free port found between 8765 and 8815.")


def main() -> int:
    port = free_port()
    server = make_server(port)
    url = f"http://127.0.0.1:{port}/"
    print("Price Change Explainer is running at", url)
    print("Keep this window open while you use it. Close it (or press Ctrl+C) to stop.")
    if "--no-browser" not in sys.argv:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
