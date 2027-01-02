"""`pubrules`: keep a repository's shared testing files in step. Built with pubcli: `pubrules --help`
lists the commands a person or an LLM runs, `pubrules COMMAND --help` says what one takes, and
`pubrules --describe` prints every command, the workflows' own steps among them, as JSON.

The deploy walk and the k8s checks are pubdeploy's: ./pubdeploy, which
`pubrules sync` writes in a repository with a deploy block, runs them. What a
control plane runs across many repositories (the board, state files,
variables, freshness), and a repository's hosting (the Terraform modules,
terraform.yml, deploy-static, docker-build, dns check and site check), are
not pubrules': pubrules' README says where each went.

Files are either *managed* -- owned by pubrules, rewritten by `sync`, and
compared by `sync --check`, so they cannot drift -- or *seeded*: written once
by `init` and the repository's own from then on. Extensions go in seeded
files (the Makefile includes `pubrules.mk`, or a Python package's `pubrules-python.mk`; requirements.txt includes
requirements-pubrules.txt), so nothing managed is ever edited by hand. One
file is neither: .gitignore is the repository's own, but `init` and `sync`
add `.env`, `.venv`, `coverage` and `.coverage` to it when they're missing (ignores.py), and `sync --check` fails
until they have.

Only this module imports pubcli: pubfleet and the engine use pubrules as a library (api.py), and
pubactions' cache runs cache.py where nothing is installed.
"""

from __future__ import annotations

import functools
import itertools
import os
import re
import subprocess
import sys
import traceback
import urllib.error
from collections.abc import Callable
from pathlib import Path
from typing import Any

from pubcli import (
    BadData,
    Command,
    ConfigError,
    Context,
    Denied,
    Failure,
    No,
    NoInput,
    Program,
    Unavailable,
    UsageError,
    codes,
)

from . import __version__, stopped
from .age import say as waits
from .refs import ENGINE

# Who a command is for (pubcli's RULES.md, CLI-02). A person's alone: it makes a key, spends money, or
# changes what GitHub protects.
ANYONE, PERSON, MACHINE = ("person", "llm"), ("person",), ("machine",)
KINDS: dict[type[stopped.Stopped], type[Failure]] = {
    stopped.Usage: UsageError, stopped.Bad: BadData, stopped.Missing: NoInput, stopped.NoAnswer: Unavailable,
    stopped.NotAllowed: Denied, stopped.Settings: ConfigError}

# Commands that judge or write a repository by its pinned standard: run as
# any other pubrules, they would check it against rules it does not pin, or
# write files `sync --check` then rejects. Commands that move a repository
# to this pubrules (bump, pins, nightly), start one (init, new), or act on
# other repositories run as whichever pubrules is installed.
PINNED_COMMANDS = {"sync", "lock", "supply-chain", "doc-coverage", "required", "conform", "gherkin", "audit",
                   "audit-prepare", "audit-draft", "record", "derived", "jobs", "pages"}

program = Program(
    "pubrules", __version__, summary="Keep a repository's shared testing files, CI and standard in step.",
    examples=["./pubrules sync --check", "./pubrules lock", "./pubrules conform"],
    variables={"PUBRULES_ANY_VERSION": "1 runs this pubrules where the repository pins another"},
    docs="https://github.com/Sustenaut/pubrules#readme", issues="https://github.com/Sustenaut/pubrules/issues")


def wrong_pubrules(root: Path, command: str) -> str | None:
    """Why this pubrules must not run `command` here: the repository's lock pins
    another release. None when it pins this one or none, or with
    $PUBRULES_ANY_VERSION set."""
    from .locking import _release  # noqa: PLC0415
    if command not in PINNED_COMMANDS or os.environ.get("PUBRULES_ANY_VERSION"):
        return None
    from .freshness import pinned_package  # noqa: PLC0415
    found = pinned_package(root)
    if found is None or found == ("pubrules", __version__):
        return None
    package, pin = found
    move = ("; `pubrules bump` moves the repository to this one"
            if package == "pubkit" or _release(__version__) > _release(pin) else "")
    return (f"this repository pins {package} {pin}, and this is pubrules {__version__}: run "
            f"`make venv` to install the pinned one, or `./pubrules {command} ...`, which runs it"
            f"{move} (PUBRULES_ANY_VERSION=1 runs this one anyway)")


def failure(why: SystemExit) -> Failure:
    """What the library stopped with, as the failure of its kind. All but the first line of a long
    reason goes to stderr before it, since a failure is one line, and the last."""
    first, _, rest = str(why.code).removeprefix("pubrules: ").removeprefix("pubrules ").partition("\n")
    if rest.strip():
        print(rest.rstrip(), file=sys.stderr)
    return KINDS.get(type(why), No)(first.rstrip(":") if rest.strip() else first)


class Broken(Failure):
    """A bug in pubrules, in a command whose last line on stderr another program shows as the reason."""
    code = codes.BUG


