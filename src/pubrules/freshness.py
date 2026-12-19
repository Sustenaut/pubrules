"""`pubrules bump`: keep a pub* repository on the latest pubrules, so none sits on
an old standard unnoticed. (a control plane's reusable workflow reports which pubrules each
repository pins; `pinned` here is what it, and the version guard, read.)

`pubrules bump`, run in a repository, moves it to this pubrules: the managed
files (`pubrules sync`), the lock (`pubrules lock`), and every workflow's pin of
pubrules' reusable workflows (rust-ci.yml, service-ci.yml...) and actions
(cache), to the commit of this pubrules' tag (refs.py). The nightly
workflow does this, and more, through `pubrules nightly` (nightly.py).
"""

from __future__ import annotations

import re
from pathlib import Path

from .refs import (ANY_OWNER, AT, VERSION)

# pubrules in a lock, by name (`pubrules==X`) or, as pubrules 0.48.0 and
# before pinned it, by its release wheel: one group, the version, as
# pubfleet's board reads it (PIN.findall).
PIN = re.compile(r"(?:(?<=^pubrules==)|(?<=/download/v))([0-9][^/\s\\]*)(?=/pubrules-|[\s\\]|$)", re.M)
# pubrules by name; or its release wheel, or pubkit's, which pubrules was
# called before 0.43.0.
PACKAGE_PIN = re.compile(r"^(?P<package>pubrules)==(?P<version>[0-9][^\s\\]*)", re.M)
WHEEL_PACKAGE_PIN = re.compile(r"/download/v(?P<version>[0-9][^/]*)/(?P<package>pubrules|pubkit)-")
WORKFLOW_PIN = re.compile(ANY_OWNER + r"(?P<path>pubrules/\.github/workflows/rust-ci\.yml@)"
                          + AT + VERSION)


def pinned_package(repo: Path) -> tuple[str, str] | None:
    """(the package, its version) a repository's lock pins: pubrules, or
    pubkit for a repository not yet moved past the rename."""
    lock = repo / "tests" / "requirements.lock"
    if not lock.is_file():
        return None
    text = lock.read_text(encoding="utf-8")
    m = PACKAGE_PIN.search(text) or WHEEL_PACKAGE_PIN.search(text)
    return (m["package"], m["version"]) if m else None


def pinned(repo: Path) -> str | None:
    """The pubrules version a repository's lock pins (pubkit's, before the rename)."""
    found = pinned_package(repo)
    return found[1] if found else None


