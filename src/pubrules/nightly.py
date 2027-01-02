"""The nightly update of a pub* repository, as two commits' worth of change.

`pubrules pins --pubrel V` moves every outdated pub* pin to its latest
release: this pubrules (managed files, lock, `rust-ci.yml`), pubrel's release
workflow and `pubrel-version` (ci.release.pubrel, written there where the
repository's release job named none), the pubsec or pubdeploy a launcher
fetches where deploy.providers lists none, with its sha256, each
tool `ci.tools` pins by tag, to the latest release of its git repository,
every other repository's reusable workflow a workflow pins at a release
(a control plane's reusable workflow, say), to that repository's
latest release, and one pinned to a branch's commit (`@<commit> # main`) once
that repository has a release, every Python package a requirements file or pyproject.toml
pins by another repository's release wheel (`name @ https://github.com/OWNER/
REPO/releases/download/vX.Y.Z/name-X.Y.Z-....whl`) to that repository's
latest release, every pub* package a requirements file pins by name
(`name==X`, pubtestrules' in tests/requirements.txt among them) to its newest
release on PyPI, or on the PyPI mirror, forward only, with each `uv pip compile` lock made from a moved file
compiled again, and the crates `nightly.pins.crates` names in
`Cargo.lock`, within their requirements: each with the publisher record
`cargo vet` fetches for its new version, or not at all where `cargo vet` does
not cover that version. When the integrations scan's pin moves,
integrations.json moves with it, by that release's own `integrations migrate`
(integrations_file.py).

`pubrules crates --report FILE` then tries each upgrade `cargo update` would
make to the other crates, one at a time on top of those it kept, and keeps
one only when `cargo vet` covers it with an audit, imported or by a trusted
publisher, without adding an exemption, and `cargo deny` passes with it.
Each update it drops is listed in the report with the audits cargo vet
recommends for it, as `cargo vet suggest` prints them.

`pubrules actions` moves each third-party GitHub Action the hand-written
workflows and composite actions pin by commit to its latest release, by
the commit of its tag, in place of Dependabot's version updates, whose pull
requests can add no pubrel row and get no SonarQube Cloud token.

`pubrules nightly` then updates the npm packages within their ranges and
re-locks the Python requirements, when the repository has them. A
repository turns each language's updates off with `update`, and the long
nightly fuzz run with `security.fuzz`, in its pubrules.json (see
`settings`); the pub* pins always come, and the advisory checks every CI
run makes have no switch.

Each prints what it changed, one line per change, for the commit message
and the pull request.
"""

from __future__ import annotations

import contextlib
import datetime as dt
import functools
import io
import json
import os
import re
import subprocess
import sys
import tomllib
from collections.abc import Iterator
from pathlib import Path

from . import __version__, age, releases
from .advisories import fixes, standing
from .again import again
from .floors import cargo_copies, settle
from .nightly_settings import (  # noqa: F401
    FUZZ,
    LANGUAGES,
    SECURITY,
    UPDATES,
    by_language,
    named_crates,
)
from .npm_age import FAILED, aged
from .paths import confined
from .refs import (
    ANY_OWNER,
    AT,
    BRANCH_PIN,
    PUBRULES_PIN,
    RELEASE_PIN,
    TF_SOURCE,
    VERSION,
    owner_of,
    pubrel_commit,
    ref,
    release_commit,
    repin,
    shipped,
    tagged,
)
from .releases import (  # noqa: F401
    _github,
    latest_release,
    latest_release_like,
    release_assets,
    NOT_OWN,
    WHEEL_PIN,
    release_wheel,
    wheel_files,
    wheel_sha256,
)
from .stopped import Settings, Usage

# A row's text, which must not start with '-' (pubrel has no `--`, so it
# would read that as an option) or a space.
ROW = re.compile(r"[^-\s].*", re.S)

# The categories `pubrel add` takes.
CATEGORIES = ("changed", "removed", "added", "fixed", "security", "internal")

# RELEASE_PIN (refs.py) is pubrel's release workflow, by commit or by tag.
PUBREL_VERSION = re.compile(r"(pubrel-version:\s*v)(?P<version>[0-9][^\s,}'\"]*)")
# Every pubrules reusable workflow a repository can call, not only rust-ci.
CI_PIN = re.compile(ANY_OWNER + r"(?P<path>pubrules/\.github/workflows/"
                    r"(?:rust|python|node|service|content)-ci\.yml@)" + AT + VERSION)
# Any other repository's reusable workflow (.github/workflows/<name>) or
# action (actions/<name>) at a release, the repository read from the line
# itself, so pubrules names none of them. pubrules' and pubrel's move with
# PUBRULES_PIN and RELEASE_PIN; a deploy.providers package's with its entry,
# which its sustenaut.bump hook moves.
OTHER_PIN = re.compile(ANY_OWNER + r"(?P<repo>[A-Za-z0-9_.-]+)"
                       r"(?P<path>/(?:\.github/workflows/[\w.-]+\.ya?ml|actions/[\w.-]+)@)"
                       + AT + VERSION)
RELEASE_TAG = re.compile(r"v[0-9]+\.[0-9]+\.[0-9]+")
# The command a `uv pip compile` lock was made with, in its header.
UV_COMPILE = re.compile(r"^#\s+(uv pip compile .*)$", re.M)
# A third-party action in a `uses:` line, pinned as Dependabot pins one: by
# the commit of a release's tag, with the version in a comment. OWNER/REPO,
# then any path inside it (actions/cache/restore), then `@COMMIT # vX.Y.Z`.
# A pin by tag, or to a branch (`# main`), or of a pre-release, is left.
ACTION_PIN = re.compile(r"(?P<lead>uses:[ \t]*['\"]?)" + ANY_OWNER + r"(?P<repo>[A-Za-z0-9_.-]+)"
                        r"(?P<path>(?:/[\w.-]+)*)@(?P<commit>[0-9a-f]{40})(?P<gap>[ \t]+#[ \t]*)"
                        r"v(?P<version>[0-9]+(?:\.[0-9]+)*)(?=[\s'\"]|$)", re.M)









def pin_crates(root: Path) -> tuple[str, ...]:
    """The crates `pins` moves here rather than `crates`."""
    path = root / "pubrules.json"
    config = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    named = named_crates(config)
    return named or ()


def settings(root: Path) -> dict[str, dict[str, bool]]:
    """The repository's `update` and `security.fuzz`, per language, from
    pubrules.json over the defaults. Anything else stops the nightly."""
    path = root / "pubrules.json"
    config = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    security = config.get("security", {})
    if not isinstance(security, dict):
        raise Settings("pubrules: pubrules.json's security must be an object, such as "
                       '{"fuzz": {"rust": true}}')
    unknown = sorted(set(security) - set(SECURITY))
    if unknown:
        raise Settings(f"pubrules: pubrules.json's security has no setting {', '.join(unknown)}; "
                       f"it takes {', '.join(SECURITY)} (the advisory checks always run)")
    fuzz = by_language("security.fuzz", security.get("fuzz", {}), FUZZ)
    from .security import dependabot_settings, sonar_settings  # noqa: PLC0415
    dependabot_settings(config)
    sonar_settings(config)
    named_crates(config)
    return {"update": by_language("update", config.get("update", {}), UPDATES), "fuzz": fuzz}


def locked(root: Path) -> dict[str, str]:
    """Crate name -> version, from Cargo.lock (the highest when several)."""
    lock = root / "Cargo.lock"
    if not lock.is_file():
        return {}
    out: dict[str, str] = {}
    for m in re.finditer(r'\[\[package\]\]\nname = "([^"]+)"\nversion = "([^"]+)"',
                         lock.read_text(encoding="utf-8")):
        out[m.group(1)] = m.group(2)
    return out


def cargo(root: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["cargo", *args], cwd=root, capture_output=True, text=True, check=False)


