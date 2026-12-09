"""pubrules.json's `publishing` block: a project that makes signed records public.

publet owns the block and its version (`pub make-public`, publet's README,
"Making a record public"). pubrules checks that it is well formed, that the
deploy block declares each of its two tenants as a storage.tenant need with the
same `private` flag (so the walk compares them with storage's tenants.json),
and writes the workflow it implies, make-public.yml:

- on a pull request that changes the list or the files it carries, the check:
  `pub make-public --verify` from the checkout, then each link the list does not
  settle looked up in the public tenants (`integrations make-public check`);
- on a push to main, the copy: the same check again, then each listed record's
  files copied from the private tenant to the public one, published record last
  (`integrations make-public copy`).

Both call the reusable job-make-public.yml at this pubrules' release. Storage
knows the copy by the caller's path at main: the public tenant's write list and
the private tenant's read list name `github:OWNER/NAME/.github/workflows/make-public.yml@refs/heads/main`.
"""

from __future__ import annotations

import json
import re
from typing import Any

BLOCK = "publishing"
VERSION = 1
CALLER = ".github/workflows/make-public.yml"
HEADER = "# Managed by pubrules from pubrules.json's publishing block: edit that block, then run `pubrules sync`.\n"
KEYS = ("version", "tenants", "publishers", "list", "carried", "objects", "blobs", "elsewhere")
DEFAULT_LIST = "published.json"
DEFAULT_CARRIED = "published/objects"
CID = re.compile(r"pub:sha2-256:[a-z2-7]{52}")
TENANT = re.compile(r"[a-z0-9][a-z0-9-]*")


def _relative(value: Any) -> bool:
    return isinstance(value, str) and bool(value) and not value.startswith("/") and ".." not in value.split("/")


def _dirs(value: Any) -> bool:
    return isinstance(value, list) and bool(value) and all(isinstance(d, str) and d for d in value)


def problems(block: Any) -> list[str]:
    """What is wrong with a publishing block: one phrase each, none when sound."""
    if not isinstance(block, dict):
        return ["it must be an object"]
    out = []
    if block.get("version") != VERSION:
        out.append(f"version must be {VERSION}, the one publet reads")
    out += [f"{key} is not a setting; it takes {', '.join(KEYS)}" for key in sorted(set(block) - set(KEYS))]
    tenants = block.get("tenants")
    if not (isinstance(tenants, list) and len(tenants) == 2
            and all(isinstance(t, dict) and set(t) == {"name", "private"} and isinstance(t["name"], str)
                    and TENANT.fullmatch(t["name"]) and isinstance(t["private"], bool) for t in tenants)
            and sorted(t["private"] for t in tenants) == [False, True]
            and tenants[0]["name"] != tenants[1]["name"]):
        out.append('tenants is two storage tenants, {"name": "...", "private": true} where the records are '
                   'and {"name": "...", "private": false} where they are published')
    publishers = block.get("publishers")
    if not (isinstance(publishers, list) and publishers
            and all(isinstance(p, str) and CID.fullmatch(p) for p in publishers)):
        out.append("publishers is a list of key objects' identifiers (pub:sha2-256:...)")
    for key in ("list", "carried"):
        if key in block and not _relative(block[key]):
            out.append(f"{key} is a path in the repository")
    for key in ("objects", "blobs"):
        if key in block and not _dirs(block[key]):
            out.append(f"{key} is a list of directories")
    elsewhere = block.get("elsewhere")
    if elsewhere is not None and not (
            isinstance(elsewhere, list)
            and all(isinstance(e, dict) and set(e) == {"url", "objects"} and isinstance(e["url"], str)
                    and e["url"].startswith("https://") and isinstance(e["objects"], str) and e["objects"]
                    for e in elsewhere)):
        out.append('elsewhere is a list of {"url": "https://...", "objects": "..."}, a public tenant and '
                   "the directory holding a copy of its objects")
    return out


