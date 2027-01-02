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

The file's `latest` block, by repository, says what its latest release is, for the pins of
other repositories' workflows that `pubrules pins` moves (nightly.others_by_release). A
repository listed there is not asked about at GitHub, so a run without GitHub can move them:

    {"latest": {"OWNER/REPO": {"version": "1.2.3", "commit": "the 40 characters"}}}
"""

from __future__ import annotations

import functools
import json
import os
import re
from pathlib import Path
from typing import Any

from integrations.calls import Caller, Unavailable
from integrations.clients.gh import GhRefused, gh_api

from .refs import COMMIT, OWNER
from .stopped import Bad, NoAnswer

# The variable naming the release-state file, and the block it is read from.
STATE = "PUBRULES_RELEASES"
BLOCK = "releases"
LATEST = "latest"
# The packages a pin of which pubrules writes, where a repository has none.
PACKAGES = ("pubrel", "pubsec", "pubdeploy", "pubtest")
# A release's wheel. Its file is named by the distribution, which may differ
# from the repository (pubtest's is pubtestrules): wheel_url asks the release.
WHEEL = "https://github.com/{owner}/{name}/releases/download/v{version}/{file}"
RELEASE = re.compile(r"v?(?P<version>[0-9]+\.[0-9]+\.[0-9]+)")


def _entry(block: str, name: str) -> tuple[str | None, Any]:
    """The release-state file's path, and what its `block` says of `name`; None for either."""
    path = os.environ.get(STATE)
    if not path:
        return None, None
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise Bad(f"pubrules: {STATE} names {path}, which cannot be read as JSON: {e}")
    found = data.get(block) if isinstance(data, dict) else None
    return path, found.get(name) if isinstance(found, dict) else None


def stated_latest(slug: str) -> tuple[str | None, str | None]:
    """The tag and commit of `slug`'s latest release, where the release-state file says them."""
    path, entry = _entry(LATEST, slug)
    if entry is None:
        return None, None
    if (not isinstance(entry, dict) or not RELEASE.fullmatch(str(entry.get("version")))
            or not COMMIT.fullmatch(str(entry.get("commit")))):
        raise Bad(f'pubrules: {path}\'s {LATEST}.{slug} must be {{"version": "1.2.3", "commit": "..."}}, the whole commit')
    return f"v{RELEASE.fullmatch(entry['version'])['version']}", entry["commit"]


