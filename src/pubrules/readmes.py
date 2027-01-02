"""The generated sections of a package's README, in the comments pages.py explains.

- install: how to install it, from what publishes it
- minimum: the manifest that says the oldest Python, Rust or Node it runs on
- versioning: what a version says, by pubrel's rules, and where the changes are
- security: where to report a vulnerability
- licence: the licence its manifest names

A README with none of them is a person's alone. With one, a released package's has each that
something in the repository can answer; readme_start.py puts them there. A repository has a README beside its root's manifests and one beside
each package release.json releases. Links are whole addresses, since PyPI shows a README
without the repository around it. No version is in the text, so a release doesn't change it.
"""

from __future__ import annotations

import json
import tomllib
from collections.abc import Callable
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path
from typing import Any

from .page_facts import Repository, Unsaid, changelog, compares_api, crates_here, listed

README = "README.md"


@dataclass(frozen=True)
class Package:
    """What one README is made from: the manifests in its folder."""

    repo: Repository
    dir: Path

    def link(self, path: Path, text: str | None = None) -> str:
        at = path.relative_to(self.repo.root).as_posix()
        return f"[{text or f'`{at}`'}](https://github.com/{self.repo.slug}/blob/main/{at})"

    def _toml(self, name: str) -> dict[str, Any]:
        held = self.dir / name
        return tomllib.loads(held.read_text(encoding="utf-8")) if held.is_file() else {}

    @cached_property
    def python(self) -> dict[str, Any]:
        return self._toml("pyproject.toml").get("project", {})

    @cached_property
    def cargo(self) -> dict[str, Any]:
        return self._toml("Cargo.toml")

    @cached_property
    def node(self) -> dict[str, Any]:
        held = self.dir / "package.json"
        return json.loads(held.read_text(encoding="utf-8")) if held.is_file() else {}

    def crate(self, key: str) -> tuple[Any, Path]:
        """What Cargo.toml says of `key`, and the manifest that says it: its own, or the
        workspace's where it inherits it."""
        own = self.cargo.get("package", {}).get(key)
        if isinstance(own, dict) or "package" not in self.cargo:
            return (self.repo.cargo.get("workspace", {}).get("package", {}).get(key),
                    self.repo.root / "Cargo.toml")
        return own, self.dir / "Cargo.toml"

    @cached_property
    def released(self) -> dict[str, Any] | None:
        """Its entry in release.json."""
        return next((p for p in self.repo.packages if folder(self.repo, p) == self.dir), None)


def folder(repo: Repository, package: dict[str, Any]) -> Path | None:
    path = (package.get("manifest") or {}).get("path")
    return (repo.root / path).parent if path else None


def block(*lines: str) -> str:
    return "\n".join(["```sh", *lines, "```"])


def commands(names: list[str]) -> str:
    names = [f"`{n}`" for n in sorted(names)]
    return f"It installs the command{'s' if len(names) > 1 else ''} {listed(names)}."


def install_python(package: Package) -> list[str]:
    name = package.python.get("name")
    if not name or not (package.repo.config.get("wheel") or {}).get("pypi"):
        return []
    out = [f"From PyPI:\n\n{block(f'pip install {name}')}"]
    if scripts := package.python.get("scripts"):
        out.append(commands(list(scripts)))
    return out


def install_rust(package: Package) -> list[str]:
    name = package.cargo.get("package", {}).get("name")
    crate = next((c for c in crates_here(package.repo) if c.name == name), None)
    if crate is None or package.cargo["package"].get("publish") in (False, []):
        return []
    out = []
    if crate.program:
        out.append(f"The program, from crates.io:\n\n{block(f'cargo install --locked {name}')}")
        if built := (package.repo.config.get("crates") or {}).get("binaries"):
            out.append(f"Releases on GitHub also have it built for {listed([f'`{t}`' for t in built])}. "
                       "To check that this repository's workflow built the archive you downloaded:\n\n"
                       + block(f"gh attestation verify ARCHIVE --repo {package.repo.slug}"))
    if crate.library:
        out.append(f"The library, in your own crate:\n\n{block(f'cargo add {name}')}")
    return out