def refresh_reports(root: Path) -> None:
    """Regenerate the SUPPLY-CHAIN.md of each crate that has one, published
    or not: it names the versions in Cargo.lock, so an update otherwise
    leaves it stale."""
    from .conform import workspace  # noqa: PLC0415
    from .supply_chain import run as supply_chain  # noqa: PLC0415

    names = [p["name"] for p in workspace(root)
             if (Path(p["manifest_path"]).parent / "SUPPLY-CHAIN.md").is_file()]
    if names:
        supply_chain(root, names, check=False)


def record(root: Path, text: str, category: str = "internal") -> list[str]:
    """Record `text` for every package `pubrel check` says needs a row for the
    committed change, and return the packages."""
    if category not in CATEGORIES:
        raise Usage(f"pubrules: pubrel has no category {category!r}; use one of "
                    f"{', '.join(CATEGORIES)}")
    row = ROW.fullmatch(text)
    if not row:
        raise Usage(f"pubrules: the row's text {text!r} is empty or starts with a space or "
                    "'-', which pubrel would take for an option")
    text = row.group(0)
    out = subprocess.run(["pubrel", "check", "origin/main"], cwd=root, capture_output=True,
                         text=True, check=False)
    hints = re.findall(r"run `pubrel add( --package ([A-Za-z0-9_][A-Za-z0-9_-]*))? CATEGORY",
                       out.stdout + out.stderr)
    added = []
    for flag, package in hints:
        argv = ["pubrel", "add", *(["--package", package] if flag else []), category, text]
        subprocess.run(argv, cwd=root, check=True, capture_output=True)
        added.append(package or "(the package)")
    return added


def released_by_config(root: Path, pubrel: str, changes: list[str]) -> bool:
    """Move the pubrel the repository's release job calls to `pubrel`; True
    when it moved. It is ci.release.pubrel, or, where that names none, the
    one the workflows sync wrote pin, which is then written there."""
    path = root / "pubrules.json"
    if not path.exists():
        return False
    config = json.loads(path.read_text(encoding="utf-8"))
    ci = config.get("ci")
    release = ci.get("release") if isinstance(ci, dict) else None
    if isinstance(release, dict) and "pubrel" in release:
        current = release["pubrel"]
    elif release is False or (isinstance(release, dict) and "uses" in release) or not isinstance(ci, dict):
        return False
    else:
        current = written_pubrel(root)
    if current in (None, pubrel):
        return False
    changes.append(f"pubrules.json: ci.release.pubrel {current} -> {pubrel}")
    ci["release"] = {**(release if isinstance(release, dict) else {}), "pubrel": pubrel}
    path.write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")
    return True


def written_pubrel(root: Path) -> str | None:
    """The pubrel the workflows sync wrote call, or None."""
    from .ci import is_generated  # noqa: PLC0415
    for path in sorted((root / ".github" / "workflows").glob("*.y*ml")):
        text = path.read_text(encoding="utf-8")
        if is_generated(text) and (m := RELEASE_PIN.search(text)):
            return m["version"]
    return None






def tools_by_config(root: Path, changes: list[str]) -> bool:
    """Move each tool pubrules.json's ci.tools pins by tag to the latest release
    of its git repository whose tag has the same prefix, as a repository may
    release several packages; True when one moved. One whose latest release
    cannot be read stays as it is, with a warning."""
    from .ci import GITHUB_REPO, TOOL_TAG, tools  # noqa: PLC0415

    path = root / "pubrules.json"
    if not path.is_file():
        return False
    config = json.loads(path.read_text(encoding="utf-8"))
    listed = tools(config["ci"]) if isinstance(config.get("ci"), dict) else []
    moved = False
    for tool in listed:
        m = GITHUB_REPO.fullmatch(tool["git"])
        latest = latest_release_like(m["repo"], tool["tag"]) if m else None
        if not latest and releases.ONLY is not None:
            continue
        if not latest or not TOOL_TAG.fullmatch(latest):
            print(f"pubrules: warning: no latest release of {tool['git']} to read, "
                  f"so {tool['crate']} stays at {tool['tag']}", file=sys.stderr)
        elif latest != tool["tag"]:
            changes.append(f"pubrules.json: ci.tools {tool['crate']} {tool['tag']} -> {latest}")
            tool["tag"] = latest
            moved = True
    if moved:
        config["ci"]["tools"] = listed
        path.write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")
    return moved






def distribution(file: str) -> str:
    """The distribution a wheel's file name names, as the file spells it."""
    return file.split("-", 1)[0]


def same_name(a: str, b: str) -> bool:
    """Whether two distribution names are one (PEP 503: case, `-`, `_` and `.` alike)."""
    return re.sub(r"[-_.]+", "-", a).lower() == re.sub(r"[-_.]+", "-", b).lower()


@functools.cache
def latest_tag(slug: str) -> str | None:
    """`slug`'s latest release tag, when it is vX.Y.Z; None, with a warning, when not."""
    tag = latest_release(slug)
    if tag and RELEASE_TAG.fullmatch(tag):
        return tag
    if releases.ONLY is None:
        print(f"pubrules: warning: no latest release of {slug} to read, so its workflows and actions "
              "stay where they are pinned", file=sys.stderr)
    return None


def provided(root: Path) -> set[str]:
    """The repositories deploy.providers takes wheels from, by name in lower case."""
    from .providers import WHEEL  # noqa: PLC0415
    path = root / "pubrules.json"
    config = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    deploy = config.get("deploy") if isinstance(config, dict) else None
    given = deploy.get("providers") if isinstance(deploy, dict) else None
    return {m["repo"].split("/", 1)[1].lower() for p in given or [] if isinstance(p, dict)
            and isinstance(p.get("wheel"), str) and (m := WHEEL.fullmatch(p["wheel"]))}


def others_by_release(text: str, name: str, skip: set[str], changes: list[str]) -> str:
    """`text` with each other repository's workflow pin (OTHER_PIN) moved to that
    repository's latest release, by the commit of its tag, or by the tag where the
    convergence engine takes tokens only so (ci.OTHERS_BY_TAG); the moves said in
    `changes`. One whose latest release cannot be read stays, and so
    does a pin by commit when the commit of the new tag cannot be."""
    from .ci import OTHERS_BY_TAG  # noqa: PLC0415

    def move(m: re.Match[str]) -> str:
        if m["repo"].lower() in skip:
            return m.group(0)
        slug = f"{m['owner']}/{m['repo']}"
        by_tag = m["path"].strip("/@") in OTHERS_BY_TAG
        latest, commit = releases.stated_latest(slug)
        if latest is None:
            latest = latest_tag(slug)
            if latest is None:
                return m.group(0)
            commit = None if by_tag else tagged(
                f"{os.environ.get('PUBRULES_GIT_BASE', 'https://github.com')}/{slug}", latest)
        if by_tag:
            commit = None
        elif commit is None and m["commit"]:  # a pin by commit never becomes one by tag
            print(f"pubrules: warning: {name}: {slug} stays at {m['version']}, pinned by commit", file=sys.stderr)
            return m.group(0)
        version = latest[1:]
        if version == m["version"] and (commit is None or commit == m["commit"]):
            return m.group(0)
        changes.append(f"{name}: {slug} {m['version']} -> {version}" if version != m["version"]
                       else f"{name}: {slug} {version} pinned to {commit}")
        return f"{slug}{m['path']}{ref(version, commit)}"
    return OTHER_PIN.sub(move, text)


def branches_by_release(text: str, name: str, skip: set[str], changes: list[str]) -> str:
    """`text` with each other repository's workflow or action pinned to a branch
    (BRANCH_PIN) moved to that repository's latest release, by the commit of its
    tag, once it has one; the moves said in `changes`. A repository that has no
    release yet keeps its branch pin, without a warning: that is what it is
    told to do until it releases."""
    def move(m: re.Match[str]) -> str:
        if m["repo"].lower() in skip:
            return m.group(0)
        slug = f"{m['owner']}/{m['repo']}"
        latest = latest_release(slug)
        if not latest or not RELEASE_TAG.fullmatch(latest):
            return m.group(0)
        commit = tagged(f"{os.environ.get('PUBRULES_GIT_BASE', 'https://github.com')}/{slug}", latest)
        changes.append(f"{name}: {slug} {m['branch']} -> {latest[1:]}")
        return f"{slug}{m['path']}{ref(latest[1:], commit)}"
    return BRANCH_PIN.sub(move, text)


