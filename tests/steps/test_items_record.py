"""Steps for the items record check: pubdep pinned where pyproject.toml has [tool.pubdep]."""

from __future__ import annotations

import json
import re

from pytest_bdd import given, parsers, scenarios, then

from pubrules import __version__, repository

scenarios("items-record.feature")

HASH = "--hash=sha256:" + "0" * 64
# The coverage settings a Python package's check asks for, as test_lint's.
COVERAGE = '[tool.coverage.run]\npatch = ["subprocess"]\nparallel = true\n'


@given("a Python repository that does not lint")
def python_package(repo):
    config = {"kind": "utility", "ci": {"with": {"test": "make functional"}, "release": False}}
    (repo / "pyproject.toml").write_text('[project]\nname = "demo"\nversion = "0.1.0"\n\n' + COVERAGE)
    (repo / "pubrules.json").write_text(json.dumps(config))


@given("its pyproject.toml has a [tool.pubdep] table")
def pubdep_table(repo):
    path = repo / "pyproject.toml"
    path.write_text(path.read_text() + "\n[tool.pubdep]\ntier = 2\n")


@given(parsers.re(r"a lock that pins this pubrules and (?P<pubdep>no pubdep|the pubdep it checks records with)"))
def lock(repo, pubdep):
    lines = [f"pubrules=={__version__} \\\n    {HASH}\n"]
    if pubdep.startswith("the"):
        lines.append(f"pubdep=={repository.PUBDEP} \\\n    {HASH}\n")
    (repo / "tests").mkdir(exist_ok=True)
    (repo / "tests" / "requirements.lock").write_text("".join(lines))


@then("tests/requirements-pubrules.txt pins the pubdep this pubrules checks records with")
def pins_pubdep(repo):
    text = (repo / "tests" / "requirements-pubrules.txt").read_text()
    assert re.search(rf"^pubdep=={re.escape(repository.PUBDEP)}$", text, re.M), text


@then("tests/requirements-pubrules.txt names no pubdep")
def no_pubdep(repo):
    text = (repo / "tests" / "requirements-pubrules.txt").read_text()
    assert "pubdep" not in text, text
