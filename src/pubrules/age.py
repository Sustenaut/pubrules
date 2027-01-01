"""How old a third-party release must be before a pubrules command takes it.

A malicious release is usually found and removed within hours, so a version
that is new to a repository waits until it is DAYS days old: Python packages in
`pubrules lock` and the `uv pip compile` locks, npm packages, crates, GitHub
Actions and the tools `ci.tools` pins, each with what it brings along. The
commands take the newest version that is old enough, and never move back.

What does not wait:

- our own packages, by an exact list (OWN): anyone may publish a new `pub...`
  name on PyPI. On npm we publish none; ours come from our own git
  repositories, whose copies npm_age.py leaves out. What ours depend on waits;
- a version the lock already has;
- a security fix, which waits FIX_HOURS hours instead: the lowest version an
  advisory floor's advisories (floors.py) give as fixed above the one locked.
  Newer ones, and what the fix brings along, wait as any other. It waits at all
  because an advisory vouches for the problem, not for the release it names;
- a package a person names: `pubrules lock --take NAME`.

The age is the registry's own time of publication. A version whose time cannot
be read waits. The package managers have settings of this kind, but npm 10
ignores its own without a word, npm 12 moves a lock back, and pip's has no
exception for a package; so pubrules says which versions there are to choose
from, and then checks what the package manager chose.
"""

from __future__ import annotations

import datetime as dt
import functools
import json
import os
import re
import sys
import urllib.parse
import urllib.request
from collections.abc import Set

from .again import again

DAYS = 3
WAIT = dt.timedelta(days=DAYS)
FIX_HOURS = 6
FIX_WAIT = dt.timedelta(hours=FIX_HOURS)
# Our own packages, exactly. `nightly.PUBLISHED` are those whose pins by name the
# nightly moves; pubbase, pubdep and pubcli move with the packages that need them.
OWN = {
    "pypi": frozenset({"pubrules", "pubdeploy", "pubsec", "pubfleet", "pubhost", "pubtestrules", "pubdocrules",
                       "pubint", "pubbase", "pubdep", "pubcli"}),
    "crates": frozenset(),  # a repository's own are nightly.pins.crates
    "npm": frozenset(),
}
INDEX_JSON = "https://pypi.org/pypi"
NPM_REGISTRY = "https://registry.npmjs.org"
CRATES_API = "https://crates.io/api/v1/crates"
STABLE = re.compile(r"v?\d+(?:\.\d+)*(?:\.post\d+)?(?:\+.*)?")

# What waits in this run: (ecosystem, package, version) -> until when, or None where its age could not be read.
WAITING: dict[tuple[str, str, str], dt.datetime | None] = {}
NONE: frozenset[str] = frozenset()


def key(version: str) -> tuple:
    """A version's place in order: its numbers, a pre-release below its release."""
    found = re.fullmatch(r"v?(\d+(?:\.\d+)*)(.*)", version, re.S)
    if not found:
        return ((), 0, version)
    numbers = [int(n) for n in found.group(1).split(".")]
    while numbers and numbers[-1] == 0:
        numbers.pop()
    rest = found.group(2)
    return (tuple(numbers), 1 if not rest or rest.startswith(("+", ".post")) else 0, rest)


def now() -> dt.datetime:
    """The time, or PUBRULES_AGE_NOW's, which tests set."""
    return moment(os.environ.get("PUBRULES_AGE_NOW")) or dt.datetime.now(dt.timezone.utc)


def moment(text: object) -> dt.datetime | None:
    """A registry's timestamp, or None for what is not one."""
    try:
        read = dt.datetime.fromisoformat(str(text).replace("Z", "+00:00"))
    except ValueError:
        return None
    return read if read.tzinfo else read.replace(tzinfo=dt.timezone.utc)


def old_enough(published: dt.datetime | None, wait: dt.timedelta = WAIT) -> bool:
    return published is not None and now() - published >= wait


def own(ecosystem: str, name: str) -> bool:
    return (re.sub(r"[-_.]+", "-", name).lower() if ecosystem == "pypi" else name) in OWN[ecosystem]


