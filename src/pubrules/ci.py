"""The CI `pubrules sync` writes from the `ci` block of pubrules.json.

`pubrules sync` writes one workflow, .github/workflows/ci.yml, whose one job
`ci` calls this pubrules' entry workflow for the repository's kind
(python-ci.yml, node-ci.yml, rust-ci.yml, service-ci.yml or content-ci.yml),
pinned to the commit of this pubrules' release tag with the version in a
comment (refs.py): the one pin of pubrules a repository holds. The entry
runs each job as its own reusable workflow (job-*.yml) by `./`, which GitHub
resolves to the entry's own commit. What runs where is decided here and
handed to the entry as `plan` (plan_of): for each GitHub event, the jobs it
runs and how. The entry only obeys it, so a job an event does not run shows
as skipped, which `passed` takes.

    "ci": {
      "language": "node",
      "events": ["pr", "queue", "main", "nightly"],
      "cron": "17 3 * * *",
      "with": {"browser-test": "npm run test:browser", "coverage-report": "coverage/"},
      "jobs": {"review": false, "sonar": {"events": ["pr", "main"]}},
      "release": {"pubrel": "0.5.4", "with": {}},
      "tools": [{"crate": "some-cli", "git": "https://github.com/example-org/some-cli",
                 "tag": "v1.2.3"}]
    }

`language` is a utility's, node or python; without it, a package.json
with no pyproject.toml beside it makes it node. A rust, service or content
repository's CI is its kind's. `events` are what ci.yml runs on: pr (pull
requests), queue (the merge queue's runs of them, `merge_group`, so the
checks a ruleset requires report on the queue's merge too), main (pushes to
main) and nightly (the schedule `cron`, and by hand); pr, queue and main by
default, and all four for Rust. The queue runs every job a pull request
does, and the heavy ones (Rust's msrv, fuzz and cross) besides, so a pull
request gets its answer sooner and nothing merges untested. Where the queue
would run nothing a pull request does not, it runs the pull request's jobs.
A repository without a merge queue (a user's, or a private one) leaves
`queue` out, and its pull requests run the heavy jobs. `with` gives the
jobs' inputs: each goes to every job that takes it, and an input no job
takes stops sync. A job runs on the events JOBS gives it unless `jobs`
narrows them, and `false` drops it, as a private repository drops review.
The browser job runs only when `with` gives a browser-test, and a
service's terraform and tests jobs only when it gives a terraform-dir and
a test. A Python package's or a service's lint job (job-python-lint.yml,
Ruff's check and format check with the managed pubrules-ruff.toml) runs
only when `with` gives a lint command, such as "make lint". Rust's jobs are
the ones the Rust crate standard asks for here, from the rules and
pubrules.json's exceptions, and sync writes each job's required make
targets into `plan`, so a change to either shows as a change there.
`release` adds a job calling pubrel's release workflow on pull requests,
in the queue and on main, after `ci` passed, at the pubrel it names (where
it names none, the one ci.yml already pins, or else pubrel's latest
release; the nightly moves it), passing it the release app's
RELEASE_APP_CLIENT_ID and RELEASE_APP_KEY from pubrel 0.9.0, the first to
take its client id (RELEASE_APP_ID and RELEASE_APP_KEY from 0.6.1, the
first to take them), so `pubrel tag` tags with the app the tag ruleset lets
through; the repository's own release workflow gets the client id and key;
`false` leaves it out, and a service, which deploys, has none, nor has a
content repository, which pubrules neither releases nor deploys. A content
repository's CI is its checks (the managed files in step, and shellcheck
on its **/*.sh unless `with` gives shellcheck) and, when `with` gives a
test, the tests job, which runs the checks its own tooling makes; it has
no scan. `{"uses": "local"}` calls the repository's own
.github/workflows/release.yml instead, as pubrel does, so a change to its
release workflow is tested before it ships.
From pubrel 0.13.0 that workflow can ask an engine for the release app's token
in place of holding its key, so the job passes no secret: `release.engine` is
the engine's address, the convergence engine's where the protect block names a
`release_app`, or false for none, and then the key is passed as before.
`release.app-environment` names an environment, which main alone may enter, that
holds RELEASE_APP_KEY for the day the engine is broken (environments.py makes
it); the secrets line stays there, since GitHub gives a called workflow its
environment's secret only where the caller names it. `{"uses": "local"}` has no
pubrel version to go by, so there the engine is only what `release.engine` says.
`release.label: true` adds the label-release job: on a push to main, after
`ci` and `release` passed, it calls pubrules' own release workflow at this
pubrules' tag (never a commit: the convergence engine takes a release only
from that workflow at a tag, and checks the tag's commit itself). A merged
pull request labelled `release-<package>` is checked with `pubrel ready`, and
cut by the engine once a member of package-release-squad approves the
environment `release-<package>` (label_release.py).

`tools` lists what a Rust repository's functional suite drives: each crate
is installed from its git repository at its tag, by `cargo install --locked`,
and the nightly moves each tag to the latest release of that repository.

`runs-on` names the runners: a label, such as a self-hosted runner scale
set's, for every job, or an object of labels by job name with "default" for
the rest, such as {"default": "my-runners", "review": "ubuntu-latest"}. It
goes into `plan`, and the entry gives it to each job as its `runs-on`
input, tested and passed included, and to the site job and pubrel's release
workflow in ci.yml. Rust's test job runs on its os-matrix instead. pubrel's
release workflow takes it from pubrel 0.7.0, which installs Rust on a
runner without it; an older pubrel's runs on GitHub's runners. Without it
every job runs on ubuntu-latest.

The jobs on "default" (every job, for a single label) follow the GitHub
variable CI_RUNS_ON when the run starts, an organization's or the
repository's: when it holds "ubuntu-latest" or one of the labels runs-on
names, they run there; any other value, or none, leaves them on the
default. A job runs-on names itself stays where it is named. So an
organization moves its repositories between its own runners and GitHub's
by setting one variable, without a sync, and a mistyped one moves nothing.
A workflow of the repository's own that names a runner other than
GitHub's (ubuntu-, windows-, macos-) literally as its `runs-on` fails
`sync --check`: it takes the same expression from that label
(`pubrules sync --check` prints it), or ends the line with `# pinned` to
stay on that label.

With pubrules.json's `"pubtest": {"cassettes": true}`, every job that runs
the suite (Node's test and browser, Python's functional and browser, Rust's
functional, a service's or content repository's tests) checks out the
private `<owner>/<repo>-data`, where pubtest's cassettes are, and moves it
beside the checkout, where pubtest looks, as on a developer's machine: input
data-repo, with the data reader app's DATA_APP_CLIENT_ID (a secret, or the
repository's variable, starting Iv) and DATA_APP_KEY, passed by name, for a
token of that one repository that can only read its contents. A missing
client id or key, a client id that does not start Iv, or a missing data
repository fails the job, saying what to set. A pull request from a fork,
or Dependabot's, gets no secrets, so the job fails saying so, rather than
pass a suite it could not run. `"cassettes": "DIR"`, which keeps them in
the repository itself, and no pubtest block, change nothing.

A repository that deploys a static site with a deploy-static action (a
workflow of its own uses it, or pubrules.json has a `site` block) gets a
`site` job in ci.yml, on pull requests and in the merge queue: it builds the
site (`site.pr_build`, else `site.build`, else nothing) and runs the
deploy-static its deploy workflow pins, with check-only, on `site.check_dir`
(else the `dir` that workflow gives it). `ci` waits for it and `passed`
takes its result, so a site that would fail to deploy fails the pull
request.

    "site": {"check_dir": "public", "pr_build": "npm run build:sample",
             "url": "https://example.eu/"}

The entry ends in `passed` (the check a ruleset requires, `ci / passed`),
which passes only when every job succeeded or was skipped because `plan`
does not run it on that event.

The merge queue runs ci.yml on the pull request merged into main, and
merging moves main to that very commit, so the push would test it again.
Both start instead with `tested` (job-tested.yml), which looks for a
successful run of ci.yml on a pull request or in the queue on the commit's
tree: found, the jobs it ran are skipped, and on main the scan runs (with
that run's coverage, since SonarQube Cloud measures main from a push to it)
and the release; not found, as without a queue, every job runs as before.
The merge queue never scans: SonarQube Cloud analyses pull requests and
main and refuses the queue's gh-readonly-queue branch, the pull request's
run scanned the change, and main's push scans the merge. On that push the scan
only reports (job-sonar.yml's report-only), so a gate that turned red there, or
SonarQube Cloud being down, holds no release. Every check reads under `ci`:
`ci / passed`, and `ci / <job> / <job>` for each job, such as
`ci / sonar / sonar`.

ci.yml is the only workflow sync writes: it removes the per-event pr.yml,
queue.yml, main.yml and nightly.yml earlier pubrules wrote, by their
header, and stops rather than write over a ci.yml of the repository's own.
`python -m pubrules.ci`, run in pubrules' own checkout, writes the entry
workflows from JOBS and the job workflows' inputs.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, NoReturn

from . import __version__
from .refs import ENGINE, owner, ref, release_commit
from .stopped import Settings, Stopped

EVENTS = ("pr", "queue", "main", "nightly")
DEFAULT_EVENTS = ("pr", "queue", "main")
# The jobs too slow to hold up every push to a pull request: they run in
# the merge queue, before anything merges, and on main and the nightly.
HEAVY = ("queue", "main", "nightly")
# Paths no test reads, unless code names them: a pull request that changes
# only these tests nothing a tested tree did not (job-tested.yml). The
# release still runs on it, and so do the scan and a service's managed-file
# checks; every job that builds, tests or audits code is skipped, since none
# of its inputs changed. A content repository's jobs check those very
# files, so none is skipped there.
NOCODE = ("audit/**", "docs/**", "CHANGELOG.md", "corpus/publets/*/unreleased/*.json")
# What a release pull request changes besides NOCODE (job-tested.yml): its records,
# and the manifests whose version lines it moves.
RELEASE_ONLY = {"records": ["corpus/**"],
                "versions": ["pyproject.toml", "Cargo.toml", "**/Cargo.toml", "Cargo.lock", "package.json", "package-lock.json"]}
NOCODE_KEPT = ("checks", "sonar")
CRON = "17 3 * * *"
TRIGGERS = {
    "pr": "  pull_request:\n",
    "queue": "  merge_group:\n",
    "main": "  push: { branches: [main] }\n",
    "nightly": "  schedule: [{ cron: 'CRON' }]\n  workflow_dispatch:\n",
}
# The events the release workflow runs on: a pull request records and
# checks its release; a push to main tags and releases it. The merge
# queue's run of a pull request (merge_group) only reports the check:
# pubrel tags from a push to main alone.
RELEASE_EVENTS = ("pr", "queue", "main")
# The events the site is checked on, before anything deploys it.
SITE_EVENTS = ("pr", "queue")
# Jobs the merge queue never runs: SonarQube Cloud analyses pull requests
# and main, and refuses the queue's gh-readonly-queue branch. The pull
# request's run scanned the change, and main's push scans the merge.
NOT_QUEUED = ("sonar",)
SETTINGS = ("language", "events", "cron", "with", "jobs", "release", "tools", "runs-on")
HEADER = ("# Written by `pubrules sync` from the ci block of pubrules.json. Do not edit:\n"
          "# change pubrules.json and run `pubrules sync`.\n")


@dataclass(frozen=True)
class Job:
    """One job: the reusable workflow it calls, the inputs it takes, and
    the jobs whose results it waits for, where they run."""
    workflow: str
    inputs: tuple[str, ...] = ()
    needs: tuple[str, ...] = ()
    events: tuple[str, ...] = EVENTS
    when: str | None = None  # the input it runs only when given
    secrets: bool = False
    fixed: dict[str, str] = field(default_factory=dict)  # inputs pubrules gives
    # Inputs that are pubrules' to give, whether or not this language gives
    # them, never the repository's.
    internal: tuple[str, ...] = ()
    # Inputs this kind gives unless the ci block's `with` does: the
    # workflow's own default suits another kind.
    defaults: dict[str, str] = field(default_factory=dict)
    # Rust: the job of the Rust crate standard this one runs. Its required
    # targets, if it has any, go in the input `required`; with none, or a
    # workflow job the standard does not turn on, the job is left out.
    standard: str | None = None
    # Its runners come from an input of its own (os-matrix), so `runs-on`
    # does not reach it.
    matrix: bool = False
    # It runs the repository's suite, on pubtest's steps: with pubrules.json's
    # "pubtest": {"cassettes": true} it checks out the data repository, where
    # pubtest's cassettes are (input data-repo, and the data reader app's secrets).
    suite: bool = False
    # It writes to storage with the job's own GitHub OIDC token (id-token: write), which
    # ci.yml and the entry grant this job alone.
    oidc: bool = False


NODE_TEST = ("node-version", "python-version", "apt-packages", "setup", "test", "sync-check",
             "coverage-report", "fuzz-runs", "fuzz-runs-scheduled")
PYTHON_TEST = ("python-version", "apt-packages", "setup", "test", "sync-check",
               "coverage-report", "fuzz-runs", "fuzz-runs-scheduled")
SONAR_INTERNAL = ("reports", "layout", "coverage-run", "report-only")
# On a push to main the scan only reports: the pull request was held to the
# gate, and a release must not wait for SonarQube Cloud.
SONAR_REPORTS = {"report-only": "${{ github.event_name == 'push' }}"}
RUST_REQUIRED = ("required",)
DATA_REPO = ("data-repo",)
# The home node a repository has attached, its variable, which ci.yml gives the
# job that goes out through it, and the secret that joins the tailnet there.
EGRESS = ("egress-node",)
EGRESS_NODE = "${{ vars.EGRESS_NODE }}"
EGRESS_SECRETS = {"TS_EGRESS_OAUTH_SECRET": "${{ secrets.TS_EGRESS_OAUTH_SECRET }}"}
# The internal inputs ci.yml gives the entry, which passes each on as it is.
PASSED_ON = ("tools", "data-repo", "layout", "egress-node")
JOBS: dict[str, dict[str, Job]] = {
    "node": {
        "test": Job("job-node-test.yml", NODE_TEST, internal=DATA_REPO, suite=True),
        "browser": Job("job-node-browser.yml",
                       ("node-version", "apt-packages", "setup", "browser-setup", "browser-test",
                        "browser-coverage-report"), when="browser-test", internal=DATA_REPO, suite=True),
        "audit": Job("job-node-audit.yml", ("node-version",)),
        "osv": Job("job-osv.yml"),
        "review": Job("job-review.yml", events=("pr",)),
        "sonar": Job("job-sonar.yml", ("sonar-args",), needs=("test", "browser"), secrets=True,
                     fixed={**SONAR_REPORTS, "reports": "sonar.javascript.lcov.reportPaths=*"},
                     internal=SONAR_INTERNAL),
    },
    "python": {
        "functional": Job("job-python-functional.yml", PYTHON_TEST, internal=DATA_REPO, suite=True),
        "browser": Job("job-python-browser.yml",
                       ("python-version", "apt-packages", "setup", "browser-setup", "browser-test",
                        "browser-coverage-report"), when="browser-test", internal=DATA_REPO, suite=True),
        "lint": Job("job-python-lint.yml", ("python-version", "setup", "lint"), when="lint"),
        "audit": Job("job-python-audit.yml", ("python-version", "audit-requirements")),
        "osv": Job("job-osv.yml"),
        "review": Job("job-review.yml", events=("pr",)),
        "sonar": Job("job-sonar.yml", ("sonar-args",), needs=("functional", "browser"), secrets=True,
                     fixed={**SONAR_REPORTS,
                            "reports": "sonar.python.coverage.reportPaths=*.xml "
                                       "sonar.javascript.lcov.reportPaths=lcov.info"},
                     internal=SONAR_INTERNAL),
    },
    "rust": {
        "gates": Job("job-rust-gates.yml", ("python-version", "gates"), internal=RUST_REQUIRED,
                     standard="gates"),
        "test": Job("job-rust-test.yml", ("os-matrix", "test-args"), needs=("gates",),
                    standard="test", matrix=True),
        "functional": Job("job-rust-functional.yml",
                          ("python-version", "apt-packages", "functional",
                           "cargo-llvm-cov-version"), needs=("gates",), secrets=True,
                          internal=(*RUST_REQUIRED, "tools", *DATA_REPO), standard="functional", suite=True),
        "msrv": Job("job-rust-msrv.yml", needs=("gates",), events=HEAVY, standard="msrv"),
        "fuzz": Job("job-rust-fuzz.yml",
                    ("python-version", "fuzz-seconds", "fuzz-seconds-scheduled", "cargo-fuzz-version"),
                    needs=("gates",), events=HEAVY, standard="fuzz"),
        "cross": Job("job-rust-cross.yml", ("python-version", "cross-targets", "cross-test-args"),
                     needs=("gates",), events=HEAVY, standard="cross"),
        "audit": Job("job-rust-audit.yml", ("cargo-deny-version", "cargo-vet-version"),
                     internal=RUST_REQUIRED, standard="audit"),
        "osv": Job("job-osv.yml"),
        "review": Job("job-review.yml", events=("pr",)),
        "toolchains": Job("job-rust-toolchains.yml", ("scheduled-toolchains", "test-args"),
                          needs=("gates",), events=("nightly",)),
        "sonar": Job("job-sonar.yml", ("sonar-args",), needs=("functional",), secrets=True,
                     fixed={**SONAR_REPORTS,
                            "reports": "sonar.rust.lcov.reportPaths=lcov.info "
                                       "sonar.python.coverage.reportPaths=*.xml"},
                     internal=SONAR_INTERNAL),
    },
    # A service deploys rather than releases: no release. Public code is
    # scanned, a service's too; a private service, which SonarQube Cloud
    # does not analyse for free, drops the scan with "jobs": {"sonar": false}.
    "service": {
        "checks": Job("job-service-checks.yml", ("python-version", "shellcheck", "sync-check")),
        "terraform": Job("job-service-terraform.yml", ("terraform-dir",), when="terraform-dir"),
        "tests": Job("job-service-tests.yml", ("python-version", "apt-packages", "setup", "test", "coverage-report",
                                               "fetch-depth"),
                     when="test", internal=DATA_REPO, suite=True),
        "lint": Job("job-python-lint.yml", ("python-version", "setup", "lint"), when="lint"),
        "sonar": Job("job-sonar.yml", ("sonar-args",), needs=("tests",), secrets=True,
                     fixed={**SONAR_REPORTS,
                            "reports": "sonar.python.coverage.reportPaths=*.xml "
                                       "sonar.javascript.lcov.reportPaths=lcov.info"},
                     internal=SONAR_INTERNAL),
    },
    # Authored content, private, that pubrules neither releases nor deploys:
    # the managed files in step and its shell scripts checked, and its own
    # tooling's checks as the tests job, when it names a test. No scan: there
    # is no code for SonarQube Cloud to analyse, and it would not analyse a
    # private repository for free.
    "content": {
        "checks": Job("job-service-checks.yml", ("python-version", "shellcheck", "sync-check"),
                      defaults={"shellcheck": "**/*.sh"}),
        "tests": Job("job-service-tests.yml", ("python-version", "apt-packages", "setup", "test", "coverage-report",
                                               "fetch-depth"),
                     when="test", internal=DATA_REPO, suite=True),
        # The nightly's link check, out through the home node the repository
        # has attached (its variable EGRESS_NODE), when its with names one.
        "links": Job("job-doc-links.yml", ("python-version", "apt-packages", "setup", "links"),
                     events=("nightly",), when="links", internal=EGRESS, oidc=True),
    },
}
# Kinds that never release: a service deploys, and content is versioned, if
# at all, by its own tooling.
UNRELEASED = {"service": "a service, which deploys rather than releases",
              "content": "a content repository, which pubrules neither releases nor deploys"}
# The languages a utility can be; a rust, service or content repository is its kind.
UTILITY = ("node", "python")
# Where SonarQube Cloud finds the code and its tests, by language: the
# directories that hold code, in the order tried, and those that hold
# tests. Without them it reads the whole repository as code, and warns that
# some of it looks like tests. Each is given only when the repository has
# it, since the scan fails on a directory that is not there.
# A Python library's S8565 set aside (layout's docstring says why).
LOCKFILE_RULE = "sonar.issue.ignore.multicriteria"
LAYOUT = {"python": (("src",), ("tests",)),
          "rust": (("src", "crates"), ("tests", "fuzz", "benches"))}

# What a tool in the ci block's `tools` is: what cargo installs, and from where.
TOOL = ("crate", "git", "tag")
CRATE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]*")
TOOL_GIT = re.compile(r"https://[A-Za-z0-9.-]+(?::[0-9]+)?(?:/[A-Za-z0-9_.-]+)+/?")
TOOL_TAG = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.+-]*")
# The git repositories whose latest release the nightly can read.
GITHUB_REPO = re.compile(r"https://github\.com/(?P<repo>[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+?)"
                         r"(?:\.git)?/?")

# The checkout the site job runs, pinned as pubrules' own workflows pin it.
CHECKOUT = "actions/checkout@fbc6f3992d24b796d5a048ff273f7fcc4a7b6c09 # v5.1.0"
SITE = ("check_dir", "pr_build", "build", "url")
# A use of a deploy-static action, from whichever repository ships it,
# with what follows `@` up to the end of the line: the site job runs that
# same pin, so pubrules holds no pin of its own for it.
DEPLOY_STATIC = re.compile(r"(?P<uses>[A-Za-z0-9][A-Za-z0-9-]*/[A-Za-z0-9_.-]+/actions/deploy-static@[^\s#]+"
                           r"(?:[ \t]+#[ \t]*v[0-9][^\s]*)?)")
# deploy-static's `dir`, in the lines of the step that uses it.
DEPLOY_DIR = re.compile(r"""^\s*(?:with:\s*\{[^}\n]*?\b)?dir:\s*['"]?([^'"\s,}]+)""", re.M)

