"""Steps parsing the workflows pubrules ships, as YAML, the way GitHub does."""

from __future__ import annotations

import fnmatch
import os
import re
import subprocess
from pathlib import Path

import yaml

from pubrules import standard
from pytest_bdd import parsers, scenarios, then, when

scenarios("workflows.feature")

SOURCE = Path(__file__).resolve().parents[2]
WORKFLOWS = SOURCE / ".github" / "workflows"


@when(parsers.parse('I parse the workflow "{workflow}"'), target_fixture="workflow")
def parse(workflow):
    text = (WORKFLOWS / workflow).read_text()
    return {"text": text, "data": yaml.safe_load(text)}


def triggers(workflow):
    # YAML reads the bare key `on` as the boolean true.
    data = workflow["data"]
    return data.get("on", data.get(True))


@then("it is called with workflow_call")
def called(workflow):
    assert "workflow_call" in triggers(workflow)


@then("every input has only a type, a default, a description or required")
def inputs_well_formed(workflow):
    inputs = triggers(workflow)["workflow_call"]["inputs"]
    for name, spec in inputs.items():
        extra = set(spec) - {"type", "default", "description", "required"}
        assert not extra, f"input {name} has unexpected keys {extra}"


@then("every job the workflow runs uses only its declared inputs")
def inputs_declared(workflow):
    declared = set(triggers(workflow)["workflow_call"]["inputs"])
    used = set(re.findall(r"inputs\.([A-Za-z0-9_-]+)", workflow["text"]))
    assert used <= declared, f"undeclared inputs used: {used - declared}"


@then(parsers.parse('its "{name}" job always runs and needs every other job'))
def aggregate(workflow, name):
    jobs = workflow["data"]["jobs"]
    job = jobs[name]
    assert job.get("if") == "always()", job.get("if")
    assert set(job["needs"]) == set(jobs) - {name}, job["needs"]


ON = "fromJSON(inputs.plan).on[github.event_name]"


def _called(workflow):
    """Each job of an entry that calls a job workflow: (its id, the job, that workflow parsed)."""
    for name, job in workflow["data"]["jobs"].items():
        if "uses" in job:
            called = yaml.safe_load((WORKFLOWS / job["uses"].removeprefix("./.github/workflows/")).read_text())
            yield name, job, called


@then("its passed job takes a job the plan does not run on the event as skipped, and fails on any other skip")
def passed_reads_plan(workflow):
    job = workflow["data"]["jobs"]["passed"]
    run = job["steps"][0]["run"]
    assert "jq -n -e" in run and "$plan.on[$event]" in run, run
    assert '.value.result == "skipped" and ($on[.key] == null' in run, run
    assert '$on[.key] == "untested" and $tested == "true"' in run, run
    assert 'all($before[]; .result == "success" or .result == "skipped")' in run, run
    assert job["steps"][0]["env"]["PLAN"] == "${{ inputs.plan }}"


@then("it takes the plan, required, and before, optional")
def takes_plan(workflow):
    inputs = triggers(workflow)["workflow_call"]["inputs"]
    assert inputs["plan"] == {"type": "string", "required": True, "description": inputs["plan"]["description"]}
    assert inputs["before"]["default"] == "{}"
    assert not any(spec.get("required") for name, spec in inputs.items() if name != "plan")


@then("every job but passed runs only where the plan names it for the event")
def jobs_obey_plan(workflow):
    for name, job in workflow["data"]["jobs"].items():
        if name == "passed":
            continue
        condition = str(job.get("if", ""))
        assert f"{ON}.{name} ==" in condition, (name, condition)
        if name != "tested":
            assert condition.startswith("${{ !failure() && !cancelled() && ("), (name, condition)
            assert f"({ON}.{name} == 'untested' && needs.tested.outputs.tested != 'true')" in condition
            assert job["needs"][0] == "tested", (name, job["needs"])


