"""Selenium: actions and reads of ``WebElement``, ``Select`` and ``ActionChains``.

Works for everything built on top of them too (Page Objects, Selene, pytest-selenium...).
The element already exists when a method is called, so it is resolved once, before the call.
"""

from __future__ import annotations

import functools
from typing import Any, Callable

from selenium.webdriver.common.action_chains import ActionChains
from selenium.webdriver.remote.webelement import WebElement
from selenium.webdriver.support.select import Select

from .recorder import XPATH_JS, Recorder

ELEMENT_METHODS = (
    # actions
    "clear", "click", "send_keys", "submit",
    # reads used to verify the page
    "get_attribute", "get_dom_attribute", "get_property", "is_displayed", "is_enabled", "is_selected",
)
ELEMENT_PROPERTIES = ("text",)

SELECT_METHODS = (
    "select_by_index", "select_by_value", "select_by_visible_text",
    "deselect_all", "deselect_by_index", "deselect_by_value", "deselect_by_visible_text",
)

# ActionChains methods whose first argument is an element, and the action to report.
ACTION_CHAIN_METHODS = {
    "click": "click", "click_and_hold": "click_and_hold", "context_click": "context_click",
    "double_click": "double_click", "drag_and_drop": "drag_and_drop",
    "drag_and_drop_by_offset": "drag_and_drop", "key_down": "key_down", "key_up": "key_up",
    "move_to_element": "hover", "move_to_element_with_offset": "hover", "release": "release",
    "scroll_to_element": "scroll_to_element", "send_keys_to_element": "send_keys",
}

JS = f"return ({XPATH_JS})(arguments[0]);"


def install(recorder: Recorder) -> None:
    for name in ELEMENT_METHODS:
        recorder.patch(WebElement, name, lambda original, name=name: _wrap(recorder, original, name, _itself))
    for name in ELEMENT_PROPERTIES:
        recorder.patch(WebElement, name, lambda prop, name=name: property(
            _wrap(recorder, prop.fget, name, _itself), prop.fset, prop.fdel, prop.__doc__))
    for name in SELECT_METHODS:
        recorder.patch(Select, name, lambda original, name=name: _wrap(recorder, original, name, _select_element))
    # Select() reads attributes of the <select>: not an interaction of the test.
    recorder.patch(Select, "__init__", lambda original: _wrap(recorder, original, None, _itself))
    for name, action in ACTION_CHAIN_METHODS.items():
        recorder.patch(ActionChains, name,
                       lambda original, action=action: _wrap(recorder, original, action, _first_element))


def _wrap(recorder: Recorder, original: Callable, action: str | None, get_element: Callable[[Any, tuple, dict], Any]):
    @functools.wraps(original)
    def wrapper(self, *args, **kwargs):
        if not recorder.active:
            return original(self, *args, **kwargs)
        element = get_element(self, args, kwargs)
        if action and isinstance(element, WebElement):
            _record(recorder, element, action)
        # Calls made by Selenium itself (Select clicking an <option>, get_attribute running a script...)
        # are part of this one interaction.
        with recorder.quiet():
            return original(self, *args, **kwargs)

    return wrapper


def _record(recorder: Recorder, element: WebElement, action: str) -> None:
    with recorder.quiet():
        try:
            info = element.parent.execute_script(JS, [element])
        except Exception:  # stale element, closed window, alert open...
            return
    recorder.store(info, action)


def _itself(element: Any, args: tuple, kwargs: dict) -> Any:
    return element


def _select_element(select: Select, args: tuple, kwargs: dict) -> Any:
    return getattr(select, "_el", None)


def _first_element(chain: ActionChains, args: tuple, kwargs: dict) -> Any:
    """key_down(value, element) has the element second; the others first."""
    return next((arg for arg in (*args, *kwargs.values()) if isinstance(arg, WebElement)), None)