def stated(name: str) -> dict[str, str] | None:
    """`name`'s entry in the release-state file, as {"version", "sha256"?}, or None."""
    path, entry = _entry(BLOCK, name)
    if entry is None:
        return None
    if isinstance(entry, str):
        entry = {"version": entry}
    if (not isinstance(entry, dict) or not isinstance(entry.get("version"), str)
            or not RELEASE.fullmatch(entry["version"])
            or not isinstance(entry.get("sha256", ""), str)
            or not isinstance(entry.get("wheel", ""), str)):
        raise Bad(f'pubrules: {path}\'s {BLOCK}.{name} must be a version, such as "1.2.3", '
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
        raise NoAnswer(f"pubrules: no release of {name} to pin: neither {STATE}'s {BLOCK} block nor "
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


def ready(repo: str, release: dict) -> bool:
    """Whether a release may be pinned: ours at once, another owner's once it
    is old enough (age.py), by when GitHub says it was published."""
    from . import age  # noqa: PLC0415
    return repo.split("/", 1)[0].lower() == OWNER.lower() or age.old_enough(age.moment(release.get("published_at")))


# While nightly.only holds, the versions that count as latest: by repository, in lower case, and by the
# name locks give a repository's package.
ONLY: dict[str, str] | None = None
ONLY_NAMES: dict[str, str] = {}


def latest_release(repo: str) -> str | None:
    """The tag of `repo`'s latest release, or None when GitHub does not say.
    While another owner's latest waits (`ready`), the newest before it that
    does not. Within nightly.only, what that says."""
    if ONLY is not None:
        return f"v{ONLY[repo.lower()]}" if repo.lower() in ONLY else None
    try:
        found = gh_api(_github(), "GET", f"repos/{repo}/releases/latest", operation="release-read")
    except (GhRefused, Unavailable):
        return None
    tag = (found or {}).get("tag_name") if isinstance(found, dict) else None
    if not isinstance(tag, str) or not tag:
        return None
    if ready(repo, found):
        return tag
    from . import age  # noqa: PLC0415
    age.remember("github", repo, tag, age.moment(found.get("published_at")))
    alike = [t for t in release_tags(repo) if tag_prefix(t) == tag_prefix(tag) and age.key(numbers(t)) < age.key(numbers(tag))]
    return max(alike, key=lambda t: age.key(numbers(t)), default=None)


def numbers(tag: str) -> str:
    """The version a release tag ends in, whatever is before it."""
    return tag[len(tag_prefix(tag) or ""):]


def tag_prefix(tag: str) -> str | None:
    """What a release tag has before its version: "v" of v1.2.3, "some-cli-v" of
    some-cli-v1.2.3; None for a tag that ends in no version."""
    m = re.fullmatch(r"(?P<prefix>.*?)[0-9]+\.[0-9]+\.[0-9]+", tag)
    return m["prefix"] if m else None


def latest_release_like(repo: str, tag: str) -> str | None:
    """The tag of `repo`'s latest release of the package `tag` is a release of. A
    repository that releases several packages tags each with a prefix of its own
    (publet's `v`, `pub-store-v`), and GitHub calls whichever came last the
    latest: when that one is another package's, the highest version with this
    one's prefix, or None when GitHub lists none."""
    latest = latest_release(repo)
    prefix = tag_prefix(tag)
    if latest is None or prefix is None or tag_prefix(latest) in (None, prefix):
        return latest
    if ONLY is not None:  # the version named is another package's
        return None
    alike = [t for t in release_tags(repo) if tag_prefix(t) == prefix]
    return max(alike, key=lambda t: tuple(int(n) for n in t[len(prefix):].split(".")), default=None)


def release_tags(repo: str) -> list[str]:
    """The tags of `repo`'s last hundred releases, drafts, prereleases and those
    that wait (`ready`) aside; none when GitHub does not say."""
    try:
        found = gh_api(_github(), "GET", f"repos/{repo}/releases?per_page=100", operation="release-read")
    except (GhRefused, Unavailable):
        return []
    return [r["tag_name"] for r in found if isinstance(r, dict) and isinstance(r.get("tag_name"), str)
            and not r.get("draft") and not r.get("prerelease") and ready(repo, r)] if isinstance(found, list) else []


def release_assets(repo: str, tag: str) -> dict[str, str] | None:
    """The files release `tag` of `repo` carries, each name with the sha256 GitHub
    records for it ("" where it records none), or None when GitHub does not say."""
    try:
        found = gh_api(_github(), "GET", f"repos/{repo}/releases/tags/{tag}", operation="release-read")
    except (GhRefused, Unavailable):
        return None
    if not isinstance(found, dict):
        return None
    return {str(a.get("name", "")): str(a.get("digest") or "").removeprefix("sha256:")
            if str(a.get("digest") or "").startswith("sha256:") else ""
            for a in found.get("assets") or [] if isinstance(a, dict)}


def wheel_name(slug: str, version: str) -> str | None:
    """What the package of release vVERSION of `slug` is called as locks name it: as
    its wheel is, or, where it has none, as the repository. None when GitHub does not say what it carries."""
    if release_assets(slug, f"v{version}") is None:
        return None
    file = release_wheel(slug, version)
    return re.sub(r"[-_.]+", "-", file.split("-", 1)[0] if file else slug.split("/", 1)[1]).lower()


@functools.cache
def release_files(slug: str, version: str) -> dict[str, str]:
    """release_assets of release vVERSION of `slug`, asked once; none when GitHub does not say."""
    return release_assets(slug, f"v{version}") or {}


@functools.cache
def release_wheel(slug: str, version: str) -> str | None:
    """The file name of the pure-Python wheel release vVERSION of `slug`
    carries (`<distribution>-VERSION-py3-none-any.whl`), or None when it
    carries none or GitHub does not say. A repository's distribution may be
    named otherwise than the repository (pubtest's is pubtestrules), so the
    release itself says what its wheel is called."""
    wheels = [name for name in release_files(slug, version)
              if name.endswith(f"-{version}-py3-none-any.whl")]
    return wheels[0] if len(wheels) == 1 else None


def wheel_sha256(slug: str, version: str, file: str) -> str | None:
    """The sha256 of the wheel `file` of release vVERSION of `slug`: the digest
    GitHub records for the asset, or else that of the file, downloaded (from
    PUBRULES_GIT_BASE where set, as its tags are read); None when neither says."""
    from .locking import sha256_of  # noqa: PLC0415
    digest = release_files(slug, version).get(file)
    if digest:
        return digest
    base = os.environ.get("PUBRULES_GIT_BASE", "https://github.com")
    url = f"{base if '://' in base else Path(base).as_uri()}/{slug}/releases/download/v{version}/{file}"
    try:
        return sha256_of(url)
    except OSError:
        return None


# Directories a repository's own files are never in.
NOT_OWN = ("node_modules", "target")
# A Python package pinned by another repository's release wheel, in a requirements
# file or pyproject.toml: the version is in the tag and in the file's name.
WHEEL_PIN = re.compile(r"(?P<lead>(?P<name>[A-Za-z0-9][A-Za-z0-9_.-]*)(?:\[[^\]]*\])?\s*@\s*)https://github\.com/"
                       r"(?P<owner>[A-Za-z0-9][A-Za-z0-9-]*)/(?P<repo>[A-Za-z0-9_.-]+)/releases/download/"
                       r"v(?P<version>[0-9]+\.[0-9]+\.[0-9]+)/(?P<file>[A-Za-z0-9_.+-]+\.whl)"
                       r"(?:#sha256=(?P<sha256>[0-9a-fA-F]{64}))?(?![#\w])")


def wheel_files(root: Path) -> list[Path]:
    """The files that can pin a release wheel: requirements files (*.txt, *.in
    with "requirements" in the name) and pyproject.toml, outside dot-directories,
    node_modules and target; never a lock, which follows its input, nor the
    requirements pubrules sync writes."""
    out = []
    for path in sorted(root.rglob("*")):
        rel = path.relative_to(root)
        if any(part.startswith(".") or part in NOT_OWN for part in rel.parts[:-1]) or not path.is_file():
            continue
        base = path.name
        if base == "pyproject.toml" or ("requirements" in base and base.endswith((".txt", ".in"))
                                        and base != "requirements-pubrules.txt"):
            out.append(path)
    return out


def unhashed_wheels(root: Path) -> list[str]:
    """Each release wheel pin (WHEEL_PIN) without the wheel's #sha256=, as
    "file: URL", pubrules' own aside (sync writes those): pip installs
    whatever such a URL serves. Comment lines are not pins."""
    out = []
    for path in wheel_files(root):
        rel = path.relative_to(root).as_posix()
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.lstrip().startswith("#"):
                continue
            out += [f"{rel}: {m.group(0)[len(m['lead']):]}" for m in WHEEL_PIN.finditer(line)
                    if not m["sha256"] and m["repo"].lower() != "pubrules"]
    return out