@then("every job but passed calls a job workflow of pubrules' by ./, so the entry's own commit")
def jobs_local(workflow):
    jobs = workflow["data"]["jobs"]
    for name, job in jobs.items():
        if name != "passed":
            assert job["uses"].startswith("./.github/workflows/job-"), (name, job["uses"])
            assert (WORKFLOWS / job["uses"].removeprefix("./.github/workflows/")).is_file(), job["uses"]
    assert set(jobs["passed"]["needs"]) == set(jobs) - {"passed"}


@then("every job workflow it calls is given only inputs that job workflow declares")
def given_declared(workflow):
    for name, job, called in _called(workflow):
        call = called.get("on", called.get(True))["workflow_call"]
        assert set(job.get("with", {})) <= set(call.get("inputs") or {}), name
        assert set(job.get("secrets", {})) <= set(call.get("secrets") or {}), name


@then("it is the entry python -m pubrules.ci writes from the job table")
def entry_in_step(workflow):
    from pubrules import ci
    written = dict(ci.entries(SOURCE))
    path = next(p for p in written if (WORKFLOWS / Path(p).name).read_text() == workflow["text"])
    assert written[path] == workflow["text"], "run python -m pubrules.ci"


@then("every job pubrules required plans for reads its targets from the plan")
def jobs_read_plan(workflow):
    from pubrules.ci import JOBS
    jobs = workflow["data"]["jobs"]
    for job in standard.JOBS:
        if "required" in JOBS["rust"][job].internal:
            assert jobs[job]["with"]["required"] == f"${{{{ fromJSON(inputs.plan).required.{job} }}}}", job


@then(parsers.parse('its "{name}" job is passed SONAR_TOKEN by name'))
def sonar_by_name(workflow, name):
    assert workflow["data"]["jobs"][name]["secrets"]["SONAR_TOKEN"] == "${{ secrets.SONAR_TOKEN }}"


@then(parsers.parse('on main its "{name}" job reads the coverage of the run tested names, when the plan scans'))
def sonar_coverage_run(workflow, name):
    job = workflow["data"]["jobs"][name]
    assert job["with"]["coverage-run"] == f"${{{{ {ON}.{name} == 'scan' && needs.tested.outputs.run-id || '' }}}}"
    assert job["permissions"] == {"actions": "read", "contents": "read", "pull-requests": "read"}


@then(parsers.parse('its passed job needs "{names}"'))
def passed_needs(workflow, names):
    needs = workflow["data"]["jobs"]["passed"]["needs"]
    assert {n.strip() for n in names.split(",")} <= set(needs), needs


@then(parsers.parse('its jobs "{names}" are given data-repo and the data reader app\'s DATA_APP_CLIENT_ID and '
                    'DATA_APP_KEY by name'))
def entry_data(workflow, names):
    wanted = {n.strip() for n in names.split(",")}
    for name, job in workflow["data"]["jobs"].items():
        given = job.get("with", {}).get("data-repo")
        if name in wanted:
            assert given == "${{ inputs.data-repo }}", name
            for secret in ("DATA_APP_CLIENT_ID", "DATA_APP_KEY"):
                assert job["secrets"][secret] == f"${{{{ secrets.{secret} }}}}", name
        else:
            assert given is None, name


@then("it takes an optional SONAR_TOKEN secret")
def sonar_secret(workflow):
    secrets = triggers(workflow)["workflow_call"]["secrets"]
    assert secrets["SONAR_TOKEN"]["required"] is False


@then(parsers.parse('its "{name}" job runs the pinned SonarQube scan only when the token is set'))
def sonar_job(workflow, name):
    job = workflow["data"]["jobs"][name]
    assert job["env"] == {"SONAR_TOKEN": "${{ secrets.SONAR_TOKEN }}"}
    steps = job["steps"]
    scan = next(s for s in steps if s.get("uses", "").startswith("SonarSource/sonarqube-scan-action@"))
    assert scan["if"] == "env.SONAR_TOKEN != ''"
    checkout = next(s for s in steps if s.get("uses", "").startswith("actions/checkout@"))
    assert checkout["if"] == "env.SONAR_TOKEN != ''"
    assert checkout["with"]["fetch-depth"] == 0
    assert any(s.get("if") == "env.SONAR_TOKEN == ''" and "::notice::" in s["run"] for s in steps)