def wheels_by_release(root: Path, skip: set[str], changes: list[str]) -> list[Path]:
    """Each release wheel pin (WHEEL_PIN) of another repository moved to that
    repository's latest release, when that release is newer: the tag, the
    file's version and its #sha256= all. A pin that stays and has no
    #sha256= gets its wheel's. The moves said in `changes`; the files moved
    returned. One whose latest release cannot be read, or is not newer,
    stays, and so does one whose new wheel's sha256 cannot be had."""
    moved_files = []

    def say(line: str) -> None:
        if line not in changes:
            changes.append(line)

    def pinned_by_sha256(m: re.Match[str], rel: str) -> str:
        """The pin as it stands, with its wheel's sha256 added where it has none."""
        if m["sha256"] or releases.ONLY is not None:
            return m.group(0)
        slug = f"{m['owner']}/{m['repo']}"
        digest = wheel_sha256(slug, m["version"], m["file"])
        if digest is None:
            print(f"pubrules: warning: no sha256 to be had of {m['file']}, so its pin in {rel} has none",
                  file=sys.stderr)
            return m.group(0)
        say(f"{rel}: {slug} {m['version']} pinned by sha256")
        return f"{m.group(0)}#sha256={digest}"

    def move(m: re.Match[str], rel: str) -> str:
        if m["repo"].lower() in skip:
            return m.group(0)
        slug = f"{m['owner']}/{m['repo']}"
        latest = latest_tag(slug) if m["version"] in m["file"] else None
        if latest is None or release_key(latest[1:]) <= release_key(m["version"]):
            return pinned_by_sha256(m, rel)
        version = latest[1:]
        # The new release's wheel, by the name it carries: a distribution
        # renamed since (pubtest's, as pubtestrules) takes the requirement's
        # name with it. A release that says nothing keeps the old file's name.
        file = release_wheel(slug, version) or m["file"].replace(m["version"], version, 1)
        digest = wheel_sha256(slug, version, file)
        if digest is None and releases.ONLY is not None:
            raise LookupError(f"no sha256 to be had of {file}, which {rel} would pin")
        if digest is None:
            print(f"pubrules: warning: no sha256 to be had of {file}, so {rel} stays at {slug} {m['version']}",
                  file=sys.stderr)
            return m.group(0)
        say(f"{rel}: {slug} {m['version']} -> {version}")
        lead = m["lead"]
        old, new = distribution(m["file"]), distribution(file)
        if not same_name(old, new) and same_name(m["name"], old):
            lead = new + lead[len(m["name"]):]
        return f"{lead}https://github.com/{slug}/releases/download/v{version}/{file}#sha256={digest}"

    for path in wheel_files(root):
        text = path.read_text(encoding="utf-8")
        rel = path.relative_to(root).as_posix()
        # A commented-out pin is left as it is.
        new = "".join(line if line.lstrip().startswith("#")
                      else WHEEL_PIN.sub(lambda m, rel=rel: move(m, rel), line)
                      for line in text.splitlines(keepends=True))
        if new != text:
            path.write_text(new, encoding="utf-8")
            moved_files.append(path)
    return moved_files


# A script that runs one release of a tool: a line that says which, and the release's
# address with that version in it. pg-backup's, copied to backups/, is one.
SCRIPT_VERSION = re.compile(r"^version=(?P<quote>[\"']?)(?P<version>[0-9]+\.[0-9]+\.[0-9]+)(?P=quote)[ \t]*$", re.M)
SCRIPT_RELEASE = re.compile(r"https://github\.com/(?P<slug>[A-Za-z0-9-]+/[A-Za-z0-9_.-]+)/releases/download/"
                            r"v(?:\$version|\$\{version\})/")
SCRIPT_SIZE = 64 * 1024


def scripts_by_release(root: Path, skip: set[str], changes: list[str]) -> list[Path]:
    """Each tracked script that runs the release its one `version=X.Y.Z` line names, taken
    from one repository's releases, moved to that repository's latest when that is newer.
    One that checks a sha256 stays: the version alone would break it. The moves said in
    `changes`; the files moved returned."""
    moved = []
    tracked = subprocess.run(["git", "ls-files", "-z"], cwd=root, capture_output=True, text=True, check=False).stdout
    for name in tracked.split("\0"):
        path = root / name
        if not name or path.is_symlink() or not path.is_file() or path.stat().st_size > SCRIPT_SIZE \
                or any(part in releases.NOT_OWN for part in Path(name).parts[:-1]):
            continue
        try:
            text = path.read_bytes().decode()
        except UnicodeDecodeError:
            continue
        slugs = set(SCRIPT_RELEASE.findall(text))
        pins = list(SCRIPT_VERSION.finditer(text))
        if not text.startswith("#!") or len(slugs) != 1 or len(pins) != 1 or "sha256" in text.lower():
            continue
        slug, pin = slugs.pop(), pins[0]
        if slug.split("/", 1)[1].lower() in skip:
            continue
        latest = latest_tag(slug)
        if latest is None or release_key(latest[1:]) <= release_key(pin["version"]):
            continue
        path.write_bytes((text[:pin.start("version")] + latest[1:] + text[pin.end("version"):]).encode())
        changes.append(f"{name}: {slug} {pin['version']} -> {latest[1:]}")
        moved.append(path)
    return moved


# The pub* packages PyPI has, which a requirements file pins by name
# (`name==X`): the nightly moves each to its newest release there.
# (age.OWN has all of ours; pubbase, pubdep and pubcli are left out here, since the
# packages that need them cap their version, and a pin moved alone would not lock.)
PUBLISHED = ("pubrules", "pubdeploy", "pubsec", "pubfleet", "pubhost", "pubtestrules", "pubdocrules", "pubint")
NAME_PIN = re.compile(r"^(?P<name>" + "|".join(PUBLISHED) + r")==(?P<version>[0-9]+\.[0-9]+\.[0-9]+)"
                      r"(?=[ \t]*(?:#|;|\\|$))", re.M)


def name_pins() -> re.Pattern[str]:
    """NAME_PIN; within `only`, the pins of what that names, with extras too (`name[extra]==X`)."""
    if releases.ONLY is None:
        return NAME_PIN
    return re.compile(r"^(?P<name>(?:" + ("|".join(re.escape(n).replace(r"\-", "[-_.]+") for n in releases.ONLY_NAMES) or r"(?!)")
                      + r")(?:\[[^\]\n]*\])?)==(?P<version>[0-9]+\.[0-9]+\.[0-9]+)(?=[ \t]*(?:#|;|\\|$))", re.M | re.I)


def read_url(url: str) -> str:
    """The body of an https GET of `url`."""
    import urllib.request  # noqa: PLC0415

    def body() -> str:
        with urllib.request.urlopen(url, timeout=30) as response:  # noqa: S310 (https bases only)
            return response.read().decode("utf-8")

    return again(body)


@functools.cache
def pypi_latest(name: str, mirror: str = "") -> str | None:
    """The newest X.Y.Z release of `name` on PyPI with a file not yanked, from
    its JSON API, or, when PyPI cannot be read, from the simple index of the PyPI
    mirror (mirror.pypi) where one is set; None, with a warning, when neither says.
    PyPI comes first because a mirror may hold only what locks already pin, and so
    never a release no lock has moved to yet."""
    if releases.ONLY is not None:
        return releases.ONLY_NAMES.get(re.sub(r"[-_.]+", "-", name.split("[", 1)[0]).lower())
    from .locking import INDEX_JSON  # noqa: PLC0415
    index = os.environ.get("PUBRULES_INDEX_JSON", INDEX_JSON).rstrip("/")
    found: list[str] = []
    try:
        listed = json.loads(read_url(f"{index}/{name}/json")).get("releases", {})
        found = [v for v, files in listed.items()
                 if RELEASE_TAG.fullmatch(f"v{v}") and any(not f.get("yanked") for f in files)]
    except (OSError, ValueError):
        if mirror:
            try:
                found = re.findall(rf"{name}-([0-9]+\.[0-9]+\.[0-9]+)-py3-none-any\.whl",
                                   read_url(f"{mirror}/simple/{name}/"))
            except (OSError, ValueError):
                found = []
    if not found:
        print(f"pubrules: warning: no release of {name} on {index}{f' or {mirror}' if mirror else ''} to read, "
              "so its pins stay", file=sys.stderr)
        return None
    return max(found, key=release_key)


