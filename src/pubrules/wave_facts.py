"""What `pubdep facts` says of a repository's code, added to its `pubrel ready` report.

The ready jobs of release-wave.yml and release-tier.yml run this file as it is, with the
standard library only, by the Python of pubdep's own environment (`$PUBDEP/bin/python -I
.../wave_facts.py < report > new`): pubrules at the workflow's own commit isn't installed there,
and the repository's `.venv` may hold an older one. It reads the report the job wrote on stdin,
works out which tag the packages were last released at, runs the pubdep the
workflow installed in an environment of its own (wave-facts.lock, by sha256), the one beside
the Python that runs it, and writes the report on stdout with:

- `since`: the tag pubdep compared with, or null when nothing is planned;
- `facts`: what `pubdep facts SINCE` printed, as JSON;
- `facts_error`, in place of facts, why there are none.

A package's last tag is its new tag with the new version put back to the one it comes from.
Where every planned package has one, `since` is the oldest of them (what `pubdep facts --help`
asks for). Where one has none, it is a first release, or the tag is gone: pubdep is given that
tag all the same, finds no base, and says the changes can't be known, so the ones that use it
wait. Nothing here can cost the report: whatever fails, the report is written, without facts,
and `pubfleet waves` then orders the repository by its pins.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

FORMAT = 1  # pubdep.order.FORMAT
SAID = 300  # how much of what pubdep said a report keeps


def last_tag(package: dict) -> str | None:
    """The tag `package` was last released at, by its new tag's name, or None when the report
    doesn't say enough to name it."""
    tag, new, old = package.get("tag"), package.get("to"), package.get("from")
    if not all(isinstance(one, str) and one for one in (tag, new, old)) or new not in tag:
        return None
    at = tag.rindex(new)
    return tag[:at] + old + tag[at + len(new):]


def _git(root: Path, *args: str) -> str | None:
    found = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, check=False)
    return found.stdout.strip() if found.returncode == 0 else None


def since(root: Path, ready: object) -> tuple[str | None, str]:
    """The tag to compare with, or None and why there is none."""
    packages = ready.get("packages") if isinstance(ready, dict) else None
    if not isinstance(packages, list) or not packages:
        return None, "`pubrel ready` plans no package"
    tags = [last_tag(one) if isinstance(one, dict) else None for one in packages]
    if None in tags:
        return None, "`pubrel ready` names no tag and versions for a package it plans"
    when: dict[str, int] = {}
    for tag in tags:
        stamp = _git(root, "log", "-1", "--format=%ct", f"refs/tags/{tag}^{{commit}}", "--")
        if not stamp:
            return tag, ""  # a first release, or a lost tag: pubdep says it has no base
        when[tag] = int(stamp)
    return min(tags, key=lambda tag: (when[tag], tag)), ""


def facts(root: Path, pubdep: str, tag: str, timeout: int) -> tuple[dict | None, str]:
    """What `pubdep facts TAG` printed, or None and why not."""
    try:
        ran = subprocess.run([pubdep, "facts", tag], cwd=root, capture_output=True, text=True,
                             timeout=timeout, check=False)
    except subprocess.TimeoutExpired:
        return None, f"`pubdep facts {tag}` took more than {timeout} s"
    except OSError as e:
        return None, f"`pubdep facts` can't be run: {e.strerror or e}"
    lines = [line for line in ran.stderr.splitlines() if line.strip()]
    if ran.returncode != 0:
        return None, (f"`pubdep facts {tag}` failed: " + (lines[-1].removeprefix("pubdep: ") if lines else f"exit {ran.returncode}"))[:SAID]
    try:
        found = json.loads(ran.stdout)
    except ValueError:
        return None, f"`pubdep facts {tag}` printed no JSON"
    if not isinstance(found, dict) or found.get("format") != FORMAT:
        return None, f"`pubdep facts {tag}` printed facts of another format than {FORMAT}"
    return found, ""


def add(text: str, root: Path, pubdep: str, timeout: int) -> str | None:
    """The report `text` with the facts added, or None when it can't be read."""
    try:
        report = json.loads(text)
    except ValueError as e:
        print(f"wave-facts: the report can't be read: {e}", file=sys.stderr)
        return None
    if not isinstance(report, dict):
        print("wave-facts: the report is no JSON object", file=sys.stderr)
        return None
    tag, why = since(root, report.get("ready"))
    found = None
    if tag is not None:
        found, why = facts(root, pubdep, tag, timeout)
    report.update({"since": tag, "facts": found})
    if found is None:
        report["facts_error"] = why
        print(f"wave-facts: no facts: {why}", file=sys.stderr)
    return json.dumps(report)


def main(argv: list[str] | None = None) -> int:
    """Reads the report on stdin and writes it, with the facts, on stdout; run in the repository's
    checkout by the Python of pubdep's own environment, whose `pubdep` it runs."""
    parser = argparse.ArgumentParser(prog="wave_facts.py", description=__doc__.splitlines()[0])
    parser.add_argument("--timeout", type=int, default=600, help="seconds `pubdep facts` may take")
    args = parser.parse_args(argv)
    out = add(sys.stdin.read(), Path.cwd(), str(Path(sys.executable).with_name("pubdep")), args.timeout)
    if out is None:
        return 1
    sys.stdout.write(out + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
