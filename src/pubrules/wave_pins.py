"""`pubrules wave-pins`: a repository's pins moved to what a release wave has just released, and nothing else.

    pubrules wave-pins --versions FILE --body FILE

Between two tiers of a whole wave, a package that waits for its turn moves to the versions the tiers
before it released ("One approval for a whole wave", build step 3). FILE names them, by repository:

    {"owner/name": "0.9.2"}

It moves the pins `pubrules pins` moves (nightly.py), in one commit, but only those of these
repositories, and only to these versions. It is less than the nightly on purpose, since one approval
covers it: no other package of ours moves, no action and no crate or npm package of others is updated,
and the lock keeps every version it has, except where a new version of ours needs another one. That
one, and any package new to the lock, waits until it is old enough, as ever (age.py). A version just uploaded
that the package index doesn't list yet is waited for, for some minutes.

pubrules itself is moved by the pubrules it moves to, and where it does not move, this must be the
pubrules the repository runs: another one would write its own managed files.

It prints one JSON object:

    {"moved": ["tests/requirements.txt: NAME 0.9.1 -> 0.9.2"], "outside": ["parse 1.20.2 -> 1.21.0"],
     "waived": [], "no_wheel": []}

`moved` is empty where the repository pins none of them. `waived` has the rules a new pubrules
brings that the repository fails, `no_wheel` the releases with no wheel, which are looked for by the
repository's name alone. It exits 1, with why on stderr and nothing
committed, where it can't be done within those bounds: the repository then goes on as it is.

What it leaves: `deploy.providers` and what goes with it, which pubdeploy's own bump moves, and npm
packages named by a tag in package.json, which the nightly doesn't move either.
"""

from __future__ import annotations

import contextlib
import json
import re
import subprocess
import sys
import time
from pathlib import Path

from . import __version__, age, nightly, releases
from .freshness import pinned
from .locking import LOCK, NoVersions, locked_versions, normal, pip
from .paths import confined
from .stopped import Stopped

TITLE = "Move to the versions this release wave released"
SLUG = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]*/[A-Za-z0-9_.-]+")
PUBRULES = "pubrules"
# PyPI's index pages are cached for up to ten minutes, and this runs some two after an upload.
PAUSES, PAUSE = 32, 15  # eight minutes, for all packages together
ADDRESS = re.compile(r"^(?P<name>[A-Za-z0-9][A-Za-z0-9_.-]*)(?:\[[^\]\n]*\])?\s*@\s*(?P<url>\S+)", re.M)
STEP = re.compile(r" (?P<was>\d+\.\d+\.\d+) -> (?P<to>\d+\.\d+\.\d+)$")


class Cannot(Exception):
    """Why the pins can't move within the bounds of the wave."""


def read(path: Path) -> dict[str, str]:
    """The versions FILE names, by repository."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise Cannot(f"{path} can't be read as JSON: {e}") from None
    if not isinstance(data, dict) or not data or not all(
            SLUG.fullmatch(slug) and isinstance(v, str) and nightly.RELEASE_TAG.fullmatch(f"v{v}") for slug, v in data.items()):
        raise Cannot(f'{path} must name versions by repository, such as {{"owner/name": "1.2.3"}}')
    return data


def by_address(root: Path) -> dict[tuple[str, str], tuple[str, str]]:
    """(file, package) -> (GitHub owner, version), for each package a Python lock takes from an address
    (`name @ https://...`): the version a release's address names, or the address itself."""
    found = {}
    for path in lock_files(root):
        for m in ADDRESS.finditer(path.read_text(encoding="utf-8")):
            wheel = releases.WHEEL_PIN.search(m[0])
            owner = re.match(r"(?:git\+)?https://github\.com/([^/]+)/", m["url"])
            found[(path.relative_to(root).as_posix(), normal(m["name"]))] = (
                owner[1].lower() if owner else "", wheel["version"] if wheel else m["url"])
    return found


def lock_files(root: Path) -> list[Path]:
    return [p for p in sorted(root.rglob("*.lock")) if p.is_file() and p.name != "Cargo.lock"
            and not any(part.startswith(".") or part in releases.NOT_OWN for part in p.relative_to(root).parts[:-1])]


def locks(root: Path) -> dict[tuple[str, str], set[str]]:
    """(file, package) -> the versions each Python lock and Cargo.lock has of it."""
    found = {(p.relative_to(root).as_posix(), name): versions for p in lock_files(root)
             for name, versions in locked_versions(p).items()}
    return (found | {key: {version} for key, (_, version) in by_address(root).items()}
            | {("Cargo.lock", name): {version} for name, version in nightly.locked(root).items()})


def moves(before: dict[tuple[str, str], set[str]], after: dict[tuple[str, str], set[str]]) -> list[tuple[str, str, str]]:
    """(package, from, to), for each one any lock has other versions of now, "none" for none."""
    return sorted({(key[1], ", ".join(sorted(before.get(key, ()))) or "none", ", ".join(sorted(after.get(key, ()))) or "none")
                   for key in before.keys() | after.keys() if before.get(key) != after.get(key)})