def not_installed(why: BaseException | None) -> str | None:
    """The program a subprocess didn't find, when that is why it failed. A file of ours that is
    missing, or a script at a path, is not one."""
    if isinstance(why, urllib.error.URLError):  # how integrations says it
        why = why.reason if isinstance(why.reason, BaseException) else None
    if not isinstance(why, FileNotFoundError) or not isinstance(why.filename, str) or os.path.basename(why.filename) != why.filename:
        return None
    frames = traceback.extract_tb(why.__traceback__)
    return why.filename if frames and frames[-1].filename == subprocess.__file__ else None


def unexpected(why: Exception) -> Broken:
    """A bug, as the failure it ends with once the place to report it has been said: the reason comes last."""
    print(f"this is a bug in pubrules; please report it: {program.issues}", file=sys.stderr)
    return Broken(f"unexpected error: {type(why).__name__}: {why}")


def command(path: str, *, reason_last: bool = False, **kw: Any) -> Callable[[Callable[[Context], int | None]], Command]:
    """`program.command`, whose handler runs only as the pubrules the repository pins, where it must,
    and ends as its failure's kind says. With `reason_last`, a bug's reason comes after where to report it."""
    made = program.command(path, **kw)

    def take(handler: Callable[[Context], int | None]) -> Command:
        @functools.wraps(handler)
        def run(ctx: Context) -> int | None:
            if (why := wrong_pubrules(Path.cwd(), path.split()[0])) is not None:
                raise ConfigError(why)
            try:
                return handler(ctx)
            except SystemExit as e:
                if not isinstance(e.code, str):
                    return 1 if e.code else 0
                raise failure(e) from e
            except subprocess.CalledProcessError as e:
                said = e.stderr.decode(errors="replace") if isinstance(e.stderr, bytes) else e.stderr or ""
                if said.strip():
                    print(said.rstrip(), file=sys.stderr)
                ran = e.cmd if isinstance(e.cmd, str) else " ".join(map(str, e.cmd))
                raise No(f"`{ran}` failed (exit {e.returncode})") from e
            except Exception as e:
                if (missing := not_installed(e)) is not None:
                    raise ConfigError(f"needs {missing}, which isn't installed") from e
                if isinstance(e, (urllib.error.URLError, TimeoutError, ConnectionError)):
                    raise Unavailable(f"a service did not answer: {e}") from e
                from integrations.calls import IntegrationError  # noqa: PLC0415 - only when something failed
                if isinstance(e, IntegrationError):
                    raise Unavailable(str(e)) from e
                if reason_last:
                    raise unexpected(e) from e
                raise
        return made(run)
    return take


def at(path: str | None, what: str) -> Path | None:
    """`path`, resolved, where a command may read and write (paths.py)."""
    from .paths import confined  # noqa: PLC0415
    return confined(path, what) if path else None


def one_of(ctx: Context, name: str, known: tuple[str, ...]) -> str:
    """The option's value, when it is one of `known`."""
    value = getattr(ctx.args, name)
    if value not in known:
        raise UsageError(f"--{name} is one of {', '.join(known)}, not {value!r}")
    return value


def no_check(ctx: Context, instead: str = "Run it in a clone of its own") -> None:
    """Refuse `--check` where the answer is only known once the work is done."""
    if ctx.args.check:
        raise UsageError(f"{ctx.command} takes no --check: what would change is only known once it is done. {instead}")


def show(lines: list[str]) -> None:
    """What a command that moves pins did, then what it left because it is too new."""
    for line in lines:
        print(line)
    waits()


# A repository's own files


@command("init", help="Write the shared files into this repository.", audience=ANYONE, writes="local",
         examples=["pubrules init --kind=utility", "pubrules init --kind=service --project=NAME"])
def init(ctx: Context) -> int:
    from .repository import KINDS as KINDS_OF  # noqa: PLC0415
    from .repository import init as run  # noqa: PLC0415
    kind = one_of(ctx, "kind", KINDS_OF)
    no_check(ctx)
    return run(Path.cwd(), kind, ctx.args.bin, ctx.args.project)


init.option("--kind", metavar="KIND", required=True, help="rust, utility, service or content")
init.option("--bin", metavar="NAME", help="the program under test, for <NAME>_BIN_DIR")
init.option("--project", metavar="NAME", help="service: the Bitwarden Secrets Manager project (name or id) with-secrets "
                                              "reads, written to pubrules.json's bitwarden block")


@command("new", help="Start a new Rust package that meets the standard, in an empty repository. It makes the package's "
                     "release key, which is a person's.",
         audience=PERSON, writes="local", examples=["pubrules new --name=pubfoo --tag=PKG-PUBFOO-10-2026"])
def new(ctx: Context) -> int:
    from .new import run  # noqa: PLC0415
    no_check(ctx)
    a = ctx.args
    return run(Path.cwd(), a.name, a.tag, a.description, owner=a.owner, key=not a.no_key, lock=not a.no_lock)


