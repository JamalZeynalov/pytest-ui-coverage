"""Playwright's sync API: ``Locator`` actions and reads, ``Page`` methods that take a selector,
and ``expect(locator)`` assertions. The elements are resolved before the call and, if they weren't
there yet, after it (Playwright auto-waits for them).
"""

from __future__ import annotations

import functools
from typing import Any, Callable, Optional

from playwright.sync_api import Expect, Locator, Page
from playwright.sync_api._generated import LocatorAssertions

from .recorder import XPATH_JS, Recorder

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

def install(recorder: Recorder) -> None:
    for name in LOCATOR_METHODS:
        recorder.patch(Locator, name, lambda original, name=name: _wrap(recorder, original, name, _itself))
    for name in PAGE_METHODS:
        recorder.patch(Page, name, lambda original, name=name: _wrap(recorder, original, name, _selector_locator))
    for name in dir(LocatorAssertions):
        if name.startswith(ASSERTION_PREFIXES):
            recorder.patch(LocatorAssertions, name,
                           lambda original, name=name: _wrap(recorder, original, name, _asserted_locator))
    recorder.patch(Expect, "_dispatch", _remember_asserted_locator)


def _wrap(recorder: Recorder, original: Callable, action: str,
          get_locator: Callable[[Any, tuple, dict], Optional[Locator]]):
    @functools.wraps(original)
    def wrapper(self, *args, **kwargs):
        if not recorder.active:
            return original(self, *args, **kwargs)
        locator = get_locator(self, args, kwargs)
        recorded = _record(recorder, locator, action)
        try:
            return original(self, *args, **kwargs)
        finally:
            # The element may only appear while Playwright auto-waits for it.
            if not recorded:
                _record(recorder, locator, action)

    return wrapper


def _record(recorder: Recorder, locator: Optional[Locator], action: str) -> bool:
    if locator is None or recorder.current_test is None:
        return True
    with recorder.quiet():
        try:
            info = locator.evaluate_all(XPATH_JS)
        except Exception:  # navigation in progress, closed page, detached frame...
            return False
    return recorder.store(info, action)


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
