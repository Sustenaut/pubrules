"""The generated sections of a repository's SECURITY.md and READMEs, by one set of rules for
every package. This module has SECURITY.md's; readmes.py has a README's.

A section stands between two comments, which GitHub and the registries don't show:

    <!-- pubrules:begin checks -->
    ...
    <!-- pubrules:end checks -->

`pubrules sync` makes what is between them from files the repository already has, and
`sync --check` fails where it differs, so CI holds every repository to it, in any language.
Everything else on the page is a person's, and is never touched. The same comments in a code
block or between backticks are only shown, and mean nothing. SECURITY.md's sections (SECTIONS):

- report: where to report a vulnerability, from the repository's own address
- versions: which versions get a fix, from release.json
- checks: what CI checks and on which events, from the plan in ci.yml; and a line for every
  other workflow, from its name and its events
- releases: how a release is made, signed and published, from release.json, pubrules.json and ci.yml
- code: unsafe code, overflow checks and fuzz targets, from Cargo's files (Rust only)

A page with none of these comments is the repository's own, and is left alone. With one, it
has every section that applies, each once: a page is never quietly incomplete. For the same
reason a CI job, a make target of the standard, or an event this module has no words for stops
it; pages.feature holds the words against the job table, so that is found here, before a
release carries a new job to every repository.

The text holds no version and no count, so neither a release nor a new test changes a page.

`pubrules pages --start` writes a SECURITY.md where there is none, `--write` makes every page's
sections, and `--check` compares them: what sync does, alone.
"""

from __future__ import annotations

import json
import re
import sys
from collections.abc import Callable
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from typing import Any

from . import programs, readme_start, readmes
from .ci import ENTRY, JOBS, RUN, UNTESTED
from .ci import PATH as CI
from .page_facts import (NAMED, WORKFLOWS, Crate, Repository, Unsaid, changelog, code, compares_api, crates_here,
                         listed)

PAGE = "SECURITY.md"
MARK = re.compile(r"^<!-- pubrules:(begin|end) ([^\s>]+) -->[ \t]*$", re.M)
# A section, from its first comment to its last.
BLOCK = re.compile(r"^<!-- pubrules:begin ([^\s>]+) -->.*?^<!-- pubrules:end \1 -->[ \t]*$", re.M | re.S)
# A fenced code block or a code span: what is in one is shown, and is no comment. A line with
# backticks after its opening ones is a span, and opens no block.
SHOWN = re.compile(r"^ {0,3}(?P<fence>`{3,}(?=[^`\n]*$)|~{3,}).*?^ {0,3}(?P=fence)[`~]*[ \t]*$|`[^`\n]+`", re.M | re.S)
# What the job workflows run where a ci block doesn't say, which pages.feature holds to them.
DEFAULTS = {"os-matrix": '["ubuntu-latest", "macos-latest", "windows-latest"]',
            "cross-targets": '["i686-unknown-linux-gnu", "s390x-unknown-linux-gnu"]',
            "scheduled-toolchains": '["stable", "beta"]'}
DEFAULT_TEST = {"python": "make functional", "node": "npm test"}
SYSTEMS = {"ubuntu": "Linux", "macos": "macOS", "windows": "Windows"}
# What each make target of the Rust crate standard checks.
TARGETS = {
    "fmt-check": "formatting",
    "lint": "clippy's lints",
    "doc": "the documentation builds without a warning",
    "doc-coverage-check": "every public function has an example, and every `covers:` comment names a real item",
    "publish-check": "each crate builds as it would be published",
    "functional": "the Gherkin suite, against the built programs",
    "vectors-check": "the test vectors are what their sources give",
    "supply-chain-check": "each crate's SUPPLY-CHAIN.md is current",
    "msrv": "a build on the oldest Rust version the crates support",
    "fuzz-smoke": "fuzzing, after a replay of every input that once found a bug",
    "deny": "`cargo deny`: the advisories, licences and sources of the dependencies",
    "vet": "`cargo vet`: every dependency has an audit or a recorded exemption",
}
# The files CI's plan says no check reads, unless code names them (ci.NOCODE).
UNREAD = {"audit/**": "`audit/`", "docs/**": "`docs/`", "CHANGELOG.md": "the changelog",
          "corpus/publets/*/unreleased/*.json": "change notes"}
