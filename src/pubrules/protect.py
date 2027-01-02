"""`pubrules protect`: pubrules' rulesets on every repository: one on the
default branch, and one on the release tags.

`ruleset.json` is the ruleset every pub* repository's main carries: no
deletion, no force push, changes only by pull request (no approval needed,
since one person owns them), merged by GitHub's merge queue once the
required checks pass on the queue's merge of the pull request into main,
and nobody may bypass it, and it ships with the wheel. A pull request lands
as a merge commit only: a squash or GitHub's rebase replaces its commits, and
an audit names the commit it judged, which must stay in main's history. The queue tests the
tree main will hold, so a pull request need not be up to date with main.
GitHub offers a merge queue only to an organization's public repositories
(and Enterprise Cloud's private ones), so a repository without one, `"queue":
false` in its entry or `--no-queue`, goes without the queue and instead
merges only after the checks pass on a branch up to date with main. pubrules
reads each repository's owner and visibility (and, for a private one, its
organization's plan) and leaves the queue out by itself where GitHub has
none, saying so; should GitHub still refuse the merge_queue rule, it tries
once more without it. Either way, what merges was tested on the latest main. Which
repositories carry it comes from a repos file, or from the repositories named on the
command line, and the checks each requires from its own pubrules.json, or `--require CHECK`.

`tag-ruleset.json`, also in the wheel, keeps the release tags (`v*`) to
CI: nobody may create, move or delete one but the repository's release app,
whose token `pubrel tag` uses once a release pull request merges. GitHub
refuses the GitHub Actions app as a bypass actor, so a repository whose tags
are kept names its release app with `"release_app": ID` in its protect block
(or `--release-app ID` with `--require`), and protect refuses a block that keeps
tags without one. A hand-pushed tag cannot release code that CI did not pass. A
repository that releases no tags goes without it: `"tags": false` in its block, or
`--no-tags`; a content repository's protect block defaults to `"tags": false`, and
refuses `"tags": true` and `release_app`.

A repository says how it is protected in its own pubrules.json:
`"protect": {"checks": [...], "tags": false, "queue": false, "auto_merge": true,
"release_app": 12345}` (`tags` and `queue` default to true). `auto_merge` is the repository's
"Allow auto-merge" setting, which lets a pull request merge by itself once
the ruleset's checks pass: true turns it on, false off, and without it
protect leaves the setting as it is. It loosens nothing, since the ruleset
still decides what may merge.
Each public repository also gets secret scanning and push protection turned on,
unless its block says `"secret_scanning": false`; a private one isn't touched, since
those need GitHub Advanced Security there. Every repository, a private one
too, gets its dependency graph and Dependabot alerts turned on, which are free
on every plan, which the review job's dependency review needs, and which GitHub
leaves off on a new repository. Nothing here ever turns them off.
A repository with no pubrules.json on its default branch yet gets these settings
all the same, since the pull request that brings the file can't pass its review job
without them; its rulesets and environments wait for the file.
The environments its workflows run in and its release labels (environments.py) are
reported, and brought to what its pubrules.json says only with `--environments`.
`pubrules protect OWNER/NAME` reads it from GitHub, and `pubrules protect` with no
repositories reads `./pubrules.json`, for the repository `origin` points at.

`pubrules protect [REPO...]` creates each ruleset in each repository, or
updates the one already on its default branch or its release tags,
renaming it, so a repository never carries two. It calls the GitHub API through `gh`, by integrations.clients.gh, which
must be signed in as someone who administers the repositories.
`pubrules protect --check` changes nothing: it prints how each repository
differs, and fails when one does. `--repos FILE` reads a repos file (repos.py): the
repositories it marks to protect, each with the checks its own pubrules.json says.
"""

from __future__ import annotations

import base64
import json
import re
import subprocess
from importlib import resources
from pathlib import Path
from typing import Any

from integrations.calls import Caller, Unavailable
from integrations.clients.gh import GhRefused, gh_api

from . import environments
from .repos import REPO, read
from .stopped import Settings, Usage

# The app that reports a check. Every other check is a GitHub Actions job.
GITHUB_ACTIONS = 15368
# The release app a repository of this owner gets when its entry names no
# `release_app`, with a warning, until every one of them does.
APPS = {"SonarCloud Code Analysis": 12526}

OWN = "pubrules.json"


