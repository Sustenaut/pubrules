"""Steps for environments.py: what a pubrules.json declares, and GitHub brought to it. What
GitHub has, each Given says, and the scenario's cassette holds: they are written by hand (each
says how to record it), as the test org has no release squad, and its worlds no tag policies."""

from __future__ import annotations

import json
from fnmatch import fnmatchcase

import pytest
from github_worlds import written
from pubtest.steps.integrations import tape, wrote_nothing
from pytest_bdd import given, parsers, scenarios, then, when

from pubrules import environments, protect

scenarios("environments.feature")


@when(parsers.re(r"I read the environments of a pubrules\.json '(?P<config>.*)', whose labels release \"(?P<packages>.*)\"$"),
      target_fixture="declared")
def read_config(config, packages):
    return environments.wanted(json.loads(config), packages.split())


@then(parsers.parse("they are '{expected}'"))
def are(declared, expected):
    assert declared == json.loads(expected)


@when(parsers.parse("I read the deploy environments of a workflow '{workflow}'"), target_fixture="refused")
def read_workflow(workflow):
    with pytest.raises(ValueError) as error:
        environments.deploy_environments(workflow)
    return [str(error.value)]


@when(parsers.parse("I read the protect block's environments '{block}'"), target_fixture="refused")
def read_block(block):
    return environments.problems(json.loads(block), True)


@when(parsers.parse("I read the protect block of a \"{kind}\" repository '{block}'"), target_fixture="refused")
def read_protect_block(kind, block):
    with pytest.raises(ValueError) as error:
        protect.entry("o/site", {"kind": kind, "protect": json.loads(block)}, "its pubrules.json")
    return [str(error.value)]


@then(parsers.re(r'(?:they are|it is) refused because "(?P<reason>.*)"$'))
def is_refused(refused, reason):
    assert any(reason in problem for problem in refused), refused


@then("they are sound")
def are_sound(refused):
    assert refused == []


@given(parsers.re(r'GitHub\'s environment "[^"]+" in "(?P<slug>[^"]+)" .*'))
@given(parsers.re(r'a token that can\'t read "(?P<slug>[^"]+)"\'s environments$'))
@given(parsers.re(r'"(?P<slug>[^"]+)"\'s deploy workflow .*'))
@given(parsers.re(r'"(?P<slug>[^"]+)" (?:has (?:no environments|its release environment|the environments)|is protected),? (?!and GitHub fails).*'))
def github_has(ctx, slug):
    """As the cassette's answers say."""
    written(ctx, slug)


class Ordered:
    """A Caller that keeps its writes in the order they were made, which a cassette answers in
    any, and the teams GitHub listed."""

    def __init__(self, caller):
        self.caller, self.writes, self.teams = caller, [], []

    def run(self, plugin, operation, argv, **given):
        if argv[3] != "GET":
            self.writes.append((f"{argv[3]} {argv[6]}", json.loads(given["input"]) if given.get("input") else None))
        result = self.caller.run(plugin, operation, argv, **given)
        if "/teams?" in argv[6]:
            self.teams = result.json()
        return result


@given(parsers.parse('"{slug}" has its release environment, and GitHub fails when asked for its label'))
def label_fails(ctx, slug):
    written(ctx, slug)
    tape(ctx).fault("github", "status 500", where=f"GET repos/{slug}/labels/*", body='{"message": "Server Error"}')


@when(parsers.re(r"I (?P<how>bring|report how) \"(?P<slug>[^\"]+)\" (?:to|differs from) '(?P<config>.*)'$"),
      target_fixture="brought")
def bring(how, slug, config):
    caller = Ordered(protect.github_caller())
    lines, differs = environments.bring(caller, slug, json.loads(config), how == "bring")
    return {"lines": lines, "differs": differs, "writes": caller.writes, "teams": caller.teams}


@then("every environment and label is as declared")
def as_declared(brought):
    assert not brought["differs"], "\n".join(brought["lines"])


@then("an environment or a label is not as declared")
def not_as_declared(brought):
    assert brought["differs"], "\n".join(brought["lines"])


@then(parsers.re(r'the report says "(?P<text>.*)"$'))
def report_says(brought, text):
    assert any(text in line for line in brought["lines"]), "\n".join(brought["lines"])


@then(parsers.re(r'the report does not say "(?P<text>.*)"$'))
def report_omits(brought, text):
    assert not any(text in line for line in brought["lines"]), "\n".join(brought["lines"])


@then("GitHub was sent nothing")
def sent_nothing(ctx):
    wrote_nothing(ctx, "github")


@then("GitHub was sent, in order:")
def sent_in_order(brought, datatable):
    wanted, sent = [row[0] for row in datatable[1:]], [request for request, _ in brought["writes"]]
    assert len(sent) == len(wanted) and all(map(fnmatchcase, sent, wanted)), sent


def _put(brought):
    (body,) = [body for request, body in brought["writes"] if request.startswith("PUT ")]
    return body


@then(parsers.re(r'the environment was sent with only named refs and the reviewers "(?P<teams>.*)"$'))
def sent_environment(brought, teams):
    body = _put(brought)
    assert body["deployment_branch_policy"] == {"protected_branches": False, "custom_branch_policies": True}
    squad = [t["id"] for t in brought["teams"] if t["slug"] in teams.split()]
    assert body["reviewers"] == [{"type": "Team", "id": i} for i in squad] and len(squad) == len(teams.split())
    assert (body["wait_timer"], body["prevent_self_review"]) == (0, False)


@then(parsers.re(r'administrators skipping its rules was sent as "(?P<value>true|false)"(?:, as it was)?$'))
def sent_bypass(brought, value):
    assert _put(brought)["can_admins_bypass"] is (value == "true")