new.option("--name", metavar="NAME", required=True, help="the package's name, which is also its binary's")
new.option("--tag", metavar="TAG", required=True, help="its Section 9.1 tag, PKG-XXXXXX-MM-YYYY")
new.option("--owner", metavar="OWNER", help="the GitHub owner of its repository; by default the owner of the origin remote")
new.option("--description", metavar="TEXT", default="", help="one sentence on what it is for")
new.option("--no-key", action="store_true", help="do not create the corpus workspace and release key (for tests)")
new.option("--no-lock", action="store_true", help="do not lock the test requirements, which needs the network")


@command("sync", help="Rewrite the managed files, or with --check verify them.", audience=ANYONE, writes="local",
         examples=["./pubrules sync", "./pubrules sync --check"])
def sync(ctx: Context) -> int:
    from .repository import sync as run  # noqa: PLC0415
    return run(Path.cwd(), ctx.args.check)


@command("lock", help="Pin tests/requirements.txt with hashes, each new third-party version once it is 3 days old. --take "
                      "skips that wait, which is there because a malicious release is mostly found within days.",
         audience=ANYONE, writes="local", examples=["./pubrules lock"])
def lock(ctx: Context) -> int:
    from .locking import lock as run  # noqa: PLC0415
    no_check(ctx)
    try:
        return run(Path.cwd(), tuple(ctx.args.take))
    finally:
        waits()


lock.option("--take", action="append", default=[], metavar="NAME",
            help="take this package's newest version now, however new it is; may be given again")


@command("bump", help="Move this repository to this pubrules: managed files, lock, workflow pins.", audience=ANYONE,
         writes="local", examples=["pubrules bump"])
def bump(ctx: Context) -> int:
    from .repository import bump as run  # noqa: PLC0415
    no_check(ctx)
    return run(Path.cwd())


@command("derived", help="The generated files: make them, check them, or list them. It runs the commands pubrules.json names. "
                         "Give one of --write, --check, --list, --sums, --recorded and --wheel.",
         audience=ANYONE, writes="local", examples=["./pubrules derived --write", "./pubrules derived --check"])
def derived(ctx: Context) -> int:
    from . import built_sums  # noqa: PLC0415
    from . import derived as files  # noqa: PLC0415
    from .repository import read_config  # noqa: PLC0415
    a, root = ctx.args, Path.cwd()
    modes = {"--write": a.write, "--check": a.check, "--list": a.list, "--sums": a.sums, "--recorded": a.recorded,
             "--wheel": a.wheel is not None}
    if sum(modes.values()) != 1:
        raise UsageError(f"derived takes one of {', '.join(modes)}")
    if a.built and not a.write:
        raise UsageError("derived --built goes with --write")
    config = read_config(root)
    if bad := files.problems(config.get(files.BLOCK, {})):
        raise ConfigError(f"pubrules.json: {'; '.join(bad)}")
    if a.list:
        print(files.listed(root, config))
        return 0
    if a.sums or a.recorded or a.wheel is not None:
        return built_sums.run(root, config, wheel=a.wheel, compare=not a.sums)
    return files.write(root, config, built_only=a.built) if a.write else files.check(root, config)


derived.option("--write", action="store_true", help="make every generated file")
derived.option("--built", action="store_true", help="with --write: only the files builds make")
derived.option("--list", action="store_true", help="print them, as JSON")
derived.option("--sums", action="store_true",
               help="make the built files and print each one's SHA-256, on one line: the fact a release records")
derived.option("--recorded", action="store_true",
               help="make the built files, then fail where one is not what CHANGELOG.md's release records")
derived.option("--wheel", metavar="FILE",
               help="fail where a built file's copy in this wheel is not what CHANGELOG.md's release records")


@command("pages", help="The generated sections of SECURITY.md and READMEs, which sync makes too. Give one of --start, --write and --check.",
         audience=ANYONE, writes="local", examples=["./pubrules pages --start", "./pubrules pages --check"])
def pages(ctx: Context) -> int:
    from .pages import main as run  # noqa: PLC0415
    from .repository import read_config  # noqa: PLC0415
    a = ctx.args
    if a.start + a.write + a.check != 1:
        raise UsageError("pages takes one of --start, --write, --check")
    if a.start and a.programs:
        raise UsageError("pages --programs goes with --write or --check")
    return run(Path.cwd(), read_config(Path.cwd()), a)


pages.option("--start", action="store_true", help="write a SECURITY.md where there is none, put the sections a released package's README lacks in it, and list what it may say twice")
pages.option("--write", action="store_true", help="make the generated sections again")
pages.option("--programs", action="store_true",
             help="with --write or --check: interface.json instead, from the installed programs; --write makes the README's commands from it too")


@command("supply-chain", help="Write each crate's SUPPLY-CHAIN.md, or with --check verify it.", audience=ANYONE, writes="local",
         examples=["./pubrules supply-chain --check my-crate"])
def supply_chain(ctx: Context) -> int:
    from .supply_chain import run  # noqa: PLC0415
    return run(Path.cwd(), ctx.args.crates, ctx.args.check)


supply_chain.operand("crates", many=True, metavar="CRATE", help="the crates")


@command("doc-coverage", help="Write each library's TESTING.md, or with --check verify it.", audience=ANYONE, writes="local",
         examples=["./pubrules doc-coverage --check"])
