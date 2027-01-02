"""Steps for label_release.py and the label-release job ci.py writes: the label stage and
the plan stage are functions of what GitHub and `pubrel ready` said; the ask stage polls a
fake engine on a fake clock."""

from __future__ import annotations

import base64
import json
import os
import re
from pathlib import Path

import label_stages
import pytest
from pytest_bdd import given, parsers, scenarios, then, when

from pubrules import __version__
from pubrules import label_release as lr
from pubrules.ci import BY_TAG, LABEL_RELEASE
from pubrules.refs import PUBRULES_PIN, repin
from pubrules.service_needs import Http

scenarios("label-release.feature")

TOKEN = "oidc-token-for-the-engine"
SHA = "5f3c" * 10
PLAN = "ab" * 32
RELEASE_JSON = {"name": "pubrel", "package": "pkg.pubrel"}


def _config(repo: Path) -> dict:
    return json.loads((repo / "pubrules.json").read_text())


@given(parsers.parse("pubrules.json's ci block releases with {block}"))
def releases_with(repo, block):
    config = _config(repo)
    # A pubrel version given, so sync reads no release from GitHub.
    config.setdefault("ci", {})["release"] = {"pubrel": "0.9.6", **json.loads(block)}
    (repo / "pubrules.json").write_text(json.dumps(config, indent=2) + "\n")


@then("ci.yml calls pubrules' release workflow at this pubrules' tag, not a commit")
def tag_pinned(repo):
    text = (repo / ".github" / "workflows" / "ci.yml").read_text()
    pins = [m for m in PUBRULES_PIN.finditer(text) if m["name"] == LABEL_RELEASE]
    assert len(pins) == 1, text
    assert pins[0]["commit"] is None and pins[0]["version"] == __version__, pins[0][0]


@when(parsers.parse("a workflow pinning pubrules' {workflow} at {pin} and job-osv at a commit is repinned "
                    "as a bump does"), target_fixture="repinned")
def repinned(workflow, pin):
    at = "v0.1.0" if pin == "a tag" else f"{'1' * 40} # v0.1.0"
    text = (f"uses: Sustenaut/pubrules/.github/workflows/{workflow}@{at}\n"
            f"uses: Sustenaut/pubrules/.github/workflows/job-osv.yml@{'1' * 40} # v0.1.0\n")
    return repin(PUBRULES_PIN, text, "Sustenaut", "0.2.0", "2" * 40, by_tag=lambda m: m["name"] in BY_TAG)


@then(parsers.parse("{workflow} moves to the new release's tag, and job-osv to the release's commit"))
def kept_tag(repinned, workflow):
    assert f"{workflow}@v0.2.0\n" in repinned, repinned
    assert f"job-osv.yml@{'2' * 40} # v0.2.0" in repinned, repinned


# --- label ----------------------------------------------------------------------------


def _pull(number: int, labels: str, merge_sha: str = "") -> dict:
    return {"number": number, "merged_at": "2026-12-18T12:00:00Z", "merge_commit_sha": merge_sha or "0" * 40,
            "labels": [{"name": n.strip()} for n in labels.split(",") if n.strip()]}


def _staged(pubtest_ctx, found):
    code, outputs, comment = found
    pubtest_ctx.attempt(lambda: {"code": code, "outputs": outputs, "comment": comment})


@when(parsers.parse('the label stage reads a merged pull request {number:d} labelled "{labels}"'))
def label_one(pubtest_ctx, number, labels):
    _staged(pubtest_ctx, lr.label([_pull(number, labels)], SHA, RELEASE_JSON))


@when(parsers.parse('the label stage reads merged pull requests {a:d} labelled "{la}" and {b:d} labelled "{lb}", '
                    'merged as the commit'))
def label_two(pubtest_ctx, a, la, b, lb):
    _staged(pubtest_ctx, lr.label([_pull(a, la), _pull(b, lb, SHA)], SHA, RELEASE_JSON))


@when("the label stage reads no pull requests")
def label_none(pubtest_ctx):
    _staged(pubtest_ctx, lr.label([], SHA, RELEASE_JSON))


# --- plan -----------------------------------------------------------------------------


@pytest.fixture
def staged():
    return {}


def _report(name: str, old: str, new: str) -> dict:
    return {"ready": True, "commit": SHA, "plan_sha256": PLAN, "results": [], "failures": [],
            "packages": [{"name": name, "package": f"pkg.{name}", "from": old, "to": new, "tag": f"v{new}",
                          "summary": "", "rows": [{"category": "fixed", "change": "a fix"}], "checks": []}]}


