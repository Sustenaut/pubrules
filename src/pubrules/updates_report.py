"""The workflow that reports what a pull request's new third-party versions can newly do.

pubfleet owns the report (its README, "Third-party updates") and its reusable workflow,
third-party.yml. Every repository calls it from the workflow below. `sync` writes that whole
file but for the pin: it keeps the one the file has, when that is pubfleet's own workflow at
a release's commit, and writes PIN otherwise. The nightly moves the pin to pubfleet's latest
release, as it does any other repository's workflow (nightly.OTHER_PIN), so PIN only has to
be a release that works, and a release of pubfleet needs none of pubrules.

The report blocks nothing, and is a workflow of its own for that reason: `ci / passed`
doesn't wait for it, and nor does the nightly, which knows it by its name. That name is why
`sync --check` compares the text: a renamed report would hold merges back.
"""

from __future__ import annotations

import re
import tomllib
from pathlib import Path

CALLER = ".github/workflows/third-party.yml"
# In pubfleet, CALLER is the reusable workflow itself, so the one that calls it is named otherwise.
PUBFLEET_CALLER = ".github/workflows/outside-packages.yml"
# pubfleet v0.19.2: what the caller is first written with.
PIN = "f66e0f722eef3692cf88c868fa8f31b0fd5af73c # v0.19.2"


def path(root: Path) -> str:
    """Where the repository at `root` keeps the workflow."""
    try:
        name = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))["project"]["name"]
    except (OSError, ValueError, KeyError, TypeError):
        name = None
    return PUBFLEET_CALLER if name == "pubfleet" else CALLER


def caller(root: Path, owner: str) -> tuple[str, str]:
    """The workflow's path in `root`, and its text with the pin the file has, or PIN."""
    at = path(root)
    uses = f"{owner}/pubfleet/{CALLER}@"
    have = (root / at).read_text(encoding="utf-8") if (root / at).is_file() else ""
    pinned = re.search(rf"^    uses: {re.escape(uses)}([0-9a-f]{{40}} # v[0-9]+\.[0-9]+\.[0-9]+)$", have, re.M)
    return at, ("# What each third-party version a pull request brings can do that the one it replaces\n"
                "# could not. The report is in the run's summary, for a person to read. It blocks nothing:\n"
                "# don't make it a required check. `pubrules sync` writes this file, all but the pin, which\n"
                f"# the nightly moves. https://github.com/{owner}/pubfleet#third-party-updates\n"
                "name: third-party\n\n"
                "on: pull_request\n\n"
                "permissions:\n  contents: read\n\n"
                "jobs:\n  report:\n"
                f"    uses: {uses}{pinned[1] if pinned else PIN}\n")