def install_node(package: Package) -> list[str]:
    """From a release's tag, as pubrel names it in a repository of one package."""
    if not package.node.get("name") or not package.repo.release or package.repo.release.get("packages"):
        return []
    prefix = package.repo.release.get("tag-prefix", "v")
    return ["For Node, from a release's tag on GitHub, with its version in place of `X.Y.Z`:\n\n"
            + block(f"npm install --save-exact github:{package.repo.slug}#{prefix}X.Y.Z")]


def install(package: Package) -> str:
    out = [*install_python(package), *install_rust(package), *install_node(package)]
    if not out:
        raise Unsaid("nothing beside this README is published where the rules know how to install it")
    return "\n\n".join(out)


def minimum(package: Package) -> str:
    out = []
    if package.python.get("requires-python"):
        out.append("The oldest Python version it runs on is `requires-python` in "
                   f"{package.link(package.dir / 'pyproject.toml')}.")
    rust, where = package.crate("rust-version")
    if rust:
        tested = package.repo.ci is not None and any("msrv" in jobs for jobs in package.repo.ci[1]["on"].values())
        out.append(f"The oldest Rust version it builds on is `rust-version` in {package.link(where)}."
                   + (" CI builds it on that version." if tested else ""))
    if (package.node.get("engines") or {}).get("node"):
        out.append(f"The oldest Node version it runs on is `engines.node` in {package.link(package.dir / 'package.json')}.")
    if not out:
        raise Unsaid("no manifest beside this README says the oldest version it runs on")
    return " ".join(out)


def versioning(package: Package) -> str:
    """pubrel's rules, as its README's table of categories has them."""
    if not package.repo.release:
        raise Unsaid("there is no release.json, so pubrel gives it no version")
    out = ("pubrel works out each release's version from what changed since the last one. From 1.0, a change "
           "that breaks what users rely on raises the major version, an addition the minor version and a fix "
           "the patch version. Below 1.0 each moves one place: at `0.y.z`, a break raises `y`, and anything "
           "else raises `z`.")
    if package.released is None:
        return out + " Each package has a version and a changelog of its own."
    if compares_api(package.repo, [package.released]):
        out += " CI compares the library's public API with its last release's."
    return out + f"\n\nWhat each release changed is in {package.link(package.repo.root / changelog(package.released))}."


def security(package: Package) -> str:
    page = package.repo.root / "SECURITY.md"
    if not page.is_file():
        raise Unsaid("there is no SECURITY.md to point to; `pubrules pages --start` writes one")
    return (f"Please report a vulnerability [privately](https://github.com/{package.repo.slug}/security/advisories/new), "
            f"not in a public issue. {package.link(page)} says what is checked, and what it doesn't protect against.")


def licence(package: Package) -> str:
    python = package.python.get("license")
    said = [python.get("text") if isinstance(python, dict) else python, package.crate("license")[0],
            package.node.get("license")]
    names = list(dict.fromkeys(n for n in said if n))
    if len(names) != 1:
        raise Unsaid("the manifests beside this README name "
                     + (f"different licences: {listed(names)}" if names else "no licence"))
    text = next((p for p in (package.dir / "LICENSE", package.repo.root / "LICENSE") if p.is_file()), None)
    if text is None:
        raise Unsaid("there is no LICENSE file")
    return f"Licensed under {names[0]}: see {package.link(text)}."


SECTIONS: dict[str, Callable[[Package], str]] = {
    "install": install, "minimum": minimum, "versioning": versioning, "security": security, "licence": licence,
}


def packages(repo: Repository) -> list[Package]:
    """Each folder whose README may have sections, the root first."""
    dirs = dict.fromkeys([repo.root, *(d for p in repo.packages if (d := folder(repo, p)))])
    return [Package(repo, d) for d in dirs if (d / README).is_file()]
