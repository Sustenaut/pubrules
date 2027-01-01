"""Locking a repository's test requirements: every pin with the sha256 of each file the index publishes for it."""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import tomllib
import urllib.request
from pathlib import Path

from . import age
from .advisories import fixes as fixes_of, standing
from .again import again
from .age import INDEX_JSON
from .pubdep_names import names

LOCK = Path("tests/requirements.lock")
# What pip says when no set of versions meets every requirement. It says the same when the
# index failed, and only its log tells which page it gave up on, and why: a 404 is an index
# that hasn't the package, anything else one that gave no answer.
NO_SET = ("ResolutionImpossible", "No matching distribution found")
GAVE_UP = re.compile(r"Could not fetch URL (?!.*\b404 Client Error\b)")


REQUIREMENTS = Path("tests/requirements.txt")
# A package a requirements lock pins by version.
PINNED = re.compile(r"^([A-Za-z0-9][A-Za-z0-9_.-]*)(?:\[[^\]]*\])?==([^\s\\;]+)", re.M)


def normal(name: str) -> str:
    """A distribution's name as PEP 503 normalises it."""
    return re.sub(r"[-_.]+", "-", name).lower()


def sha256_of(url: str) -> str:
    def read() -> bytes:
        with urllib.request.urlopen(url, timeout=60) as response:  # noqa: S310 - a URL the requirements name
            return response.read()  # whole: read in parts, a file that breaks off is no error

    return hashlib.sha256(again(read)).hexdigest()


def published_hashes(name: str, version: str) -> list[str]:
    """The sha256 of every file the index publishes for name==version.

    A package with compiled wheels has one per platform; pinning only the
    one this machine resolved would make the lock uninstallable everywhere
    else. PUBRULES_INDEX_JSON points at another index's JSON API.
    """
    base = os.environ.get("PUBRULES_INDEX_JSON", INDEX_JSON).rstrip("/")

    def read() -> bytes:
        with urllib.request.urlopen(f"{base}/{name}/{version}/json", timeout=60) as response:  # noqa: S310
            return response.read()

    return sorted({f["digests"]["sha256"] for f in json.loads(again(read))["urls"]})


def pip() -> list[str]:
    """How to run pip: the installed one, else the wheel Python's ensurepip
    carries (Debian keeps it in /usr/share/python-wheels), which runs as it
    is. `uvx` and `./pubrules` environments have no pip."""
    import importlib.util
    if importlib.util.find_spec("pip") is not None:
        return [sys.executable, "-m", "pip"]
    import ensurepip
    wheels = [wheel for where in (Path(ensurepip.__file__).parent / "_bundled", Path("/usr/share/python-wheels"))
              for wheel in sorted(where.glob("pip-*.whl"))]
    if not wheels:
        raise SystemExit("pubrules lock needs pip, and this Python has neither pip nor ensurepip's wheel of it")
    return [sys.executable, f"{wheels[0]}/pip"]


class NoVersions(subprocess.CalledProcessError):
    """pip ran, and no set of versions meets every requirement."""


def resolved(root: Path, limits: dict[str, str], quiet: bool = False) -> list[dict]:
    """What pip would install for requirements.txt within `limits`, a
    constraint line per package held back, and the advisory floors' constraints.
    Wheels only: pip runs a source release's own code to learn what it needs,
    which would be before its age is looked at."""
    with tempfile.TemporaryDirectory() as tmp:
        report, held, log = Path(tmp) / "report.json", Path(tmp) / "held.txt", Path(tmp) / "pip.log"
        held.write_text("".join(f"{line}\n" for line in limits.values()), encoding="utf-8")
        # The advisory floors' constraints, where the nightly wrote them (floors.py).
        constraints = root / "tests" / "constraints.txt"
        done = subprocess.run(
            [*pip(), "install", "--dry-run", "--ignore-installed",
             "--only-binary", ":all:", "--quiet", "--log", str(log), "--report", str(report), "-r", str(root / REQUIREMENTS),
             *(["-c", str(constraints)] if constraints.is_file() else []),
             *(["-c", str(held)] if limits else [])],
            check=False, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True,
        )
        if not quiet:
            print(done.stderr, end="", file=sys.stderr)
        if done.returncode:
            tried = log.read_text(encoding="utf-8", errors="replace") if log.is_file() else ""
            none = any(words in done.stderr for words in NO_SET) and not GAVE_UP.search(tried)
            raise (NoVersions if none else subprocess.CalledProcessError)(done.returncode, done.args, stderr=done.stderr)
        return json.loads(report.read_text(encoding="utf-8"))["install"]


def locked_versions(path: Path) -> dict[str, set[str]]:
    """Package, by its normal name -> the versions a requirements lock pins of it."""
    found: dict[str, set[str]] = {}
    if path.is_file():
        for name, version in PINNED.findall(path.read_text(encoding="utf-8")):
            found.setdefault(normal(name), set()).add(version)
    return found