# The first pubrel whose release workflow takes the release app's secrets,
# and the first that takes its client id in place of its id. Passing a
# secret a reusable workflow does not declare fails the caller.
RELEASE_APP_FROM = (0, 6, 1)
RELEASE_CLIENT_ID_FROM = (0, 9, 0)
# The first whose release workflow takes an engine's address and app-environment, and whose
# job on main asks for id-token: write. GitHub starts nothing where a called workflow's job
# asks for more than its caller allows, so the right comes with the pin.
RELEASE_ENGINE_FROM = (0, 13, 0)
# A client id is no secret: an organization secret, or the variable a
# github_app block's client_id sends.
RELEASE_SECRETS = ("    secrets: { RELEASE_APP_CLIENT_ID: '${{ secrets.RELEASE_APP_CLIENT_ID || vars.RELEASE_APP_CLIENT_ID }}', "
                   "RELEASE_APP_KEY: '${{ secrets.RELEASE_APP_KEY }}' }\n")
RELEASE_ID_SECRETS = ("    secrets: { RELEASE_APP_ID: '${{ secrets.RELEASE_APP_ID }}', "
                      "RELEASE_APP_KEY: '${{ secrets.RELEASE_APP_KEY }}' }\n")


def pubrel_from(pubrel: str, first: tuple[int, int, int]) -> bool:
    """Whether pubrel `pubrel` is release `first` or later."""
    parts = []
    for part in pubrel.split("-", 1)[0].split(".")[:3]:
        if not part.isdigit():
            return False
        parts.append(int(part))
    return tuple(parts) >= first