@then("the scan names the project OWNER_REPO in the organization owner, lower-cased unless pubrules.json names it")
def sonar_project(workflow):
    steps = workflow["data"]["jobs"]["sonar"]["steps"]
    args = next(s for s in steps if "sonarqube-scan-action" in s.get("uses", ""))["with"]["args"]
    assert "-Dsonar.organization=${{ steps.settings.outputs.organization }}" in args
    settings = next(s for s in steps if s.get("id") == "settings")
    assert ".security.sonar.organization" in settings["run"]
    assert 'organization=${organization:-${OWNER,,}}' in settings["run"]
    assert "2>/dev/null || true)" in settings["run"]  # no pubrules.json is no failure
    assert settings["env"]["OWNER"] == "${{ github.repository_owner }}"
    assert "-Dsonar.projectKey=${{ github.repository_owner }}_${{ github.event.repository.name }}" in args


@when(parsers.parse('I read the action "{name}"'), target_fixture="action")
def read_action(name):
    return yaml.safe_load((WORKFLOWS.parents[1] / "actions" / name / "action.yml").read_text())


@then("its site check runs with check-only, and every deploy step is skipped with it")
def check_only(action):
    assert action["inputs"]["check-only"]["default"] == "false"
    steps = {s["name"]: s for s in action["runs"]["steps"]}
    assert "inputs.check-only == 'true'" in steps["Check the site"]["if"]
    deploys = [s for name, s in steps.items() if name.startswith("Deploy")]
    assert deploys
    for step in deploys:
        assert step["if"].startswith("inputs.check-only != 'true' && "), step["name"]
    assert steps["Check the inputs"]["env"]["CHECK_ONLY"] == "${{ inputs.check-only }}"


@then("the scan's layout comes before sonar-args and pubrules.json's sonar args")
def layout_first(workflow):
    steps = workflow["data"]["jobs"]["sonar"]["steps"]
    args = next(s for s in steps if "sonarqube-scan-action" in s.get("uses", ""))["with"]["args"].split()
    # The scanner takes the last value a property is given.
    assert (args.index("inputs.layout") < args.index("inputs.sonar-args")
            < args.index("steps.settings.outputs.args")), args
    assert "layout" in triggers(workflow)["workflow_call"]["inputs"]


@then("the coverage reports are downloaded outside the checkout, and the scan finds them there")
def reports_outside(workflow):
    """A checkout analysed with sonar.sources=. would take an HTML coverage
    report in it for the repository's own code."""
    steps = workflow["data"]["jobs"]["sonar"]["steps"]
    download = next(s for s in steps if "download-artifact" in s.get("uses", ""))
    assert download["with"]["path"] == "${{ runner.temp }}/coverage-download", download
    report = next(s for s in steps if s.get("id") == "report")
    assert 'find "$RUNNER_TEMP/coverage-download"' in report["run"], report["run"]


@then("the gate step fails the job on a failed quality gate")
def gate_step(workflow):
    """The scan only uploads (the gate step asks SonarQube Cloud for the gate
    after it), and the gate step runs even when the scan failed."""
    steps = workflow["data"]["jobs"]["sonar"]["steps"]
    scan = next(s for s in steps if s.get("id") == "scan")
    assert "-Dsonar.qualitygate.wait=false" in scan["with"]["args"].split()
    gate = next(s for s in steps if s.get("id") == "gate")
    assert steps.index(gate) > steps.index(scan)
    assert gate["env"]["SCAN"] == "${{ steps.scan.outcome }}"
    assert "if" in gate and "success()" not in gate["if"]