@contextlib.contextmanager
def only(versions: dict[str, str]) -> Iterator[dict[str, str]]:
    """Within it, each repository of `versions` has that version as its latest release, and no other
    has any, which is not warned of (wave_pins.py). Gives the versions by package name; LookupError
    where GitHub does not say what a release carries, since a guess could leave its pins behind."""
    names = {}
    for slug, version in versions.items():
        name = releases.wheel_name(slug, version)
        if name is None:
            raise LookupError(f"GitHub does not say what release v{version} of {slug} carries")
        names[name] = version
    latest_tag.cache_clear()
    pypi_latest.cache_clear()
    releases.ONLY, releases.ONLY_NAMES = {slug.lower(): version for slug, version in versions.items()}, names
    try:
        yield names
    finally:
        releases.ONLY, releases.ONLY_NAMES = None, {}
        latest_tag.cache_clear()
        pypi_latest.cache_clear()


def names_by_release(root: Path, changes: list[str]) -> list[Path]:
    """Each pub* package a requirements file pins by name (NAME_PIN) moved to
    its newest release on PyPI, when that is newer; pubrules itself to this
    release, the one sync writes in tests/requirements-pubrules.txt, so that
    one lock can hold both. The moves said in `changes`; the files moved returned. One whose newest release cannot be
    read, or is not newer, stays."""
    path = root / "pubrules.json"
    config = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    mirror = (config.get("mirror") or {}).get("pypi", "") if isinstance(config, dict) else ""
    moved_files = []

    def move(m: re.Match[str], rel: str) -> str:
        latest = (__version__ if m["name"] == "pubrules" and releases.ONLY is None
                  else pypi_latest(m["name"], mirror if isinstance(mirror, str) else ""))
        if latest is None or release_key(latest) <= release_key(m["version"]):
            return m.group(0)
        changes.append(f"{rel}: {m['name']} {m['version']} -> {latest}")
        return f"{m['name']}=={latest}"

    for path in wheel_files(root):
        if path.name == "pyproject.toml":
            continue
        text = path.read_text(encoding="utf-8")
        rel = path.relative_to(root).as_posix()
        new = name_pins().sub(lambda m, rel=rel: move(m, rel), text)
        if new != text:
            path.write_text(new, encoding="utf-8")
            moved_files.append(path)
    return moved_files


def launchers_by_release(root: Path, changes: list[str]) -> bool:
    """The pubsec or pubdeploy a managed launcher fetches where deploy.providers
    lists none (a service without a deploy block runs ./pubsec), moved to its
    latest release, the wheel's sha256 with it; sync then writes the launcher
    from that pin. True when one moved. One whose latest release cannot be
    read, or is not newer, stays."""
    from .providers import (  # noqa: PLC0415
        PUBDEPLOY,
        PUBSEC,
        WHEEL,
        in_launcher,
        listed,
    )
    path = root / "pubrules.json"
    config = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    moved = False
    for name in (PUBSEC, PUBDEPLOY):
        pin = in_launcher(root, name)
        m = WHEEL.fullmatch(pin["wheel"]) if pin and listed(config, name) is None else None
        if m is None:
            continue
        latest = latest_tag(m["repo"])
        if latest is None or release_key(latest[1:]) <= release_key(m["version"]):
            continue
        from .locking import sha256_of  # noqa: PLC0415
        version = latest[1:]
        wheel = pin["wheel"].replace(f"/v{m['version']}/", f"/{latest}/").replace(
            f"-{m['version']}-", f"-{version}-")
        launcher = root / name
        launcher.write_text(launcher.read_text(encoding="utf-8").replace(
            f"fetch {pin['wheel']} {pin['sha256']} ", f"fetch {wheel} {sha256_of(wheel)} "), encoding="utf-8")
        changes.append(f"{name}: {m['repo']} {m['version']} -> {version}")
        moved = True
    return moved


# The files no set of versions was found for, as this run of the nightly found them.
NO_VERSIONS: set[str] = set()
# What npm could not update for a reason other than a version that waits, with
# what npm said: the body lists it.
NPM_FAILED: list[str] = []
# What uv says of one, and its hint where the index refused a page instead.
UV_NO_SET = "No solution found when resolving dependencies"
UV_REFUSED = re.compile(r"An index \([^)]*\) returned a \d")


def relocked(root: Path) -> None:
    """tests/requirements.lock locked again, when the repository has one to
    lock. One pip cannot resolve is said, and left for the pull request's CI
    to show, as a lock `recompile` cannot compile is: the pins still come."""
    from .locking import REQUIREMENTS, NoVersions  # noqa: PLC0415
    from .locking import lock as lock_requirements
    if not (root / REQUIREMENTS).is_file():
        return
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            lock_requirements(root, keep=None if releases.ONLY is None else releases.ONLY_NAMES)
    except subprocess.CalledProcessError as e:
        if isinstance(e, NoVersions):
            NO_VERSIONS.add(REQUIREMENTS.as_posix())
        if releases.ONLY is not None:  # half moved is of no use to a wave (wave_pins.py)
            raise
        # pip has said why, above.
        print(f"pubrules: warning: {REQUIREMENTS.as_posix()} could not be locked again, so "
              "tests/requirements.lock stays as it was", file=sys.stderr)


def compiled(root: Path, lock: Path, argv: list[str]) -> subprocess.CompletedProcess:
    """A `uv pip compile` run again. Where it takes a version that waits (age.py),
    the lock is put back and uv asked once more for what was published before the
    wait began, but for our own packages, those it had and a floor's fix. Wheels
    only, as `pubrules lock` (locking.resolved)."""
    from .locking import locked_versions  # noqa: PLC0415
    saved, had, floors = lock.read_bytes(), locked_versions(lock), standing(root)

    def run(more: list[str]) -> tuple[subprocess.CompletedProcess, list[tuple[str, str]]]:
        # The lock's header names the command, which stays the one a person runs.
        done = subprocess.run([*argv, "--only-binary", ":all:", *more], cwd=lock.parent, capture_output=True, text=True, check=False,
                              env={**os.environ, "UV_CUSTOM_COMPILE_COMMAND": " ".join(argv)})
        return done, [] if done.returncode else [
            (n, v) for n, found in locked_versions(lock).items() for v in found
            if age.waits("pypi", n, v, had.get(n, set()), fixes(floors, "pypi", n, had.get(n, set())))]

    done, early = run([])
    if not early:
        return done
    for name, version in early:
        age.note("pypi", name, version)
    lock.write_bytes(saved)
    free = {n: age.now() for n in age.OWN["pypi"]}
    for name, versions in had.items():
        of = age.releases("pypi", name) if name not in free else {}
        kept = [t for v in versions | fixes(floors, "pypi", name, versions)
                if (t := of.get(v)) and age.old_enough(t, age.FIX_WAIT if v not in versions else dt.timedelta())]
        if kept and not age.old_enough(max(kept)):
            free[name] = max(kept) + dt.timedelta(seconds=1)
    more = ["--exclude-newer", f"{age.now() - age.WAIT:%Y-%m-%dT%H:%M:%SZ}"]
    for name, until in sorted(free.items()):
        more += ["--exclude-newer-package", f"{name}={until:%Y-%m-%dT%H:%M:%SZ}"]
    done, early = run(more)
    if early:
        done = subprocess.CompletedProcess(argv, 1, "", "uv took " + ", ".join(" ".join(e) for e in early)
                                           + ", which waits")
    return done