# The jobs that only decide or report what the others do.
SILENT = ("tested", "passed")


def given_list(inputs: dict[str, Any], name: str) -> list[str]:
    """An input that is a JSON list, or what its workflow runs without it."""
    return [str(v) for v in json.loads(inputs.get(name) or DEFAULTS[name])]


def systems(inputs: dict[str, Any]) -> str:
    out = []
    for label in given_list(inputs, "os-matrix"):
        system = SYSTEMS.get(label.split("-", 1)[0], f"`{label}`")
        out += [system] if system not in out else []
    return listed(out)


def cross(inputs: dict[str, Any]) -> str:
    targets = given_list(inputs, "cross-targets")
    return f"the Rust tests, emulated, on {listed([f'`{t}`' for t in targets])}"


def suite(language: str) -> Callable[[dict[str, Any]], str]:
    def words(inputs: dict[str, Any]) -> str:
        managed = ", and the files pubrules manages are current" if inputs.get("sync-check", True) else ""
        return f"the tests pass ({code(inputs.get('test') or DEFAULT_TEST[language])}){managed}"
    return words


Words = str | Callable[[dict[str, Any]], str]
SHARED: dict[str, Words] = {
    "osv": "OSV-Scanner: known vulnerabilities in the locked dependencies",
    "review": "GitHub's review of the dependencies a change adds",
    "sonar": "SonarQube Cloud's scan, which on `main` only reports",
}
LINT: Words = lambda i: f"lint and formatting ({code(i['lint'])})"
BROWSER: Words = lambda i: f"the tests in a browser ({code(i['browser-test'])})"
MANAGED: Words = "the files pubrules manages are current, and shellcheck passes"
TESTS: Words = lambda i: f"the tests ({code(i['test'])})"
# What each job checks, by the language of the CI. A Rust job that runs the standard's make
# targets has a row for each (TARGETS), so it has no words of its own: None.
WORDS: dict[str, dict[str, Words | None]] = {
    "node": {**SHARED, "test": suite("node"), "browser": BROWSER,
             "audit": "the npm advisories for the locked dependencies"},
    "python": {**SHARED, "functional": suite("python"), "browser": BROWSER, "lint": LINT,
               "audit": "the Python advisories for the locked dependencies"},
    "rust": {**SHARED, "gates": None, "functional": None, "audit": None,
             "test": lambda i: f"the Rust tests, on {systems(i)}",
             "msrv": TARGETS["msrv"], "fuzz": TARGETS["fuzz-smoke"], "cross": cross,
             "toolchains": lambda i: "the Rust tests on the latest "
                                     f"{listed(given_list(i, 'scheduled-toolchains'))} Rust"},
    "service": {"sonar": SHARED["sonar"], "checks": MANAGED, "terraform": "the Terraform files, without changing anything",
                "tests": TESTS, "lint": LINT},
    "content": {"checks": MANAGED, "tests": TESTS, "links": "the links"},
}
COLUMNS = {"pull_request": "Pull request", "merge_group": "Merge queue", "push": "Push to `main`",
           "schedule": "Nightly"}
DAILY = re.compile(r"\d+ \d+ \* \* \*")


# What each event's entry may say: a filter the words leave out would claim more than what
# runs, so one that isn't here stops the page. What a workflow takes and gives is no filter.
FILTERS: dict[str, set[str]] = {
    "pull_request": {"branches", "paths", "paths-ignore", "types"},
    "pull_request_target": {"branches", "paths", "paths-ignore", "types"},
    "merge_group": {"branches"},
    "push": {"branches", "branches-ignore", "tags", "paths", "paths-ignore"},
    "release": {"types"},
    "workflow_run": {"workflows", "branches"},
    "workflow_call": {"inputs", "outputs", "secrets"},
    "repository_dispatch": {"types"},
    "workflow_dispatch": {"inputs"},
}
# The only kind of these events that is worth no word: the one GitHub has, and "has run".
PLAIN = {"merge_group": ["checks_requested"], "workflow_run": ["completed"]}


def values(given: dict[str, Any], name: str) -> list[str]:
    """A filter's values, which GitHub takes as a list or as one."""
    found = given.get(name) or []
    return [found] if isinstance(found, str) else [str(v) for v in found]


