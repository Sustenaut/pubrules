"""The GitHub environments a repository's workflows run in, and its release labels: what its
pubrules.json says they are, and GitHub brought to it (`pubrules protect`, protect.py).

GitHub makes an environment by itself, with no rules, when a job names one that is not there. So
one deleted, or made too open, by hand holds nothing back, and nothing says so. Most of what a
repository needs follows from blocks it has:

    crates.crates_io: true   crates-io, from main and the release tags
    wheel.pypi: true         pypi, from main and the release tags
    ci.release.label: true   release-PACKAGE for each package of release.json, from main, once a
                             member of package-release-squad approves; and the label release-PACKAGE
    ci.release.app-environment   that name, from main: what holds the release app's key for when
                             the engine that gives its tokens is broken
    deploy.workflow          server, from main, where that workflow calls pubdeploy's k8s-deploy.yml;
                             another name where the call's `environment` gives one

crates.yml and wheel.yml run on a release's tag, or on main by hand, where they build from the
tag. A deploy block alone says nothing of an environment, so the workflow it names is read; one that
can't be read is said, and then nothing is derived from it. The rest is in the protect block, and an entry there takes the place of the one derived:

    "environments": {"release-wave": {"branches": ["main"], "tags": [],
                                      "reviewers": ["package-release-squad"], "admins_bypass": false}}

`branches` are exact names, and `tags` patterns the tag ruleset keeps (v*), so an environment never
takes just any ref. `reviewers` are teams, by slug. `admins_bypass` is whether an administrator may
skip them. Without it, no administrator may in an environment named release-*, where the squad's
approval is what a release is signed on; any other keeps the setting it has.

An environment is made closed first: its reviewers and that it takes only named refs go in one
call, then the refs it lacks are added, and then those it should not take are removed, each named in
the report. One nobody declares is left as it is, and the report gives its rules, in every
repository that declares one or has a deploy block. Nothing here deletes an environment (its secrets would go with it) or a label, or
approves a deployment. GitHub's names don't distinguish capitals, so neither does the look-up.
Environments a token cannot read are said, and fail a run that was asked to keep them.
"""

from __future__ import annotations

import base64
import json
import re
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any
from urllib.parse import quote

from integrations.calls import Caller, Unavailable
from integrations.clients.gh import GhRefused, gh_api

DEPLOYS = re.compile(r"/pubdeploy/\.github/workflows/k8s-deploy\.yml@")  # the call that deploys
SERVER = "server"  # the environment it runs in, unless its caller names one
SQUAD = "package-release-squad"  # the team that approves releases
KEYS = {"branches", "tags", "reviewers", "admins_bypass"}
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
BRANCH = re.compile(r"[A-Za-z0-9][A-Za-z0-9._/-]*")  # an exact name: none of GitHub's * ? [
TAG = re.compile(r"v[A-Za-z0-9._*-]*")  # what tag-ruleset.json keeps to the release app
TEAM = re.compile(r"[a-z0-9][a-z0-9_-]*")
MOST_REVIEWERS = 6  # GitHub's
RELEASE = "release-"
APP = "release-app"  # holds the release app's key and approves nothing
UPLOADS = {"branches": ["main"], "tags": ["v*"], "reviewers": []}
COLOUR = "0e8a16"
UNSAID = "GitHub does not say whether an administrator may skip its rules"
Ref = tuple[str, str]  # (branch or tag, its name or pattern)


def packages(release_json: dict[str, Any]) -> list[str]:
    """The names of the packages a release.json describes, as pubrel reads it: its
    `packages` list, or the file itself as one package."""
    listed = release_json.get("packages")
    entries = listed if isinstance(listed, list) else [release_json]
    return [e["name"] for e in entries if isinstance(e, dict) and isinstance(e.get("name"), str)]


