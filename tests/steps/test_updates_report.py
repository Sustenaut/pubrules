"""Steps for the workflow that reports on third-party updates (updates_report.py)."""

from pytest_bdd import given, parsers, scenarios, then

from pubrules.updates_report import CALLER, PIN

scenarios("../features/updates-report.feature")


def _change(repo, old, new):
    text = (repo / CALLER).read_text(encoding="utf-8")
    assert old in text, text
    (repo / CALLER).write_text(text.replace(old, new), encoding="utf-8")


@given("the report on third-party updates is taken away")
def taken_away(repo):
    (repo / CALLER).unlink()


@given(parsers.parse('the report\'s pin has moved to "{pin}"'))
def pin_moved(repo, pin):
    _change(repo, PIN, pin)


@given(parsers.parse('the report has "{new}" for "{old}"'))
def report_changed(repo, new, old):
    _change(repo, old, new)


@then("the report is as pubrules writes it, with its own pin")
def report_written(repo):
    text = (repo / CALLER).read_text(encoding="utf-8")
    assert text.endswith(f"    uses: Sustenaut/pubfleet/{CALLER}@{PIN}\n") and "\nname: third-party\n" in text, text


@given("the repository is pubfleet, with the reusable workflow in place of its caller")
def is_pubfleet(repo):
    (repo / "pyproject.toml").write_text('[project]\nname = "pubfleet"\nversion = "0.0.0"\n', encoding="utf-8")
    (repo / CALLER).write_text("on:\n  workflow_call: {}\n", encoding="utf-8")
