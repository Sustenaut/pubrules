"""Steps for the whole-wave workflow's stages (whole_wave.py), run through `pubrules label-release` as
the workflow runs them, against a fake engine, and for how its two files hang together."""

from __future__ import annotations

import json
import os
import stat
import subprocess
from pathlib import Path

import pytest
import yaml
from pytest_bdd import given, parsers, scenarios, then, when
from test_release_wave import ENGINE, PLAN, SHA, Stage

from pubrules import label_release as lr

scenarios("whole-wave.feature")

# The engine's own SHA-256 of this list (its whole_waves.list_sha256), so both make it the same way.
LIST_SHA = "989c3d500eb9b7866f5a4ab91101cba9d7bb800e24b62fe6320326063be53044"
WHOLE = "/whole-waves/w-1"
WORKFLOWS = Path(__file__).resolve().parents[2] / ".github" / "workflows"


def _listed(package: str, size: str, version: str, tier: int) -> dict:
    return {"repository": f"Sustenaut/{package}", "package": package, "sha": SHA, "size": size, "version": version,
            "tier": tier, "outcome": "waiting", "why": ""}


class Run(Stage):
    def __init__(self, tmp_path) -> None:
        super().__init__(tmp_path)
        self.answer = {"id": "w-1", "sha256": LIST_SHA, "state": "approved", "run": "", "approver": "", "next": True,
                       "tier": 1, "why": "", "opened": None,
                       "packages": [_listed("pubrel", "breaking", "0.10.2", 1), _listed("pubfleet", "fix", "0.13.0", 2)]}
        self.engine.routes[("GET", WHOLE)] = self.answer
        self.engine.routes[("POST", f"{WHOLE}/tiers")] = self.answer
        self.first: list[int | str] = []
        self.wave, self.sha = "w-1", LIST_SHA
        self.updates = 0  # how many questions an update is under way for
        self.found: object = {"packages": [], "out": [], "held": []}
        real = self.engine.send

        def send(method, url, headers, data):
            self.answer["updating"] = self.updates > 0
            self.updates -= self.updates > 0
            answer = real(method, url, headers, data)
            if self.first and self.first[0] > 0:
                self.first[0] -= 1
                return self.first[1], json.dumps({"refused": self.first[2]}).encode()
            return answer
        self.engine.send = send

    def run(self, *argv: str) -> None:
        env = {"GITHUB_OUTPUT": str(self.dir / "output"), "GITHUB_STEP_SUMMARY": str(self.dir / "summary")}
        self.code = lr.main([*argv, "--wave", self.wave, "--minutes", "5", "--engine", ENGINE], env=env, http=self.http())

    def row(self, package: str) -> dict:
        return next(r for r in self.answer["packages"] if r["package"] == package)