def takes_app(pubrel: str) -> bool:
    """Whether pubrel `pubrel`'s release workflow takes the app's secrets."""
    return pubrel_from(pubrel, RELEASE_APP_FROM)


def release_engine(release: dict[str, Any], config: dict[str, Any], stop: Callable[[str], NoReturn]) -> dict[str, str]:
    """The inputs a release workflow that can ask an engine is given: the engine's address and
    the environment that holds the app's key, each where there is one."""
    app = (config.get("protect") or {}).get("release_app") if isinstance(config.get("protect"), dict) else None
    engine = release.get("engine", ENGINE if app and "uses" not in release else False)
    if engine is not False and not (isinstance(engine, str) and ENGINE_URL.fullmatch(engine)):
        stop("release.engine must be an https address, or false")
    environment = release.get("app-environment", "")
    if "app-environment" in release and not (engine and isinstance(environment, str) and ENVIRONMENT.fullmatch(environment)):
        stop("release.app-environment must be an environment's name, beside an engine")
    return {**({"engine": engine} if engine else {}), **({"app-environment": environment} if environment else {})}


def engine_job(asks: dict[str, str]) -> str:
    """The secrets and permissions of a release job whose workflow can ask an engine."""
    keeps = "" if asks.get("engine") and not asks.get("app-environment") else RELEASE_SECRETS
    return keeps + "    permissions:\n      contents: write\n      id-token: write\n"


def release_secrets(pubrel: str) -> str:
    """The secrets line pubrel `pubrel`'s release workflow takes: the app's
    client id and key from 0.9.0, its id and key from 0.6.1, none before."""
    if pubrel_from(pubrel, RELEASE_CLIENT_ID_FROM):
        return RELEASE_SECRETS
    return RELEASE_ID_SECRETS if takes_app(pubrel) else ""


ENGINE_URL = re.compile(r"https://[A-Za-z0-9.-]+(:\d+)?")  # no path: it is the OIDC token's audience too
ENVIRONMENT = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")

# The first pubrel whose release workflow takes runs-on.
RELEASE_RUNS_ON_FROM = (0, 7, 0)


# Inputs the release workflow takes besides pubrel-version, by language.
RELEASE_WITH = {"rust": {"semver-checks-version": "0.51.0"}}
# The events a language runs on unless the ci block names them: Rust adds
# the nightly, for longer fuzzing and the latest stable and beta Rust.
LANGUAGE_EVENTS = {"rust": EVENTS}


def stop(text: str) -> NoReturn:
    raise Settings(f"pubrules: pubrules.json's ci {text}")


def is_node(root: Path) -> bool:
    """A Node package: a package.json, and no pyproject.toml beside it."""
    return (root / "package.json").exists() and not (root / "pyproject.toml").exists()


def plan(config: dict[str, Any], root: Path) -> dict:
    """What the Rust crate standard requires here: the make targets of each
    job and the workflow jobs it turns on, as `pubrules required` gives them."""
    from . import conform, standard  # noqa: PLC0415
    rules = standard.load()
    waived, _, _ = conform.exceptions(config, {r["id"] for r in rules["rules"]})
    # Before there is a crate, every rule a library would meet.
    library = not (root / "Cargo.toml").exists() or standard.has_library(root)
    return standard.required(rules, library, frozenset(waived))


def planned(job: Job, rules: dict | None) -> bool:
    """Whether the standard asks for this job: some required targets, or a
    workflow job it turns on."""
    if job.standard is None or rules is None:
        return True
    if job.standard in rules["targets"]:
        return bool(rules["targets"][job.standard])
    return job.standard in rules["jobs"]


def settings(config: dict[str, Any], root: Path) -> dict[str, Any] | None:
    """The ci block, checked and filled in, or None when pubrules.json has
    none and the repository writes its own workflows."""
    given = config.get("ci")
    if given is None:
        return None
    kind = config.get("kind")
    if not isinstance(given, dict):
        stop('block must be an object, such as {"with": {"test": "npm test"}}')
    unknown = sorted(set(given) - set(SETTINGS))
    if unknown:
        stop(f"block has no setting {', '.join(unknown)}; it takes {', '.join(SETTINGS)}")
    if kind == "utility":
        language = given.get("language", "node" if is_node(root) else "python")
        if language not in UTILITY:
            stop(f"language must be one of {', '.join(UTILITY)}, not {language!r}")
    else:
        language = kind
        if "language" in given and given["language"] != kind:
            stop(f"language is for a utility; a {kind} repository's CI is {kind}'s")
    table = JOBS[language]
    events = given.get("events", list(LANGUAGE_EVENTS.get(language, DEFAULT_EVENTS)))
    if not isinstance(events, list) or not events or not set(events) <= set(EVENTS):
        stop(f"events must list some of {', '.join(EVENTS)}")
    if "queue" in events and "pr" not in events:
        stop("events lists queue without pr: the merge queue runs pull requests")
    cron = given.get("cron", CRON)
    if not isinstance(cron, str) or len(cron.split()) != 5:
        stop(f"cron must be a schedule of five fields, such as {CRON!r}")
    inputs = given.get("with", {})
    if not isinstance(inputs, dict) or not all(
            isinstance(v, (str, bool, int, float)) for v in inputs.values()):
        stop("with must be an object of the jobs' inputs: strings, numbers or true/false")
    taken = {i for job in table.values() for i in job.inputs}
    unknown = sorted(set(inputs) - taken)
    if unknown:
        stop(f"with gives {', '.join(unknown)}, which no {language} job takes; "
             f"they take {', '.join(sorted(taken))}")
    overrides = given.get("jobs", {})
    if not isinstance(overrides, dict):
        stop('jobs must be an object, such as {"review": false}')
    listed = tools(given)
    if listed and language != "rust":
        stop(f"tools is for a Rust repository's functional job; {language} has none")
    runners = runs_on(given, table)
    rules = plan(config, root) if language == "rust" else None
    jobs: dict[str, tuple[str, ...]] = {}
    for name, job in table.items():
        override = overrides.get(name, {})
        if override is False:
            continue
        if not isinstance(override, dict) or set(override) - {"events"}:
            stop(f'jobs.{name} must be false or {{"events": [...]}}')
        on = override.get("events", list(job.events))
        if not isinstance(on, list) or not set(on) <= set(EVENTS):
            stop(f"jobs.{name}.events must list some of {', '.join(EVENTS)}")
        if job.when and inputs.get(job.when, "") == "":
            continue
        if set(job.events) == {"nightly"} and "nightly" not in events:
            stop(f'with.{job.when} runs on the nightly: add "nightly" to events')
        if not planned(job, rules) or (name == "cross" and inputs.get("cross-targets") == "[]"):
            continue
        jobs[name] = tuple(e for e in EVENTS if e in on and (e in events or e == "queue")
                           and not (name in NOT_QUEUED and e == "queue"))
    unknown = sorted(set(overrides) - set(table))
    if unknown:
        stop(f"jobs names {', '.join(unknown)}, which {language} has not; it has {', '.join(table)}")
    # The queue runs jobs of its own only when it runs a job pull requests
    # do not; else it runs the pull request's, with the queue's jobs among
    # them. Without a queue, its jobs run on pull requests instead.
    separate = "queue" in events and any("queue" in on and "pr" not in on for on in jobs.values())
    if not separate:
        events = [e for e in events if e != "queue"]
        jobs = {name: tuple(e for e in EVENTS if e in events and (
                    e in on or (e == "pr" and "queue" in on))) for name, on in jobs.items()}
    release = given.get("release", language not in UNRELEASED)
    if language in UNRELEASED and release is not False:
        stop(f"release is not for {UNRELEASED[language]}")
    if release is True:
        release = {}
    if release is not False:
        if not isinstance(release, dict) or set(release) - {"pubrel", "with", "uses", "label", "engine", "app-environment"}:
            stop('release must be true, false or {"pubrel": "0.5.4", "with": {...}}')
        label = release.get("label", False)
        if not isinstance(label, bool):
            stop("release.label must be true or false")
        extra = release.get("with", {})
        if not isinstance(extra, dict):
            stop("release.with must be an object of the release workflow's inputs")
        asks = release_engine(release, config, stop)
        if "uses" in release:
            # pubrel itself: its own release workflow, from the checkout.
            if release["uses"] != "local" or "pubrel" in release:
                stop('release.uses can only be "local", the repository\'s own '
                     '.github/workflows/release.yml, and then names no pubrel')
            release = {"local": True, "with": {**extra, **asks}, "label": label, "asks": asks}
        else:
            pubrel = release["pubrel"] if "pubrel" in release else pinned_pubrel(config, root)
            if not isinstance(pubrel, str) or not pubrel[:1].isdigit():
                stop('release.pubrel must be a version, such as "0.5.4"')
            release = {"pubrel": pubrel, "label": label, "asks": asks,
                       "with": {**RELEASE_WITH.get(language, {}), **extra,
                                **(asks if pubrel_from(pubrel, RELEASE_ENGINE_FROM) else {})}}
    return {"language": language, "events": [e for e in EVENTS if e in events], "cron": cron,
            "with": inputs, "jobs": jobs, "release": release, "layout": layout(language, root, kind),
            "site": site(config, root), "tools": listed, "runs-on": runners,
            "targets": rules["targets"] if rules else {}, "data-repo": data_repo(config)}


# pubtest's cassettes, by pubrules.json's pubtest block (pubtest's GRAMMAR.md,
# "Record and replay"): true keeps them in the private data repository,
# <owner>/<repo>-data, which pubtest reads beside the checkout; "DIR" keeps them
# in the repository itself, which its own checkout brings.
PUBTEST = "pubtest"
CASSETTES = ('cassettes must be true, false or a directory inside the repository, such as '
             '"tests/cassettes"')
# What the suite's jobs are passed to read the data repository: the Sustenaut
# data reader app's (contents and metadata read, nothing else) client id, which
# actions/create-github-app-token takes in place of the deprecated app id, an
# organization's or the repository's secret or the repository's variable
# (pubsec app-secrets sends an app's client_id as a variable), and its key.
DATA_SECRETS = {"DATA_APP_CLIENT_ID": "${{ secrets.DATA_APP_CLIENT_ID || vars.DATA_APP_CLIENT_ID }}",
                "DATA_APP_KEY": "${{ secrets.DATA_APP_KEY }}"}