def doc_coverage(ctx: Context) -> int:
    from .doc_coverage import run  # noqa: PLC0415
    return run(Path.cwd(), ctx.args.crates, ctx.args.check)


doc_coverage.operand("crates", many=True, optional=True, metavar="CRATE",
                     help="the crates; by default every published library here")


# What holds a repository to the standard


@command("conform", help="Check the standard's required files and settings, and the exceptions.", audience=ANYONE,
         examples=["./pubrules conform"])
def conform(ctx: Context) -> int:
    from .repository import conform as run  # noqa: PLC0415
    return run(Path.cwd())


@command("gherkin", help="Check that every test is a Gherkin scenario (TEST-01..03), and list the exceptions.", audience=ANYONE,
         examples=["./pubrules gherkin"])
def gherkin(ctx: Context) -> int:
    from .gherkin import main as run  # noqa: PLC0415
    from .repository import read_config  # noqa: PLC0415
    return run(Path.cwd(), read_config(Path.cwd()))


@command("jobs", help="Print the workflows of this repository that a person can start, as JSON: what a package or the jobs "
                      "block declares.", audience=ANYONE, examples=["./pubrules jobs"])
def jobs(ctx: Context) -> int:
    from .jobs import run  # noqa: PLC0415
    from .repository import read_config  # noqa: PLC0415
    return run(Path.cwd(), read_config(Path.cwd()))


@command("required", help="Print the make targets each rust-ci.yml job must run, from the standard.", audience=MACHINE,
         examples=["pubrules required --github-output --event pull_request --head-ref BRANCH"])
def required(ctx: Context) -> int:
    from .repository import required as run  # noqa: PLC0415
    a = ctx.args
    return run(Path.cwd(), a.github_output, a.event, a.head_ref, a.changed_files)


required.option("--github-output", action="store_true", help="also append them to $GITHUB_OUTPUT")
required.option("--event", metavar="EVENT", default="", help="the GitHub event: on a pull_request, fuzz and cross may be skipped")
required.option("--head-ref", metavar="BRANCH", default="", help="the pull request's branch; a release/ branch runs everything")
required.option("--changed-files", metavar="FILE", help="a file listing the paths the pull request changes, one per line")


# A release's quality audit (RS-REL-01). `--check` is what each release.json runs, and its words are in
# every audit's scope, so this one keeps them.


@command("audit", help="Check a release's quality audit (RS-REL-01). Give --check or --standard; audit-prepare writes one.",
         audience=ANYONE, examples=["./pubrules audit --check my-crate 1.2.3", "./pubrules audit --standard"])
def audit(ctx: Context) -> int:
    from .audit import run  # noqa: PLC0415
    a = ctx.args
    if (a.check is None) == (not a.standard):
        raise UsageError("audit takes --check or --standard; audit-prepare and audit-draft write a report")
    return run(Path.cwd(), a.check or [], a.standard)


audit.option("--check", nargs="*", metavar="PACKAGE VERSION",
             help="pass only if audit/PACKAGE-VERSION.md is current, blocks nothing and has nothing left to review; without "
                  "them, the release pubrel prepare is cutting ($PUBREL_PACKAGE, $PUBREL_VERSION)")
audit.option("--standard", action="store_true",
             help="print the sha256 of the standard this pubrules ships, for a report's header")


@command("audit-prepare", help="Write a release's audit report with every rule a machine can decide. It runs cargo and the "
                               "repository's make targets, and takes some minutes.",
         audience=ANYONE, writes="local", examples=["./pubrules audit-prepare --package my-crate",
                                                    "./pubrules audit-prepare --package my-crate --rescope"])
def audit_prepare(ctx: Context) -> int:
    from .audit_prepare import prepare, rescope  # noqa: PLC0415
    no_check(ctx, "`pubrules audit --check` judges a report")
    a, root = ctx.args, Path.cwd()
    if a.rescope:
        return rescope(root, a.package, a.release, a.out)
    return prepare(root, a.package, a.release, a.out, a.quick, a.force)


audit_prepare.option("--package", metavar="NAME", required=True, help="the package being released")
audit_prepare.option("--version", dest="release", metavar="VERSION",
                     help="the version being released; by default `pubrel next --package NAME`")
audit_prepare.option("--out", metavar="FILE", help="write here, not audit/PACKAGE-VERSION.md")
audit_prepare.option("--quick", action="store_true",
                     help="skip the docs.rs, MSRV and publish builds and the make targets")
audit_prepare.option("--force", action="store_true",
                     help="write over an existing report, a person's review in it too")
audit_prepare.option("--rescope", action="store_true",
                     help="hash the tree again into the existing report, once a person has checked its verdicts hold for what "
                          "changed after it was made")


@command("audit-draft", help="Have Claude draft the rules left for review in an audit report. It sends the package's diff to the "
                             "Claude API, which costs money.",
         audience=PERSON, writes="remote", examples=["./with-secrets ./pubrules audit-draft --package my-crate"],
         variables={"ANTHROPIC_API_KEY": "the Claude API key", "PUBRULES_AUDIT_MODEL": "the model, when --model is not given"})