def coded(given: dict[str, Any], name: str) -> list[str]:
    return [f"`{v}`" for v in values(given, name)]


def files_of(given: dict[str, Any]) -> str:
    return " that changes certain files" if given.get("paths") or given.get("paths-ignore") else ""


def on_pull_request(given: dict[str, Any]) -> str:
    into = coded(given, "branches")
    kinds = values(given, "types")
    return ("on a pull request" + (f" into {listed(into)}" if into else "") + files_of(given)
            + (f" ({', '.join(kinds)})" if kinds else ""))


def on_push(given: dict[str, Any]) -> str:
    """A filter on files holds for branches, never for tags."""
    but, tags = coded(given, "branches-ignore"), [f"tags like {t}" for t in coded(given, "tags")]
    to = coded(given, "branches") or ([f"any branch but {listed(but)}"] if but else [])
    if not to and not tags:
        return f"on every push{files_of(given)}"
    said = ([f"on a push to {listed(to)}{files_of(given)}"] if to else []) + (
        [f"on a push of {listed(tags)}"] if tags else [])
    return listed(said)


def on_release(given: dict[str, Any]) -> str:
    kinds = values(given, "types")
    return f"when a release is {listed(kinds)}" if kinds else "on any change to a release"


def on_schedule(given: list[dict[str, str]]) -> str:
    return "every day" if all(DAILY.fullmatch(s["cron"]) for s in given) else "on a schedule"


def on_run(given: dict[str, Any]) -> str:
    where = coded(given, "branches")
    return f"after {listed(coded(given, 'workflows'))} has run" + (f" on {listed(where)}" if where else "")


# When a workflow runs, by its event and what the workflow says of it.
EVENTS: dict[str, Words] = {
    "pull_request": on_pull_request,
    "pull_request_target": lambda g: f"{on_pull_request(g)}, with `main`'s own copy of the workflow",
    "merge_group": lambda g: "in the merge queue" + (f" of {listed(coded(g, 'branches'))}" if g.get("branches") else ""),
    "push": on_push,
    "release": on_release,
    "workflow_run": on_run,
    "workflow_call": "when another workflow calls it",
    "repository_dispatch": lambda g: "when another program asks for it" + (
        f" ({', '.join(coded(g, 'types'))})" if g.get("types") else ""),
    "workflow_dispatch": "when a person starts it",
}


def says(words: Words, given: Any) -> str:
    return words if isinstance(words, str) else words(given)


def told(name: str, event: str, given: Any) -> str:
    """When the workflow `name` runs by this event, or Unsaid."""
    if event == "schedule":
        return on_schedule(given)
    if event not in EVENTS:
        raise Unsaid(f"no words for the event {event} of {WORKFLOWS}/{name}")
    given = {k: v for k, v in given.items() if not (k == "types" and values(given, k) == PLAIN.get(event))}
    left_out = sorted(set(given) - FILTERS[event])
    left_out += sorted({k for k in ("branches", "branches-ignore", "tags") for v in values(given, k) if v.startswith("!")})
    if left_out:
        raise Unsaid(f"no words for {listed(left_out)} under {event} of {WORKFLOWS}/{name}")
    return says(EVENTS[event], given)


def triggers(workflow: dict[Any, Any]) -> dict[str, Any]:
    """The events of a workflow, each with what it says of them (YAML reads `on` as true)."""
    on = workflow.get("on", workflow.get(True)) or {}
    if isinstance(on, str):
        return {on: {}}
    return {e: on[e] or {} for e in on} if isinstance(on, dict) else {e: {} for e in on}


def checked(repo: Repository, language: str, plan: dict[str, Any], given: dict[str, Any]) -> list[tuple[str, str]]:
    """(job, what it checks), a row each, in the order of the job table."""
    runs = {job for jobs in plan["on"].values() for job in jobs}
    if unknown := runs - set(WORDS[language]) - set(SILENT):
        raise Unsaid(f"no words for the {language} CI job {listed(sorted(unknown))}")
    rows = []
    for job in JOBS[language]:
        if job not in runs:
            continue
        words = WORDS[language][job]
        if words is not None:
            rows.append((job, says(words, given)))
            continue
        required = plan.get("required", {}).get(job, "").split()
        if unknown := [t for t in required if t not in TARGETS]:
            raise Unsaid(f"no words for the make target {listed(unknown)}")
        rows += [(job, TARGETS[t]) for t in required]
        rows += [(job, repo.target(t)) for t in str(given.get(job) or "").split() if t not in required]
    return rows