def old_enough(root: Path, floors: list[dict], take: tuple[str, ...], kept: dict[str, str] | None = None,
               quiet: bool = False) -> list[dict]:
    """What pip resolves with every version that waits (age.py) left out: each
    new one it picks that waits is excluded with the package's others that do,
    and pip asked again, until it picks none. When pip then finds no set, that
    is said, with what was held back, and its error raised. `kept` is a constraint
    line for each package that is to stay at the version it gives. `quiet` says
    nothing where there is no set: the caller tries another."""
    had = locked_versions(root / LOCK)
    limits: dict[str, str] = {}
    while True:
        try:
            items = resolved(root, {**(kept or {}), **limits}, quiet)
        except subprocess.CalledProcessError:
            if limits and not quiet:
                print(f"pubrules: pip finds no set of versions without those that wait ({', '.join(limits)}); "
                      f"`pubrules lock --take NAME` takes one now", file=sys.stderr)
            raise
        again = False
        for item in items:
            name, version = normal(item["metadata"]["name"]), item["metadata"]["version"]
            if item.get("is_direct") or name in take:
                continue
            has = had.get(name, set())
            fixes = fixes_of(floors, "pypi", name, has)
            if not age.waits("pypi", name, version, has, fixes):
                continue
            if name in limits:  # held already, and picked all the same: the index and pip disagree
                if not quiet:
                    print(f"pubrules: {name} {version} waits, and pip takes no other version of it", file=sys.stderr)
                raise NoVersions(1, "pip")
            age.note("pypi", name, version, fixes)
            held = age.young("pypi", name, has, fixes) | {version}
            limits[name] = name + ",".join(f"!={v}" for v in sorted(held, key=age.key))
            if has and not age.releases("pypi", name):  # no ages to read: it stays where it is
                limits[name] = f"{name}=={max(has, key=age.key)}"
            again = True
        if not again:
            return items


def keeping(root: Path, floors: list[dict], new: dict[str, str]) -> list[dict]:
    """What pip resolves with `new` at exactly these versions, and every other package at the version
    the lock has, but for those pip finds no set with: each of them is tried by itself, so only what the
    new versions need moves. Every try leaves out what waits (`old_enough`), so a package that moves, or is
    new to the lock, is at the newest version old enough, as ever."""
    had = {name: max(versions, key=age.key) for name, versions in locked_versions(root / LOCK).items()}
    # What the requirements pubrules writes pin is pubrules' to move (pubdep's, for one).
    managed = root / "tests" / "requirements-pubrules.txt"
    fixed = locked_versions(managed) if managed.is_file() else {}
    new = {name: version for name, version in new.items() if name in had and fixed.get(name, {version}) == {version}}
    lines = {normal(name): f"{name}=={version}" for name, version in {**had, **new}.items()}

    def tried(kept: dict[str, str]) -> list[dict] | None:
        try:
            return old_enough(root, floors, (), kept, quiet=True)
        except subprocess.CalledProcessError:
            return None

    items = tried(lines)
    if items is not None:
        return items
    kept = {name: lines[name] for name in map(normal, new)}
    items = old_enough(root, floors, (), kept)
    free = {normal(i["metadata"]["name"]): i["metadata"]["version"] for i in items}
    kept |= {name: lines[name] for name, version in had.items() if free.get(name) == version}
    # One that this set lacks is tried too: an old version that is held may still need it, as it was.
    for name in sorted(had.keys() - kept.keys()):
        found = tried({**kept, name: lines[name]})
        if found is not None:
            items, kept[name] = found, lines[name]
    return items


def lock(root: Path, take: tuple[str, ...] = (), floors: list[dict] | None = None,
         keep: dict[str, str] | None = None) -> int:
    """Resolve requirements.txt and pin every package, with its sha256s. A
    third-party version new to the lock is taken once it is old enough
    (age.py), or when `take` names its package.

    pip's own resolver, through `--dry-run --report`, so locking needs
    nothing beyond pip; the index's JSON API then supplies the hash of every
    file of each pinned version, so the lock installs on any platform. With `keep`,
    versions by package, nothing else moves that needn't (`keeping`).
    """
    floors = standing(root) if floors is None else floors
    items = old_enough(root, floors, tuple(normal(n) for n in take)) if keep is None else keeping(root, floors, keep)
    # pubtest's distribution is pubtestrules: a "pubtest" is PyPI's other
    # project, or a wheel of a pubtest before the name changed.
    if any(i["metadata"]["name"].lower() == "pubtest" for i in items):
        sys.exit(f"pubrules: {REQUIREMENTS} resolves a package named pubtest, which PyPI's index gives to another "
                 f"project: pubtest is pubtestrules (`pubtestrules==X`); `pubrules sync` pins it")
    out = [f"# Generated by `pubrules lock` from {REQUIREMENTS.name}. Do not edit.",
           "# Installed with --require-hashes: a changed artifact fails the install.", ""]
    for item in sorted(items, key=lambda i: i["metadata"]["name"].lower()):
        name = item["metadata"]["name"]
        info = item["download_info"]
        digest = info.get("archive_info", {}).get("hashes", {}).get("sha256")
        if item.get("is_direct"):
            digest = digest or sha256_of(info["url"])
            # pip's report drops a URL's #sha256= fragment. A package that requires this one by URL
            # names it with one, and --require-hashes counts the two as different requirements:
            # a pin only a package requires keeps its fragment.
            url = info["url"] if item.get("requested") else info["url"].split("#", 1)[0] + f"#sha256={digest}"
            out.append(f"{name} @ {url} \\\n    --hash=sha256:{digest}")
        else:
            version = item["metadata"]["version"]
            digests = sorted(set(published_hashes(name, version)) | ({digest} if digest else set()))
            hashes = " \\\n    ".join(f"--hash=sha256:{d}" for d in digests)
            out.append(f"{name}=={version} \\\n    {hashes}")
    (root / LOCK).write_text("\n".join(out) + "\n", encoding="utf-8")
    print(f"locked {len(items)} packages in {LOCK}")
    refresh_items(root)
    return 0


