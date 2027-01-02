"""Steps for `pubrules protect`: the ruleset itself, and the command against GitHub as each
scenario declares it, recorded in the test org and replayed from the scenario's cassette.

A scenario's Givens build each repository's world (integrations.testing.github's schema: its
pubrules.json, settings and rulesets), declared before the first When (`declare_worlds`, which
conftest's step hook calls; github_worlds.py). What protect asked GitHub is read from the cassette (pubtest's
`asked` and `wrote_nothing`). Where GitHub must answer otherwise than it does for the test org
(a 403, a 422 with its reasons), the answer is a fault on that call. What the test org can't
hold (an Enterprise Cloud or Team plan, a personal account) is a cassette written by hand."""

from __future__ import annotations

import json
import subprocess

import pytest
from github_worlds import recorded, usually, world, written
from pubtest.steps.integrations import asked, tape, wrote_nothing
from pytest_bdd import given, parsers, scenarios, then, when

from pubrules import protect


@pytest.fixture(autouse=True)
def scanning_and_graph_on(ctx):
    """A repository protect meets already has secret scanning, push protection and its dependency
    graph on, unless a Given says otherwise; a new one in the test org has them off."""
    usually(ctx, vulnerability_alerts=True,
            security_and_analysis={"secret_scanning": "enabled", "secret_scanning_push_protection": "enabled"})

scenarios("protect.feature")


def _checks(text):
    return [c.strip() for c in text.split(",")]


@when(parsers.re(r'I build the ruleset requiring "(?P<checks>[^"]+)"'
                 r'(?P<queue>, without the merge queue)?$'), target_fixture="built")
def build(checks, queue):
    return protect.ruleset(_checks(checks), not queue)


def _rule(built, kind):
    return next(r for r in built["rules"] if r["type"] == kind)


@then("it targets the default branch and nobody may bypass it")
def default_branch(built):
    assert built["target"] == "branch" and built["enforcement"] == "active"
    assert built["conditions"]["ref_name"]["include"] == ["~DEFAULT_BRANCH"]
    assert built["bypass_actors"] == []


@then("it blocks deleting and force-pushing the branch")
def blocks(built):
    _rule(built, "deletion")
    _rule(built, "non_fast_forward")


@then("it takes changes only by pull request, with no approval needed")
def by_pull_request(built):
    assert _rule(built, "pull_request")["parameters"]["required_approving_review_count"] == 0


@then("a pull request lands only as a merge commit, never squashed or rebased")
def by_merge_commit(built):
    # An audit names a commit of its pull request; a squash or rebase would leave it out of main.
    assert _rule(built, "pull_request")["parameters"]["allowed_merge_methods"] == ["merge"]


@then(parsers.parse('it requires "{a}" from GitHub Actions and "{b}" from SonarCloud'))
def requires(built, a, b):
    checks = _rule(built, "required_status_checks")["parameters"]["required_status_checks"]
    assert checks == [{"context": a, "integration_id": 15368},
                      {"context": b, "integration_id": 12526}]


@then("it requires a branch to be up to date with main before it merges")
def strict(built):
    # So the run on main after a merge repeats the pull request's, on the
    # same tree, and tagging a release needs no tests of its own.
    params = _rule(built, "required_status_checks")["parameters"]
    assert params["strict_required_status_checks_policy"] is True


@then("it merges through the merge queue, by merge commit, without asking the branch to be up to date")
def queued(built):
    # The queue tests the pull request merged into main as main will hold
    # it, which is what an up-to-date branch gave, without updating one.
    params = _rule(built, "merge_queue")["parameters"]
    assert params["merge_method"] == "MERGE" and params["grouping_strategy"] == "ALLGREEN"
    assert params["min_entries_to_merge"] == 1
    checks = _rule(built, "required_status_checks")["parameters"]
    assert checks["strict_required_status_checks_policy"] is False


@then("it has no merge queue")
def no_queue(built):
    assert "merge_queue" not in {r["type"] for r in built["rules"]}


# The release app a recorded scenario names: the test org's recorder app, installed in
# SustenautTest, since GitHub takes as a ruleset's bypass actor only an app installed there.
APP = 5925482


@when(parsers.parse("I build the tag ruleset for the release app {app}"), target_fixture="built")
def build_tags(app):
    try:
        return protect.tag_ruleset(json.loads(app.replace("None", "null")))
    except ValueError as refused:
        return refused


