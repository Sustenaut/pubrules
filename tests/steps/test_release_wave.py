"""Steps for the release-wave workflow's stages (release_wave.py), run through `pubrules
label-release` as the workflow runs them, against a fake engine and fake lookups."""

from __future__ import annotations

import json
import re
import os
import stat
import subprocess
from pathlib import Path

import pytest
import yaml
from pytest_bdd import given, parsers, scenarios, then, when

from pubrules import label_release as lr
from pubrules.service_needs import Http

scenarios("release-wave.feature")

TOKEN = "oidc-token-for-the-engine"
SHA = "5f3c" * 10
WAVE_SHA = "cd" * 32
PLAN = "ab" * 32
ENGINE = "https://convergence.example"
RELEASE_TOKEN = "release-token-secret"


def _row(package: str, version: str, **more) -> dict:
    return {"repository": f"Sustenaut/{package}", "package": package, "version": version, "sha": SHA,
            "plan_sha256": PLAN, **more}


class Engine:
    """Answers by method and path; a refusal or silence for every call."""

    def __init__(self) -> None:
        self.routes: dict[tuple[str, str], object] = {}
        self.later: dict[tuple[str, str], object] = {}  # what a route answers once it was asked
        self.asked: list[tuple[str, str, dict | None]] = []
        self.refusal: tuple[int, str] | None = None
        self.silent = False

    def send(self, method, url, headers, data):
        path = url.removeprefix(ENGINE)
        self.asked.append((method, path, json.loads(data) if data else None))
        if self.silent:
            raise ConnectionRefusedError("refused")
        answer = self.routes.get((method, path))
        if (method, path) in self.later:
            self.routes[(method, path)] = self.later.pop((method, path))
        if isinstance(answer, tuple):
            return answer[0], json.dumps({"refused": answer[1]}).encode()
        if answer is None and self.refusal:
            return self.refusal[0], json.dumps({"refused": self.refusal[1]}).encode()
        return 200, json.dumps(answer or {}).encode()


class Stage:
    def __init__(self, tmp_path) -> None:
        self.dir = tmp_path
        self.engine = Engine()
        self.now = 0.0
        self.lines: list[str] = []
        self.code: int | None = None
        self.lookups: dict[str, list[int]] = {}
        self.files: dict[str, str] = {}
        self.names: dict[str, str] = {}  # the name a package is published under, where not its own

    def http(self) -> Http:
        def sleep(seconds):
            self.now += seconds
        return Http(send=self.engine.send, token=lambda audience: TOKEN, sleep=sleep,
                    clock=lambda: self.now, out=self.lines.append)

    def lookup(self, url: str) -> int:
        answers = self.lookups.get(url, [404])
        return answers.pop(0) if len(answers) > 1 else answers[0]

    def read(self, url: str) -> str | None:
        return self.files.get(url)

    def outputs(self) -> dict[str, str]:
        path = self.dir / "output"
        text = path.read_text() if path.exists() else ""
        return dict(line.split("=", 1) for line in text.splitlines())

    def summary(self) -> str:
        path = self.dir / "summary"
        return path.read_text() if path.exists() else ""


