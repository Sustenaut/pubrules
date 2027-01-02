"""Steps for the CI `pubrules sync` writes from pubrules.json's ci block."""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import tempfile
from pathlib import Path

import pytest
import yaml
from github_worlds import released as released_on_github, world
from pytest_bdd import given, parsers, scenarios, then, when

from pubrules import __version__, ci, protect, refs
from pubrules import repository as layout

scenarios("ci.feature")
scenarios("content.feature")

WORKFLOWS = Path(__file__).resolve().parents[2] / ".github" / "workflows"


def generated(repo, name):
    path = repo / ".github" / "workflows" / name
    assert path.exists(), f"{name} was not written"
    return yaml.safe_load(path.read_text())


def jobs(repo, name):
    return generated(repo, name)["jobs"]


def triggers(data):
    # YAML reads the bare key `on` as the boolean true.
    return data.get("on", data.get(True))


KINDS = {"Node": "utility", "Python": "utility", "Rust": "rust", "service": "service",
         "content": "content"}


def _install_step(workflow):
    data = yaml.safe_load((WORKFLOWS / workflow).read_text())
    (step,) = [s for job in data["jobs"].values() for s in job.get("steps", [])
               if "--root" in s.get("run", "")]
    return step["run"]


TWO_TOOLS = json.dumps([{"crate": "one-cli", "git": "https://example.eu/one", "tag": "v1"},
                        {"crate": "two-cli", "git": "https://example.eu/two.git", "tag": "v2.0"}])


@when(parsers.parse('the "{workflow}" step that installs tools runs on two tools'),
      target_fixture="install")
def install_tools(tmp_path, workflow):
    return _run_install(tmp_path, workflow, 'echo "$*" >> "$ASKED"\n')


@when(parsers.parse('the "{workflow}" step that installs tools runs with cargo failing'),
      target_fixture="install")
def install_tools_failing(tmp_path, workflow):
    return _run_install(tmp_path, workflow, "exit 101\n")


def _run_install(tmp_path, workflow, cargo):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    fake = bin_dir / "cargo"
    fake.write_text("#!/bin/sh\n" + cargo)
    fake.chmod(0o755)
    asked = tmp_path / "asked"
    done = subprocess.run(  # GitHub's default for `run`: bash -e.
        ["bash", "-e", "-c", _install_step(workflow)], capture_output=True, text=True, check=False,
        env={**os.environ, "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
             "HOME": str(tmp_path), "TOOLS": TWO_TOOLS, "ASKED": str(asked)})
    return {"code": done.returncode, "asked": asked, "home": tmp_path}


@then("it installed both with cargo at their tags, into the tools directory")
def installed(install):
    root = f"--root {install['home']}/.cargo-tools"
    assert install["code"] == 0
    assert install["asked"].read_text().splitlines() == [
        f"install --locked {root} --git https://example.eu/one --tag v1 one-cli",
        f"install --locked {root} --git https://example.eu/two.git --tag v2.0 two-cli"]


@then("the step fails")
def step_fails(install):
    assert install["code"] != 0


def _workflows(shipped):
    """Each workflow pubrules ships, by name, as YAML reads it."""
    return [(name, yaml.safe_load(text)) for name, text in sorted(shipped["workflows"].items())]


@then("every step that installs tests/requirements.lock does it through tests/install-lock")
def installs_retried(shipped):
    found = 0
    for name, data in _workflows(shipped):
        for job in (data.get("jobs") or {}).values():
            for step in job.get("steps") or []:
                for line in step.get("run", "").splitlines():
                    assert not ("pip install" in line and "requirements.lock" in line), f"{name}: {line}"
                    if line.strip().startswith("tests/install-lock "):
                        found += 1
    assert found >= 4


@then("every pip-audit is tried three times, each try after a failed one")
def audits_retried(shipped):
    found = 0
    for name, data in _workflows(shipped):
        for job in (data.get("jobs") or {}).values():
            tries = [s for s in job.get("steps") or [] if "gh-action-pip-audit" in s.get("uses", "")]
            if not tries:
                continue
            found += 1
            assert len(tries) == 3, name
            assert tries[0].get("continue-on-error") and tries[1].get("continue-on-error"), name
            assert tries[1]["if"] == f"steps.{tries[0]['id']}.outcome == 'failure'", name
            assert tries[2]["if"] == f"steps.{tries[1]['id']}.outcome == 'failure'", name
            assert not tries[2].get("continue-on-error"), name
            # Before the last try, each lock's release wheels move to the mirror.
            steps = job["steps"]
            between = steps[steps.index(tries[1]) + 1:steps.index(tries[2])]
            assert any("tests/install-lock --rewrite" in s.get("run", "") for s in between), name
    assert found >= 1


def _review_steps(workflow="job-review.yml", shipped=None):
    text = shipped["workflows"][workflow] if shipped else (WORKFLOWS / workflow).read_text()
    return yaml.safe_load(text)["jobs"]["review"]["steps"]


def _review_step(shipped):
    return _review_steps(shipped=shipped)[-1]


def _default_purls(shipped=None):
    (step,) = [s for s in _review_steps(shipped=shipped) if s.get("id") == "exceptions"]
    return step["env"]["DEFAULT"]


# The actions pubactions ships, which pubrules' workflows and their callers use.
PUBACTIONS = ("apt-install", "pr-label", "retry", "terraform-init")


@then("job-review.yml's license exceptions name every reusable workflow and action pubrules has, "
      "and pubrel's release workflow")
def review_exceptions(shipped):
    listed = {p.strip() for p in _default_purls(shipped).split(",")}
    wanted = {f"pkg:githubactions/Sustenaut/pubrules/.github/workflows/{name}"
              for name, data in _workflows(shipped) if "workflow_call" in (data.get(True) or {})}
    wanted |= {f"pkg:githubactions/Sustenaut/pubrules/actions/{name}" for name in shipped["actions"]}
    wanted |= {f"pkg:githubactions/Sustenaut/pubactions/actions/{name}" for name in PUBACTIONS}
    wanted |= {"pkg:githubactions/Sustenaut/pubrel/.github/workflows/release.yml"}
    assert listed == wanted, (sorted(wanted - listed), sorted(listed - wanted))


@then("job-review.yml sets no other input, so advisories apply to everything")
def review_only_licenses(shipped):
    assert _review_step(shipped)["with"] == {"allow-dependencies-licenses": "${{ steps.exceptions.outputs.purls }}"}


DEPLOY = f"""on: push
jobs:
  scan:
    uses: Sustenaut/integrations/.github/workflows/scan.yml@0123456789abcdef0123456789abcdef01234567 # main
  deploy:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@fbc6f3992d24b796d5a048ff273f7fcc4a7b6c09 # v5.1.0
      - uses: ./actions/local
      - uses: Sustenaut/pubrules/actions/cache@0123456789abcdef0123456789abcdef01234567 # v{__version__}
"""


@given("a deploy workflow that calls integrations' scan, pubrules' cache action, actions/checkout and a local action")
def deploy_workflow(repo):
    (repo / ".github" / "workflows").mkdir(parents=True, exist_ok=True)
    (repo / ".github" / "workflows" / "deploy.yml").write_text(DEPLOY)


@then(parsers.parse('"{path}" lists "{purl}"'))
def lists(repo, path, purl):
    assert purl in (repo / path).read_text().splitlines()


@then(parsers.parse('"{path}" names neither actions/checkout nor the local action'))
def names_neither(repo, path):
    text = (repo / path).read_text()
    assert "actions/checkout" not in text and "local" not in text, text


@when(parsers.re(r'the "(?P<workflow>[^"]+)" review exceptions step runs (?P<how>on a list holding another owner\'s purl|without a list)'),
      target_fixture="exceptions")
def run_exceptions(tmp_path, workflow, how):
    """The step's script under bash -eo pipefail, as GitHub runs it, in a checkout of its own."""
    (step,) = [s for s in _review_steps(workflow) if s.get("id") == "exceptions"]
    listing = tmp_path / ".github" / "dependency-review-licenses.txt"
    listing.parent.mkdir(exist_ok=True)
    listing.unlink(missing_ok=True)
    if how != "without a list":
        listing.write_text(
            "# a comment\npkg:githubactions/Sustenaut/pubrules/actions/cache\n"
            "pkg:githubactions/Sustenaut/integrations/.github/workflows/scan.yml\n"
            "pkg:githubactions/someone-else/thing/action\npkg:npm/left-pad\n")
    out = tmp_path / "output"
    out.unlink(missing_ok=True)
    done = subprocess.run(["bash", "-eo", "pipefail", "-c", step["run"]], cwd=tmp_path, capture_output=True,
                          text=True, check=False,
                          env={**os.environ, "OWNER": "Sustenaut", "DEFAULT": step["env"]["DEFAULT"],
                               "GITHUB_OUTPUT": str(out)})
    assert done.returncode == 0, done.stderr
    (line,) = out.read_text().splitlines()
    return line.removeprefix("purls=").split(",")


@then("it passes the owner's purls alone")
def owners_alone(exceptions):
    assert exceptions == ["pkg:githubactions/Sustenaut/pubrules/actions/cache",
                          "pkg:githubactions/Sustenaut/integrations/.github/workflows/scan.yml"]