@when(parsers.parse("the plan stage reads a ready report for {name} {old} -> {new}"))
def plan_ready(staged, name, old, new):
    staged["found"] = lr.plan(_report(name, old, new), "pubrel", "Sustenaut", "pubrel 0.9.6")


@when(parsers.parse('the plan stage reads a report not ready because "{reason}" failed, saying "{detail}"'))
def plan_not_ready(staged, reason, detail):
    report = {"ready": False, "commit": SHA, "packages": None, "plan_sha256": None, "results": [],
              "failures": [{"reason": reason, "detail": detail}]}
    staged["found"] = lr.plan(report, "pubrel", "Sustenaut")


@when("the plan stage reads a ready report with no plan SHA-256")
def plan_no_sha(staged):
    report = _report("pubrel", "0.9.6", "0.9.7")
    report["plan_sha256"] = None
    staged["found"] = lr.plan(report, "pubrel", "Sustenaut")


@when("the plan stage reads no report")
def plan_nothing(staged):
    staged["found"] = lr.plan(None, "pubrel", "Sustenaut")


@then("the plan stage succeeds with the plan's SHA-256")
def plan_succeeds(staged):
    code, outputs, _ = staged["found"]
    assert (code, outputs) == (0, {"plan_sha256": PLAN}), staged["found"]


@then("the plan stage fails with no plan")
def plan_fails(staged):
    code, outputs, _ = staged["found"]
    assert (code, outputs) == (1, {}), staged["found"]


def _comment(staged, poll) -> str:
    return staged["found"][2] if "found" in staged else poll.comment


@then(parsers.parse('the comment includes "{text}"'))
def comment_includes(staged, poll, text):
    assert text in _comment(staged, poll), _comment(staged, poll)


@then(parsers.parse('the comment does not include "{text}"'))
def comment_lacks(staged, poll, text):
    assert text not in _comment(staged, poll), _comment(staged, poll)


# --- ask ------------------------------------------------------------------------------


class Engine:
    """The engine's answers, in turn; the last is given again once they run out."""

    def __init__(self) -> None:
        self.answers: list = []
        self.asked: list[tuple[str, str, dict, bytes | None]] = []
        self.refusal: tuple[int, str] | None = None
        self.raw: bytes | None = None
        self.reason = "not-your-release"

    def send(self, method, url, headers, data):
        self.asked.append((method, url, headers, data))
        if self.raw is not None:
            return 200, self.raw
        if method == "POST" and self.refusal:
            return self.refusal[0], json.dumps({"refused": self.refusal[1]}).encode()
        answer = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        if answer == "no answer":
            raise ConnectionRefusedError("refused")
        if answer == "garbage":
            return 200, b"<html>"
        if isinstance(answer, int):
            return answer, json.dumps({"refused": self.reason} if self.reason else {}).encode()
        return (201 if method == "POST" else 200), json.dumps(answer).encode()


class Run:
    def __init__(self) -> None:
        self.engine = Engine()
        self.now = 0.0
        self.lines: list[str] = []
        self.code: int | None = None
        self.comment = ""

    def http(self) -> Http:
        def sleep(seconds):
            self.now += seconds
        return Http(send=self.engine.send, token=lambda audience: TOKEN, sleep=sleep,
                    clock=lambda: self.now, out=self.lines.append)


@pytest.fixture
def poll():
    return Run()


def _release(state: str, reason: str = "") -> dict:
    return {"id": "20261218T130000Z-ab12", "state": state, "repository": "Sustenaut/pubrel", "package": "pubrel",
            "plan_sha256": PLAN, "approved_sha": SHA, "approver": "schryer",
            "key": "release-pubrel-schryer",
            **({"reason": reason} if reason else {}),
            **({"pr": 160} if state in ("merging", "released") else {}),
            **({"note": "this engine verifies releases and cuts none yet"} if state == "verified" else {})}


CUT = {"release_token": "release-token-0123", "corpus_token": "ghs_corpus_0123", "corpus_commit": "c" * 40,
       "approved_sha": SHA}


def _answer(text: str):
    text = text.strip()
    if text.endswith(" handing the cut"):
        return {**_release(text.removesuffix(" handing the cut").strip('"')), "cut": CUT}
    if text in ("no answer", "garbage"):
        return text
    if text.isdigit():
        return int(text)
    if " saying " in text:
        state, why = text.split(" saying ")
        return _release(state.strip('"'), why.strip('"'))
    return _release(text.strip('"'))


