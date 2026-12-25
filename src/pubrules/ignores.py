"""What every repository's .gitignore must ignore, and the healing that adds it.

Local tools read secrets from `.env`: with-secrets reads its Bitwarden token
there. A repository that doesn't ignore it is one `git add -A` from committing
that token. `.venv` is the local environment, and pubrel's prepare links the
checkout's into its worktree: `.venv/` matches only a directory, so a link
went into a release commit. A suite writes `coverage/` and `.coverage`: where git
sees them, `make retest` takes the run's own files for changes. The rest of .gitignore is the repository's own,
so `sync` only mends what is missing, and `sync --check` fails while anything
is: a pattern that matches the name only as a directory (`/.venv/`) loses its
slash where it stands, and a name no line covers is appended.
"""

from __future__ import annotations

from fnmatch import fnmatchcase
from pathlib import Path

GITIGNORE = ".gitignore"
# Each name, and the comment written above it when sync adds it.
REQUIRED = {
    ".env": "Local secrets, such as the Bitwarden token ./with-secrets reads: never committed.",
    ".venv": "The local environment, a directory or a link (pubrel prepare links it into its worktree).",
    "coverage": "What the suite's runs write (make functional, links, coverage).",
    ".coverage": "Python's coverage, run by hand.",
}
DIRECTORIES = {"coverage"}  # never a link, so a pattern for directories will do
# As sync adds it, where the name alone would ignore more: a package may be called coverage.
ADDED = {"coverage": "/coverage/"}


def ignores(text: str, name: str) -> bool:
    """Whether `text`, a .gitignore, ignores the file `name` at the repository's
    root: the last pattern that matches it decides, and `!` takes it back."""
    out = False
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        negated = line.startswith("!")
        pattern = line[1:] if negated else line
        if pattern.endswith("/"):  # only directories
            if name not in DIRECTORIES:
                continue
            pattern = pattern.rstrip("/")
        pattern = pattern.removeprefix("**/").removeprefix("/")
        if fnmatchcase(name, pattern):
            out = not negated
    return out


def missing(root: Path) -> list[str]:
    path = root / GITIGNORE
    text = path.read_text(encoding="utf-8") if path.exists() else ""
    return [name for name in REQUIRED if not ignores(text, name)]


def _undirected(line: str, name: str) -> str | None:
    """`line` without its trailing slash, when it names `name` only as a
    directory (`.venv/`, `/.venv/`, `**/.venv/`); None for any other line,
    a wildcard's included."""
    stripped = line.strip()
    if stripped.startswith(("!", "#")) or not stripped.endswith("/"):
        return None
    pattern = stripped.rstrip("/")
    # Only a pattern that names the file: dropping the slash of a wildcard
    # (`*/`, `.*/`, `*env/`) would ignore far more than .venv, and undo a
    # later `!` that brings a directory back (`!.github/`).
    if any(c in pattern.removeprefix("**/") for c in "*?["):
        return None
    return pattern if pattern and ignores(pattern, name) else None


def heal(root: Path) -> list[str]:
    """Mend .gitignore for each missing name, leaving the rest as it is: a
    line that ignores it only as a directory loses its slash where it stands,
    and a name still not ignored is appended under its comment. Returns what
    it mended."""
    added = missing(root)
    if added:
        path = root / GITIGNORE
        text = path.read_text(encoding="utf-8") if path.exists() else ""
        lines = text.splitlines()
        for name in added:
            for n, line in enumerate(lines):
                if (pattern := _undirected(line, name)) is not None:
                    lines[n] = pattern
        text = "".join(f"{line}\n" for line in lines)
        appended = [name for name in added if not ignores(text, name)]
        if appended and text:
            text += "\n"
        text += "".join(f"# {REQUIRED[name]}\n{ADDED.get(name, name)}\n" for name in appended)
        path.write_text(text, encoding="utf-8")
    return added


def unignored_built(root: Path, paths: list[str]) -> list[str]:
    """The built files (pubrules.json derived) .gitignore does not ignore."""
    path = root / GITIGNORE
    text = path.read_text(encoding="utf-8") if path.exists() else ""
    return [p for p in paths if not ignores(text, p)]


def heal_built(root: Path, paths: list[str]) -> list[str]:
    """Each built file .gitignore does not ignore, appended, anchored, under one comment.
    Returns what it added."""
    added = unignored_built(root, paths)
    if added:
        path = root / GITIGNORE
        text = path.read_text(encoding="utf-8") if path.exists() else ""
        if text and not text.endswith("\n"):
            text += "\n"
        text += ("\n" if text else "") + "# Made by builds and CI (pubrules derived), never committed.\n"
        text += "".join(f"/{p}\n" for p in added)
        path.write_text(text, encoding="utf-8")
    return added
