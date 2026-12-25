"""Steps for the release-wave workflow's stages (release_wave.py), run through `pubrules
label-release` as the workflow runs them, against a fake engine and fake lookups."""

from __future__ import annotations

import json
import os
import stat

import pytest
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
        self.asked: list[tuple[str, str, dict | None]] = []
        self.refusal: tuple[int, str] | None = None
        self.silent = False

    def send(self, method, url, headers, data):
        path = url.removeprefix(ENGINE)
        self.asked.append((method, path, json.loads(data) if data else None))
        if self.silent:
            raise ConnectionRefusedError("refused")
        answer = self.routes.get((method, path))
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
                  r"pubrel 0\.10\.3 alone|pubtest 0\.8\.10 alone|theme 0\.1\.1 alone|observability 0\.3\.0 alone|nothing)$"))
def wave_released(stage, wave_id, what):
    rows = {"nothing": [_row("pubrel", "0.10.3", state="dropped", reason="moved")],
            "pubrel 0.10.3 alone": [_row("pubrel", "0.10.3", state="merging", release="r-1")],
            "pubtest 0.8.10 alone": [_row("pubtest", "0.8.10", state="merging", release="r-1")],
            "theme 0.1.1 alone": [_row("theme", "0.1.1", state="merging", release="r-1")],
            "observability 0.3.0 alone": [_row("observability", "0.3.0", state="merging", release="r-1")]}.get(
        what, [_row("pubrel", "0.10.3", state="merging", release="r-1"),
               _row("pubfleet", "0.14.0", state="merging", release="r-2")])
    stage.engine.routes[("GET", f"/waves/{wave_id}")] = {"id": wave_id, "sha256": WAVE_SHA, "state": "approved",
                                                         "packages": rows}
    stage.engine.routes[("POST", f"/waves/{wave_id}/done")] = {"id": wave_id, "sha256": WAVE_SHA, "state": "done"}


@given(parsers.parse('the engine refuses the done post with {status:d} "{reason}"'))
def done_refused(stage, status, reason):
    wave_released(stage, "w-1", "pubrel 0.10.3 alone")
    stage.lookups.update(_out("pubrel", "0.10.3", "crates"))
    stage.engine.routes[("POST", "/waves/w-1/done")] = (status, reason)


def _out(package: str, version: str, registry: str | None, late: bool = False) -> dict[str, list[int]]:
    tag = f"https://api.github.com/repos/Sustenaut/{package}/git/ref/tags/v{version}"
    out = {tag: [404, 200] if late else [200]}
    if registry == "pypi":
        out[f"https://pypi.org/pypi/{package}/{version}/json"] = [200]
    if registry == "crates":
        out[f"https://crates.io/api/v1/crates/{package}/{version}"] = [200]
    return out


@given(parsers.re(r"(?P<package>\w+)'s tag v(?P<version>\S+) is on GitHub"
                  r"(?P<late> from the second look,)? and its version on (?P<registry>crates\.io|PyPI)$"))
def out_on(stage, package, version, late, registry):
    stage.lookups.update(_out(package, version, "pypi" if registry == "PyPI" else "crates", bool(late)))


@given(parsers.re(r"(?P<package>\w+)'s tag v(?P<version>\S+) is on GitHub but its version on no registry$"))
def out_nowhere(stage, package, version):
    stage.lookups.update(_out(package, version, None))


@given(parsers.parse('{package}\'s release.json at v{version} names pyproject.toml, whose project is "{name}"'))
def manifest_name(stage, package, version, name):
    raw = f"https://raw.githubusercontent.com/Sustenaut/{package}/v{version}/"
    stage.files[raw + "release.json"] = json.dumps({"name": package,
                                                    "manifest": {"kind": "pyproject", "path": "pyproject.toml"}})
    stage.files[raw + "pyproject.toml"] = f'[project]\nname = "{name}"\nversion = "{version}"\n'


@given(parsers.parse("{package}'s {file} at v{version} is not readable as such"))
def manifest_unreadable(stage, package, file, version):
    raw = f"https://raw.githubusercontent.com/Sustenaut/{package}/v{version}/"
    stage.files[raw + "release.json"] = "[not json" if file == "release.json" else json.dumps(
        {"name": package, "manifest": {"kind": "pyproject", "path": "pyproject.toml"}})
    stage.files[raw + "pyproject.toml"] = "[project\nname ="


@given(parsers.parse("{package}'s release.json at v{version} installs its wheel from the GitHub release"))
def manifest_asset(stage, package, version):
    raw = f"https://raw.githubusercontent.com/Sustenaut/{package}/v{version}/"
    stage.files[raw + "release.json"] = json.dumps({
        "name": package, "manifest": {"kind": "pyproject", "path": "pyproject.toml"},
        "install": f"pip install https://github.com/Sustenaut/{package}/releases/download/{{tag}}/"
                   f"{package}-{{version}}-py3-none-any.whl"})


@given(parsers.re(r"(?P<package>\w+)'s wheel (?P<asset>is|is not) on the GitHub release$"))
def asset_out(stage, package, asset):
    version = "0.3.0"
    url = (f"https://github.com/Sustenaut/{package}/releases/download/v{version}/"
           f"{package}-{version}-py3-none-any.whl")
    stage.lookups[url] = [200] if asset == "is" else [404]


@given(parsers.parse("{package}'s release.json at v{version} names an npm package.json"))
def manifest_npm(stage, package, version):
    raw = f"https://raw.githubusercontent.com/Sustenaut/{package}/v{version}/"
    stage.files[raw + "release.json"] = json.dumps({"name": package,
                                                    "manifest": {"kind": "npm", "path": "package.json"}})


@given(parsers.parse("{package}'s tag v{version} is on GitHub, and {name} {same} is on PyPI"))
def out_as(stage, package, version, name, same):
    stage.lookups[f"https://api.github.com/repos/Sustenaut/{package}/git/ref/tags/v{version}"] = [200]
    stage.lookups[f"https://pypi.org/pypi/{name}/{same}/json"] = [200]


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


@then(parsers.parse('the engine was posted at "{path}" that pubrel is found on crates and pubfleet on pypi'))
def done_both(stage, path):
    found = _done_body(stage, path)
    assert found["pubrel"] == {"repository": "Sustenaut/pubrel", "tag": "v0.10.3", "registry": "crates", "found": True}
    assert found["pubfleet"] == {"repository": "Sustenaut/pubfleet", "tag": "v0.14.0", "registry": "pypi",
                                 "found": True}


@then(parsers.parse('the engine was posted at "{path}" that pubfleet is not found'))
def done_missing(stage, path):
    assert _done_body(stage, path)["pubfleet"] == {"repository": "Sustenaut/pubfleet", "tag": "v0.14.0",
                                                   "registry": "none", "found": False}


@then(parsers.parse('the engine was posted at "{path}" that pubrel is found on crates'))
def done_late(stage, path):
    assert _done_body(stage, path)["pubrel"]["found"] is True


@then(parsers.parse("the stage waited about {minutes:d} minutes"))
def waited(stage, minutes):
    assert minutes * 60 - 180 <= stage.now <= minutes * 60, stage.now