@given(parsers.re(r"the engine answers the release with (?P<answers>.+?)(?P<every> every time)?$"))
def engine_answers(poll, answers, every):
    poll.engine.answers = [_answer(a) for a in answers.split(", then ")]


@given(parsers.parse('the engine refuses the release with {status:d} "{reason}"'))
def engine_refuses(poll, status, reason):
    poll.engine.refusal = (status, reason)


@when(parsers.re(r"the run asks the engine to cut pubrel(?:, waiting (?P<minutes>\d+) minutes?)?$"))
def run_asks(poll, minutes):
    poll.code, poll.comment = lr.ask(poll.http(), "https://convergence.example", "pubrel", PLAN,
                                     float(minutes or 60))


@then(parsers.parse("the run ends with {code:d}"))
def run_ends(poll, code):
    assert poll.code == code, (poll.code, poll.comment, poll.lines)


@then(parsers.parse('the engine was asked to cut "{package}" with the plan\'s SHA-256, with the run\'s token'))
def asked_to_cut(poll, package):
    method, url, _headers, data = poll.engine.asked[0]
    assert (method, url) == ("POST", "https://convergence.example/releases"), poll.engine.asked[0]
    assert json.loads(data) == {"package": package, "plan_sha256": PLAN}
    assert all(h["Authorization"] == f"Bearer {TOKEN}" for _, _, h, _ in poll.engine.asked)
    assert all(u == "https://convergence.example/releases/20261218T130000Z-ab12"
               for m, u, _, _ in poll.engine.asked[1:]), poll.engine.asked


@then(parsers.re(r"the run printed (?P<said>.+)"))
def run_printed(poll, said):
    wanted = [f"label-release: {s}" for s in re.findall(r'"([^"]+)"', said)]
    printed = [line for line in poll.lines if line in wanted]
    assert printed == wanted, poll.lines


# --- the command ----------------------------------------------------------------------


@pytest.fixture
def step(tmp_path, monkeypatch):
    """A workflow step's directory and files: the checkout (the working directory), the
    step's output, summary and comment files, and what the command printed."""
    monkeypatch.chdir(tmp_path)
    (tmp_path / "release.json").write_text(json.dumps(RELEASE_JSON))
    return {"dir": tmp_path, "printed": [], "code": None,
            "env": {"GITHUB_OUTPUT": str(tmp_path / "output"), "GITHUB_STEP_SUMMARY": str(tmp_path / "summary"),
                    "GITHUB_SHA": SHA, "GITHUB_REPOSITORY_OWNER": "Sustenaut"}}


@given(parsers.parse('GitHub lists a merged pull request {number:d} labelled "{labels}" in a file'))
def pulls_file(step, number, labels):
    (step["dir"] / "input.json").write_text(json.dumps([_pull(number, labels, SHA)]))


@given("there is no release.json")
def no_release_json(step):
    (step["dir"] / "release.json").unlink()


@given(parsers.parse("pubrel ready's report for {name} {old} -> {new} in a file"))
def ready_file(step, name, old, new):
    (step["dir"] / "input.json").write_text(json.dumps(_report(name, old, new)))


@when(parsers.parse('the workflow runs pubrules "label-release" "{stage}" with that file'))
def runs_with_file(step, capsys, stage):
    from pubrules.cli import main as cli
    flag = {"label": "--pulls", "plan": "--ready"}[stage]
    argv = ["label-release", stage, flag, "input.json", "--comment", "comment.md"]
    if stage == "plan":
        argv += ["--package", "pubrel", "--pubrel", "pubrel 0.9.6"]
    old = dict(os.environ)
    os.environ.update(step["env"])
    try:
        step["code"] = cli(argv)  # through pubrules' own command line, as the workflow runs it
    finally:
        os.environ.clear()
        os.environ.update(old)
    step["printed"] = capsys.readouterr().out.splitlines()


@when(parsers.parse('the workflow runs pubrules "label-release" "label" with the file "{path}"'))
def runs_with_outside(step, path):
    try:
        label_stages.run(["label", "--pulls", path], env=step["env"])
    except SystemExit as stop:
        step["stopped"] = str(stop.code)


@when('the workflow runs pubrules "label-release" "ask" for pubrel')
def runs_ask(step, poll, capsys):
    step["code"] = label_stages.run(["ask", "--package", "pubrel", "--plan", PLAN, "--engine", "https://convergence.example",
                            "--comment", "comment.md"], env=step["env"], http=poll.http())
    step["printed"] = capsys.readouterr().out.splitlines()