@then(parsers.parse('it is refused because no "release_app" is named'))
def tags_refused(built):
    assert isinstance(built, ValueError) and 'no "release_app" is named' in str(built), built


@then(parsers.parse('it targets the tags "{pattern}"'))
def tags(built, pattern):
    assert built["target"] == "tag" and built["enforcement"] == "active"
    assert built["conditions"]["ref_name"]["include"] == [pattern]


@then("it blocks creating, moving and deleting them")
def blocks_tags(built):
    assert {r["type"] for r in built["rules"]} == {"creation", "update", "deletion"}


@then(parsers.parse("only app {app:d} may bypass it"))
def app_bypass(built, app):
    assert built["bypass_actors"] == [
        {"actor_id": app, "actor_type": "Integration", "bypass_mode": "always"}]


def _block(checks, setting):
    block = {"checks": _checks(checks)}
    if setting == "without tags":
        block["tags"] = False
    if setting == "without the merge queue":
        block["queue"] = False
    if setting == "with auto-merge":
        block |= {"tags": False, "auto_merge": True}
    if block.get("tags", True):
        block["release_app"] = APP
    return {"kind": "service", "protect": block}


def _file(ctx, slug, text):
    world(ctx, slug).setdefault("files", {})["pubrules.json"] = text


@given(parsers.re(r'"(?P<slug>[^"]+)"\'s pubrules.json on GitHub requires "(?P<checks>[^"]+)"'
                  r'(?:, (?P<setting>without tags|without the merge queue|with auto-merge))?$'))
def remote_config(ctx, slug, checks, setting):
    _file(ctx, slug, json.dumps(_block(checks, setting)))


@given(parsers.re(r'the working directory is a clone of "(?P<slug>[^"]+)" whose pubrules.json '
                  r'requires "(?P<checks>[^"]+)"(?:, (?P<setting>without tags))?$'))
def local_config(ctx, repo, slug, checks, setting):
    """Its origin is the https URL of the repository as the code under test calls it (the test
    org's while recording, which takes no SSH remote), set once SLUG is declared."""
    (repo / "pubrules.json").write_text(json.dumps(_block(checks, setting)))
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    recorded(ctx, slug, lambda name: subprocess.run(
        ["git", "-C", str(repo), "remote", "add", "origin", f"https://github.com/{name}.git"], check=True))


@given("its pubrules.json has no protect block")
def no_block(repo):
    (repo / "pubrules.json").write_text(json.dumps({"kind": "service"}))


@given(parsers.parse("its pubrules.json's protect block is {block}"))
def raw_block(repo, block):
    (repo / "pubrules.json").write_text(json.dumps({"kind": "service", "protect": json.loads(block)}))


@given(parsers.parse('its pubrules.json is "{text}"'))
def raw_local(repo, text):
    (repo / "pubrules.json").write_text(text)


@given(parsers.re(r'"(?P<slug>[^"]+)"\'s pubrules.json on GitHub is "(?P<text>.*)"$'))
def raw_remote(ctx, slug, text):
    _file(ctx, slug, text)


@given(parsers.parse('GitHub has no ruleset in "{slug}"'))
def no_ruleset(ctx, slug):
    world(ctx, slug)["rulesets"] = []


def _with_tag_ruleset(ctx, slug, ruleset):
    """The ruleset and pubrules' tag ruleset, which the recorder app bypasses."""
    world(ctx, slug)["rulesets"] = [ruleset, protect.tag_ruleset(APP)]


@given(parsers.parse('GitHub has the ruleset "{name}" in "{slug}" requiring "{checks}"'))
def has_ruleset(ctx, name, slug, checks):
    _with_tag_ruleset(ctx, slug, {**protect.ruleset(_checks(checks)), "name": name})


@given(parsers.parse('GitHub has pubrules\' ruleset in "{slug}" requiring "{checks}"'))
def has_pubrules_ruleset(ctx, slug, checks):
    _with_tag_ruleset(ctx, slug, protect.ruleset(_checks(checks)))


@given(parsers.parse('GitHub has pubrules\' ruleset in "{slug}" requiring "{checks}", '
                     'without the merge queue'))
def has_unqueued_ruleset(ctx, slug, checks):
    _with_tag_ruleset(ctx, slug, protect.ruleset(_checks(checks), False))