@then("it passes pubrules' and pubrel's")
def pubruless(exceptions):
    assert exceptions == [p.strip() for p in _default_purls().split(",")]


@given(parsers.parse('the latest release of "{slug}" is "{tag}"'))
def latest_release(ctx, slug, tag):
    """A tag GitHub would refuse to make ("v1; rm -rf") is in no world: the scenario's
    cassette is written by hand for it."""
    if re.fullmatch(r"[\w.-]+", tag):
        released_on_github(ctx, slug, [tag])


@then(parsers.parse('"{command}" reported no tool moving'))
def no_tool_moved(result, command):
    out = result.stdout.decode() if isinstance(result.stdout, bytes) else result.stdout
    assert "ci.tools" not in out, out


@given(parsers.parse("a {language} repository whose ci block is '{text}'"))
def repository(repo, language, text):
    if language == "Node":
        (repo / "package.json").write_text("{}\n")
    if language == "Rust":
        # A crate with a library, which cargo metadata reads; nothing is built.
        (repo / "Cargo.toml").write_text(
            '[package]\nname = "demo"\nversion = "0.1.0"\nedition = "2021"\n')
        (repo / "src").mkdir()
        (repo / "src" / "lib.rs").write_text("")
    config = {"kind": KINDS[language], "ci": json.loads(text)}
    if config["kind"] == "service":  # a service reads its secrets through ./with-secrets
        config["bitwarden"] = {"version": 1, "project": "infra"}
    (repo / "pubrules.json").write_text(json.dumps(config))


@given(parsers.parse('pubrules.json excepts "{rule}"'))
def excepts(repo, rule):
    config = json.loads((repo / "pubrules.json").read_text())
    config["exceptions"] = [{"rule": rule, "reason": "not yet", "until": "2099-01-01"}]
    (repo / "pubrules.json").write_text(json.dumps(config))


GH = r"""#!/usr/bin/env python3
import json, os, subprocess, sys
args = sys.argv[1:]
assert args[0] == "api", args
path, jq = args[1], args[args.index("--jq") + 1] if "--jq" in args else None
answers = json.load(open(os.environ["ANSWERS"]))
body = next((v for k, v in answers.items() if path.split("?")[0].endswith(k)), None)
if body is None:
    sys.exit(f"no answer for {path}")
text = json.dumps(body)
if jq:
    text = subprocess.run(["jq", "-r", jq], input=text, capture_output=True, text=True, check=True).stdout
sys.stdout.write(text)
"""


@given(parsers.parse("GitHub holds {runs}"), target_fixture="github")
def github_holds(runs):
    """The answers job-tested's script gets: this commit ("queue") has tree T."""
    answers = {"/git/commits/queue": {"tree": {"sha": "T"}}, "/runs": {"workflow_runs": []}}
    listed = answers["/runs"]["workflow_runs"]
    for m in re.finditer(r'(pull request|queue|push|nightly) run (\d+) of commit "(\w+)"(?: with tree "(\w)")?', runs):
        kind, run, commit, tree = m.groups()
        listed.append({"id": int(run), "head_sha": commit,
                       "event": {"pull request": "pull_request", "queue": "merge_group", "push": "push",
                                 "nightly": "schedule"}[kind]})
        if tree:
            answers[f"/git/commits/{commit}"] = {"tree": {"sha": tree}}
        jobs = [{"id": 900 + int(run), "name": "ci / tested / tested", "conclusion": "success"}]
        answers[f"/runs/{run}/jobs"] = {"jobs": jobs}
        answers[f"/check-runs/{900 + int(run)}/annotations"] = []
        # Kept a week, then expired, then gone from the list altogether.
        answers[f"/runs/{run}/artifacts"] = {"artifacts": [] if "artifacts gone" in runs else
                                             [{"name": "coverage-test", "expired": "expired" in runs}]}
    took = re.search(r"took its tests from run (\d+)", runs)
    if took:
        answers["/git/commits/queue"] = {"tree": {"sha": "T"}}
        answers["/check-runs/912/annotations"] = [{"message": f"This commit's tree was tested in run {took[1]} of ci.yml"}]
    # Most recent first, as GitHub lists them.
    listed.sort(key=lambda r: -r["id"])
    return answers


@given("the plan names the non-code files", target_fixture="github")
def plan_names_nocode(github):
    github["_nocode"] = json.dumps(list(ci.NOCODE))
    return github


@given(parsers.parse('the commit "{commit}" changes {files} since "{base}"'), target_fixture="github")
def commit_changes(github, commit, files, base):
    names = [n for n in re.findall(r'[^",\s]+', files)]
    github["repos/Sustenaut/example"] = {"default_branch": "main"}
    github[f"/compare/main...{commit}"] = {"merge_base_commit": {"sha": base},
                                          "files": [{"filename": n} for n in names]}
    github.setdefault(f"/git/commits/{base}", {"tree": {"sha": "B"}})
    if "floors.json" in names:  # changed, not removed: the script asks the checkout for it
        github.setdefault("_code", {})["floors.json"] = "{}\n"
    return github


@given("the plan names a release's files", target_fixture="github")
def plan_names_release(github):
    github["_release"] = json.dumps(ci.RELEASE_ONLY)
    return github


@given(parsers.parse('"{manifest}" changes by the lines "{lines}"'), target_fixture="github")
def manifest_lines(github, manifest, lines):
    """The patch GitHub's compare gives for `manifest`: its lines, split at " | "."""
    (compare,) = [v for k, v in github.items() if k.startswith("/compare/")]
    compare["files"].append({"filename": manifest, "patch": "@@ -1,3 +1,3 @@\n" + "\n".join(lines.split(" | "))})
    # The commit holds the manifest as it now reads, so excluding it from the version's search is tested.
    github.setdefault("_code", {})[manifest] = "\n".join(l[1:] for l in lines.split(" | ") if l.startswith("+")) + "\n"
    return github


@given(parsers.parse('the commit holds a file that mentions "{text}"'), target_fixture="github")
def commit_mentions(github, text):
    github.setdefault("_code", {})["src/reader.rs"] = f'include_str!("../{text}");\n'
    return github


@given(parsers.parse('the commit\'s "{path}" mentions "{text}"'), target_fixture="github")
def commit_file_mentions(github, path, text):
    github.setdefault("_code", {})[path] = f"see {text}\n"
    return github


@when(parsers.parse('job-tested runs on a {event} of commit "{commit}"'), target_fixture="tested")
def run_job_tested(tmp_path, github, event, commit):
    data, _ = declared("job-tested.yml")
    (step,) = [s for s in data["jobs"]["tested"]["steps"] if s.get("id") == "earlier"]
    work = tmp_path / "work"
    work.mkdir()
    git = ["git", "-c", "user.name=t", "-c", "user.email=t@example.org"]
    subprocess.run([*git, "init", "-q"], cwd=work, check=True)
    for path, text in {"src/lib.rs": "fn main() {}\n", **github.get("_code", {})}.items():
        (work / path).parent.mkdir(parents=True, exist_ok=True)
        (work / path).write_text(text)
    subprocess.run([*git, "add", "-A"], cwd=work, check=True)
    subprocess.run([*git, "commit", "-q", "-m", "x"], cwd=work, check=True)
    (tmp_path / "bin").mkdir()
    (tmp_path / "bin" / "gh").write_text(GH)
    (tmp_path / "bin" / "gh").chmod(0o755)
    (tmp_path / "answers.json").write_text(json.dumps(github))
    out = tmp_path / "output"
    done = subprocess.run(["bash", "-eo", "pipefail", "-c", step["run"]], capture_output=True, text=True, check=False,
                          cwd=work, env={**os.environ, "PATH": f"{tmp_path / 'bin'}{os.pathsep}{os.environ['PATH']}",
                               "ANSWERS": str(tmp_path / "answers.json"), "GITHUB_OUTPUT": str(out),
                               "REPO": "Sustenaut/example", "SHA": commit, "EVENT": event, "RUN_ID": "99",
                               "WORKFLOW": ".github/workflows/ci.yml",
                               "NOCODE": github.get("_nocode", "[]"), "RELEASE": github.get("_release", "{}")})
    assert done.returncode == 0, done.stderr
    return dict(line.split("=", 1) for line in out.read_text().splitlines())


@then(parsers.re(r'it says tested "(?P<flag>\w+)", run "(?P<run>\d*)"'))
def says_tested(tested, flag, run):
    assert tested.get("tested") == flag, tested
    assert tested.get("run-id", "") == run, tested


@then(parsers.parse('it checks the floors "{checks}"'))
def checks_floors(tested, checks):
    """The steps after the script, whose condition is what the script put out."""
    steps = declared("job-tested.yml")[0]["jobs"]["tested"]["steps"]
    ids = [s.get("id") for s in steps]
    after = steps[ids.index("earlier") + 1:ids.index("built")]
    assert after[-1]["run"].rstrip().endswith("pubrules floors check")
    assert {s["if"] for s in after} == {"steps.earlier.outputs.tested == 'true' && steps.earlier.outputs.floors == 'true'"}
    assert (tested["tested"] == "true" and tested.get("floors") == "true") == (checks == "yes"), tested


