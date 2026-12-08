"""The coverage report: {page_url: {xpath: [entry, ...]}} — the format the browser extension reads."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Optional, Union

import pytest


@dataclass(frozen=True)
class TestInfo:
    __test__ = False  # not a pytest test class

    nodeid: str
    name: str
    allure_id: Optional[str]

    @classmethod
    def from_item(cls, item: pytest.Item) -> "TestInfo":
        allure_id = next(
            (str(marker.args[0]) for marker in item.iter_markers("allure_label")
             if marker.kwargs.get("label_type") == "as_id" and marker.args),
            None,
        )
        params = getattr(getattr(item, "callspec", None), "params", {})
        # pytest-playwright parametrizes every test with the browser: "test_login[chromium]".
        name = item.originalname if set(params) <= {"browser_name"} else item.name
        title = getattr(getattr(item, "function", None), "__allure_display_name__", None)
        if title:
            try:
                name = title.format(**params)
            except (KeyError, IndexError, ValueError):
                name = title
        return cls(nodeid=item.nodeid, name=name, allure_id=allure_id)


class Coverage:
    def __init__(self) -> None:
        # page_url -> xpath -> (nodeid, action) -> entry
        self._pages: dict[str, dict[str, dict[tuple[str, str], dict]]] = {}

    def __bool__(self) -> bool:
        return bool(self._pages)

    def add(self, page_url: str, original_url: str, xpath: str, test: TestInfo, action: str) -> None:
        self._add_entry(page_url, xpath, {
            "allure_id": test.allure_id,
            "test_name": test.name,
            "nodeid": test.nodeid,
            "action": action,
            "is_block": False,
            "outer_xpath": None,
            "original_page_url": original_url,
        })

    def _add_entry(self, page_url: str, xpath: str, entry: dict) -> None:
        entries = self._pages.setdefault(page_url, {}).setdefault(xpath, {})
        entries.setdefault((entry.get("nodeid") or entry.get("test_name"), entry.get("action")), entry)

    def merge(self, report: dict) -> None:
        for page_url, locators in report.items():
            for xpath, entries in locators.items():
                for entry in entries:
                    self._add_entry(page_url, xpath, entry)

    def to_report(self) -> dict:
        return {
            page_url: {xpath: list(entries.values()) for xpath, entries in sorted(locators.items())}
            for page_url, locators in sorted(self._pages.items())
        }

    def stats(self) -> tuple[int, int, int]:
        """(pages, elements, tests)"""
        tests = {key[0] for locators in self._pages.values() for entries in locators.values() for key in entries}
        return len(self._pages), sum(len(locators) for locators in self._pages.values()), len(tests)

    def write(self, path: Union[str, Path]) -> Path:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(self.to_report(), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        return path
