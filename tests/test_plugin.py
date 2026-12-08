"""Runs a small Playwright suite against the demo pages in a subprocess and checks the report."""

import json

import pytest

SUITE = '''
import allure
import pytest
from playwright.sync_api import expect

BASE = "{base}"


@allure.id("107")
@allure.title("Sign in from the header")
def test_sign_in(page):
    page.goto(BASE + "/")
    page.get_by_role("button", name="Sign in").click()


def test_subscribe(page):
    page.goto(BASE + "/")
    page.locator("input[name=email]").fill("qa@example.com")
    page.click("text=Subscribe")  # legacy Page API with a selector
    expect(page.get_by_role("heading", level=1)).to_be_visible()


@allure.title("Enroll into {{course}}")
@pytest.mark.parametrize("course", ["Python", "Playwright"])
def test_enroll(page, course):
    page.goto(BASE + "/")
    page.locator("article").filter(has_text=course).get_by_role("button", name="Enroll").click()


@allure.id("201")
def test_checkout(page):
    page.goto(BASE + "/checkout.html?step=2#payment")
    page.get_by_label("Email").fill("qa@example.com")
    page.get_by_label("PayPal").check()
    page.select_option("#country", "Poland")
    expect(page.locator("[data-test=total]")).to_have_text("$108")
    page.locator("//button[@data-test='pay']").click()


def test_without_ui(page):
    assert page.evaluate("1 + 1") == 2
'''


def run_suite(pytester, demo_url, *args):
    pytester.makepyfile(test_suite=SUITE.format(base=demo_url))
    return pytester.runpytest_subprocess("-p", "no:cacheprovider", *args)


def load(pytester, name="ui-coverage.json"):
    return json.loads((pytester.path / name).read_text())


def entries_by_test(report):
    """{(page, xpath): {(test_name, allure_id, action)}}"""
    return {
        (page, xpath): {(e["test_name"], e["allure_id"], e["action"]) for e in entries}
        for page, locators in report.items()
        for xpath, entries in locators.items()
    }


@pytest.fixture
def report(pytester, demo_url):
    result = run_suite(pytester, demo_url, "--ui-coverage")
    result.assert_outcomes(passed=6)
    result.stdout.fnmatch_lines(["*UI coverage*", "*2 page(s), * element(s), 5 test(s) -> *ui-coverage.json"])
    return load(pytester)


def test_pages_are_normalized(report, demo_url):
    # "/" -> origin, query and hash dropped
    assert sorted(report) == [demo_url, f"{demo_url}/checkout.html"]


def test_any_locator_kind_becomes_a_unique_xpath(report, demo_url):
    home = entries_by_test(report)
    assert home[(demo_url, "//button[@data-test='sign-in']")] == {("Sign in from the header", "107", "click")}
    assert home[(demo_url, "//input[@name='email']")] == {("test_subscribe", None, "fill")}
    assert home[(demo_url, "//button[normalize-space()='Subscribe']")] == {("test_subscribe", None, "click")}
    assert home[(demo_url, "//h1[normalize-space()='Learn test automation from people who ship']")] == {
        ("test_subscribe", None, "to_be_visible")}
    # The same text on four buttons: falls back to a path from the closest id
    assert home[(demo_url, "//*[@id='courses']/div/div/article[1]/button")] == {("Enroll into Python", None, "click")}
    assert home[(demo_url, "//*[@id='courses']/div/div/article[2]/button")] == {
        ("Enroll into Playwright", None, "click")}


def test_checkout_page(report, demo_url):
    checkout = {xpath: tests for (page, xpath), tests in entries_by_test(report).items()
                if page == f"{demo_url}/checkout.html"}
    assert checkout == {
        "//input[@id='email']": {("test_checkout", "201", "fill")},
        "//input[@name='method' and @value='paypal']": {("test_checkout", "201", "check")},
        "//select[@id='country']": {("test_checkout", "201", "select_option")},
        "//span[@data-test='total']": {("test_checkout", "201", "to_have_text")},
        "//button[@data-test='pay']": {("test_checkout", "201", "click")},
    }


def test_entries_have_the_extension_format(report, demo_url):
    entry = report[demo_url]["//button[@data-test='sign-in']"][0]
    assert entry == {
        "allure_id": "107",
        "test_name": "Sign in from the header",
        "nodeid": "test_suite.py::test_sign_in[chromium]",
        "action": "click",
        "is_block": False,
        "outer_xpath": None,
        "original_page_url": f"{demo_url}/",
    }


def test_xdist_gives_the_same_report(pytester, demo_url, report):
    result = run_suite(pytester, demo_url, "--ui-coverage", "-n", "3", "--ui-coverage-output", "parallel.json")
    result.assert_outcomes(passed=6)
    assert entries_by_test(load(pytester, "parallel.json")) == entries_by_test(report)


def test_disabled_by_default(pytester, demo_url):
    run_suite(pytester, demo_url).assert_outcomes(passed=6)
    assert not (pytester.path / "ui-coverage.json").exists()


def keys(report):
    return {(page, xpath, entry["nodeid"]) for page, locators in report.items()
            for xpath, entries in locators.items() for entry in entries}


def test_append_adds_to_the_report_and_refreshes_tests_that_ran_again(pytester, demo_url, report):
    full = keys(report)
    sign_in = "test_suite.py::test_sign_in[chromium]"

    # The same tests again: nothing duplicated
    result = run_suite(pytester, demo_url, "--ui-coverage-append", "-k", "sign_in or checkout")
    result.stdout.fnmatch_lines(["*2 page(s), * element(s), 5 test(s) -> *ui-coverage.json (appended)"])
    again = load(pytester)
    assert keys(again) == full
    assert sum(len(entries) for locators in again.values() for entries in locators.values()) == len(full)

    # test_sign_in changed: its old element is dropped, the new one added, other tests kept
    pytester.makepyfile(test_suite=SUITE.format(base=demo_url).replace(
        'page.get_by_role("button", name="Sign in").click()',
        'page.get_by_role("link", name="Pricing").click()',
    ))
    pytester.runpytest_subprocess("-p", "no:cacheprovider", "--ui-coverage-append", "-k", "sign_in")
    changed = keys(load(pytester))
    assert (demo_url, "//button[@data-test='sign-in']", sign_in) not in changed
    assert {xpath for _, xpath, nodeid in changed if nodeid == sign_in} == {"//a[normalize-space()='Pricing']"}
    assert {k for k in changed if k[2] != sign_in} == {k for k in full if k[2] != sign_in}


def test_append_with_xdist(pytester, demo_url):
    run_suite(pytester, demo_url, "--ui-coverage", "-k", "sign_in")
    run_suite(pytester, demo_url, "--ui-coverage-append", "-n", "2", "-k", "checkout or enroll")
    tests = {entry["test_name"] for locators in load(pytester).values()
             for entries in locators.values() for entry in entries}
    assert tests == {"Sign in from the header", "test_checkout", "Enroll into Python", "Enroll into Playwright"}


def test_append_replaces_a_broken_report(pytester, demo_url):
    (pytester.path / "ui-coverage.json").write_text("not json")
    result = run_suite(pytester, demo_url, "--ui-coverage-append", "-k", "sign_in")
    result.stdout.fnmatch_lines(["*Could not read the previous report*", "*1 test(s) -> *ui-coverage.json"])
    assert keys(load(pytester)) == {(demo_url, "//button[@data-test='sign-in']", "test_suite.py::test_sign_in[chromium]")}
