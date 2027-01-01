"""Steps for wheel.feature: the wheel workflow pubrules writes from pubrules.json's
wheel block."""

from __future__ import annotations

import json

import yaml
from pytest_bdd import given, parsers, scenarios, then

scenarios("wheel.feature")

WHEEL = ".github/workflows/wheel.yml"

# What a wheel.yml of a repository's own did, as the ones pubrules replaces did.
OWN = {
    "uploads to PyPI": "      - uses: pypa/gh-action-pypi-publish@v1\n",
    "attaches it only": "          gh release upload \"v$version\" \"dist/$wheel\"\n",
    "uploads to PyPI, writing its commit to src/demo/release-commit":
        "          git rev-parse HEAD > src/demo/release-commit\n      - uses: pypa/gh-action-pypi-publish@v1\n",
}


@given(parsers.parse("a Python package whose ci block is '{text}'"))
def python_package(repo, text):
    (repo / "tests").mkdir(exist_ok=True)  # where sync puts the suite, which ci.yml's layout reads
    (repo / "pyproject.toml").write_text('[project]\nname = "demo"\nversion = "0.1.0"\n\n[tool.coverage.run]\npatch = ["subprocess"]\nparallel = true\n')
    (repo / "pubrules.json").write_text(json.dumps({"kind": "utility", "ci": json.loads(text)}, indent=2) + "\n")


@given(parsers.parse("pubrules.json's wheel block is '{text}'"))
def wheel_block(repo, text):
    config = json.loads((repo / "pubrules.json").read_text())
    config["wheel"] = json.loads(text)
    (repo / "pubrules.json").write_text(json.dumps(config, indent=2) + "\n")


@given(parsers.parse("a wheel.yml of its own that {does}"))
def own_wheel(repo, does):
    path = repo / WHEEL
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("name: wheel\non:\n  workflow_run:\n    workflows: [ci]\n    types: [completed]\njobs:\n"
                    "  wheel:\n    runs-on: ubuntu-latest\n    steps:\n      - run: |\n" + OWN[does])


@then(parsers.parse("pubrules.json's wheel block is '{text}'"))
def block_is(repo, text):
    got = json.loads((repo / "pubrules.json").read_text()).get("wheel")
    assert got == json.loads(text), got


@then("pubrules.json has no wheel block")
def no_block(repo):
    assert "wheel" not in json.loads((repo / "pubrules.json").read_text())


def workflow(repo) -> dict:
    data = yaml.safe_load((repo / WHEEL).read_text())
    data["on"] = data.pop(True, data.get("on"))
    return data


@then(parsers.parse('wheel.yml starts on "{events}" alone'))
def starts_on(repo, events):
    assert sorted(workflow(repo)["on"]) == sorted(events.split(", ")), workflow(repo)["on"]
    assert workflow(repo)["on"]["release"] == {"types": ["published"]}


@then(parsers.parse('wheel.yml\'s wheel job checks out "{ref}"'))
def checks_out(repo, ref):
    steps = workflow(repo)["jobs"]["wheel"]["steps"]
    checkouts = [s for s in steps if str(s.get("uses", "")).startswith("actions/checkout@")]
    assert [s["with"]["ref"] for s in checkouts] == [ref], checkouts


@then(parsers.re(r'wheel.yml\'s wheel job runs on "(?P<wheel>.+)", its pypi job on "(?P<pypi>.+)"$'))
def runs_on(repo, wheel, pypi):
    jobs = workflow(repo)["jobs"]
    assert (jobs["wheel"]["runs-on"], jobs["pypi"]["runs-on"]) == (wheel, pypi), jobs


@then("wheel.yml has no pypi job")
def no_pypi(repo):
    assert list(workflow(repo)["jobs"]) == ["wheel"], list(workflow(repo)["jobs"])


@then(parsers.parse('wheel.yml\'s permissions are "{top}", its wheel job\'s "{job}"'))
def permissions(repo, top, job):
    data = workflow(repo)
    shown = lambda p: ", ".join(f"{k}: {v}" for k, v in p.items())  # noqa: E731
    assert shown(data["permissions"]) == top and shown(data["jobs"]["wheel"]["permissions"]) == job, data


@then(parsers.parse('wheel.yml\'s pypi job\'s permissions are "{perms}", in the environment "{environment}"'))
def pypi_job(repo, perms, environment):
    job = workflow(repo)["jobs"]["pypi"]
    assert ", ".join(f"{k}: {v}" for k, v in job["permissions"].items()) == perms, job
    assert job["environment"] == environment and job["needs"] == "wheel", job


@then(parsers.re(r'wheel.yml says nothing of (?P<words>(?:"[^"]+"(?:, )?)+)'))
def says_nothing(repo, words):
    text = (repo / WHEEL).read_text()
    for word in json.loads(f"[{words}]"):
        assert word not in text, word


@then("wheel.yml's checkout keeps no credentials")
def no_credentials(repo):
    steps = workflow(repo)["jobs"]["wheel"]["steps"]
    assert all(s["with"]["persist-credentials"] is False for s in steps
               if str(s.get("uses", "")).startswith("actions/checkout@")), steps


@then(parsers.parse('integrations.json declares "{path}" under "{first}" and "{second}"'))
def declares(repo, path, first, second):
    uses = {u["plugin"]: u["paths"] for u in json.loads((repo / "integrations.json").read_text())["uses"]}
    assert path in uses.get(first, []) and path in uses.get(second, []), uses


@given(parsers.parse("pubrules.json's protect block is '{text}'"))
def protect_block(repo, text):
    config = json.loads((repo / "pubrules.json").read_text())
    config["protect"] = json.loads(text)
    (repo / "pubrules.json").write_text(json.dumps(config, indent=2) + "\n")


@then(parsers.parse('wheel.yml\'s wheel job runs, in order, "{first}", "{second}", then its checkout'))
def in_order(repo, first, second):
    steps = workflow(repo)["jobs"]["wheel"]["steps"]
    names = [s.get("name") or s["uses"].split("@")[0] for s in steps]
    assert names[:3] == [first, second, "actions/checkout"], names


@then(parsers.parse('the step "{name}" runs in bash and asks GitHub to compare the default branch with the tag, '
                    'building only when it is "{one}" or "{other}"'))
def compares(repo, name, one, other):
    step = next(s for s in workflow(repo)["jobs"]["wheel"]["steps"] if s.get("name") == name)
    assert step["shell"] == "bash", step
    assert 'compare/$branch...$TAG' in step["run"] and f"{one}|{other}) ;;" in step["run"], step["run"]
    assert all(s["shell"] == "bash" for s in workflow(repo)["jobs"]["wheel"]["steps"][:2])