def data_repo(config: dict[str, Any]) -> bool:
    """Whether the suite's jobs check out the data repository: pubrules.json's
    "pubtest": {"cassettes": true}. False without the block, with "cassettes":
    false or with a directory of the repository's own."""
    block = config.get(PUBTEST)
    if block is None:
        return False
    if not isinstance(block, dict):
        raise Settings('pubrules: pubrules.json\'s pubtest block must be an object, such as {"cassettes": true}')
    cassettes = block.get("cassettes", False)
    if isinstance(cassettes, str):
        rel = Path(cassettes)
        if not cassettes.strip() or "\n" in cassettes or rel.is_absolute() or ".." in rel.parts:
            raise Settings(f"pubrules: pubrules.json's pubtest {CASSETTES}, not {json.dumps(cassettes)}")
        return False
    if not isinstance(cassettes, bool):
        raise Settings(f"pubrules: pubrules.json's pubtest {CASSETTES}, not {json.dumps(cassettes)}")
    return cassettes


def pinned_pubrel(config: dict[str, Any], root: Path) -> str:
    """The pubrel a release job calls where ci.release names none: the one the
    workflows sync last wrote pin, else its latest release (releases.py),
    which the nightly then moves."""
    from .refs import RELEASE_PIN  # noqa: PLC0415
    for name in (PATH, *OLD):
        written = root / name
        if written.is_file() and is_generated(text := written.read_text(encoding="utf-8")):
            if m := RELEASE_PIN.search(text):
                return m["version"]
    from .releases import version  # noqa: PLC0415
    return version("pubrel", owner(config))


# A runner label: GitHub's, such as ubuntu-latest, or a self-hosted runner
# scale set's name.
LABEL = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]*")
# The jobs pubrules writes into the workflow itself, besides the table's.
OWN_JOBS = ("tested", "passed", "site", "release")


def runs_on(given: dict[str, Any], table: dict[str, Job]) -> dict[str, str]:
    """The ci block's `runs-on`, checked: the runner label of each job that
    has one, by job name, under "default" for every other. Empty without
    it, so nothing is written and every job runs on ubuntu-latest."""
    value = given.get("runs-on")
    if value is None:
        return {}
    if isinstance(value, str):
        value = {"default": value}
    if not isinstance(value, dict) or not value:
        stop('runs-on must be a runner label, such as "my-runners", or an object of them '
             'by job, such as {"default": "my-runners", "review": "ubuntu-latest"}')
    named = [n for n, job in table.items() if not job.matrix]
    allowed = ("default", *named, *OWN_JOBS)
    unknown = sorted(set(value) - set(allowed))
    if unknown:
        matrix = sorted(n for n in unknown if n in table)
        if matrix:
            stop(f"runs-on names {', '.join(matrix)}, whose runners its os-matrix input gives")
        stop(f"runs-on names {', '.join(unknown)}; it takes {', '.join(allowed)}")
    for name, label in value.items():
        if not isinstance(label, str) or not LABEL.fullmatch(label):
            stop(f"runs-on.{name} must be a runner label, such as \"ubuntu-latest\", "
                 f"not {json.dumps(label)}")
    return value


def runner(ci: dict[str, Any], name: str) -> str | None:
    """The label job `name` runs on where the ci block gives one."""
    return ci["runs-on"].get(name, ci["runs-on"].get("default"))


# The GitHub variable that moves the jobs on runs-on's default, read when
# the run starts: an organization's, or the repository's.
VARIABLE = "CI_RUNS_ON"
# The label a job falls back to without runs-on, and the one CI_RUNS_ON may
# always name besides runs-on's own.
GITHUB_RUNNER = "ubuntu-latest"


def allowed(given: dict[str, str]) -> list[str]:
    """The labels CI_RUNS_ON may name: GitHub's and those runs-on names."""
    return sorted({GITHUB_RUNNER, *given.values()})


def follows(given: dict[str, str], name: str) -> bool:
    """Whether job `name` is on runs-on's default, so CI_RUNS_ON moves it."""
    return name not in given and "default" in given


def switched(label: str, allow: list[str]) -> str:
    """The runs-on expression of a job on the default label `label`: the
    CI_RUNS_ON variable where it names one of `allow`, else `label`."""
    listed = json.dumps(allow, separators=(",", ":"))
    return (f"${{{{ contains(fromJSON('{listed}'), vars.{VARIABLE}) && vars.{VARIABLE} "
            f"|| '{label}' }}}}")


# A `runs-on` key, as a job's or in a `with:`, and the rest of its line.
RUNS_ON_KEY = re.compile(r"""\bruns-on["']?[ \t]*:(?P<rest>.*)$""")
PINNED = re.compile(r"#\s*pinned\b")
# GitHub's own runners' labels: a literal one of these is no runner of the owner's.
GITHUB_LABEL = re.compile(r"(ubuntu|windows|macos)-[A-Za-z0-9_.-]+")


def _uncommented(text: str) -> str:
    """`text` without a trailing YAML comment (a # after a space, outside quotes)."""
    quote = None
    for i, c in enumerate(text):
        if quote:
            quote = None if c == quote else quote
        elif c in "'\"":
            quote = c
        elif c == "#" and (i == 0 or text[i - 1] in " \t"):
            return text[:i].rstrip()
    return text.rstrip()


def _flow(text: str, lines: list[str], at: int) -> str:
    """A flow value ([...] or {...}) that starts `text`, with the lines after `at`
    it runs on to, until its brackets close."""
    depth, out, i = 0, [], at
    while True:
        for c in text:
            out.append(c)
            depth += c in "[{"
            depth -= c in "]}"
            if depth == 0:
                return "".join(out)
        i += 1
        if i >= len(lines):
            return "".join(out)
        out.append(" ")
        text = _uncommented(lines[i]).strip()


def _runs_on_values(text: str) -> list[tuple[int, str, Any]]:
    """Each `runs-on` in a workflow's text: its line, the line itself, and its value as
    YAML reads it (a label, a list of them, a group mapping, an expression), in every
    form a workflow writes it: scalar, flow list or mapping, block list or mapping."""
    import yaml  # noqa: PLC0415
    lines = text.splitlines()
    out = []
    for at, line in enumerate(lines):
        m = RUNS_ON_KEY.search(line)
        if not m or line.lstrip().startswith("#"):
            continue
        rest = _uncommented(m["rest"]).strip()
        if not rest:  # a block value: the lines indented further
            key = len(line) - len(line.lstrip())
            block = []
            for follow in lines[at + 1:]:
                if follow.strip() and len(follow) - len(follow.lstrip()) <= key:
                    break
                block.append(follow)
            snippet = "\n".join(block)
        elif rest[0] in "[{":
            snippet = _flow(rest, lines, at)
        else:  # a scalar, maybe inside a one-line `with: { ... }`
            snippet = re.split(r"[,}]", rest, maxsplit=1)[0] if "{" in line.split("runs-on")[0] else rest
        try:
            value = yaml.safe_load(snippet) if snippet.strip() else None
        except yaml.YAMLError:
            value = snippet.strip()
        out.append((at + 1, line, value))
    return out


def _owners(value: Any) -> list[str]:
    """The runners of the owner's a runs-on value names literally: its labels but
    GitHub's, a runner group; nothing for an expression."""
    if isinstance(value, str):
        return [] if "${{" in value or GITHUB_LABEL.fullmatch(value) else [value]
    if isinstance(value, list):
        return [label for item in value for label in _owners(item)]
    if isinstance(value, dict):
        return ([f"group {value['group']}"] if "group" in value else []) + _owners(value.get("labels", []))
    return []


def _ubuntu(value: Any) -> list[str]:
    """GitHub's Ubuntu labels a runs-on value names literally: jobs CI_RUNS_ON could move.
    One on Windows or macOS has no other runner to go to."""
    if isinstance(value, list):
        return [label for item in value for label in _ubuntu(item)]
    if isinstance(value, dict):
        return _ubuntu(value.get("labels", []))
    return [value] if isinstance(value, str) and re.fullmatch(r"ubuntu-[A-Za-z0-9_.-]+", value) else []


def _calls_without_runner(text: str) -> list[tuple[int, str, str]]:
    """Each job in a workflow's text that calls another repository's reusable workflow and
    gives it no runs-on: its line, its name and what it calls. `# pinned` on the job's first
    line or its uses line keeps one as it is. A workflow of this repository's own is read itself."""
    import yaml  # noqa: PLC0415
    try:
        top = yaml.compose(text, Loader=yaml.SafeLoader)
    except yaml.YAMLError:
        return []  # no workflow GitHub would run

    def entries(node: Any) -> list[tuple[Any, Any]]:
        return node.value if isinstance(node, yaml.MappingNode) else []

    lines, out = text.splitlines(), []
    for name, job in [pair for key, jobs in entries(top) if key.value == "jobs" for pair in entries(jobs)]:
        held = {key.value: (key, value) for key, value in entries(job)}
        if "uses" not in held or str(held["uses"][1].value).startswith("./"):
            continue
        given = {key.value for key, _ in entries(held["with"][1])} if "with" in held else set()
        at = [name.start_mark.line, held["uses"][0].start_mark.line]
        if "runs-on" not in given and not any(PINNED.search(lines[n]) for n in at):
            out.append((at[0] + 1, name.value, str(held["uses"][1].value).split("@", 1)[0]))
    return out


def literal_runners(root: Path, config: dict[str, Any], managed: set[str]) -> list[str]:
    """Where a workflow pubrules does not write names a runner of the owner's literally
    as its runs-on (any label but GitHub's, a list with one, a runner group), in any
    form, so CI_RUNS_ON would leave it behind: each as a problem that says what to write
    instead, the switch from that label (with the ci block's labels allowed too). `# pinned`
    on the runs-on line keeps one there on purpose. Where the ci block's runs-on has a
    default, which a repository has so its jobs can leave GitHub's runners, one on GitHub's
    Ubuntu runner is a problem too, and so is a call of a reusable workflow that is given no
    runs-on and so takes that workflow's default."""
    ci = config.get("ci") or {}
    value = ci.get("runs-on") if isinstance(ci, dict) else None
    given = {"default": value} if isinstance(value, str) else (value if isinstance(value, dict) else {})
    labels = {v for v in given.values() if isinstance(v, str)}
    switch = default_switch(config) if isinstance(ci, dict) else None
    out = []
    folder = root / ".github" / "workflows"
    for path in sorted([*folder.glob("*.yml"), *folder.glob("*.yaml")]) if folder.is_dir() else []:
        rel = path.relative_to(root).as_posix()
        if rel in managed:
            continue
        text = path.read_text(encoding="utf-8")
        for number, job, called in _calls_without_runner(text) if switch else []:
            out.append(f"{rel}:{number} job {job} calls {called} with no runs-on, so {VARIABLE} cannot move it: "
                       f"give it `runs-on: {switch}` under `with` if it takes one, or end the job's first line "
                       "with `# pinned` to keep it where that workflow runs it")
        for number, line, found in _runs_on_values(text):
            named = _owners(found)
            if PINNED.search(line):
                continue
            if not named and switch and (github := _ubuntu(found)):
                out.append(f"{rel}:{number} runs on {', '.join(github)} literally, so {VARIABLE} cannot move it: "
                           f"write `runs-on: {switch}`, or end the line with `# pinned` to keep it there")
            if not named:
                continue
            label = next((n for n in named if not n.startswith("group ")), min(labels) if labels else "my-runners")
            expression = switched(label, allowed({"default": label, **{str(i): v for i, v in enumerate(labels)}}))
            out.append(f"{rel}:{number} runs on {', '.join(named)} literally, so {VARIABLE} cannot move it: "
                       f"write `runs-on: {expression}`, or end the line with `# pinned` to keep it there")
    return out