def base(name: str = "ruleset.json") -> dict:
    """One of pubrules' rulesets; the default branch's is without its checks."""
    return json.loads(resources.files("pubrules").joinpath(name).read_text(encoding="utf-8"))


NO_RELEASE_APP = ('tags are kept but no "release_app" is named: GitHub takes no other bypass for '
                  'the tag ruleset, so name the app whose token pushes release tags, or set '
                  '"tags": false')


def tag_ruleset(release_app: int) -> dict:
    """The ruleset a repository's release tags carry, which only its release app bypasses.
    Without an app's id it refuses, since GitHub would take a ruleset nobody may pass."""
    if isinstance(release_app, bool) or not isinstance(release_app, int) or release_app < 1:
        raise ValueError(NO_RELEASE_APP)
    out = base("tag-ruleset.json")
    out["bypass_actors"] = [{"actor_id": release_app, "actor_type": "Integration", "bypass_mode": "always"}]
    return out


def ruleset(checks: list[str], queue: bool = True) -> dict:
    """The ruleset a repository requiring `checks` carries: through the
    merge queue, or with `queue` false, from a branch up to date with main."""
    out = base()
    if not queue:
        out["rules"] = [r for r in out["rules"] if r["type"] != "merge_queue"]
    for rule in out["rules"]:
        if rule["type"] == "required_status_checks":
            rule["parameters"]["required_status_checks"] = [
                {"context": c, "integration_id": APPS.get(c, GITHUB_ACTIONS)} for c in checks]
            rule["parameters"]["strict_required_status_checks_policy"] = not queue
    return out


def on_default_branch(rs: dict) -> bool:
    include = rs.get("conditions", {}).get("ref_name", {}).get("include", [])
    return rs.get("target") == "branch" and bool(
        {"~DEFAULT_BRANCH", "~ALL", "refs/heads/main"} & set(include))


def on_release_tags(rs: dict) -> bool:
    include = rs.get("conditions", {}).get("ref_name", {}).get("include", [])
    return rs.get("target") == "tag" and bool({"~ALL", "refs/tags/v*"} & set(include))


def current(caller: Caller, repo: str, target: str = "branch") -> list[dict]:
    """The repository's own rulesets that govern its default branch, or
    with target "tag" its release tags."""
    listed = gh_api(caller, "GET", f"repos/{repo}/rulesets?includes_parents=false") or []
    full = [gh_api(caller, "GET", f"repos/{repo}/rulesets/{r['id']}")
            for r in listed if r.get("target") == target]
    return [r for r in full if (on_default_branch if target == "branch" else on_release_tags)(r)]


def _rules(rs: dict) -> dict[str, dict]:
    return {r["type"]: r.get("parameters", {}) for r in rs.get("rules", [])}


def _checks(params: dict) -> set[tuple[str, int | None]]:
    return {(c["context"], c.get("integration_id"))
            for c in params.get("required_status_checks", [])}


def differences(want: dict, have: dict) -> list[str]:
    """How `have` falls short of, or goes beyond, `want`: one line each.
    Only what `want` sets is compared, so a setting GitHub adds with its own
    default is no difference. GitHub hides bypass_actors from a token that
    can't change the ruleset, so it counts only when it can be read."""
    out = []
    for key in ("name", "target", "enforcement", "conditions", "bypass_actors"):
        if key == "bypass_actors" and have.get(key) is None:
            continue
        if want[key] != have.get(key):
            out.append(f"{key} is {json.dumps(have.get(key))}, not {json.dumps(want[key])}")
    wanted, had = _rules(want), _rules(have)
    for kind in wanted.keys() - had.keys():
        out.append(f"no {kind} rule")
    for kind in had.keys() - wanted.keys():
        out.append(f"an extra {kind} rule")
    for kind in wanted.keys() & had.keys():
        w, h = wanted[kind], had[kind]
        for key in w:
            if key == "required_status_checks":
                for context, app in sorted(_checks(w) - _checks(h), key=str):
                    out.append(f"does not require {context} (app {app})")
                for context, app in sorted(_checks(h) - _checks(w), key=str):
                    out.append(f"also requires {context} (app {app})")
            elif key == "allowed_merge_methods":
                if set(w[key]) != set(h.get(key, [])):
                    out.append(f"{kind}.{key} is {h.get(key)}, not {w[key]}")
            elif w[key] != h.get(key):
                out.append(f"{kind}.{key} is {json.dumps(h.get(key))}, not {json.dumps(w[key])}")
    return out


