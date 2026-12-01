"""integrations.json follows the integrations scan a repository pins.

The scan is a reusable workflow (`OWNER/integrations/.github/workflows/scan.yml`), and
its repository owns the file's shape: a release that changes it ships a step from the
version before, and `integrations migrate` chains them. When the nightly moves the
scan's pin, it runs that release's `migrate` in the same pull request, so the new scan
reads a file of its own shape. Until UNTIL it has `migrate` also except the programs the
repository still runs outside Caller.run, which the new scan would otherwise fail on.

It runs from a checkout of the release, at the commit the pin names, with Python alone:
the scan has no dependencies. It gets none of this process's environment but PATH, HOME
and the locale, so no token of the nightly's.
"""

from __future__ import annotations

import datetime
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

from .conform import today
from .refs import ANY_OWNER, AT, VERSION

FILE = "integrations.json"
SCAN_PIN = re.compile(ANY_OWNER + r"(?P<repo>integrations)/\.github/workflows/scan\.yml@(?:" + AT + VERSION
                      + r"|(?P<other>[^\s'\"]+))")
# The last day integrations takes as the end of an exception.
UNTIL = datetime.date(2026, 12, 31)
REASON = "Not moved onto Caller.run yet, when the nightly moved the integrations scan"
TIMEOUT = 120
KEPT = ("PATH", "HOME", "LANG", "LC_ALL", "SYSTEMROOT")


def scan_pins(root: Path) -> dict[str, tuple[str, str | None] | None]:
    """Each scan the workflows call, by OWNER/integrations: the release and the commit
    it is pinned to, or None where it is pinned to no release."""
    found: dict[str, tuple[str, str | None] | None] = {}
    for path in sorted((root / ".github" / "workflows").glob("*.y*ml")):
        for m in SCAN_PIN.finditer(path.read_text(encoding="utf-8")):
            found[f"{m['owner']}/{m['repo']}"] = (m["version"], m["commit"]) if m["version"] else None
    return found


def follow(root: Path, before: dict[str, tuple[str, str | None] | None]) -> list[str]:
    """Bring integrations.json to the shape the scan now pinned reads, when its pin moved
    from `before`: what changed, one line each. Nothing where the repository has no
    integrations.json; where the release has no `migrate`, or it fails, the file stays, and
    stderr says why."""
    changes: list[str] = []
    if not (root / FILE).is_file():
        return changes
    for slug, pin in scan_pins(root).items():
        if pin is None or slug not in before or (before[slug] or ("", None))[0] == pin[0]:
            continue
        changes += migrate(root, slug, *pin)
    return changes


def migrate(root: Path, slug: str, version: str, commit: str | None) -> list[str]:
    old = (root / FILE).read_bytes()
    with tempfile.TemporaryDirectory(prefix="pubrules-integrations-") as tmp:
        tool = Path(tmp) / "integrations"
        problem = fetch(slug, version, commit, tool)
        if problem:
            return stays(f"{slug} v{version} could not be read: {problem}")
        if run(tool, root, "migrate", "--help").returncode != 0:
            return stays(f"integrations {version} has no migrate command, so there is nothing to bring it to", "note")
        until = ["--except-until", str(UNTIL), "--reason", REASON] if today() <= UNTIL else []
        done = run(tool, root, "migrate", *until)
    if done.returncode != 0:
        said = (done.stderr or done.stdout).strip().splitlines() or [f"it exited {done.returncode}"]
        (root / FILE).write_bytes(old)
        return stays(f"integrations {version} could not migrate it: {said[-1]}")
    if (root / FILE).read_bytes() == old:
        return []
    return [f"{FILE}: migrated by integrations {version}"
            + (f", with exceptions until {UNTIL} for programs run outside Caller.run" if excepted(root, old) else "")]


def excepted(root: Path, old: bytes) -> bool:
    """Whether the migration added exceptions."""
    new = json.loads((root / FILE).read_text(encoding="utf-8"))
    return new.get("outside_caller", []) != json.loads(old).get("outside_caller", [])


def stays(why: str, how: str = "warning") -> list[str]:
    print(f"pubrules: {how}: {FILE} stays as it is: {why}", file=sys.stderr)
    return []


def fetch(slug: str, version: str, commit: str | None, to: Path) -> str | None:
    """A checkout of the release at `to`; what went wrong, or None. The tag must name the
    commit the pin does."""
    remote = f"{os.environ.get('PUBRULES_GIT_BASE', 'https://github.com')}/{slug}"
    try:
        done = subprocess.run(["git", "-c", "advice.detachedHead=false", "clone", "--quiet", "--depth", "1",
                               "--branch", f"v{version}", remote, str(to)],
                              capture_output=True, text=True, timeout=TIMEOUT, check=False)
        head = subprocess.run(["git", "-C", str(to), "rev-parse", "HEAD"], capture_output=True, text=True,
                              timeout=TIMEOUT, check=False) if done.returncode == 0 else done
    except (OSError, subprocess.TimeoutExpired) as e:
        return type(e).__name__
    if head.returncode != 0:
        return (head.stderr.strip().splitlines() or ["git failed"])[-1]
    if commit and head.stdout.strip() != commit:
        return f"its tag names {head.stdout.strip()}, not the commit pinned, {commit}"
    return None


def run(tool: Path, root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    """The release's `integrations` command, run in `root`. -P keeps the repository's own
    modules off its path."""
    env = {name: os.environ[name] for name in KEPT if name in os.environ}
    argv = [sys.executable, "-P", "-m", "integrations", *args]
    try:
        return subprocess.run(argv, cwd=root, env={**env, "PYTHONPATH": str(tool / "src"), "PYTHONDONTWRITEBYTECODE": "1"},
                              capture_output=True, text=True, timeout=TIMEOUT, check=False)
    except subprocess.TimeoutExpired:
        return subprocess.CompletedProcess(argv, 1, "", f"it took longer than {TIMEOUT} s")

