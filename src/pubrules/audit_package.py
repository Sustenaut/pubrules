"""The crate an audit is about: its metadata, release entry and tags (Package), and reading its Markdown and crate-root docs."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tomllib
from pathlib import Path

from .stopped import Settings, Stopped, Usage

VERSION = re.compile(r"\b(\d+\.\d+(?:\.\d+)?)\b")


def run(args: list[str], cwd: Path, env: dict | None = None, timeout: int | None = None):
    return subprocess.run(args, cwd=cwd, capture_output=True, text=True, check=False,
                          env={**os.environ, **(env or {})}, timeout=timeout)


class Package:
    """The package being released, and the repository around it."""

    def __init__(self, root: Path, name: str, version: str | None):
        self.root = root
        self.name = name
        meta = run(["cargo", "metadata", "--format-version", "1", "--no-deps"], root)
        if meta.returncode:
            raise Stopped(f"pubrules: cargo metadata failed: {meta.stderr.strip()}")
        self.meta = json.loads(meta.stdout)
        pkg = next((p for p in self.meta["packages"]
                    if p["name"] == name and p["id"] in self.meta["workspace_members"]), None)
        if pkg is None:
            raise Usage(f"pubrules: no package here named {name}")
        self.pkg = pkg
        self.manifest = Path(pkg["manifest_path"])
        self.dir = self.manifest.parent
        self.targets = pkg["targets"]
        self.lib = next((Path(t["src_path"]) for t in self.targets if "lib" in t["kind"]), None)
        self.bins = [t for t in self.targets if "bin" in t["kind"]]
        self.toml = tomllib.loads(self.manifest.read_text(encoding="utf-8"))
        workspace = root / "Cargo.toml"
        self.workspace = tomllib.loads(workspace.read_text(encoding="utf-8")) if workspace.is_file() else {}
        self.release = self._release_entry()
        self.version = version or self._next_version()
        self.tag_prefix = self._tag_prefix()
        self.last_tag = self._last_tag()
        head = run(["git", "rev-parse", "HEAD"], root)
        self.commit = head.stdout.strip() if head.returncode == 0 else ""
        self.dirty = bool(run(["git", "status", "--porcelain"], root).stdout.strip())
        self.config = self._pubrules_config()

    @property
    def library(self) -> bool:
        return self.lib is not None

    def rel(self, path: Path) -> str:
        try:
            return str(path.relative_to(self.root))
        except ValueError:
            return str(path)

    def _release_entry(self) -> dict:
        path = self.root / "release.json"
        if not path.is_file():
            return {}
        data = json.loads(path.read_text(encoding="utf-8"))
        entries = data.get("packages") or [data]
        entry = next((e for e in entries if e.get("name") == self.name), None)
        if entry is None:
            return {}
        return {**{k: v for k, v in data.items() if k != "packages"}, **entry,
                "_listed": "packages" in data}

    def _next_version(self) -> str:
        pubrel = os.environ.get("PUBREL", "pubrel")
        if shutil.which(pubrel) is None:
            raise Settings("pubrules: audit-prepare needs pubrel for the version being released "
                           "(`pubrel next --package NAME`); install it, or give --version")
        out = run([pubrel, "next", "--package", self.name], self.root)
        version = out.stdout.strip().split()[-1] if out.stdout.strip() else ""
        if out.returncode or not re.fullmatch(r"\d+\.\d+\.\d+", version):
            raise Stopped(f"pubrules: `pubrel next --package {self.name}` gives no version to release: "
                          f"{(out.stderr or out.stdout).strip()}")
        return version

    def _tag_prefix(self) -> str:
        """The tag prefix pubrel gives this package's releases."""
        if self.release.get("tag-prefix"):
            return self.release["tag-prefix"]
        manifest = Path(self.release.get("manifest", {}).get("path", "Cargo.toml"))
        if self.release.get("_listed") and str(manifest.parent) not in ("", "."):
            return f"{self.name}-v"
        return "v"

    def _last_tag(self) -> str:
        # Only tags the commit audited descends from: a later release's tag
        # is not the one this release follows.
        out = run(["git", "tag", "-l", f"{self.tag_prefix}[0-9]*", "--merged", "HEAD", "--sort=-v:refname"],
                  self.root)
        tags = [t for t in out.stdout.split() if re.fullmatch(re.escape(self.tag_prefix) + r"\d+\.\d+\.\d+", t)]
        return tags[0] if tags else ""

    def _pubrules_config(self) -> dict:
        path = self.root / "pubrules.json"
        return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}

    def field(self, key: str):
        """A `[package]` field, following `key.workspace = true`."""
        value = self.toml.get("package", {}).get(key)
        if isinstance(value, dict) and value.get("workspace"):
            return self.workspace.get("workspace", {}).get("package", {}).get(key)
        return value

    def sources(self) -> list[Path]:
        """The package's Rust sources, not its tests or other members'."""
        src = (self.lib or (Path(self.bins[0]["src_path"]) if self.bins else self.dir / "src")).parent
        others = [Path(p["manifest_path"]).parent for p in self.meta["packages"]
                  if p["id"] in self.meta["workspace_members"] and p["name"] != self.name]
        return sorted(p for p in src.rglob("*.rs")
                      if not any(o != self.dir and o in p.parents for o in others))

    def readme(self) -> Path | None:
        named = self.pkg.get("readme")
        for candidate in ([Path(named)] if named else []) + [self.dir / "README.md", self.root / "README.md"]:
            path = candidate if candidate.is_absolute() else self.dir / candidate
            if path.is_file():
                return path
        return None

    def lock_versions(self) -> dict[str, set[str]]:
        path = self.root / "Cargo.lock"
        if not path.is_file():
            return {}
        out: dict[str, set[str]] = {}
        for p in tomllib.loads(path.read_text(encoding="utf-8")).get("package", []):
            out.setdefault(p["name"], set()).add(p["version"])
        return out