@given(parsers.parse("a checkout whose release.json is '{text}'"), target_fixture="checkout")
def checkout_release(tmp_path, text):
    if text != "none":
        (tmp_path / "release.json").write_text(text)
    return tmp_path


@when("job-tested asks there whether the release records built files", target_fixture="asked")
def asks_built(checkout):
    (step,) = [s for s in declared("job-tested.yml")[0]["jobs"]["tested"]["steps"] if s.get("id") == "built"]
    out = checkout / "output"
    out.touch()
    subprocess.run(["bash", "-eo", "pipefail", "-c", step["run"]], cwd=checkout, check=True,
                   env={**os.environ, "GITHUB_OUTPUT": str(out)})
    return out.read_text()


@then(parsers.parse('it makes the built files again "{again}", on a pull request from release/ alone'))
def makes_again(asked, again):
    steps = declared("job-tested.yml")[0]["jobs"]["tested"]["steps"]
    at = [s.get("id") for s in steps].index("built")
    assert steps[at]["if"] == "inputs.release != '{}' && startsWith(github.head_ref, 'release/')"
    assert {s["if"] for s in steps[at + 1:]} == {"steps.built.outputs.recorded == 'true'"}
    assert steps[-1]["run"].rstrip().endswith(".venv/bin/pubrules derived --recorded")
    assert asked == ("recorded=true\n" if again == "yes" else ""), asked


@when("I read pubrules' own ci.yml", target_fixture="own")
def own_ci():
    return yaml.safe_load((WORKFLOWS / "ci.yml").read_text())


@then("it runs on pull requests, in the merge queue and on pushes to main")
def own_triggers(own):
    on = triggers(own)
    assert set(on) == {"pull_request", "merge_group", "push"}
    assert on["push"] == {"branches": ["main"]}


@then("its wheel is built by the wheel.yml sync writes, when a release is published, and uploaded to PyPI only when attached")
def own_wheel(own):
    # The release itself tags from a push to main alone: pubrel's
    # release.yml runs `pubrel tag` only then. The wheel is pubrules' own,
    # in a workflow of its own: PyPI's trusted publisher names it.
    assert "wheel" not in own["jobs"]
    wheel = yaml.safe_load((WORKFLOWS / "wheel.yml").read_text())
    assert (WORKFLOWS / "wheel.yml").read_text().startswith("# Written by `pubrules sync` from the wheel block")
    assert sorted(wheel[True]) == ["release", "workflow_dispatch"]
    checkout = next(s for s in wheel["jobs"]["wheel"]["steps"] if str(s.get("uses", "")).startswith("actions/checkout@"))
    assert checkout["with"]["ref"] == "refs/tags/${{ steps.tag.outputs.tag }}", "the release's tag, nothing else"
    pypi = wheel["jobs"]["pypi"]
    assert pypi["needs"] == "wheel" and pypi["environment"] == "pypi"
    assert pypi["if"] == "needs.wheel.outputs.upload == 'true'"
    assert pypi["permissions"] == {"contents": "read", "id-token": "write"}


@given(parsers.parse('the repository has the directories "{names}"'))
def directories(repo, names):
    for name in names.split(", "):
        (repo / name).mkdir(parents=True, exist_ok=True)
        (repo / name / "README.md").write_text("")


@given(parsers.parse('the repository has the file "{name}"'))
def has_file(repo, name):
    (repo / name).parent.mkdir(parents=True, exist_ok=True)
    (repo / name).write_text("")


@given(parsers.parse('the workflow "{name}" deploys "{folder}" with deploy-static'))
def deploys(repo, name, folder):
    path = repo / ".github" / "workflows" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("on: { push: { branches: [main] } }\njobs:\n  deploy:\n    runs-on: ubuntu-latest\n"
                    "    steps:\n      - run: make site\n"
                    "      - uses: Sustenaut/pubhost/actions/deploy-static@2196c741d3de6c92c6035c42435c6e517c8ba0ce # v0.1.0\n"
                    f"        with:\n          dir: {folder}\n          deploy-key: ${{{{ secrets.KEY }}}}\n")


@given(parsers.parse("pubrules.json's site block is '{text}'"))
def site_block(repo, text):
    config = json.loads((repo / "pubrules.json").read_text())
    config["site"] = json.loads(text)
    (repo / "pubrules.json").write_text(json.dumps(config))



@when(parsers.parse('every pin reader reads "{line}"'), target_fixture="read")
def read_pin(line):
    from pubrules import conform, freshness, nightly  # noqa: PLC0415

    patterns = {"conform": conform.WORKFLOW_PIN, "bump": freshness.WORKFLOW_PIN,
                "nightly": nightly.CI_PIN, "release": refs.RELEASE_PIN}
    return {name: (m["owner"], m["version"], m["commit"]) for name, p in patterns.items()
            if (m := p.search(line))}


@then(parsers.parse('{readers} read owner "{owner}", version "{version}" and commit "{commit}"'))
def read_as(read, readers, owner, version, commit):
    for reader in readers.split(", "):
        want = (owner, version, None if commit == "none" else commit)
        assert read.get(reader) == want, (reader, read)


@when(parsers.parse('I read the job table for "{language}"'), target_fixture="table")
def table(language):
    return ci.JOBS[language]


def declared(workflow):
    data = yaml.safe_load((WORKFLOWS / workflow).read_text())
    return data, set((triggers(data)["workflow_call"] or {}).get("inputs") or {})


@then("every job's inputs are the ones its workflow declares")
def inputs_match(table):
    for name, job in table.items():
        data, inputs = declared(job.workflow)
        passed = set(job.inputs) | set(job.fixed)
        # Every input but those pubrules gives itself is the repository's.
        assert set(job.fixed) <= set(job.internal), name
        # runs-on is pubrules' too, from the ci block's runs-on, for every job
        # but one whose os-matrix gives its runners.
        own = {*job.internal, *(() if job.matrix else ("runs-on",))}
        assert job.matrix or "runs-on" in inputs, name
        assert set(job.inputs) == inputs - own, (name, inputs)
        required = {i for i, spec in triggers(data)["workflow_call"]["inputs"].items()
                    if spec.get("required")} if inputs else set()
        assert required <= passed | ({job.when} if job.when else set()), (name, required)
        if job.when:
            assert job.when in job.inputs


@then("every job's workflow is pinned and well-formed")
def well_formed(table):
    for job in table.values():
        data, _ = declared(job.workflow)
        assert len(data["jobs"]) == 1, job.workflow
        for spec in data["jobs"].values():
            assert "if" not in spec, f"{job.workflow} would show as skipped"
        text = (WORKFLOWS / job.workflow).read_text()
        for line in text.splitlines():
            if "uses:" in line and "@" in line:
                assert re.search(r"@[0-9a-f]{40} # v\d", line), line


@then(parsers.parse('no written workflow passes "{text}"'))
def no_inherit(repo, text):
    written = list((repo / ".github" / "workflows").glob("*.yml"))
    assert written
    for path in written:
        assert text not in path.read_text(), path.name


# tests/install-lock and the launcher's wheel mirror.

PUBRULES_HASH = "a" * 64
PUBRULES_WHEEL = f"pubrules-{__version__}-py3-none-any.whl"
PUBRULES_URL = f"https://github.com/Sustenaut/pubrules/releases/download/v{__version__}/{PUBRULES_WHEEL}"
PYTEST_LINES = f"pytest==9.0.3 \\\n    --hash=sha256:{'b' * 64} \\\n    --hash=sha256:{'c' * 64}\n"


@pytest.fixture
def mirror():
    return ""


@pytest.fixture
def pypi():
    return ""


def _config(mirror, pypi=""):
    block = {**({"wheels": mirror} if mirror else {}), **({"pypi": pypi} if pypi else {})}
    return {"kind": "utility", "mirror": block} if block else {"kind": "utility"}


@given(parsers.parse('pubrules.json\'s PyPI mirror is "{url}"'), target_fixture="pypi")
def pypi_mirror(url):
    return url


@given(parsers.parse('pubrules.json\'s wheel mirror is "{url}"'), target_fixture="mirror")
def wheel_mirror(url):
    return url


@given('a lock that pins "pubrules" by a GitHub release URL and "pytest" from PyPI', target_fixture="lock")
def lock_file(tmp_path):
    lock = tmp_path / "requirements.lock"
    lock.write_text(f"pubrules @ {PUBRULES_URL} \\\n    --hash=sha256:{PUBRULES_HASH}\n{PYTEST_LINES}")
    return lock


@when(parsers.re(r"tests/install-lock runs with a pip that fails every install "
                 r"(?P<how>of a GitHub release URL|without an index of its own)"), target_fixture="installed")