@when('the workflow runs pubrules "label-release" "ask" for pubrel, with a hand-off file')
def runs_ask_hand_off(step, poll, capsys):
    step["code"] = label_stages.run(["ask", "--package", "pubrel", "--plan", PLAN, "--engine", "https://convergence.example",
                            "--hand-off", "cut.json", "--comment", "comment.md"], env=step["env"], http=poll.http())
    step["printed"] = capsys.readouterr().out.splitlines() + poll.lines


@then(parsers.parse('the hand-off file holds the cut and the approver "{login}", readable by its owner alone'))
def hand_off_file(step, login):
    path = step["dir"] / "cut.json"
    assert json.loads(path.read_text()) == {**CUT, "approver": login}
    assert path.stat().st_mode & 0o777 == 0o600


@then("the tokens were masked, and printed nowhere else")
def masked(step):
    for token in (CUT["release_token"], CUT["corpus_token"]):
        assert [line for line in step["printed"] if token in line] == [f"::add-mask::{token}"], step["printed"]


@then("there is no comment file")
def no_comment(step):
    assert not (step["dir"] / "comment.md").exists()


@given("the run holds its cut, pubrel ready's plan and a bundle")
def holds_cut(step, poll):
    (step["dir"] / "cut.json").write_text(json.dumps({**CUT, "approver": "schryer"}))
    (step["dir"] / "ready.json").write_text(json.dumps(_report("pubrel", "0.9.6", "0.9.7")))
    (step["dir"] / "cut.bundle").write_bytes(b"# v2 git bundle\n")
    poll.engine.answers = [{"state": "merging", "pr": 160}]


@given(parsers.parse("the engine takes the cut, opening pull request {number:d}"))
def takes_cut(poll, number):
    poll.engine.answers = [{"state": "merging", "pr": number}]


@given(parsers.parse("the engine takes the cut, answering {answer}"))
def takes_cut_oddly(poll, answer):
    poll.engine.raw = {"nothing": b"", "not JSON": b"<html>", "a list": b"[]"}[answer]


@given(parsers.parse('the engine refuses the cut with {status:d} "{reason}"'))
def refuses_cut(poll, status, reason):
    poll.engine.answers = [status]
    poll.engine.reason = reason


@given("the engine refuses the cut with 409 and no reason")
def refuses_cut_silently(poll):
    poll.engine.answers = [409]
    poll.engine.reason = ""


@then(parsers.parse('the comment file says "{text}"'))
def comment_says(step, text):
    assert text in (step["dir"] / "comment.md").read_text().splitlines()


@given("the engine does not answer the cut")
def no_answer_cut(poll):
    poll.engine.answers = ["no answer"]


@given("the run has no bundle")
def no_bundle(step):
    (step["dir"] / "cut.bundle").unlink()


@when('the workflow runs pubrules "label-release" "bundle" for pubrel')
def runs_bundle(step, poll, capsys):
    step["code"] = label_stages.run(["bundle", "--package", "pubrel", "--release", "20261218T130000Z-ab12",
                            "--engine", "https://convergence.example/", "--cut", "cut.json", "--ready", "ready.json",
                            "--bundle", "cut.bundle", "--comment", "comment.md"], env=step["env"], http=poll.http())
    step["printed"] = capsys.readouterr().out.splitlines() + poll.lines


@then(parsers.parse('the engine was handed the plan and the bundle at "{path}", with the release\'s token'))
def handed(poll, path):
    ((method, url, headers, data),) = poll.engine.asked
    assert (method, url) == ("POST", f"https://convergence.example{path}")
    assert headers["Authorization"] == f"Bearer {CUT['release_token']}"
    body = json.loads(data)
    assert body == {"plan": _report("pubrel", "0.9.6", "0.9.7")["packages"],
                    "bundle": base64.b64encode(b"# v2 git bundle\n").decode()}


@then(parsers.parse("the command ends with {code:d}"))
def command_ends(step, code):
    assert step["code"] == code, (step["code"], step["printed"])


@then(parsers.parse('the step outputs are "{outputs}"'))
def step_outputs(step, outputs):
    written = (step["dir"] / "output").read_text().splitlines()
    assert written == [o.strip() for o in outputs.split(", ")], written


@then(parsers.parse('the comment file and the summary both start "{text}"'))
def comment_and_summary(step, text):
    assert (step["dir"] / "comment.md").read_text().startswith(text)
    assert (step["dir"] / "summary").read_text().startswith(text)


@then(parsers.parse('it printed "{line}"'))
def it_printed(step, line):
    assert line in step["printed"], step["printed"]


@then(parsers.parse('it stops, naming "{what}"'))
def it_stops(step, what):
    assert what in step.get("stopped", ""), step
