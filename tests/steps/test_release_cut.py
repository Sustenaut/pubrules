"""Steps for release_cut.py (`pubrules label-release cut`): the commands run on a fake
runner, which answers as git, make and pubrel would, and the engine is a fake too."""

from __future__ import annotations

import base64
import json
import subprocess

import pytest
from pytest_bdd import given, parsers, scenarios, then, when

from pubrules import label_release as lr
from pubrules.service_needs import Http

scenarios("release-cut.feature")

CUT = {"release_token": "release-token-sekrit", "corpus_token": "corpus-token-sekrit", "corpus_commit": "c0" * 20,
       "approved_sha": "5f3c" * 10}
PLAN = "ab" * 32
SHA = "5f3c" * 10
RELEASE = "20261222T110000Z-ab12"
PARENT = "9e" * 20


class Runner:
    """Runs nothing: records each command and answers as the tool would."""

    def __init__(self) -> None:
        self.ran: list[tuple[list[str], dict[str, str]]] = []
        self.failing = ""
        self.authors = {"pubrel": "pub:sha2-384:schryer-pubrel", "pubsign": "pub:sha2-384:schryer-pubrel"}
        self.branches = "release/v0.9.7\n"

    def __call__(self, command, *, cwd, env=None, stdout=None):
        command = list(command)
        self.ran.append((command, dict(env or {})))
        words = " ".join(c for c in command if not c.startswith("http."))
        code = 1 if self.failing and (words.startswith(self.failing)
                                      or (self.failing == "git clone" and "clone" in command)) else 0
        out = ""
        if command[:2] == ["pubrel", "signer"]:
            out = self.authors[command[3]] + "\n"
        elif command[:2] == ["git", "for-each-ref"]:
            out = self.branches
        elif command[:2] == ["git", "rev-parse"]:
            out = PARENT + "\n"
        elif command[:2] == ["pubrel", "ready"] and stdout is not None and stdout is not subprocess.PIPE:
            stdout.write(json.dumps({"ready": True, "packages": []}))
        return subprocess.CompletedProcess(command, code, stdout=out if stdout is subprocess.PIPE else None)


@pytest.fixture
def run_(tmp_path, monkeypatch):
    checkout = tmp_path / "pubrel"
    checkout.mkdir()
    monkeypatch.chdir(checkout)
    (checkout / "release.json").write_text(json.dumps({"name": "pubrel", "corpus": "corpus"}))
    (tmp_path / "temp").mkdir()
    return {"dir": checkout, "temp": tmp_path / "temp", "runner": Runner(), "asked": [], "printed": [],
            "key": (200, json.dumps({"key_ref": "projects/p/keys/schryer-pubrel/1"}).encode()),
            "env": {"RUNNER_TEMP": str(tmp_path / "temp"), "PATH": "/usr/bin",
                    "GITHUB_OUTPUT": str(tmp_path / "output"), "GITHUB_STEP_SUMMARY": str(tmp_path / "summary")}}


def _hand_off(run_, cut: dict | None) -> None:
    if cut is not None:
        (run_["temp"] / "cut.json").write_text(json.dumps(cut))


@given(parsers.parse('the run holds a hand-off from the engine for the approver "{login}"'))
def holds(run_, login):
    _hand_off(run_, {**CUT, "approver": login})


@given(parsers.parse('the run holds a hand-off from the engine for the approver "{login}", naming the corpus "{corpus}"'))
def holds_corpus(run_, login, corpus):
    _hand_off(run_, {**CUT, "approver": login, "corpus_repository": corpus})


@given(parsers.re(r"the run holds (?P<what>no hand-off|a hand-off without .+)$"))
def holds_odd(run_, what):
    _hand_off(run_, {"no hand-off": None,
                     "a hand-off without the corpus token": {**CUT, "corpus_token": "", "approver": "schryer"},
                     "a hand-off without an approver": dict(CUT)}[what])


@given(parsers.parse("pubrel signer names another key for {package}"))
def other_key(run_, package):
    run_["runner"].authors[package] = "pub:sha2-384:someone-else"


@given(parsers.re(r"(?P<command>git clone|make|pubrel prepare|git bundle) fails$"))
def fails(run_, command):
    run_["runner"].failing = command


@given("pubrel prepare makes no release branch")
def no_branch(run_):
    run_["runner"].branches = ""


@given(parsers.parse("the engine answers the key with {answer}"))
def key_answer(run_, answer):
    run_["key"] = {"403": (403, b'{"refused": "not-cutting"}'), "not JSON": (200, b"<html>"),
                   "no key_ref": (200, b"{}")}[answer]


def _cut(run_, capsys, packages):
    def send(method, url, headers, data):
        run_["asked"].append((method, url, headers))
        return run_["key"]
    http = Http(send=send, token=lambda _audience: "", out=run_["printed"].append)
    named = [arg for p in packages for arg in ("--package", p)]
    t = run_["temp"]
    run_["code"] = lr.main(["cut", *named, "--plan", PLAN, "--release", RELEASE, "--engine", "https://convergence.example/",
                            "--cut", str(t / "cut.json"), "--approval", "https://github.com/Sustenaut/pubrel/actions/runs/7",
                            "--approved-sha", SHA, "--ready", str(t / "ready.json"), "--bundle", str(t / "cut.bundle"),
                            "--comment", str(t / "comment.md")], env=run_["env"], http=http, run=run_["runner"])
    run_["printed"] += capsys.readouterr().out.splitlines()