def recompile(root: Path, moved: list[Path], changes: list[str]) -> None:
    """Each `uv pip compile` lock (its header names the command) whose input
    moved, compiled again with that command, so its hashes are the new wheels'.
    One that fails is said, and left for the pull request's CI to show."""
    import shlex  # noqa: PLC0415
    names = {p.relative_to(root).as_posix() for p in moved}
    for lock in sorted(root.rglob("*.lock")):
        if any(part.startswith(".") or part in NOT_OWN for part in lock.relative_to(root).parts[:-1]):
            continue
        try:
            found = UV_COMPILE.search(lock.read_text(encoding="utf-8")[:2000])
        except (OSError, UnicodeDecodeError):
            continue
        if not found:
            continue
        argv = shlex.split(found.group(1))
        here = lock.parent.relative_to(root)
        if not any((here / a).as_posix() in names for a in argv if a.endswith((".in", ".txt", ".toml"))):
            continue
        rel = lock.relative_to(root).as_posix()
        saved = lock.read_bytes()
        try:
            done = compiled(root, lock, argv)
        except FileNotFoundError:
            if releases.ONLY is not None:
                raise LookupError(f"{rel} can't be compiled again: no {argv[0]} installed") from None
            print(f"pubrules: warning: {rel} could not be compiled again: no {argv[0]} installed",
                  file=sys.stderr)
            continue
        if done.returncode != 0 and releases.ONLY is not None:
            raise subprocess.CalledProcessError(done.returncode, argv, done.stdout, done.stderr)
        if done.returncode != 0:
            if UV_NO_SET in done.stderr and not UV_REFUSED.search(" ".join(done.stderr.split())):
                NO_VERSIONS.add(rel)
            print(f"pubrules: warning: {rel} could not be compiled again: "
                  f"{(done.stderr.strip().splitlines() or ['uv failed'])[-1]}", file=sys.stderr)
            lock.write_bytes(saved)
            continue
        changes.append(f"{rel}: compiled again")


def modules_by_release(root: Path, skip: set[str], changes: list[str]) -> None:
    """Each other repository's Terraform module source (TF_SOURCE) in the
    repository's .tf files, moved to that repository's latest release by the
    commit of its tag, with the version in a comment after the closing
    quote; the moves said in `changes`. A source pinned by commit with no
    version comment, or whose latest release cannot be read, stays."""
    from .refs import tf_files  # noqa: PLC0415

    def move(m: re.Match[str], name: str) -> str:
        current = m["tag"] or m["version"]
        if m["repo"].lower() in skip or current is None:
            return m.group(0)
        slug = f"{m['owner']}/{m['repo']}"
        latest = latest_tag(slug)
        if latest is None:
            return m.group(0)
        version = latest[1:]
        commit = tagged(f"{os.environ.get('PUBRULES_GIT_BASE', 'https://github.com')}/{slug}", latest)
        if version == current and (commit is None or commit == m["commit"]):
            return m.group(0)
        changes.append(f"{name}: {slug} {current} -> {version}" if version != current
                       else f"{name}: {slug} {version} pinned to {commit}")
        at = f'{commit}" # v{version}' if commit else f'v{version}"'
        return f'{m["lead"]}"github.com/{slug}//{m["path"]}?ref={at}'

    for path in tf_files(root):
        text = path.read_text(encoding="utf-8")
        rel = path.relative_to(root).as_posix()
        new = TF_SOURCE.sub(lambda m, rel=rel: move(m, rel), text)
        if new != text:
            path.write_text(new, encoding="utf-8")


def action_files(root: Path) -> list[Path]:
    """The repository's hand-written workflows and its own composite actions
    (action.yml anywhere outside dot-directories other than .github, and
    outside node_modules and target)."""
    workflows = sorted((root / ".github" / "workflows").glob("*.y*ml"))
    own = sorted(p for p in root.rglob("action.y*ml")
                 if not any((part.startswith(".") and part != ".github") or part in NOT_OWN
                            for part in p.relative_to(root).parts[:-1]))
    return workflows + [p for p in own if p not in workflows]


def release_key(version: str) -> tuple[int, ...]:
    return tuple(int(n) for n in version.split("."))


@functools.cache
def tag_commit(slug: str, tag: str) -> str | None:
    """The commit `slug`'s tag names, or None. `tagged` would warn that it
    pins by tag; `actions` never does, and says so itself."""
    with contextlib.redirect_stderr(io.StringIO()):
        return tagged(f"{os.environ.get('PUBRULES_GIT_BASE', 'https://github.com')}/{slug}", tag)


def actions(root: Path) -> list[str]:
    """Each third-party action (ACTION_PIN) in the repository's hand-written
    workflows and composite actions moved to its repository's latest
    release, by the commit of its tag, with the version in a comment: what
    Dependabot's version updates did, but on the nightly's branch, with a
    pubrel row and the nightly's token. One line per file and repository
    moved. pubrules' and pubrel's pins, and a deploy.providers package's,
    move with `pins`, as does any OWNER/REPO/actions/NAME or reusable
    workflow (OTHER_PIN). An action only moves forward, and one whose
    latest release or tag's commit cannot be read stays, with a warning.
    Workflows `pubrules sync` writes move with pubrules."""
    from .ci import is_generated  # noqa: PLC0415

    skip = {"pubrules", "pubrel"} | provided(root)
    changes: list[str] = []
    for path in action_files(root):
        text = path.read_text(encoding="utf-8")
        if is_generated(text):
            continue
        rel = path.relative_to(root).as_posix()

        def move(m: re.Match[str], rel: str = rel) -> str:
            if m["repo"].lower() in skip or m["path"].startswith(("/actions/", "/.github/workflows/")):
                return m.group(0)
            slug = f"{m['owner']}/{m['repo']}"
            latest = latest_tag(slug)
            if latest is None or release_key(latest[1:]) <= release_key(m["version"]):
                return m.group(0)
            commit = tag_commit(slug, latest)
            if commit is None:
                print(f"pubrules: warning: could not read the commit of {slug}'s {latest}, so "
                      f"{rel} stays at {m['version']}", file=sys.stderr)
                return m.group(0)
            line = f"{rel}: {slug} {m['version']} -> {latest[1:]}"
            if line not in changes:
                changes.append(line)
            return f"{m['lead']}{slug}{m['path']}@{commit}{m['gap']}{latest}"

        new = ACTION_PIN.sub(move, text)
        if new != text:
            path.write_text(new, encoding="utf-8")
    return changes


def move_pinned(root: Path, crate: str) -> dict | None:
    """Update a crate `nightly.pins.crates` names, with what `cargo vet` records
    for its new version: a crate trusted by its publisher passes `cargo vet
    --locked` only once supply-chain/imports.lock says who published it. Where
    `cargo vet` misses an audit for what moved, everything goes back, and the
    move is returned as `crates` reports one it skips."""
    saved, old = snapshot(root), locked(root)
    had = set(cargo_copies(root))
    only = releases.ONLY_NAMES.get(crate)
    cargo(root, "update", "--quiet", "-p", crate, *(["--precise", only] if only else []))
    stuck = settle(root, had, pin_crates(root), cargo)
    new = locked(root)
    if stuck:
        restore(saved)
        return {"crate": crate, "from": old[crate], "to": new[crate],
                "why": f"held: it needs {stuck[0]}, which waits until it is {age.DAYS} days old"}
    if new == old or not (root / "supply-chain").is_dir():
        return None
    vet = cargo(root, "vet")
    if not vet.returncode:
        return None
    said = vet.stdout + vet.stderr
    if not any(new.get(c) != old.get(c) for c in failing(said)):
        # Not about this move: the lock was failing already, or cargo vet did not run.
        print(f"pubrules: warning: cargo vet fails, though not for want of an audit of {crate}'s move:\n"
              + tail(vet), file=sys.stderr)
        return None
    restore(saved)
    return {"crate": crate, "from": old[crate], "to": new[crate],
            "why": "not covered by an audit; cargo vet recommends:\n" + recommended(said)}


