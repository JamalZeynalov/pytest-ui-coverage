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
    parser.addini("ui_coverage", type="bool", default=False, help="Always record UI coverage.")
    parser.addini("ui_coverage_output", default=DEFAULT_OUTPUT, help="Path of the UI coverage report.")


def pytest_configure(config: pytest.Config) -> None:
    if config.getoption("ui_coverage") or config.getini("ui_coverage"):
        config.pluginmanager.register(UiCoveragePlugin(config), "ui-coverage-recorder")


class UiCoveragePlugin:
    def __init__(self, config: pytest.Config):
        self.config = config
        self.coverage = Coverage()
        self.recorder = Recorder(self.coverage)
        self.is_worker = hasattr(config, "workerinput")  # pytest-xdist worker process
        self.output = self._output_path()
        self.written: Path | None = None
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
        self.written = self.coverage.write(self.output)

    def pytest_terminal_summary(self, terminalreporter) -> None:
        if self.is_worker or self.written is None:
            return
        pages, elements, tests = self.coverage.stats()
        terminalreporter.write_sep("-", "UI coverage")
        if not self.coverage:
            terminalreporter.write_line("No page elements were recorded (are the tests using Playwright's sync API?)")
        terminalreporter.write_line(
            f"{pages} page(s), {elements} element(s), {tests} test(s) -> {self.written}"
        )

    def pytest_unconfigure(self, config: pytest.Config) -> None:
        self.recorder.uninstall()