def skipped(on: dict[str, dict[str, str]], plan: dict[str, Any]) -> list[str]:
    """When CI leaves out a check the table says it runs."""
    how = {event: set(jobs.values()) for event, jobs in on.items()}
    out = []
    if any(UNTESTED in kinds for kinds in how.values()):
        always = "schedule" in how and UNTESTED not in how["schedule"]
        out.append("CI may skip a check that already passed on the same files"
                   + (", except in the nightly run" if always else "") + ".")
    queue = on.get("merge_group", {})
    runs = {job for job, kind in queue.items() if kind == RUN} - set(SILENT)
    if runs and runs == set(queue) - set(on.get("pull_request", {})) - set(SILENT):
        out.append("The merge queue always runs the checks that a pull request doesn't.")
    if plan.get("nocode"):
        if unknown := [glob for glob in plan["nocode"] if glob not in UNREAD]:
            raise Unsaid(f"no words for the files {listed(unknown)}, which CI's plan says no check reads")
        files = [UNREAD[glob] for glob in plan["nocode"]]
        if plan.get("release"):
            files.append("a release's records and version lines")
        out.append(f"CI may also skip checks for a change to only {listed(files)}, where no code names what changed.")
    return out


# The jobs of ci.yml that aren't in the plan: pubrel's release job, the release a label asks
# for, and the site's check. Each is pubrules' to write (ci.ci_workflow), or a copy of it.
RELEASE_CHECKS = ["that a change to the code records what it changes",
                  "that a release is signed and has the version its changes require"]
API_CHECK = "that a library's public API is compared with its last release"
CI_JOBS: dict[str, str] = {
    "release": "`release`, on a pull request, runs `pubrel check`, which holds {checks}. On a push to `main` "
               "it tags the version that was released, which it has the right to do.",
    "label-release": "`label-release`, on a push to `main`, starts the release that a merged pull request's label asks for.",
    "site": "`site`, on a pull request and in the merge queue, builds the site and checks it as a deploy would. "
            "It deploys nothing.",
}


def ci_jobs(repo: Repository) -> list[str]:
    """A line for each job of ci.yml beside the one the plan is for."""
    out = []
    for name, job in repo.workflows.get(Path(CI).name, {}).get("jobs", {}).items():
        called = re.sub(r"@.*", "", job.get("uses", "")).rsplit("/", 1)[-1]
        if called in ENTRY.values() and "plan" in (job.get("with") or {}):
            continue
        if name == "site" or (name in CI_JOBS and called == "release.yml"):
            api = compares_api(repo, repo.packages)
            out.append("- " + CI_JOBS[name].replace("{checks}", listed([*RELEASE_CHECKS, *([API_CHECK] if api else [])])))
        elif job.get("name"):
            out.append(f"- `{name}` ({job['name']}) is this repository's own.")
        else:
            raise Unsaid(f"the job {name} of {CI} has no name, which says what it is for")
    return out


def checks(repo: Repository) -> str:
    out = []
    others = dict(repo.workflows)
    if repo.ci is not None:
        language, plan, given = repo.ci
        others.pop(Path(CI).name)
        on = plan["on"]
        events = [e for e in COLUMNS if e in on]
        cron = triggers(repo.workflows[Path(CI).name]).get("schedule") or []
        heads = [COLUMNS[e] if e != "schedule" or on_schedule(cron) == "every day" else "On a schedule" for e in events]
        out += ["| CI checks | " + " | ".join(heads) + " |", "|---|" + "---|" * len(events)]
        out += [f"| {what[0].upper()}{what[1:]} | " + " | ".join("yes" if job in on[e] else "no" for e in events) + " |"
                for job, what in checked(repo, language, plan, given)]
        rest = skipped(on, plan)
        if "workflow_dispatch" in on and on["workflow_dispatch"] == on.get("schedule"):
            rest.append("A person can also start the nightly run by hand.")
        if rest:
            out += ["", " ".join(rest)]
    jobs = ci_jobs(repo)
    if jobs:
        out += ["", "`ci.yml` has these jobs too:" if repo.ci else "The jobs of `ci.yml`:", "", *jobs]
    called, lines = [], []
    for name, workflow in others.items():
        when = triggers(workflow)
        if list(when) == ["workflow_call"]:
            called.append(f"`{name}`")
            continue
        title = workflow.get("name")
        if not title:
            raise Unsaid(f"{WORKFLOWS}/{name} has no name, which says what it is for")
        said = [told(name, e, g) for e, g in when.items()]
        lines.append(f"- `{name}`{'' if title == Path(name).stem else f' ({title})'} runs {listed(said)}.")
    if lines:
        out += ["", "The other workflows:" if repo.ci else "The workflows:", "", *lines]
    if called:
        out += ["", f"Only other workflows start {listed(called)}."]
    return "\n".join(out).strip()