def run_install_lock(tmp_path, lock, mirror, pypi, how):
    script = tmp_path / "install-lock"
    script.write_text(layout.render(layout.templates("utility")["tests/install-lock"], layout.values(_config(mirror, pypi))))
    seen = tmp_path / "seen"
    seen.mkdir()
    pip = tmp_path / "pip"
    # Keeps each lock it is given (after -r) and its arguments, and fails while
    # the lock names a GitHub release, or while it has no --index-url.
    fails = '! grep -q "https://github.com/" "$lock"' if how.startswith("of") else '[[ " $* " == *" --index-url "* ]]'
    pip.write_text('#!/bin/bash\nn=$(ls "$SEEN" | grep -vc args)\nlock=""; prev=""\n'
                   'for a in "$@"; do [ "$prev" = -r ] && lock=$a; prev=$a; done\n'
                   'cp "$lock" "$SEEN/$n"; echo "$*" > "$SEEN/$n.args"\n' + fails + "\n")
    pip.chmod(0o755)
    done = subprocess.run(["bash", str(script), str(pip), str(lock)], capture_output=True, text=True, check=False,
                          env={**os.environ, "SEEN": str(seen), "INSTALL_LOCK_PAUSE": "0"})
    runs = len([p for p in seen.iterdir() if not p.name.endswith(".args")])
    locks = [(seen / str(n)).read_text() for n in range(runs)]
    args = [(seen / f"{n}.args").read_text().split() for n in range(runs)]
    return {"code": done.returncode, "locks": locks, "args": args, "stderr": done.stderr}


@then(parsers.parse('the last install took its packages from "{index}"'))
def from_index(installed, index):
    last = installed["args"][-1]
    assert last[last.index("--index-url") + 1] == index, installed
    assert all("--index-url" not in a for a in installed["args"][:-1]), "the first three tries use PyPI"


@then(parsers.re(r"pip was run (?P<times>\d) times, and the install (?P<how>passed|failed)"))
def pip_ran(installed, times, how):
    assert len(installed["locks"]) == int(times), installed
    assert (installed["code"] == 0) == (how == "passed"), installed


@then('the last lock pinned "pubrules" at the mirror\'s address for its sha256, with its hash')
def mirrored_pubrules(installed, mirror):
    assert installed["locks"][-1].startswith(
        f"pubrules @ {mirror}/f/{PUBRULES_HASH}/{PUBRULES_WHEEL} \\\n    --hash=sha256:{PUBRULES_HASH}\n")


@then('the last lock left "pytest" as it was')
def pytest_kept(installed):
    assert installed["locks"][-1].endswith(PYTEST_LINES)


@given(parsers.parse("pubrules.json's mirror setting '{setting}'"), target_fixture="setting")
def mirror_setting(setting):
    return json.loads(setting)


@when("sync reads the mirror setting")
def mirror_read(pubtest_ctx, setting):
    pubtest_ctx.attempt(lambda: layout.values({"kind": "utility", "mirror": setting}))


@given("a lock that pins this pubrules by name with its hash", target_fixture="repo_dir")
def pinned_repo(tmp_path):
    repo = tmp_path / "repo"
    (repo / "tests").mkdir(parents=True)
    digest = hashlib.sha256(b"the wheel").hexdigest()
    (repo / "tests" / "requirements.lock").write_text(
        f"{PYTEST_LINES}pubrules=={__version__} \\\n    --hash=sha256:{digest}\n")
    return repo


@when(parsers.parse('the launcher fetches pubrules with GitHub failing and the mirror giving "{content}"'),
      target_fixture="launched")
def launch(tmp_path, repo_dir, mirror, content):
    launcher = repo_dir / "pubrules"
    launcher.write_text(layout.render(layout.templates("utility")["pubrules"], layout.values(_config(mirror))))
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    (bin_dir / "curl").write_text(
        '#!/bin/bash\nout=""; url=""\nwhile [ $# -gt 0 ]; do case "$1" in -o) out=$2; shift 2;; -*) shift;; '
        '*) url=$1; shift;; esac; done\necho "$url" >> "$ASKED"\n'
        'case "$url" in https://github.com/*) exit 22;; esac\nprintf %s "$GIVES" > "$out"\n')
    (bin_dir / "uvx").write_text('#!/bin/bash\necho "$@"\n')
    for tool in ("curl", "uvx"):
        (bin_dir / tool).chmod(0o755)
    cache = tmp_path / f"cache-{content.replace(' ', '-')}"
    asked = tmp_path / "asked"
    done = subprocess.run(["bash", str(launcher), "--version"], capture_output=True, text=True, check=False,
                          env={"PATH": f"{bin_dir}{os.pathsep}/usr/bin:/bin", "XDG_CACHE_HOME": str(cache),
                               "GIVES": content, "ASKED": str(asked)})
    return {"code": done.returncode, "stdout": done.stdout, "stderr": done.stderr, "cache": cache,
            "asked": asked.read_text().split()}


@then("uvx is given the cached wheel")
def uvx_cached(launched, mirror):
    digest = hashlib.sha256(b"the wheel").hexdigest()
    held = launched["cache"] / "pubrules" / "wheels" / digest / PUBRULES_WHEEL
    assert launched["code"] == 0 and launched["stdout"].split() == ["--from", str(held), "pubrules", "--version"], launched
    assert launched["asked"] == [PUBRULES_URL, f"{mirror}/f/{digest}/{PUBRULES_WHEEL}"]


@then(parsers.parse('the launcher stops with "{message}"'))
def launcher_stops(launched, message):
    assert launched["code"] == 1 and message in launched["stderr"], launched


@then(parsers.parse('the file "{path}" runs uvx on this pubrules from PyPI'))
def launcher_plain(pubtest_ctx, path):
    from pubtest.steps.files import at  # noqa: PLC0415
    text = at(pubtest_ctx, path).read_text()
    assert f'exec uvx --from "pubrules=={__version__}" pubrules "$@"' in text, text


def _steps(shipped, workflow):
    data = yaml.safe_load(shipped["workflows"][workflow])
    return [s for job in data["jobs"].values() for s in job.get("steps", [])]


# pubactions' actions, as pubrules' reusable workflows pin them: by a release's
# commit, with the version in a comment, which YAML reads as no part of `uses`.
PUBACTIONS_PIN = re.compile(r"^Sustenaut/pubactions/actions/(?P<name>[\w-]+)@(?P<commit>[0-9a-f]{40})$")
# The same pin in a workflow's text, its version comment included.
PUBACTIONS_TEXT = re.compile(r"Sustenaut/pubactions/actions/(?P<name>[\w-]+)@(?P<ref>[^\s'\"]+)"
                             r"(?:[ \t]+#[ \t]*v(?P<version>[0-9][^\s'\"]*))?")


def _pubactions_pinned(step, name):
    m = PUBACTIONS_PIN.match(step.get("uses", ""))
    assert m and m["name"] == name, step
    return m["commit"]


@then(parsers.parse("every setup step of \"{workflow}\" runs its setup input through pubactions' retry "
                    "at one released commit, with the action's tries and pause"))
def setup_retried(shipped, workflow):
    steps = [s for s in _steps(shipped, workflow) if s.get("name", "").startswith("Set up, tried three times")]
    assert steps, workflow
    for step in steps:
        _pubactions_pinned(step, "retry")
        assert step["with"] == {"run": "${{ inputs.setup }}"}, step
        assert "run" not in step and "env" not in step, step


@then(parsers.parse("every apt step of \"{workflow}\" installs its apt-packages input through pubactions' "
                    "apt-install at one released commit, with the action's default of no recommended packages"))
def apt_by_action(shipped, workflow):
    steps = [s for s in _steps(shipped, workflow) if s.get("if") == "inputs.apt-packages != ''"]
    assert steps, workflow
    for step in steps:
        _pubactions_pinned(step, "apt-install")
        assert step["with"] == {"packages": "${{ inputs.apt-packages }}"}, step
        assert "run" not in step and "env" not in step, step


def _cross_steps(shipped, workflow):
    data = yaml.safe_load(shipped["workflows"][workflow])
    (job,) = [j for j in data["jobs"].values() if any(s.get("id") == "target" for s in j.get("steps", []))]
    steps = job["steps"]
    (at,) = [n for n, s in enumerate(steps) if s.get("id") == "target"]
    return steps[at], steps[at + 1]


@then(parsers.parse("the cross job of \"{workflow}\" installs the packages its target step names through "
                    "pubactions' apt-install at one released commit"))
def cross_by_action(shipped, workflow):
    target, install = _cross_steps(shipped, workflow)
    _pubactions_pinned(install, "apt-install")
    assert install["with"] == {"packages": "${{ steps.target.outputs.packages }}"}, install
    assert install.get("if") == target.get("if"), (target, install)


@then(parsers.re(r'for "(?P<triple>[^"]+)" the target step of "(?P<workflow>[^"]+)" names "(?P<packages>[^"]+)" and sets '
                 r"(?P<linker>\w+) and (?P<runner>\w+)$"))
def cross_target(shipped, workflow, tmp_path, triple, packages, linker, runner):
    target, _ = _cross_steps(shipped, workflow)
    out, env = tmp_path / "output", tmp_path / "env"
    done = subprocess.run(["bash", "-e", "-c", target["run"]], capture_output=True, text=True, check=False,
                          env={**os.environ, "TARGET": triple, "GITHUB_OUTPUT": str(out), "GITHUB_ENV": str(env)})
    assert done.returncode == 0, done
    assert out.read_text() == f"packages={packages}\n"
    assert [line.split("=", 1)[0] for line in env.read_text().splitlines()] == [linker, runner]