def placed(ci: dict[str, Any], name: str) -> str | None:
    """What job `name` of ci.yml itself runs on: its own label, the switch
    of the default where it is on it, or None without runs-on."""
    given = ci["runs-on"]
    if follows(given, name):
        return switched(given["default"], allowed(given))
    return given.get(name)


def default_switch(config: dict[str, Any]) -> str | None:
    """The runs-on of a workflow on the ci block's default label, as the
    managed workflows besides ci.yml (service-needs, make-public) write it:
    the switch of that default, or None when runs-on names none."""
    ci = config.get("ci") or {}
    value = ci.get("runs-on")
    given = {"default": value} if isinstance(value, str) else (value if isinstance(value, dict) else {})
    if not isinstance(given.get("default"), str):
        return None
    return switched(given["default"], allowed({k: v for k, v in given.items() if isinstance(v, str)}))


def tools(given: dict[str, Any]) -> list[dict[str, str]]:
    """The ci block's `tools`, checked; each is a crate, a git and a tag."""
    listed = given.get("tools", [])
    if not isinstance(listed, list):
        stop('tools must be a list of objects, each with a crate, a git and a tag')
    for tool in listed:
        if not isinstance(tool, dict):
            stop(f"tools must list objects, not {json.dumps(tool)}")
        unknown = sorted(set(tool) - set(TOOL))
        if unknown:
            stop(f"tools has no setting {', '.join(unknown)}; each tool takes {', '.join(TOOL)}")
        for key, pattern, what in (("crate", CRATE, "a crate's name"),
                                   ("git", TOOL_GIT, "the git repository's https:// address"),
                                   ("tag", TOOL_TAG, "a tag of that repository")):
            if not isinstance(tool.get(key), str) or not pattern.fullmatch(tool[key]):
                stop(f"tools: {key} must be {what}, not {json.dumps(tool.get(key))}")
    crates = [tool["crate"] for tool in listed]
    if len(set(crates)) != len(crates):
        stop("tools lists a crate twice")
    return listed


def layout(language: str, root: Path, kind: Any = None) -> str:
    """The sonar job's `layout`: sonar.sources and sonar.tests, from the
    directories the repository has; empty without tests to name. With no
    code directory the code is the repository, less its tests, so no file
    is read as both.

    A Python library (kind `utility`) declares ranges in pyproject.toml on
    purpose, for the projects that install it, and its suite installs from
    the hash-locked tests/requirements.lock. So SonarQube Cloud's S8565 (no
    lock file beside pyproject.toml) is set aside for pyproject.toml there.
    A service keeps the rule: an application should lock at its root."""
    if language not in LAYOUT:
        return ""
    code, tests = ([d for d in dirs if (root / d).is_dir()] for dirs in LAYOUT[language])
    if not tests:
        return ""
    out = [f"-Dsonar.sources={','.join(code or ['.'])}", f"-Dsonar.tests={','.join(tests)}"]
    if not code:
        out.append(f"-Dsonar.exclusions={','.join(f'{d}/**' for d in tests)}")
    if language == "python" and kind == "utility" and (root / "tests" / "requirements.lock").is_file():
        out += [f"-D{LOCKFILE_RULE}=lockfile", f"-D{LOCKFILE_RULE}.lockfile.ruleKey=text:S8565",
                f"-D{LOCKFILE_RULE}.lockfile.resourceKey=pyproject.toml"]
    return " ".join(out)


def site(config: dict[str, Any], root: Path) -> dict[str, str] | None:
    """The site job's settings: pubrules.json's site block, checked, filled
    in from the workflow that runs deploy-static, and the deploy-static
    that workflow pins (`uses`); None when the repository deploys no static
    site with it."""
    given = config.get("site")
    deploys = [p for p in sorted((root / ".github" / "workflows").glob("*.y*ml"))
               if not is_generated(text := p.read_text(encoding="utf-8"))
               and DEPLOY_STATIC.search(text)]
    if given is None and not deploys:
        return None

    def refuse(text: str) -> None:
        raise Settings(f"pubrules: pubrules.json's site {text}")

    given = {} if given is None else given
    if not isinstance(given, dict):
        refuse('block must be an object, such as {"check_dir": "public"}')
    unknown = sorted(set(given) - set(SITE))
    if unknown:
        refuse(f"block has no setting {', '.join(unknown)}; it takes {', '.join(SITE)}")
    for key, value in given.items():
        if not isinstance(value, str) or not value.strip() or "\n" in value:
            refuse(f"{key} must be one line of text")
    if "url" in given and not re.fullmatch(r"https://[^\s/]+/\S*", given["url"]):
        refuse("url must be the site's https:// address, such as https://example.eu/")
    out = dict(given)
    if "check_dir" not in out:
        found = []
        for path in deploys:
            text = path.read_text(encoding="utf-8")
            for m in DEPLOY_STATIC.finditer(text):
                if d := DEPLOY_DIR.search("\n".join(text[m.end():].splitlines()[:12])):
                    found.append(d[1])
        if len(set(found)) != 1:
            refuse("block needs check_dir, the directory deploy-static deploys: "
                   + (f"the workflows give {', '.join(sorted(set(found)))}" if found
                      else "no workflow's deploy-static step gives one pubrules can read"))
        out["check_dir"] = found[0]
    rel = Path(out["check_dir"])
    if rel.is_absolute() or ".." in rel.parts:
        refuse("check_dir must be a directory inside the repository")
    pins = sorted({m["uses"] for path in deploys
                   for m in DEPLOY_STATIC.finditer(path.read_text(encoding="utf-8"))})
    if len(pins) != 1:
        refuse("block needs the deploy-static its deploy workflow pins, for the pull request's "
               "check to run the same one: "
               + (f"the workflows pin {', '.join(pins)}; pin one" if pins
                  else "no workflow of the repository's own uses deploy-static"))
    out["uses"] = pins[0]
    return out


def flow(values: dict[str, Any]) -> str:
    """A `with:` mapping on one line: JSON, which YAML reads as it is."""
    return json.dumps(values, ensure_ascii=False)


# The GitHub events each of the ci block's events is, in ci.yml and in `plan`.
GITHUB = {"pr": ("pull_request",), "queue": ("merge_group",), "main": ("push",),
          "nightly": ("schedule", "workflow_dispatch")}
# How a job runs on an event, in `plan`: always; only when no earlier run
# passed on the commit's tree (`tested`); or the scan on main, after the
# tests or in their place, reading the coverage of the run that ran them.
RUN, UNTESTED, SCAN = "run", "untested", "scan"
PATH = ".github/workflows/ci.yml"
# The per-event workflows pubrules 0.51.0 and before wrote: sync removes them.
OLD = tuple(f".github/workflows/{event}.yml" for event in EVENTS)
# The entry workflow of each kind, in pubrules: the one ci.yml calls.
ENTRY = {kind: f"{kind}-ci.yml" for kind in JOBS}


def queued(ci: dict[str, Any]) -> str:
    """The ci block's event whose jobs the merge queue runs."""
    return "queue" if "queue" in ci["events"] else "pr"


def plan_of(ci: dict[str, Any]) -> dict[str, Any]:
    """What the entry workflow runs, as data, so every decision stays here:
    for each GitHub event the jobs it runs and how (RUN, UNTESTED, SCAN),
    `tested` among them where it first asks whether an earlier run passed
    on the commit's tree; Rust's required make targets by job; and the
    runner of each job the ci block gives one."""
    events = ci["events"]
    on: dict[str, dict[str, str]] = {}
    for event in events:
        on[event] = {name: RUN for name, runs in ci["jobs"].items() if event in runs}
    # The merge queue runs the pull request's jobs where it has none of its
    # own, each only when the pull request's run did not already pass the
    # same tree, and never the scan, which SonarQube Cloud refuses there.
    if "pr" in events and "queue" not in events:
        on["queue"] = {"tested": RUN, **{name: UNTESTED for name in on["pr"] if name not in NOT_QUEUED}}
    # With a queue event of its own, the queue's run skips what the pull
    # request's run passed on the same tree (the merge commit of a branch
    # that was up to date has the very tree the pull request tested), and
    # still runs what the pull request skipped: the heavy jobs.
    if "pr" in events and "queue" in events:
        queue = {name: UNTESTED if name in on["pr"] and name not in NOT_QUEUED else RUN
                 for name in on["queue"]}
        on["queue"] = {"tested": RUN, **queue} if UNTESTED in queue.values() else queue
    # Main skips what the queue's run passed on the very commit main moved
    # to, and scans either way.
    if "main" in events and "pr" in events:
        main: dict[str, str] = {"tested": RUN}
        for name in on["main"]:
            main[name] = SCAN if name in NOT_QUEUED else (
                UNTESTED if queued(ci) in ci["jobs"][name] else RUN)
        on["main"] = main
    # A pull request asks first whether it changes only non-code paths since a
    # tested tree on main, and then skips the tests; the scan reads their run.
    if "pr" in events and ci["language"] != "content" and any(name not in NOCODE_KEPT for name in on["pr"]):
        on["pr"] = {"tested": RUN, **{name: SCAN if name in NOT_QUEUED else RUN if name in NOCODE_KEPT else UNTESTED
                                      for name in on["pr"]}}
    table = JOBS[ci["language"]]
    required = {name: " ".join(ci["targets"][table[name].standard]) for name in ci["jobs"]
                if "required" in table[name].internal}
    runners = {name: label for name in ("tested", *ci["jobs"], "passed")
               if not (name in table and table[name].matrix) and (label := runner(ci, name))}
    # The jobs on the default, which CI_RUNS_ON moves among `allow`.
    moved = [name for name in runners if follows(ci["runs-on"], name)]
    switch = {"jobs": moved, "allow": allowed(ci["runs-on"])} if moved else None
    return {"on": {github: on[event] for event in EVENTS if event in on for github in GITHUB[event]},
            **({"nocode": list(NOCODE), "release": RELEASE_ONLY} if "tested" in on.get("pr", {}) else {}),
            **({"required": required} if required else {}),
            **({"runs-on": runners} if runners else {}),
            **({"switch": switch} if switch else {})}


def ci_inputs(ci: dict[str, Any]) -> dict[str, Any]:
    """The entry's inputs ci.yml gives besides `plan`: the ci block's `with`,
    and what pubrules gives (the scan's layout, Rust's tools, the data
    repository)."""
    table = JOBS[ci["language"]]
    given = dict(ci["with"])
    internal = {i for name in ci["jobs"] for i in table[name].internal}
    if "layout" in internal and ci["layout"]:
        given["layout"] = ci["layout"]
    if "tools" in internal and ci["tools"]:
        given["tools"] = json.dumps(ci["tools"])
    if ci["data-repo"] and any(table[name].suite for name in ci["jobs"]):
        given["data-repo"] = True
    if any("egress-node" in table[name].internal for name in ci["jobs"]):
        given["egress-node"] = EGRESS_NODE
    return given