def report(repo: Repository) -> str:
    return ("Report it privately through GitHub: "
            f"[report a vulnerability](https://github.com/{repo.slug}/security/advisories/new) "
            "(the repository's Security tab, \"Report a vulnerability\"). Please don't open a public issue for it.\n\n"
            "Say which version is affected, how to reproduce it, and what an attacker could do.")


def versions(repo: Repository) -> str:
    what = f"`{repo.packages[0]['name']}`" if len(repo.packages) == 1 else "the package it is in"
    return (f"Releases are cut only from `main`, with pubrel. A fix is released as the next version of {what}. "
            "Earlier versions get no separate fixes.")


def signed_by(package: dict[str, Any]) -> str:
    if logins := list(package.get("keys") or {}):
        return f"The release's record is signed with a key release.json lists for {listed([f'`{n}`' for n in logins])}."
    if package.get("key"):
        return "The release's record is signed with the key release.json names."
    return "release.json names no key yet, so no release can be signed."


def one_release(repo: Repository, package: dict[str, Any]) -> str:
    """How a release of this package is checked and signed."""
    security = package.get("security") or {}
    names = [c["name"] for c in security.get("checks") or []]
    out = [signed_by(package)]
    if names:
        out += ["Before the release is cut, these checks must pass, and the signed record holds their results:", "",
                *(f"- {n}" for n in names)]
    else:
        audited = repo.ci is not None and "audit" in repo.ci[1]["on"].get("pull_request", {})
        out.append("release.json names no security check to run as the release is cut."
                   + (" CI audits the locked dependencies before that, on every pull request." if audited else ""))
    if facts := [f["name"] for f in security.get("facts") or []]:
        out += ["", f"The record also states: {', '.join(facts)}."] if names else \
               [f"The record states: {', '.join(facts)}."]
    return "\n".join(out) if names else " ".join(out)


def releases(repo: Repository) -> str:
    out = ["`pubrel prepare` makes a release's signed record and a pull request that carries it. "
           "The release is tagged once that is merged into `main`."]
    if "label-release" in repo.workflows.get(Path(CI).name, {}).get("jobs", {}):
        out[0] += (" A merged pull request labelled `release-` and the package's name starts the same, "
                   "once a member of `package-release-squad` approves it.")
    groups: dict[str, list[str]] = {}
    for package in repo.packages:
        groups.setdefault(one_release(repo, package), []).append(f"`{package['name']}`")
    for text, names in groups.items():
        out.append(text if len(groups) == 1 else f"**{listed(names)}:** {text}")
    wheel, crates = repo.config.get("wheel"), repo.config.get("crates")
    if wheel:
        out.append("`wheel.yml` builds the wheel from the release's tag and attaches it to the release on GitHub."
                   + (" It uploads the same file to PyPI by trusted publishing, so no PyPI token is stored."
                      if wheel.get("pypi") else ""))
    if crates:
        out.append("`crates.yml` packages each crate from the release's tag and attaches it to the release on GitHub."
                   + (" It uploads the crate to crates.io by trusted publishing, so no registry token is stored."
                      if crates.get("crates_io") else "")
                   + (f" It also attaches programs built for {listed([f'`{t}`' for t in crates['binaries']])}, "
                      "with a build provenance attestation." if crates.get("binaries") else ""))
    changelogs = [f"[{c}](https://github.com/{repo.slug}/blob/main/{c})"
                  for c in dict.fromkeys(changelog(p) for p in repo.packages)]
    out.append("What each release's record holds is in "
               + (listed(changelogs) if len(changelogs) <= NAMED else "the CHANGELOG.md beside each package's manifest") + ".")
    return "\n\n".join(out)