@then("no step of pubrules' workflows runs apt-get")
def no_apt_get(shipped):
    for name, data in _workflows(shipped):
        for job in (data.get("jobs") or {}).values():
            for step in job.get("steps") or []:
                assert "apt-get" not in step.get("run", ""), f"{name}: {step}"


def _init_steps(shipped, workflow):
    """The step that reads the provider mirror, and the init step it feeds."""
    steps = _steps(shipped, workflow)
    (at,) = [n for n, s in enumerate(steps) if s.get("name", "").startswith("terraform init, tried three times")]
    return steps[at - 1], steps[at]


@then(parsers.parse("the \"{workflow}\" init step runs pubactions' terraform-init at one released commit in the "
                    "terraform-dir input, with \"{args}\", the action's tries and pause, and the mirror the step "
                    "before it read"))
def init_by_action(shipped, workflow, args):
    mirror, step = _init_steps(shipped, workflow)
    _pubactions_pinned(step, "terraform-init")
    assert step["with"] == {"dir": "${{ inputs.terraform-dir }}", "args": args,
                            "mirror": f"${{{{ steps.{mirror['id']}.outputs.terraform }}}}"}, step
    assert "run" not in step and "env" not in step, step


@then(parsers.re(r'the "(?P<workflow>[^"]+)" mirror step gives "(?P<want>[^"]*)" for (?P<given>.+)$'))
def mirror_step(shipped, tmp_path, workflow, want, given):
    mirror, _ = _init_steps(shipped, workflow)
    # A checkout of its own each time: one scenario runs this step three times.
    work = Path(tempfile.mkdtemp(dir=tmp_path))
    if given != "no pubrules.json":
        (work / "pubrules.json").write_text(given.strip("'"))
    out = work / "output"
    done = subprocess.run(["bash", "--noprofile", "--norc", "-e", "-o", "pipefail", "-c", mirror["run"]],
                          capture_output=True, text=True, check=False, cwd=work,
                          env={**os.environ, "GITHUB_OUTPUT": str(out)})
    assert done.returncode == 0, done
    assert out.read_text() == f"terraform={want}\n", out.read_text()


@then("every use of pubactions' actions in pubrules' workflows pins one commit, with its version")
def pubactions_pins(shipped):
    pins = set()
    for name, text in sorted(shipped["workflows"].items()):
        for m in PUBACTIONS_TEXT.finditer(text):
            assert refs.COMMIT.fullmatch(m["ref"]) and m["version"], \
                f"{name}: pin pubactions' actions by a release's commit, with its version: {m.group(0)}"
            pins.add((m["ref"], m["version"]))
    assert len(pins) == 1, f"pubrules' workflows pin pubactions at {sorted(pins) or 'no commit'}, not one"


@then("no workflow of pubrules' uses an action of pubrules' own, by its repository or by a local path")
def no_own_actions(shipped):
    reusable = 0
    for name, data in _workflows(shipped):
        uses = [u for u in refs.PUBRULES_USE.findall(shipped["workflows"][name]) if "/pubrules/actions/" in u]
        assert not uses, f"{name}: {uses}"
        on = data.get("on", data.get(True))  # YAML 1.1 reads a bare `on` as true
        if "workflow_call" in (on if isinstance(on, (dict, list)) else [on]):
            reusable += 1
            assert not [s for s in _steps(shipped, name) if s.get("uses", "").startswith("./")], name
    assert reusable, "no reusable workflow found"


@given(parsers.parse("pubrules.json's protect block is {block}"))
def protect_block(repo, block):
    path = repo / "pubrules.json"
    config = json.loads(path.read_text())
    config["protect"] = json.loads(block)
    path.write_text(json.dumps(config))


@given(parsers.parse('the workflow "{name}" has the job "{job}" on "{events}"'))
def plain_job(repo, name, job, events):
    path = repo / ".github" / "workflows" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    on = ", ".join(e.strip() for e in events.split(","))
    path.write_text(f"on: [{on}]\njobs:\n  passed:\n    name: {job}\n    runs-on: ubuntu-latest\n"
                    "    steps:\n      - run: true\n")


@given(parsers.parse('the workflow "{name}" calls "{uses}" as "{job}" on "{events}"'))
def calling_job(repo, name, uses, job, events):
    path = repo / ".github" / "workflows" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    on = ", ".join(e.strip() for e in events.split(","))
    path.write_text(f"on: [{on}]\njobs:\n  {job}:\n    uses: {uses}\n")


def _takes_runs_on(shipped, name):
    data = yaml.safe_load(shipped["workflows"][name])
    spec = triggers(data)["workflow_call"]["inputs"]["runs-on"]
    assert spec["type"] == "string" and spec["default"] == "ubuntu-latest", name
    for job_name, job in data["jobs"].items():
        assert job["runs-on"] in ("${{ inputs.runs-on }}", "${{ matrix.os }}"), (name, job_name)


@then("every job workflow pubrules calls, but Rust's test, takes runs-on, ubuntu-latest by default")
def job_workflows_take_runs_on(shipped):
    called = {job.workflow for table in ci.JOBS.values() for job in table.values()
              if not job.matrix} | {"job-tested.yml"}
    for name in sorted(called):
        _takes_runs_on(shipped, name)
    assert all(job.workflow == "job-rust-test.yml"
               for table in ci.JOBS.values() for job in table.values() if job.matrix)


def _all_steps(data):
    for job in (data.get("jobs") or {}).values():
        yield from job.get("steps") or []
    yield from ((data.get("runs") or {}).get("steps") or [])


@then("every upload-artifact and actions/cache step in pubrules' workflows continues on error, within five minutes")
def uploads_non_fatal(shipped):
    found = 0
    for name, data in _workflows(shipped):
        for step in _all_steps(data):
            if re.match(r"actions/(upload-artifact|cache)@", step.get("uses", "")):
                found += 1
                assert step.get("continue-on-error") is True, (name, step)
                assert step.get("timeout-minutes") == 5, (name, step)
    assert found


@then("every cache restore and save in pubrules' cache action continues on error")
def cache_action_non_fatal(shipped):
    steps = [s for s in _all_steps(yaml.safe_load(shipped["actions"]["cache"]))
             if re.match(r"actions/cache/(restore|save)@", s.get("uses", ""))]
    assert len(steps) == 16
    assert all(s.get("continue-on-error") is True for s in steps)


@then("no step that runs a test command continues on error")
def commands_never_continue(shipped):
    for name, data in _workflows(shipped):
        for step in _all_steps(data):
            run = step.get("run", "")
            if "inputs.test" in run or "inputs.browser-test" in run or "make check" in run:
                assert not step.get("continue-on-error"), (name, step)


# A content repository (content.feature): the steps above, and these.

@then(parsers.parse("pubrules.json reads {text}"))
def config_reads(repo, text):
    assert json.loads((repo / "pubrules.json").read_text()) == json.loads(text)


@then("no workflow pubrules writes scans with SonarQube Cloud")
def no_scan(repo):
    for path in sorted((repo / ".github" / "workflows").glob("*.yml")):
        assert "job-sonar.yml" not in path.read_text(), path
        assert "SONAR_TOKEN" not in path.read_text(), path


@given(parsers.parse("a {kind} repository whose protect block is {block}"))
def protected(repo, kind, block):
    (repo / "pubrules.json").write_text(json.dumps({"kind": kind, "protect": json.loads(block)}))


@when("I read its protect entry", target_fixture="entry")
def read_entry(repo):
    return protect.entry("", json.loads((repo / "pubrules.json").read_text()), "pubrules.json")


@then(parsers.parse("its entry has tags {tags} and no release app"))
def entry_tags(entry, tags):
    assert entry["tags"] is (tags == "true"), entry
    assert entry["release_app"] is None, entry


@then(parsers.parse("its entry has tags {tags} and release app {app:d}"))
def entry_app(entry, tags, app):
    assert entry["tags"] is (tags == "true"), entry
    assert entry["release_app"] == app, entry


# pubtest's cassettes in the data repository.


@given(parsers.parse("pubrules.json's pubtest block is '{text}'"))
def pubtest_block(repo, text):
    config = json.loads((repo / "pubrules.json").read_text())
    config["pubtest"] = json.loads(text)
    if isinstance(config["pubtest"], dict) and config["pubtest"].get("cassettes") is True:  # recording reads the recorder app through ./with-secrets
        config.setdefault("bitwarden", {"version": 1, "project": "infra"})
    (repo / "pubrules.json").write_text(json.dumps(config))


@then("every workflow sync wrote is byte for byte the one it writes without the pubtest block")
def same_without_block(repo):
    # Both from the tree as sync left it (its tests/ directory changes the scan's layout).
    config = json.loads((repo / "pubrules.json").read_text())
    written = ci.generated(config, repo)
    del config["pubtest"]
    assert written
    assert written == ci.generated(config, repo)




# The ci.yml sync writes: one job, ci, calling the kind's entry with a plan.

def ci_yml(repo):
    return generated(repo, "ci.yml")


def calling(repo):
    """ci.yml's job that calls the entry."""
    return ci_yml(repo)["jobs"]["ci"]


def the_plan(data):
    return json.loads(data["with"]["plan"])