def audit_draft(ctx: Context) -> None:
    from .audit_draft import draft  # noqa: PLC0415
    a = ctx.args
    draft(Path.cwd(), a.package, a.report, a.model, ctx.confirm, look=ctx.dry_run)


audit_draft.option("--package", metavar="NAME", required=True, help="the package being released")
audit_draft.option("--report", metavar="FILE", help="the report to draft into; by default audit/PACKAGE-VERSION.md")
audit_draft.option("--model", metavar="ID", help="the Claude model; by default $PUBRULES_AUDIT_MODEL, or claude-opus-5-5")


# The decision log

program.group("decisions", help="Keep the decision log whole.")


@command("decisions check", help="Fail on a malformed statement, a broken link or a stale TIMELINE.md.", audience=ANYONE,
         examples=["./pubrules decisions check"])
def decisions_check(ctx: Context) -> int:
    from .decisions import check, settings  # noqa: PLC0415
    return check(settings(Path.cwd()))


@command("decisions timeline", help="Write TIMELINE.md from the log.", audience=ANYONE, writes="local",
         examples=["./pubrules decisions timeline"])
def decisions_timeline(ctx: Context) -> int:
    from .decisions import write_timeline  # noqa: PLC0415
    return write_timeline(Path.cwd(), ctx.args.check)


@command("decisions require-new", help="Fail unless the commits since BASE add a Y-statement, or only move versions and a "
                                       "standing statement covers that.", audience=ANYONE,
         examples=["./pubrules decisions require-new origin/main"])
def decisions_require_new(ctx: Context) -> int:
    from .decisions import require_new, settings  # noqa: PLC0415
    return require_new(settings(Path.cwd()), Path.cwd(), ctx.args.base)


decisions_require_new.operand("base", metavar="BASE", help="the commit the pull request starts from")


@command("decisions tests", help="List the scenarios tagged @adr-NNNN.", audience=ANYONE, examples=["./pubrules decisions tests 0001"])
def decisions_tests(ctx: Context) -> int:
    from .decisions import list_tests  # noqa: PLC0415
    return list_tests(Path.cwd(), ctx.args.adr)


decisions_tests.operand("adr", metavar="NNNN", help="the ADR's number")


# What GitHub protects


@command("protect", help="Put pubrules' rulesets on the default branch and the release tags of each repository. It shows how each "
                         "differs, then asks.",
         audience=PERSON, writes="remote", examples=["./pubrules protect --check", "./pubrules protect OWNER/NAME"])
def protect(ctx: Context) -> int:
    from .protect import run  # noqa: PLC0415
    a = ctx.args
    if a.repos_file and a.require:
        raise UsageError("protect: --repos takes the place of --require")
    if a.release_app is not None and not a.require:
        raise UsageError("protect: --release-app goes with --require; a repository's own pubrules.json names its release_app")
    repos_file = at(a.repos_file, "the --repos file")

    def bring(check: bool) -> int:
        return run(a.repos, check, a.require, tags=not a.no_tags, queue=not a.no_queue, repos_file=repos_file,
                   release_app=a.release_app, write_environments=a.environments)
    if a.check:
        return bring(True)
    if ctx.dry_run or not a.yes:
        if not bring(True) or not ctx.confirm("Bring them in line?"):
            return 0
    return bring(False)


protect.option("--check", action="store_true", help="change nothing: print how each differs, and fail when one does")
protect.option("--repos", dest="repos_file", metavar="FILE",
               help="the repos file: protect those it marks, each by its own pubrules.json")
protect.option("--environments", action="store_true",
               help="also bring its GitHub environments and release labels to what its pubrules.json says; without this they are "
                    "only reported")
protect.option("--require", action="append", metavar="CHECK",
               help="a check the named repositories require, instead of their own pubrules.json; repeat it")
protect.option("--release-app", type=int, metavar="ID",
               help="with --require, the GitHub App whose token pushes release tags, which alone may bypass the tag ruleset")
protect.option("--no-tags", action="store_true",
               help="leave out the release tag ruleset, for repositories that release no tags")
protect.option("--no-queue", action="store_true",
               help="merge from a branch up to date with main instead of through the merge queue, for repositories GitHub offers "
                    "no merge queue (a user's, or a private one)")
protect.operand("repos", many=True, optional=True, metavar="REPO",
                help="OWNER/NAME, read from its own pubrules.json on GitHub; by default those the repos file marks, or this "
                     "repository from ./pubrules.json")


# A build's cache: the same functions pubrules' own action runs with nothing installed (cache.py)

program.group("cache", help="Keep what a build fetched or made, by pubrules.json's cache rules.")


def cached(do: Callable[[], int]) -> int:
    from .cache import CacheError, Misused, NotMade  # noqa: PLC0415
    try:
        return do()
    except CacheError as e:
        kind = {Misused: UsageError, NotMade: No}.get(type(e), ConfigError)
        raise kind(f"cache: {e}") from e


