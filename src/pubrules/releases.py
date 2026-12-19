"""The releases of the packages a repository's pins name, where it pins none yet.

pubrules holds no other package's version. A repository pins each one
itself: pubrel in ci.release.pubrel (or the release workflow sync last
wrote), pubsec and pubdeploy in deploy.providers (or the launcher sync last
wrote), pubtest in tests/requirements.txt. The nightly moves each pin to the
package's latest release. Only a pin a repository does not have yet, as when
`pubrules new` or `init` starts one, or sync writes a launcher for the first
time, is read here: from the release-state file PUBRULES_RELEASES names, when
its `releases` block lists the package, otherwise from the package's latest
GitHub release.

    {"releases": {"pubrel": "0.8.0", "pubtest": "0.2.2",
                  "pubsec": {"version": "0.3.0", "sha256": "..."}}}

A version alone, or with the sha256 of its wheel (without it, the wheel is
fetched and hashed) and the wheel's file name, where its distribution is
named otherwise than its repository (pubtest's is pubtestrules):

    {"releases": {"pubtest": {"version": "0.3.1",
                              "wheel": "pubtestrules-0.3.1-py3-none-any.whl"}}}

A release the release state does not list says itself what its wheel is called.
"""

from __future__ import annotations

import functools
import json
import os
import re
import sys
from pathlib import Path

from integrations.calls import Caller, Unavailable
from integrations.clients.gh import GhRefused, gh_api

from .refs import OWNER

# The variable naming the release-state file, and the block it is read from.
STATE = "PUBRULES_RELEASES"
BLOCK = "releases"
# The packages a pin of which pubrules writes, where a repository has none.
PACKAGES = ("pubrel", "pubsec", "pubdeploy", "pubtest")
# A release's wheel. Its file is named by the distribution, which may differ
# from the repository (pubtest's is pubtestrules): wheel_url asks the release.
WHEEL = "https://github.com/{owner}/{name}/releases/download/v{version}/{file}"
RELEASE = re.compile(r"v?(?P<version>[0-9]+\.[0-9]+\.[0-9]+)")


def stated(name: str) -> dict[str, str] | None:
    """`name`'s entry in the release-state file, as {"version", "sha256"?}, or None."""
    path = os.environ.get(STATE)
    if not path:
        return None
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        sys.exit(f"pubrules: {STATE} names {path}, which cannot be read as JSON: {e}")
    block = data.get(BLOCK) if isinstance(data, dict) else None
    entry = block.get(name) if isinstance(block, dict) else None
    if entry is None:
        return None
    if isinstance(entry, str):
        entry = {"version": entry}
    if (not isinstance(entry, dict) or not isinstance(entry.get("version"), str)
            or not RELEASE.fullmatch(entry["version"])
            or not isinstance(entry.get("sha256", ""), str)
            or not isinstance(entry.get("wheel", ""), str)):
        sys.exit(f'pubrules: {path}\'s {BLOCK}.{name} must be a version, such as "1.2.3", '
                 f'or {{"version": "1.2.3", "sha256": "...", "wheel": "..."}}')
    return {**entry, "version": RELEASE.fullmatch(entry["version"])["version"]}


def version(name: str, owner: str = OWNER) -> str:
    """The release of `name` to pin: the release state's, else its latest GitHub release."""
    entry = stated(name)
    if entry is not None:
        return entry["version"]
    tag = latest_release(f"{owner}/{name}")
    m = RELEASE.fullmatch(tag or "")
    if not m:
        sys.exit(f"pubrules: no release of {name} to pin: neither {STATE}'s {BLOCK} block nor "
                 f"{owner}/{name}'s latest GitHub release names one")
    return m["version"]


def wheel_url(name: str, version: str, owner: str = OWNER) -> str:
    """The URL of release `version` of `owner/name`'s wheel. Its file: the
    release state's, where it lists that release with its wheel, else the
    one the release carries; else (neither says) `name-version-py3-none-any.whl`."""
    entry = stated(name) or {}
    file = entry.get("wheel") if entry.get("version") == version else None
    if not file:
        file = release_wheel(f"{owner}/{name}", version)
    file = file or f"{name}-{version}-py3-none-any.whl"
    return WHEEL.format(owner=owner, name=name, version=version, file=file)


def wheel(name: str, owner: str = OWNER) -> dict[str, str]:
    """`name`'s release wheel to pin, as deploy.providers lists one."""
    entry = stated(name) or {}
    at = entry.get("version") or version(name, owner)
    url = wheel_url(name, at, owner)
    sha = entry.get("sha256")
    if not sha:
        from .locking import sha256_of  # noqa: PLC0415
        sha = sha256_of(url)
    return {"distribution": name, "wheel": url, "sha256": sha}


@functools.cache
def _github() -> Caller:
    """The Caller the nightly reads other repositories' releases through, by `gh api`."""
    from .protect import github_caller  # noqa: PLC0415
    return github_caller()


def latest_release(repo: str) -> str | None:
    """The tag of `repo`'s latest release, or None when GitHub does not say."""
    try:
        found = gh_api(_github(), "GET", f"repos/{repo}/releases/latest", operation="release-read")
    except (GhRefused, Unavailable):
        return None
    tag = (found or {}).get("tag_name") if isinstance(found, dict) else None
    return tag if isinstance(tag, str) and tag else None


def release_assets(repo: str, tag: str) -> list[str] | None:
    """The file names release `tag` of `repo` carries, or None when GitHub does not say."""
    try:
        found = gh_api(_github(), "GET", f"repos/{repo}/releases/tags/{tag}", operation="release-read")
    except (GhRefused, Unavailable):
        return None
    if not isinstance(found, dict):
        return None
    return [str(a.get("name", "")) for a in found.get("assets") or [] if isinstance(a, dict)]


@functools.cache
def release_wheel(slug: str, version: str) -> str | None:
    """The file name of the pure-Python wheel release vVERSION of `slug`
    carries (`<distribution>-VERSION-py3-none-any.whl`), or None when it
    carries none or GitHub does not say. A repository's distribution may be
    named otherwise than the repository (pubtest's is pubtestrules), so the
    release itself says what its wheel is called."""
    wheels = [name for name in release_assets(slug, f"v{version}") or []
              if name.endswith(f"-{version}-py3-none-any.whl")]
    return wheels[0] if len(wheels) == 1 else None