def entry_name(repo):
    uses = calling(repo)["uses"]
    m = re.fullmatch(rf"{re.escape(refs.OWNER)}/pubrules/\.github/workflows/(?P<name>[\w-]+\.yml)@\S+", uses)
    assert m, uses
    return m["name"]


@pytest.fixture
def parsed_entry():
    return None


def the_entry(repo, parsed_entry):
    """The entry workflow ci.yml calls, as this pubrules ships it."""
    if parsed_entry is not None:
        return parsed_entry
    return yaml.safe_load((WORKFLOWS / entry_name(repo)).read_text())


@when(parsers.parse('I parse the entry "{name}"'), target_fixture="parsed_entry")
def parse_entry(name):
    return yaml.safe_load((WORKFLOWS / name).read_text())


def release_runs(release, event):
    """Whether ci.yml's release job runs on a GitHub event."""
    return f"github.event_name != '{event}'" not in release["if"]


def ran(repo, event):
    """The jobs ci runs on an event: the plan's, the site check, passed and the release."""
    data = ci_yml(repo)
    assert event in triggers(data), (event, list(triggers(data)))
    names = list(the_plan(data["jobs"]["ci"])["on"].get(event, {}))
    if "site" in data["jobs"] and event in ("pull_request", "merge_group"):
        names.append("site")
    names.append("passed")
    release = data["jobs"].get("release")
    if release and release_runs(release, event):
        names.append("release")
    return names


@then(parsers.parse('ci runs on "{events}"'))
def ci_runs_on(repo, events):
    assert list(triggers(ci_yml(repo))) == events.split(", ")


@then(parsers.parse('on "{event}" ci runs the jobs "{expected}"'))
def runs_jobs(repo, event, expected):
    assert ran(repo, event) == expected.split(", ")


@then(parsers.parse('on "{event}" ci runs the "{job}" job'))
def runs_job(repo, event, job):
    assert job in ran(repo, event)


def on(repo, event):
    return the_plan(calling(repo))["on"][event]


@then(parsers.parse('on "{event}" every job runs whatever an earlier run passed'))
def runs_whatever(repo, event):
    planned = on(repo, event)
    assert planned and set(planned.values()) == {ci.RUN}, planned
    assert "tested" not in planned


@then(parsers.parse('on "pull_request" ci asks whether only non-code files changed since a tested tree, and skips every job '
                    'but the scan and the release if so'))
def asks_nocode(repo, parsed_entry):
    planned = on(repo, "pull_request")
    assert next(iter(planned.items())) == ("tested", ci.RUN)
    for name, how in planned.items():
        if name not in ("tested", "sonar", "checks"):
            assert how == ci.UNTESTED, (name, planned)
    assert the_plan(calling(repo))["nocode"] == list(ci.NOCODE)
    assert the_plan(calling(repo))["release"] == ci.RELEASE_ONLY
    tested = the_entry(repo, parsed_entry)["jobs"]["tested"]
    assert tested["with"]["nocode"] == "${{ toJSON(fromJSON(inputs.plan).nocode || fromJSON('[]')) }}"
    assert tested["with"]["release"] == "${{ toJSON(fromJSON(inputs.plan).release || fromJSON('{}')) }}"


@then(parsers.parse('on "{event}" the "{job}" job runs whatever an earlier run passed'))
def job_runs_whatever(repo, event, job):
    assert on(repo, event)[job] == ci.RUN


@then(parsers.parse('on "{event}" the jobs the pull request ran run only when no earlier run passed the commit\'s tree'))
def runs_untested_as_pr(repo, event):
    planned = on(repo, event)
    assert planned["tested"] == ci.RUN
    shared = [name for name in on(repo, "pull_request") if name in planned and name != "tested"]
    assert "test" in shared and "functional" in shared and "gates" in shared
    for name in shared:
        assert planned[name] == ci.UNTESTED, (name, planned)


@then(parsers.parse('on "{event}" the jobs "{names}" run whatever an earlier run passed'))
def jobs_run_whatever(repo, event, names):
    planned = on(repo, event)
    for name in names.split(", "):
        assert planned[name] == ci.RUN, (name, planned)


@then(parsers.parse('on "{event}" ci first asks whether an earlier run of ci.yml passed the commit\'s tree'))
def asks_tested(repo, parsed_entry, event):
    first, how = next(iter(on(repo, event).items()))
    assert (first, how) == ("tested", ci.RUN)
    tested = the_entry(repo, parsed_entry)["jobs"]["tested"]
    assert tested["uses"] == "./.github/workflows/job-tested.yml"
    assert tested["with"]["workflow"] == ".github/workflows/ci.yml"
    assert tested["permissions"] == {"actions": "read", "contents": "read"}
    assert tested["if"] == f"{ci.ON}.tested == '{ci.RUN}'"


@then(parsers.parse('on "{event}" every job but tested and the scan runs only when no earlier run passed '
                    'the commit\'s tree'))
def runs_untested(repo, event):
    for name, how in on(repo, event).items():
        if name not in ("tested", "sonar"):
            assert how == ci.UNTESTED, (name, how)


@then(parsers.parse('on "push" the scan runs either way, reading the coverage of the run that ran the tests'))
def scan_either_way(repo, parsed_entry):
    planned = on(repo, "push")
    assert planned.get("sonar") == ci.SCAN, planned
    sonar = the_entry(repo, parsed_entry)["jobs"]["sonar"]
    assert sonar["with"]["coverage-run"] == (
        f"${{{{ {ci.ON}.sonar == '{ci.SCAN}' && needs.tested.outputs.run-id || '' }}}}")
    assert sonar["permissions"] == {"actions": "read", "contents": "read", "pull-requests": "read"}


@then(parsers.parse('on "merge_group" ci never scans'))
def never_scans_queued(repo):
    assert "sonar" not in on(repo, "merge_group")


@then(parsers.parse('on "pull_request" ci scans'))
def scans_pull_requests(repo):
    assert on(repo, "pull_request").get("sonar") in (ci.RUN, ci.SCAN)


@then("the release runs after ci passed, on pull requests, in the merge queue and on main")
def release_after_ci(repo):
    release = ci_yml(repo)["jobs"].get("release")
    if release is None:  # a service has no release
        return
    assert release["needs"] == "ci"
    assert release["if"].startswith("${{ !cancelled() && needs.ci.result == 'success'"), release["if"]
    assert all(release_runs(release, e) for e in ("pull_request", "merge_group", "push"))


@then(parsers.parse('ci calls the entry "{name}"'))
def calls_entry(repo, name):
    assert entry_name(repo) == name


@then(parsers.parse('ci runs on the schedule "{cron}"'))
def scheduled(repo, cron):
    found = triggers(ci_yml(repo))
    assert found["schedule"] == [{"cron": cron}]
    assert "workflow_dispatch" in found


@then(parsers.parse('the plan gives the "{job}" job the targets "{targets}"'))
def plan_targets(repo, job, targets):
    assert the_plan(calling(repo))["required"][job] == targets


@then(parsers.parse('ci gives the entry "{key}" "{value}"'))
def gives_entry(repo, key, value):
    assert calling(repo)["with"][key] == value


@then(parsers.parse('ci gives the entry no "{key}"'))
def gives_entry_no(repo, key):
    assert key not in calling(repo)["with"]


@then(parsers.parse('ci passes the entry "{secret}" as "{value}"'))
def passes_entry(repo, secret, value):
    assert calling(repo)["secrets"][secret] == value


@then("ci passes the entry no secrets")
def passes_entry_none(repo):
    assert "secrets" not in calling(repo)


@then(parsers.parse('the entry\'s "{job}" job needs "{needs}"'))
def entry_needs(repo, parsed_entry, job, needs):
    assert the_entry(repo, parsed_entry)["jobs"][job]["needs"] == needs.split(", ")


@then(parsers.parse('the entry\'s "{job}" job calls "{workflow}"'))
def entry_calls(repo, parsed_entry, job, workflow):
    assert the_entry(repo, parsed_entry)["jobs"][job]["uses"] == f"./.github/workflows/{workflow}"


@then(parsers.parse('the entry gives its "{job}" job no "{key}"'))
def entry_gives_no(repo, parsed_entry, job, key):
    assert key not in the_entry(repo, parsed_entry)["jobs"][job].get("with", {})


@then(parsers.parse('the entry gives its "{job}" job "{key}" "{value}"'))
def entry_gives(repo, parsed_entry, job, key, value):
    assert the_entry(repo, parsed_entry)["jobs"][job]["with"][key] == value


@then(parsers.parse('the entry takes "{name}", "{default}" by default'))
def entry_default(repo, parsed_entry, name, default):
    inputs = triggers(the_entry(repo, parsed_entry))["workflow_call"]["inputs"]
    assert inputs[name]["default"] == default