def pins(root: Path, pubrel: str, lock: bool = True, held: list[dict] | None = None,
         waived: list[str] | None = None) -> list[str]:
    """Move the pub* pins, and say what moved. The crates that stay, because
    `cargo vet` does not cover their new version, go to `held` and stderr. The
    rules waived with a new pubrules go to `waived`, where given."""
    from .freshness import pinned, pinned_package  # noqa: PLC0415

    from .locking import LOCK, locked_versions  # noqa: PLC0415

    changes = []
    # What installed packages move, as `pubrules bump` has them do: pubdeploy's
    # moves deploy.providers (pubsec and pubdeploy among them) and the uses of
    # pubdeploy's workflows, before sync writes the launchers and the tests'
    # requirements from them. A failing hook is said, and moves nothing.
    from .hooks import bump as bump_hooks  # noqa: PLC0415
    moved = []
    for line in bump_hooks(root) if releases.ONLY is None else []:
        if line.startswith("updated"):
            moved.append(line.removeprefix("updated").strip())
        else:
            print(line, file=sys.stderr)
    changes += moved
    package = (pinned_package(root) or ("pubrules", None))[0]
    newer = False
    before = pinned(root)
    if before and RELEASE_TAG.fullmatch(f"v{before}") and release_key(before) > release_key(__version__):
        # Never backwards: sync would write this older pubrules' managed files.
        print(f"pubrules: warning: this repository runs pubrules {before}, newer than this {__version__}, "
              "so pubrules' managed files and lock stay", file=sys.stderr)
        before, moved, newer = __version__, [], True
    # The lock waits for the hand-written pins below: a repository's own
    # requirements may pin a provider's wheel too (an image's requirements.in,
    # included by tests/requirements.txt), and locking before that pin moves
    # asks pip for two versions of one package.
    relock = False
    if (before and before != __version__) or moved:
        from .repository import sync  # noqa: PLC0415
        sync(root, check=False)
        relock = True
    if before and before != __version__:
        # A rule this pubrules brings that the repository fails is waived,
        # for a while, by the move that brings it.
        from .gherkin import grandfather  # noqa: PLC0415
        (changes if waived is None else waived).extend(grandfather(root, package, before))
    if before and before != __version__:
        changes.append(f"pubrules {before} -> {__version__}")
    released = bool(pubrel) and released_by_config(root, pubrel, changes)
    launched = launchers_by_release(root, changes)
    if tools_by_config(root, changes) or released or launched:
        from .repository import sync  # noqa: PLC0415
        sync(root, check=False)
    from .ci import BY_TAG, is_generated  # noqa: PLC0415
    from .integrations_file import follow, scan_pins  # noqa: PLC0415
    scans = scan_pins(root)
    calls = owner_of(root)
    skip = {"pubrules", "pubrel"} | provided(root)
    written = False
    for path in sorted((root / ".github" / "workflows").glob("*.y*ml")):
        text = path.read_text(encoding="utf-8")
        if is_generated(text):  # pubrules sync writes these, from pubrules.json
            continue
        new = text
        for pattern, version, what in ((PUBRULES_PIN, __version__, "pubrules"),
                                       (RELEASE_PIN, pubrel, "pubrel release workflow"),
                                       (PUBREL_VERSION, pubrel, "pubrel-version")):
            if not version or not pattern.search(new):
                continue
            if pattern is PUBRULES_PIN and releases.ONLY is not None and "pubrules" not in releases.ONLY_NAMES:
                continue
            if pattern is PUBREL_VERSION:
                commit = None
                moved = pattern.sub(rf"\g<1>{version}", new)
            else:
                # A workflow's pin: the commit moves with the version. A pin
                # of a pubrules action or workflow this pubrules does not ship
                # stays on the commit that has it; sync --check says so.
                commit = (pubrel_commit(version, new, calls) if pattern is RELEASE_PIN
                          else release_commit())
                # pubrules' release and release-wave workflows move by tag: the engine
                # takes tokens only from them at a release tag (ci.BY_TAG).
                moved = repin(pattern, new, calls, version, commit,
                              keep=(lambda m: not shipped(m["name"])) if pattern is PUBRULES_PIN else None,
                              by_tag=(lambda m: m["name"] in BY_TAG) if pattern is PUBRULES_PIN else None)
            for m in pattern.finditer(new):
                if pattern is PUBRULES_PIN and not shipped(m["name"]):
                    changes.append(f"{path.name}: {m['name']} stays at pubrules {m['version']}: "
                                   f"pubrules {version} has no {m['name']}")
                    continue
                # "pubrules A -> B" already says that pubrules' own pins moved.
                if m["version"] != version and pattern is not PUBRULES_PIN:
                    changes.append(f"{path.name}: {what} {m['version']} -> {version}")
                elif m["version"] == version and commit and m["commit"] != commit \
                        and not (pattern is PUBRULES_PIN and m["name"] in BY_TAG):
                    changes.append(f"{path.name}: {what} {version} pinned to {commit}")
            new = moved
        new = branches_by_release(new, path.name, skip, changes)
        new = others_by_release(new, path.name, skip, changes)
        if new != text:
            path.write_text(new, encoding="utf-8")
            written = True
    if written and before and not newer:
        # What sync writes may take a pin from a hand-written workflow (ci.yml's check of a
        # static deploy, deploy-static's from deploy.yml), so it is written again after they move.
        from .repository import sync  # noqa: PLC0415
        sync(root, check=False)
    changes += follow(root, scans)
    modules_by_release(root, skip, changes)
    # A provider's script moves too: its package's hook moves the providers entry alone.
    scripts_by_release(root, {"pubrules"}, changes)
    # deploy.providers' wheels too: a hand-written requirement of one keeps up with
    # the providers entry its package's hook moved. pubrules' are sync's to write.
    wheels = wheels_by_release(root, {"pubrules"}, changes)
    wheels += [p for p in names_by_release(root, changes) if p not in wheels]
    # A package only the lock has moves too, when a wave released it.
    has = locked_versions(root / LOCK)
    behind = any(has.get(name, {version}) != {version} for name, version in releases.ONLY_NAMES.items())
    if (wheels or relock or behind) and lock:
        relocked(root)
        recompile(root, wheels, changes)
    old = locked(root)
    moving = pin_crates(root)
    for crate in moving:
        if crate in old and (releases.ONLY is None or crate in releases.ONLY_NAMES):
            stays = move_pinned(root, crate)
            if stays:
                print(f"pubrules: warning: {crate} stays at {stays['from']}: {stays['to']} is "
                      + stays["why"], file=sys.stderr)
                if held is not None:
                    held.append(stays)
    new_lock = locked(root)
    changes += [f"{c} {old[c]} -> {new_lock[c]}" for c in moving
                if c in old and new_lock.get(c) != old[c]]
    if new_lock != old:
        refresh_reports(root)
    return changes


UPDATE = re.compile(r"^\s*Updating (\S+) v(\S+) -> v(\S+)", re.M)


def npm_locked(root: Path) -> dict[str, str]:
    """Direct dependency -> version, from package-lock.json."""
    lock = root / "package-lock.json"
    if not lock.is_file():
        return {}
    packages = json.loads(lock.read_text(encoding="utf-8")).get("packages", {})
    top = packages.get("", {})
    names = {**top.get("dependencies", {}), **top.get("devDependencies", {})}
    return {n: packages[f"node_modules/{n}"]["version"] for n in sorted(names)
            if "version" in packages.get(f"node_modules/{n}", {})}


def changed(old: dict[str, str], new: dict[str, str]) -> list[str]:
    """One line per package whose version moved, in name order."""
    return [f"{n} {old[n]} -> {new[n]}" for n in sorted(old) if n in new and new[n] != old[n]]


def npm(root: Path) -> list[str]:
    """Every npm package updated to the newest version its range in
    package.json allows, in package-lock.json only and without running an
    install script. The direct dependencies that moved, one line each; none when
    npm fails, which is said."""
    if not (root / "package-lock.json").is_file():
        return []
    old = npm_locked(root)
    floors = standing(root)
    why = aged(root / "package-lock.json", lambda name, has: fixes(floors, "npm", name, has), lambda: subprocess.run(
        ["npm", "update", "--package-lock-only", "--ignore-scripts", "--no-audit", "--no-fund"],
        cwd=root, check=False, capture_output=True, text=True))
    # ETARGET: npm found no version, since the one it wanted waits.
    if why.startswith(FAILED) and "ETARGET" not in why:
        NPM_FAILED.append(f"npm packages: {why}")
    return changed(old, npm_locked(root)) or (["indirect dependencies"]
                                              if git(root, "status", "--porcelain") else [])