@then("every action it uses is pinned to a full commit hash, with its version in a comment")
def pinned(workflow):
    for line in workflow["text"].splitlines():
        match = re.match(r"\s*(?:- )?uses: (\S+)(.*)", line)
        if not match or match.group(1).startswith("./") or line.lstrip().startswith("#"):
            continue
        action, rest = match.groups()
        # The label release is pinned by pubrules' release tag, never a commit: the
        # convergence engine takes a release only from that workflow at a tag.
        if re.fullmatch(r"Sustenaut/pubrules/\.github/workflows/release\.yml@v\d+\.\d+\.\d+", action):
            continue
        # pubrel's and pubrules' own reusable workflows too (SonarQube's S7637).
        assert re.search(r"@[0-9a-f]{40}$", action), f"not pinned to a commit: {line.strip()}"
        assert re.match(r"\s+# v\d+\.\d+\.\d+$", rest), f"no version comment: {line.strip()}"


@then("its setup input runs npm ci with --ignore-scripts")
def npm_ignore_scripts(workflow):
    setup = triggers(workflow)["workflow_call"]["inputs"]["setup"]["default"]
    assert setup.startswith("npm ci ") and "--ignore-scripts" in setup.split()


@then("its browser-setup input runs npx with --no-install")
def npx_no_install(workflow):
    setup = triggers(workflow)["workflow_call"]["inputs"]["browser-setup"]["default"]
    assert setup.startswith("npx --no-install ")


@then(parsers.parse('the "{name}" job hands its coverage report to the sonar scan as "{prop}"'))
def coverage_handed_over(workflow, name, prop):
    jobs = workflow["data"]["jobs"]
    called = dict((n, c) for n, _, c in _called(workflow))
    tests = called[name]["jobs"][name]
    upload = next(s for s in tests["steps"] if s.get("uses", "").startswith("actions/upload-artifact@"))
    assert upload["with"]["if-no-files-found"] == "ignore", upload
    inputs = called[name].get("on", called[name].get(True))["workflow_call"]["inputs"]
    report = "browser-coverage-report" if name == "browser" else "coverage-report"
    if report in inputs:
        assert upload["with"]["path"] == f"${{{{ inputs.{report} }}}}", upload
        assert jobs[name]["with"][report] == f"${{{{ inputs.{report} }}}}", jobs[name]["with"]
    assert name in jobs["sonar"]["needs"], jobs["sonar"]
    sonar = called["sonar"]["jobs"]["sonar"]
    download = next(s for s in sonar["steps"] if s.get("uses", "").startswith("actions/download-artifact@"))
    wanted = download["with"].get("name") or download["with"]["pattern"]
    assert fnmatch.fnmatchcase(upload["with"]["name"], wanted), download
    assert "merge-multiple" not in download["with"], "reports of the same name would overwrite each other"
    assert download.get("continue-on-error") is True, download
    assert f"{prop}=" in jobs["sonar"]["with"]["reports"], jobs["sonar"]["with"]["reports"]
    assert "${{ inputs.reports }}" in yaml.safe_dump(sonar["steps"]), "the scan does not read reports"


@then("the sonar job waits for the browser job, and runs when it was skipped")
def sonar_waits_for_browser(workflow):
    jobs = workflow["data"]["jobs"]
    sonar = jobs["sonar"]
    assert "browser" in sonar["needs"], sonar["needs"]
    # Skipped is no failure: the scan runs after a browser job the plan did not run.
    assert sonar["if"].startswith("${{ !failure() && !cancelled() && "), sonar["if"]
    assert jobs["browser"]["with"]["browser-coverage-report"] == "${{ inputs.browser-coverage-report }}"