def overflow(repo: Repository, held: list[Crate]) -> str:
    """Cargo takes the release profile of what is being built: never a dependency's, and a
    workspace's isn't in the crates it publishes."""
    if not repo.cargo.get("profile", {}).get("release", {}).get("overflow-checks"):
        return "Release builds don't check integer overflow."
    out = ["Programs built in this repository keep integer overflow checks in a release build."]
    if without := [f"`{c.name}`" for c in held if c.member and c.program]:
        which = listed(without) if len(without) <= NAMED else "the programs published from its workspace"
        out.append(f"`cargo install` builds {which} without them, since a workspace's settings "
                   "are not published with its crates.")
    if any(c.library for c in held):
        out.append("A program that uses a crate from here as a library sets that itself.")
    return " ".join(out)


def code_rules(repo: Repository) -> str:
    from .conform import level  # noqa: PLC0415
    held = crates_here(repo)
    allowed = [f"`{c.name}`" for c in held if level(c.lints, "rust", "unsafe_code") != "forbid"]
    if allowed:
        unsafe = f"`unsafe` code is not forbidden in {listed(allowed)}" + (
            "." if len(allowed) == len(held) else ", and is in every other published crate's own code.")
    else:
        unsafe = ("`unsafe` code is forbidden in " + ("every published crate's" if len(held) > 1 else "the crate's")
                  + " own code (`unsafe_code = \"forbid\"`). Its dependencies may have some.")
    out = [unsafe, overflow(repo, held)]
    targets = [f"`{p.stem}`" for p in sorted((repo.root / "fuzz" / "fuzz_targets").glob("*.rs"))]
    if targets:
        out.append(f"The fuzz targets are {listed(targets)}." if len(targets) > 1 else f"The fuzz target is {targets[0]}.")
    return " ".join(out)


@dataclass(frozen=True)
class Section:
    title: str  # the heading `--start` gives it; the page may call it anything
    make: Callable[[Repository], str]
    applies: Callable[[Repository], bool] = lambda repo: True


SECTIONS: dict[str, Section] = {
    "report": Section("Reporting a vulnerability", report),
    "versions": Section("Supported versions", versions, lambda r: bool(r.release)),
    "checks": Section("What is checked", checks, lambda r: bool(r.workflows)),
    "releases": Section("How a release is made", releases, lambda r: bool(r.release)),
    "code": Section("In the code", code_rules, lambda r: bool(r.cargo)),
}
THREATS = "What {name} protects against"
UNWRITTEN = ("Nobody has written this part yet. It says what an attacker may control, what {name} "
             "does about it, and what it doesn't protect against.")


def marks(name: str) -> tuple[str, str]:
    return f"<!-- pubrules:begin {name} -->", f"<!-- pubrules:end {name} -->"


def unshown(text: str) -> str:
    """The text with blanks for its code, each character where it was."""
    return SHOWN.sub(lambda m: re.sub(r"[^\n]", " ", m[0]), text)


def made(text: str, makers: dict[str, Callable[[], str]], *, whole: bool, kept: tuple[str, ...] = ()) -> str:
    """The page with each section made again, but those `kept` as they are. A `whole` page has every
    section there is a maker for, and another has those a person put there. Raises Unsaid with what
    is wrong, a line each."""
    plain = unshown(text)
    found = [(m[1], m[2], m) for m in MARK.finditer(plain)]
    opened, closed = found[::2], found[1::2]
    names = [name for _, name, _ in opened]
    # A comment that is almost one of these would otherwise be a section nobody makes again.
    if len(found) != plain.count("<!-- pubrules:") or len(found) % 2 or any(
            a[0] != "begin" or b[0] != "end" or a[1] != b[1] for a, b in zip(opened, closed, strict=True)):
        raise Unsaid("its pubrules comments are not pairs of a begin and an end of one section, each alone on its line")
    bad = [f"it has the section {n} {names.count(n)} times" for n in dict.fromkeys(names) if names.count(n) > 1]
    bad += [f"pubrules makes no section {n} here; take its two comments out" for n in names if n not in makers and n not in kept]
    bad += [f"it has no section {n}; put these two lines where it belongs: {' '.join(marks(n))}"
            for n in makers if whole and n not in names]
    sections = {}
    for name, make in makers.items():
        if not whole and name not in names:
            continue
        try:
            sections[name] = make()
        except Unsaid as e:
            bad.append(f"section {name}: {e}")
    if bad:
        raise Unsaid("\n".join(bad))
    out, at = [], 0
    for (_, name, begin), (_, _, end) in zip(opened, closed, strict=True):
        if name in kept:
            continue
        out += [text[at:begin.end()], "\n\n", sections[name], "\n\n"]
        at = end.start()
    return "".join(out) + text[at:]