def python_locked(root: Path) -> dict[str, str]:
    """Package -> version, from tests/requirements.lock."""
    from .locking import LOCK  # noqa: PLC0415

    lock = root / LOCK
    if not lock.is_file():
        return {}
    return dict(re.findall(r"^([A-Za-z0-9_.-]+)==(\S+)", lock.read_text(encoding="utf-8"), re.M))


def python(root: Path) -> list[str]:
    """tests/requirements.lock re-resolved, so each package moves to the
    newest version requirements.txt allows. The packages that moved."""
    from .locking import LOCK, REQUIREMENTS, NoVersions, lock  # noqa: PLC0415

    if not (root / REQUIREMENTS).is_file() or not (root / LOCK).is_file():
        return []
    old = python_locked(root)
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            lock(root)
    except subprocess.CalledProcessError as e:
        if isinstance(e, NoVersions):
            NO_VERSIONS.add(REQUIREMENTS.as_posix())
        # pip has said why, above; the pins' commit is made, and its CI shows the rest.
        print(f"pubrules: warning: {REQUIREMENTS.as_posix()} could not be resolved, so no Python "
              "package moves tonight", file=sys.stderr)
        return []
    return changed(old, python_locked(root))


def candidates(root: Path) -> list[tuple[str, str, str]]:
    """(crate, from, to) for every upgrade `cargo update` would make, the
    crates `pins` moves aside. Downgrades (which the MSRV-aware resolver
    proposes when a locked version needs a newer Rust) are not taken."""
    return upgrades(cargo(root, "update", "--dry-run").stderr, pin_crates(root))


def upgrades(dry_run: str, pinned: tuple[str, ...] = ()) -> list[tuple[str, str, str]]:
    """The upgrades in `cargo update --dry-run`'s output, `pinned` aside."""
    return [(m.group(1), m.group(2), m.group(3)) for m in UPDATE.finditer(dry_run)
            if m.group(1) not in pinned]


def recommended(vet_output: str) -> str:
    """What cargo vet recommends auditing, from a failing run's output."""
    lines = [line.rstrip() for line in vet_output.splitlines() if line.strip()]
    at = next((i for i, line in enumerate(lines) if "recommended audits" in line), None)
    return "\n".join(lines[at:] if at is not None else lines[-8:])


def failing(vet_output: str) -> list[str]:
    """The crates `cargo vet` reports missing audits for."""
    return sorted({m.group(1) for m in re.finditer(r"^\s*([A-Za-z0-9_-]+):\S+ missing",
                                                     vet_output, re.M)})


def has(root: Path, crate: str, version: str) -> bool:
    lock = root / "Cargo.lock"
    return lock.is_file() and f'name = "{crate}"\nversion = "{version}"' in lock.read_text(
        encoding="utf-8")


def snapshot(root: Path) -> dict[Path, bytes]:
    """Cargo.lock and supply-chain/, to restore if the updates do not pass."""
    paths = [root / "Cargo.lock", *sorted((root / "supply-chain").glob("*"))]
    return {p: p.read_bytes() for p in paths if p.is_file()}


def restore(saved: dict[Path, bytes]) -> None:
    for path, data in saved.items():
        path.write_bytes(data)


def own_packages(root: Path) -> set[str]:
    meta = json.loads(cargo(root, "metadata", "--no-deps", "--format-version", "1").stdout
                      or '{"packages": []}')
    return {p["name"] for p in meta["packages"]}


def first_party_policy(root: Path, vet_output: str) -> list[str]:
    """When cargo vet stops because the repository's own crates now also
    exist on crates.io, record that they are not audited as crates.io
    crates: `[policy.NAME] audit-as-crates-io = false`. Returns the names."""
    if "audit-as-crates-io" not in vet_output:
        return []
    named = set(re.findall(r"^[ \t]*(?:│[ \t]*)?([A-Za-z0-9_-]+):\S+[ \t]*$", vet_output, re.M))
    own = sorted(named & own_packages(root))
    config = root / "supply-chain" / "config.toml"
    if not own or not config.is_file():
        return []
    text = config.read_text(encoding="utf-8").rstrip("\n")
    for name in own:
        text += (f"\n\n[policy.{name}]\naudit-as-crates-io = false\n"
                 if f"[policy.{name}]" not in text else "")
    config.write_text(text.rstrip("\n") + "\n", encoding="utf-8")
    return own


def tail(proc: subprocess.CompletedProcess, n: int = 8) -> str:
    return "\n".join((proc.stdout + proc.stderr).strip().splitlines()[-n:])


def crates(root: Path, report: Path | None) -> int:
    """Try each upgrade on its own, on top of those already kept, and keep
    it only when `cargo vet` passes without a new exemption and `cargo deny`
    passes. A repository with no Cargo.lock has no crates to update."""
    target = confined(report, "the --report file") if report else None
    lines, skipped = upgrade(root) if (root / "Cargo.lock").is_file() else ([], [])
    for line in lines:
        print(line)
    if target:
        target.write_text(json.dumps({"updated": lines, "skipped": skipped}, indent=2) + "\n",
                          encoding="utf-8")
    return 0


def upgrade(root: Path) -> tuple[list[str], list[dict]]:
    """The crate updates `crates` keeps, and those it skips with why."""
    saved = snapshot(root)
    notes: list[str] = []
    updated: list[tuple[str, str, str]] = []
    skipped: list[dict] = []
    todo = candidates(root)

    vet = cargo(root, "vet")
    own = first_party_policy(root, vet.stdout + vet.stderr) if vet.returncode else []
    if own:
        notes.append("supply-chain/config.toml: " + ", ".join(own) + " (this repository's own) "
                     "not audited as crates.io crates, now that they are published there")
        vet = cargo(root, "vet")
    deny = cargo(root, "deny", "--locked", "check", "--hide-inclusion-graph")
    if vet.returncode or deny.returncode:
        restore(saved)
        why = "main itself does not pass " + ("cargo vet" if vet.returncode else "cargo deny") + \
              ":\n" + tail(vet if vet.returncode else deny)
        skipped = [{"crate": c, "from": a, "to": b, "why": why} for c, a, b in todo]
        todo, notes = [], []

    for crate, old, new in todo:
        if has(root, crate, new):
            # Another kept update brought it along, and vet and deny passed.
            updated.append((crate, old, new))
            continue
        if not has(root, crate, old):
            continue
        copies = set(cargo_copies(root))
        if age.waits("crates", crate, new):
            age.note("crates", crate, new)
            ready = [v for v in age.before("crates", crate, new, old) if v != old]
            if not ready:
                continue
            new = ready[0]
        before = snapshot(root)
        step = cargo(root, "update", "--quiet", "-p", f"{crate}@{old}", "--precise", new)
        why = ""
        if step.returncode:
            why = "cargo updates it only together with other crates:\n" + tail(step)
        elif stuck := settle(root, copies, pin_crates(root), cargo):
            why = f"it needs {stuck[0]}, which waits until it is {age.DAYS} days old"
        else:
            vet = cargo(root, "vet")
            if vet.returncode:
                why = "not covered by an audit; cargo vet recommends:\n" + recommended(
                    vet.stdout + vet.stderr)
            else:
                # The advisory database was fetched above: --frozen is
                # --locked, offline.
                deny = cargo(root, "deny", "--frozen", "check", "--hide-inclusion-graph")
                if deny.returncode:
                    why = "cargo deny fails with it:\n" + tail(deny)
        if why:
            restore(before)
            skipped.append({"crate": crate, "from": old, "to": new, "why": why})
        else:
            updated.append((crate, old, new))

    if updated and (cargo(root, "vet", "--locked").returncode
                    or cargo(root, "deny", "--locked", "check").returncode):
        # Each passed on its own but not all together: take none.
        restore(saved)
        skipped += [{"crate": c, "from": a, "to": b,
                     "why": "the updates together did not pass cargo vet and cargo deny"}
                    for c, a, b in updated]
        updated, notes = [], []
    if not updated and not notes:
        restore(saved)
    if updated:
        refresh_reports(root)
    return notes + [f"{c} {a} -> {b}" for c, a, b in updated], skipped