LABELS = {"secret_scanning": "secret scanning", "secret_scanning_push_protection": "push protection"}
SECRET_SETTINGS = tuple(LABELS)

NO_QUEUE = ("main merges only after its required checks pass on a branch up to date "
            "with main")


def no_queue(caller: Caller, repo: str) -> str | None:
    """Why GitHub offers `repo` no merge queue, or None when it does, or
    when that cannot be read (GitHub's answer to the ruleset then says)."""
    try:
        info = gh_api(caller, "GET", f"repos/{repo}") or {}
    except (GhRefused, Unavailable):
        return None
    if info.get("owner", {}).get("type", "Organization") != "Organization":
        return "GitHub offers a merge queue only to an organization's repositories"
    visibility = info.get("visibility", "public")
    if visibility == "public":
        return None
    owner = repo.split("/", 1)[0]
    try:
        plan = ((gh_api(caller, "GET", f"orgs/{owner}") or {}).get("plan") or {}).get("name", "")
    except (GhRefused, Unavailable):
        plan = ""
    if plan == "enterprise":
        return None
    return (f"GitHub offers a merge queue to a {visibility} repository only on Enterprise "
            f"Cloud" + (f", and {owner} is on {plan}" if plan else ""))


def protect(caller: Caller, repo: str, checks: list[str], check: bool,
            tags: bool = True, queue: bool = True,
            auto_merge: bool | None = None,
            release_app: int | None = None,
            scanning: bool = True) -> tuple[list[str], bool]:
    """Bring one repository to both rulesets (with `tags` false, only its
    default branch's; with `queue` false, or where GitHub offers none,
    main's without the merge queue; with `release_app`, its tags' letting
    that app through), and, unless `auto_merge` is None, its "Allow
    auto-merge" setting to `auto_merge`; its report lines, and whether it
    differed (with `check`) or could not be brought in line."""
    notes = []
    if queue and (why := no_queue(caller, repo)):
        queue = False
        notes.append(f"{repo}: no merge queue: {why}; {NO_QUEUE}")

    def branch() -> tuple[list[str], bool]:
        try:
            return bring(caller, repo, ruleset(checks, queue), current(caller, repo),
                         "its default branch", check)
        except GhRefused as e:
            if not queue or e.status != 422 or "merge_queue" not in str(e):
                raise
        lines, bad = bring(caller, repo, ruleset(checks, False), current(caller, repo),
                           "its default branch", check)
        return [f"{repo}: warning: GitHub refused the merge_queue rule, so main goes without "
                f"the queue; {NO_QUEUE}", *lines], bad

    lines, bad = attempt(branch, repo, check)
    lines = notes + lines
    if tags and release_app is None:
        lines, bad = [*lines, f"{repo}: {NO_RELEASE_APP}"], True
    elif tags:
        tag_lines, tag_bad = attempt(lambda: bring(caller, repo, tag_ruleset(release_app),
                                                   current(caller, repo, "tag"),
                                                   "its release tags", check), repo, check)
        lines, bad = lines + tag_lines, bad or tag_bad
    if auto_merge is not None:
        merge_lines, merge_bad = attempt(lambda: allow_auto_merge(caller, repo, auto_merge, check),
                                         repo, check)
        lines, bad = lines + merge_lines, bad or merge_bad
    if scanning:
        scan_lines, scan_bad = attempt(lambda: secret_scanning(caller, repo, check), repo, check)
        graph_lines, graph_bad = attempt(lambda: dependency_graph(caller, repo, check), repo, check)
        lines, bad = lines + scan_lines + graph_lines, bad or scan_bad or graph_bad
    return lines, bad


def allow_auto_merge(caller: Caller, repo: str, want: bool, check: bool) -> tuple[list[str], bool]:
    """Bring the repository's "Allow auto-merge" setting to `want`."""
    def said(on: bool) -> str:
        return "allowed" if on else "not allowed"
    have = (gh_api(caller, "GET", f"repos/{repo}") or {}).get("allow_auto_merge")
    if have is None and check:
        return [f"{repo}: auto-merge not readable; reading it needs push access"], True
    if have == want:
        return [f"{repo}: auto-merge {said(want)}, up to date"], False
    if check:
        return [f"{repo}: auto-merge is {said(bool(have))}; pubrules wants it {said(want)}"], True
    gh_api(caller, "PATCH", f"repos/{repo}", {"allow_auto_merge": want})
    return [f"{repo}: auto-merge now {said(want)}"], False


