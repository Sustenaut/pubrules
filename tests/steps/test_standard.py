"""Steps for the standard's rule IDs, `pubrules required` and `pubrules
doc-coverage`, run against scratch Rust crates. cargo reads them
(`cargo metadata`) but builds nothing, so no network is needed."""

from __future__ import annotations

import json
import os
import re
import subprocess
from pathlib import Path

from pytest_bdd import given, parsers, scenarios, then, when

from pubrules import standard

SOURCE = Path(__file__).resolve().parents[2]

scenarios("standard.feature")
scenarios("doc-coverage.feature")


def crate(repo: Path, name: str, lib: str | None, main: bool = False, tests: str = "") -> None:
    (repo / "Cargo.toml").write_text(
        f'[package]\nname = "{name}"\nversion = "0.1.0"\nedition = "2021"\n'
        f'repository = "https://example.org/{name}"\n')
    (repo / "src").mkdir()
    if lib is not None:
        (repo / "src" / "lib.rs").write_text(lib)
    if main:
        (repo / "src" / "main.rs").write_text("fn main() {}\n")
    if tests:
        (repo / "tests").mkdir()
        (repo / "tests" / "it.rs").write_text(tests)
    (repo / "pubrules.json").write_text('{"kind": "rust"}\n')


TWICE = '''//! A crate.

/// Twice `n`.
///
/// ```
/// assert_eq!(demo::twice(2), 4);
/// ```
pub fn twice(n: u32) -> u32 {
    n * 2
}
'''
TEST = '''// covers: twice
#[test]
fn doubles() {
    assert_eq!(demo::twice(3), 6);
}
'''


@given(parsers.parse('a Rust repository whose crate "{name}" has a library'))
def rust_library(repo, name):
    crate(repo, name, TWICE)


@given(parsers.parse('a Rust repository whose crate "{name}" is only a binary'))
def rust_binary(repo, name):
    crate(repo, name, None, main=True)


@given(parsers.parse('a library "{name}" whose public function "{fn}" has an example and a test that covers it'))
def library_covered(repo, name, fn):
    crate(repo, name, TWICE, tests=TEST)


@given(parsers.parse('a library "{name}" whose public function "{fn}" has no example'))
def library_no_example(repo, name, fn):
    crate(repo, name, f"//! A crate.\n\n/// No example.\npub fn {fn}() {{}}\n")


@given(parsers.parse('a library "{name}" whose public function "{fn}" is declared "{declaration}" with no example'))
def library_declared(repo, name, fn, declaration):
    # The feature writes an ABI as 'C', since the step quotes the declaration.
    declaration = declaration.replace("'", '"')
    crate(repo, name, f"//! A crate.\n\n/// No example.\n{declaration}\n")


@given(parsers.parse('a library "{name}" whose async function "{fn}" has an example and an async test that covers it'))
def library_async(repo, name, fn):
    crate(repo, name, TWICE.replace("pub fn", "pub async fn"), tests=TEST.replace("\nfn ", "\nasync fn "))


@given(parsers.parse('a library "{name}" whose test covers "{item}", which does not exist'))
def library_bad_cover(repo, name, item):
    crate(repo, name, TWICE, tests=f"// covers: {item}\n#[test]\nfn t() {{}}\n")


@given(parsers.parse('a library "{name}" whose method "{method}" is in the block "{impl}"'))
def library_method(repo, name, method, impl):
    crate(repo, name, f"//! A crate.\n\npub struct Meter;\n\n{impl} {{\n"
                      f"    /// No example.\n    pub fn {method}() {{}}\n}}\n")


@given("GITHUB_OUTPUT names a file")
def github_output(repo, env):
    env["GITHUB_OUTPUT"] = str(repo / "github-output")


@then(parsers.parse('the GITHUB_OUTPUT file says "{line}"'))
def github_output_says(repo, line):
    assert line in (repo / "github-output").read_text().splitlines()


@when("standard.json is generated from the standard", target_fixture="generated")
def generated():
    return standard.generate(SOURCE)


@then("it is the standard.json pubrules ships")
def committed(generated):
    assert generated == (SOURCE / standard.GENERATED).read_text(), "run `make standard`"


@when("I read the standard", target_fixture="text")
def read_standard():
    return (SOURCE / standard.SOURCE).read_text()


@then('every "[checked" tag names a rule ID')
def every_tag_has_id(text):
    # The legend, **[checked]**, names the mark rather than a rule.
    tags = re.findall(r"(?<![`*])\[checked[^\]]*\]", text, re.S)
    assert tags
    bare = [t for t in tags if not re.match(r"\[checked:\s*RS-[A-Z]+-\d{2},", t)]
    assert not bare, bare