@then("the functional job runs make coverage in place of make functional when given a SONAR_TOKEN")
def coverage_in_place(workflow):
    job = workflow["data"]["jobs"]["functional"]
    assert job["env"]["COVERAGE"] == "${{ secrets.SONAR_TOKEN != '' }}", job["env"]
    loop = next(s for s in job["steps"] if "for target in" in s.get("run", ""))
    assert 'if [[ "$target" = functional && "$COVERAGE" = true ]]; then target=coverage; fi' in loop["run"]
    shipped = (SOURCE / "src" / "pubrules" / "templates" / "rust" / "pubrules.mk").read_text()
    assert re.search(r"^coverage: .*##", shipped, re.M), "pubrules.mk has no coverage target"
    assert re.search(r"^\.PHONY: .*\bcoverage\b", shipped, re.M), "coverage is not phony"


@then("the token itself never reaches the step that runs the targets")
def token_kept_out(workflow):
    job = workflow["data"]["jobs"]["functional"]
    text = yaml.safe_dump(job)
    assert "secrets.SONAR_TOKEN }}" not in text, "the functional job is given the token"


@then(parsers.parse('its "{name}" job runs "{check}" on every event'))
def audit_job(workflow, name, check):
    job = workflow["data"]["jobs"][name]
    assert "if" not in job
    assert check in yaml.safe_dump(job["steps"])


@then("no input turns the audit job off")
def audit_unconditional(workflow):
    steps = workflow["data"]["jobs"]["audit"]["steps"]
    # A retry's condition reads the try before it; none reads an input.
    assert not any("inputs." in str(step.get("if", "")) for step in steps)


@then("its fuzz job reads security.fuzz.rust from pubrules.json on a scheduled run")
def fuzz_setting(workflow):
    run = next(s["run"] for s in workflow["data"]["jobs"]["fuzz"]["steps"]
               if "fuzz-smoke" in s.get("run", ""))
    assert '"$EVENT" = schedule' in run and ".security.fuzz" in run and ".rust" in run
    assert "pubrules.json" in run and "$LONG" in run and "seconds=$SHORT" in run


@then(parsers.parse('its "{name}" job sets PUBRULES_FUZZ_RUNS before its tests, '
                    'from security.fuzz.{language} on a scheduled run'))
def property_runs(workflow, name, language):
    data = workflow["data"]
    steps = data["jobs"][name]["steps"]
    at = next(i for i, s in enumerate(steps) if "PUBRULES_FUZZ_RUNS" in s.get("run", ""))
    run = steps[at]["run"]
    assert '"$EVENT" = schedule' in run and ".security.fuzz" in run and f".{language}" in run
    assert "runs=$SHORT" in run and "runs=$LONG" in run and '>> "$GITHUB_ENV"' in run
    assert steps[at]["env"]["SHORT"] == "${{ inputs.fuzz-runs }}"
    assert steps[at]["env"]["LONG"] == "${{ inputs.fuzz-runs-scheduled }}"
    assert steps.index(next(s for s in steps if s.get("run") == "${{ inputs.test }}")) > at
    inputs = data[True]["workflow_call"]["inputs"]
    assert inputs["fuzz-runs"]["default"] == "100"
    assert inputs["fuzz-runs-scheduled"]["default"] == "10000"


@then(parsers.parse('its "{name}" job runs dependency review'))
def review_job(workflow, name):
    job = workflow["data"]["jobs"][name]
    assert job["steps"][-1]["uses"].startswith("actions/dependency-review-action@")


@then("its passed job lets the review job be skipped")
def review_may_skip(workflow):
    run = workflow["data"]["jobs"]["passed"]["steps"][0]["run"]
    assert '.key == "review"' in run or '.result == "skipped"' in run


@then("without a token it warns, unless the pull request comes from a fork")
def sonar_warns(workflow):
    steps = workflow["data"]["jobs"]["sonar"]["steps"]
    step = next(s for s in steps if s.get("if") == "env.SONAR_TOKEN == ''")
    assert "::warning::" in step["run"] and "secrets: inherit" in step["run"]
    assert "::notice::" in step["run"]
    assert step["env"]["FORK"] == "${{ github.event.pull_request.head.repo.fork || false }}"
    assert "${{" not in step["run"]  # nothing in the message is an expression


