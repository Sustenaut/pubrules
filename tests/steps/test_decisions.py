"""Steps for `pubrules decisions`, against a scratch repository with a small
decision log, committed as a base and then changed one commit at a time."""

from __future__ import annotations

import json
import subprocess

from conftest import pubrules
from pytest_bdd import given, parsers, scenarios

scenarios("decisions.feature")

CHECKOUT = {"5.1.0": "fbc6f3992d24b796d5a048ff273f7fcc4a7b6c09",
            "7.0.1": "0f1e2d3c4b5a69788796a5b4c3d2e1f00f1e2d3c"}
ADR = """---
status: accepted
---

# Record decisions as Y-statements
"""
STATEMENT = """---
date: {date}
title: {title}
context: [tooling]
adr: [0001]
decided-by: David
{extra}---

In the context of {about}, facing choices nobody wrote down, we decided for
{what}, and neglected relying on memory, to achieve a record people read,
accepting a few sentences of reasoning on every change.
"""
# What the base holds beside the log: a pin in a workflow, a lockfile, a
# crate's manifest, and code.
PROJECT = {
    ".github/workflows/ci.yml": ("on: pull_request\njobs:\n  ci:\n    runs-on: ubuntu-latest\n    steps:\n"
                                 f"      - uses: actions/checkout@{CHECKOUT['5.1.0']} # v5.1.0\n"),
    "Cargo.lock": '[[package]]\nname = "serde_json"\nversion = "1.0.150"\n',
    "Cargo.toml": '[package]\nname = "app"\nversion = "0.1.0"\n\n[dependencies]\nserde_json = "1.0.150"\n',
    "src/app.py": 'TIMEOUT = 1\nVERSION = "1.5"\n',
    "lib/page.js": "const debug = false\nconst asset = 'alpinejs@3.17.4 sha384-OLD'\n",
}


def git(repo, *args):
    subprocess.run(["git", "-c", "user.name=Test", "-c", "user.email=test@example.invalid", *args],
                   cwd=repo, check=True, capture_output=True)


def statement(date, title, about, what, extra=""):
    return STATEMENT.format(date=date, title=title, about=about, what=what, extra=extra)


def write_timeline(repo):
    from pubrules.decisions import settings, timeline
    log = settings(repo)
    (log.root / "TIMELINE.md").write_text(timeline(log), encoding="utf-8")


def commit(repo, message):
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", message)


@given("a decision log with one statement")
def decision_log(repo):
    root = repo / "docs/decisions"
    (root / "adr").mkdir(parents=True)
    (root / "y").mkdir()
    (root / "README.md").write_text("# Decisions\n")
    (root / "contexts.md").write_text("- `tooling`: how the repository is built and checked\n")
    (root / "adr/0001-record-decisions.md").write_text(ADR)
    (root / "y/2026-12-01-keep-a-log.md").write_text(
        statement("2026-12-01", "Keep a decision log", "a repository many agents change", "a log of Y-statements"))
    write_timeline(repo)


@given(parsers.parse('the statement "{name}" lacks its "{part}" part'))
def lacks_part(repo, name, part):
    path = repo / "docs/decisions/y" / name
    path.write_text(path.read_text().replace(part, "and so"))


@given(parsers.parse('a standing statement that covers "{kind}"'))
def standing(repo, kind):
    (repo / "docs/decisions/y/2026-12-01-take-version-moves.md").write_text(statement(
        "2026-12-01", "Take version moves without a statement each", "keeping pins current",
        "letting a change that only moves versions rely on this statement", f"covers: [{kind}]\n"))
    write_timeline(repo)


@given("the repository is a pubrules utility")
def utility(repo, run):
    assert run(pubrules(), "init", "--kind=utility", cwd=repo).code == 0


def committed(repo):
    git(repo, "init", "-q", "-b", "main")
    commit(repo, "base")
    git(repo, "tag", "base")


@given("the log is committed as the base")
def base(repo):
    for path, text in PROJECT.items():
        (repo / path).parent.mkdir(parents=True, exist_ok=True)
        (repo / path).write_text(text)
    committed(repo)


@given("the log is committed as the base, with AGENTS.md out of step")
def base_out_of_step(repo):
    """A pubrules repository's own files, which pubrules' sync writes: no workflow of the scenario's."""
    agents = repo / "AGENTS.md"
    agents.write_text(agents.read_text().replace("# Working in this repository", "# Working here"))
    committed(repo)


