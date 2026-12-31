"""Steps for the jobs a person can start: `pubrules jobs`, and pubrules.api.repository_jobs."""

from __future__ import annotations

import json

import pytest
from pytest_bdd import given, parsers, scenarios, then, when

from pubrules import crates, jobs, publishing, wheel
from pubrules.api import repository_jobs

scenarios("jobs.feature")

RECORDS = {"publishing": {"version": 1, "tenants": [{"name": "kept", "private": True}, {"name": "shown", "private": False}],
                          "publishers": ["pub:sha2-256:" + "a" * 52]}}
WRITTEN = {"wheel.yml": lambda: wheel.render({"pypi": True}, []),
           "crates.yml": lambda: crates.render({"crates_io": True}, None),
           "make-public.yml": lambda: publishing.caller(RECORDS, "example-org", "0" * 40)}
CHANGES = {
    "the repository's own": lambda text: text.removeprefix(wheel.HEADER),
    "not started by hand": lambda text: text.replace("workflow_dispatch:", "workflow_call:"),
    'without the input "version"': lambda text: text.replace("version: {", "release: {", 1),
    "with another input that must be given":
        lambda text: text.replace("    inputs:\n", "    inputs:\n      why: { required: true, type: string }\n", 1),
    "with its version a number": lambda text: text.replace("type: string", "type: number", 1),
    "not YAML": lambda text: text + "\n}{",
}


class Hook:
    """A stand-in for a package's hook, under the name `name`."""

    def __init__(self, name, does):
        self.name, self.value, self.does = name, f"{name}:jobs", does

    def load(self):
        return self.does


def _config(repo, **given):
    path = repo / "pubrules.json"
    path.write_text(json.dumps((json.loads(path.read_text()) if path.is_file() else {"kind": "utility"}) | given))


def _workflow(repo, name, text):
    path = repo / ".github" / "workflows" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def _ingest(repo, inputs):
    _config(repo, jobs={"ingest": {"workflow": ".github/workflows/ingest.yml", "title": "Run the ingest",
                                   "help": "Fetches what is new.", "care": "changes", "inputs": inputs}})


@pytest.fixture
def hooks(monkeypatch):
    installed = [Hook("pubrules", jobs.jobs)]
    monkeypatch.setattr("pubrules.hooks.entry_points", lambda group: installed if group == "sustenaut.jobs" else [])
    return installed


@given("a repository whose jobs are pubrules' own and no other package's")
def repository(repo, hooks):
    _config(repo)


@given(parsers.parse('its workflow "{name}" is the one pubrules writes'))
def written(repo, name):
    _workflow(repo, name, WRITTEN[name]())


@given(parsers.parse('its workflow "{name}" is the one pubrules writes, but {changed}'))
def changed_workflow(repo, name, changed):
    before = WRITTEN[name]()
    after = CHANGES[changed](before)
    assert after != before
    _workflow(repo, name, after)


@given(parsers.parse("its workflow \"{name}\" starts on '{on}'"))
def starts_on(repo, name, on):
    _workflow(repo, name, f"on: {on}\njobs: {{}}\n")


@given('its workflow "ingest.yml" takes a stage, and whether to build again')
def takes_a_stage(repo):
    _workflow(repo, "ingest.yml", "on:\n  workflow_dispatch:\n    inputs:\n"
                                  "      stage: { type: choice, options: ['', load, merge], default: '' }\n"
                                  "      again: { type: boolean, default: false }\njobs: {}\n")


@given('its workflow "ingest.yml" takes a stage as free text')
def takes_text(repo):
    _workflow(repo, "ingest.yml", "on: { workflow_dispatch: { inputs: { stage: { type: string } } } }\njobs: {}\n")


@given(parsers.parse('its jobs block\'s "ingest" asks for both, and calls the empty stage "{words}"'))
def asks_for_both(repo, words):
    _ingest(repo, {"stage": {"values": "options", "label": "First stage", "words": {"": words}},
                   "again": {"values": "options", "label": "Build again"}})


@given('its jobs block\'s "ingest" asks for the stage')
def asks_for_stage(repo):
    _ingest(repo, {"stage": {"values": "options", "label": "First stage"}})


@given('its jobs block\'s "ingest" asks for nothing')
def asks_for_nothing(repo):
    _ingest(repo, {})


@given(parsers.parse("its jobs block is '{block}'"))
def block_is(repo, block):
    _config(repo, jobs=json.loads(block))


@given(parsers.parse('the package "{name}" declares "{job}" of "{workflow}", for "{one}" and for "{other}", '
                     "naming main's commit"))