def ci_workflow(ci: dict[str, Any]) -> str:
    """The text of ci.yml: every event the ci block runs on, one job calling
    this pubrules' entry workflow for the repository's kind with `plan`, the
    one pin of pubrules there is, and the jobs that are not pubrules':
    pubrel's release and the site check."""
    table = JOBS[ci["language"]]
    events = ci["events"]
    triggers = "".join(TRIGGERS[event].replace("CRON", ci["cron"]) for event in EVENTS
                       if event in events or (event == "queue" and "pr" in events))
    out = [HEADER, "name: ci\n\non:\n", triggers,
           "\npermissions:\n  contents: read\n\n"
           "# A pull request's new commit cancels its run in progress; a run on any\n"
           "# other event is never cancelled, nor replaced while it waits.\n"
           "concurrency:\n"
           "  group: ${{ github.event_name == 'pull_request' && format('ci-pr-{0}', github.event.pull_request.number)"
           " || format('ci-{0}', github.run_id) }}\n"
           "  cancel-in-progress: ${{ github.event_name == 'pull_request' }}\n\njobs:\n"]
    site_checked = bool(ci["site"]) and any(e in events or (e == "queue" and "pr" in events) for e in SITE_EVENTS)
    if site_checked:
        out.append(site_job(ci))
    given = {"plan": None, **ci_inputs(ci)}
    if site_checked:
        given["before"] = "${{ toJSON(needs) }}"
    secrets = {**({"SONAR_TOKEN": "${{ secrets.SONAR_TOKEN }}"} if any(table[n].secrets for n in ci["jobs"]) else {}),
               **(DATA_SECRETS if given.get("data-repo") else {}),
               **(EGRESS_SECRETS if "egress-node" in given else {})}
    out.append(
        f"{chr(10) if site_checked else ''}"
        "  # pubrules' CI for this kind of repository: the jobs `plan` names for\n"
        "  # each event, each pubrules' own reusable workflow at the same commit,\n"
        "  # and `passed` (ci / passed), the check a ruleset requires.\n"
        "  ci:\n"
        + ("    needs: site\n    if: ${{ !cancelled() }}\n" if site_checked else "")
        + f"    uses: {ci['owner']}/pubrules/.github/workflows/{ENTRY[ci['language']]}"
        f"@{ref(__version__, ci['commit'])}\n"
        "    with:\n"
        "      plan: |\n"
        + "".join(f"        {line}\n" for line in json.dumps(plan_of(ci), indent=2).splitlines())
        + "".join(f"      {key}: {json.dumps(value, ensure_ascii=False)}\n"
                  for key, value in given.items() if key != "plan")
        # By name, not `secrets: inherit`: GitHub hands inherited secrets
        # only to a reusable workflow of the caller's own owner, and drops
        # them without a word for pubrules', once the two owners differ.
        + (f"    secrets: {{ {', '.join(f'{k}: {v!r}' for k, v in secrets.items())} }}\n" if secrets else "")
        # actions: to read an earlier run (tested) and its coverage (the
        # scan); pull-requests: for the scan to read a pull request's label.
        + "    permissions:\n      actions: read\n      contents: read\n"
        # id-token: for a job that writes to storage with its own OIDC token (the nightly
        # link check's facts); the entry grants it to that job alone.
        + ("      id-token: write\n" if any(table[n].oidc for n in ci["jobs"]) else "")
        + "      pull-requests: read\n")
    release = ci["release"]
    if release and any(event in events for event in RELEASE_EVENTS):
        nightly = "nightly" in events
        condition = ("    if: ${{ !cancelled() && needs.ci.result == 'success'"
                     + (" && github.event_name != 'schedule' && github.event_name != 'workflow_dispatch'"
                        if nightly else "") + " }}\n")
        if release.get("local"):
            out.append(
                "\n  # The repository's own release workflow, built from this checkout,\n"
                "  # so a change to it is tested here before a release carries it to\n"
                "  # anyone else.\n"
                "  release:\n    needs: ci\n" + condition + "    uses: ./.github/workflows/release.yml\n"
                + (f"    with: {flow(release['with'])}\n" if release["with"] else "")
                + engine_job(release["asks"]))
        else:
            pubrel = release["pubrel"]
            out.append(
                "\n  # pubrel's release workflow: on a pull request, a code change records\n"
                "  # what it changes and a release is the bump its changes require; on\n"
                "  # main, a published version is tagged and released.\n"
                "  release:\n    needs: ci\n" + condition +
                f"    uses: {ci['owner']}/pubrel/.github/workflows/release.yml"
                f"@{ref(pubrel, release['commit'])}\n"
                f"    with: {flow({'pubrel-version': f'v{pubrel}', **release['with'], **release_runner(ci, pubrel)})}\n"
                + (engine_job(release["asks"]) if pubrel_from(pubrel, RELEASE_ENGINE_FROM)
                   else release_secrets(pubrel) + "    permissions:\n      contents: write\n"))
        if release.get("label") and "main" in events:
            out.append(label_release_job(ci))
    return "".join(out)


# The caller pins pubrules' release workflow by its tag, never by commit: the convergence
# engine takes a release only from a job whose job_workflow_ref is @refs/tags/v*, and checks
# itself that the tag names job_workflow_sha, on pubrules' main. The nightly moves the tag
# with every other pubrules pin (LABEL_RELEASE_PIN).
LABEL_RELEASE = ".github/workflows/release.yml"
# The workflows the engine takes tokens from only at a release tag, so every caller pins them
# by tag: the label-release caller, and release-controlplane's release-wave and whole-wave callers.
BY_TAG = frozenset({LABEL_RELEASE, ".github/workflows/release-wave.yml", ".github/workflows/whole-wave.yml"})
# The same, of a workflow another repository ships: the one that updates packages between a wave's tiers.
OTHERS_BY_TAG = frozenset({".github/workflows/wave-update.yml"})


def label_release_job(ci: dict[str, Any]) -> str:
    """The label-release job: on a push to main, after `ci` and `release` passed, pubrules'
    release workflow at this pubrules' tag checks the merged pull request's release label,
    and asks the engine to cut it once the squad approves (label_release.py)."""
    given = runs_with(ci, "label-release")
    return ("\n  # A merged pull request labelled release-<package>: its release, checked, and cut by\n"
            "  # the convergence engine once a member of package-release-squad approves it.\n"
            "  # Pinned by tag, which the engine checks (src/pubrules/ci.py, LABEL_RELEASE).\n"
            "  label-release:\n    needs: [ci, release]\n"
            "    if: ${{ !cancelled() && needs.ci.result == 'success' && needs.release.result == 'success'"
            " && github.event_name == 'push' && github.ref == 'refs/heads/main' }}\n"
            f"    uses: {ci['owner']}/pubrules/{LABEL_RELEASE}@v{__version__}\n"
            + (f"    with: {flow(given)}\n" if given else "")
            + "    permissions:\n      contents: read\n      id-token: write\n      pull-requests: write\n")


def runs_with(ci: dict[str, Any], name: str) -> dict[str, str]:
    """The `runs-on` input of a job ci.yml calls, where the ci block gives
    it a runner; nothing else, so the job keeps its default."""
    label = placed(ci, name)
    return {"runs-on": label} if label else {}


def release_runner(ci: dict[str, Any], pubrel: str) -> dict[str, str]:
    """The release job's runs-on input: the ci block's runner for it, where
    that pubrel's release workflow takes one (0.7.0 on); before that it
    always runs on ubuntu-latest."""
    return runs_with(ci, "release") if pubrel_from(pubrel, RELEASE_RUNS_ON_FROM) else {}


def site_job(ci: dict[str, Any]) -> str:
    """The site job: the site built as it is for a deploy, and checked by the
    deploy-static its deploy workflow pins, which deploys nothing, on a pull
    request and in the merge queue. `passed` takes its result."""
    s = ci["site"]
    build = s.get("pr_build") or s.get("build")
    given = {"dir": s["check_dir"], "check-only": "true", **({"site-url": s["url"]} if "url" in s else {})}
    return ("  # The site as deploy-static checks it before a deploy, so a site that\n"
            "  # would fail to deploy fails the pull request. It deploys nothing.\n"
            f"  site:\n    name: ci / site\n"
            "    if: github.event_name == 'pull_request' || github.event_name == 'merge_group'\n"
            f"    runs-on: {placed(ci, 'site') or GITHUB_RUNNER}\n    steps:\n"
            f"      - uses: {CHECKOUT}\n"
            + (f"      - run: {json.dumps(build)}\n" if build else "")
            + f"      - uses: {s['uses']}\n"
            f"        with: {flow(given)}\n")


# What each kind's entry workflow is for, in its header.
ENTRY_FOR = {"node": "a Node utility", "python": "a Python utility", "rust": "a Rust crate",
             "service": "a service, which deploys rather than releases",
             "content": "a content repository, which pubrules neither releases nor deploys"}
ENTRY_HEADER = ("# Written by `python -m pubrules.ci` from the job table in src/pubrules/ci.py\n"
                "# and the inputs of the job workflows it calls. Do not edit: change those\n"
                "# and run it again.\n")
ON = "fromJSON(inputs.plan).on[github.event_name]"


def entry_runner(name: str) -> str:
    """The runs-on an entry gives job `name`: CI_RUNS_ON where the plan's
    switch moves the job and allows the variable's value, else the label
    the plan names, else ubuntu-latest."""
    switch = "fromJSON(inputs.plan).switch"
    return (f"${{{{ (contains({switch}.jobs, '{name}') && contains({switch}.allow, vars.{VARIABLE}) "
            f"&& vars.{VARIABLE}) || fromJSON(inputs.plan).runs-on.{name} || '{GITHUB_RUNNER}' }}}}")


def scalar(value: Any) -> str:
    """A YAML scalar: true/false, a number, or a double-quoted string."""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return str(value)
    return json.dumps(value, ensure_ascii=False)


def declaration(name: str, spec: dict[str, Any], default: Any = None) -> str:
    """One input's declaration, on one line. An input its job requires (the
    browser test, the lint command) is optional here: without it `plan`
    does not run that job."""
    parts = [f"type: {spec.get('type', 'string')}"]
    if spec.get("required") and default is None and "default" not in spec:
        default = ""
    if default is not None or "default" in spec:
        parts.append(f"default: {scalar(spec.get('default') if default is None else default)}")
    if spec.get("description"):
        parts.append(f"description: {scalar(spec['description'])}")
    return f"      {name}: {{ {', '.join(parts)} }}\n"