def tenants(block: dict) -> tuple[str, str]:
    """The private tenant's name and the public one's, of a sound block."""
    private = next(t["name"] for t in block["tenants"] if t["private"])
    public = next(t["name"] for t in block["tenants"] if not t["private"])
    return private, public


COPY = re.compile(rf"github:[A-Za-z0-9-]+/[A-Za-z0-9_.-]+/{re.escape(CALLER)}@refs/heads/main")


def deploy_problems(config: dict) -> list[str]:
    """What the deploy block lacks of the publishing block's tenants: each a
    storage.tenant need with the same private flag, the private one read by the
    copy workflow, the public one written by it alone."""
    block = config[BLOCK]
    needs = [n for n in (config.get("deploy") or {}).get("needs", []) if isinstance(n, dict)
             and n.get("type") == "storage.tenant"]
    out = []
    for t in block["tenants"]:
        need = next((n for n in needs if n.get("name") == t["name"]), None)
        if need is None:
            out.append(f"the deploy block declares no storage.tenant need named {t['name']}, so nothing checks "
                       f"it in storage's tenants.json")
            continue
        if need.get("private") is not t["private"]:
            out.append(f"the deploy block's storage.tenant {t['name']} must say \"private\": "
                       f"{json.dumps(t['private'])}, as the publishing block does")
        copy = f"github:OWNER/NAME/{CALLER}@refs/heads/main"
        if t["private"] and not any(isinstance(p, str) and COPY.fullmatch(p) for p in need.get("read") or []):
            out.append(f"the deploy block's storage.tenant {t['name']} must let the copy workflow read ({copy})")
        write = need.get("write") or []
        if not t["private"] and not (len(write) == 1 and isinstance(write[0], str) and COPY.fullmatch(write[0])):
            out.append(f"the deploy block's storage.tenant {t['name']} must let the copy workflow alone write "
                       f"({copy})")
    return out


def caller(config: dict[str, Any], owner: str, pin: str) -> str | None:
    """The make-public workflow sync writes where pubrules.json has a publishing
    block, or None without one. `pin` is what follows @, the release's commit and
    version."""
    block = config.get(BLOCK)
    if not isinstance(block, dict) or problems(block):
        return None
    private, _public = tenants(block)
    listed = block.get("list", DEFAULT_LIST)
    carried = block.get("carried", DEFAULT_CARRIED)
    paths = json.dumps([listed, f"{carried}/**", "pubrules.json"])
    ci = config.get("ci") or {}
    runs_on = ci.get("runs-on")
    label = runs_on if isinstance(runs_on, str) else (runs_on or {}).get("default")
    check: dict[str, str] = {"action": "check"}
    copy: dict[str, str] = {"action": "copy", "private": private}
    if label:
        check["runs-on"] = copy["runs-on"] = label
    uses = f"{owner}/pubrules/.github/workflows/job-make-public.yml@{pin}"
    return (HEADER
            + "#\n# The check runs on each pull request that changes the list of published records;\n"
            "# the copy, on main, writes what the list publishes to the public tenant. Storage\n"
            "# lets this file at main, and no other, write the public tenant and read the private one.\n"
            "name: make-public\n\n"
            "on:\n"
            f"  pull_request:\n    paths: {paths}\n"
            f"  push:\n    branches: [main]\n    paths: {paths}\n"
            "  workflow_dispatch:\n\n"
            "permissions:\n  contents: read\n\n"
            "concurrency:\n  group: make-public-${{ github.ref }}\n  cancel-in-progress: false\n\n"
            "jobs:\n"
            "  check:\n"
            "    if: github.event_name == 'pull_request'\n"
            f"    uses: {uses}\n"
            f"    with: {json.dumps(check)}\n"
            "    permissions:\n      contents: read\n      id-token: write\n"
            "  copy:\n"
            "    if: github.event_name != 'pull_request' && github.ref == 'refs/heads/main'\n"
            f"    uses: {uses}\n"
            f"    with: {json.dumps(copy)}\n"
            "    permissions:\n      contents: read\n      id-token: write\n")


def is_caller(text: str) -> bool:
    return text.startswith(HEADER)
