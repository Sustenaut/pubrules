"""Steps for the generated files: `pubrules derived`, and what sync makes of a built one."""

from __future__ import annotations

import json
import os
import subprocess

from pytest_bdd import given, parsers, scenarios, then

scenarios("derived.feature")

# The generator: gen.txt holds what source.txt says, once it has run.
MAKE = 'import pathlib\npathlib.Path("gen.txt").write_text(pathlib.Path("source.txt").read_text())\n'


def _git(repo, *args):
    subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True)


def _config(repo):
    return json.loads((repo / "pubrules.json").read_text())


def _write_config(repo, config):
    (repo / "pubrules.json").write_text(json.dumps(config, indent=2) + "\n")


def _file(repo, path, write):
    config = _config(repo)
    for entry in config["derived"]["files"]:
        if entry["path"] == path:
            entry["write"] = write
    _write_config(repo, config)


@given(parsers.parse('a git repository whose "{made}" is made from "{source}" by "{script}"'))
def generated(repo, made, source, script):
    (repo / script).write_text(MAKE)
    (repo / source).write_text("one")
    (repo / made).write_text("one")
    _write_config(repo, {"kind": "utility", "derived": {"files": [{"path": made, "write": ["python3", script]}]}})
    _git(repo, "init", "--quiet")
    _git(repo, "add", "-A")
    _git(repo, "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "--quiet", "-m", "seed")


@given(parsers.parse('its pyproject.toml has a [tool.pubdep] table for the package "{name}"'))
def pubdep_table(repo, name):
    (repo / "pyproject.toml").write_text(f'[project]\nname = "{name}"\nversion = "0.1.0"\n\n'
                                         '[tool.coverage.run]\npatch = ["subprocess"]\nparallel = true\n\n'
                                         "[tool.pubdep]\ntier = 2\n")
    (repo / "src" / name).mkdir(parents=True)
    (repo / "src" / name / "__init__.py").write_text("")
    pubdep(repo, "exit 0")


def pubdep(repo, then, known="items"):
    """A stand-in pubdep in the repository's .venv, which `derived` puts first on PATH:
    `items --write` (`cublets` from pubdep 0.2) writes the record where pubdep would.
    Another command fails, as argparse's does."""
    bin_ = repo / ".venv" / "bin"
    bin_.mkdir(parents=True, exist_ok=True)
    path = bin_ / "pubdep"
    path.write_text(f'#!/bin/sh\n[ "$1" = {known} ] || exit 2\n[ "$2" = --help ] && exit 0\n'
                    f'if [ "$2" = --write ]; then for d in src/*/; do echo "{{}}" > "$d/{known}.json"; done; '
                    f"exit 0; fi\n{then}\n")
    path.chmod(0o755)


@given(parsers.parse('the repository\'s .venv has a pubdep that knows "{known}" and not "{other}"'))
def newer_pubdep(repo, known, other):
    pubdep(repo, "exit 0", known)


@given("the package it names has no directory")
def no_directory(repo):
    (repo / "src" / "demo" / "__init__.py").unlink()


@then(parsers.parse('it lists only "{path}"'))
def lists_only(result, path):
    assert [d["path"] for d in json.loads(result.stdout)] == [path], result.stdout


@given("a pubdep whose check fails")
def failing_pubdep(repo):
    pubdep(repo, 'echo "item x uses a higher tier" >&2; exit 1')


@given(parsers.parse('"{source}" changes, and nothing makes "{made}" again'))
def source_changes(repo, source, made):
    (repo / source).write_text("two")


@given(parsers.parse('the derived block\'s file "{path}" is made by a command that fails'))
def fails(repo, path):
    _file(repo, path, ["python3", "-c", "raise SystemExit(3)"])


@given(parsers.parse('the derived block\'s file "{path}" is made by a command that makes nothing'))
def makes_nothing(repo, path):
    _file(repo, path, ["python3", "-c", "pass"])


@given(parsers.re(r'the derived block\'s file "(?P<path>[^"]+)" is made by "(?P<command>[^"]+)"$'))
def made_by(repo, path, command):
    _file(repo, path, command.split())


@given("the derived block says the files are built")
def built(repo):
    config = _config(repo)
    config["derived"]["built"] = True
    _write_config(repo, config)


@given(parsers.parse('"{path}" is not committed'))
def not_committed(repo, path):
    _git(repo, "rm", "--cached", "--quiet", path)
    (repo / path).unlink()


@given("a .gitignore whose last line has no line end")
def gitignore(repo):
    (repo / ".gitignore").write_text(".env\n.venv\n/scratch")


@given(parsers.parse("pubrules.json's derived block is '{text}'"))
def derived_block(repo, text):
    config = _config(repo)
    config["derived"] = json.loads(text)
    _write_config(repo, config)


@given(parsers.parse("pubrules.json's wheel block is '{text}'"))
def wheel_block(repo, text):
    config = _config(repo)
    config["wheel"] = json.loads(text)
    _write_config(repo, config)


@then(parsers.re(r'it lists "(?P<path>[^"]+)" made by "(?P<write>[^"]+)"(?:, checked by "(?P<check>[^"]+)")?, '
                 r"(?P<kind>committed|built)$"))
def lists(result, path, write, check, kind):
    found = {d["path"]: d for d in json.loads(result.stdout)}
    assert found[path] == {"path": path, "write": write.split(), **({"check": check.split()} if check else {}),
                           "kind": "commit" if kind == "committed" else "build"}, found


@then(parsers.parse('git no longer tracks "{path}", which is still there'))
def untracked(repo, path):
    done = subprocess.run(["git", "ls-files", "--", path], cwd=repo, capture_output=True, text=True, check=True)
    assert done.stdout == "" and (repo / path).is_file()


WHEEL = os.path.join(".github", "workflows", "wheel.yml")


@then(parsers.parse('wheel.yml makes the built files with "{command}" before it builds the wheel'))
def wheel_makes(repo, command):
    text = (repo / WHEEL).read_text()
    assert "tests/install-lock .venv/bin/pip" in text
    assert text.index("tests/install-lock") < text.index(command) < text.index("pip wheel"), text


@then("it installs the checkout itself first where the lock has no pubrules, as in pubrules' own repository")
def wheel_installs_itself(repo):
    text = (repo / WHEEL).read_text()
    own = "[ -x .venv/bin/pubrules ] || .venv/bin/pip install --quiet --no-deps -e ."
    assert text.index("tests/install-lock") < text.index(own) < text.index("pubrules derived --write"), text


@then(parsers.parse('wheel.yml fails a wheel that lacks "{inside}"'))
def wheel_checks(repo, inside):
    text = (repo / WHEEL).read_text()
    line = f'unzip -l "dist/$wheel" {inside} >/dev/null || {{ echo "$wheel lacks {inside}'
    assert line in text and text.index("pip wheel") < text.index(line), text


@then(parsers.parse('wheel.yml does not look for "{path}" in the wheel, which is outside src/'))
def wheel_skips(repo, path):
    assert f'"dist/$wheel" {path}' not in (repo / WHEEL).read_text()