def read(url: str, accept: str = "application/json") -> bytes:
    """The body of a GET of a registry's address."""
    request = urllib.request.Request(url, headers={"User-Agent": "pubrules", "Accept": accept})  # noqa: S310

    def body() -> bytes:
        with urllib.request.urlopen(request, timeout=60) as response:  # noqa: S310 - a registry's own address
            return response.read()

    return again(body)


def npm_registry() -> str:
    return os.environ.get("PUBRULES_NPM_REGISTRY", NPM_REGISTRY).rstrip("/")


@functools.cache
def releases(ecosystem: str, name: str) -> dict[str, dt.datetime | None]:
    """Each version the registry offers of a package, with when it was
    published; none when the registry cannot be read. A Python version is as
    young as its newest file, since a lock takes the hash of each. A version
    withdrawn (yanked) is not offered."""
    quoted = urllib.parse.quote(name, safe="@")
    try:
        if ecosystem == "pypi":
            base = os.environ.get("PUBRULES_INDEX_JSON", INDEX_JSON).rstrip("/")
            found = json.loads(read(f"{base}/{quoted}/json"))["releases"]
            out = {}
            for version, files in found.items():
                times = [moment(f.get("upload_time_iso_8601")) for f in files if not f.get("yanked")]
                if times:
                    out[version] = None if None in times else max(t for t in times if t)
            return out
        if ecosystem == "npm":
            page = json.loads(read(f"{npm_registry()}/{quoted}"))
            return {v: moment(page.get("time", {}).get(v)) for v in page["versions"]}
        page = json.loads(read(f"{os.environ.get('PUBRULES_CRATES_API', CRATES_API)}/{quoted}"))
        return {v["num"]: moment(v.get("created_at")) for v in page["versions"] if not v.get("yanked")}
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
        print(f"pubrules: warning: no release times of {name} to read ({ecosystem}: {e}), so no new version of it "
              "is taken", file=sys.stderr)
        return {}


def young(ecosystem: str, name: str, has: Set[str] = NONE, fixes: Set[str] = NONE) -> set[str]:
    """The versions of a package that wait: neither old enough, nor among those
    the lock `has`, nor one of the security `fixes` past its shorter wait. None of our own does."""
    if own(ecosystem, name):
        return set()
    return {v for v, published in releases(ecosystem, name).items()
            if v not in has and not old_enough(published, FIX_WAIT if v in fixes else WAIT)}


def waits(ecosystem: str, name: str, version: str, has: Set[str] = NONE, fixes: Set[str] = NONE) -> bool:
    """Whether this version waits. One the registry does not list does too."""
    if own(ecosystem, name) or version in has:
        return False
    known = releases(ecosystem, name)
    return version not in known or not old_enough(known[version], FIX_WAIT if version in fixes else WAIT)


def before(ecosystem: str, name: str, version: str, least: str = "0") -> list[str]:
    """The versions under `version`, from `least` on, that do not wait, newest first."""
    held = young(ecosystem, name)
    return sorted((v for v in releases(ecosystem, name) if v not in held and STABLE.fullmatch(v)
                   and key(least) <= key(v) < key(version)), key=key, reverse=True)


def note(ecosystem: str, name: str, version: str, fixes: Set[str] = NONE) -> None:
    """Remember that a version waits, for the pull request."""
    remember(ecosystem, name, version, releases(ecosystem, name).get(version), FIX_WAIT if version in fixes else WAIT)


def remember(kind: str, name: str, version: str, published: dt.datetime | None, wait: dt.timedelta = WAIT) -> None:
    WAITING[(kind, name, version)] = published + wait if published else None


def line(name: str, version: str, until: dt.datetime | None) -> str:
    return f"{name} {version}, " + (f"until {until:%Y-%m-%d %H:%M} UTC" if until
                                    else "since when it was published could not be read")


def waiting() -> list[str]:
    """What waits, one line each, and until when."""
    return [line(name, version, until)
            for (_, name, version), until in sorted(WAITING.items(), key=lambda i: (i[0][0], i[0][1], key(i[0][2])))]


def say() -> None:
    """What waits, on stderr, for a command a person or a workflow runs."""
    for line in waiting():
        print(f"pubrules: waits: {line}", file=sys.stderr)
