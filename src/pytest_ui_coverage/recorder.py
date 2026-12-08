"""Records which page elements the tests interact with.

The browser libraries are wrapped in place (see ``_playwright`` and ``_selenium``); both are
optional and only patched when installed. Every recorded element is resolved in the browser by
``xpath.js`` into a short unique XPath, so any kind of locator works.
"""

from __future__ import annotations

import contextlib
import importlib
import re
import threading
from importlib import resources
from typing import Any, Callable, Iterator, Optional
from urllib.parse import urlparse

from .report import Coverage, TestInfo

BACKENDS = {"playwright": "_playwright", "selenium": "_selenium"}  # library -> our module

XPATH_JS = resources.files(__package__).joinpath("xpath.js").read_text(encoding="utf-8")


def normalize_page_url(url: str) -> Optional[str]:
    """Same rule as the browser extension: origin + path, numbers replaced with X,
    no trailing slash, no query or hash. None for pages that can't be covered (about:blank...)."""
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return None
    path = re.sub(r"\d+", "X", parsed.path)
    if path.endswith("/"):
        path = path[:-1]
    return f"{parsed.scheme}://{parsed.netloc}{path}"


class Recorder:
    def __init__(self, coverage: Coverage):
        self.coverage = coverage
        self.current_test: Optional[TestInfo] = None
        self.libraries: list[str] = []  # the browser libraries that were found and patched
        self._local = threading.local()
        self._originals: list[tuple[type, str, Any]] = []

    # ------------------------------------------------------------------ install / uninstall

    def install(self) -> None:
        for name in ("playwright", "selenium"):
            try:
                backend = importlib.import_module(f".{BACKENDS[name]}", __package__)
            except ImportError:
                continue  # library not installed
            backend.install(self)
            self.libraries.append(name)

    def uninstall(self) -> None:
        for owner, name, original in reversed(self._originals):
            setattr(owner, name, original)
        self._originals.clear()

    def patch(self, owner: type, name: str, make_replacement: Callable[[Any], Any]) -> None:
        original = owner.__dict__.get(name)
        if original is None:  # not in this library version
            return
        self._originals.append((owner, name, original))
        setattr(owner, name, make_replacement(original))

    # ------------------------------------------------------------------ recording

    @property
    def active(self) -> bool:
        """A test is running and we are not inside our own (or a wrapped) call."""
        return self.current_test is not None and not getattr(self._local, "busy", False)

    @contextlib.contextmanager
    def quiet(self) -> Iterator[None]:
        """Nothing is recorded inside: our own browser calls, or library calls made by another wrapped call."""
        previous = getattr(self._local, "busy", False)
        self._local.busy = True
        try:
            yield
        finally:
            self._local.busy = previous

    def store(self, info: Optional[dict], action: str) -> bool:
        """Save the result of xpath.js. True when done, False when the element wasn't found (yet)."""
        test = self.current_test
        if test is None or not info:
            return info is not None
        if info.get("inFrame"):
            return True  # XPath can't reach into iframes from the page; skip them
        xpaths = info.get("xpaths") or []
        page_url = normalize_page_url(info.get("url", ""))
        if not xpaths:
            return False
        if page_url is None:
            return True
        for xpath in xpaths:
            self.coverage.add(page_url, info["url"], xpath, test, action)
        return True