def records_items(root: Path) -> bool:
    """Whether the package keeps a cublets record pubdep checks: its
    pyproject.toml has a [tool.pubdep] table."""
    pyproject = root / "pyproject.toml"
    if not pyproject.is_file():
        return False
    return "pubdep" in tomllib.loads(pyproject.read_text(encoding="utf-8")).get("tool", {})


def project_name(root: Path) -> str | None:
    """The name pyproject.toml gives the package, if it has one."""
    pyproject = root / "pyproject.toml"
    if not pyproject.is_file():
        return None
    return tomllib.loads(pyproject.read_text(encoding="utf-8")).get("project", {}).get("name")


def reads_crates(root: Path) -> bool:
    """Whether pubdep reads the crates of a Rust workspace: its Cargo.toml has
    a [workspace.metadata.pubdep] table. It keeps no cublets record."""
    manifest = root / "Cargo.toml"
    if not manifest.is_file():
        return False
    workspace = tomllib.loads(manifest.read_text(encoding="utf-8")).get("workspace", {})
    return "pubdep" in workspace.get("metadata", {})


def pins_pubdep(root: Path) -> bool:
    """Whether tests/requirements-pubrules.txt pins pubdep: where it reads a
    Rust workspace's crates, and where a Python package keeps a cublets
    record, except in pubdep's own repository, where the
    pubdep that checks the record is the source tree, installed beside the
    lock, and a released pubdep would pull its own, older dependencies into
    the lock (pubdep 0.1 wants pubbase 0.2 while the source wants 0.3)."""
    return reads_crates(root) or (records_items(root) and project_name(root) != "pubdep")


def refresh_items(root: Path) -> None:
    """The cublets record written again, from the lock just made, where
    pyproject.toml has a [tool.pubdep] table: an item's implementation id
    hashes the installed versions of what it imports, so every relock (the
    nightly's included) changes the record, and the same commit carries it.

    pubdep runs in a throwaway environment holding exactly the lock: it reads
    the package's own code from the source tree, and the rest from what is
    installed. In pubdep's own repository the lock pins no pubdep: the
    source tree's pubdep runs (`python -m pubdep` from src/) on the lock's
    other packages, so a dependency its source adds must be in the lock. A failure is said, not raised:
    the lock stands, and the pull request's `pubdep items --check` shows the rest.
    """
    if not records_items(root) or not (root / LOCK).is_file():
        return
    with tempfile.TemporaryDirectory() as tmp:
        venv = Path(tmp) / "venv"
        python = venv / "bin" / "python"
        try:
            subprocess.run([sys.executable, "-m", "venv", "--without-pip", str(venv)], check=True)
            subprocess.run([*pip(), "--python", str(python), "install", "--quiet", "--require-hashes",
                            "-r", str(root / LOCK)], check=True, stdout=subprocess.DEVNULL)
        except subprocess.CalledProcessError:
            print(f"pubrules: warning: the record was not written again: {LOCK} did not install; "
                  "run `make cublets` in the locked environment", file=sys.stderr)
            return
        if project_name(root) == "pubdep":
            # pubdep's own repository: the source tree is the pubdep that runs.
            pubdep: list[str] = [str(python), "-m", "pubdep"]
            env = {**os.environ, "PYTHONPATH": str(root / "src")}
        else:
            if not (venv / "bin" / "pubdep").is_file():
                print(f"pubrules: warning: the record was not written again: {LOCK} pins no pubdep; "
                      "run `pubrules sync`, then `pubrules lock`", file=sys.stderr)
                return
            pubdep, env = [str(venv / "bin" / "pubdep")], None
        command, record = names(pubdep, cwd=root, env=env)
        done = subprocess.run([*pubdep, command, "--write"], cwd=root, env=env, check=False)
        if done.returncode != 0:
            print(f"pubrules: warning: `pubdep {command} --write` failed (above), so the record "
                  "stays as it was", file=sys.stderr)
            return
    print(f"wrote the record again ({record}), from {LOCK}")


def _release(version: str) -> tuple[int, ...]:
    """A release's numbers, for ordering: `0.15.2` is (0, 15, 2)."""
    return tuple(int(n) for n in version.split("+")[0].split("-")[0].split(".") if n.isdigit())