def secret_scanning(caller: Caller, repo: str, check: bool) -> tuple[list[str], bool]:
    """Bring a public repository's secret scanning and push protection on. It
    never turns them off, and a token that can't read them changes nothing."""
    info = gh_api(caller, "GET", f"repos/{repo}") or {}
    if info.get("visibility", "public") != "public":
        return [f"{repo}: secret scanning left alone: it needs GitHub Advanced Security on "
                f"a private repository"], False
    found = info.get("security_and_analysis")
    if found is None:
        return [f"{repo}: secret scanning not readable; reading it needs Administration read"], False
    off = [name for name in SECRET_SETTINGS
           if (found.get(name) or {}).get("status") != "enabled"]
    if not off:
        return [f"{repo}: secret scanning and push protection on, up to date"], False
    said = ", ".join(LABELS[name] for name in off)
    if check:
        return [f"{repo}: {said} off; pubrules wants it on"], True
    gh_api(caller, "PATCH", f"repos/{repo}",
        {"security_and_analysis": {name: {"status": "enabled"} for name in off}})
    return [f"{repo}: turned on {said}"], False


def dependency_graph(caller: Caller, repo: str, check: bool) -> tuple[list[str], bool]:
    """Bring a repository's dependency graph and Dependabot alerts on (one
    setting: turning the alerts on turns the graph on), which the review job's
    dependency review needs. Private repositories too: unlike secret scanning,
    these are free on every plan. It never turns them off, and leaves an
    archived repository alone, since GitHub refuses to change one."""
    info = gh_api(caller, "GET", f"repos/{repo}") or {}
    if info.get("archived"):
        return [], False
    try:
        gh_api(caller, "GET", f"repos/{repo}/vulnerability-alerts")
        return [f"{repo}: dependency graph and Dependabot alerts on, up to date"], False
    except GhRefused as e:
        if e.status != 404:
            return [f"{repo}: dependency graph not readable; reading it needs Administration read"], False
    if check:
        return [f"{repo}: dependency graph and Dependabot alerts off; pubrules wants them on "
                f"(the review job's dependency review needs them)"], True
    try:
        gh_api(caller, "PUT", f"repos/{repo}/vulnerability-alerts")
    except GhRefused as e:
        # A token that may set rulesets but not this changes nothing here, and
        # stops nothing else: say so, as for secret scanning.
        return [f"{repo}: warning: the dependency graph stays off: {e.detail}; turning it on needs "
                f"a repository admin"], False
    return [f"{repo}: turned on the dependency graph and Dependabot alerts"], False


def attempt(step, repo: str, check: bool) -> tuple[list[str], bool]:
    """Run one ruleset's step, reporting GitHub's refusal as a failed line,
    so the other ruleset's report is not lost."""
    try:
        return step()
    except GhRefused as e:
        lines = [f"{repo}: {e.detail}"]
        if not check and e.status in (403, 404):
            lines.append("  changing a ruleset needs a repository admin: "
                         "`gh auth login` as its owner, then run this again")
        return lines, True
    except Unavailable as e:
        return [f"{repo}: GitHub could not be asked: {e}"], True


def bring(caller: Caller, repo: str, want: dict, have: list[dict], where: str,
          check: bool) -> tuple[list[str], bool]:
    """Bring the rulesets on `where` to `want`, as protect does."""
    if not have:
        if check:
            return [f"{repo}: no ruleset on {where}"], True
        gh_api(caller, "POST", f"repos/{repo}/rulesets", want)
        return [f"{repo}: created \"{want['name']}\""], False
    named = [r for r in have if r.get("name") == want["name"]]
    target = (named or have)[0]
    others = [r for r in have if r is not target]
    lines = [f"{repo}: also on {where}, \"{r['name']}\" (id {r['id']}): "
             f"delete it in Settings, Rules, Rulesets" for r in others]
    diff = differences(want, target)
    if not diff:
        return [f"{repo}: \"{want['name']}\" up to date", *lines], bool(others)
    if check:
        return [f"{repo}: differs from pubrules' \"{want['name']}\"", *(f"  {d}" for d in diff),
                *lines], True
    gh_api(caller, "PUT", f"repos/{repo}/rulesets/{target['id']}", want)
    return [f"{repo}: updated \"{target['name']}\" (id {target['id']})",
            *(f"  was: {d}" for d in diff), *lines], bool(others)


