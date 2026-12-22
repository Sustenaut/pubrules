"""Steps for the repos file `pubrules protect --repos` reads, against GitHub as each scenario
declares it (github_worlds.py), recorded in the test org and replayed from its cassette."""

from __future__ import annotations

import json

from github_worlds import world
from pytest_bdd import given, parsers, scenarios, then, when

from pubrules.api import repo_entries
from pubrules.repos import KEYS

scenarios("repos.feature")


@given(parsers.parse('the repos file marks "{one}" to protect, and "{two}" not'))
def repos_file(repo, ctx, one, two):
    (repo / "repos.json").write_text(json.dumps({"repositories": [
        {"repo": one, "protect": True, "govern": False},
        {"repo": two, "protect": False, "govern": True}]}))
    world(ctx, one)
    world(ctx, two)


@given(parsers.parse('the repos file gives "{slug}" every setting an entry may hold'))
def every_setting(repo, slug):
    entry = {"repo": slug, "protect": True, "govern": True, "queue": True, "project": "tools"}
    assert set(entry) == KEYS, "give this entry each setting pubrules.repos takes"
    (repo / "repos.json").write_text(json.dumps({"repositories": [entry]}))


@when("the repos file is read", target_fixture="listed")
def read_file(repo):
    return repo_entries((repo / "repos.json").read_text(), "repos.json")


@then("its one entry comes back as written")
def as_written(repo, listed):
    assert listed == json.loads((repo / "repos.json").read_text())["repositories"]


@given(parsers.parse('"{slug}" has a protect block requiring "{check}"'))
def has_block(ctx, slug, check):
    text = json.dumps({"kind": "utility", "protect": {"checks": [check], "release_app": 5925482}})
    world(ctx, slug).setdefault("files", {})["pubrules.json"] = text


@then("it does not succeed")
def not_ok(result):
    assert result.code != 0, result.stdout


@then(parsers.parse('it warns "{text}"'))
def warns(result, text):
    assert text in result.stderr, result.stderr


@then("it warns of nothing")
def no_warning(result):
    assert result.stderr == ""
