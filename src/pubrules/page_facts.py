"""What the generated sections of SECURITY.md (pages.py) and of READMEs (readmes.py) are made
from: a repository's manifests, release.json, its workflows, and the plan in ci.yml."""

from __future__ import annotations

import json
import re
import tomllib
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path
from typing import Any

import yaml

from .ci import ENTRY
from .ci import PATH as CI

WORKFLOWS = ".github/workflows"
SLUG = re.compile(r"github\.com[:/]([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+?)(?:\.git)?/?$")
# More names than this are told of together.
NAMED = 3


class Unsaid(ValueError):
    """A fact the sections need is missing, or has no words here."""


def listed(words: list[str]) -> str:
    """`a`, `a and b`, `a, b and c`."""
    return words[0] if len(words) == 1 else f"{', '.join(words[:-1])} and {words[-1]}"


def code(text: str) -> str:
    """As code in a table's cell, where a bar would end the cell."""
    return "`" + " ".join(text.split()).replace("|", "\\|") + "`"


@dataclass(frozen=True)
class Repository:
    """What the sections are made from, each file read when a section asks for it."""

    root: Path
    config: dict[str, Any]

    def _toml(self, path: str) -> dict[str, Any]:
        held = self.root / path
        return tomllib.loads(held.read_text(encoding="utf-8")) if held.is_file() else {}

    def _json(self, path: str) -> dict[str, Any]:
        held = self.root / path
        return json.loads(held.read_text(encoding="utf-8")) if held.is_file() else {}

    @cached_property
    def cargo(self) -> dict[str, Any]:
        return self._toml("Cargo.toml")

    @cached_property
    def release(self) -> dict[str, Any]:
        return self._json("release.json")

    @cached_property
    def packages(self) -> list[dict[str, Any]]:
        """The packages release.json names, each with what the file says for all of them."""
        shared = {k: v for k, v in self.release.items() if k != "packages"}
        return [{**shared, **p} for p in self.release.get("packages") or [self.release]]

    @cached_property
    def slug(self) -> str:
        """OWNER/NAME, as the package's own manifest says, else where `origin` points: a
        fork's checkout then makes the same page."""
        urls = self._toml("pyproject.toml").get("project", {}).get("urls", {})
        npm = self._json("package.json").get("repository") or ""
        for address in (*(v for k, v in urls.items() if k.lower() in ("repository", "source")),
                        self.cargo.get("package", {}).get("repository"),
                        self.cargo.get("workspace", {}).get("package", {}).get("repository"),
                        npm.get("url") if isinstance(npm, dict) else npm):
            if isinstance(address, str) and (found := SLUG.search(address)):
                return found[1]
        from .protect import origin_slug  # noqa: PLC0415
        if slug := origin_slug(self.root):
            return slug
        raise Unsaid("no manifest names the repository's address on GitHub, and origin is not there")

    @cached_property
    def workflows(self) -> dict[str, dict[Any, Any]]:
        out = {}
        for path in sorted((self.root / WORKFLOWS).glob("*.y*ml")):
            try:
                out[path.name] = yaml.safe_load(path.read_text(encoding="utf-8"))
            except yaml.YAMLError as e:
                at = getattr(e, "problem_mark", None)
                raise Unsaid(f"{WORKFLOWS}/{path.name} isn't YAML, so GitHub doesn't run it"
                             + (f": line {at.line + 1}, {e.problem}" if at else "")) from None
        return out

    @cached_property
    def ci(self) -> tuple[str, dict[str, Any], dict[str, Any]] | None:
        """ci.yml's language, plan and inputs, or None where it runs no plan of pubrules'."""
        languages = {entry: language for language, entry in ENTRY.items()}
        for job in self.workflows.get(Path(CI).name, {}).get("jobs", {}).values():
            entry = re.sub(r"@.*", "", job.get("uses", "")).rsplit("/", 1)[-1]
            given = job.get("with") or {}
            if entry in languages and "plan" in given:
                return languages[entry], json.loads(given["plan"]), given
        return None

    def target(self, name: str) -> str:
        """What a make target of the repository's own checks, as `make help` says it."""
        for path in ("Makefile", "pubrules.mk"):
            held = self.root / path
            text = held.read_text(encoding="utf-8") if held.is_file() else ""
            if found := re.search(rf"^{re.escape(name)}::?[^#\n]*?## (.+)$", text, re.M):
                return f"{code('make ' + name)}: {found[1].strip().replace('|', chr(92) + '|')}"
        return code(f"make {name}")


def compares_api(repo: Repository, packages: list[dict[str, Any]]) -> bool:
    """Whether ci.yml's release job compares the API of one of these crates with its last release's."""
    job = repo.workflows.get(Path(CI).name, {}).get("jobs", {}).get("release") or {}
    return any(p.get("semver-checks") for p in packages) and bool((job.get("with") or {}).get("semver-checks-version"))


def changelog(package: dict[str, Any]) -> str:
    """Where pubrel writes a package's changelog: beside its manifest, unless release.json says."""
    path = (package.get("manifest") or {}).get("path") or ""
    return package.get("changelog") or (Path(path).parent / "CHANGELOG.md").as_posix()


@dataclass(frozen=True)
class Crate:
    """A published crate: its lints, and which ways of using it build it how."""

    name: str
    lints: dict[str, Any]
    member: bool  # of a workspace, whose profiles aren't published with it
    library: bool
    program: bool


def crates_here(repo: Repository) -> list[Crate]:
    """Each published crate: those release.json releases, and those the crate standard holds
    (conform.packages)."""
    from .conform import lints  # noqa: PLC0415
    found = []
    members = repo.cargo.get("workspace", {}).get("members", [])
    manifests = [repo.root / "Cargo.toml", *(p / "Cargo.toml" for m in members for p in sorted(repo.root.glob(m)))]
    released = {(p.get("manifest") or {}).get("path") for p in repo.packages}
    for path in dict.fromkeys(p for p in manifests if p.is_file()):
        manifest = tomllib.loads(path.read_text(encoding="utf-8"))
        package, names = manifest.get("package"), repo.config.get("published")
        if package and (path.relative_to(repo.root).as_posix() in released or (
                package["name"] in names if names is not None else package.get("publish") not in (False, []))):
            source = path.parent / "src"
            found.append(Crate(package["name"], lints(repo.root, path), path.parent != repo.root,
                               "lib" in manifest or (source / "lib.rs").is_file(),
                               "bin" in manifest or (source / "main.rs").is_file() or (source / "bin").is_dir()))
    return found
