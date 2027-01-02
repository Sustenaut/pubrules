"""Generated files: which a repository has, and whether its commits carry them or its builds make them.

A generated file is committed only when something reads it from the commit itself: GitHub
(workflows, CODEOWNERS), an install that must use the reviewed pins (locks), or a person
reading it on github.com. Every other one can be built instead: CI and the package build
make it from the commit, and git ignores it, so it never conflicts on a merge and never
goes stale (operating-plane/derived-files/design.md).

The files pubrules knows (`files`):

- the cublets record, `src/PKG/cublets.json`, where pyproject.toml has a `[tool.pubdep]` table:
  `pubdep cublets --write` makes it and `pubdep cublets --check` holds it to its rules
- a README's section `commands` and the `interface.json` beside it, made from what the package's
  programs answer to `--describe` (programs.py); always committed, since people read them on GitHub
- each file pubrules.json's `derived` block names, `{"path": ..., "write": [...]}`, with an
  optional `"check": [...]` that also holds it to rules of its own.

`"derived": {"built": true}` makes them built rather than committed, as pubrules' own two
are. The release then records each one's SHA-256, which the wheel is held to (built_sums).

`pubrules derived --write` makes every file (`--built`: only the built ones, as `make venv`
and wheel.yml do); `--check` makes them, then fails where a committed one changed (its bytes before and after), a check
command failed, or a built one is missing, and puts each committed one back as it was; `--list` prints them as JSON.
"""

from __future__ import annotations

import json
import subprocess
import sys
import tomllib
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any, TextIO

from .programs import tool_env

BLOCK = "derived"
KEYS = {"built", "files"}
FILE_KEYS = {"path", "write", "check"}
RECORD = "cublets.json"


@dataclass(frozen=True)
class Derived:
    """One generated file: where it is, what makes it, and what holds it to its rules."""

    path: str
    write: tuple[str, ...]
    check: tuple[str, ...] = ()
    built: bool = False

    def listed(self) -> dict[str, Any]:
        return {"path": self.path, "write": list(self.write), **({"check": list(self.check)} if self.check else {}),
                "kind": "build" if self.built else "commit"}


def _pyproject(root: Path) -> dict[str, Any]:
    path = root / "pyproject.toml"
    return tomllib.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}


def record_path(root: Path) -> str | None:
    """Where the record is, as pubdep finds it: `[tool.pubdep] package`, or the
    project's name with `-` as `_`, under src/ or at the root. None without the table."""
    config = _pyproject(root)
    tool = config.get("tool", {}).get("pubdep")
    if not isinstance(tool, dict):
        return None
    name = tool.get("package") or str(config.get("project", {}).get("name", "")).replace("-", "_")
    for directory in (f"src/{name}", name):
        if name and (root / directory / "__init__.py").is_file():
            return f"{directory}/{RECORD}"
    return None


def problems(given: Any) -> list[str]:
    """What is wrong with a derived block."""
    if not isinstance(given, dict):
        return ['the derived block is an object, such as {"built": false, "files": []}']
    out = [f"the derived block has no {k}" for k in sorted(set(given) - KEYS)]
    if "built" in given and not isinstance(given["built"], bool):
        out.append("the derived block's built is true or false")
    entries = given.get("files", [])
    if not isinstance(entries, list):
        return [*out, "the derived block's files is a list"]
    for n, entry in enumerate(entries):
        where = f"the derived block's file {n + 1}"
        if not isinstance(entry, dict):
            out.append(f'{where} is an object, {{"path": ..., "write": [...]}}')
            continue
        out += [f"{where} has no {k}" for k in sorted(set(entry) - FILE_KEYS)]
        path = entry.get("path")
        parts = PurePosixPath(path).parts if isinstance(path, str) else ()
        if not parts or path.startswith("/") or ".." in parts or parts[0] == ".github" or "\\" in path:
            out.append(f"{where}'s path is a file of the repository, outside .github")
        for key in ("write", "check"):
            command = entry.get(key)
            if (key == "write" or command is not None) and not (
                    isinstance(command, list) and command and all(isinstance(a, str) and a for a in command)):
                out.append(f"{where}'s {key} is a command, a list of its arguments")
    return out