def security_makers(repo: Repository) -> dict[str, Callable[[], str]]:
    return {name: partial(section.make, repo) for name, section in SECTIONS.items() if section.applies(repo)}


def page(path: Path, name: str, makers: Callable[[], dict[str, Callable[[], str]]], *, whole: bool,
         check: bool, kept: tuple[str, ...] = ()) -> tuple[list[str], bool]:
    """Make, or with `check` compare, one page's sections."""
    text = path.read_text(encoding="utf-8") if path.is_file() else ""
    if "<!-- pubrules:" not in unshown(text):
        return [], False
    try:
        want = made(text, makers(), whole=whole, kept=kept)
    except Unsaid as e:
        return [f"pubrules: {name}: {line}" for line in str(e).splitlines()], True
    if want == text:
        return [], False
    if check:
        return [f"pubrules: {name}'s generated sections are out of date; run `pubrules sync`"], True
    # Through a symbolic link, never in its place.
    path.write_text(want, encoding="utf-8")
    return [f"updated  {name} (its generated sections)"], False


def run(root: Path, config: dict[str, Any], *, check: bool) -> tuple[list[str], bool]:
    """Make, or with `check` compare, every page's sections: what to say, and whether one is wrong."""
    repo = Repository(root, config)
    lines, bad = page(root / PAGE, PAGE, lambda: security_makers(repo), whole=True, check=check)
    for package in readmes.packages(repo):
        path = package.dir / readmes.README
        makers = {name: partial(make, package) for name, make in readmes.SECTIONS.items()}
        makers[programs.SECTION] = partial(programs.commands, package)
        name = path.relative_to(root).as_posix()
        more, wrong = page(path, name, lambda m=makers: m, whole=False, check=check)
        missing = unopened(package)
        more += [f"pubrules: {name}: it has no section {n}; `pubrules pages --start` puts it there" for n in missing]
        old = old_versions(package)
        more += [f"pubrules: {name}: \"{line}\" names a version of the package, which the next release makes old; "
                 "write X.Y.Z, or take it out" for line in old]
        lines, bad = [*lines, *more], bad or wrong or bool(missing or old)
    return lines, bad


def sections_in(path: Path) -> set[str]:
    return {m[2] for m in MARK.finditer(unshown(path.read_text(encoding="utf-8")))}


def unopened(package: readmes.Package) -> list[str]:
    """The sections a released package's README lacks, where it has any."""
    held = sections_in(package.dir / readmes.README)
    return readme_start.lacks(package, held) if held and package.released is not None else []


def old_versions(package: readmes.Package) -> list[str]:
    """What a person wrote in a README with sections that names a version of the package itself."""
    path = package.dir / readmes.README
    try:
        return readme_start.versions(package, path.read_text(encoding="utf-8"), BLOCK) if sections_in(path) else []
    except Unsaid:  # no address: the page itself says so
        return []


def describing(repo: Repository) -> list[readmes.Package]:
    """The packages whose README has the section made from what its programs say."""
    return [p for p in readmes.packages(repo)
            if marks(programs.SECTION)[0] in unshown((p.dir / readmes.README).read_text(encoding="utf-8"))]


