"""`pubrules`: keep a repository's shared testing files in step.

    pubrules init --kind=rust|utility|service|content [--bin=NAME]
    pubrules new --name=NAME --tag=PKG-XXXXXX-MM-YYYY [--owner=OWNER] [--description=TEXT]
    pubrules sync [--check]
    pubrules lock
    pubrules pages --start | --write | --check
    pubrules supply-chain [--check] CRATE...
    pubrules doc-coverage [--check] [CRATE...]
    pubrules required [--github-output]
    pubrules conform
    pubrules audit --check [PACKAGE VERSION] | --standard
    pubrules audit prepare --package NAME [--version V] [--out FILE] [--quick] [--force]
    pubrules audit prepare --package NAME --rescope [--version V]
    pubrules audit draft --package NAME [--report FILE] [--model ID]
    pubrules bump
    pubrules pins --pubrel V [--no-lock]
    pubrules actions
    pubrules crates [--report FILE]
    pubrules record [--category CATEGORY] TEXT
    pubrules nightly --pubrel V --body FILE [--result FILE]
    pubrules wave-pins --versions FILE --body FILE
    pubrules floors check [FILE] | apply FILE
    pubrules protect [--check] [--repos FILE | --require CHECK...] [REPO...]

The deploy walk and the k8s checks are pubdeploy's: ./pubdeploy, which
`pubrules sync` writes in a repository with a deploy block, runs them. What a
control plane runs across many repositories (the board, state files,
variables, freshness), and a repository's hosting (the Terraform modules,
terraform.yml, deploy-static, docker-build, dns check and site check), are
not pubrules': pubrules' README says where each went.

Deprecated, each now ./pubsec with the same arguments, and removed in the
next minor: secrets run, app-secrets, github-app create,
service-account-key create, signing-key backup. Each prints the line that
says so and exits 2.

Files are either *managed* -- owned by pubrules, rewritten by `sync`, and
compared by `sync --check`, so they cannot drift -- or *seeded*: written once
by `init` and the repository's own from then on. Extensions go in seeded
files (the Makefile includes `pubrules.mk`, or a Python package's `pubrules-python.mk`; requirements.txt includes
requirements-pubrules.txt), so nothing managed is ever edited by hand. One
file is neither: .gitignore is the repository's own, but `init` and `sync`
add `.env`, `.venv`, `coverage` and `.coverage` to it when they're missing (ignores.py), and `sync --check` fails
until they have.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from . import __version__
from .age import say as waits
from .locking import (  # noqa: F401
    INDEX_JSON,
    LOCK,
    REQUIREMENTS,
    _release,
    lock,
    pip,
    published_hashes,
    sha256_of,
)
from .repository import (  # noqa: F401
    CONFIG,
    EXECUTABLE,
    FALLBACK,
    FETCH,
    FLOOR_LINE,
    INCLUDES_PYTHON_MK,
    KINDS,
    MANAGED,
    MIRRORS,
    MOVED,
    OWN,
    PROVIDER,
    PUBDEPLOY,
    PUBSEC,
    PUBTEST_COMMENT,
    PUBTEST_PIN,
    PUBTEST_WHEEL,
    PYTHON_MK,
    RENAMED_KINDS,
    RUFF,
    RUFF_CONFIG,
    RUFF_HELD,
    RUFF_REQUIREMENT,
    WITH_SECRETS,
    bin_var,
    conform,
    floor_in,
    init,
    init_files,
    is_pubtest,
    is_python,
    lint_checks,
    lint_problems,
    lints,
    managed,
    mirrors,
    provider_requirements,
    providers,
    pubtest_floor,
    pubtest_pin,
    pubtest_requirement,
    python_checks,
    python_problems,
    read_config,
    render,
    required,
    sync,
    templates,
    unreported_checks,
    values,
    wheel_mirror,
)

# Commands that judge or write a repository by its pinned standard: run as
# any other pubrules, they would check it against rules it does not pin, or
# write files `sync --check` then rejects. Commands that move a repository
# to this pubrules (bump, pins, nightly), start one (init, new), or act on
# other repositories run as whichever pubrules is installed.
PINNED_COMMANDS = {"sync", "lock", "supply-chain", "doc-coverage", "required", "conform", "gherkin", "audit",
                   "record", "derived", "jobs", "pages"}


def wrong_pubrules(root: Path, command: str) -> str | None:
    """Why this pubrules must not run `command` here: the repository's lock pins
    another release. None when it pins this one or none, or with
    $PUBRULES_ANY_VERSION set."""
    if command not in PINNED_COMMANDS or os.environ.get("PUBRULES_ANY_VERSION"):
        return None
    from .freshness import pinned_package
    found = pinned_package(root)
    if found is None or found == ("pubrules", __version__):
        return None
    package, pin = found
    move = ("; `pubrules bump` moves the repository to this one"
            if package == "pubkit" or _release(__version__) > _release(pin) else "")
    return (f"this repository pins {package} {pin}, and this is pubrules {__version__}: run "
            f"`make venv` to install the pinned one, or `./pubrules {command} ...`, which runs it"
            f"{move} (PUBRULES_ANY_VERSION=1 runs this one anyway)")




def main(argv: list[str] | None = None) -> int:
    given = sys.argv[1:] if argv is None else argv
    if given[:1] == ["cache"]:
        # Its own parser: `run` passes everything after -- to the command.
        from .cache import main as cache
        return cache(given[1:])
    if given[:1] == ["service-needs"]:
        # Its own parser too: the service-needs workflow's step (service_needs.py).
        from .service_needs import main as service_needs  # noqa: PLC0415
        return service_needs(given[1:])
    if given[:1] == ["label-release"]:
        # Its own parser too: the steps of pubrules' release workflow (label_release.py).
        from .label_release import main as label_release  # noqa: PLC0415
        return label_release(given[1:])
    if given[:1] == ["tools"]:
        # Its own parser too: the release and CI tools, prebuilt where pinned (tools.py).
        from .tools import main as tools  # noqa: PLC0415
        return tools(given[1:])
    if given[:1] in (["secrets"], *([c] for c in MOVED)):
        # Moved to pubsec: say where, whatever the arguments.
        print(f"pubrules: this is now ./pubsec {' '.join(given[1:] if given[0] == 'secrets' else given)}; "
              "run pubrules sync to get the launcher", file=sys.stderr)
        return 2
    parser = argparse.ArgumentParser(prog="pubrules", description=__doc__.split("\n")[0])
    parser.add_argument("--version", action="version", version=f"pubrules {__version__}")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("cache", help="keep what a build fetched or made, by pubrules.json's cache rules "
                                      "(pubrules cache --help)")
    commands.add_parser("service-needs", help="in the service-needs workflow: ask the convergence engine to check "
                                              "a unit's needs, or fulfil them once a person approves, and wait for "
                                              "the end (pubrules service-needs --help)")
    commands.add_parser("label-release", help="in pubrules' release workflow: a merged pull request's release "
                                              "label, its plan, and the engine's cut once the squad approves it "
                                              "(pubrules label-release --help)")
    commands.add_parser("tools", help="install the release and CI tools, prebuilt where pubrules pins them "
                                      "(pubrules tools --help)")
    for moved in ("secrets", *MOVED):
        commands.add_parser(moved, help="deprecated: now ./pubsec, with the same arguments")
    p = commands.add_parser("init", help="write the shared files into this repository")
    p.add_argument("--kind", choices=KINDS, required=True)
    p.add_argument("--bin", help="the program under test, for <NAME>_BIN_DIR")
    p.add_argument("--project", help="service: the Bitwarden Secrets Manager project (name or id) with-secrets reads, "
                                     "written to pubrules.json's bitwarden block")
    p = commands.add_parser("new", help="start a new Rust package that meets the standard")
    p.add_argument("--name", required=True, help="the package's name, which is also its binary's")
    p.add_argument("--tag", required=True, help="its Section 9.1 tag, PKG-XXXXXX-MM-YYYY")
    p.add_argument("--owner", help="the GitHub owner of its repository; by default the owner "
                                   "of the origin remote")
    p.add_argument("--description", default="", help="one sentence on what it is for")
    p.add_argument("--no-key", action="store_true",
                   help="do not create the corpus workspace and release key (for tests)")
    p.add_argument("--no-lock", action="store_true",
                   help="do not lock the test requirements, which needs the network")
    p = commands.add_parser("sync", help="rewrite, or with --check verify, the managed files")
    p.add_argument("--check", action="store_true")
    p = commands.add_parser("lock", help="pin tests/requirements.txt with hashes, each new third-party version once "
                            "it is 3 days old")
    p.add_argument("--take", action="append", default=[], metavar="NAME",
                   help="take this package's newest version now, however new it is; may be given again")
    commands.add_parser("jobs", help="the workflows of this repository that a person can start, as JSON: "
                        "what a package or the jobs block declares")
    p = commands.add_parser("derived", help="the generated files: make them, check them, or list them")
    mode = p.add_mutually_exclusive_group(required=True)
    mode.add_argument("--write", action="store_true", help="make every generated file")
    mode.add_argument("--check", action="store_true",
                      help="make them, then fail where a committed one changed or a check failed")
    mode.add_argument("--list", action="store_true", help="print them, as JSON")
    mode.add_argument("--sums", action="store_true",
                      help="make the built files and print each one's SHA-256, on one line: the fact a release records")
    mode.add_argument("--recorded", action="store_true",
                      help="make the built files, then fail where one is not what CHANGELOG.md's release records")
    mode.add_argument("--wheel", metavar="FILE",
                      help="fail where a built file's copy in this wheel is not what CHANGELOG.md's release records")
    p.add_argument("--built", action="store_true", help="with --write: only the files builds make")
    p = commands.add_parser("pages", help="the generated sections of SECURITY.md and READMEs, which sync makes too")
    mode = p.add_mutually_exclusive_group(required=True)
    mode.add_argument("--start", action="store_true",
                      help="write a SECURITY.md where there is none, with every section that applies")
    mode.add_argument("--write", action="store_true", help="make the generated sections again")
    mode.add_argument("--check", action="store_true", help="fail where one is not what its sources give")
    p = commands.add_parser("supply-chain",
                            help="write, or with --check verify, each crate's SUPPLY-CHAIN.md")
    p.add_argument("--check", action="store_true")
    p.add_argument("crates", nargs="+", metavar="CRATE")
    p = commands.add_parser("doc-coverage",
                            help="write, or with --check verify, each library's TESTING.md")
    p.add_argument("--check", action="store_true")
    p.add_argument("crates", nargs="*", metavar="CRATE",
                   help="the crates; by default every published library here")
    p = commands.add_parser("audit",
                            help="prepare, draft or check a release's quality audit (RS-REL-01)")
    p.add_argument("step", nargs="?", choices=("prepare", "draft"),
                   help="prepare: write the report with every rule a machine can decide; "
                        "draft: have Claude draft the rules left for review")
    p.add_argument("--package", help="for prepare and draft: the package being released")
    p.add_argument("--version", dest="release_version",
                   help="for prepare: the version being released; by default `pubrel next --package NAME`")
    p.add_argument("--out", help="for prepare: write here, not audit/PACKAGE-VERSION.md")
    p.add_argument("--quick", action="store_true",
                   help="for prepare: skip the docs.rs, MSRV and publish builds and the make targets")
    p.add_argument("--force", action="store_true",
                   help="for prepare: write over an existing report")
    p.add_argument("--rescope", action="store_true",
                   help="for prepare: hash the tree again into the existing report, once a person "
                        "has checked its verdicts hold for what changed after it was made")
    p.add_argument("--report", help="for draft: the report to draft into; by default audit/PACKAGE-VERSION.md")
    p.add_argument("--model", help="for draft: the Claude model; by default $PUBRULES_AUDIT_MODEL, "
                                   "or claude-opus-5-5")
    group = p.add_mutually_exclusive_group()
    group.add_argument("--check", nargs="*", metavar="PACKAGE VERSION",
                       help="pass only if audit/PACKAGE-VERSION.md is current, blocks nothing and has "
                            "nothing left to review; without them, the release pubrel prepare is "
                            "cutting ($PUBREL_PACKAGE, $PUBREL_VERSION)"),
    group.add_argument("--standard", action="store_true",
                       help="print the sha256 of the standard this pubrules ships, for a report's header")
    p = commands.add_parser("pins", help="move every outdated pub* pin to its latest release")
    p.add_argument("--pubrel", default="", help="pubrel's latest release, for its workflow pins")
    p.add_argument("--no-lock", action="store_true", help="do not relock (it needs the network)")
    commands.add_parser("actions",
                        help="move each third-party GitHub Action pinned by commit to its latest release")
    commands.add_parser("images",
                        help="move the tools Dockerfiles pin and the images built elsewhere, by digest")
    p = commands.add_parser("crates",
                            help="update other crates, keeping only what cargo vet audits and cargo deny passes")
    p.add_argument("--report", type=Path, help="write what was updated and skipped, as JSON")
    p = commands.add_parser("record",
                            help="add a pubrel row for each package the last commit needs one for")
    p.add_argument("--category", default="internal",
                   help="the row's pubrel category (default internal; the security pass's is security)")
    p.add_argument("text", help="what changed")
    p = commands.add_parser("nightly",
                            help="commit the pins, the actions, then the audited crate updates, and write the PR body")
    p.add_argument("--pubrel", required=True)
    p.add_argument("--body", required=True, type=Path)
    p.add_argument("--result", type=Path, help="where to write what the run found, as JSON: the files no set of versions was found for")
    p = commands.add_parser("wave-pins",
                            help="commit the pins of what a release wave has just released, and nothing else")
    p.add_argument("--versions", required=True, type=Path, help='those versions, as JSON: {"owner/name": "1.2.3"}')
    p.add_argument("--body", required=True, type=Path, help="where to write the pull request's body")
    commands.add_parser("bump",
                        help="move this repository to this pubrules: managed files, lock, workflow pins")
    commands.add_parser("conform",
                        help="check the standard's required files and settings, and the exceptions")
    commands.add_parser("gherkin",
                        help="check that every test is a Gherkin scenario (TEST-01..03), and list the exceptions")
    p = commands.add_parser("protect",
                            help="put pubrules' ruleset on the default branch of each repository")
    p.add_argument("--check", action="store_true",
                   help="change nothing: print how each differs, and fail when one does")
    p.add_argument("--repos", dest="repos_file", type=Path, metavar="FILE",
                   help="the repos file: protect those it marks, each by its own pubrules.json")
    p.add_argument("--environments", action="store_true",
                   help="also bring its GitHub environments and release labels to what its "
                        "pubrules.json says; without this they are only reported")
    p.add_argument("--require", action="append", metavar="CHECK",
                   help="a check the named repositories require, instead of their own "
                        "pubrules.json; repeat it")
    p.add_argument("--release-app", type=int, metavar="ID",
                   help="with --require, the GitHub App whose token pushes release tags, which "
                        "alone may bypass the tag ruleset")
    p.add_argument("--no-tags", dest="tags", action="store_false",
                   help="leave out the release tag ruleset, for repositories that release no tags")
    p.add_argument("--no-queue", dest="queue", action="store_false",
                   help="merge from a branch up to date with main instead of through the merge "
                        "queue, for repositories GitHub offers no merge queue (a user's, or a "
                        "private one)")
    p.add_argument("repos", nargs="*", metavar="REPO",
                   help="OWNER/NAME, read from its own pubrules.json on GitHub; by default "
                        "those the repos file marks, or this repository from ./pubrules.json")
    p = commands.add_parser("floors", help="advisory floors: check the locks against a floors file, "
                                           "or raise every locked copy below one")
    p.add_argument("action", choices=("check", "apply"),
                   help="check: fail on a locked copy below a floor; apply: raise them, and copy the file "
                        "in as floors.json")
    p.add_argument("file", nargs="?", type=Path, metavar="FILE",
                   help="the floors file (check's default: floors.json)")
    p = commands.add_parser("decisions",
                            help="keep the decision log whole: check, timeline, require-new BASE, tests NNNN")
    p.add_argument("args", nargs=argparse.REMAINDER, help="check | timeline | require-new BASE | tests NNNN")
    p = commands.add_parser("required",
                            help="the make targets each rust-ci.yml job must run, from the standard")
    p.add_argument("--github-output", action="store_true",
                   help="also append them to $GITHUB_OUTPUT")
    p.add_argument("--event", default="",
                   help="the GitHub event: on a pull_request, fuzz and cross may be skipped")
    p.add_argument("--head-ref", default="",
                   help="the pull request's branch; a release/ branch runs everything")
    p.add_argument("--changed-files", metavar="FILE",
                   help="a file listing the paths the pull request changes, one per line")
    args = parser.parse_args(argv)
    root = Path.cwd()
    if (why := wrong_pubrules(root, args.command)) is not None:
        print(f"pubrules: {why}", file=sys.stderr)
        return 2
    if args.command == "decisions":
        from .decisions import main as decisions  # noqa: PLC0415
        return decisions(root, args.args)
    if args.command == "init":
        return init(root, args.kind, args.bin, args.project)
    if args.command == "new":
        from .new import run as new
        return new(root, args.name, args.tag, args.description, owner=args.owner,
                   key=not args.no_key, lock=not args.no_lock)
    if args.command == "sync":
        return sync(root, args.check)
    if args.command == "jobs":
        from .jobs import run as jobs  # noqa: PLC0415
        return jobs(root, read_config(root))
    if args.command == "derived":
        from . import derived  # noqa: PLC0415
        config = read_config(root)
        if bad := derived.problems(config.get(derived.BLOCK, {})):
            sys.exit(f"pubrules: pubrules.json: {'; '.join(bad)}")
        if args.list:
            print(derived.listed(root, config))
            return 0
        if args.built and not args.write:
            sys.exit("pubrules: derived --built goes with --write")
        if args.sums or args.recorded or args.wheel:
            from . import built_sums  # noqa: PLC0415
            return built_sums.run(root, config, wheel=args.wheel, compare=not args.sums)
        return derived.write(root, config, built_only=args.built) if args.write else derived.check(root, config)
    if args.command == "pages":
        from .pages import main as pages  # noqa: PLC0415
        return pages(root, read_config(root), args)
    if args.command == "supply-chain":
        from .supply_chain import run
        return run(root, args.crates, args.check)
    if args.command == "doc-coverage":
        from .doc_coverage import run as coverage
        return coverage(root, args.crates, args.check)
    if args.command == "required":
        return required(root, args.github_output, args.event, args.head_ref,
                        args.changed_files)
    if args.command == "conform":
        return conform(root)
    if args.command == "gherkin":
        from .gherkin import main as gherkin  # noqa: PLC0415
        return gherkin(root, read_config(root))
    if args.command == "pins":
        from .nightly import pins
        for line in pins(root, args.pubrel, lock=not args.no_lock):
            print(line)
        waits()
        return 0
    if args.command == "actions":
        from .nightly import actions
        for line in actions(root):
            print(line)
        waits()
        return 0
    if args.command == "images":
        from .images import run as images  # noqa: PLC0415
        for line in images(root):
            print(line)
        waits()
        return 0
    if args.command == "crates":
        from .nightly import crates
        done = crates(root, args.report)
        waits()
        return done
    if args.command == "record":
        from .nightly import record
        for package in record(root, args.text, args.category):
            print(f"recorded for {package}")
        return 0
    if args.command == "floors":
        from .floors import FILE as FLOORS  # noqa: PLC0415
        from .floors import check as check_floors
        from .floors import main_apply
        from .paths import confined  # noqa: PLC0415
        if args.action == "apply" and args.file is None:
            print("pubrules: floors apply takes the floors file", file=sys.stderr)
            return 2
        path = confined(args.file or root / FLOORS, "the floors file")
        return check_floors(root, path) if args.action == "check" else main_apply(root, path)
    if args.command == "nightly":
        from .nightly import nightly
        return nightly(root, args.pubrel, args.body, args.result)
    if args.command == "wave-pins":
        from .wave_pins import run as wave_pins  # noqa: PLC0415
        return wave_pins(root, args.versions, args.body)
    if args.command == "bump":
        from .repository import bump
        return bump(root)
    if args.command == "protect":
        from .paths import confined
        from .protect import run as protect
        if args.repos_file and args.require:
            sys.exit("pubrules protect: --repos takes the place of --require")
        repos_file = confined(args.repos_file, "the --repos file") if args.repos_file else None
        if args.release_app is not None and not args.require:
            sys.exit("pubrules protect: --release-app goes with --require; a repository's own "
                     "pubrules.json names its release_app")
        return protect(args.repos, args.check, args.require, tags=args.tags,
                       queue=args.queue, repos_file=repos_file, release_app=args.release_app,
                       write_environments=args.environments)
    if args.command == "audit" and args.step:
        if not args.package:
            sys.exit(f"pubrules: audit {args.step} needs --package NAME")
        if args.check is not None or args.standard:
            sys.exit(f"pubrules: audit {args.step} takes neither --check nor --standard")
        if args.step == "prepare" and args.rescope:
            from .audit_prepare import rescope
            return rescope(root, args.package, args.release_version, args.out)
        if args.step == "prepare":
            from .audit_prepare import prepare
            return prepare(root, args.package, args.release_version, args.out, args.quick, args.force)
        from .audit_draft import draft
        draft(root, args.package, args.report, args.model)
        return 0
    if args.command == "audit":
        if args.check is None and not args.standard:
            sys.exit("pubrules: audit takes prepare, draft, --check or --standard")
        from .audit import run as audit
        return audit(root, args.check if args.check is not None else [], args.standard)
    try:
        return lock(root, tuple(args.take))
    finally:
        waits()


if __name__ == "__main__":
    sys.exit(main())