@command("cache plan", help="Print each entry's path and actions/cache key.", audience=MACHINE,
         variables={"PUBRULES_TODAY": "the date to plan for, YYYY-MM-DD"})
def cache_plan(ctx: Context) -> int:
    from .cache import show_plan  # noqa: PLC0415
    a = ctx.args
    return cached(lambda: show_plan(Path.cwd(), a.github_output, a.fresh, a.refresh))


cache_plan.option("--github-output", action="store_true", help="also append them to $GITHUB_OUTPUT")
cache_plan.option("--fresh", action="store_true", help="restore no fetched entry")
cache_plan.option("--refresh", action="store_true", help="restore no entry, fetched or made")


@command("cache run", help="Reuse a unit's outputs, or make them with a command and keep them.", audience=MACHINE, writes="local",
         examples=["pubrules cache run packs --unit tallinn --output tallinn.pmtiles -- bin/build tallinn"])
def cache_run(ctx: Context) -> int:
    from .cache import run_entry  # noqa: PLC0415
    if ctx.args.words:
        raise UsageError("put the command after --, as in: pubrules cache run NAME --output FILE -- COMMAND")
    no_check(ctx)
    return cached(lambda: run_entry(Path.cwd(), ctx.args.name, ctx.args.unit, ctx.args.output, _after or []))


cache_run.option("--unit", metavar="VALUE", help="what the entry's {unit} stands for")
cache_run.option("--output", action="append", default=[], metavar="FILE", help="a file the command writes; may be given again")
cache_run.operand("name", metavar="NAME", help="the entry of pubrules.json's cache block")
cache_run.operand("words", many=True, optional=True, metavar="-- COMMAND", help="the command and its own words, after --")


@command("cache prune", help="Drop what no run used since the last prune (actions/cache's save step does this).", audience=MACHINE,
         writes="local")
def cache_prune(ctx: Context) -> int:
    from .cache import prune_all  # noqa: PLC0415
    no_check(ctx)
    return cached(lambda: prune_all(Path.cwd()))


# The release and CI tools

program.group("tools", help="The release and CI tools, prebuilt where pubrules pins them.")


@command("tools install", help="Install each NAME@VERSION, downloaded where pinned, else with cargo install.", audience=MACHINE,
         writes="local", examples=["pubrules tools install cargo-vet@0.10.1"])
def tools_install(ctx: Context) -> int:
    from .tools import checked, install, target  # noqa: PLC0415
    no_check(ctx)
    a = ctx.args
    return install(a.specs, checked(a.tools), Path(a.dir).expanduser(), a.target if a.target is not None else target())


tools_install.operand("specs", many=True, metavar="NAME@VERSION", help="the tools")
tools_install.option("--dir", metavar="DIR", default="~/.cargo/bin", help="where the binaries go (default: ~/.cargo/bin)")
tools_install.option("--target", metavar="TARGET", help="the target whose pins apply (default: this machine's)")


@command("tools check", help="Check tools.json.", audience=MACHINE)
def tools_check(ctx: Context) -> int:
    from .tools import check  # noqa: PLC0415
    return check(ctx.args.tools)


for one in (tools_install, tools_check):
    one.option("--tools", metavar="FILE", help="other pins than the ones pubrules ships")


# The nightly's and the waves' steps

program.group("floors", help="Advisory floors: the lowest versions an advisory leaves safe.")


@command("floors check", help="Fail on a locked copy below a floor.", audience=MACHINE)
def floors_check(ctx: Context) -> int:
    from .floors import FILE, check  # noqa: PLC0415
    return check(Path.cwd(), at(ctx.args.file or FILE, "the floors file"))


floors_check.operand("file", optional=True, metavar="FILE", help="the floors file (default: floors.json)")


@command("floors apply", help="Raise every locked copy below a floor, and copy the file in as floors.json.", audience=MACHINE,
         writes="local")
def floors_apply(ctx: Context) -> int:
    from .floors import main_apply  # noqa: PLC0415
    no_check(ctx, "`pubrules floors check FILE` says what is below one")
    return main_apply(Path.cwd(), at(ctx.args.file, "the floors file"))


floors_apply.operand("file", metavar="FILE", help="the floors file")


@command("pins", help="Move every outdated pub* pin to its latest release.", audience=MACHINE, writes="local")
def pins(ctx: Context) -> None:
    from .nightly import pins as run  # noqa: PLC0415
    no_check(ctx)
    show(run(Path.cwd(), ctx.args.pubrel, lock=not ctx.args.no_lock))


pins.option("--pubrel", metavar="VERSION", default="", help="pubrel's latest release, for its workflow pins")
pins.option("--no-lock", action="store_true", help="do not relock (it needs the network)")


@command("actions", help="Move each third-party GitHub Action pinned by commit to its latest release.", audience=MACHINE, writes="local")
def actions(ctx: Context) -> None:
    from .nightly import actions as run  # noqa: PLC0415
    no_check(ctx)
    show(run(Path.cwd()))