def entry(kind: str, declared: dict[str, dict[str, dict[str, dict[str, Any]]]]) -> str:
    """The text of a kind's entry workflow (ENTRY), which ci.yml calls with
    `plan`: every job of the kind's table, each run only where `plan` says,
    each its own job workflow by `./`, which GitHub resolves to this entry's
    own commit, so one pin of pubrules calls all of them. `declared` holds
    each job workflow's `workflow_call` inputs and secrets, by file name.

    An input is declared once with the default of the first job that takes
    it (or the kind's default); a later job whose own default differs is
    given that default where ci.yml gives the input empty."""
    table = JOBS[kind]
    inputs: dict[str, str] = {}
    defaults: dict[str, Any] = {}
    secrets: dict[str, str] = {}
    for job in table.values():
        own = declared[job.workflow]
        for name in (*job.inputs, *(i for i in job.internal if i in PASSED_ON)):
            if name in inputs:
                continue
            spec = own["inputs"][name]
            default = job.defaults.get(name)
            inputs[name] = declaration(name, spec, default)
            defaults[name] = spec.get("default") if default is None else default
        for name, spec in own.get("secrets", {}).items():
            secrets.setdefault(name, f"      {name}: {{ required: false, description: {scalar(spec.get('description', ''))} }}\n")
    out = [ENTRY_HEADER,
           f"#\n# The CI of {ENTRY_FOR[kind]}, as the ci.yml `pubrules sync` writes from\n"
           "# pubrules.json's ci block calls it: one pin of pubrules per repository.\n"
           "# `plan` says, for each event (github.event_name), which jobs run and how:\n"
           "# \"run\" always; \"untested\" only when no earlier run passed on the commit's\n"
           "# tree (the tested job says); \"scan\" (the scan on main) after the tests or\n"
           "# in their place, reading the coverage of the run that ran them. A job\n"
           "# `plan` does not name for the event is skipped, and `passed` takes that\n"
           "# skip; it fails on any other.\n"
           f"name: {ENTRY[kind][:-4]}\n\non:\n  workflow_call:\n    inputs:\n"
           "      plan: { type: string, required: true, description: \"What runs on each event, as JSON: pubrules sync writes it from the ci block (src/pubrules/ci.py, plan_of).\" }\n"
           "      before: { type: string, default: '{}', description: \"The results of the caller's jobs this one waits for, such as its site check, as toJSON(needs): passed fails when one failed.\" }\n",
           *inputs.values()]
    if secrets:
        out.append("    secrets:\n")
        out.extend(secrets.values())
    out.append(
        "\njobs:\n"
        "  # Whether an earlier run already passed on this commit's tree: then the\n"
        "  # jobs it ran are skipped, and nothing here tests less than it did.\n"
        "  tested:\n"
        f"    if: {ON}.tested == '{RUN}'\n"
        "    uses: ./.github/workflows/job-tested.yml\n"
        "    with:\n"
        f"      workflow: {PATH}\n"
        f"      runs-on: {entry_runner('tested')}\n"
        "      nocode: ${{ toJSON(fromJSON(inputs.plan).nocode || fromJSON('[]')) }}\n"
        "      release: ${{ toJSON(fromJSON(inputs.plan).release || fromJSON('{}')) }}\n"
        "    permissions:\n      actions: read\n      contents: read\n")
    for name, job in table.items():
        on = f"{ON}.{name}"
        out.append(
            f"\n  {name}:\n"
            f"    needs: [{', '.join(['tested', *job.needs])}]\n"
            f"    if: ${{{{ !failure() && !cancelled() && ({on} == '{RUN}' || {on} == '{SCAN}'"
            f" || ({on} == '{UNTESTED}' && needs.tested.outputs.tested != 'true')) }}}}\n"
            f"    uses: ./.github/workflows/{job.workflow}\n")
        given: dict[str, str] = {}
        for i in job.inputs:
            own = declared[job.workflow]["inputs"][i].get("default")
            own = job.defaults.get(i, own)
            if own != defaults[i] and isinstance(own, str) and own:
                given[i] = f"${{{{ inputs.{i} || {scalar(own).replace(chr(34), chr(39))} }}}}"
            else:
                given[i] = f"${{{{ inputs.{i} }}}}"
        given.update({k: scalar(v) for k, v in job.fixed.items()})
        for i in job.internal:
            if i == "required":
                given[i] = f"${{{{ fromJSON(inputs.plan).required.{name} }}}}"
            elif i in PASSED_ON:
                given[i] = f"${{{{ inputs.{i} }}}}"
            elif i == "coverage-run":
                given[i] = f"${{{{ {on} == '{SCAN}' && needs.tested.outputs.run-id || '' }}}}"
        if not job.matrix:
            given["runs-on"] = entry_runner(name)
        if given:
            out.append("    with:\n" + "".join(f"      {k}: {v}\n" for k, v in given.items()))
        own_secrets = declared[job.workflow].get("secrets", {})
        if own_secrets:
            out.append("    secrets:\n" + "".join(f"      {s}: ${{{{ secrets.{s} }}}}\n" for s in own_secrets))
        if name in NOT_QUEUED:
            # The scan reads the coverage of another run (actions), and the
            # label of the pull request it scans (pull-requests).
            out.append("    permissions:\n      actions: read\n      contents: read\n      pull-requests: read\n")
        elif job.oidc:
            out.append("    permissions:\n      contents: read\n      id-token: write\n")
        else:
            out.append("    permissions:\n      contents: read\n")
    names = ["tested", *table]
    out.append(
        "\n  # The one check a ruleset requires (ci / passed): it passes only when\n"
        "  # every job succeeded, or was skipped because `plan` does not run it on\n"
        "  # this event, or, where an earlier run already passed on the commit's\n"
        "  # tree, because it ran there; and when every job of the caller's it\n"
        "  # waited for (`before`) succeeded or was skipped.\n"
        "  passed:\n    if: always()\n"
        f"    needs: [{', '.join(names)}]\n"
        f"    runs-on: {entry_runner('passed')}\n"
        "    permissions: {}\n"
        "    steps:\n"
        "      - run: |\n"
        "          echo \"$RESULTS\"\n"
        "          jq -n -e --argjson results \"$RESULTS\" --argjson before \"$BEFORE\" --argjson plan \"$PLAN\" \\\n"
        "            --arg event \"$EVENT\" --arg tested \"$TESTED\" '\n"
        "            ($plan.on[$event] // {}) as $on\n"
        "            | all($results | to_entries[]; .value.result == \"success\"\n"
        "                or (.value.result == \"skipped\" and ($on[.key] == null\n"
        f"                    or ($on[.key] == \"{UNTESTED}\" and $tested == \"true\"))))\n"
        "              and all($before[]; .result == \"success\" or .result == \"skipped\")' > /dev/null\n"
        "        env:\n"
        "          RESULTS: ${{ toJSON(needs) }}\n"
        "          BEFORE: ${{ inputs.before }}\n"
        "          PLAN: ${{ inputs.plan }}\n"
        "          EVENT: ${{ github.event_name }}\n"
        "          TESTED: ${{ needs.tested.outputs.tested }}\n")
    return "".join(out)


def declarations(root: Path) -> dict[str, dict[str, dict[str, dict[str, Any]]]]:
    """Each job workflow's workflow_call inputs and secrets, by file name,
    from the checkout of pubrules at `root`."""
    import yaml  # noqa: PLC0415
    out = {}
    for path in sorted((root / ".github" / "workflows").glob("job-*.yml")):
        call = (yaml.safe_load(path.read_text(encoding="utf-8")).get(True) or {}).get("workflow_call") or {}
        out[path.name] = {"inputs": call.get("inputs") or {}, "secrets": call.get("secrets") or {}}
    return out


def entries(root: Path) -> list[tuple[str, str]]:
    """Every kind's entry workflow, by path, from the checkout of pubrules at `root`."""
    declared = declarations(root)
    return [(f".github/workflows/{ENTRY[kind]}", entry(kind, declared)) for kind in JOBS]


INTEGRATIONS = "integrations.json"
WITH_SECRETS = "with-secrets"
CONFIG_FILE = "pubrules.json"
BITWARDEN_USE = "bitwarden.secrets"