def listed(root: Path, names: dict[str, str]) -> None:
    """Waits until pip finds each of these versions that the lock is to move to. PyPI's page of one
    version is there at once, but the index pip reads may be an older copy for some minutes."""
    had = locked_versions(root / LOCK)
    paused = 0
    for name, version in names.items():
        if had.get(normal(name), {version}) == {version}:
            continue
        while (asked := subprocess.run([*pip(), "install", "--dry-run", "--ignore-installed", "--no-deps", "--only-binary", ":all:",
                                        "--quiet", f"{name}=={version}"], check=False, capture_output=True, text=True)).returncode:
            if paused == PAUSES:
                said = [line for line in asked.stderr.splitlines() if line.startswith("ERROR: ")]
                raise Cannot(f"pip did not find {name} {version} within {PAUSES * PAUSE // 60} minutes"
                             + (f": {said[-1].removeprefix('ERROR: ')}" if said else ""))
            time.sleep(PAUSE)
            paused += 1


def move(root: Path, versions: dict[str, str]) -> dict[str, list[str]]:
    """The pins moved. What moved, the packages of others that moved with them, the rules waived with
    a new pubrules, and the releases that carry no wheel, whose pins by name can't be told."""
    mine = next((v for slug, v in versions.items() if slug.split("/", 1)[1] == PUBRULES), None)
    runs = pinned(root)
    if (mine or runs or __version__) != __version__:
        raise Cannot(f"this is pubrules {__version__}, and the repository " + (f"moves to {mine}" if mine else f"runs {runs}"))
    # A provider's wheel stays with its deploy.providers entry, which this doesn't move.
    given = nightly.provided(root)
    versions = {slug: v for slug, v in versions.items() if slug.split("/", 1)[1].lower() not in given}
    before, addresses = locks(root), by_address(root)
    waived: list[str] = []
    try:
        # What sync says it wrote goes to stderr: stdout is the JSON alone.
        with nightly.only(versions) as names, contextlib.redirect_stdout(sys.stderr):
            listed(root, names)
            moved = nightly.pins(root, next((v for slug, v in versions.items() if slug.endswith("/pubrel")), ""), waived=waived)
    except LookupError as e:
        raise Cannot(str(e)) from None
    except subprocess.CalledProcessError as e:
        said = [] if isinstance(e, NoVersions) else (e.stderr or "").strip().splitlines()
        raise Cannot("the pins could not be moved to what the wave released: "
                     + (said[-1] if said else "no set of versions was found")) from None
    for line in moved:
        step = STEP.search(line)
        if step and nightly.release_key(step["to"]) < nightly.release_key(step["was"]):
            raise Cannot(f"{line} would go backwards")
    changed = moves(before, locks(root))
    # Ours: by name, or taken from a repository of our owner or of one the wave released.
    owners = {releases.OWNER.lower(), *(slug.split("/", 1)[0].lower() for slug in versions)}
    ours = age.OWN["pypi"] | set(nightly.pin_crates(root)) | {
        name for (_, name), (owner, _) in (addresses | by_address(root)).items() if owner in owners}
    for name, was, now in changed:
        if name in names and now not in ("none", names[name]):
            raise Cannot(f"{name} would move to {now}, and the wave released {names[name]}")
        if name in ours and name not in names:
            raise Cannot(f"{name} would move from {was} to {now}, and this wave did not release it")
    # One only a lock has, which no requirement names.
    moved += [f"{name} {was} -> {now}" for name, was, now in changed
              if name in names and not any(re.search(rf"\b{re.escape(name)}\b.* -> ", line, re.I) for line in moved)]
    return {"moved": moved, "outside": [f"{name} {was} -> {now}" for name, was, now in changed if name not in names],
            "waived": waived, "no_wheel": [f"{slug} {v}" for slug, v in versions.items() if releases.release_wheel(slug, v) is None]}


def body(moved: list[str], outside: list[str], waived: list[str]) -> str:
    """The pull request's body."""
    out = ["Opened by a release wave, between two of its tiers. It moves this repository to what the wave has just "
           "released, before its own turn. It merges by itself once its checks pass, or is closed.", "",
           "## Our packages", "", *(f"- {line}" for line in moved)]
    if outside:
        out += ["", "## Packages of others that these need", "", *(f"- {line}" for line in outside)]
    if waived:
        out += ["", "## Rules waived for a while, which the new pubrules brings", "", *(f"- {line}" for line in waived)]
    return "\n".join(out) + "\n"


def run(root: Path, versions: Path, body_path: Path) -> int:
    try:
        body_path = confined(body_path, "the --body file")
        did = move(root, read(confined(versions, "the --versions file")))
    except Cannot as e:
        raise Stopped(f"pubrules: wave-pins: {e}") from None
    for release in did["no_wheel"]:
        print(f"pubrules: wave-pins: release {release} carries no wheel, so a pin of its package by another name "
              "than the repository's would stay", file=sys.stderr)
    if nightly.commit(root, TITLE, [*did["moved"], *did["outside"], *did["waived"]]):
        body_path.write_text(body(did["moved"], did["outside"], did["waived"]), encoding="utf-8")
    print(json.dumps(did))
    return 0