def problems(block: Any, tags: bool) -> list[str]:
    """What is wrong with a protect block's environments, where the release tags are kept
    (`tags`) or not."""
    if not isinstance(block, dict):
        return ['"environments" is an object of environments by name']
    out = []
    folded = [name.casefold() for name in block]
    if twice := sorted(name for name in block if folded.count(name.casefold()) > 1):
        out.append(f'"environments": {", ".join(twice)} are one environment to GitHub, which ignores capitals')
    for name, entry in block.items():
        where = f'"environments": {name}'
        if not NAME.fullmatch(name):
            out.append(f"{where} is not an environment's name")
        if not isinstance(entry, dict) or set(entry) - KEYS:
            out.append(f"{where} is an object of branches, tags, reviewers and admins_bypass")
            continue
        lists = {key: entry.get(key, []) for key in ("branches", "tags", "reviewers")}
        for key, shape, said in (("branches", BRANCH, "exact names, with no pattern"),
                                 ("tags", TAG, "patterns that begin with v, as the release tags do"),
                                 ("reviewers", TEAM, "teams, each by its slug")):
            listed = lists[key]
            if not isinstance(listed, list) or not all(isinstance(v, str) and shape.fullmatch(v) for v in listed):
                out.append(f"{where}'s {key} are {said}")
        if not lists["branches"] and not lists["tags"]:
            out.append(f"{where} names no branch or tag, so any could use it")
        if lists["tags"] and not tags:
            out.append(f'{where} takes tags, which nobody keeps here ("tags": false)')
        if not lists["reviewers"] and name.casefold().startswith(RELEASE) and name.casefold() != APP:
            out.append(f"{where} approves releases, so it names its reviewers")
        if isinstance(lists["reviewers"], list) and len(lists["reviewers"]) > MOST_REVIEWERS:
            out.append(f"{where} has more than {MOST_REVIEWERS} reviewers, GitHub's most")
        if not isinstance(entry.get("admins_bypass", True), bool):
            out.append(f"{where}'s admins_bypass is true or false")
    return out


def given(block: Any) -> dict[str, Any]:
    """A protect block's environments, or none where it has no object of them."""
    found = block.get("environments") if isinstance(block, dict) else None
    return found if isinstance(found, dict) else {}


def _on(config: dict[str, Any], *keys: str) -> bool:
    found: Any = config
    for key in keys:
        found = found.get(key) if isinstance(found, dict) else None
    return found is True


def labelled(config: dict[str, Any]) -> bool:
    """Whether a merged pull request's label releases its package here (ci.release.label)."""
    return _on(config, "ci", "release", "label")


def wanted(config: dict[str, Any], released: list[str],
           deploys: Sequence[str] = ()) -> dict[str, dict[str, Any]]:
    """Each environment a sound pubrules.json says the repository has, with the packages its
    labels release (`released`) and the environments its deploy workflow runs in (`deploys`)."""
    out: dict[str, dict[str, Any]] = {}
    if _on(config, "crates", "crates_io"):
        out["crates-io"] = UPLOADS
    if _on(config, "wheel", "pypi"):
        out["pypi"] = UPLOADS
    release = (config.get("ci") or {}).get("release") if isinstance(config.get("ci"), dict) else None
    key = release.get("app-environment") if isinstance(release, dict) else None
    for name in ([key] if isinstance(key, str) else []) + list(deploys):
        out[name] = {"branches": ["main"], "tags": [], "reviewers": []}
    for package in released:
        out[RELEASE + package] = {"branches": ["main"], "tags": [], "reviewers": [SQUAD]}
    own = given(config.get("protect"))
    replaced = {name.casefold() for name in own}
    out = {name: want for name, want in out.items() if name.casefold() not in replaced} | own
    return {name: {"admins_bypass": False} | want if name.casefold().startswith(RELEASE) else want
            for name, want in sorted(out.items())}


def released(caller: Caller, repo: str) -> list[str]:
    """The packages of the release.json on `repo`'s default branch."""
    found = gh_api(caller, "GET", f"repos/{repo}/contents/release.json", operation="repo-read") or {}
    try:
        return packages(json.loads(base64.b64decode(found["content"])))
    except (AttributeError, KeyError, TypeError, ValueError) as e:
        raise ValueError(f"its release.json can't be read ({e})") from e


def deploy_environments(text: str) -> list[str]:
    """The environments the calls of pubdeploy's k8s-deploy.yml in a workflow deploy in."""
    import yaml  # noqa: PLC0415
    try:
        jobs = list(yaml.safe_load(text)["jobs"].values())
        calls = [job for job in jobs if DEPLOYS.search(str(job.get("uses", "")))]
        names = {str((job.get("with") or {}).get("environment") or SERVER) for job in calls}
    except (AttributeError, KeyError, TypeError, yaml.YAMLError) as e:
        raise ValueError(f"it is no workflow ({type(e).__name__})") from e
    if unknown := sorted(name for name in names if "${{" in name):
        raise ValueError(f"only its run knows the environment {', '.join(unknown)}")
    return sorted(names)


# What k8s-deploy.yml waits for where a call gives no `require` (that input's default).
REQUIRE = "ci ?integrations"