KEYS = {"checks", "tags", "queue", "auto_merge", "release_app", "secret_scanning", "environments"}


def problems(block: Any) -> list[str]:
    """What is wrong with a protect block's checks
    and tags: one phrase each, none when it is sound."""
    if not isinstance(block, dict):
        return [f"it is {json.dumps(block)}, not an object"]
    out = []
    checks = block.get("checks")
    if not isinstance(checks, list) or not checks:
        out.append('"checks" must list at least one check')
    else:
        if not all(isinstance(c, str) and c.strip() == c and c for c in checks):
            out.append('every check must be a name, a non-empty string without '
                       'surrounding spaces')
        elif len(set(checks)) != len(checks):
            out.append('"checks" lists a check twice')
    for key in ("tags", "queue", "auto_merge", "secret_scanning"):
        if not isinstance(block.get(key, True), bool):
            out.append(f'"{key}" must be true or false, not {json.dumps(block[key])}')
    app = block.get("release_app", 1)
    if isinstance(app, bool) or not isinstance(app, int) or app <= 0:
        out.append(f'"release_app" must be a GitHub App\'s id, a positive integer, '
                   f'not {json.dumps(app)}')
    if "environments" in block:
        out += environments.problems(block["environments"], block.get("tags", True) is True)
    return out


# The workflow a job calls to scan with SonarQube Cloud, whose app then
# reports SonarCloud Code Analysis on the commit.
SONAR_SCAN = re.compile(r"/job-sonar\.ya?ml(?:@|$)|SonarSource/sonarqube-scan-action@|SonarSource/sonarcloud-github-action@")


def _on(workflow: dict) -> set[str]:
    """The events a workflow runs on (YAML reads a bare `on` as True)."""
    given = workflow.get("on", workflow.get(True))
    if isinstance(given, str):
        return {given}
    return set(given) if isinstance(given, (list, dict)) else set()


def reported(root: Path, event: str) -> tuple[set[str], set[str], bool]:
    """What the repository's workflows that run on `event` report: the
    checks of its plain jobs (each job's name, else its id), the prefixes of
    the checks of its jobs that call a reusable workflow (`PREFIX / job`),
    and whether one of them always scans with SonarQube Cloud: a job that
    calls the scan itself, or one that calls pubrules' entry workflow with a
    plan whose `event` runs the sonar job (the generated ci.yml). A reusable
    workflow's own job names are not read: any check under a caller's prefix
    counts as reported."""
    import yaml  # noqa: PLC0415

    plain, prefixes, sonar = set(), set(), False
    for path in sorted((root / ".github" / "workflows").glob("*.y*ml")):
        try:
            workflow = yaml.safe_load(path.read_text(encoding="utf-8"))
        except yaml.YAMLError:
            continue
        if not isinstance(workflow, dict) or event not in _on(workflow):
            continue
        for job_id, job in (workflow.get("jobs") or {}).items():
            if not isinstance(job, dict):
                continue
            name = str(job.get("name") or job_id)
            uses = str(job.get("uses") or "")
            steps = " ".join(str(s.get("uses", "")) for s in job.get("steps") or [] if isinstance(s, dict))
            (prefixes if uses else plain).add(name)
            if SONAR_SCAN.search(uses or steps) or _plans_scan(job, event):
                sonar = True
    return plain, prefixes, sonar


def _plans_scan(job: dict, event: str) -> bool:
    """Whether a job calling pubrules' entry workflow (ci.yml's) gives it a
    plan that runs the scan on `event`, every time: "run", or "scan", which
    runs it whatever an earlier run passed."""
    plan = (job.get("with") or {}).get("plan") if isinstance(job.get("with"), dict) else None
    try:
        on = json.loads(plan)["on"][event] if isinstance(plan, str) else {}
    except (ValueError, KeyError, TypeError):
        return False
    return isinstance(on, dict) and on.get("sonar") in ("run", "scan")