@given(parsers.parse('GitHub has only main\'s ruleset in "{slug}" requiring "{checks}"'))
def has_main_only(ctx, slug, checks):
    world(ctx, slug)["rulesets"] = [protect.ruleset(_checks(checks))]


def _validation_failed(reason):
    return json.dumps({"message": "Validation Failed", "errors": [reason]})


@given(parsers.parse('GitHub rejects the ruleset for "{slug}" because "{reason}"'))
def rejects(ctx, slug, reason):
    tape(ctx).fault("github", "status 422", nth="first", where=f"POST repos/{slug}/rulesets",
                    body=_validation_failed(reason))


@given(parsers.parse('GitHub rejects the tag ruleset for "{slug}" because "{reason}"'))
def rejects_tags(ctx, slug, reason):
    # main's ruleset is sent first, the tags' second.
    tape(ctx).fault("github", "status 422", nth="2", where=f"POST repos/{slug}/rulesets",
                    body=_validation_failed(reason))


@given(parsers.parse('"{slug}" is a {visibility} repository of an organization on the "{plan}" plan'))
def org_repo(ctx, slug, visibility, plan):
    world(ctx, slug)["settings"]["visibility"] = visibility
    if visibility == "private" or plan != "free":
        written(ctx, slug)


@given(parsers.re(r'"(?P<slug>[^"]+)" (?P<on>allows|does not allow) auto-merge$'))
def auto_merge_setting(ctx, slug, on):
    world(ctx, slug)["settings"]["allow_auto_merge"] = on == "allows"


@given(parsers.parse('the token can\'t read "{slug}"\'s security settings'))
def unreadable_settings(ctx, slug):
    """A token without Administration read: the recorder app has it, so the cassette is written."""
    written(ctx, slug)


@given(parsers.parse('"{slug}" is a public repository of a personal account'))
def user_repo(ctx, slug):
    written(ctx, slug)


@given(parsers.parse('GitHub refuses to give "{slug}"\'s pubrules.json'))
def refuses_file(ctx, slug):
    tape(ctx).fault("github", "status 403", where=f"GET repos/{slug}/contents/pubrules.json",
                    body=json.dumps({"message": "Resource not accessible by integration"}))


@given(parsers.parse('GitHub refuses the merge queue in "{slug}"'))
def refuses_queue(ctx, slug):
    tape(ctx).fault("github", "status 422", nth="first", where=f"POST repos/{slug}/rulesets",
                    body=_validation_failed("Invalid rule 'merge_queue': "))


@given(parsers.parse('GitHub refuses to change rulesets in "{slug}"'))
def refuses(ctx, slug):
    body = json.dumps({"message": "Resource not accessible by integration"})
    for method in ("POST", "PUT"):
        tape(ctx).fault("github", "status 403", where=f"{method} repos/{slug}/rulesets*", body=body)


def _sent(ctx, request, target):
    return [c for c in asked(ctx, "github", request) if (c["body"] or (None, {}))[1].get("target") == target]


@then(parsers.re(r'GitHub was sent the ruleset for "(?P<slug>[^"]+)" requiring "(?P<checks>[^"]+)"'
                 r'(?:, replacing "(?P<old>[^"]+)")?(?P<queue>, without the merge queue)?$'))
def sent_ruleset(ctx, slug, checks, old, queue):
    request = f"PUT repos/{slug}/rulesets/*" if old else f"POST repos/{slug}/rulesets"
    sent = _sent(ctx, request, "branch")
    assert sent, f"GitHub was sent no {request} for main"
    assert sent[-1]["body"][1] == protect.ruleset(_checks(checks), not queue)


@then(parsers.parse('GitHub was sent no ruleset for "{slug}"'))
def sent_no_ruleset(ctx, slug):
    assert not asked(ctx, "github", f"POST repos/{slug}/rulesets")


@then(parsers.parse('GitHub was sent the tag ruleset for "{slug}"'))
def sent_tags(ctx, slug):
    (call,) = _sent(ctx, f"POST repos/{slug}/rulesets", "tag")
    assert call["body"][1] == protect.tag_ruleset(APP)


