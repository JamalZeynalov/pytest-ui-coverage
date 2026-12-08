"""The same checks for a pytest + Selenium suite."""

import json

import pytest

pytest.importorskip("selenium")

SUITE = '''
import allure
import pytest
from selenium import webdriver
from selenium.webdriver.common.action_chains import ActionChains
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.select import Select
from selenium.webdriver.support.ui import WebDriverWait

BASE = "{base}"


@pytest.fixture(scope="session")
def driver():
    options = webdriver.ChromeOptions()
    options.add_argument("--headless=new")
    options.add_argument("--no-sandbox")
    driver = webdriver.Chrome(options=options)
    yield driver
    driver.quit()


@allure.id("107")
@allure.title("Sign in from the header")
def test_sign_in(driver):
    driver.get(BASE + "/")
    driver.find_element(By.CSS_SELECTOR, "[data-test=sign-in]").click()


def test_subscribe(driver):
    driver.get(BASE + "/")
    driver.find_element(By.NAME, "email").send_keys("qa@example.com")
    driver.find_element(By.XPATH, "//button[.='Subscribe']").click()
    assert driver.find_element(By.TAG_NAME, "h1").text


def test_hover_and_wait(driver):
    driver.get(BASE + "/")
    ActionChains(driver).move_to_element(driver.find_element(By.LINK_TEXT, "Pricing")).perform()
    WebDriverWait(driver, 5).until(EC.element_to_be_clickable((By.CSS_SELECTOR, "[data-test=start-trial]")))


@allure.id("201")
def test_checkout(driver):
    driver.get(BASE + "/checkout.html?step=2#payment")
    driver.find_element(By.ID, "email").send_keys("qa@example.com")
    driver.find_element(By.CSS_SELECTOR, "input[value=paypal]").click()
    Select(driver.find_element(By.ID, "country")).select_by_visible_text("Poland")
    assert driver.find_element(By.CSS_SELECTOR, "[data-test=total]").text == "$108"


def test_without_ui(driver):
    assert driver.execute_script("return 1 + 1") == 2
'''


def entries(report):
    """{(page, xpath): {(test_name, allure_id, action)}}"""
    return {
        (page, xpath): {(e["test_name"], e["allure_id"], e["action"]) for e in items}
        for page, locators in report.items()
        for xpath, items in locators.items()
    }


def test_selenium_suite(pytester, demo_url):
    pytester.makepyfile(test_selenium_suite=SUITE.format(base=demo_url))
    result = pytester.runpytest_subprocess("-p", "no:cacheprovider", "-p", "no:playwright", "--ui-coverage")
    result.assert_outcomes(passed=5)
    result.stdout.fnmatch_lines(["*2 page(s), * element(s), 4 test(s) -> *ui-coverage.json"])
    report = json.loads((pytester.path / "ui-coverage.json").read_text())

    assert sorted(report) == [demo_url, f"{demo_url}/checkout.html"]
    found = entries(report)
    home = {xpath: tests for (page, xpath), tests in found.items() if page == demo_url}
    assert home == {
        "//button[@data-test='sign-in']": {("Sign in from the header", "107", "click")},
        "//input[@name='email']": {("test_subscribe", None, "send_keys")},
        "//button[normalize-space()='Subscribe']": {("test_subscribe", None, "click")},
        "//h1[normalize-space()='Learn test automation from people who ship']": {("test_subscribe", None, "text")},
        "//a[normalize-space()='Pricing']": {("test_hover_and_wait", None, "hover")},
        "//a[@data-test='start-trial']": {
            ("test_hover_and_wait", None, "is_displayed"), ("test_hover_and_wait", None, "is_enabled")},
    }
    checkout = {xpath: tests for (page, xpath), tests in found.items() if page == f"{demo_url}/checkout.html"}
    # Select clicks the <option> itself: only the <select> is reported
    assert checkout == {
        "//input[@id='email']": {("test_checkout", "201", "send_keys")},
        "//input[@name='method' and @value='paypal']": {("test_checkout", "201", "click")},
        "//select[@id='country']": {("test_checkout", "201", "select_by_visible_text")},
        "//span[@data-test='total']": {("test_checkout", "201", "text")},
    }
    entry = report[f"{demo_url}/checkout.html"]["//select[@id='country']"][0]
    assert entry["nodeid"] == "test_selenium_suite.py::test_checkout"
    assert entry["original_page_url"] == f"{demo_url}/checkout.html?step=2#payment"