def unreported(root: Path, checks: list[str], queue: bool) -> list[str]:
    """The required checks that no workflow of the repository reports on the
    commit the ruleset waits on: the merge queue's (`merge_group`), or, with
    no queue, the pull request's. A check nothing reports is never passed,
    so the queue, or the pull request, waits for it forever."""
    if not (root / ".github" / "workflows").is_dir():
        return []
    event = "merge_group" if queue else "pull_request"
    plain, prefixes, sonar = reported(root, event)
    out = []
    for check in checks:
        if check in APPS:
            if not sonar:
                out.append(f"{check}: no workflow scans with SonarQube Cloud on every {event} run, "
                           "so SonarCloud never reports it there (the generated workflows never scan in "
                           "the merge queue, which SonarQube Cloud refuses); the sonar job already "
                           "fails ci / passed on the quality gate, so drop it from protect.checks")
        elif check not in plain and check.split(" / ", 1)[0] not in prefixes:
            out.append(f"{check}: no workflow that runs on {event} reports it, so "
                       f"{'the merge queue' if queue else 'a pull request'} would wait for it forever")
    return out


def entry(repo: str, config: Any, where: str) -> dict:
    """A repository's entry from its pubrules.json's protect block."""
    if not isinstance(config, dict) or "protect" not in config:
        raise ValueError(f"{where} has no protect block; add "
                         f'"protect": {{"checks": ["ci / passed"]}} to it')
    block = config["protect"]
    bad = problems(block)
    if isinstance(block, dict) and block.keys() - KEYS:
        bad.append(f"{', '.join(sorted(block.keys() - KEYS))} is not a protect setting; "
                   f"it takes checks, tags, queue, auto_merge, release_app, secret_scanning and environments")
    # A content repository releases nothing, so it has no release tags to keep
    # and no release app to let through.
    content = config.get("kind") == "content"
    if content and block.get("tags") is True:
        bad.append('"tags" is not for a content repository, which has no release tags')
    if content and "release_app" in block:
        bad.append('"release_app" is not for a content repository, which releases nothing')
    if content and any(isinstance(e, dict) and e.get("tags") for e in environments.given(block).values()):
        bad.append("an environment takes no tags in a content repository, which has no release tags")
    if not content and isinstance(block, dict) and block.get("tags", True) is True and "release_app" not in block:
        bad.append(NO_RELEASE_APP)
    if bad:
        raise ValueError(f"{where}'s protect block: {'; '.join(bad)}")
    return {"repo": repo, "checks": block["checks"], "tags": block.get("tags", not content),
            "queue": block.get("queue", True), "auto_merge": block.get("auto_merge"),
            "release_app": block.get("release_app"),
            "secret_scanning": block.get("secret_scanning", True), "config": config}


def parse(text: str | bytes, where: str) -> Any:
    """A pubrules.json's contents, or a ValueError saying it is not JSON."""
    try:
        return json.loads(text)
    except (ValueError, UnicodeDecodeError) as e:
        raise ValueError(f"{where} is not JSON ({e})") from e


class NoPubrulesJson(ValueError):
    """GitHub says a repository's default branch has no pubrules.json: a new repository's,
    before its first pull request is merged. Any other reason it can't be read is a plain
    ValueError."""


def waiting(caller: Caller, repo: str, why: NoPubrulesJson, check: bool) -> tuple[list[str], bool]:
    """Bring a repository that has no pubrules.json yet to the settings that need none, as
    `protect` does; one that is protected already has lost the file, and is left alone."""
    def first() -> tuple[list[str], bool]:
        if gh_api(caller, "GET", f"repos/{repo}/rulesets?includes_parents=false"):
            return [f"{repo}: {why}, and yet it has a ruleset: put the file back"], True
        return [f"{repo}: {why}; its rulesets and environments wait for one"], False

    lines, bad = attempt(first, repo, check)
    if bad:
        return lines, bad
    for step in (secret_scanning, dependency_graph):
        more, wrong = attempt(lambda step=step: step(caller, repo, check), repo, check)
        lines, bad = lines + more, bad or wrong
    return lines, bad


def remote(caller: Caller, repo: str) -> dict:
    """`repo`'s entry, from the pubrules.json on its default branch."""
    return entry(repo, remote_config(caller, repo), f"its {OWN}")


def remote_config(caller: Caller, repo: str) -> Any:
    """The pubrules.json on `repo`'s default branch, parsed, or a ValueError saying why not."""
    try:
        found = gh_api(caller, "GET", f"repos/{repo}/contents/{OWN}", operation="repo-read")
    except GhRefused as e:
        if e.status == 404:
            raise NoPubrulesJson(f"no {OWN} on its default branch ({e.detail})") from e
        raise ValueError(f"GitHub refused to give its {OWN} ({e.detail})") from e
    except Unavailable as e:
        raise ValueError(f"GitHub could not be asked for its {OWN} ({e})") from e
    if not isinstance(found, dict) or found.get("type", "file") != "file" \
            or found.get("encoding", "base64") != "base64" or not found.get("content"):
        raise ValueError(f"GitHub did not return its {OWN} as a file")
    try:
        text = base64.b64decode(found["content"])
    except ValueError as e:
        raise ValueError(f"GitHub returned its {OWN} undecodable ({e})") from e
    return parse(text, f"its {OWN}")