# The data repository, where pubtest's cassettes are.

# At whichever release the nightly moved it to.
CHECKOUT = "actions/checkout@"
APP_TOKEN = "actions/create-github-app-token@acaece7d8da19e4b5d04e168913c70a76932682e"
DATA_PATH = ".pubrules-data"


def _data_steps(steps):
    return [s for s in steps if str(s.get("if", "")).startswith("inputs.data-repo")]


def _reference_steps():
    data = yaml.safe_load((WORKFLOWS / "job-python-functional.yml").read_text())
    return _data_steps(data["jobs"]["functional"]["steps"])


@then("it takes data-repo, off by default, and the data reader app's DATA_APP_CLIENT_ID and DATA_APP_KEY, optional")
def takes_data_repo(workflow):
    call = triggers(workflow)["workflow_call"]
    assert call["inputs"]["data-repo"]["type"] == "boolean"
    assert call["inputs"]["data-repo"]["default"] is False
    for name in ("DATA_APP_CLIENT_ID", "DATA_APP_KEY"):
        assert call["secrets"][name]["required"] is False, name
    assert not {"RELEASE_APP_ID", "RELEASE_APP_KEY"} & set(call["secrets"])


@then(parsers.parse('its "{job}" job, given data-repo, mints the data reader app\'s token, by its client id, for the owner\'s data '
                    'repository alone, to read its contents'))
def mints_read_token(workflow, job):
    steps = _data_steps(workflow["data"]["jobs"][job]["steps"])
    assert steps == _reference_steps()  # one block, the same in every workflow
    find, token = steps[0], steps[1]
    assert find["id"] == "data"
    assert 'repo="${GITHUB_REPOSITORY#*/}-data"' in find["run"]
    assert find["env"]["CLIENT_ID"] == "${{ secrets.DATA_APP_CLIENT_ID }}"
    assert find["env"]["HAS_KEY"] == "${{ secrets.DATA_APP_KEY != '' }}"
    assert "${{" not in find["run"]  # nothing in the messages is an expression
    assert token["uses"].startswith(APP_TOKEN)
    assert token["id"] == "data-token"
    # client-id, never the deprecated app-id (v3.1.0 on takes it).
    assert token["with"] == {"client-id": "${{ secrets.DATA_APP_CLIENT_ID }}",
                             "private-key": "${{ secrets.DATA_APP_KEY }}",
                             "owner": "${{ github.repository_owner }}",
                             "repositories": "${{ steps.data.outputs.repo }}",
                             "permission-contents": "read"}
    # Its failure is reported by the step after it, which says what to do.
    assert token["continue-on-error"] is True


@then(parsers.parse('its "{job}" job checks the data repository out with that token, keeping no credentials, '
                    'into the workspace'))
def checks_out_data(workflow, job):
    checkout = _data_steps(workflow["data"]["jobs"][job]["steps"])[2]
    assert checkout["if"] == "inputs.data-repo && steps.data-token.outcome == 'success'"
    assert checkout["uses"].startswith(CHECKOUT)
    assert checkout["with"] == {
        "repository": "${{ github.repository_owner }}/${{ steps.data.outputs.repo }}",
        "token": "${{ steps.data-token.outputs.token }}",
        "path": DATA_PATH,  # actions/checkout keeps a path inside the workspace
        "persist-credentials": False}


@then(parsers.parse('its "{job}" job moves the data repository beside the checkout before it runs the suite'))
def moves_before_suite(workflow, job):
    steps = workflow["data"]["jobs"][job]["steps"]
    # The repository's own checkout first: it names no other repository or path
    # (it may say how deep to fetch).
    assert steps[0]["uses"].startswith(CHECKOUT)
    assert not {"repository", "path"} & set(steps[0].get("with", {}))
    # Straight after the repository's own checkout, before anything runs.
    assert steps[1:5] == _data_steps(steps)
    assert f'mv {DATA_PATH} "$beside"' in steps[4]["run"]


