"""pubrules.json's `bitwarden` block: everything a repository says about
Bitwarden, in one place, and never a value.

pubsec owns the block and its version (pubsec's config.py and README, "The
`bitwarden` block"). pubrules checks that it is well formed, writes the
scripts it implies (./with-secrets and ./pubsec), and moves the places
earlier releases kept these settings into it:

- with-secrets.json: project, also, terraform, aliases and ci_values;
- the top-level signing_keys, each entry flattened from
  {path, bitwarden: {project, name}} to {path, project, name};
- the top-level github_app and org_secrets, unchanged;
- the top-level secrets list, as to_github.

`pubrules sync` makes that move and deletes with-secrets.json; `sync --check`
fails while either is left. pubdeploy reads the block's github_app and
to_github for the github.* needs.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from .stopped import Settings

BLOCK = "bitwarden"
VERSION = 1
OLD_FILE = "with-secrets.json"
# The top-level blocks of earlier releases, and their names in the block.
OLD_KEYS = {"signing_keys": "signing_keys", "github_app": "github_app", "secrets": "to_github",
            "org_secrets": "org_secrets"}
KEYS = ("version", "project", "also", "terraform", "aliases", "ci_values", "signing_keys", "github_app",
        "to_github", "org_secrets")
# What reads as a secret's value rather than a name: the block holds names and
# project ids only. A Bitwarden access token, a private key, GitHub and Slack
# tokens, an AWS key id, and a long run of mixed-case letters and digits.
SECRET_LIKE = (
    re.compile(r"\b0\.[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\.", re.I),
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,})"),
    re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"(?=[A-Za-z0-9+/=_]*[a-z])(?=[A-Za-z0-9+/=_]*[A-Z])(?=[A-Za-z0-9+/=_]*[0-9])[A-Za-z0-9+/=_]{32,}"),
)


def _strings(value: Any, where: str):
    """Every string in a JSON value, with where it is."""
    if isinstance(value, str):
        yield where, value
    elif isinstance(value, dict):
        for key, inner in value.items():
            yield from _strings(inner, f"{where}.{key}")
    elif isinstance(value, list):
        for i, inner in enumerate(value):
            yield from _strings(inner, f"{where}[{i}]")


def _names(value: Any) -> bool:
    return isinstance(value, list) and bool(value) and all(isinstance(n, str) and n for n in value)


def problems(block: Any) -> list[str]:
    """What is wrong with a bitwarden block: one phrase each, none when sound."""
    from .secrets_config import config_problems, signing_key_problems  # noqa: PLC0415
    if not isinstance(block, dict):
        return ["it must be an object"]
    out = []
    if block.get("version") != VERSION:
        out.append(f"version must be {VERSION}, the one pubsec reads")
    out += [f"{key} is not a setting; it takes {', '.join(KEYS)}" for key in sorted(set(block) - set(KEYS))]
    if "project" in block and not (isinstance(block["project"], str) and block["project"].strip()):
        out.append("project must be the Bitwarden project's name or id")
    also = block.get("also")
    if also is not None and not (isinstance(also, dict) and set(also) == {"project", "names"}
                                 and isinstance(also["project"], str) and also["project"] and _names(also["names"])):
        out.append('also is {"project": "...", "names": ["..."]}')
    terraform = block.get("terraform")
    if terraform is not None:
        if not isinstance(terraform, dict) or set(terraform) - {"dir", "secrets", "names_from"}:
            out.append("terraform takes dir, secrets and names_from")
        elif terraform.get("secrets", "declared") not in ("declared", "map"):
            out.append('terraform.secrets is "declared" or "map"')
        elif terraform.get("secrets") == "map" and not isinstance(terraform.get("names_from"), str):
            out.append('terraform.secrets "map" needs terraform.names_from, the file listing the names')
    aliases = block.get("aliases")
    if aliases is not None and not (isinstance(aliases, list) and all(isinstance(a, str) and a for a in aliases)):
        out.append("aliases is a list of files")
    ci_values = block.get("ci_values")
    if ci_values is not None and not (isinstance(ci_values, dict) and set(ci_values) == {"environment", "names"}
                                      and isinstance(ci_values["environment"], str) and ci_values["environment"]
                                      and _names(ci_values["names"])):
        out.append('ci_values is {"environment": "...", "names": ["..."]}')
    out += signing_key_problems(block.get("signing_keys"))
    out += config_problems(block)
    org = block.get("org_secrets")
    if org is not None and not (isinstance(org, dict) or (isinstance(org, list) and org
                                                          and all(isinstance(o, dict) for o in org))):
        out.append("org_secrets is one organization's object, or a list of them (pubsec checks the rest)")
    out += [f"{where} looks like a secret's value: the block holds Bitwarden names and project ids only"
            for where, text in _strings({k: v for k, v in block.items() if k != "version"}, BLOCK)
            if any(p.search(text) for p in SECRET_LIKE)]
    return out


def needs_project(block: dict) -> bool:
    """Whether the block names a project: then ./with-secrets reads it."""
    return isinstance(block.get("project"), str) and bool(block["project"])


def implies_pubsec(block: dict) -> bool:
    """Whether the block needs ./pubsec: a project to read, or something pubsec's
    commands write or send (signing keys, apps, values for GitHub)."""
    return needs_project(block) or any(key in block for key in ("signing_keys", "github_app", "to_github",
                                                                "org_secrets"))


def pending(root: Path, config: dict) -> list[str]:
    """What is still kept where earlier releases kept it, for `sync --check` to name."""
    out = [OLD_FILE] if (root / OLD_FILE).is_file() else []
    return out + [key for key in OLD_KEYS if key in config]


def _flattened(entry: Any) -> Any:
    """A signing_keys entry as the block takes it: {path, project, name}."""
    if isinstance(entry, dict) and isinstance(entry.get("bitwarden"), dict):
        return {**{k: v for k, v in entry.items() if k != "bitwarden"}, **entry["bitwarden"]}
    return entry


def moved(root: Path, config: dict) -> dict:
    """pubrules.json's settings with with-secrets.json's and the top-level blocks
    in the bitwarden block, where it was, or where the first of them was. Stops
    with SystemExit where the block already holds one of them with another value."""
    taken: dict[str, Any] = {}
    old = root / OLD_FILE
    if old.is_file():
        try:
            held = json.loads(old.read_text(encoding="utf-8"))
        except ValueError:
            raise Settings(f"pubrules: {OLD_FILE} is not JSON: fix it, so sync can move it into "
                           f"pubrules.json's {BLOCK} block") from None
        if not isinstance(held, dict):
            raise Settings(f"pubrules: {OLD_FILE} is not a JSON object")
        taken.update({k: v for k, v in held.items() if k != "comment"})
    for key, new in OLD_KEYS.items():
        if key in config:
            value = config[key]
            taken[new] = [_flattened(e) for e in value] if key == "signing_keys" and isinstance(value, list) else value
    block = dict(config.get(BLOCK) or {}) if isinstance(config.get(BLOCK), dict) else {}
    for key, value in taken.items():
        if key in block and block[key] != value:
            raise Settings(f"pubrules: pubrules.json's {BLOCK} block already has {key}, and another one is "
                           f"kept outside it: keep one, in the block")
        block[key] = value
    block = {"version": VERSION, **{k: v for k, v in block.items() if k != "version"}}
    out: dict[str, Any] = {}
    for key, value in config.items():
        if key in OLD_KEYS or key == BLOCK:
            if BLOCK not in out:
                out[BLOCK] = block
            continue
        out[key] = value
    out.setdefault(BLOCK, block)
    return out