def origin_slug(root: Path | None = None) -> str | None:
    """OWNER/NAME of the GitHub repository `origin` points at, or None when it is none."""
    proc = subprocess.run(["git", "remote", "get-url", "origin"], cwd=root,
                          capture_output=True, text=True, check=False)
    m = re.search(r"github\.com[:/]([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+?)(?:\.git)?/?$",
                  proc.stdout.strip())
    return m.group(1) if m else None


def origin() -> str:
    """OWNER/NAME of the GitHub repository `origin` points at."""
    slug = origin_slug()
    if slug is None:
        raise Usage("pubrules protect: origin is not a GitHub repository; name it as OWNER/NAME")
    return slug


def github_caller(app: str = "pubrules") -> Caller:
    """The Caller `app` makes its GitHub calls through, as the repository it runs in:
    live, or under pubtest replaying or recording them."""
    return Caller(origin_slug() or "", app)


def run(repos: list[str], check: bool, requires: list[str] | None = None,
        caller: Caller | None = None, tags: bool = True, queue: bool = True,
        repos_file: Path | None = None, release_app: int | None = None, write_environments: bool = False) -> int:
    """Protect `repos`, each as its own pubrules.json on GitHub says. Given `requires`,
    they require those checks instead. Given `repos_file`, it says which to protect when
    none is named. With neither and no `repos`, this repository, from ./pubrules.json. With `tags` false, no repository gets the tag ruleset;
    with `queue` false, none gets the merge queue. Environments and labels are only reported,
    and fail only a `check`, unless `write_environments` is true."""
    if repos_file:
        repos = repos or [e["repo"] for e in read(repos_file, "protect") if e["protect"]]
        entries = []
    elif requires:
        if not repos:
            raise Usage("pubrules protect: --require names a check; name the repositories too")
        bad = [r for r in repos if not REPO.fullmatch(r)]
        if bad:
            raise Usage(f"pubrules protect: {', '.join(bad)} is not OWNER/NAME")
        if tags and release_app is None:
            raise Usage("pubrules protect: --require keeps release tags, so name the release app "
                        "with --release-app ID, or leave the tag ruleset out with --no-tags")
        entries = [{"repo": r, "checks": requires, "release_app": release_app} for r in repos]
    else:
        bad = [r for r in repos if not REPO.fullmatch(r)]
        if bad:
            raise Usage(f"pubrules protect: {', '.join(bad)} is not OWNER/NAME")
        entries = []
        if not repos:
            if not Path(OWN).is_file():
                raise Settings(f"pubrules protect: no ./{OWN}; pass --repos FILE, or name the "
                               f"repositories with --require CHECK for each check they require")
            own = origin()
            try:
                entries = [entry(own, parse(Path(OWN).read_text(encoding="utf-8"), f"./{OWN}"),
                                 f"./{OWN}")]
            except ValueError as e:
                raise Settings(f"pubrules protect: {e}")
    known = {e["repo"]: e for e in entries or []}
    caller = caller or github_caller()
    failed = False
    for name in repos or list(known):
        if name in known:
            item = known[name]
        else:
            try:
                item = remote(caller, name)
            except NoPubrulesJson as e:
                lines, bad = waiting(caller, name, e, check)
                print("\n".join(lines))
                failed = failed or bad
                continue
            except ValueError as e:
                print(f"{name}: {e}")
                failed = True
                continue
        lines, bad = protect(caller, item["repo"], item["checks"], check,
                             tags and item.get("tags", True), queue and item.get("queue", True),
                             item.get("auto_merge"), item.get("release_app"),
                             item.get("secret_scanning", True))
        if "config" in item:
            more, wrong = environments.bring(caller, item["repo"], item["config"], write_environments and not check,
                                             keep=write_environments)
            lines, bad = lines + more, bad or (wrong and (check or write_environments))
        print("\n".join(lines))
        failed = failed or bad
    return 1 if failed else 0