def declares(hooks, name, job, workflow, one, other):
    hooks.append(Hook(name, lambda config, workflows: [
        jobs.RECORDS | {"id": job, "workflow": f".github/workflows/{workflow}", "about": about,
                        "inputs": {"commit": {"values": "main", "label": "Commit"}}} for about in (one, other)]))


@given(parsers.parse('its workflow "{name}" takes a commit as {commit}, and end_hold as {end}'))
def takes_a_commit(repo, name, commit, end):
    _workflow(repo, name, f"on: {{ workflow_dispatch: {{ inputs: {{ commit: {{ type: {commit} }}, "
                          f"end_hold: {{ type: {end} }} }} }} }}\njobs: {{}}\n")


def _deploy(job, workflow, inputs, **more):
    return jobs.RECORDS | {"id": job, "workflow": f".github/workflows/{workflow}", "inputs": inputs} | more


RAN = {"commit": {"values": "ran", "label": "Version"}}


@given(parsers.parse('the package "{name}" declares "{back}" of "{workflow}" to a commit that ran, '
                     'and "{on}" with a yes for end_hold'))
def goes_back_and_on(hooks, name, back, on, workflow):
    hooks.append(Hook(name, lambda config, workflows: [
        _deploy(back, workflow, RAN), _deploy(on, workflow, {"end_hold": {"values": "yes", "label": "End the hold"}})]))


@given(parsers.parse('the package "{name}" declares "{job}" of "{workflow}", that may start beside a running one'))
def may_start_beside(hooks, name, job, workflow):
    hooks.append(Hook(name, lambda config, workflows: [_deploy(job, workflow, RAN, beside=True)]))


@given(parsers.parse('the package "{name}" declares "{job}" of "{workflow}", saying nothing of a running one'))
def says_nothing(hooks, name, job, workflow):
    hooks.append(Hook(name, lambda config, workflows: [_deploy(job, workflow, RAN)]))


@given(parsers.parse('the package "{name}" declares a job whose beside is a text'))
def beside_a_text(hooks, name):
    hooks.append(Hook(name, lambda config, workflows: [jobs.WHEEL | {"beside": "yes"}]))


@given(parsers.parse('the package "{name}" fails with ValueError "{message}"'))
def fails(hooks, name, message):
    def broken(config, workflows):
        raise ValueError(message)
    hooks.append(Hook(name, broken))


@given(parsers.parse('the package "{name}" declares a job with no question'))
def no_question(hooks, name):
    hooks.append(Hook(name, lambda config, workflows: [{k: v for k, v in jobs.WHEEL.items() if k != "question"}]))


@given(parsers.parse('the package "{name}" declares a job whose question names "{what}"'))
def names_another(hooks, name, what):
    question = jobs.WHEEL["question"] | {"note": f"It is {what}."}
    hooks.append(Hook(name, lambda config, workflows: [jobs.WHEEL | {"question": question}]))


@given(parsers.parse('the package "{name}" declares pubrules\' "publish-wheel" too'))
def the_same(hooks, name):
    hooks.append(Hook(name, lambda config, workflows: [jobs.WHEEL]))


@when("a service asks for its jobs from the texts alone", target_fixture="asked")
def service_asks(repo):
    return repository_jobs(json.loads((repo / "pubrules.json").read_text()), jobs.texts(repo))


@pytest.fixture
def asked(result):
    return json.loads(result.stdout), []


def _name(job):
    return job["id"] + (f" of {job['about']}" if job["about"] else "")


@then(parsers.parse('the jobs are "{names}"'))
def jobs_are(asked, names):
    assert ", ".join(_name(job) for job in asked[0]) == names


@then("there are no jobs")
def no_jobs(asked):
    assert asked[0] == []


@then(parsers.re(r'"(?P<name>[^"]+)" asks for "(?P<asks>[^"]*)"'))
def asks(asked, name, asks):
    job = next(j for j in asked[0] if _name(j) == name)
    assert ", ".join(f"{i['name']} of {i['values']}" for i in job["inputs"]) == asks


@then(parsers.re(r'"(?P<name>[^"]+)" offers "(?P<labels>[^"]*)" for "(?P<field>[^"]+)", starting at "(?P<start>[^"]*)"'))
def offers(asked, name, labels, field, start):
    job = next(j for j in asked[0] if _name(j) == name)
    given_input = next(i for i in job["inputs"] if i["name"] == field)
    assert ", ".join(o["label"] for o in given_input["options"]) == labels
    assert given_input["start"] == start


@then(parsers.re(r'"(?P<name>[^"]+)" may start beside a run: (?P<may>yes|no)'))
def may_beside(asked, name, may):
    assert next(j for j in asked[0] if _name(j) == name)["beside"] is (may == "yes")


@then(parsers.parse('it is told "{line}"'))
def told(asked, line):
    assert asked[1] == [line]
