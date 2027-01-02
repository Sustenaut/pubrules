"""The SHA-256 of each built file, in the release that is signed and in the wheel that ships.

A built file (pubrules.json's `derived` block, `"built": true`) is in no commit, so nobody
reviews its bytes. The release records them instead (operating-plane/derived-files/design.md,
point 4):

- `pubrules derived --sums` makes the built files and prints one line, `PATH sha256:HEX`, parted
  by commas. release.json declares it as a security fact (`FACT`, which sync writes), so pubrel
  keeps the line in the release's signed security claim and in its CHANGELOG.md. `pubrel check`
  (from 0.12) holds that file to the claim.
- `pubrules derived --recorded` makes them again and compares them with that line: job-tested.yml
  does on a release pull request, before it merges.
- `pubrules derived --wheel FILE` compares the copies inside a built wheel: wheel.yml does,
  before it attaches one.
"""

from __future__ import annotations

import hashlib
import json
import re
import sys
import zipfile
from pathlib import Path
from typing import Any

from . import derived

NAME = "built files"
FACT = {"name": NAME, "run": ".venv/bin/pubrules derived --sums"}
RELEASE = "release.json"
ENTRY = re.compile(r"(\S+) sha256:([0-9a-f]{64})")


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def made(root: Path, config: dict[str, Any]) -> dict[str, str]:
    """Each built file, made now, with its SHA-256. ValueError where there is none, or one isn't made.

    A copy that was there is taken away first, so a command that writes somewhere else is found
    here and not where the release is cut. What the commands print goes to stderr: stdout is the
    line pubrel records."""
    built = [d for d in derived.files(root, config) if d.built]
    if not built:
        raise ValueError("no file here is built (pubrules.json derived), so there is nothing to record")
    for d in built:
        (root / d.path).unlink(missing_ok=True)
    failed = derived.write(root, config, built_only=True, say=sys.stderr)
    absent = [d.path for d in built if not (root / d.path).is_file()]
    if failed or absent:
        raise ValueError(f"not every built file was made in {root}"
                         + (f": no {', '.join(absent)}" if absent else ""))
    return {d.path: _sha((root / d.path).read_bytes()) for d in sorted(built, key=lambda d: d.path)}


def line(sums: dict[str, str]) -> str:
    return ", ".join(f"{path} sha256:{sha}" for path, sha in sums.items())


def _release(root: Path) -> dict[str, Any]:
    path = root / RELEASE
    found = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    return found if isinstance(found, dict) else {}


def _package(release: dict[str, Any]) -> dict[str, Any]:
    """The package whose manifest is the repository's own pyproject.toml, as pubrel reads it: an
    entry of `packages`, or the file itself."""
    listed = release.get("packages")
    for entry in listed if isinstance(listed, list) else []:
        if isinstance(entry, dict) and (entry.get("manifest") or {}).get("path") == "pyproject.toml":
            return entry
    return release


def _security(release: dict[str, Any]) -> dict[str, Any]:
    """Where that package's checks and facts are: its own block, or the one at the top."""
    return _package(release) if "security" in _package(release) else release


def declared(root: Path) -> bool:
    """Whether release.json has the release record the built files."""
    release = _release(root)
    return FACT in ((_security(release).get("security") or {}).get("facts") or [])


def undeclared(root: Path, built: list[str]) -> bool:
    """Whether this repository releases built files and does not record them."""
    return bool(built) and (root / RELEASE).is_file() and not declared(root)


def declare(root: Path) -> None:
    """Add the fact to release.json, in place of one of the same name."""
    release = _release(root)
    security = _security(release).setdefault("security", {})
    security["facts"] = [f for f in security.get("facts") or [] if f.get("name") != NAME] + [FACT]
    (root / RELEASE).write_text(json.dumps(release, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def recorded(root: Path) -> dict[str, str]:
    """What the changelog's section of the version in pyproject.toml records for the built files.

    Changes are free text and stand above "### Security checks" in the same section, so only the
    lines under its last such heading count, and there is exactly one that names them."""
    version = str(derived._pyproject(root).get("project", {}).get("version", ""))
    name = _package(_release(root)).get("changelog") or "CHANGELOG.md"
    path = root / name
    text = path.read_text(encoding="utf-8") if path.is_file() else ""
    sections = re.split(r"^(?=## )", text, flags=re.M)
    section = next((s for s in sections if s.startswith(f"## {version} ")), None)
    if section is None:
        raise ValueError(f"{name} has no release {version}")
    _, found, checks = section.rpartition("\n### Security checks\n")
    lines = [held for held in checks.splitlines() if held.startswith(f"- {NAME}: ")] if found else []
    if len(lines) != 1:
        raise ValueError(f"{name}'s release {version} records its built files {len(lines)} times, not once")
    value = re.fullmatch(rf"- {NAME}: `([^`]+)`", lines[0])
    entries = [ENTRY.fullmatch(e) for e in value[1].split(", ")] if value else [None]
    sums = {e[1]: e[2] for e in entries if e}
    if len(sums) != len(entries):
        raise ValueError(f"{name}'s release {version} records its built files as something else: {lines[0]}")
    return sums


def differences(root: Path, config: dict[str, Any], wheel: Path | None = None) -> list[str]:
    """How the built files differ from what the release recorded: those made now, or, for a file
    under src/, the copy inside `wheel`, which must be made from this checkout as it is."""
    signed = recorded(root)
    if wheel is None:
        have: dict[str, str | None] = dict(made(root, config))
    else:
        have = {}
        with zipfile.ZipFile(wheel) as held:
            inside = held.namelist()
            for d in derived.files(root, config):
                if not d.built:
                    continue
                member = d.path.removeprefix("src/")
                if not d.path.startswith("src/"):
                    have[d.path] = _sha((root / d.path).read_bytes()) if (root / d.path).is_file() else None
                elif inside.count(member) == 1:
                    have[d.path] = _sha(held.read(member))
                else:
                    have[d.path] = None
    where = wheel.name if wheel else "this checkout"
    out = [f"{path}: the release records it, but it is no built file here" for path in signed if path not in have]
    for path, sha in have.items():
        if path not in signed:
            out.append(f"{path}: built, but the release does not record it")
        elif sha is None:
            out.append(f"{path}: {where} lacks it: name it in the package's data")
        elif sha != signed[path]:
            out.append(f"{path}: {where} has sha256:{sha}, but the release records sha256:{signed[path]}")
    return out


def run(root: Path, config: dict[str, Any], *, wheel: str | None, compare: bool) -> int:
    """`derived --sums`, or with `compare` `--recorded` and `--wheel`."""
    try:
        if not compare:
            print(line(made(root, config)))
            return 0
        bad = differences(root, config, Path(wheel) if wheel else None)
    except (OSError, ValueError, zipfile.BadZipFile) as e:
        print(f"pubrules: {e}", file=sys.stderr)
        return 1
    for said in bad:
        print(f"pubrules: {said}", file=sys.stderr)
    if not bad:
        print(f"the built files {'in ' + Path(wheel).name if wheel else 'made here'} are those the release records")
    return 1 if bad else 0