@then(parsers.parse('ci calls pubrel\'s release workflow at "{version}" with "{key}" "{value}"'))
def release(repo, version, key, value):
    job = ci_yml(repo)["jobs"]["release"]
    # By tag only when pubrel's tags could not be read; by commit otherwise.
    pubrel = re.escape(f"{refs.OWNER}/pubrel/.github/workflows/release.yml@")
    assert re.fullmatch(rf"{pubrel}([0-9a-f]{{40}}|v{re.escape(version)})", job["uses"]), job["uses"]
    text = (repo / ".github" / "workflows" / "ci.yml").read_text()
    assert re.search(rf"release\.yml@(v|[0-9a-f]{{40}} # v){re.escape(version)}\n", text)
    assert job["with"]["pubrel-version"] == f"v{version}"
    assert job["with"][key] == value
    assert job["needs"] == "ci"


APP_SECRETS = {"RELEASE_APP_CLIENT_ID": "${{ secrets.RELEASE_APP_CLIENT_ID || vars.RELEASE_APP_CLIENT_ID }}",
               "RELEASE_APP_KEY": "${{ secrets.RELEASE_APP_KEY }}"}
APP_ID_SECRETS = {"RELEASE_APP_ID": "${{ secrets.RELEASE_APP_ID }}",
                  "RELEASE_APP_KEY": "${{ secrets.RELEASE_APP_KEY }}"}
GIVEN = {"the app's client id and key": APP_SECRETS, "the app's id and key": APP_ID_SECRETS}


@then("ci calls the repository's own release workflow")
def local_release(repo):
    job = ci_yml(repo)["jobs"]["release"]
    assert job["uses"] == "./.github/workflows/release.yml"
    assert job["needs"] == "ci"
    assert "with" not in job
    assert job["permissions"] == {"contents": "write", "id-token": "write"}
    assert job["secrets"] == APP_SECRETS


@then("ci has no release")
def no_release(repo):
    assert "release" not in ci_yml(repo)["jobs"]


@then("ci's release is given no engine")
def no_engine(repo):
    assert not {"engine", "app-environment"} & set(ci_yml(repo)["jobs"]["release"].get("with", {}))


@then(parsers.re(r'ci\'s release is given the engine "(?P<engine>[^"]+)"(?: and the environment "(?P<environment>[^"]+)")?$'))
def engine_given(repo, engine, environment):
    given = ci_yml(repo)["jobs"]["release"]["with"]
    assert (given["engine"], given.get("app-environment")) == (engine, environment), given


@then(parsers.re(r"ci's release may write contents(?P<token> and ask for an OIDC token)?$"))
def release_may(repo, token):
    assert ci_yml(repo)["jobs"]["release"]["permissions"] == {
        "contents": "write", **({"id-token": "write"} if token else {})}


@then(parsers.re(r"ci's release is given (?!no engine|the engine)(?P<given>.+)$"))
def release_given(repo, given):
    release = ci_yml(repo)["jobs"]["release"]
    if given == "no runner":
        assert "runs-on" not in release.get("with", {}), release
    elif given == "no secrets":
        assert "secrets" not in release, release
    else:
        assert release["secrets"] == GIVEN[given], release


@then(parsers.parse('ci\'s job calling the entry is "ci", so the entry\'s passed reads "ci / passed"'))
def check_names(repo, parsed_entry):
    job = calling(repo)
    assert "name" not in job
    assert "name" not in the_entry(repo, parsed_entry)["jobs"]["passed"]
    assert ci_yml(repo)["name"] == "ci"


@then(parsers.parse('ci\'s release job is "release", so pubrel\'s reads "release / release"'))
def release_name(repo):
    assert "name" not in ci_yml(repo)["jobs"]["release"]


@then("ci.yml reads contents alone, and its job calling the entry reads actions, contents and pull requests")
def least_permissions(repo):
    assert ci_yml(repo)["permissions"] == {"contents": "read"}
    assert calling(repo)["permissions"] == {"actions": "read", "contents": "read", "pull-requests": "read"}


@then("ci's release alone writes contents")
def release_writes(repo):
    for name, job in ci_yml(repo)["jobs"].items():
        writes = (job.get("permissions") or {}).get("contents") == "write"
        assert writes == (name == "release"), name
    assert ci_yml(repo)["jobs"]["release"]["permissions"] == {"contents": "write"}


@then("on a pull request a new run cancels the one in progress, and on any other event no run is cancelled or replaced")
def concurrency(repo):
    # A group of its own for every run but a pull request's: GitHub keeps
    # one run waiting per group, and would cancel any other waiting one.
    assert ci_yml(repo)["concurrency"] == {
        "group": "${{ github.event_name == 'pull_request' && format('ci-pr-{0}', github.event.pull_request.number)"
                 " || format('ci-{0}', github.run_id) }}",
        "cancel-in-progress": "${{ github.event_name == 'pull_request' }}"}


@given(parsers.parse('the per-event workflows "{names}" an earlier pubrules wrote'))
def per_event(repo, names):
    folder = repo / ".github" / "workflows"
    folder.mkdir(parents=True, exist_ok=True)
    for name in names.split(", "):
        (folder / name).write_text(f"{ci.HEADER}name: {name[:-4]}\n")


@then(parsers.parse('"{path}" pins pubrules once'))
def pins_once(repo, path):
    calls = re.findall(r"uses: \S+/pubrules/\S+", (repo / path).read_text())
    assert len(calls) == 1, calls


# The site check, beside the entry.

@then(parsers.parse('ci checks the site in "{folder}" after running "{build}", deploying nothing, '
                    'on pull requests and in the merge queue'))
def site_checked(repo, folder, build):
    data = ci_yml(repo)
    job = data["jobs"]["site"]
    assert job["name"] == "ci / site"
    assert job["if"] == "github.event_name == 'pull_request' || github.event_name == 'merge_group'"
    steps = job["steps"]
    assert steps[0]["uses"].startswith("actions/checkout@")
    runs = [s["run"] for s in steps if "run" in s]
    assert runs == ([] if build == "nothing" else [build]), runs
    action = steps[-1]
    # The deploy-static the repository's deploy workflow pins, as it pins it.
    assert action["uses"] == "Sustenaut/pubhost/actions/deploy-static@2196c741d3de6c92c6035c42435c6e517c8ba0ce", action["uses"]
    assert "deploy-static@2196c741d3de6c92c6035c42435c6e517c8ba0ce # v0.1.0\n" in (
        repo / ".github" / "workflows" / "ci.yml").read_text()
    assert action["with"]["dir"] == folder
    assert action["with"]["check-only"] == "true"
    assert not set(action["with"]) & {"deploy-key", "cloudflare-api-token"}


def entry_passes(entry, results, plan, event, tested="false", before="{}"):
    """Whether the entry's passed job passes, on what its needs gave."""
    (step,) = entry["jobs"]["passed"]["steps"]
    return subprocess.run(["bash", "-e", "-c", step["run"]], capture_output=True, check=False, env={
        **os.environ, "RESULTS": json.dumps(results), "BEFORE": before, "PLAN": json.dumps(plan),
        "EVENT": event, "TESTED": tested}).returncode == 0


@then("ci's passed takes the site check's result")
def passed_takes_site(repo, parsed_entry):
    job = calling(repo)
    assert job["needs"] == "site"
    assert job["if"] == "${{ !cancelled() }}"
    assert job["with"]["before"] == "${{ toJSON(needs) }}"
    entry = the_entry(repo, parsed_entry)
    plan = the_plan(job)
    every = {name: {"result": "success"} for name in entry["jobs"]["passed"]["needs"]}
    assert entry_passes(entry, every, plan, "pull_request", before=json.dumps({"site": {"result": "success"}}))
    assert not entry_passes(entry, every, plan, "pull_request", before=json.dumps({"site": {"result": "failure"}}))
    assert entry_passes(entry, every, plan, "push", before=json.dumps({"site": {"result": "skipped"}}))


@then(parsers.parse('ci\'s site check is given "{key}" "{value}"'))
def site_given(repo, key, value):
    assert ci_yml(repo)["jobs"]["site"]["steps"][-1]["with"][key] == value


@then("ci has no site job")
def no_site(repo):
    assert "site" not in ci_yml(repo)["jobs"]
    assert "needs" not in calling(repo)


# pubrules' own ci.yml.

@then("it calls python-ci.yml from its own checkout, with a plan")
def own_entry(own):
    job = own["jobs"]["ci"]
    assert job["uses"] == "./.github/workflows/python-ci.yml"
    assert set(the_plan(job)["on"]) == {"pull_request", "merge_group", "push"}
    assert job["with"]["sync-check"] is False


@then("in the merge queue and on a push to main it skips the tests an earlier run passed on the same tree")
def own_shortcut(own):
    plan = the_plan(own["jobs"]["ci"])
    for event in ("merge_group", "push"):
        first, *rest = plan["on"][event].items()
        assert first == ("tested", ci.RUN), event
        assert all(how == ci.UNTESTED for name, how in rest if name != "sonar"), (event, rest)
    assert "needs.ci.result == 'success'" in own["jobs"]["release"]["if"]


@then("it scans on pull requests and pushes to main, never in the merge queue")
def own_scan(own):
    plan = the_plan(own["jobs"]["ci"])
    assert plan["on"]["pull_request"]["sonar"] == ci.SCAN
    assert plan["on"]["push"]["sonar"] == ci.SCAN
    assert "sonar" not in plan["on"]["merge_group"]


# Runners, by the plan.

@then("the plan gives no job a runner, so each runs on ubuntu-latest")
def no_runner(repo):
    assert "runs-on" not in the_plan(calling(repo))