def headings(doc: list[tuple[int, str]]) -> list[tuple[int, int, str]]:
    """Markdown headings outside code: (line, level, text)."""
    out, code = [], False
    for line, text in doc:
        if text.strip().startswith("```"):
            code = not code
            continue
        m = re.match(r"(#{1,6})\s+(.+)", text)
        if m and not code:
            out.append((line, len(m.group(1)), m.group(2).strip()))
    return out


def crate_root_docs(lib: Path) -> list[tuple[int, str]]:
    """The crate root's docs: its `//!` lines or its `/*! ... */` block."""
    lines = lib.read_text(encoding="utf-8").splitlines()
    out, block = [], False
    for i, line in enumerate(lines):
        stripped = line.strip()
        if block:
            if "*/" in stripped:
                out.append((i + 1, line.split("*/", 1)[0]))
                block = False
                continue
            out.append((i + 1, line))
        elif stripped.startswith("/*!"):
            rest = stripped[3:]
            if "*/" in rest:
                out.append((i + 1, rest.split("*/", 1)[0]))
            else:
                block = True
                if rest.strip():
                    out.append((i + 1, rest))
        elif stripped.startswith("//!"):
            out.append((i + 1, stripped[3:].removeprefix(" ")))
    return out


def markdown(path: Path) -> list[tuple[int, str]]:
    return list(enumerate(path.read_text(encoding="utf-8").splitlines(), start=1))


def section_of(doc: list[tuple[int, str]], title: re.Pattern) -> list[tuple[int, str]]:
    """The lines under the first heading matching `title`, to the next
    heading of the same level or higher."""
    heads = headings(doc)
    start = next(((line, level) for line, level, text in heads if title.search(text)), None)
    if start is None:
        return []
    end = next((line for line, level, _ in heads if line > start[0] and level <= start[1]), None)
    return [(n, t) for n, t in doc if start[0] < n and (end is None or n < end)]
