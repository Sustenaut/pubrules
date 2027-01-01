"""The packages that bring an npm copy whose fix is only in a newer major.

No override may take a package across a major, since what needs it was written for the
older one. Yet a newer version of what needs it may ask for the fixed major itself, or
need the package no more. `newest_parents` says so when package.json names each package
that gets the copy, so that raising those there is all it takes. It changes nothing: a
repair does, through `change_npm`, whose npm run is what shows that the copy moved.
"""

from __future__ import annotations

import json
import re
import sys
import urllib.parse
from pathlib import Path

from . import age
from .floors import Below, across_major, key, next_major

NAMED = ("dependencies", "devDependencies", "optionalDependencies")
KINDS = (*NAMED, "peerDependencies")
# What installing a package from the registry brings: its devDependencies are its authors' own.
BROUGHT = tuple(kind for kind in KINDS if kind != "devDependencies")
# A range as packages write most of them. Any other is not guessed at.
RANGE = re.compile(r"([~^]?)(\d+)(?:\.(\d+|x|\*))?(?:\.(\d+|x|\*))?")


def reaches(asked: str, least: str) -> bool:
    """Whether a range may take a version at or above `least`."""
    m = RANGE.fullmatch(asked.strip())
    if m is None:
        return False
    sign, *numbers = m.groups()
    given = [n for n in numbers if n is not None and n.isdigit()]
    base = ".".join([*given, "0", "0"][:3])
    if len(given) == 3 and not sign:
        return key(base) >= key(least)
    if len(given) == 1:
        return key(f"{int(given[0]) + 1}.0.0") > key(least)
    return key(next_major(base) if sign == "^" else f"{given[0]}.{int(given[1]) + 1}.0") > key(least)


def getters(packages: dict[str, dict], place: str) -> list[str]:
    """Where each package sits that gets the copy at `place`, found as node does, from its own
    node_modules up. The repository's own package is the empty one."""
    name = place.rsplit("node_modules/", 1)[1]
    out = []
    for where, entry in packages.items():
        if not any(name in entry.get(kind, {}) for kind in KINDS):
            continue
        at = where
        while (found := f"{at}/node_modules/{name}".lstrip("/")) not in packages and at:
            at = at.rpartition("node_modules/")[0].rstrip("/")
        if found == place:
            out.append(where)
    return out


def newest_with(parent: str, version: str, package: str, least: str) -> str | None:
    """The newest version of `parent` above `version`, in its major and old enough, that lets
    `package` be at or above `least`, or needs it no more."""
    try:
        page = json.loads(age.read(f"{age.npm_registry()}/{urllib.parse.quote(parent, safe='@')}"))["versions"]
        for v in age.before("npm", parent, next_major(version), version):
            asked = [page[v][kind][package] for kind in BROUGHT if package in page[v].get(kind, {})]
            if v != version and all(reaches(a, least) for a in asked):
                return v
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
        print(f"pubrules: warning: what {parent} needs can't be read ({e})", file=sys.stderr)
    return None


def newest_parents(root: Path, b: Below) -> dict[str, str]:
    """Each package that brings a copy across a major from its fix, with the version of it that
    brings the fix. Empty when that is not the whole answer: one of them isn't in package.json,
    or has no such version in its own major."""
    c = b.copy
    if c.ecosystem != "npm" or not across_major(b):
        return {}
    packages = json.loads((root / c.lock).read_text(encoding="utf-8"))["packages"]
    named = {name for kind in NAMED for name in packages.get("", {}).get(kind, {})}
    out: dict[str, str] = {}
    for where in getters(packages, c.where):
        name = where.removeprefix("node_modules/")
        if where == name or name not in named or packages[where].get("link"):
            return {}
        version = newest_with(name, packages[where]["version"], c.package, b.floor["min"])
        if version is None:
            return {}
        out[name] = version
    return out