@then(parsers.parse("GitHub was sent a tag ruleset only app {app:d} may bypass"))
def sent_app_tags(ctx, app):
    (call,) = _sent(ctx, "POST repos/*/rulesets", "tag")
    assert call["body"][1]["bypass_actors"] == [
        {"actor_id": app, "actor_type": "Integration", "bypass_mode": "always"}]


@then("it prints nothing about a release app")
def no_app_note(result):
    out = result.stdout.decode() if isinstance(result.stdout, bytes) else result.stdout
    assert "release_app" not in out, out


@then("GitHub was sent no tag ruleset")
def sent_no_tags(ctx):
    assert _sent(ctx, "POST repos/*/rulesets", "tag") == []


@then("GitHub was sent nothing")
def sent_nothing(ctx):
    wrote_nothing(ctx, "github")


@then(parsers.parse('GitHub was asked to allow auto-merge in "{slug}"'))
def sent_auto_merge(ctx, slug):
    (call,) = asked(ctx, "github", f"PATCH repos/{slug}")
    assert call["body"][1] == {"allow_auto_merge": True}


@then("it prints nothing about a repository admin")
def no_admin_hint(result):
    out = result.stdout.decode() if isinstance(result.stdout, bytes) else result.stdout
    assert "repository admin" not in out, out


@then("it prints nothing about a merge queue")
def no_queue_note(result):
    out = result.stdout.decode() if isinstance(result.stdout, bytes) else result.stdout
    assert "merge queue" not in out and "merge_queue" not in out, out


@then("it prints nothing about auto-merge")
def no_auto_merge_note(result):
    out = result.stdout.decode() if isinstance(result.stdout, bytes) else result.stdout
    assert "auto-merge" not in out, out


@given("pubrules' ruleset as a read-only token sees it, with no bypass_actors", target_fixture="seen")
def read_only_ruleset():
    have = protect.ruleset(["ci / passed"])
    del have["bypass_actors"]
    return have


@given("pubrules' ruleset, with a bypass actor added", target_fixture="seen")
def bypassed_ruleset():
    return {**protect.ruleset(["ci / passed"]), "bypass_actors": [{"actor_id": 1}]}


@when("I compare it with pubrules' ruleset", target_fixture="found")
def compare(seen):
    return protect.differences(protect.ruleset(["ci / passed"]), seen)


@then("it finds no difference")
def no_difference(found):
    assert found == []


@then("it reports the bypass actors")
def bypass_reported(found):
    assert any(line.startswith("bypass_actors is") for line in found)


@given(parsers.parse('"{slug}" has secret scanning "{scanning}" and push protection "{push}"'))
def scanning_settings(ctx, slug, scanning, push):
    world(ctx, slug)["settings"]["security_and_analysis"] = {
        "secret_scanning": scanning, "secret_scanning_push_protection": push}


@given(parsers.parse('"{slug}"\'s pubrules.json on GitHub says secret_scanning is false, requiring "{check}"'))
def opt_out(ctx, slug, check):
    _file(ctx, slug, json.dumps({"kind": "utility", "protect": {"checks": [check], "secret_scanning": False, "release_app": APP}}))


def _turned_on(ctx, slug):
    return [sorted(c["body"][1]["security_and_analysis"]) for c in asked(ctx, "github", f"PATCH repos/{slug}")
            if "security_and_analysis" in c["body"][1]]


@then(parsers.re(r'GitHub was asked to turn on "(?P<names>[^"]+)" in "(?P<slug>[^"]+)"'))
def turned_on(ctx, names, slug):
    assert _turned_on(ctx, slug) == [names.split(", ")]


@then(parsers.parse('GitHub was asked to turn on nothing in "{slug}"'))
def turned_on_nothing(ctx, slug):
    assert _turned_on(ctx, slug) == []


@given(parsers.parse('"{slug}" has its dependency graph off'))
def graph_off(ctx, slug):
    world(ctx, slug)["settings"]["vulnerability_alerts"] = False


@then(parsers.parse('GitHub was asked to turn on the dependency graph in "{slug}"'))
def graph_turned_on(ctx, slug):
    assert asked(ctx, "github", f"PUT repos/{slug}/vulnerability-alerts")


@then(parsers.parse('GitHub was not asked to turn on the dependency graph in "{slug}"'))
def graph_not_turned_on(ctx, slug):
    assert not asked(ctx, "github", f"PUT repos/{slug}/vulnerability-alerts")
