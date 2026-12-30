"""Steps for the pins a release wave moves between its tiers (wave_pins.py), in this process:
PyPI is on disk (test_age.py's), and what a release holds on GitHub is said by the scenario."""

from __future__ import annotations

import json
import os
import re
import subprocess

from pytest_bdd import given, parsers, scenarios, then, when
from test_age import noon, on_pypi, pypi_has, pypi_needing, times

from pubrules import age, nightly, releases, wave_pins

scenarios("wave-pins.feature")

WHO = ["-c", "user.name=t", "-c", "user.email=t@t"]
COMMIT = "a" * 40

# test_age.py's steps, which pytest-bdd finds only in the module that declares them.
given("it is noon on 2026-12-27")(noon)
given(parsers.re(r'PyPI has "(?P<name>[^"]+)" (?P<text>.* of "[^"]+")$'))(pypi_has)
given(parsers.re(r'PyPI has "(?P<name>[^"]+)" (?P<text>[^,]* of "[^"]+"), which needs "(?P<needs>[^"]+)"'))(pypi_needing)


def words(text):
    return [word.strip() for word in text.split(",")]


@given(parsers.parse('PyPI also has "{name}" {version} of "{day}", which needs "{needs}"'))
def pypi_also(tmp_path, env, name, version, day, needs):
    page = tmp_path / "index" / name / "json"
    before = json.loads(page.read_text())["releases"]
    on_pypi(tmp_path, env, name, times(f'{version} of "{day}"'), needs)
    after = json.loads(page.read_text())["releases"]
    page.write_text(json.dumps({"releases": before | after}))


@given(parsers.re(r'the requirements "(?P<asked>[^"]+)", locked as "(?P<locked>[^"]+)"'))
def requirements(repo, asked, locked):
    (repo / "tests").mkdir(exist_ok=True)
    (repo / "tests/requirements.txt").write_text("".join(f"{word}\n" for word in words(asked)))
    (repo / "tests/requirements.lock").write_text("".join(f"{word}\n" for word in words(locked)))


@given(parsers.parse("a lock that pins pubrules {version}"))
def lock_pins_pubrules(repo, version):
    (repo / "tests").mkdir(exist_ok=True)
    (repo / "tests/requirements.lock").write_text(f"pubrules=={version}\n")


@given(parsers.parse('a workflow that uses "{first}" and "{second}" at v{version}'))
def workflow(repo, first, second, version):
    path = repo / ".github/workflows/own.yml"
    path.parent.mkdir(parents=True)
    path.write_text("".join(f"    uses: {slug}/.github/workflows/x.yml@{COMMIT} # v{version}\n" for slug in (first, second)))


def moves(pubtest_ctx, repo, tmp_path, env, monkeypatch, ages, text):
    # What PyPI, on disk, says of each version's age, for pubrules in this process.
    for page in (tmp_path / "index").glob("*/json"):
        found = json.loads(page.read_text())["releases"]
        ages[("pypi", page.parent.name)] = {v: age.moment(files[0]["upload_time_iso_8601"]) for v, files in found.items()}
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setattr(nightly, "tagged", lambda *_: "b" * 40)
    monkeypatch.chdir(repo)
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (bin_dir / "pubrel").write_text("#!/bin/sh\nexit 0\n")
    (bin_dir / "pubrel").chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    for argv in (["init", "-q"], ["add", "-A"], [*WHO, "commit", "-q", "-m", "start"]):
        subprocess.run(["git", *argv], cwd=repo, check=True)
    (tmp_path / "versions.json").write_text(text)

    def run():
        raise SystemExit(wave_pins.run(repo, tmp_path / "versions.json", tmp_path / "body.md"))
    pubtest_ctx.attempt(run)
    return pubtest_ctx.outcome


def released(monkeypatch, wheels):
    """What each release carries, as GitHub says it: its wheel, or nothing."""
    monkeypatch.setattr(releases, "release_assets", lambda slug, tag: {
        f"{wheels[slug]}-{tag[1:]}-py3-none-any.whl": "0" * 64} if wheels.get(slug) else {})
    releases.release_files.cache_clear()
    releases.release_wheel.cache_clear()


@when(parsers.parse('the wave released "{slug}" {version}, whose wheel is "{wheel}", and the pins move'),
      target_fixture="result")
def released_and_moved(pubtest_ctx, repo, tmp_path, env, monkeypatch, listed, slug, version, wheel):
    released(monkeypatch, {slug: wheel})
    return moves(pubtest_ctx, repo, tmp_path, env, monkeypatch, listed, json.dumps({slug: version}))


@when(parsers.parse('the wave released "{one}" {first} as "{a}" and "{two}" {second} as "{b}", and the pins move'),
      target_fixture="result")
