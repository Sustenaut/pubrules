"""An audit report's place and header (audit/PACKAGE-VERSION.md), and the standard it is judged against."""

from __future__ import annotations

import re

from . import standard

DIR = "audit"


FIELDS = ("package", "version", "standard", "blocking", "date", "auditor")


# What prepare and draft leave for a person: each a rule nobody has judged.
PENDING = re.compile(r"\[(?:needs review|machine-drafted[^\]]*)\]")


def current() -> str:
    """The sha256 of the standard this pubrules ships."""
    return standard.load()["sha256"]


def header(text: str) -> dict[str, str] | None:
    """The `---`-fenced header at the top of a report, or `None`."""
    m = re.match(r"---\n(.*?)\n---\n", text, re.S)
    if not m:
        return None
    fields = {}
    for line in m.group(1).splitlines():
        key, sep, value = line.partition(":")
        if sep:
            fields[key.strip()] = value.strip()
    return fields