def has_bitwarden_block(root: Path) -> bool:
    """Whether pubrules.json in `root` has a bitwarden block (bitwarden_block.py)."""
    try:
        config = json.loads((root / CONFIG_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return isinstance(config, dict) and isinstance(config.get("bitwarden"), dict)
OIDC = "github.actions-oidc"
APP_TOKEN = "github.app-token"
# The data reader's client id, as earlier releases declared it under other_secrets. The
# integrations scan's github.app-token has known an app's *_APP_CLIENT_ID since v0.18.0,
# so sync takes this entry out again; one worded otherwise was not sync's, and stays.
CLIENT_ID_SECRET = {"name": "DATA_APP_CLIENT_ID",
                    "reason": "The Sustenaut data reader GitHub App's client id, for actions/create-github-app-token's "
                              "client-id (github.app-token, declared)"}
SERVICE_NEEDS = ".github/workflows/service-needs.yml"  # service_needs.CALLER
WHEEL = ".github/workflows/wheel.yml"  # wheel.PATH
CRATES = ".github/workflows/crates.yml"  # crates.PATH
MAKE_PUBLIC = ".github/workflows/make-public.yml"  # publishing.CALLER
REPO_OPS = "github.repo-ops"
CRATES_PUBLISH = "crates-io.publish"
# ci.yml giving the entry data-repo: its suite reads the data repository.
DATA_REPO_GIVEN = re.compile(r"^\s+data-repo: true$", re.M)
# A GitHub App's secrets a workflow passes on, as ci.yml passes the release app's id or
# client id and its key to pubrel's release workflow: the scan wants it under github.app-token.
APP_SECRET = re.compile(r"\bsecrets\.[A-Z0-9_]+_APP_(?:ID|CLIENT_ID|KEY)\b")


def declared(root: Path, wanted: list[tuple[str, str]], gone: frozenset[str] = frozenset()) -> tuple[str, str] | None:
    """integrations.json as it must read for the integrations scan to pass: every
    workflow pubrules writes that takes SONAR_TOKEN listed under a sonarcloud use, adding
    them to "sonarcloud.scan" where none lists them, and the service-needs caller, whose OIDC
    token is GitHub's identity, under "github.actions-oidc", and every workflow whose suite reads the
    data repository with the data reader app's token, or passes on an app's secrets (ci.yml's
    RELEASE_APP_ID and RELEASE_APP_KEY, for pubrel's release workflow), under "github.app-token",
    and crates.yml, where it uploads, under "crates-io.publish". "github.app-token"
    covers the data reader's client id DATA_APP_CLIENT_ID too, so the "other_secrets"
    entry earlier releases added for it comes out (an empty list with it). None where the repository keeps no
    integrations.json, or one that isn't JSON, which the scan reports itself. A path
    already listed, by name or by a pattern, leaves the file as it is, byte for byte;
    nothing else is taken out, since something else may need it, but for the paths this
    sync removes (`gone`, such as the go-live caller service-needs replaced, or the
    per-event workflows ci.yml replaced), which come out of every use, so one sync
    leaves the file as the scan wants it; a use left with no path by that goes too.

    The Bitwarden use moved: pubsec reads pubrules.json's bitwarden block, and the
    scan finds the use there (integrations' json_keys detection). Where the block is, a
    Bitwarden use declared on with-secrets or with-secrets.json names pubrules.json
    instead, and bitwarden.secrets declares it where no Bitwarden use does. Any other
    use declared on a with-secrets.json that is gone names pubrules.json, where the
    block now holds what that file named."""
    path = root / INTEGRATIONS
    if not path.is_file():
        return None
    text = path.read_text(encoding="utf-8")
    try:
        data = json.loads(text)
        uses = data["uses"]
    except (ValueError, KeyError, TypeError):
        return None
    if not isinstance(uses, list) or not all(isinstance(u, dict) for u in uses):
        return None
    from fnmatch import fnmatch  # noqa: PLC0415
    listed = [p for u in uses if str(u.get("plugin", "")).startswith("sonarcloud.")
              for p in u.get("paths") or [] if isinstance(p, str)]
    missing = [name for name, body in wanted
               if name.startswith(".github/workflows/") and "secrets.SONAR_TOKEN" in body
               and not any(name == p or fnmatch(name, p) for p in listed)]
    moved = False
    bitwarden = []
    if has_bitwarden_block(root):
        old = {WITH_SECRETS, f"{WITH_SECRETS}.json"}
        for use in uses:
            paths = use.get("paths")
            if str(use.get("plugin", "")).startswith("bitwarden.") and isinstance(paths, list) and old & set(paths):
                use["paths"] = sorted({*(p for p in paths if p not in old), CONFIG_FILE})
                moved = True
            elif (isinstance(paths, list) and f"{WITH_SECRETS}.json" in paths
                  and not (root / f"{WITH_SECRETS}.json").exists()):
                # What with-secrets.json named (a Terraform provider's token, say) is in the block now.
                use["paths"] = sorted({*(p for p in paths if p != f"{WITH_SECRETS}.json"), CONFIG_FILE})
                moved = True
        if not any(str(u.get("plugin", "")).startswith("bitwarden.") and CONFIG_FILE in (u.get("paths") or [])
                   for u in uses):
            bitwarden = [CONFIG_FILE]
    # ci.yml's release job's, where it can ask an engine, and the service-needs and make-public callers' OIDC token (id-token: write), under GitHub's OIDC use.
    oidc = [p for u in uses if u.get("plugin") == OIDC for p in u.get("paths") or [] if isinstance(p, str)]
    identity = [name for name, body in wanted if name in (PATH, SERVICE_NEEDS, WHEEL, CRATES, MAKE_PUBLIC) and "id-token: write" in body
                and not any(name == p or fnmatch(name, p) for p in oidc)]
    # The wheel workflow's gh, under the GitHub use the scan finds it by.
    ops = [p for u in uses if u.get("plugin") == REPO_OPS for p in u.get("paths") or [] if isinstance(p, str)]
    repo_ops = [name for name, _ in wanted if name in (WHEEL, CRATES) and not any(name == p or fnmatch(name, p) for p in ops)]
    # The crates workflow's upload to the registry, where the crates block turns it on.
    published = [p for u in uses if u.get("plugin") == CRATES_PUBLISH for p in u.get("paths") or [] if isinstance(p, str)]
    uploads = [name for name, body in wanted if name == CRATES and "cargo publish" in body
               and not any(name == p or fnmatch(name, p) for p in published)]
    # The suite's jobs that mint the data reader app's token to read the data repository.
    tokens = [p for u in uses if u.get("plugin") == APP_TOKEN for p in u.get("paths") or [] if isinstance(p, str)]
    reader = [name for name, body in wanted if name.startswith(".github/workflows/")
              and (DATA_REPO_GIVEN.search(body) or APP_SECRET.search(body))
              and not any(name == p or fnmatch(name, p) for p in tokens)]
    others = data.get("other_secrets")
    if isinstance(others, list) and CLIENT_ID_SECRET in others:
        kept = [e for e in others if e != CLIENT_ID_SECRET]
        if kept:
            data["other_secrets"] = kept
        else:
            del data["other_secrets"]
        moved = True
    emptied = []
    for use in uses:
        paths = use.get("paths")
        if isinstance(paths, list) and set(paths) & gone:
            use["paths"] = [p for p in paths if p not in gone]
            moved = True
            if not use["paths"]:
                emptied.append(use)
    if not missing and not moved and not identity and not reader and not bitwarden and not repo_ops and not uploads:
        return INTEGRATIONS, text
    for plugin, paths in (("sonarcloud.scan", missing), (OIDC, identity), (APP_TOKEN, reader), (REPO_OPS, repo_ops),
                          (CRATES_PUBLISH, uploads), (BITWARDEN_USE, bitwarden)):
        if not paths:
            continue
        use = next((u for u in uses if u.get("plugin") == plugin), None)
        if use is None:
            use = {"plugin": plugin, "paths": [], "mode": "required"}
            uses.append(use)
            uses.sort(key=lambda u: str(u.get("plugin", "")))
        use["paths"] = sorted({*use.get("paths", []), *paths})
    # A use whose every path this sync removed declares nothing: the scan calls it stale.
    data["uses"] = [u for u in uses if u.get("paths") or not any(u is e for e in emptied)]
    return INTEGRATIONS, json.dumps(data, indent=2) + "\n"


REVIEW_LICENSES = ".github/dependency-review-licenses.txt"
# ci.yml's plan running the review job on some event.
REVIEWED = re.compile(r'^\s+"review": "', re.M)
CALLED = re.compile(r"""^[ \t-]*uses:[ \t]*['"]?(?P<owner>[A-Za-z0-9-]+)/(?P<path>[^@\s'"]+)@""", re.M)


def review_licenses(config: dict[str, Any], root: Path, wanted: list[tuple[str, str]],
                    gone: frozenset[str] = frozenset()) -> tuple[str, str] | None:
    """The review job's license exceptions, where a workflow pubrules writes runs
    job-review.yml: every reusable workflow and action of the owner's that this
    repository's workflows call, as the purl GitHub's dependency graph gives it,
    without its version. GitHub reads no license for them, and the action takes
    no wildcard, so each is named; the job keeps only the owner's. A workflow this
    sync removes (`gone`) calls nothing any more."""
    bodies = {p: b for p, b in wanted if p.startswith(".github/workflows/")}
    if not any("/job-review.yml@" in b or REVIEWED.search(b) for b in bodies.values()):
        return None
    for found in sorted((root / ".github" / "workflows").glob("*.y*ml")):
        if f".github/workflows/{found.name}" not in gone:
            bodies.setdefault(f".github/workflows/{found.name}", found.read_text(encoding="utf-8"))
    own = owner(config)
    purls = sorted({f"pkg:githubactions/{m['owner']}/{m['path']}" for body in bodies.values()
                    for m in CALLED.finditer(body) if m["owner"] == own})
    return REVIEW_LICENSES, ("# Written by `pubrules sync` from this repository's workflows. Do not edit:\n"
                             "# the review job leaves these out of its license check, and no other.\n"
                             + "".join(f"{p}\n" for p in purls))


def generated(config: dict[str, Any], root: Path) -> list[tuple[str, str]]:
    """The workflow pubrules writes, by path: ci.yml, or none without a ci
    block. A ci.yml of the repository's own stops sync, which would
    otherwise write over it."""
    ci = settings(config, root)
    if ci is None:
        return []
    held = root / PATH
    if held.is_file() and not is_generated(held.read_text(encoding="utf-8")):
        raise Stopped(f"pubrules: {PATH} is the repository's own, and pubrules.json's ci block writes it now: "
                      "move what it runs that the ci block does not into a workflow of another name, "
                      "delete it, and run `pubrules sync`")
    ci["owner"] = owner(config)
    ci["commit"] = release_commit()
    if ci["release"] and not ci["release"].get("local"):
        from .refs import pubrel_commit  # noqa: PLC0415
        written = "".join((root / p).read_text(encoding="utf-8") for p in (PATH, *OLD)
                          if (root / p).is_file())
        ci["release"]["commit"] = pubrel_commit(ci["release"]["pubrel"], written, ci["owner"])
    return [(PATH, ci_workflow(ci))]


# wheel.yml's header (src/pubrules/wheel.py writes the file).
WHEEL_HEADER = ("# Written by `pubrules sync` from the wheel block of pubrules.json. Do not edit:\n"
                "# change pubrules.json and run `pubrules sync`.\n")


# crates.yml's header (src/pubrules/crates.py writes the file).
CRATES_HEADER = ("# Written by `pubrules sync` from the crates block of pubrules.json. Do not edit:\n"
                 "# change pubrules.json and run `pubrules sync`.\n")


def is_generated(text: str) -> bool:
    """Whether sync wrote it: ci.yml, wheel.yml (src/pubrules/wheel.py) or crates.yml (src/pubrules/crates.py)."""
    return text.startswith((HEADER, WHEEL_HEADER, CRATES_HEADER))


def leftovers(config: dict[str, Any], root: Path) -> list[str]:
    """The workflows ci.yml replaces, which sync removes: the per-event ones
    (pr.yml, queue.yml, main.yml, nightly.yml) an earlier pubrules wrote, and
    only those, by sync's header."""
    if config.get("ci") is None:
        return []
    return [p for p in OLD if (root / p).is_file() and is_generated((root / p).read_text(encoding="utf-8"))]



# A workflow_run trigger's list of workflows, inline (`workflows: [main, x]`)
# or as a block (`workflows:` then `- main` lines), and `main` in either.
INLINE_RUNS = re.compile(r"(\bworkflows:[ \t]*\[)([^\]\n]*)(\])")
BLOCK_RUNS = re.compile(r"(\bworkflows:[ \t]*(?:#[^\n]*)?\n)((?:[ \t]*-[ \t]*[^\n]*\n)+)")
INLINE_MAIN = re.compile(r"(^|,)([ \t]*)(['\"]?)main\3([ \t]*)(?=,|$)")
BLOCK_MAIN = re.compile(r"^([ \t]*-[ \t]*)(['\"]?)main\2([ \t]*(?:#[^\n]*)?)$", re.M)


def after_main(text: str) -> bool:
    """Whether a workflow runs after the workflow named main (workflow_run)."""
    import yaml  # noqa: PLC0415
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError:
        return False
    on = data.get("on", data.get(True)) if isinstance(data, dict) else None
    run = on.get("workflow_run") if isinstance(on, dict) else None
    names = run.get("workflows") if isinstance(run, dict) else None
    return isinstance(names, list) and "main" in names


def to_ci(text: str) -> str:
    """The workflow with `main` in its workflow_run's workflows as `ci`, in
    the inline form and the block form alike, the rest as it was."""
    text = INLINE_RUNS.sub(lambda m: m[1] + INLINE_MAIN.sub(r"\1\2\3ci\3\4", m[2]) + m[3], text)
    return BLOCK_RUNS.sub(lambda m: m[1] + BLOCK_MAIN.sub(r"\1\2ci\2\3", m[2]), text)


def moved_triggers(config: dict[str, Any], root: Path) -> list[tuple[str, str]]:
    """The repository's own workflows that run after a run of main.yml (a
    workflow_run on the workflow named main, such as a deploy or a wheel
    upload), as they must read now that ci.yml, named ci, runs main's jobs:
    on ci in its place, so one sync leaves nothing waiting on a workflow
    that is gone. A workflow sync writes is left to sync. One that still
    runs after main once moved, in a shape this cannot rewrite, stops sync,
    which would leave it waiting forever."""
    folder = root / ".github" / "workflows"
    if config.get("ci") is None or not folder.is_dir():
        return []
    out = []
    for path in sorted(folder.glob("*.y*ml")):
        name = f".github/workflows/{path.name}"
        text = path.read_text(encoding="utf-8")
        if name in OLD or is_generated(text) or not after_main(text):
            continue
        moved = to_ci(text)
        if after_main(moved):
            raise Settings(f"pubrules: {name} runs after the workflow named main (workflow_run), which ci.yml (named ci) "
                       "replaces, in a form sync cannot rewrite: name ci in its workflows in place of main")
        out.append((name, moved))
    return out


if __name__ == "__main__":
    # Writes each kind's entry workflow from the job table, in the pubrules
    # checkout this runs in.
    here = Path.cwd()
    for name, text in entries(here):
        (here / name).write_text(text, encoding="utf-8")
        print(f"wrote    {name}")