def unnamed_requires(root: Path) -> list[str]:
    """Each call of pubdeploy's k8s-deploy.yml in the repository's workflows whose `require`
    names a workflow the repository has not, so that every deploy would fail. A name that
    starts with ? may be missing; an expression is only known to the run."""
    import yaml  # noqa: PLC0415
    folder = root / ".github" / "workflows"
    found = {}
    for path in sorted([*folder.glob("*.yml"), *folder.glob("*.yaml")]):
        try:
            workflow = yaml.safe_load(path.read_text(encoding="utf-8"))
        except yaml.YAMLError:
            continue
        if isinstance(workflow, dict):
            found[path.relative_to(root).as_posix()] = workflow
    # GitHub names a workflow that gives no name by its path.
    names = {str(workflow.get("name") or rel) for rel, workflow in found.items()}
    out = []
    for rel, workflow in found.items():
        jobs = workflow.get("jobs")
        for job, body in jobs.items() if isinstance(jobs, dict) else []:
            if not isinstance(body, dict) or not DEPLOYS.search(str(body.get("uses", ""))):
                continue
            given = body.get("with")
            require = str(given.get("require", REQUIRE) if isinstance(given, dict) else REQUIRE)
            missing = [] if "${{" in require else [n for n in require.split() if not n.startswith("?") and n not in names]
            if missing:
                out.append(f"{rel}: job {job} deploys once the workflow {' and '.join(missing)} has passed, and the "
                           "repository has no workflow of that name, so every deploy would fail; give the call "
                           f"`require:` with the names of its own ({', '.join(sorted(names))})")
    return out


def deployed(caller: Caller, repo: str, config: dict[str, Any]) -> list[str]:
    """The environments the workflow of `repo`'s deploy block, on its default branch, deploys in."""
    block = config.get("deploy")
    workflow = block.get("workflow") if isinstance(block, dict) else None
    if not isinstance(workflow, str):
        return []
    try:
        found = gh_api(caller, "GET", f"repos/{repo}/contents/.github/workflows/{quote(workflow, safe='')}",
                       operation="repo-read") or {}
        return deploy_environments(base64.b64decode(found["content"]).decode())
    except GhRefused as e:
        why: object = e.detail
    except (KeyError, TypeError, ValueError) as e:
        why = e
    raise ValueError(f"the environment it deploys in is not known, as its {workflow} can't be read: {why}")


def _refs(want: dict[str, Any]) -> set[Ref]:
    return {*(("branch", b) for b in want.get("branches", [])), *(("tag", t) for t in want.get("tags", []))}


def _rule(have: dict[str, Any], kind: str) -> dict[str, Any]:
    return next((r for r in have.get("protection_rules") or [] if r.get("type") == kind), {})


def _reviewers(have: dict[str, Any]) -> set[str]:
    """Who may approve, as GitHub gives them: a team by its slug, a person as "the person LOGIN"."""
    out = set()
    for entry in _rule(have, "required_reviewers").get("reviewers") or []:
        who = entry.get("reviewer") or {}
        out.add(str(who.get("slug")) if entry.get("type") == "Team" else f"the person {who.get('login')}")
    return out


def _named(have: dict[str, Any]) -> bool:
    """Whether it takes only the refs it lists."""
    return bool((have.get("deployment_branch_policy") or {}).get("custom_branch_policies"))


def _differs(want: dict[str, Any], have: dict[str, Any]) -> list[str]:
    """How the environment's own settings differ from `want`: all but the refs it lists."""
    out = []
    teams, who = set(want.get("reviewers", [])), _reviewers(have)
    if teams - who:
        out.append(f"{', '.join(sorted(teams - who))} does not have to approve")
    if who - teams:
        out.append(f"{', '.join(sorted(who - teams))} may approve")
    if _rule(have, "required_reviewers").get("prevent_self_review"):
        out.append("who starts a run may not approve it")
    if minutes := _rule(have, "wait_timer").get("wait_timer"):
        out.append(f"it waits {minutes} minutes")
    if not _named(have):
        out.append("it takes " + ("any protected branch" if have.get("deployment_branch_policy") else "any branch or tag"))
    bypass = have.get("can_admins_bypass")
    if want.get("admins_bypass", bypass) != bypass:
        out.append(UNSAID if bypass is None else f"an administrator {'may' if bypass else 'may not'} skip its rules")
    return out


def _said(refs: set[Ref]) -> str:
    return ", ".join(f"{kind} {name}" for kind, name in sorted(refs))


