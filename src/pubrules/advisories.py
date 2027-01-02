"""The floors file, read: its shape, how its versions compare, which versions
its advisories affect, and which one fixes a version locked. floors.py checks
and raises a repository's locks by it, and locking.py lets a fix through sooner
than another release (age.py)."""

from __future__ import annotations

import json
import re
from collections.abc import Iterable
from pathlib import Path

from pubbase.blocks import upgrade

from .stopped import Bad

VERSION = 1
ECOSYSTEMS = ("crates", "npm", "pypi")
FILE = Path("floors.json")
RELEASE = re.compile(r"v?(\d+(?:\.\d+)*)(.*)", re.DOTALL)
DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
KEYS = {"ecosystem", "package", "min", "advisories", "added"}


def key(version: str) -> tuple:
    """A version's sort key: release numbers, then whether it is a release."""
    m = RELEASE.fullmatch(version.strip())
    if not m:
        raise ValueError(version)
    numbers = [int(n) for n in m.group(1).split(".")]
    numbers += [0] * (4 - len(numbers))
    rest = m.group(2)
    return (tuple(numbers), 0 if rest else 1, rest)


def valid(version: object) -> bool:
    return isinstance(version, str) and RELEASE.fullmatch(version.strip()) is not None


def normal(ecosystem: str, name: str) -> str:
    """PyPI names compare as PEP 503 normalises them; the others as written."""
    return re.sub(r"[-_.]+", "-", name).lower() if ecosystem == "pypi" else name


def inside(version: str, ranges: list[dict]) -> bool:
    """Whether `version` lies in any of OSV-style ranges, introduced (0: from
    the first) up to, not including, fixed, or up to and including
    last_affected."""
    at = key(version)
    for r in ranges:
        start = r.get("introduced", "0")
        if not (start == "0" or key(start) <= at):
            continue
        if ("fixed" in r and at < key(r["fixed"])) or ("last_affected" in r and at <= key(r["last_affected"])):
            return True
    return False


def upgraded(block: object) -> object:
    return upgrade(block, {})


def problems(block: object) -> list[str]:
    """What is wrong with a floors file's content, one line each."""
    block = upgraded(block)
    if not isinstance(block, dict):
        return ["it must be an object"]
    out = []
    if block.get("version") != VERSION or isinstance(block.get("version"), bool):
        out.append(f"its version must be {VERSION}, not {json.dumps(block.get('version'))}")
    other = sorted(set(block) - {"version", "floors"})
    if other:
        out.append(f"{', '.join(other)} is not a setting; it takes version and floors")
    floors = block.get("floors")
    if not isinstance(floors, list):
        return [*out, '"floors" must be a list']
    seen: set[tuple[str, str]] = set()
    for i, floor in enumerate(floors):
        out += [f"floor {i + 1}: {p}" for p in floor_problems(floor)]
        if isinstance(floor, dict) and floor.get("ecosystem") in ECOSYSTEMS \
                and isinstance(floor.get("package"), str):
            which = (floor["ecosystem"], normal(floor["ecosystem"], floor["package"]))
            if which in seen:
                out.append(f"floor {i + 1}: {floor['ecosystem']} {floor['package']} has a floor already")
            seen.add(which)
    return out


def floor_problems(floor: object) -> list[str]:
    if not isinstance(floor, dict):
        return ["it must be an object"]
    out = []
    other = sorted(set(floor) - KEYS)
    if other:
        out.append(f"{', '.join(other)} is not a key; a floor takes {', '.join(sorted(KEYS))}")
    if floor.get("ecosystem") not in ECOSYSTEMS:
        out.append(f"ecosystem must be one of {', '.join(ECOSYSTEMS)}, not {json.dumps(floor.get('ecosystem'))}")
    if not isinstance(floor.get("package"), str) or not floor["package"].strip():
        out.append("package must be a name")
    if not valid(floor.get("min")):
        out.append(f"min must be a version, not {json.dumps(floor.get('min'))}")
    if not isinstance(floor.get("added"), str) or not DATE.fullmatch(floor["added"]):
        out.append("added must be a date, YYYY-MM-DD")
    advisories = floor.get("advisories")
    if not isinstance(advisories, list) or not advisories:
        return [*out, "advisories must list at least one advisory"]
    fixes = []
    for a in advisories:
        if not isinstance(a, dict) or not isinstance(a.get("id"), str) or not a["id"].strip():
            out.append("each advisory must be an object with an id")
            continue
        ranges = a.get("affected")
        if not isinstance(ranges, list) or not ranges:
            out.append(f"{a['id']}: affected must list at least one range")
            continue
        for r in ranges:
            end = ("fixed" in r) + ("last_affected" in r) if isinstance(r, dict) else 0
            if not isinstance(r, dict) or set(r) - {"introduced", "fixed", "last_affected"} or end != 1 \
                    or not valid(r.get("fixed", r.get("last_affected"))) \
                    or not (r.get("introduced", "0") == "0" or valid(r.get("introduced"))):
                out.append(f"{a['id']}: a range is {{\"introduced\": VERSION or \"0\", \"fixed\" or "
                           f"\"last_affected\": VERSION}}")
                continue
            if "fixed" in r:
                fixes.append(r["fixed"])
    if fixes and valid(floor.get("min")) and key(floor["min"]) < max(key(f) for f in fixes):
        out.append(f"min {floor['min']} is below a fixed version its advisories name")
    return out


def read(path: Path) -> list[dict]:
    """A floors file's floors; stops on one it can't use."""
    try:
        block = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise Bad(f"pubrules: {path} can't be read as JSON: {e}")
    found = problems(block)
    if found:
        raise Bad(f"pubrules: {path} is not a floors file:\n  " + "\n  ".join(found))
    return upgraded(block)["floors"]


# --- What is locked ---------------------------------------------------------------------


def fixes(floors: list[dict], ecosystem: str, name: str, has: Iterable[str]) -> set[str]:
    """For each version locked of a package inside an affected range, the
    lowest one above it that an advisory gives as fixed and none affects."""
    out = set()
    for floor in floors:
        if floor["ecosystem"] != ecosystem or normal(ecosystem, floor["package"]) != normal(ecosystem, name):
            continue
        ranges = [r for a in floor["advisories"] for r in a["affected"]]
        fixed = sorted({r["fixed"] for r in ranges if "fixed" in r and not inside(r["fixed"], ranges)}, key=key)
        for version in has:
            above = [f for f in fixed if key(f) > key(version)] if inside(version, ranges) else []
            out.update(above[:1])
    return out


def standing(root: Path) -> list[dict]:
    """The floors of the floors.json the nightly copied in; none where there is none to read."""
    try:
        block = upgraded(json.loads((root / FILE).read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return []
    return [] if problems(block) else block["floors"]