@command("images", help="Move the tools Dockerfiles pin and the images built elsewhere, by digest.", audience=MACHINE, writes="local")
def images(ctx: Context) -> None:
    from .images import run  # noqa: PLC0415
    no_check(ctx)
    show(run(Path.cwd()))


@command("crates", help="Update other crates, keeping only what cargo vet audits and cargo deny passes.", audience=MACHINE,
         writes="local")
def crates(ctx: Context) -> int:
    from .nightly import crates as run  # noqa: PLC0415
    no_check(ctx)
    done = run(Path.cwd(), Path(ctx.args.report) if ctx.args.report else None)
    waits()
    return done


crates.option("--report", metavar="FILE", help="write what was updated and skipped, as JSON")


@command("record", help="Add a pubrel row for each package the last commit needs one for.", audience=MACHINE,
         writes="local", reason_last=True,
         examples=['pubrules record --category security "Raise lxml to 6.1.1"'])
def record(ctx: Context) -> None:
    from .nightly import record as run  # noqa: PLC0415
    no_check(ctx, "`pubrel check` says which packages need one")
    for package in run(Path.cwd(), ctx.args.text, ctx.args.category):
        print(f"recorded for {package}")


record.option("--category", metavar="CATEGORY", default="internal",
              help="the row's pubrel category (default: internal; the security pass's is security)")
record.operand("text", metavar="TEXT", help="what changed")


@command("nightly", help="Commit the pins, the actions, then the audited crate updates, and write the pull request's body.",
         audience=MACHINE, writes="local")
def nightly(ctx: Context) -> int:
    from .nightly import nightly as run  # noqa: PLC0415
    no_check(ctx)
    a = ctx.args
    return run(Path.cwd(), a.pubrel, Path(a.body), Path(a.result) if a.result else None)


nightly.option("--pubrel", metavar="VERSION", required=True, help="pubrel's latest release, for its workflow pins")
nightly.option("--body", metavar="FILE", required=True, help="where to write the pull request's body")
nightly.option("--result", metavar="FILE",
               help="where to write what the run found, as JSON: the files no set of versions was found for")


@command("wave-pins", help="Commit the pins of what a release wave has just released, and nothing else. Prints one JSON object.",
         reason_last=True, audience=MACHINE, writes="local")
def wave_pins(ctx: Context) -> int:
    from .wave_pins import run  # noqa: PLC0415
    no_check(ctx)
    return run(Path.cwd(), Path(ctx.args.versions), Path(ctx.args.body))


wave_pins.option("--versions", metavar="FILE", required=True, help='those versions, as JSON: {"owner/name": "1.2.3"}')
wave_pins.option("--body", metavar="FILE", required=True, help="where to write the pull request's body")


# What the workflows ask the convergence engine


@command("service-needs", help="Ask the convergence engine to check a unit's needs, or fulfil them once a person approves, and "
                               "wait for the end: the service-needs workflow's step.",
         audience=MACHINE, writes="remote", examples=["pubrules service-needs --unit storage --stage ask --yes"])
def service_needs(ctx: Context) -> int:
    from .service_needs import KINDS as ASKED  # noqa: PLC0415
    from .service_needs import run  # noqa: PLC0415
    a = ctx.args
    kind, stage = one_of(ctx, "kind", ASKED), one_of(ctx, "stage", ("both", "ask", "wait"))
    if stage == "wait":
        if not a.request:
            raise UsageError("--stage wait needs --request, the id `--stage ask` gave")
    elif not ctx.confirm(f"Ask {a.engine} to {kind} {a.unit}?"):
        return 0
    return run(a)


service_needs.option("--unit", metavar="UNIT", required=True, help="the deploy unit (a fulfil), or what the gate is for")
service_needs.option("--kind", metavar="KIND", default="check", help="check (default), fulfil or gate")
service_needs.option("--plan", metavar="TEXT", default="", help="a gate's plan, which the approver reads (8 KB at most)")
service_needs.option("--stage", metavar="STAGE", default="both",
                     help="ask: ask, and follow it until its plan is walked (the approval box, and the request's id as the step "
                          "output `request`); wait: follow --request to its end; both (default)")
service_needs.option("--request", metavar="ID", default="", help="wait: the request `ask` made")

program.group("label-release", help="The steps of pubrules' release workflows.")


def step(name: str, help: str, question: str = "", **options: dict[str, Any]) -> Command:  # noqa: A002 - argparse's word
    """One step, with its options. One that has the engine or the release change asks `question` first."""
    @command(f"label-release {name}", help=help, audience=MACHINE, writes="remote" if question else None)
    def run(ctx: Context) -> int:
        from .label_release import run_stage  # noqa: PLC0415
        if question and not ctx.confirm(question):
            return 0
        return run_stage(name, ctx.args)
    for flag, kw in options.items():
        run.option(f"--{flag.replace('_', '-')}", **{"required": "default" not in kw, **kw})
    run.option("--comment", metavar="FILE", default="", help="write the pull request's comment here")
    return run