@when("the run cuts pubrel on this runner")
def cuts(run_, capsys):
    _cut(run_, capsys, ["pubrel"])


@when("the run cuts pubrel and pubsign on this runner")
def cuts_two(run_, capsys):
    _cut(run_, capsys, ["pubrel", "pubsign"])


@then(parsers.parse("it ends with {code:d}"))
def ends(run_, code):
    assert run_["code"] == code, run_["printed"]


def _said(command: list[str], run_) -> str:
    """A command as the table says it."""
    if "clone" in command:
        name = command[-2].removeprefix("https://github.com/").removesuffix(".git")
        assert command[-1] == str(run_["dir"].parent / name.split("/")[1])
        return f"git clone the base corpus {name} beside the checkout"
    if command[:2] == ["git", "-C"] and "checkout" in command:
        assert command[-1] == CUT["corpus_commit"]
        return "git checkout the corpus commit"
    if command[:3] == ["git", "bundle", "create"]:
        assert command[3:] == [str(run_["temp"] / "cut.bundle"), "release/v0.9.7", f"^{PARENT}"]
        return "git bundle create the bundle of release/v0.9.7 less its parent"
    if command[:2] == ["git", "for-each-ref"]:
        return "git for-each-ref"
    if command[:3] == ["pubrel", "prepare", "--no-pr"]:
        return " ".join(command[:5])
    return " ".join(command)


@then("the commands ran in this order:")
def in_order(run_, datatable):
    assert [_said(c, run_) for c, _env in run_["runner"].ran] == [row[0] for row in datatable[1:]]


@then("the corpus was cloned with the corpus token, as a header and not in the address")
def cloned_with_token(run_):
    (clone, _env), *_ = run_["runner"].ran
    header = base64.b64encode(f"x-access-token:{CUT['corpus_token']}".encode()).decode()
    assert clone[1:3] == ["-c", f"http.https://github.com/.extraheader=Authorization: Basic {header}"]
    assert all(CUT["corpus_token"] not in part for part in clone)


def _prepares(run_):
    return [(c, env) for c, env in run_["runner"].ran if c[:2] == ["pubrel", "prepare"]]


@then("pubrel prepare signed through the engine with the release's token, for the approved plan and commit")
def prepared(run_):
    ((command, env),) = _prepares(run_)
    assert command == ["pubrel", "prepare", "--no-pr", "--package", "pubrel", "--approved-by", "schryer",
                       "--approval", "https://github.com/Sustenaut/pubrel/actions/runs/7", "--approved-plan", PLAN,
                       "--approved-sha", SHA]
    signer = run_["temp"] / "bin" / "release-sign"
    assert env["PUB_SIGNER"] == str(signer) and signer.stat().st_mode & 0o111
    assert "/releases/$RELEASE/sign" in signer.read_text()
    assert (env["RELEASE_TOKEN"], env["ENGINE"], env["RELEASE"]) == (CUT["release_token"], "https://convergence.example",
                                                                       RELEASE)
    # The token reaches pubrel prepare alone, not make venv or the repository's other commands.
    assert all("RELEASE_TOKEN" not in env for c, env in run_["runner"].ran if c[:2] != ["pubrel", "prepare"])
    ((method, url, headers),) = run_["asked"]
    assert (method, url) == ("GET", f"https://convergence.example/releases/{RELEASE}/key")
    assert headers["Authorization"] == f"Bearer {CUT['release_token']}"


@then("the corpus signs as the approver's key, at the key reference the engine named")
def corpus_config(run_):
    lines = (run_["dir"] / "corpus" / ".publet" / "config").read_text().splitlines()
    assert lines == ["author=pub:sha2-384:schryer-pubrel", "key-ref=projects/p/keys/schryer-pubrel/1"]


@then("nothing printed holds a token")
def no_token(run_):
    assert not any(t in line for line in run_["printed"] for t in (CUT["release_token"], CUT["corpus_token"]))


@then(parsers.parse('pubrel prepare ran once, for "{a}" and "{b}"'))
def prepared_once(run_, a, b):
    ((command, _env),) = _prepares(run_)
    assert command[3:7] == ["--package", a, "--package", b]


@then("pubrel prepare did not run")
def no_prepare(run_):
    assert not _prepares(run_)


@then(parsers.parse("the cut ran nothing after {failing}"))
def stopped_at(run_, failing):
    last, _env = run_["runner"].ran[-1]
    assert (" ".join(last).startswith(failing) or (failing == "git clone" and "clone" in last)), last


@then("no command ran")
def none_ran(run_):
    assert not run_["runner"].ran


@then(parsers.parse('the comment file says "{text}"'))
def comment_says(run_, text):
    assert text in (run_["temp"] / "comment.md").read_text().splitlines()