def _run_step(tmp_path, step, env, cwd=None):
    output = tmp_path / "github-output"
    output.write_text("")
    done = subprocess.run(  # GitHub's default for `run`: bash -e.
        ["bash", "-e", "-c", step["run"]], capture_output=True, text=True, check=False, cwd=cwd or tmp_path,
        env={"PATH": os.environ["PATH"], "GITHUB_OUTPUT": str(output), **env})
    return {"code": done.returncode, "out": done.stdout, "output": output.read_text()}


CLIENT_ID = "Iv23liR3RvIw58sFy12M"
GIVEN = {"the data reader app's client id and key": (CLIENT_ID, "true"),
         "the data reader app's client id": (CLIENT_ID, "false"),
         "the data reader app's key": ("", "true"), "neither": ("", "false")}
GIVEN_ID = re.compile(r'the client id "(?P<value>[^"]*)" and the data reader app\'s key')


@when(parsers.re(r'the data step runs with (?P<given>.+?), on a pull request from "(?P<head>[^"]+)" to '
                 r'"(?P<base>[^"]+)"(?:, by "(?P<actor>[^"]+)")?$'), target_fixture="step")
def run_data_step(tmp_path, given, head, base, actor):
    if m := GIVEN_ID.fullmatch(given):
        client_id, has_key = m["value"], "true"
    else:
        client_id, has_key = GIVEN[given]
    return _run_step(tmp_path, _reference_steps()[0], {
        "GITHUB_REPOSITORY": base, "GITHUB_REPOSITORY_OWNER": base.split("/")[0], "HEAD": head,
        "ACTOR": actor or "someone", "CLIENT_ID": client_id, "HAS_KEY": has_key})


@then(parsers.parse('the step passes, naming the data repository "{name}"'))
def step_passes(step, name):
    assert step["code"] == 0, step
    assert step["output"] == f"repo={name}\n"
    assert "::error" not in step["out"]


@then(parsers.parse('the step fails, with an error that names "{text}"'))
def step_fails_naming(step, text):
    assert step["code"] != 0, step
    (error,) = [line for line in step["out"].splitlines() if line.startswith("::error")]
    assert text in error, error


def _error(step):
    return next(line for line in step["out"].splitlines() if line.startswith("::error"))


@then(parsers.re(r'the error (?:says|says how to set them:|says how to make one:|names the data repository) '
                 r'"(?P<text>[^"]+)"$'))
def error_says(step, text):
    assert text in _error(step), _error(step)


@then(parsers.parse('the error does not say "{text}"'))
def error_not(step, text):
    assert text not in _error(step), _error(step)


def _move(tmp_path, outcome):
    workspace = tmp_path / "work" / "demo" / "demo"
    (workspace / DATA_PATH / "integrations" / "cassettes").mkdir(parents=True)
    (workspace / "pubrules.json").write_text('{"kind": "utility", "pubtest": {"cassettes": true}}\n')
    # A data repository an earlier run on the same runner left.
    (workspace.parent / "demo-data" / "stale").mkdir(parents=True)
    step = _reference_steps()[3]
    found = _run_step(tmp_path, step, {"GITHUB_WORKSPACE": str(workspace), "GITHUB_REPOSITORY_OWNER": "Sustenaut",
                                        "TOKEN": outcome, "REPO": "demo-data"}, cwd=workspace)
    return {**found, "workspace": workspace}


@when("the step that moves the data repository runs after a checkout of it", target_fixture="step")
def move_data(tmp_path):
    return _move(tmp_path, "success")


@when("the step that moves the data repository runs after the token step failed", target_fixture="step")
def move_without_token(tmp_path):
    return _move(tmp_path, "failure")


@then("the data repository is beside the checkout, named as the checkout with -data")
def beside(step):
    assert step["code"] == 0, step
    workspace = step["workspace"]
    data = workspace.parent / f"{workspace.name}-data"
    assert (data / "integrations" / "cassettes").is_dir()
    assert not (data / "stale").exists()
    assert not (workspace / DATA_PATH).exists()