@pytest.fixture
def stage(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    return Run(tmp_path)


# --- the engine ----------------------------------------------------------------------------------


@given('the engine\'s whole wave "w-1" lists pubrel, a breaking change, and pubfleet, a fix')
def listed(stage):
    assert len(stage.answer["packages"]) == 2


@given("the engine lists another commit of pubrel")
def another_commit(stage):
    stage.row("pubrel")["sha"] = "0" * 40


@given("the engine lists nothing")
def lists_nothing(stage):
    stage.answer["packages"] = []


@given(parsers.parse('the engine refuses with {status:d} "{reason}"'))
def refuses(stage, status, reason):
    stage.first = [1000, status, reason]


@given(parsers.parse('the engine refuses the first {times:d} questions with {status:d} "{reason}"'))
def refuses_first(stage, times, status, reason):
    stage.first = [times, status, reason]


PROCESS = {"name": "version updates", "does": "moves pins", "workflow": "o/r/.github/workflows/w.yml",
           "calls": "o/s/.github/workflows/w.yml", "app": "sustenaut-nightly", "locks": ["**/*.lock"]}
# The engine's own SHA-256 of the list and this process (its whole_waves.list_sha256).
BOTH_SHA = "a60130787d956dc90fd04b31e734de5427211e0b44cddc848b9c6a828b7ceaf8"


@given("the wave takes version updates too")
def takes_updates(stage):
    stage.answer["processes"], stage.sha = [dict(PROCESS)], BOTH_SHA


@given("the wave takes version updates too, but they may touch one file more")
def touches_more(stage):
    takes_updates(stage)
    stage.answer["processes"][0]["locks"] = ["**/*.lock", "src/**/*.py"]


@given("the wave takes version updates too, but nobody says which App merges")
def no_app(stage):
    takes_updates(stage)
    del stage.answer["processes"][0]["app"]


@given("the wave takes version updates too, but nobody says what it calls")
def no_calls(stage):
    takes_updates(stage)
    del stage.answer["processes"][0]["calls"]


@given("the wave takes version updates too, but it says more than is shown")
def says_more(stage):
    takes_updates(stage)
    stage.answer["processes"][0]["also"] = "anything"


@given(parsers.parse("an update of pubfleet is under way for {times:d} questions, and moves it"))
def under_way(stage, times):
    stage.updates = times
    stage.row("pubfleet")["now"] = "7" * 40


@then("the packages it outputs have pubfleet at the commit the update made")
def at_update(stage):
    found = {p["package"]: p["sha"] for p in json.loads(stage.outputs()["packages"])}
    assert found == {"pubrel": SHA, "pubfleet": "7" * 40}


@then("the tier waited between 90 and 95 minutes")
def waited(stage):
    assert 90 * 60 < stage.now <= 95 * 60


@given("the engine does not answer")
def silent(stage):
    stage.engine.silent = True


@given(parsers.parse('the engine takes the approval as "{state}" by "{who}"'))
def takes(stage, state, who):
    stage.engine.routes[("POST", f"{WHOLE}/approve")] = {**stage.answer, "state": state, "approver": who}


@given(parsers.parse('the engine takes the approval as "{state}" because "{why}"'))
def takes_not(stage, state, why):
    stage.engine.routes[("POST", f"{WHOLE}/approve")] = {**stage.answer, "state": state, "why": why}


@given(parsers.re(r'(?P<package>pubrel|pubfleet) is "(?P<outcome>\w+)"$'))
def became(stage, package, outcome):
    stage.row(package)["outcome"] = outcome
    stage.answer["tier"] = 2


@given(parsers.parse('the wave is over because "{why}"'))
def over(stage, why):
    stage.answer.update(next=False, why=why)


@given("pubfleet found pubrel 0.11.0 to release, while pubfleet waits")
def found_pubrel(stage):
    stage.found = {"packages": [{"repository": "Sustenaut/pubrel", "package": "pubrel", "version": "0.11.0", "sha": SHA,
                                 "plan_sha256": PLAN}],
                   "out": [], "held": [{"repository": "Sustenaut/pubfleet", "package": "pubfleet", "why": "needs pubrel"}]}


@given(parsers.parse('the run was started for the wave "{wave}"'))
def started_for(stage, wave):
    stage.wave = wave


@given("the engine doesn't say which tier is next")
def no_number(stage):
    del stage.answer["tier"]


@given("pubfleet found pubfleet to wait for 5000 letters of reasons")
def long_reason(stage):
    stage.found["held"] = [{"repository": "Sustenaut/pubfleet", "package": "pubfleet", "why": "x" * 5000}]


@then(parsers.parse("the engine was posted a reason of {count:d} letters"))
def short_reason(stage, count):
    assert len(stage.engine.asked[-1][2]["held"][0]["why"]) == count


@given("pubfleet found nothing to release")
def found_nothing(stage):
    assert stage.found == {"packages": [], "out": [], "held": []}


@given("pubfleet wrote no tier")
def wrote_none(stage):
    stage.found = {"packages": []}


@given(parsers.parse('the engine opens it as "{tier}", releasing pubrel'))
def opens(stage, tier):
    row = {**stage.found["packages"][0], "state": "verifying", "release": "r-1"}
    stage.engine.routes[("POST", f"{WHOLE}/tiers")] = {**stage.answer, "opened": {"id": tier, "packages": [row]}}


@given(parsers.parse('the engine opens nothing, and the wave is "{state}"'))
def opens_nothing(stage, state):
    stage.engine.routes[("POST", f"{WHOLE}/tiers")] = {**stage.answer, "state": state, "next": False}


@given("the engine opens a tier with no id")
def opens_no_id(stage):
    stage.engine.routes[("POST", f"{WHOLE}/tiers")] = {**stage.answer, "opened": {"packages": []}}


@given(parsers.parse('the engine refuses the tier with {status:d} "{reason}"'))
def refuses_tier(stage, status, reason):
    stage.engine.routes[("POST", f"{WHOLE}/tiers")] = (status, reason)


# --- the stages ----------------------------------------------------------------------------------


@when("the run shows the list")
def shows(stage):
    stage.run("whole-list", "--sha256", stage.sha)


@when("the run posts the approval")
def posts_approval(stage):
    stage.run("whole-approve", "--sha256", LIST_SHA)


@when("a tier begins")
def begins(stage):
    stage.run("tier-look")


@when("the tier is posted")
def posted(stage):
    (stage.dir / "tier.json").write_text(json.dumps(stage.found))
    stage.run("tier-plan", "--tier", "1", "--found", "tier.json")


@then(parsers.parse("the stage ends with {code:d}"))
def ends(stage, code):
    assert stage.code == code, (stage.summary(), stage.lines)


@then(parsers.parse('the summary includes "{text}"'))
def summary_has(stage, text):
    assert text in stage.summary(), stage.summary()


@then(parsers.parse('the summary does not include "{text}"'))
def summary_lacks(stage, text):
    assert text not in stage.summary()


@then(parsers.parse("the engine was asked {times:d} times"))
def asked_times(stage, times):
    assert len(stage.engine.asked) == times, stage.engine.asked


@then(parsers.re(r'the engine was last asked "(?P<method>\w+)" "(?P<path>[^"]+)" with (?P<what>.+)$'))
def last_asked(stage, method, path, what):
    body = {"the list's SHA-256": {"sha256": LIST_SHA},
            "an empty tier 2": {"tier": 2, "packages": [], "out": [], "held": []},
            "what pubfleet found, as tier 1": {"tier": 1, **stage.found}}[what]
    assert stage.engine.asked[-1] == (method, path, body)


@then(parsers.re(r'the step outputs "(?P<one>\w+)" as "(?P<value>[^"]*)"(?: and "(?P<two>\w+)" as "(?P<other>[^"]*)")?$'))
def outputs(stage, one, value, two, other):
    assert stage.outputs()[one] == value
    assert two is None or stage.outputs()[two] == other


@then(parsers.parse("the step outputs \"repos\" as '{value}'"))
def outputs_repos(stage, value):
    assert stage.outputs()["repos"] == value


@then(parsers.parse('the step outputs no "{name}"'))
def outputs_none(stage, name):
    assert name not in stage.outputs()


@then(parsers.parse('the packages it outputs are pubrel "{one}" and pubfleet "{two}"'))
def outputs_packages(stage, one, two):
    assert json.loads(stage.outputs()["packages"]) == [
        {"repository": f"Sustenaut/{p}", "package": p, "sha": SHA, "outcome": o} for p, o in (("pubrel", one), ("pubfleet", two))]


@then('the step outputs the leg of pubrel, and "cuts" as "true"')
def outputs_leg(stage):
    assert json.loads(stage.outputs()["legs"]) == [
        {"repository": "Sustenaut/pubrel", "package": "pubrel", "release": "r-1", "plan_sha256": PLAN}]
    assert stage.outputs()["cuts"] == "true"


# --- the two files -------------------------------------------------------------------------------


def _jobs(name: str) -> dict:
    return yaml.safe_load((WORKFLOWS / name).read_text(encoding="utf-8"))["jobs"]


@when("I read the whole-wave workflow and its tier's", target_fixture="files")
def read_files():
    return _jobs("whole-wave.yml"), _jobs("release-tier.yml")


@then(parsers.parse('the only job in an environment is "{job}", in "{environment}"'))
def one_environment(files, job, environment):
    assert [(n, j["environment"]) for jobs in files for n, j in jobs.items() if "environment" in j] == [(job, environment)]


@then(parsers.parse("each of the {count:d} tiers needs the approval and the tier before it"))
def tiers_in_order(files, count):
    tiers = {n: j for n, j in files[0].items() if n not in ("list", "approve")}
    assert list(tiers) == [f"tier-{n}" for n in range(1, count + 1)]
    assert {j["uses"] for j in tiers.values()} == {"./.github/workflows/release-tier.yml"}
    assert [j["needs"] for j in tiers.values()] == ["approve", *(["approve", f"tier-{n}"] for n in range(1, count))]


@then("a tier follows unless the one before it was skipped or said there is no more")
def tiers_follow(files):
    assert "if" not in files[0]["tier-1"]
    for n in range(1, 8):
        assert files[0][f"tier-{n + 1}"]["if"] == (
            f"${{{{ !cancelled() && needs.approve.result == 'success' && needs.tier-{n}.result != 'skipped' "
            f"&& needs.tier-{n}.outputs.more != 'no' }}}}")


def _goes_on(jobs: dict) -> None:
    assert {n: j.get("if", "") for n, j in jobs.items() if not j.get("if", "").startswith("${{ !cancelled()")} == {}


@then("every job of the tier's file goes on after a failed one, unless the run was cancelled")
def tier_goes_on(files):
    _goes_on(files[1])


@then(parsers.parse('so does every job of "{name}" that needs another'))
def wave_goes_on(name):
    _goes_on({n: j for n, j in _jobs(name).items() if "needs" in j})


@then("a report that is made again takes the place of the older one")
def report_replaced(files):
    uploads = [s["with"] for s in files[1]["ready"]["steps"] if "upload-artifact" in s.get("uses", "")]
    assert [u["overwrite"] for u in uploads] == [True]


@given(parsers.parse('a stand-in pubfleet that says "{said}" and ends with {code:d}'))
def stand_in(stage, said, code):
    program = stage.dir / ".fleet" / "bin" / "pubfleet"
    program.parent.mkdir(parents=True)
    program.write_text(f'#!/bin/sh\nprintf "%s\\n" "$@" > asked.txt\necho "{said}" >&2\nexit {code}\n')
    program.chmod(program.stat().st_mode | stat.S_IXUSR)


@when(parsers.parse('the tier\'s step "{name}" runs'), target_fixture="ran")
def step_runs(stage, name):
    step = next(s for s in _jobs("release-tier.yml")["plan"]["steps"] if s.get("name") == name)
    assert set(step["env"]) == {"PACKAGES", "GH_TOKEN"} and "${{" not in step["run"]
    packages = [{"repository": "Sustenaut/pubrel", "package": "pubrel", "sha": SHA, "outcome": "waiting"}]
    return subprocess.run(["bash", "-e", "-c", step["run"]], cwd=stage.dir, capture_output=True, text=True, check=False,
                          env={"PATH": os.environ["PATH"], "RUNNER_TEMP": str(stage.dir), "PACKAGES": json.dumps(packages)})


@then(parsers.parse("the step ends with {code:d}"))
def step_ends(ran, code):
    assert ran.returncode == code, (ran.stdout, ran.stderr)


@then("pubfleet was given the list and the repositories in it")
def given_list(stage):
    asked = (stage.dir / "asked.txt").read_text().splitlines()
    assert asked[:2] == ["waves", "next"] and asked[asked.index("--output") + 1] == str(stage.dir / "tier.json")
    assert asked[asked.index("--wave") + 1] == str(stage.dir / "list.json")
    assert [p["repository"] for p in json.loads((stage.dir / "list.json").read_text())["packages"]] == ["Sustenaut/pubrel"]
    assert json.loads((stage.dir / "repos.json").read_text()) == {
        "repositories": [{"repo": "Sustenaut/pubrel", "protect": False, "govern": False}]}


@then(parsers.re(r'the step prints "(?P<text>[^"]*)"$'))
def step_prints(ran, text):
    assert ran.stdout.strip() == text