def files(root: Path, config: dict[str, Any]) -> list[Derived]:
    """The repository's generated files, built or committed by its derived block."""
    given = config.get(BLOCK) or {}
    built = bool(given.get("built")) if isinstance(given, dict) else False
    out: list[Derived] = []
    if (record := record_path(root)) is not None:
        out.append(Derived(record, ("pubdep", "cublets", "--write"), ("pubdep", "cublets", "--check"), built))
    from . import pages  # noqa: PLC0415
    for package in pages.describing(pages.Repository(root, config)):
        at = package.dir.relative_to(root)
        out += [Derived((at / name).as_posix(), ("pubrules", "pages", "--write", "--programs"))
                for name in (pages.readmes.README, pages.programs.INTERFACE)]
    for entry in (given.get("files", []) if isinstance(given, dict) else []):
        out.append(Derived(entry["path"], tuple(entry["write"]), tuple(entry.get("check") or ()), built))
    return out


def _run(root: Path, command: tuple[str, ...], say: TextIO | None = None) -> bool:
    # This pubrules, not whichever PATH has.
    words = [sys.executable, "-m", "pubrules.cli", *command[1:]] if command[0] == "pubrules" else list(command)
    try:
        return subprocess.run(words, cwd=root, env=tool_env(root), check=False, stdout=say).returncode == 0
    except OSError as e:
        print(f"pubrules: {command[0]}: {e.strerror}", file=sys.stderr)
        return False


def write(root: Path, config: dict[str, Any], *, built_only: bool = False,
          say: TextIO | None = None) -> int:
    """Make each generated file (only the built ones with `built_only`). What is printed, the
    commands' own output included, goes to `say`, or to stdout."""
    failed = []
    for d in files(root, config):
        if built_only and not d.built:
            continue
        if not _run(root, d.write, say):
            failed.append(d.path)
        else:
            print(f"wrote    {d.path}", file=say)
    for path in failed:
        print(f"pubrules: {path} was not made: its write command failed (above)", file=sys.stderr)
    return 1 if failed else 0


def _read(path: Path) -> bytes | None:
    return path.read_bytes() if path.is_file() else None


def tracked(root: Path, paths: list[str]) -> list[str]:
    """Which of these paths git tracks."""
    if not paths:
        return []
    done = subprocess.run(["git", "ls-files", "--", *paths], cwd=root, capture_output=True, text=True, check=False)
    return [p for p in done.stdout.splitlines() if p in paths]


def _put_back(path: Path, held: bytes | None) -> None:
    """`path` as it was before its write command ran: its bytes then, an uncommitted edit's too, or no file."""
    if held is None:
        path.unlink(missing_ok=True)
    else:
        path.write_bytes(held)


def check(root: Path, config: dict[str, Any]) -> int:
    """Make every generated file, then fail where a committed one changed, a check failed,
    or a built one is missing. A committed one is then put back as it was."""
    found = files(root, config)
    before = {d.path: _read(root / d.path) for d in found if not d.built}
    bad = []
    for d in found:
        if not _run(root, d.write):
            bad.append(f"{d.path}: its write command failed (above)")
        elif d.check and not _run(root, d.check):
            bad.append(f"{d.path}: its check failed (above)")
        elif d.built and not (root / d.path).is_file():
            bad.append(f"{d.path}: built, but its write command made no file")
    for path in [p for p, held in before.items() if _read(root / p) != held]:
        bad.append(f"{path}: out of date in the commit; run `pubrules derived --write` and commit it")
        _put_back(root / path, before[path])
    for line in bad:
        print(f"pubrules: {line}", file=sys.stderr)
    if not bad:
        print(f"{len(found)} generated file{'s' if len(found) != 1 else ''}, all current")
    return 1 if bad else 0


def listed(root: Path, config: dict[str, Any]) -> str:
    return json.dumps([d.listed() for d in files(root, config)], indent=2)