@then("no rule ID tags two rules")
def ids_unique(text):
    standard.parse(text)  # raises on a repeated ID


@when("I read the standard.json pubrules ships", target_fixture="shipped")
def shipped():
    return json.loads((SOURCE / standard.GENERATED).read_text())


@then("the rust pubrules.mk defines every target it names")
def makefile_has_targets(shipped):
    mk = (SOURCE / "src" / "pubrules" / "templates" / "rust" / "pubrules.mk").read_text()
    defined = set(re.findall(r"^([a-z-]+):", mk, re.M))
    named = {b["target"] for b in shipped["baseline"]}
    named |= {c["target"] for r in shipped["rules"] for c in r["checks"] if c["kind"] == "make"}
    assert named <= defined, f"pubrules.mk lacks {sorted(named - defined)}"


@then(parsers.parse('the rust pubrules.mk\'s "{target}" with no published crates runs "{command}"'))
def makefile_runs_none(tmp_path, target, command):
    makefile_runs(tmp_path, target, "", command)


RUST_MK = SOURCE / "src" / "pubrules" / "templates" / "rust" / "pubrules.mk"


def _make_rust(directory, target, *options):
    return subprocess.run(["make", *options, "--no-print-directory", "-f", str(RUST_MK), target, "CARGO=cargo"],
                          cwd=directory, capture_output=True, text=True, check=True,
                          env={**os.environ, "MAKEFLAGS": ""}).stdout


@when(parsers.parse('I ask the rust pubrules.mk what "{target}" runs'), target_fixture="planned")
def makefile_plan(tmp_path, target):
    (tmp_path / ".venv").mkdir()
    (tmp_path / ".venv" / "requirements.lock").touch()  # built already
    return _make_rust(tmp_path, target, "-n")


@then("it runs, in this order:")
def in_order(planned, docstring):
    at = 0
    for command in docstring.splitlines():
        assert command in planned[at:], f"no {command!r} after {planned[:at]!r} in:\n{planned}"
        at = planned.index(command, at) + len(command)


@when(parsers.parse('I make the rust pubrules.mk\'s "{target}" and run it as "{words}"'), target_fixture="result")
def make_and_run(tmp_path, target, words):
    _make_rust(tmp_path, target)
    return subprocess.run([str(tmp_path / target), *words.split()], capture_output=True, text=True, check=True)


@then(parsers.parse('the rust pubrules.mk\'s "{target}" for "{crates}" runs "{command}"'))
def makefile_runs(tmp_path, target, crates, command):
    mk = SOURCE / "src" / "pubrules" / "templates" / "rust" / "pubrules.mk"
    out = subprocess.run(["make", "-n", "--no-print-directory", "-f", str(mk), target,
                          f"PUBLISHED_CRATES={crates}", "CARGO=cargo"], cwd=tmp_path,
                         capture_output=True, text=True, check=True, env={**os.environ, "MAKEFLAGS": ""}).stdout
    lines = [line for line in out.splitlines() if line.strip()]
    assert len(lines) == 1 and command in lines[0], out


@given(parsers.parse('the pull request changes "{paths}"'))
def changed(repo, paths):
    (repo / "changed").write_text("\n".join(paths.split(",")) + "\n")


@then(parsers.parse('the plan line for "{job}" is "{targets}"'))
def plan_line(result, job, targets):
    lines = result.stdout.decode().splitlines() if isinstance(result.stdout, bytes) else result.stdout.splitlines()
    targets = "" if targets == "(none)" else targets
    assert f"{job}={targets}" in lines, lines


@then(parsers.parse('it lists as many judged rules as the standard has "[judged" marks, and section 10'))
def judged_count(shipped):
    from pubrules.standard import SOURCE
    text = (Path(__file__).resolve().parents[2] / SOURCE).read_text()
    # The legend above section 1 explains the mark; it marks no rule.
    text = text[text.index("\n## 1. "):]
    marks = text.count("[judged") + text.count("; judged:")
    assert len(shipped["judged"]) == marks + 1, [r["id"] for r in shipped["judged"]]
    assert shipped["judged"][-1]["id"] == "10.1"


def judged_rule(shipped, key):
    return next(r for r in shipped["judged"] if r["id"] == key)


@then(parsers.parse('the judged rule "{key}" is "{title}", for a {applies}'))
def judged_title(shipped, key, title, applies):
    rule = judged_rule(shipped, key)
    assert rule["title"] == title and rule["applies"] == applies, rule


@then(parsers.parse('the judged rule "{key}" asks "{question}" of {checked}'))
def judged_question(shipped, key, question, checked):
    rule = judged_rule(shipped, key)
    assert rule["question"] == question and rule["checked"] == checked, rule