PACKAGE = {"metavar": "NAME", "help": "the package"}
PLAN = {"metavar": "SHA256", "help": "the approved plan's SHA-256, which the check job printed"}
RELEASE = {"metavar": "ID", "help": "the release's id, the ask step's output"}
CUT = {"metavar": "FILE", "help": "the file the ask step wrote with --hand-off"}
READY = {"metavar": "FILE", "help": "what `pubrel ready --json` printed"}
WAVE = {"metavar": "ID", "help": "the wave's id, the plan job's output"}
WHOLE = {"metavar": "ID", "help": "the whole wave's id, the run's input"}
LIST = {"metavar": "SHA256", "help": "the list's SHA-256, the run's input"}

asking = (
    step("ask", "Ask the engine to cut the approved release, and wait.", "Ask the engine to cut this release?",
         package=PACKAGE, plan=PLAN, hand_off={"metavar": "FILE", "default": "", "help": "write a cut the engine hands this run "
                                                                                         "here, and stop"}),
    step("bundle", "Hand the engine the cut this run made.", "Hand the engine this cut?", package=PACKAGE, release=RELEASE, cut=CUT,
         ready=READY, bundle={"metavar": "FILE", "help": "the git bundle of the release commit"}),
    step("cut", "Cut the release the engine handed this run, on this runner.", "Cut this release?",
         package={"metavar": "NAME", "action": "append", "help": "a package to cut; repeat for several"}, plan=PLAN, release=RELEASE,
         cut=CUT, approval={"metavar": "URL", "help": "the approving run's address"},
         approved_sha={"metavar": "COMMIT", "help": "the approved commit"},
         ready={"metavar": "FILE", "help": "write what `pubrel ready --json` prints here"},
         bundle={"metavar": "FILE", "help": "write the git bundle of the release commit here"}),
)
waiting = (
    step("wave-plan", "Post the next wave to the engine (release-wave.yml).", "Post this wave?",
         wave={"metavar": "FILE", "help": "the wave `pubfleet waves next` wrote"}),
    step("wave-approve", "Post the approved wave's SHA-256 (release-wave.yml).", "Post this approval?", wave=WAVE,
         sha256={"metavar": "SHA256", "help": "the wave's SHA-256, the plan job's output"}),
    step("wave-take", "Take a release's cut, once, in a cut leg (release-wave.yml).", "Take this cut?",
         release={"metavar": "ID", "help": "the release's id, from the approve job's legs"},
         hand_off={"metavar": "FILE", "help": "write the cut here"}),
    step("wave-done", "Wait for the wave's tags and registries, and post them.", "Post what this wave released?", wave=WAVE),
    step("whole-list", "Show the list one approval releases (whole-wave.yml).", sha256=LIST, wave=WHOLE),
    step("whole-approve", "Post the approved list's SHA-256 (whole-wave.yml).", "Post this approval?", sha256=LIST, wave=WHOLE),
    step("tier-look", "Find what is left of the wave, for its next tier, and end the tier it waits on (release-tier.yml).",
         "Look at this wave, and tell the engine when it waits for nothing?", wave=WHOLE),
    step("tier-plan", "Open the wave's next tier (release-tier.yml).", "Open this tier?",
         tier={"metavar": "N", "type": int, "help": "its number, the look job's output"},
         found={"metavar": "FILE", "help": "the tier `pubfleet waves next --wave` wrote"}, wave=WHOLE),
)
step("label", "Read the merged pull request's release label.",
     pulls={"metavar": "FILE", "help": "GitHub's pull requests of the commit, as JSON"},
     sha={"metavar": "COMMIT", "default": "", "help": "the merge commit (default: $GITHUB_SHA)"},
     release_json={"metavar": "FILE", "default": "release.json", "help": "the packages (default: release.json)"})
step("plan", "Read what `pubrel ready --json` said.", ready=READY, package=PACKAGE,
     pubrel={"metavar": "TEXT", "default": "", "help": "the pubrel that printed it, as `pubrel --version` says"})
for one in (service_needs, *asking, *waiting):
    one.option("--engine", metavar="URL", default=ENGINE, help=f"the convergence engine's address (default: {ENGINE})")
for each, minutes in ((service_needs, 300.0), (asking[0], 60.0), *((one, 30.0) for one in waiting)):
    each.option("--minutes", type=float, metavar="N", default=minutes, help=f"how long the run waits (default: {minutes:.0f})")


# What `cache run` was given after --: the command's own words, which pubcli neither reads nor puts in
# the link that reports a bug.
_after: list[str] | None = None


def main(argv: list[str] | None = None) -> int:
    global _after  # noqa: PLW0603
    given, _after = sys.argv[1:] if argv is None else list(argv), None
    if given[:2] == ["cache", "run"] and "--" in given:
        cut = given.index("--")
        given, _after = given[:cut], given[cut + 1:]
    words = list(itertools.dropwhile(lambda word: word.startswith("-"), given))
    if re.fullmatch("audit (prepare|draft)", " ".join(words[:2])):
        print(f"pubrules: audit {words[1]} is now audit-{words[1]}, with the same options", file=sys.stderr)
        return 2
    return program.run(given)


if __name__ == "__main__":
    sys.exit(main())