def ask(root: Path, config: dict[str, Any], *, check: bool) -> tuple[list[str], bool]:
    """Ask the installed programs for what interface.json says, and make it, with the README's
    section that is made from it, or with `check` compare it."""
    lines, bad = [], False
    for package in describing(Repository(root, config)):
        held = programs.interface_path(package)
        name = held.relative_to(root).as_posix()
        try:
            want = programs.interface(package)
        except Unsaid as e:
            lines, bad = [*lines, f"pubrules: {name}: {e}"], True
            continue
        if not held.is_file() or held.read_text(encoding="utf-8") != want:
            if check:
                lines, bad = [*lines, f"pubrules: {name} is out of date; run `pubrules derived --write`"], True
                continue
            held.write_text(want, encoding="utf-8")
            lines.append(f"updated  {name}")
        if not check:
            path = package.dir / readmes.README
            more, wrong = page(path, path.relative_to(root).as_posix(),
                               lambda p=package: {programs.SECTION: partial(programs.commands, p)}, whole=False, check=False, kept=tuple(readmes.SECTIONS))
            lines, bad = [*lines, *more], bad or wrong
    return lines, bad


def start(root: Path, config: dict[str, Any]) -> tuple[list[str], bool]:
    """Write SECURITY.md where there is none, and put in each released package's README the
    sections it lacks. Run again, it only lists what may be said twice."""
    lines, bad = start_security(root, config)
    if bad:
        return lines, bad
    repo = Repository(root, config)
    for package in readmes.packages(repo):
        path = package.dir / readmes.README
        name, text = path.relative_to(root).as_posix(), path.read_text(encoding="utf-8")
        held = sections_in(path)
        if package.released is None and not held:
            continue
        missing = readme_start.lacks(package, held) if package.released is not None else []
        makers = {n: partial(make, package) for n, make in readmes.SECTIONS.items()}
        new = text
        try:
            if missing:
                opened = readme_start.opened(text, unshown(text), missing, marks)
                new = made(opened, makers, whole=False, kept=(programs.SECTION,))
            found = [*readme_start.under(unshown(text), text, missing), *readme_start.repeats(package, new, BLOCK)]
        except Unsaid as e:
            lines, bad = [*lines, *(f"pubrules: {name}: {line}" for line in str(e).splitlines())], True
            continue
        if missing:
            path.write_text(new, encoding="utf-8")
            lines.append(f"updated  {name} (new: {listed(missing)})")
        lines += readme_start.told(name, found)
    return lines, bad


def start_security(root: Path, config: dict[str, Any]) -> tuple[list[str], bool]:
    """Write SECURITY.md where there is none: every section that applies, and the heading of
    the part a person writes."""
    path = root / PAGE
    if path.exists():
        if sections_in(path):
            return [], False
        return [f"pubrules: {PAGE} is already here; put the sections' comments in it "
                "(`pubrules sync` says which it lacks)"], True
    repo = Repository(root, config)
    name = repo.release.get("name") or repo.slug.rsplit("/", 1)[-1]
    parts = ["# Security"]
    for key, section in SECTIONS.items():
        if key == "checks":
            parts += [f"## {THREATS.format(name=name)}", UNWRITTEN.format(name=name)]
        if section.applies(repo):
            parts += [f"## {section.title}", "\n".join(marks(key))]
    try:
        text = made("\n\n".join(parts) + "\n", security_makers(repo), whole=True)
    except Unsaid as e:
        return [f"pubrules: {PAGE}: {line}" for line in str(e).splitlines()], True
    path.write_text(text, encoding="utf-8")
    return [f"wrote    {PAGE}; write its part \"{THREATS.format(name=name)}\"",
            "its report link works once \"Private vulnerability reporting\" is on in the repository's security settings"], False


def main(root: Path, config: dict[str, Any], args: Any) -> int:
    lines, bad = (start(root, config) if args.start else
                  (ask if args.programs else run)(root, config, check=args.check))
    for line in lines:
        print(line, file=sys.stderr if line.startswith("pubrules:") else sys.stdout)
    if not lines:
        found = [p for p in (root / PAGE, *(r.dir / readmes.README for r in readmes.packages(Repository(root, config))))
                 if p.is_file() and MARK.search(unshown(p.read_text(encoding="utf-8")))]
        names = [p.relative_to(root).as_posix() for p in found]
        print(f"the generated sections of {listed(names)} are current" if names
              else f"neither {PAGE} nor a README has a generated section")
    return 1 if bad else 0
