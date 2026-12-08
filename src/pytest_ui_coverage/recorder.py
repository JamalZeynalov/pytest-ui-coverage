"""Records which page elements the tests interact with.

Wraps Playwright's sync API in place: ``Locator`` actions and reads, ``Page`` methods that take a
selector, and ``expect(locator)`` assertions. Before (and, if the element wasn't there yet, after)
each call the matched elements are resolved in the browser and turned into short unique XPaths,
so it works with any kind of locator: XPath, CSS, ``get_by_role``, ``get_by_text``...
"""

from __future__ import annotations

import functools
import re
import threading
from importlib import resources
from typing import Any, Callable, Optional
from urllib.parse import urlparse

from playwright.sync_api import Expect, Locator, Page
from playwright.sync_api._generated import LocatorAssertions

from .report import Coverage, TestInfo

LOCATOR_METHODS = (
    # actions
    "check", "clear", "click", "dblclick", "dispatch_event", "drag_to", "fill", "focus", "hover",
    "press", "press_sequentially", "select_option", "select_text", "set_checked", "set_input_files",
    "tap", "type", "uncheck",
    # reads used to verify the page
    "get_attribute", "inner_text", "input_value", "is_checked", "is_disabled", "is_editable",
    "is_enabled", "is_visible", "text_content",
)

# Legacy Page methods whose first argument is a selector: page.click("#save")
PAGE_METHODS = (
    "check", "click", "dblclick", "dispatch_event", "fill", "focus", "get_attribute", "hover",
    "inner_text", "input_value", "is_checked", "is_disabled", "is_editable", "is_enabled",
    "is_visible", "press", "select_option", "set_checked", "set_input_files", "tap", "text_content",
    "type", "uncheck",
)

ASSERTION_PREFIXES = ("to_", "not_to_")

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
        self._local = threading.local()
        self._originals: list[tuple[type, str, Any]] = []

    # ------------------------------------------------------------------ install / uninstall

    def install(self) -> None:
        for name in LOCATOR_METHODS:
            self._patch(Locator, name, lambda original, name=name: self._wrap(original, name, _itself))
        for name in PAGE_METHODS:
            self._patch(Page, name, lambda original, name=name: self._wrap(original, name, _selector_locator))
        for name in dir(LocatorAssertions):
            if name.startswith(ASSERTION_PREFIXES):
                self._patch(LocatorAssertions, name,
                            lambda original, name=name: self._wrap(original, name, _asserted_locator))
        self._patch(Expect, "_dispatch", _remember_asserted_locator)

    def uninstall(self) -> None:
        for owner, name, original in reversed(self._originals):
            setattr(owner, name, original)
        self._originals.clear()

    def _patch(self, owner: type, name: str, make_replacement: Callable[[Callable], Callable]) -> None:
        original = owner.__dict__.get(name)
        if original is None:  # not in this Playwright version
            return
        self._originals.append((owner, name, original))
        setattr(owner, name, make_replacement(original))

    def _wrap(self, original: Callable, action: str, get_locator: Callable[[Any, tuple, dict], Optional[Locator]]):
        recorder = self

        @functools.wraps(original)
        def wrapper(self, *args, **kwargs):
            if recorder.current_test is None or getattr(recorder._local, "busy", False):
                return original(self, *args, **kwargs)
            locator = get_locator(self, args, kwargs)
            recorded = recorder.record(locator, action)
            try:
                return original(self, *args, **kwargs)
            finally:
                # The element may only appear while Playwright auto-waits for it.
                if not recorded:
                    recorder.record(locator, action)

        return wrapper

    # ------------------------------------------------------------------ recording

    def record(self, locator: Optional[Locator], action: str) -> bool:
        """Resolve the locator in the browser and store its elements. True when done."""
        test = self.current_test
        if locator is None or test is None:
            return True
        self._local.busy = True
        try:
            info = locator.evaluate_all(XPATH_JS)
        except Exception:  # navigation in progress, closed page, detached frame...
            return False
        finally:
            self._local.busy = False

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


def _itself(locator: Locator, args: tuple, kwargs: dict) -> Locator:
    return locator


def _asserted_locator(assertions: LocatorAssertions, args: tuple, kwargs: dict) -> Optional[Locator]:
    return getattr(assertions, "_ui_coverage_locator", None)


def _remember_asserted_locator(original: Callable) -> Callable:
    """expect(locator) builds LocatorAssertions from the low-level object; keep the Locator on it."""

    @functools.wraps(original)
    def dispatch(expect_self, actual, *args, **kwargs):
        assertions = original(expect_self, actual, *args, **kwargs)
        if isinstance(actual, Locator):
            assertions._ui_coverage_locator = actual
        return assertions

    return dispatch


def _selector_locator(page: Page, args: tuple, kwargs: dict) -> Optional[Locator]:
    selector = args[0] if args else kwargs.get("selector")
    if not isinstance(selector, str):
        return None
    try:
        return page.locator(selector)
    except Exception:
        return None
