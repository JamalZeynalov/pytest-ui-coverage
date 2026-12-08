# pytest-ui-coverage

A pytest plugin that records which page elements your **Playwright** or **Selenium** tests interact with
and writes a report for the [UI Tests Coverage](https://github.com/JamalZeynalov/ui-tests-coverage-extension)
browser extension. The extension then shows a badge with the number of tests on every covered element.

No changes in your tests or Page Objects: install the plugin and run pytest with one flag.

## Install

```shell
pip install pytest-ui-coverage
```

## Use

```shell
pytest --ui-coverage
```

```
------------------------------ UI coverage ------------------------------
2 page(s), 11 element(s), 5 test(s) -> /path/to/project/ui-coverage.json
```

Upload `ui-coverage.json` in the extension popup, open a covered page and click **Show coverage**.

### Options

| Command line | `pytest.ini` / `pyproject.toml` | Default |
|---|---|---|
| `--ui-coverage` | `ui_coverage = true` | off |
| `--ui-coverage-output PATH` | `ui_coverage_output = PATH` | `ui-coverage.json` |
| `--ui-coverage-append` | `ui_coverage_append = true` | off |

Parallel runs with **pytest-xdist** need nothing extra: the workers' results are merged into one file.

### Local runs: append instead of replace

`--ui-coverage` writes the report from scratch, so running one test leaves only that test in the file.
For local development use `--ui-coverage-append` (it turns recording on by itself):

```shell
pytest -k login --ui-coverage-append
```

- Tests from the previous runs stay in the report.
- A test that ran again replaces its old entries, so the report has no duplicates and forgets
  elements the test no longer uses.
- If the file is missing or broken, a new one is written.

## What gets recorded

The plugin works with the library your tests already use: Playwright, Selenium or both.
Nothing to configure.

### Playwright

Every time a test uses an element through Playwright's sync API:

- **Actions**: `click`, `fill`, `check`, `select_option`, `hover`, `press`, `set_input_files`, ...
- **Reads**: `inner_text`, `text_content`, `input_value`, `is_visible`, `get_attribute`, ...
- **Assertions**: `expect(locator).to_be_visible()`, `.to_have_text()`, ... (all `to_*` / `not_to_*`)
- **Legacy page methods** with a selector: `page.click("#save")`, `page.fill(...)`, ...

Any kind of locator works: `get_by_role`, `get_by_label`, `get_by_text`, CSS, XPath, `filter()`, `nth()`.

### Selenium

Every time a test uses a `WebElement`, directly or through Page Objects, Selene and other wrappers:

- **Actions**: `click`, `send_keys`, `clear`, `submit`
- **Reads**: `text`, `get_attribute`, `get_dom_attribute`, `get_property`, `is_displayed`, `is_enabled`, `is_selected`
  (so `WebDriverWait` + `expected_conditions` checks count too)
- **`Select`**: `select_by_visible_text`, `select_by_value`, ... are reported on the `<select>`, not the option
- **`ActionChains`**: `click`, `double_click`, `context_click`, `drag_and_drop`, `send_keys_to_element`, ...;
  `move_to_element` is reported as `hover`

Finding an element (`find_element`) alone is not an interaction.

### Locators in the report

The plugin resolves the actual element in the browser and stores a short unique XPath for it, preferring
`data-test` / `data-testid` / `id` / `name` / `aria-label` attributes, then the text, then a path from
the closest element with an id.

For each element the report keeps the page URL, the test and the action:

```json
{
  "https://shop.example.com/orders/X": {
    "//button[@data-test='pay']": [
      {
        "allure_id": "201",
        "test_name": "Pay for an order",
        "nodeid": "tests/test_orders.py::test_pay[chromium]",
        "action": "click",
        "is_block": false,
        "outer_xpath": null,
        "original_page_url": "https://shop.example.com/orders/42?step=2"
      }
    ]
  }
}
```

- Page URLs are normalized like the extension does: numbers become `X`, query and hash are dropped.
- **Test name**: `@allure.title` (parameters are substituted) or the test function name.
- **Test ID**: `@allure.id`, so the extension can link to the test case in Allure TestOps. Allure is optional.

## Limitations

- Playwright: only the **sync** API (what pytest-playwright uses); the async API is not recorded.
- Selenium: `ActionChains` steps that only use offsets (no element) are not recorded.
- Elements inside iframes and shadow DOM are skipped: the extension finds elements by XPath, which can't reach them.

## Development

```shell
python -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/playwright install chromium
.venv/bin/pytest
```

The tests run small Playwright and Selenium suites against the demo pages in `tests/demo/`, with and without xdist,
and check the generated report.
