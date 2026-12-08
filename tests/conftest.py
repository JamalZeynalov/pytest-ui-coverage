import functools
import http.server
import os
import sys
import threading
from pathlib import Path

import pytest

DEMO_DIR = Path(__file__).parent / "demo"

# pytester gives every run its own HOME; keep Playwright looking at the real browser cache.
if "PLAYWRIGHT_BROWSERS_PATH" not in os.environ:
    if sys.platform == "darwin":
        os.environ["PLAYWRIGHT_BROWSERS_PATH"] = str(Path.home() / "Library/Caches/ms-playwright")
    elif sys.platform == "win32":
        os.environ["PLAYWRIGHT_BROWSERS_PATH"] = str(Path(os.environ["LOCALAPPDATA"]) / "ms-playwright")
    else:
        os.environ["PLAYWRIGHT_BROWSERS_PATH"] = str(Path.home() / ".cache/ms-playwright")

# The same for the drivers and browsers Selenium Manager downloads.
os.environ.setdefault("SE_CACHE_PATH", str(Path.home() / ".cache/selenium"))


@pytest.fixture(scope="session")
def demo_url():
    """Serve tests/demo over HTTP (the extension can't match file:// pages)."""
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(DEMO_DIR))
    handler.log_message = lambda *args: None
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()