def git(root: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=root, capture_output=True, text=True,
                          check=True).stdout


# The manifests whose run-time requirements a package's users install.
MANIFESTS = ("pyproject.toml", "Cargo.toml", "package.json")


def requirements(name: str, text: str) -> object:
    """What the manifest `name` requires at run time, comparable between commits:
    not its dev or test dependencies, which no user installs."""
    if name == "package.json":
        data = json.loads(text)
        return [data.get(k) for k in ("dependencies", "peerDependencies", "optionalDependencies")]
    data = tomllib.loads(text)
    if name == "pyproject.toml":
        project = data.get("project", {})
        return [project.get("dependencies"), project.get("optional-dependencies")]
    targets = {name: {k: t.get(k) for k in ("dependencies", "build-dependencies")}
               for name, t in data.get("target", {}).items()}
    return [data.get("dependencies"), data.get("build-dependencies"),
            data.get("workspace", {}).get("dependencies"), targets]


def requirements_moved(root: Path) -> bool:
    """Whether the last commit changed what a manifest requires at run time: a
    raised requirement is something a package's users see, so its row is
    `changed`, and pubrel prepare has something to release."""
    names = subprocess.run(["git", "diff", "--name-only", "HEAD~1", "HEAD"], cwd=root,
                           capture_output=True, text=True, check=False).stdout.split()
    for path in names:
        name = Path(path).name
        if name not in MANIFESTS or not (root / path).is_file():
            continue
        old = subprocess.run(["git", "show", f"HEAD~1:{path}"], cwd=root, capture_output=True,
                             text=True, check=False)
        if old.returncode:
            continue
        try:
            if requirements(name, old.stdout) != requirements(name, (root / path).read_text(encoding="utf-8")):
                return True
        except (ValueError, tomllib.TOMLDecodeError):
            continue
    return False


def commit(root: Path, title: str, lines: list[str]) -> bool:
    """Commit everything changed as `title`, with `lines` as its body and a
    pubrel row for each package that needs one: `changed` when the commit
    moves a run-time requirement, else `internal`. False when nothing changed."""
    if not git(root, "status", "--porcelain"):
        return False
    who = ["-c", "user.name=pubrules nightly", "-c", "user.email=noreply@github.com"]
    git(root, "add", "-A")
    git(root, *who, "commit", "-q", "-m", title, "-m", "\n".join(lines))
    if record(root, title, "changed" if requirements_moved(root) else "internal"):
        git(root, "add", "-A")
        git(root, *who, "commit", "-q", "--amend", "--no-edit")
    return True


def details(skipped: list[dict]) -> list[str]:
    """Each crate not taken, with why, folded."""
    out = []
    for s in skipped:
        out += [f"<details><summary>{s['crate']} {s['from']} -> {s['to']}</summary>", "",
                "```", s["why"], "```", "", "</details>", ""]
    return out


def late(waiting: list[str] | None) -> list[str]:
    """The body's list of the versions that wait."""
    return ["", "## Waiting", "", f"A third-party release is taken once it is {age.DAYS} days old, or "
            f"{age.FIX_HOURS} hours for the fix an advisory names. These are newer:", "",
            *(f"- {line}" for line in waiting)] if waiting else []


def body(pinned: list[str], updated: list[str], skipped: list[dict],
         others: dict[str, list[str]] | None = None, update: bool = True,
         held: list[dict] | None = None, waiting: list[str] | None = None,
         failed: list[str] | None = None) -> str:
    """The pull request's body. `held` is the pinned crates that stay for
    want of an audit, and `waiting` the new versions not yet old enough
    (age.py), with until when. `failed` is what could not be updated
    because its tool failed, with why. `others` is each further section's lines,
    by heading; with `update` off, the body says the repository takes no
    third-party updates instead of listing them."""
    out = ["Opened by pubrules' nightly workflow, which updates this pull request each night "
           "rather than opening another. Nothing merges it: merge it when CI is green.", ""]
    out += ["## 1. pub* pins", ""] + ([f"- {line}" for line in pinned] or
                                    ([] if held else ["Nothing outdated."]))
    if held:
        out += [""] if pinned else []
        out += ["Kept back, until `cargo vet` covers the new version:", ""] + details(held)
    if not update:
        out += ["", "## Other dependencies", "",
                "None: this repository takes no third-party updates; its pubrules.json sets `\"update\": false`."]
        return "\n".join(out + late(waiting)) + "\n"
    number = 2
    if updated or skipped:
        out += ["", f"## {number}. Other crates", "",
                "Updates within their requirements that `cargo vet` covers with an audit "
                "(no new exemption) and `cargo deny` passes.", ""]
        out += [f"- {line}" for line in updated] or ["None."]
        number += 1
    for heading, lines in (others or {}).items():
        if lines:
            out += ["", f"## {number}. {heading}", ""] + [f"- {line}" for line in lines]
            number += 1
    if failed:
        out += ["", "## Failed", "", "These stay as they were, each night until the cause is gone:", "",
                *(f"- {line}" for line in failed)]
    if skipped:
        out += ["", "### Skipped", "",
                "Each needs an audit before the nightly takes it. cargo vet recommends, as `cargo vet suggest` would:", ""]
        out += details(skipped)
    return "\n".join(out + late(waiting)).rstrip("\n") + "\n"


def nightly(root: Path, pubrel: str, body_path: Path, result_path: Path | None = None) -> int:
    """The nightly's commits on the current branch, and the pull request's
    body. Prints the commits it made, in order: `pins` first when it made
    that one, then any of `actions`, `images`, `crates`, `npm` and `python`, or nothing.
    `result_path` gets what the run found as data, for a tool: the files no set
    of versions was found for."""
    import tempfile  # noqa: PLC0415

    body_path = confined(body_path, "the --body file")
    result_path = confined(result_path, "the --result file") if result_path else None
    NO_VERSIONS.clear()
    NPM_FAILED.clear()
    update = settings(root)["update"]
    held: list[dict] = []
    pinned = pins(root, pubrel, held=held)
    made = ["pins"] if commit(root, "Move to the latest pub* releases", pinned) else []
    result: dict = {"updated": [], "skipped": []}
    others: dict[str, list[str]] = {}
    if update["actions"]:
        heading = "GitHub Actions, to their latest releases"
        others[heading] = actions(root)
        if commit(root, "Move GitHub Actions to their latest releases", others[heading]):
            made.append("actions")
    if update["images"]:
        from .images import run as images  # noqa: PLC0415
        heading = "Tools in Dockerfiles and images built elsewhere"
        others[heading] = images(root)
        if commit(root, "Move pinned tools and images", others[heading]):
            made.append("images")
    if update["rust"]:
        with tempfile.TemporaryDirectory() as tmp:
            report = Path(tmp) / "crates.json"
            with contextlib.redirect_stdout(io.StringIO()):
                crates(root, report)
            result = json.loads(report.read_text(encoding="utf-8"))
        if commit(root, "Update other crates the supply-chain audits cover", result["updated"]):
            made.append("crates")
    for language, heading, update_with, title, name in (
            ("node", "npm packages, within their ranges in package.json", npm,
             "Update npm packages within their ranges", "npm"),
            ("python", "Python packages, re-locked from requirements.txt", python,
             "Update the locked Python packages", "python")):
        if update[language]:
            others[heading] = update_with(root)
            if commit(root, title, others[heading]):
                made.append(name)
    body_path.write_text(body(pinned, result["updated"], result["skipped"], others,
                              any(update.values()), held, age.waiting(), NPM_FAILED),
                         encoding="utf-8")
    if result_path:
        result_path.write_text(json.dumps({"version": 1, "no_versions": sorted(NO_VERSIONS)}) + "\n", encoding="utf-8")
    print(" ".join(made))
    return 0