@then("pubtest finds its cassettes in it, under integrations/cassettes")
def pubtest_finds(step):
    from pubtest import cassettes  # noqa: PLC0415

    workspace = step["workspace"]
    found = cassettes.settings(workspace, env={})
    assert found.data_repo == workspace.parent / "demo-data"
    assert found.cassettes == workspace.parent / "demo-data" / "integrations" / "cassettes"
    assert found.cassettes.is_dir()


def _doc_links_step(name):
    data = yaml.safe_load((WORKFLOWS / "job-doc-links.yml").read_text())
    return next(s for s in data["jobs"]["links"]["steps"] if s.get("name") == name)


@then("its join step brings tailscale up without an exit node")
def joins_without_exit(workflow):
    run = _doc_links_step("Join the tailnet through the attached node")["run"]
    up = run[run.index('"$ts" up'):]
    up = up[:up.index("--timeout=60s")]
    assert "--exit-node" not in up, up


@then("it sets the exit node only after the tailnet says Running, and checks a request leaves through it")
def exit_after_running(workflow):
    run = _doc_links_step("Join the tailnet through the attached node")["run"]
    running, exit_set = run.index('!= Running ]'), run.index('set --exit-node="$NODE"')
    proxied = run.index('-x "http://$PROXY_LISTEN"')
    assert running < exit_set < proxied, (running, exit_set, proxied)


@when("the step that writes the facts to storage runs with no facts file", target_fixture="ran")
def facts_step_no_file(tmp_path):
    import subprocess
    step = _doc_links_step("Write the facts to storage")
    env = {"PATH": "/usr/bin:/bin", "RUNNER_TEMP": str(tmp_path), "PUBINT_VERSION": "0", "PUBINT_SHA256": "0",
           "FACTS_TENANT": "doc-link-checks"}
    return subprocess.run(["bash", "-e", "-c", step["run"]], env=env, capture_output=True, text=True, check=False)


@then(parsers.parse('the step succeeds, warning "{text}"'))
def step_succeeds_warning(ran, text):
    assert ran.returncode == 0, ran.stderr
    assert "::warning" in ran.stdout and text in ran.stdout, ran.stdout


@then("the step that writes the facts to storage may fail its job, and the step that leaves the tailnet runs always")
def refused_write_fails():
    assert "continue-on-error" not in _doc_links_step("Write the facts to storage")
    assert "always()" in _doc_links_step("Leave the tailnet")["if"]


@then("no step's condition reads a file under runner.temp with hashFiles")
def no_hashfiles_temp():
    data = yaml.safe_load((WORKFLOWS / "job-doc-links.yml").read_text())
    conditions = [str(s.get("if", "")) for s in data["jobs"]["links"]["steps"]]
    assert not [c for c in conditions if "hashFiles" in c and "runner.temp" in c], conditions


@then("its links step is given the attached node only when the join step succeeded, and an empty one otherwise")
def links_only_through_proven_exit(workflow):
    join = _doc_links_step("Join the tailnet through the attached node")
    links = _doc_links_step("Check the links")
    assert join["id"] == "join", join
    assert links["env"]["EGRESS_NODE"] == "${{ steps.join.outcome == 'success' && inputs.egress-node || '' }}", links


@then("a join that did not succeed is said as a warning before the links run")
def unproven_exit_warned(workflow):
    steps = yaml.safe_load((WORKFLOWS / "job-doc-links.yml").read_text())["jobs"]["links"]["steps"]
    names = [s.get("name") for s in steps]
    said = steps[names.index("Say the links go unchecked, the exit unproven")]
    assert said["if"] == "${{ inputs.egress-node != '' && steps.join.outcome != 'success' }}", said
    assert "::warning" in said["run"], said
    assert names.index("Say the links go unchecked, the exit unproven") < names.index("Check the links")