def _teams(caller: Caller, repo: str, slugs: list[str]) -> list[dict[str, Any]]:
    """The teams as GitHub takes reviewers. Each needs access to the repository, so its id is
    in the repository's own list, which Administration read shows."""
    if not slugs:
        return []
    ids = {t.get("slug"): t.get("id") for t in gh_api(caller, "GET", f"repos/{repo}/teams?per_page=100") or []}
    if lacking := [s for s in slugs if s not in ids]:
        raise ValueError(f"the team {', '.join(lacking)} has no access to the repository, so it can't approve")
    return [{"type": "Team", "id": ids[s]} for s in slugs]


def _policies(caller: Caller, at: str) -> dict[Ref, Any]:
    """The refs the environment at `at` lists, each with its id."""
    found = gh_api(caller, "GET", f"{at}/deployment-branch-policies?per_page=100") or {}
    return {(p.get("type") or "branch", p.get("name")): p.get("id") for p in found.get("branch_policies") or []}


def _refs_differ(refs: set[Ref], listed: dict[Ref, Any]) -> list[str]:
    lacking, extra = refs - set(listed), set(listed) - refs
    return ([f"it does not take {_said(lacking)}"] if lacking else []) + (
        [f"it also takes {_said(extra)}"] if extra else [])


def _put_back(caller: Caller, repo: str, at: str, want: dict[str, Any], bypass: bool, settings: bool,
              listed: dict[Ref, Any] | None, differs: list[str]) -> None:
    """Send what differs: the `settings` first, where they do, which close it. `listed` is None
    where it did not take only named refs: any it still lists count again from then on, so they
    are read once it is closed, and those it should not take are added to `differs`."""
    if settings:
        gh_api(caller, "PUT", at, {
            "wait_timer": 0, "prevent_self_review": False, "can_admins_bypass": bypass,
            "reviewers": _teams(caller, repo, want.get("reviewers", [])),
            "deployment_branch_policy": {"protected_branches": False, "custom_branch_policies": True}})
    refs = _refs(want)
    if listed is None:
        listed = _policies(caller, at)
        if left := set(listed) - refs:
            differs.append(f"it still listed {_said(left)}")
    for kind, ref in sorted(refs - set(listed)):
        gh_api(caller, "POST", f"{at}/deployment-branch-policies", {"name": ref, "type": kind})
    for ref in sorted(set(listed) - refs):
        gh_api(caller, "DELETE", f"{at}/deployment-branch-policies/{listed[ref]}")


def environment(caller: Caller, repo: str, name: str, want: dict[str, Any], have: dict[str, Any] | None,
                write: bool) -> tuple[list[str], bool]:
    """Bring one environment to `want`, or with `write` false only say how it differs; its
    report lines, and whether it still differs."""
    said = f"{repo}: environment {name}"
    if have is None and not write:
        return [f"{said} is not there, so GitHub makes it with no rules when a job names it"], True
    made, have = have is None, have or {}
    at = f"repos/{repo}/environments/{quote(have.get('name') or name, safe='')}"
    differs = [] if made else _differs(want, have)
    settings = made or bool(differs)
    listed = _policies(caller, at) if _named(have) else None
    if listed is not None:
        differs += _refs_differ(_refs(want), listed)
    bypass = want.get("admins_bypass", have.get("can_admins_bypass", True))
    note = "; an administrator may skip its reviewers" if want.get("reviewers") and bypass else ""
    if not made and "can_admins_bypass" not in have:
        note = f"; {UNSAID}"
    if not made and not differs:
        return [f"{said} up to date{note}"], False
    if not write:
        return [f"{said} differs from what {repo} declares{note}", *(f"  {d}" for d in differs)], True
    failed = []
    try:
        _put_back(caller, repo, at, want, bypass, settings, listed, differs)
    except (GhRefused, Unavailable, ValueError) as e:
        failed = [f"{said} is not, or only partly, put back", _refusal(repo, e)]
    was = [f"  was: {d}" for d in differs]
    if failed:
        return [*failed, *was], True
    if made:
        return [f"{said} created, for {_said(_refs(want))}{note}", *was,
                "  it holds no secret: send any it should have again (./pubsec)"], False
    return [f"{said} put back{note}", *was], False