@pytest.fixture
def stage(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    return Stage(tmp_path)


# --- the wave and the engine -------------------------------------------------------------------


@given("the wave of pubrel 0.10.3 and pubfleet 0.14.0 in a file")
def wave_file(stage):
    (stage.dir / "wave.json").write_text(json.dumps({"packages": [_row("pubrel", "0.10.3"),
                                                                  _row("pubfleet", "0.14.0")]}))


@given("an empty wave in a file")
def empty_wave(stage):
    (stage.dir / "wave.json").write_text(json.dumps({"packages": []}))


@given("a file that holds no wave")
def no_wave(stage):
    (stage.dir / "wave.json").write_text("[]")


@given(parsers.parse('the engine answers the wave "{wave_id}" with its SHA-256'))
def answers_wave(stage, wave_id):
    stage.engine.routes[("POST", "/waves")] = {
        "id": wave_id, "sha256": WAVE_SHA, "state": "planned",
        "packages": [_row("pubrel", "0.10.3", state="planned"), _row("pubfleet", "0.14.0", state="planned")]}


@given("the engine answers a wave with no id")
def wave_no_id(stage):
    stage.engine.routes[("POST", "/waves")] = {"state": "planned", "sha256": WAVE_SHA}


@given(parsers.parse('the engine refuses with {status:d} "{reason}"'))
def refuses(stage, status, reason):
    stage.engine.refusal = (status, reason)


@given("the engine does not answer")
def silent(stage):
    stage.engine.silent = True


@given(parsers.re(r"the engine approves the wave, (?P<how>releasing pubrel and dropping pubfleet|dropping both)"
                  r' as "(?P<reason>[^"]+)"$'))
def approves(stage, how, reason):
    dropped = {"state": "dropped", "reason": reason}
    rows = [_row("pubrel", "0.10.3", state="cutting", release="r-1") if how.startswith("releasing")
            else _row("pubrel", "0.10.3", **dropped), _row("pubfleet", "0.14.0", **dropped)]
    stage.engine.routes[("POST", "/waves/w-1/approve")] = {"id": "w-1", "sha256": WAVE_SHA, "state": "approved",
                                                          "approver": "schryer", "packages": rows}


def _cut(**more) -> dict:
    return {"release_token": RELEASE_TOKEN, "corpus_token": "corpus-token-secret", "corpus_commit": "1" * 40,
            "approved_sha": SHA, "corpus_repository": "Sustenaut/publet-corpus", **more}


@given(parsers.parse('the engine hands the cut of release "{release}" for "{repository}" at the approved commit'))
def hands_cut(stage, release, repository):
    stage.engine.routes[("GET", f"/releases/{release}")] = {
        "id": release, "state": "cutting", "approver": "schryer",
        "cut": _cut(repository=repository, package="pubrel")}


@given(parsers.parse('the engine answers release "{release}" as "{state}", with no cut'))
def no_cut(stage, release, state):
    stage.engine.routes[("GET", f"/releases/{release}")] = {"id": release, "state": state}


@given(parsers.parse('the engine hands a cut of release "{release}" naming no repository'))
def cut_no_repository(stage, release):
    stage.engine.routes[("GET", f"/releases/{release}")] = {"id": release, "state": "cutting", "cut": _cut()}


@given(parsers.re(r'the engine\'s wave "(?P<wave_id>[^"]+)" released (?P<what>pubrel 0\.10\.3 and pubfleet 0\.14\.0|'
                  r"(?:pubrel 0\.10\.3|pubtest 0\.8\.10|theme 0\.1\.1|observability 0\.11\.0|pg-backup 0\.4\.3) alone|nothing)$"))
def wave_released(stage, wave_id, what):
    if what.endswith(" alone"):
        package, version = what.split()[:2]
        rows = [_row(package, version, state="merging", release="r-1")]
    elif what == "nothing":
        rows = [_row("pubrel", "0.10.3", state="dropped", reason="moved")]
    else:
        rows = [_row("pubrel", "0.10.3", state="merging", release="r-1"),
                _row("pubfleet", "0.14.0", state="merging", release="r-2")]
    stage.engine.routes[("GET", f"/waves/{wave_id}")] = {"id": wave_id, "sha256": WAVE_SHA, "state": "approved",
                                                         "packages": rows}
    stage.engine.routes[("POST", f"/waves/{wave_id}/done")] = {"id": wave_id, "sha256": WAVE_SHA, "state": "done"}


@given("the engine says from the second look that pubrel's release failed")
def failed_later(stage):
    first = stage.engine.routes[("GET", "/waves/w-1")]
    stage.engine.later[("GET", "/waves/w-1")] = {
        **first, "packages": [{**first["packages"][0], "state": "failed", "reason": "cut-failed"}]}


@given("the engine answers the wave's second question with 503")
def silent_later(stage):
    stage.engine.later[("GET", "/waves/w-1")] = (503, "")


@then("the stage waited less than a minute")
def waited_little(stage):
    assert 0 < stage.now < 60, stage.now


@given(parsers.parse('the engine refuses the done post with {status:d} "{reason}"'))
def done_refused(stage, status, reason):
    wave_released(stage, "w-1", "pubrel 0.10.3 alone")
    configured(stage, "pubrel", "0.10.3", "Rust, with no crates block")
    out_on(stage, "pubrel", "0.10.3", "tag", "")
    stage.engine.routes[("POST", "/waves/w-1/done")] = (status, reason)


CONFIGS = {  # what each configuration in the scenarios is: release.json's manifest, the manifest, pubrules.json
    "npm": ({"kind": "npm", "path": "package.json"}, None, {}),
    "Python, on the GitHub release only": ({"kind": "pyproject", "path": "pyproject.toml"}, "[project]\nname = \"{name}\"\n",
                                           {"wheel": {"pypi": False}}),
    "Rust, published to crates.io": ({"kind": "cargo-package", "path": "Cargo.toml"}, "[package]\nname = \"{name}\"\n",
                                     {"kind": "rust", "crates": {"crates_io": True}}),
    "Rust, with the .crate on the GitHub release only": ({"kind": "cargo-package", "path": "Cargo.toml"},
                                                         "[package]\nname = \"{name}\"\n",
                                                         {"kind": "rust", "crates": {"crates_io": False}}),
    "Rust, with no crates block": ({"kind": "cargo-package", "path": "Cargo.toml"}, "[package]\nname = \"{name}\"\n",
                                   {"kind": "rust"}),
    "Python, with no wheel block and no wheel.yml": ({"kind": "pyproject", "path": "pyproject.toml"},
                                                     "[project]\nname = \"{name}\"\n", {}),
    "Python, with its wheel switched off": ({"kind": "pyproject", "path": "pyproject.toml"},
                                            "[project]\nname = \"{name}\"\n", {"wheel": False}),
    "Python, with no block but a managed wheel.yml": ({"kind": "pyproject", "path": "pyproject.toml"},
                                                      "[project]\nname = \"{name}\"\n", {}),
    "Python, with no block but a wheel.yml that uploads to PyPI": ({"kind": "pyproject", "path": "pyproject.toml"},
                                                                    "[project]\nname = \"{name}\"\n", {}),
    "Python, with an unreadable manifest": ({"kind": "pyproject", "path": "pyproject.toml"}, "[project\nname =",
                                            {"wheel": {"pypi": True}}),
}


@given(parsers.re(r"(?P<package>[\w-]+)'s configuration at v(?P<version>\S+) is (?P<config>.+)$"))
def configured(stage, package, version, config):
    raw = f"https://raw.githubusercontent.com/Sustenaut/{package}/v{version}/"
    if config == "unreadable":
        stage.files[raw + "release.json"] = "[not json"
        stage.files[raw + "pubrules.json"] = "[]"
        return
    name = package
    if config.startswith("Python, published to PyPI as "):
        name = config.rsplit(" ", 1)[1]
        manifest, text, pubrules = ({"kind": "pyproject", "path": "pyproject.toml"}, "[project]\nname = \"{name}\"\n",
                                    {"wheel": {"pypi": True}})
    else:
        manifest, text, pubrules = CONFIGS[config]
    stage.names[package] = name
    stage.files[raw + "release.json"] = json.dumps({"name": package, "manifest": manifest})
    stage.files[raw + "pubrules.json"] = json.dumps(pubrules)
    if text is not None:
        stage.files[raw + manifest["path"]] = text.format(name=name)
    if "but a" in config:
        uploads = "uses: pypa/gh-action-pypi-publish@v1\n" if "PyPI" in config else ""
        stage.files[raw + ".github/workflows/wheel.yml"] = "name: wheel\n" + uploads


@given(parsers.re(r"(?P<package>[\w-]+) v(?P<version>\S+) is out on (?P<places>[a-z, -]+?)(?P<late> from the second look)?$"))
def out_on(stage, package, version, places, late):
    tag = f"v{version}"
    name = stage.names.get(package, package)
    places = [p.strip() for p in places.split(",")]
    stage.lookups[f"https://api.github.com/repos/Sustenaut/{package}/git/ref/tags/{tag}"] = [404, 200] if late else [200]
    norm = re.sub(r"[-_.]+", "_", name).lower()
    crate = "cargo" in stage.files.get(f"https://raw.githubusercontent.com/Sustenaut/{package}/{tag}/release.json", "")
    assets = [{"name": f"{name}-{version}.crate"} if crate else
              {"name": f"{norm}-{version}-py3-none-any.whl"}, "odd"]
    stage.files[f"https://api.github.com/repos/Sustenaut/{package}/releases/tags/{tag}"] = json.dumps(
        {"assets": assets if "github-release" in places else []})
    if "pypi" in places:
        stage.lookups[f"https://pypi.org/pypi/{name}/{version}/json"] = [200]
    if "crates" in places:
        stage.lookups[f"https://crates.io/api/v1/crates/{name}/{version}"] = [200]


# --- running the stage --------------------------------------------------------------------------


def _run(stage, argv):
    env = {"GITHUB_OUTPUT": str(stage.dir / "output"), "GITHUB_STEP_SUMMARY": str(stage.dir / "summary")}
    stage.code = lr.main([*argv, "--engine", ENGINE], env=env, http=stage.http(), lookup=stage.lookup,
                         read=stage.read)


@when(parsers.re(r'the workflow runs "(?P<name>wave-plan)"$'))
def runs(stage, name):
    _run(stage, [name, "--wave", "wave.json"])


@when(parsers.parse('the workflow runs "wave-approve" for the wave "{wave_id}"'))
def runs_approve(stage, wave_id):
    _run(stage, ["wave-approve", "--wave", wave_id, "--sha256", WAVE_SHA])


@when(parsers.parse('the workflow runs "wave-take" for the release "{release}"'))
def runs_take(stage, release):
    _run(stage, ["wave-take", "--release", release, "--hand-off", "cut.json"])


@when(parsers.parse('the workflow runs "wave-done" for the wave "{wave_id}", waiting {minutes:d} minutes'))
def runs_done(stage, wave_id, minutes):
    _run(stage, ["wave-done", "--wave", wave_id, "--minutes", str(minutes)])


# --- what it did ---------------------------------------------------------------------------------


@then(parsers.parse("the stage ends with {code:d}"))
def ends(stage, code):
    assert stage.code == code, (stage.code, stage.summary(), stage.lines)


@then(parsers.parse('the engine was posted the wave\'s two packages at "{path}"'))
def posted_wave(stage, path):
    assert stage.engine.asked == [("POST", path, {"packages": [_row("pubrel", "0.10.3"),
                                                               _row("pubfleet", "0.14.0")]})]


@then("the engine was asked nothing")
def asked_nothing(stage):
    assert stage.engine.asked == []


@then(parsers.parse('the step outputs "wave" as "{wave_id}" and "sha256" as the wave\'s SHA-256'))
def outputs_wave(stage, wave_id):
    assert stage.outputs() == {"wave": wave_id, "sha256": WAVE_SHA}


@then(parsers.parse('the summary includes "{text}"'))
def summary_has(stage, text):
    assert text in stage.summary(), stage.summary()


@then(parsers.parse('the engine was posted the wave\'s SHA-256 at "{path}"'))
def posted_sha(stage, path):
    assert stage.engine.asked == [("POST", path, {"sha256": WAVE_SHA})]


@then('the step outputs the legs of pubrel alone, and "cuts" as "true"')
def legs(stage):
    out = stage.outputs()
    assert json.loads(out["legs"]) == [{"repository": "Sustenaut/pubrel", "package": "pubrel", "release": "r-1",
                                        "plan_sha256": PLAN}]
    assert out["cuts"] == "true"


@then(parsers.parse('the step outputs "cuts" as "{value}"'))
def cuts(stage, value):
    assert stage.outputs()["cuts"] == value
    assert json.loads(stage.outputs()["legs"]) == []


@then(parsers.parse('the step outputs "repository" as "{repository}" and "approved_sha" as the approved commit'))
def take_outputs(stage, repository):
    out = stage.outputs()
    assert (out["repository"], out["approved_sha"], out["cut"]) == (repository, SHA, "true")


@then("the hand-off file holds the cut, readable by this user alone")
def hand_off(stage):
    path = stage.dir / "cut.json"
    assert json.loads(path.read_text())["release_token"] == RELEASE_TOKEN
    assert json.loads(path.read_text())["approver"] == "schryer"
    assert stat.S_IMODE(os.stat(path).st_mode) == 0o600


@then("the release token is masked in the log")
def masked(stage):
    assert f"::add-mask::{RELEASE_TOKEN}" in stage.lines
    assert not any(RELEASE_TOKEN in line for line in stage.lines if not line.startswith("::add-mask::"))


@then("there is no hand-off file")
def no_hand_off(stage):
    assert not (stage.dir / "cut.json").exists()


def _done_body(stage, path):
    posts = [body for method, p, body in stage.engine.asked if method == "POST" and p == path]
    assert len(posts) == 1, stage.engine.asked
    return {f["repository"].split("/")[1]: f for f in posts[0]["packages"]}


@then(parsers.parse('the engine was posted at "{path}" that pubrel is found on "{a}" and pubfleet on "{b}"'))
def done_both(stage, path, a, b):
    found = _done_body(stage, path)
    assert found["pubrel"] == {"repository": "Sustenaut/pubrel", "tag": "v0.10.3", "registry": a, "found": True}
    assert found["pubfleet"] == {"repository": "Sustenaut/pubfleet", "tag": "v0.14.0", "registry": b, "found": True}


@then(parsers.parse('the engine was posted at "{path}" that pubfleet is not found on "{where}"'))
def done_missing(stage, path, where):
    assert _done_body(stage, path)["pubfleet"] == {"repository": "Sustenaut/pubfleet", "tag": "v0.14.0",
                                                   "registry": where, "found": False}


@then(parsers.re(r'the engine was posted at "(?P<path>[^"]+)" that pubrel is found on "(?P<where>[^"]+)"$'))
def done_late(stage, path, where):
    assert _done_body(stage, path)["pubrel"] == {"repository": "Sustenaut/pubrel", "tag": "v0.10.3",
                                                 "registry": where, "found": True}


@then(parsers.parse("the stage waited about {minutes:d} minutes"))
def waited(stage, minutes):
    assert minutes * 60 - 180 <= stage.now <= minutes * 60, stage.now


# --- The plan job's own shell


@pytest.fixture
def planner(tmp_path):
    """A stand-in pubfleet where the step looks for it, keeping what it was asked."""
    program = tmp_path / ".fleet" / "bin" / "pubfleet"
    program.parent.mkdir(parents=True)
    program.write_text('#!/bin/sh\nprintf "%s\\n" "$@" > asked.txt\ncat says.txt >&2\nexit "$(cat ends.txt)"\n')
    program.chmod(program.stat().st_mode | stat.S_IXUSR)
    (tmp_path / "says.txt").write_text("")
    (tmp_path / "ends.txt").write_text("0")
    return tmp_path


@given(parsers.parse('pubfleet says "{said}" and ends with {code:d}'))
def pubfleet_says(planner, said, code):
    (planner / "says.txt").write_text(said + "\n")
    (planner / "ends.txt").write_text(str(code))


@when(parsers.re(r'the plan job\'s step "(?P<name>[^"]+)" runs for the package "(?P<package>[^"]*)"'), target_fixture="ran")
def step_runs(planner, name, package):
    path = Path(__file__).resolve().parents[2] / ".github" / "workflows" / "release-wave.yml"
    steps = yaml.safe_load(path.read_text(encoding="utf-8"))["jobs"]["plan"]["steps"]
    step = next(s for s in steps if s.get("name") == name)
    assert set(step["env"]) == {"REPOS", "PACKAGE", "GH_TOKEN"} and "${{" not in step["run"]
    return subprocess.run(["bash", "-e", "-c", step["run"]], cwd=planner, capture_output=True, text=True, check=False,
                          env={"PATH": os.environ["PATH"], "RUNNER_TEMP": str(planner), "PACKAGE": package,
                               "REPOS": '["example-org/pubdep"]', "GITHUB_STEP_SUMMARY": str(planner / "summary.md")})


@then(parsers.parse("the step ends with {code:d}"))
def step_ends(ran, code):
    assert ran.returncode == code, (ran.stdout, ran.stderr)


@then(parsers.parse('the step prints "{text}"'))
def step_prints(ran, text):
    assert text in ran.stdout.splitlines(), ran.stdout


@then("pubfleet was asked for a wave of all that is due")
def asked_all(planner):
    asked = (planner / "asked.txt").read_text().splitlines()
    assert asked[:2] == ["waves", "next"] and asked[asked.index("--output") + 1] == str(planner / "wave.json")
    assert "--only" not in asked


@then(parsers.parse('pubfleet was asked for a wave with "{option}" "{value}"'))
def asked_only(planner, option, value):
    assert (planner / "asked.txt").read_text().splitlines()[-2:] == [option, value]