def two_released(pubtest_ctx, repo, tmp_path, env, monkeypatch, listed, one, first, a, two, second, b):
    released(monkeypatch, {one: a, two: b})
    return moves(pubtest_ctx, repo, tmp_path, env, monkeypatch, listed, json.dumps({one: first, two: second}))


@when(parsers.parse('the wave released "{slug}" {version}, which has no wheel, and the pins move'), target_fixture="result")
def crate_released(pubtest_ctx, repo, tmp_path, env, monkeypatch, listed, slug, version):
    released(monkeypatch, {})
    return moves(pubtest_ctx, repo, tmp_path, env, monkeypatch, listed, json.dumps({slug: version}))


@when(parsers.parse('the wave released "{slug}" {version}, which GitHub can\'t read, and the pins move'), target_fixture="result")
def unreadable(pubtest_ctx, repo, tmp_path, env, monkeypatch, listed, slug, version):
    return moves(pubtest_ctx, repo, tmp_path, env, monkeypatch, listed, json.dumps({slug: version}))


@when(parsers.re(r"the pins move to the versions '(?P<text>.*)'"), target_fixture="result")
def moved_to(pubtest_ctx, repo, tmp_path, env, monkeypatch, listed, text):
    return moves(pubtest_ctx, repo, tmp_path, env, monkeypatch, listed, text)


def said(result):
    return json.loads(result.stdout)


@then(parsers.re(r'it moved "(?P<moved>[^"]+)" and (?:nothing outside|outside "(?P<outside>[^"]+)")'))
def it_moved(result, moved, outside):
    assert said(result) == {"moved": [moved], "outside": [outside] if outside else []}


@then("it moved nothing, and nothing outside")
def moved_nothing(result):
    assert said(result) == {"moved": [], "outside": []}


@then(parsers.parse('the lock pins "{pins}"'))
def lock_pins(repo, pins):
    lines = re.findall(r"^\S+==\S+", (repo / "tests/requirements.lock").read_text(), re.M)
    assert sorted(lines) == sorted(words(pins))


def log(repo):
    return subprocess.run(["git", "log", "--format=%s"], cwd=repo, check=True, capture_output=True, text=True).stdout.splitlines()


@then(parsers.parse('one commit "{title}" holds it'))
def one_commit(repo, title):
    assert log(repo) == [title, "start"]
    assert not subprocess.run(["git", "status", "--porcelain"], cwd=repo, check=True, capture_output=True).stdout


@then("nothing was committed")
def no_commit(repo):
    assert log(repo) == ["start"]


@then(parsers.parse('the pull request\'s body lists "{line}"'))
def body_lists(tmp_path, line):
    assert re.search(rf"^- .*{re.escape(line)}$", (tmp_path / "body.md").read_text(), re.M)


@given(parsers.parse('a Cargo.lock with "{name}" {version}, a crate pubrules.json pins'))
def cargo_pinned(repo, name, version):
    (repo / "pubrules.json").write_text(json.dumps({"nightly": {"pins": {"crates": [name]}}}))
    (repo / "Cargo.toml").write_text("[workspace]\nmembers = []\n")
    (repo / "Cargo.lock").write_text(f'[[package]]\nname = "{name}"\nversion = "{version}"\n')


@given("cargo stands in, moving a crate to the version it is told")
def cargo_stands_in(repo, monkeypatch):
    def cargo(root, *argv):
        if "--precise" in argv:
            lock = root / "Cargo.lock"
            lock.write_text(re.sub(r'version = ".*"', f'version = "{argv[argv.index("--precise") + 1]}"', lock.read_text()))
        return subprocess.CompletedProcess(argv, 0, "", "")
    monkeypatch.setattr(nightly, "cargo", cargo)


@then(parsers.parse('the Cargo.lock has "{name}" {version}'))
def cargo_has(repo, name, version):
    assert nightly.locked(repo) == {name: version}


@then(parsers.parse('the workflow uses "{first}" at v{new} and "{second}" at v{old}'))
def workflow_uses(repo, first, new, second, old):
    assert (repo / ".github/workflows/own.yml").read_text().splitlines() == [
        f"    uses: {first}/.github/workflows/x.yml@{'b' * 40} # v{new}",
        f"    uses: {second}/.github/workflows/x.yml@{COMMIT} # v{old}"]


@when(parsers.parse('"{one}" moves "{name}" from {was} to {now}, and "{two}" from {had} to {has}'), target_fixture="seen")
def two_locks(one, name, was, now, two, had, has):
    return wave_pins.moves({(one, name): {was}, (two, name): {had}}, {(one, name): {now}, (two, name): {has}})


@then(parsers.parse('both moves of "{name}" are seen, to {first} and to {second}'))
def both_seen(seen, name, first, second):
    assert {(package, to) for package, _, to in seen} == {(name, first), (name, second)}
