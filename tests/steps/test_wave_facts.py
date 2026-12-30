"""Steps for wave_facts.py, run as the ready jobs run it, against a git repository and a
stand-in pubdep that writes down what it was asked."""

from __future__ import annotations

import io
import json
import os
import stat
import subprocess

import pytest
from pytest_bdd import given, parsers, scenarios, then, when

from pubrules import wave_facts

scenarios("wave-facts.feature")

FACTS = {"format": 1, "ecosystem": "pypi", "packages": {}, "programs": {}, "cublets": None, "changes": None,
         "unread": []}
STAND_IN = """#!/bin/sh
echo "$@" >> "{asked}"
case "{does}" in
  fails) echo "pubdep: something before" >&2; echo "pubdep: {said}" >&2; exit 2 ;;
  text) echo "{said}" ;;
  slow) sleep 5 ;;
  *) cat "{facts}" ;;
esac
"""


@pytest.fixture
def world(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.org",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.org"}
    return {"root": root, "env": env, "report": tmp_path / "report.json", "asked": tmp_path / "asked.txt",
            "facts": tmp_path / "facts.json", "pubdep": tmp_path / "pubdep", "packages": [],
            "ready": {"ready": True, "failures": [], "plan_sha256": "ab" * 32}, "raw": None, "stamp": 1_700_000_000,
            "does": ("", "")}


def _git(world, *args, stamp=None):
    env = dict(world["env"])
    if stamp:
        env.update(GIT_AUTHOR_DATE=f"@{stamp} +0000", GIT_COMMITTER_DATE=f"@{stamp} +0000")
    subprocess.run(["git", *args], cwd=world["root"], env=env, check=True, capture_output=True)


@given(parsers.parse('a repository whose release.json names "{name}"'))
def repository(world, name):
    _git(world, "init", "-q", "-b", "main")
    (world["root"] / "release.json").write_text(json.dumps({"name": name}), encoding="utf-8")
    _git(world, "add", "-A")
    _git(world, "commit", "-q", "-m", "first", stamp=world["stamp"])


@given(parsers.parse('it was released as "{tag}"'))
def released(world, tag):
    world["stamp"] += 3600
    _git(world, "commit", "-q", "--allow-empty", "-m", tag, stamp=world["stamp"])
    _git(world, "tag", tag)


@given(parsers.parse('its report plans "{name}" from {old} to {new} at the tag "{tag}"'))
def plans(world, name, old, new, tag):
    world["packages"].append({"name": name, "from": old, "to": new, "tag": tag, "rows": []})


@given(parsers.parse('its report plans "{name}" from {old} to {new} with no tag'))
def plans_no_tag(world, name, old, new):
    world["packages"].append({"name": name, "from": old, "to": new, "rows": []})


@given("its report plans nothing")
def plans_nothing(world):
    world["packages"] = []


@given(parsers.parse('its report is "{text}"'))
def raw_report(world, text):
    world["raw"] = text


@given(parsers.parse('pubdep fails saying "{said}"'))
def pubdep_fails(world, said):
    world["does"] = ("fails", said)


@given(parsers.parse('pubdep prints "{said}"'))
def pubdep_text(world, said):
    world["does"] = ("text", said)


@given("pubdep prints facts of format 2")
def pubdep_format(world):
    world["does"] = ("text", '{"format": 2}')


@given("pubdep takes too long")
def pubdep_slow(world):
    world["does"] = ("slow", "")


@given("pubdep is not there")
def pubdep_missing(world):
    world["does"] = ("missing", "")


def _prepare(world):
    does, said = world["does"]
    world["facts"].write_text(json.dumps(FACTS), encoding="utf-8")
    if does != "missing":
        world["pubdep"].write_text(STAND_IN.format(asked=world["asked"], does=does, said=said.replace('"', '\\"'),
                                                   facts=world["facts"]), encoding="utf-8")
        world["pubdep"].chmod(world["pubdep"].stat().st_mode | stat.S_IXUSR)
    if world["raw"] is not None:
        world["report"].write_text(world["raw"], encoding="utf-8")
    else:
        world["report"].write_text(json.dumps({"repository": "Sustenaut/base", "sha": "5f3c" * 10, "package": "base",
                                               "ready": {**world["ready"], "packages": world["packages"]}}),
                                   encoding="utf-8")


@when("the facts are added to its report")
def add(world, capsys):
    _prepare(world)
    out = wave_facts.add(world["report"].read_text(encoding="utf-8"), world["root"], str(world["pubdep"]), 1)
    world["code"] = 1 if out is None else 0
    if out is not None:
        world["report"].write_text(out, encoding="utf-8")
    world["said"] = capsys.readouterr().err


@when("the ready job adds the facts to its report")
def ready_job(world, capsys, monkeypatch):
    _prepare(world)
    monkeypatch.chdir(world["root"])
    monkeypatch.setattr("sys.executable", str(world["pubdep"].with_name("python")))
    monkeypatch.setattr("sys.stdin", io.StringIO(world["report"].read_text(encoding="utf-8")))
    world["code"] = wave_facts.main(["--timeout", "5"])
    captured = capsys.readouterr()
    world["said"], world["written"] = captured.err, captured.out
    if captured.out:
        world["report"].write_text(captured.out, encoding="utf-8")


@then("nothing was written")
def nothing_written(world):
    assert world["written"] == ""


@then(parsers.parse("it ends with {code:d}"))
def ends(world, code):
    assert world["code"] == code, world["said"]


@then(parsers.parse('it says "{text}"'))
def says(world, text):
    assert text in world["said"]


def _report(world):
    return json.loads(world["report"].read_text(encoding="utf-8"))


@then(parsers.parse('the report\'s since is "{tag}"'))
def since_is(world, tag):
    assert _report(world)["since"] == tag


@then(parsers.parse('pubdep was asked for the facts since "{tag}"'))
def asked(world, tag):
    assert world["asked"].read_text(encoding="utf-8").split("\n")[0] == f"facts {tag}"


@then("pubdep was not asked")
def not_asked(world):
    assert not world["asked"].exists()


@then("the report holds the facts pubdep printed")
def holds_facts(world):
    report = _report(world)
    assert report["facts"] == FACTS and "facts_error" not in report


@then(parsers.parse('the report has no facts, since "{why}"'))
def no_facts(world, why):
    report = _report(world)
    assert report["facts"] is None and report["facts_error"] == why


@then("the report still holds what `pubrel ready` said")
def still_ready(world):
    report = _report(world)
    assert report["ready"]["packages"] == world["packages"] and report["repository"] == "Sustenaut/base"
