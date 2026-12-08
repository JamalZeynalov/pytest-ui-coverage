"""pytest plugin: run tests with --ui-coverage to get a JSON report for the UI Tests Coverage extension."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from .recorder import Recorder
from .report import Coverage, TestInfo

DEFAULT_OUTPUT = "ui-coverage.json"
WORKER_OUTPUT_KEY = "ui_coverage"


def pytest_addoption(parser: pytest.Parser) -> None:
    group = parser.getgroup("ui-coverage", "UI coverage of Playwright tests")
    group.addoption(
        "--ui-coverage",
        action="store_true",
        default=False,
        help="Record the page elements tests interact with and write a UI coverage report.",
    )
    group.addoption(
        "--ui-coverage-output",
        default=None,
        metavar="PATH",
        help=f"Where to write the report (default: {DEFAULT_OUTPUT}).",
    )
    group.addoption(
        "--ui-coverage-append",
        action="store_true",
        default=False,
        help="Record UI coverage and add it to the existing report instead of replacing it. "
             "Tests that ran again replace their old entries.",
    )
    parser.addini("ui_coverage", type="bool", default=False, help="Always record UI coverage.")
    parser.addini("ui_coverage_output", default=DEFAULT_OUTPUT, help="Path of the UI coverage report.")
    parser.addini("ui_coverage_append", type="bool", default=False, help="Add to the existing report.")


def pytest_configure(config: pytest.Config) -> None:
    if config.getoption("ui_coverage") or config.getini("ui_coverage") or _append(config):
        config.pluginmanager.register(UiCoveragePlugin(config), "ui-coverage-recorder")


def _append(config: pytest.Config) -> bool:
    return config.getoption("ui_coverage_append") or config.getini("ui_coverage_append")


class UiCoveragePlugin:
    def __init__(self, config: pytest.Config):
        self.config = config
        self.coverage = Coverage()
        self.recorder = Recorder(self.coverage)
        self.is_worker = hasattr(config, "workerinput")  # pytest-xdist worker process
        self.output = self._output_path()
        self.written: Path | None = None
        self.result = self.coverage  # what was written: with --ui-coverage-append, old and new together
        self.appended = False
        self.note: str | None = None
        self.ran: set[str] = set()  # node ids of the tests that ran in this session (all xdist workers)
        self.recorder.install()

    def _output_path(self) -> Path:
        path = Path(self.config.getoption("ui_coverage_output") or self.config.getini("ui_coverage_output"))
        return path if path.is_absolute() else self.config.invocation_params.dir / path

    @pytest.hookimpl(hookwrapper=True)
    def pytest_runtest_protocol(self, item: pytest.Item, nextitem):
        self.recorder.current_test = TestInfo.from_item(item)
        try:
            yield
        finally:
            self.recorder.current_test = None

    def pytest_runtest_logreport(self, report: pytest.TestReport) -> None:
        if report.when == "setup":
            self.ran.add(report.nodeid)

    # pytest-xdist: workers hand their part over to the controller, which writes one report.
    @pytest.hookimpl(optionalhook=True)
    def pytest_testnodedown(self, node, error) -> None:
        data = getattr(node, "workeroutput", {}).get(WORKER_OUTPUT_KEY)
        if data:
            self.coverage.merge(json.loads(data))

    def pytest_sessionfinish(self, session: pytest.Session) -> None:
        if self.is_worker:
            self.config.workeroutput[WORKER_OUTPUT_KEY] = json.dumps(self.coverage.to_report())
            return
        if _append(self.config):
            self.result = self._appended()
        self.written = self.result.write(self.output)

    def _appended(self) -> Coverage:
        """The previous report without the tests that ran again, plus what this session recorded."""
        try:
            previous = json.loads(self.output.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return self.coverage
        except (OSError, ValueError) as error:
            self.note = f"Could not read the previous report ({error}), so it was replaced."
            return self.coverage
        result = Coverage()
        try:
            result.merge({
                page_url: {
                    xpath: [entry for entry in entries if entry.get("nodeid") not in self.ran]
                    for xpath, entries in locators.items()
                }
                for page_url, locators in previous.items()
            })
        except (AttributeError, TypeError):
            self.note = "The previous report is not a UI coverage report, so it was replaced."
            return self.coverage
        result.merge(self.coverage.to_report())
        self.appended = True
        return result

    def pytest_terminal_summary(self, terminalreporter) -> None:
        if self.is_worker or self.written is None:
            return
        pages, elements, tests = self.result.stats()
        terminalreporter.write_sep("-", "UI coverage")
        if self.note:
            terminalreporter.write_line(self.note, yellow=True)
        if not self.recorder.libraries:
            terminalreporter.write_line("Neither Playwright nor Selenium is installed: nothing to record.", yellow=True)
        elif not self.coverage:
            terminalreporter.write_line(
                "No page elements were recorded (are the tests using Playwright's sync API or Selenium?)")
        terminalreporter.write_line(
            f"{pages} page(s), {elements} element(s), {tests} test(s) -> {self.written}"
            + (" (appended)" if self.appended else "")
        )

    def pytest_unconfigure(self, config: pytest.Config) -> None:
        self.recorder.uninstall()