@then(parsers.re(r'the plan runs every job but (?P<exempt>.+) on "(?P<label>[^"]+)"'))
def every_job_runs_on(repo, exempt, label):
    skipped = set() if exempt == "none" else set(exempt.split(" and "))
    plan = the_plan(calling(repo))
    runners = plan.get("runs-on", {})
    names = {"tested", "passed", *(n for jobs_ in plan["on"].values() for n in jobs_)}
    for name in names:
        assert runners.get(name) == (None if name in skipped else label), (name, runners)


@then(parsers.parse('the plan runs the "{job}" job on "{label}"'))
def job_runs_on(repo, job, label):
    assert the_plan(calling(repo))["runs-on"][job] == label


@then(parsers.parse('the plan gives the "{job}" job no runner'))
def plan_no_runner(repo, job):
    assert job not in the_plan(calling(repo)).get("runs-on", {})


@then("every entry gives each job but Rust's test the runner the plan names, ubuntu-latest by default")
def entries_runners(shipped):
    for kind, name in ci.ENTRY.items():
        data = yaml.safe_load(shipped["workflows"][name])
        for job_name, job in data["jobs"].items():
            wanted = ci.entry_runner(job_name)
            if job_name == "passed":
                assert job["runs-on"] == wanted, name
            elif job_name in ci.JOBS[kind] and ci.JOBS[kind][job_name].matrix:
                assert "runs-on" not in job.get("with", {}), (name, job_name)
            else:
                assert job["with"]["runs-on"] == wanted, (name, job_name)


# CI_RUNS_ON: the switch the plan gives the entry.

def _names(text):
    return [n.strip().strip('"') for n in re.split(r",| and | or ", text) if n.strip()]


@then(parsers.re(r'the plan lets CI_RUNS_ON move (?P<jobs>.+) among "(?P<allow>[^"]+)"'))
def plan_switches(repo, jobs, allow):
    switch = the_plan(calling(repo))["switch"]
    for name in _names(jobs):
        assert name in switch["jobs"], (name, switch)
    assert switch["allow"] == [a.strip() for a in allow.split(",")], switch


@then(parsers.re(r'the plan does not let CI_RUNS_ON move (?P<jobs>.+)$'))
def plan_keeps(repo, jobs):
    switch = the_plan(calling(repo))["switch"]
    for name in _names(jobs):
        assert name not in switch["jobs"], (name, switch)


@then("the plan lets CI_RUNS_ON move no job")
def plan_no_switch(repo):
    assert "switch" not in the_plan(calling(repo))


def _evaluate(expression, plan, variable):
    """GitHub's reading of the entry's runs-on expression, for the forms it
    takes: (contains(A, 'x') && contains(B, vars.V) && vars.V) || L || 'd'."""
    m = re.fullmatch(r"\$\{\{ \(contains\(fromJSON\(inputs\.plan\)\.switch\.jobs, '(?P<job>[\w-]+)'\) "
                     r"&& contains\(fromJSON\(inputs\.plan\)\.switch\.allow, vars\.CI_RUNS_ON\) "
                     r"&& vars\.CI_RUNS_ON\) \|\| fromJSON\(inputs\.plan\)\.runs-on\.(?P<same>[\w-]+) "
                     r"\|\| 'ubuntu-latest' \}\}", expression)
    assert m and m["job"] == m["same"], expression
    switch = plan.get("switch") or {}
    if m["job"] in switch.get("jobs", []) and variable in switch.get("allow", []) and variable:
        return variable
    return plan.get("runs-on", {}).get(m["job"]) or "ubuntu-latest"


@when(parsers.parse('the "{job}" job starts with CI_RUNS_ON "{value}"'), target_fixture="started")
@when(parsers.parse('the "{job}" job starts with CI_RUNS_ON ""'), target_fixture="started")
def job_starts(repo, job, value=""):
    entry = yaml.safe_load((Path(ci.__file__).parents[2] / ".github" / "workflows" / entry_name(repo)).read_text())
    return _evaluate(entry["jobs"][job]["with"]["runs-on"], the_plan(calling(repo)), value.strip())


@then(parsers.parse('the job runs on "{runner}"'))
def job_ran_on(started, runner):
    assert started == runner, started


@given(parsers.parse('the repository\'s own workflow "{name}" runs on "{label}"'))
def own_workflow(repo, name, label):
    path = repo / ".github" / "workflows" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"on: {{ push: {{ branches: [main] }} }}\njobs:\n  deploy:\n    runs-on: {label}\n"
                    "    steps:\n      - run: make deploy\n")


@given(parsers.parse('the repository\'s own workflow "{name}" has the job "{job}" whose runs-on is written as:'))
def own_workflow_written(repo, name, job, docstring):
    path = repo / ".github" / "workflows" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    body = docstring.replace("\\n", "\n")
    steps = "" if "uses:" in body else "    steps:\n      - run: make deploy\n"
    path.write_text(f"on: {{ push: {{ branches: [main] }} }}\njobs:\n  {job}:\n    {body}\n{steps}")


# The scan, and pubtest's data repository.

@then("no workflow that runs in the merge queue scans there")
def no_queue_scan(repo):
    assert "sonar" not in on(repo, "merge_group")
    assert not protect.reported(repo, "merge_group")[2]


@then("no workflow pubrules writes scans with SonarQube Cloud")
def no_scan(repo):
    for path in sorted((repo / ".github" / "workflows").glob("*.yml")):
        assert "SONAR_TOKEN" not in path.read_text(), path
    assert all("sonar" not in jobs_ for jobs_ in the_plan(calling(repo))["on"].values())


DATA_SECRETS = {"DATA_APP_CLIENT_ID": "${{ secrets.DATA_APP_CLIENT_ID || vars.DATA_APP_CLIENT_ID }}",
                "DATA_APP_KEY": "${{ secrets.DATA_APP_KEY }}"}


@then("ci gives the entry data-repo, and passes it the data reader app's client id and key by name")
def gives_data(repo):
    job = calling(repo)
    assert job["with"]["data-repo"] is True
    assert DATA_SECRETS.items() <= job["secrets"].items(), job


@then(parsers.parse('the entry hands data-repo to the jobs "{names}" alone'))
def hands_data(repo, parsed_entry, names):
    found = {name for name, job in the_entry(repo, parsed_entry)["jobs"].items()
             if job.get("with", {}).get("data-repo") == "${{ inputs.data-repo }}"}
    assert found == set(names.split(", ")), found


@then(parsers.re(r'the entry passes its "(?P<job>[^"]+)" job (?P<secrets>.+) by name$'))
def entry_secrets(repo, parsed_entry, job, secrets):
    names = re.findall(r'"([A-Z_]+)"', secrets)
    given = the_entry(repo, parsed_entry)["jobs"][job]["secrets"]
    assert given == {n: f"${{{{ secrets.{n} }}}}" for n in names}, given


@then("in ci.yml no job but the release is passed the release app's secrets")
def app_only_release(repo):
    for job, spec in ci_yml(repo)["jobs"].items():
        if job != "release":
            assert not {"RELEASE_APP_ID", "RELEASE_APP_KEY", "RELEASE_APP_CLIENT_ID"} & set(spec.get("secrets", {})), job


@then(parsers.parse('ci gives the entry "{key}" the number {value:d}'))
def gives_entry_number(repo, key, value):
    assert calling(repo)["with"][key] == value


@then(parsers.parse('the entry takes "{name}", {default:d} by default'))
def entry_default_number(repo, parsed_entry, name, default):
    inputs = triggers(the_entry(repo, parsed_entry))["workflow_call"]["inputs"]
    assert inputs[name]["default"] == default and inputs[name]["type"] == "number"


@then("the tests job checks out as deep as its fetch-depth input, 1 by default")
def tests_checkout_depth():
    job = yaml.safe_load((WORKFLOWS / "job-service-tests.yml").read_text())
    inputs = triggers(job)["workflow_call"]["inputs"]
    assert inputs["fetch-depth"]["default"] == 1 and inputs["fetch-depth"]["type"] == "number"
    checkout = next(s for s in job["jobs"]["tests"]["steps"] if str(s.get("uses", "")).startswith("actions/checkout"))
    assert checkout["with"]["fetch-depth"] == "${{ inputs.fetch-depth }}"


@then(parsers.parse('ci grants the entry the permissions "{permissions}"'))
def ci_grants(repo, permissions):
    granted = calling(repo)["permissions"]
    assert granted == dict(p.split(": ") for p in permissions.split(", ")), granted


@then(parsers.parse('the entry grants its "{job}" job the permissions "{permissions}"'))
def entry_grants(repo, parsed_entry, job, permissions):
    granted = the_entry(repo, parsed_entry)["jobs"][job]["permissions"]
    assert granted == dict(p.split(": ") for p in permissions.split(", ")), granted


@when("I look for the runners its workflows name literally", target_fixture="literal")
def look_for_literal(repo):
    from pubrules.ci import literal_runners  # noqa: PLC0415
    return literal_runners(repo, json.loads((repo / "pubrules.json").read_text()), set())


@then("none is found")
def none_found(literal):
    assert literal == []