def undeclared(caller: Caller, repo: str, have: dict[str, Any]) -> tuple[list[str], bool]:
    """What an environment nobody declares lets through, so that a declaration can be written
    from the report. It is left as it is."""
    named = _named(have)
    listed = set(_policies(caller, f"repos/{repo}/environments/{quote(str(have['name']), safe='')}")) if named else set()
    rules = [d for d in _differs({}, have) if d != UNSAID]
    if named:
        rules.insert(0, f"it takes {_said(listed) or 'no ref'}")
    if _reviewers(have) and have.get("can_admins_bypass"):
        rules.append("an administrator may skip its reviewers")
    return [f"{repo}: also has the environment {have['name']}, which its pubrules.json does not declare",
            *(f"  {rule}" for rule in rules)], False


def label(caller: Caller, repo: str, name: str, write: bool) -> tuple[list[str], bool]:
    """Make the label where it is missing; its colour and text stay as they are. A token
    without Issues write says so, and that fails nothing."""
    said = f"{repo}: label {name}"
    try:
        gh_api(caller, "GET", f"repos/{repo}/labels/{quote(name, safe='')}")
        return [f"{said} is there"], False
    except GhRefused as e:
        if e.status == 403:
            return [f"{said} not readable; reading it needs Issues read"], False
        if e.status != 404:
            raise
    if not write:
        return [f"{said} is not there, so no pull request can ask for that release"], True
    try:
        gh_api(caller, "POST", f"repos/{repo}/labels", {
            "name": name, "color": COLOUR, "description": f"Merging releases {name.removeprefix(RELEASE)}, once approved"})
    except GhRefused as e:
        if e.status not in (403, 404):
            raise
        return [f"{repo}: warning: the label {name} is still missing: making it needs Issues write"], False
    return [f"{said} created"], False


def _refusal(repo: str, e: Exception) -> str:
    """The report's line for a call that failed."""
    if isinstance(e, GhRefused):
        return f"{repo}: {e.detail}"
    return f"{repo}: GitHub could not be asked: {e}" if isinstance(e, Unavailable) else f"{repo}: {e}"


def _attempt(step, repo: str) -> tuple[list[str], bool]:
    """One step, a refusal as its failed line, so the others are still reported."""
    try:
        return step()
    except (GhRefused, Unavailable, ValueError) as e:
        return [_refusal(repo, e)], True


def bring(caller: Caller, repo: str, config: dict[str, Any], write: bool,
          keep: bool | None = None) -> tuple[list[str], bool]:
    """Bring `repo`'s environments and release labels to its pubrules.json, or with `write`
    false only say how they differ; the report's lines, and whether one still differs. With
    `keep`, which `write` is unless given, environments that can't be read count as differing:
    nobody would be keeping them."""
    keep = write if keep is None else keep
    found: list[str] = []
    lines: list[str] = []
    bad = False
    deploys: list[str] = []

    def read(into: list[str], names: Callable[[], list[str]]) -> None:
        nonlocal lines, bad
        def step() -> tuple[list[str], bool]:
            into.extend(names())
            return [], False
        more, wrong = _attempt(step, repo)
        lines, bad = lines + more, bad or wrong
    if labelled(config):
        read(found, lambda: released(caller, repo))
    read(deploys, lambda: deployed(caller, repo, config))
    want = wanted(config, found, deploys)
    if not want and not config.get("deploy"):
        return lines, bad
    keep = keep and bool(want)
    try:
        listed = gh_api(caller, "GET", f"repos/{repo}/environments?per_page=100") or {}
    except (GhRefused, Unavailable) as e:
        if isinstance(e, GhRefused) and e.status in (403, 404):
            return [*lines, f"{repo}: environments not readable; reading them needs Actions read"], bad or keep
        return [*lines, _refusal(repo, e)], bad or bool(want)
    have = {str(e.get("name")).casefold(): e for e in listed.get("environments") or []}
    steps = [lambda name=name: environment(caller, repo, name, want[name], have.get(name.casefold()), write)
             for name in want]
    steps += [lambda package=package: label(caller, repo, RELEASE + package, write) for package in found]
    for step in steps:
        more, wrong = _attempt(step, repo)
        lines, bad = lines + more, bad or wrong
    protect = config.get("protect")
    if isinstance(protect, dict) and protect.get("tags") is False:
        lines += [f'{repo}: environment {name} takes release tags, which nobody keeps here ("tags": false)'
                  for name in want if want[name].get("tags")]
    for name in sorted(set(have) - {name.casefold() for name in want}):
        lines += _attempt(lambda name=name: undeclared(caller, repo, have[name]), repo)[0]
    return lines, bad