@given(parsers.parse('the log is committed as the base, beside a crate "{name}" whose SUPPLY-CHAIN.md is out of step'))
def base_crate(repo, run, name):
    """A crate with no dependencies, its cargo vet files, and a report someone edited:
    cargo reads it offline."""
    (repo / "Cargo.toml").write_text(f'[package]\nname = "{name}"\nversion = "0.1.0"\nedition = "2021"\n')
    (repo / "src").mkdir()
    (repo / "src/lib.rs").write_text("")
    chain = repo / "supply-chain"
    chain.mkdir()
    (chain / "config.toml").write_text('[cargo-vet]\nversion = "0.10"\n')
    (chain / "audits.toml").write_text("")
    (chain / "imports.lock").write_text("")
    subprocess.run(["cargo", "generate-lockfile", "--offline"], cwd=repo, check=True, capture_output=True)
    assert run(pubrules(), "supply-chain", name, cwd=repo).code == 0
    report = repo / "SUPPLY-CHAIN.md"
    report.write_text(report.read_text() + "\nEdited.\n")
    committed(repo)


@given(parsers.parse('the head commit runs pubrules supply-chain for "{name}"'))
def runs_supply_chain(repo, run, name):
    assert run(pubrules(), "supply-chain", name, cwd=repo).code == 0
    commit(repo, "supply-chain")


@given("the head commit adds a statement")
def adds_statement(repo):
    (repo / "docs/decisions/y/2026-12-02-second-choice.md").write_text(statement(
        "2026-12-02", "A second choice", "a second change", "the second way"))
    write_timeline(repo)
    commit(repo, "a second choice")


@given(parsers.parse('the head commit changes "{path}" from "{before}" to "{after}"'))
def changes(repo, path, before, after):
    target = repo / path
    text = target.read_text()
    assert before in text, f"{path} holds no {before!r}"
    target.write_text(text.replace(before, after))
    commit(repo, f"change {path}")


@given(parsers.parse('a feature "{path}" with a scenario "{name}" tagged "{tag}"'))
def tagged_feature(repo, path, name, tag):
    target = repo / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(f"Feature: The log\n\n  Rule: Kept\n\n    {tag}\n    Scenario: {name}\n      Given a log\n")
    write_timeline(repo)


@given(parsers.parse('the head commit adds the binary file "{path}"'))
def adds_binary(repo, path):
    target = repo / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(bytes(range(256)))
    commit(repo, "binary")


@given(parsers.parse('the head commit adds a "{category}" change row "{change}"'))
def adds_row(repo, category, change):
    """The row `pubrel add` writes for the release notes, as the nightly's PRs carry."""
    row = repo / "corpus/publets/pkg.demo/unreleased/20261209T212300Z-move.json"
    row.parent.mkdir(parents=True, exist_ok=True)
    row.write_text(json.dumps({"category": category, "change": change}, indent=2) + "\n")
    commit(repo, "row")


@given(parsers.parse('the head commit moves the checkout pin from "{old}" to "{new}" and changes "Cargo.lock"'))
def moves_checkout(repo, old, new):
    ci = repo / ".github/workflows/ci.yml"
    ci.write_text(ci.read_text().replace(f"{CHECKOUT[old]} # v{old}", f"{CHECKOUT[new]} # v{new}"))
    lock = repo / "Cargo.lock"
    lock.write_text(lock.read_text().replace("1.0.150", "1.0.157"))
    commit(repo, "move pins")


@given(parsers.parse('the head commit moves "{name}" in "{path}" from "{old}" to "{new}"'))
def moves_in(repo, name, path, old, new):
    target = repo / path
    target.write_text(target.read_text().replace(f'{name} = "{old}"', f'{name} = "{new}"'))
    commit(repo, f"move {name}")


@given("the head commit applies advisory floors")
def applies_floors(repo):
    """What `pubrules floors apply` writes: floors.json, the Python constraints, and an
    override scoped to the affected npm copies."""
    (repo / "floors.json").write_text(json.dumps({"version": 1, "floors": [
        {"ecosystem": "npm", "package": "minimatch", "min": "11.0.10", "added": "2026-12-10",
         "advisories": [{"id": "GHSA-minimatch", "affected": [{"introduced": "10.0.0", "fixed": "11.0.10"}]}]},
    ]}, indent=2) + "\n")
    (repo / "tests").mkdir(exist_ok=True)
    (repo / "tests/constraints.txt").write_text("urllib3>=2.6.0\n")
    manifest = json.loads((repo / "package.json").read_text())
    manifest["overrides"]["minimatch@>=10.0.0 <11.0.10"] = ">=11.0.10 <12.0.0"
    (repo / "package.json").write_text(json.dumps(manifest, indent=2) + "\n")
    commit(repo, "apply advisory floors")


@given("the head commit runs pubrules sync")
def runs_sync(repo, run):
    assert run(pubrules(), "sync", cwd=repo).code == 0
    commit(repo, "sync")
