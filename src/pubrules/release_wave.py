"""The stages of pubrules' release-wave workflow (.github/workflows/release-wave.yml), which
`pubrules label-release` runs: the night's releases in dependency order, one approval per wave
(convergence-engine's waves.py; all-releases-waves.md, "Step 2 rewritten for runner cuts").

- `wave-plan` posts the next wave, which `pubfleet waves --next` wrote, to the engine
  (`POST /waves`, as the run's plan job). Outputs `wave` (its id) and `sha256`, which the
  summary shows so the approver sees what they approve.
- `wave-approve` posts the wave's SHA-256 from the approve job, held in the environment
  `release-wave` until a squad member approves (`POST /waves/ID/approve`). The engine reads
  each package's main and release.json itself and makes a release of each it may cut.
  Outputs `legs`, the matrix of the cut legs: one `{repository, package, release, plan_sha256}`
  per release, and `cuts` (`true` when there is one).
- `wave-take` takes a release's cut, once, from a cut leg of the same run (`GET
  /releases/ID`): written to the --hand-off file as `ask --hand-off` writes it. Outputs
  `repository` and `approved_sha` from the hand-off: the leg checks out that repository at
  that commit, never its own `GITHUB_SHA`, which is the controlplane's.
- `wave-done` waits, up to its own deadline, for each release's tag and its registry (PyPI,
  else crates.io; an npm package is installed from its tag, so its tag is enough, and a wheel
  installed from the GitHub release, its asset), and posts what it found (`POST /waves/ID/done`). A package not found in
  time is posted as not found: "not confirmed", not failed.
"""

from __future__ import annotations

import json
import re
import tomllib
import urllib.parse
from collections.abc import Callable
from typing import Any

from .engine_calls import call, took
from .service_needs import EVERY, Http, Refused, clean, retried

HEX64 = re.compile(r"[0-9a-f]{64}")
ID = re.compile(r"[A-Za-z0-9._-]{1,80}")
SHA = re.compile(r"[0-9a-f]{40}")
TOP = "### Release wave"


def plan(http: Http, engine: str, wave: Any, minutes: float) -> tuple[int, dict[str, str], str]:
    """Post the wave `pubfleet waves --next` found: (exit code, outputs, summary)."""
    rows = wave.get("packages") if isinstance(wave, dict) else None
    if not isinstance(rows, list):
        return 1, {}, f"{TOP}: not planned\n\n`pubfleet waves --next` wrote no wave.\n"
    if not rows:
        return 0, {}, f"{TOP}: nothing to release\n\nNo repository is due.\n"
    deadline = http.clock() + minutes * 60
    try:
        answer = retried(http, deadline, lambda: call(http, engine.rstrip("/"), "POST", "/waves", {"packages": rows}))
    except Refused as e:
        return 1, {}, f"{TOP}: not planned\n\n{str(e)[0].upper()}{str(e)[1:]}.\n"
    wave_id, sha = str((answer or {}).get("id", "")), str((answer or {}).get("sha256", ""))
    if answer is None or not ID.fullmatch(wave_id) or not HEX64.fullmatch(sha):
        return 1, {}, f"{TOP}: not planned\n\nThe engine did not answer with a wave.\n"
    table = "".join(f"| {clean(r.get('package', ''))} | {clean(r.get('version', ''))} | "
                    f"{clean(r.get('repository', ''))} | `{clean(str(r.get('sha', ''))[:12])}` |\n"
                    for r in answer.get("packages") or [] if isinstance(r, dict))
    return 0, {"wave": wave_id, "sha256": sha}, (
        f"{TOP} {clean(wave_id)}: waiting for approval\n\n"
        "| package | version | repository | commit |\n|---|---|---|---|\n" + table +
        f"\nWave SHA-256: `{sha}`\n\nA member of the team package-release-squad approves the environment "
        "`release-wave` on this run; each release is then signed with the approver's key.\n")


def approve(http: Http, engine: str, wave_id: str, sha256: str, minutes: float) -> tuple[int, dict[str, str], str]:
    """Post the approved wave's SHA-256: (exit code, outputs, summary). Outputs the cut legs."""
    if not ID.fullmatch(wave_id) or not HEX64.fullmatch(sha256):
        return 1, {}, f"{TOP}: not approved\n\nThis run planned no wave.\n"
    deadline = http.clock() + minutes * 60
    path = f"/waves/{urllib.parse.quote(wave_id)}/approve"
    try:
        answer = retried(http, deadline, lambda: call(http, engine.rstrip("/"), "POST", path, {"sha256": sha256}))
    except Refused as e:
        return 1, {}, f"{TOP} {clean(wave_id)}: not approved\n\n{str(e)[0].upper()}{str(e)[1:]}.\n"
    if answer is None:
        return 1, {}, f"{TOP} {clean(wave_id)}: not approved\n\nThe engine did not answer.\n"
    legs, lines = [], []
    for r in [r for r in answer.get("packages") or [] if isinstance(r, dict)]:
        release = r.get("release")
        if isinstance(release, str) and ID.fullmatch(release):
            legs.append({"repository": str(r.get("repository", "")), "package": str(r.get("package", "")),
                         "release": release, "plan_sha256": str(r.get("plan_sha256", ""))})
            lines.append(f"- {clean(r.get('package', ''))} {clean(r.get('version', ''))}: to cut, release "
                         f"{clean(release)}\n")
        else:
            why = f" ({clean(r.get('reason', ''))})" if r.get("reason") else ""
            lines.append(f"- {clean(r.get('package', ''))}: {clean(r.get('state', ''))}{why}\n")
    approver = clean(answer.get("approver", ""))
    by = f" by @{approver}" if re.fullmatch(r"[A-Za-z0-9-]+", approver) else ""
    return 0, {"legs": json.dumps(legs, separators=(",", ":")), "cuts": "true" if legs else "false"}, (
        f"{TOP} {clean(wave_id)}: approved{by}\n\n" + "".join(lines))


def take(http: Http, engine: str, release: str, hand_off: str, minutes: float) -> tuple[int, str]:
    """Take a release's cut, once, from a cut leg: (exit code, summary)."""
    if not ID.fullmatch(release):
        return 1, f"{TOP}: not cut\n\nThis leg names no release.\n"
    deadline = http.clock() + minutes * 60
    path = f"/releases/{urllib.parse.quote(release)}"
    try:
        answer = retried(http, deadline, lambda: call(http, engine.rstrip("/"), "GET", path))
    except Refused as e:
        return 1, f"{TOP}: release {clean(release)} not cut\n\n{str(e)[0].upper()}{str(e)[1:]}.\n"
    cut = (answer or {}).get("cut")
    if not isinstance(cut, dict):
        state = clean((answer or {}).get("state", "no answer"))
        return 1, (f"{TOP}: release {clean(release)} not cut\n\nThe engine handed this leg no cut "
                   f"(the release is {state}; a cut is handed once).\n")
    repository, sha = str(cut.get("repository", "")), str(cut.get("approved_sha", ""))
    if not re.fullmatch(r"[A-Za-z0-9-]+/[A-Za-z0-9._-]+", repository) or not SHA.fullmatch(sha):
        return 1, f"{TOP}: release {clean(release)} not cut\n\nThe hand-off names no repository and commit.\n"
    http.output("repository", repository)
    http.output("approved_sha", sha)
    return took(http, hand_off, {**cut, "approver": str((answer or {}).get("approver", ""))})


Lookup = Callable[[str], int]  # the HTTP status of a GET


Read = Callable[[str], "str | None"]  # a GET's body, or None when it is not there


TAG_ONLY = frozenset({"npm"})  # manifests whose release is installed from its tag, on no registry


def release_of(read: Read, base: str) -> dict[str, Any]:
    """release.json at the tag, or {} when unreadable."""
    try:
        release = json.loads(read(base + "release.json") or "{}")
    except ValueError:
        return {}
    return release if isinstance(release, dict) else {}


def manifest_of(read: Read, base: str) -> dict[str, Any]:
    """release.json's manifest block at the tag, or {} when unreadable."""
    manifest = release_of(read, base).get("manifest") or {}
    return manifest if isinstance(manifest, dict) else {}


def registry_name(read: Read, repository: str, tag: str, package: str) -> str:
    """The name the release's registry knows it by: its manifest's, at the tag, which is not
    always release.json's (pubtest is pubtestrules on PyPI); release.json's when unreadable."""
    base = f"https://raw.githubusercontent.com/{repository}/{urllib.parse.quote(tag)}/"
    manifest = manifest_of(read, base)
    sections = {"pyproject": "project", "cargo-package": "package"}
    section, path = sections.get(manifest.get("kind")), manifest.get("path")
    if section and isinstance(path, str) and ".." not in path:
        try:
            name = tomllib.loads(read(base + path) or "").get(section, {}).get("name")
        except (ValueError, AttributeError):
            name = None
        if isinstance(name, str) and name:
            return name
    return package


def tag_only(read: Read, repository: str, tag: str) -> bool:
    """Whether the release is installed from its tag alone (npm packages from GitHub, as
    release.json's `install` says), so the tag is all there is to find."""
    base = f"https://raw.githubusercontent.com/{repository}/{urllib.parse.quote(tag)}/"
    return manifest_of(read, base).get("kind") in TAG_ONLY


def release_asset(read: Read, repository: str, tag: str, version: str) -> str | None:
    """The GitHub release asset the release is installed from, when release.json's `install`
    names one (a `pip install` of a URL under the repository's releases/download/{tag}/), as
    observability's wheel is: then that asset, not a registry, is where it is out. An
    `install` naming more than one asset of the repository gives the first."""
    base = f"https://raw.githubusercontent.com/{repository}/{urllib.parse.quote(tag)}/"
    install = release_of(read, base).get("install")
    prefix = f"https://github.com/{repository}/releases/download/"
    for word in install.split() if isinstance(install, str) else []:
        if word.startswith(prefix):
            return word.replace("{tag}", tag).replace("{version}", version)
    return None


def found(lookup: Lookup, repository: str, package: str, version: str,
          read: Read | None = None) -> dict[str, Any]:
    """What is out of one release: its tag, and the registry that has its version."""
    tag = f"v{version}"
    if lookup(f"https://api.github.com/repos/{repository}/git/ref/tags/{urllib.parse.quote(tag)}") != 200:
        return {"repository": repository, "tag": tag, "registry": "none", "found": False}
    if read and tag_only(read, repository, tag):
        return {"repository": repository, "tag": tag, "registry": "tag", "found": True}
    asset = release_asset(read, repository, tag, version) if read else None
    if asset:
        return {"repository": repository, "tag": tag, "registry": "github",
                "found": lookup(asset) == 200}
    name = urllib.parse.quote(registry_name(read, repository, tag, package) if read else package)
    for registry, url in (("pypi", f"https://pypi.org/pypi/{name}/{urllib.parse.quote(version)}/json"),
                          ("crates", f"https://crates.io/api/v1/crates/{name}/{urllib.parse.quote(version)}")):
        if lookup(url) == 200:
            return {"repository": repository, "tag": tag, "registry": registry, "found": True}
    return {"repository": repository, "tag": tag, "registry": "none", "found": False}


def github_lookup(env: dict[str, str]) -> Lookup:  # pragma: no cover - the network
    """A GET's status, with the job's token for GitHub's API (GH_TOKEN) and none elsewhere."""
    from .service_needs import send  # noqa: PLC0415
    token = env.get("GH_TOKEN", "")

    def lookup(url: str) -> int:
        headers = {"Accept": "application/json", "User-Agent": "pubrules-release-wave"}
        if token and url.startswith("https://api.github.com/"):
            headers["Authorization"] = f"Bearer {token}"
        try:
            return send("GET", url, headers, None)[0]
        except OSError:
            return 0
    return lookup


def github_read() -> Read:  # pragma: no cover - the network
    """A public file's body (raw.githubusercontent.com), or None."""
    from .service_needs import send  # noqa: PLC0415

    def read(url: str) -> str | None:
        try:
            status, body = send("GET", url, {"User-Agent": "pubrules-release-wave"}, None)[:2]
        except OSError:
            return None
        return body.decode("utf-8", "replace") if status == 200 else None
    return read


def done(http: Http, lookup: Lookup, engine: str, wave_id: str, minutes: float,
         read: Read | None = None) -> tuple[int, str]:
    """Wait, up to `minutes`, for each release of the wave to be out, then post what was found:
    (exit code, summary)."""
    if not ID.fullmatch(wave_id):
        return 1, f"{TOP}: no wave to end\n"
    engine = engine.rstrip("/")
    deadline = http.clock() + minutes * 60
    path = f"/waves/{urllib.parse.quote(wave_id)}"
    try:
        wave = retried(http, deadline, lambda: call(http, engine, "GET", path))
    except Refused as e:
        return 1, f"{TOP} {clean(wave_id)}: not ended\n\n{str(e)[0].upper()}{str(e)[1:]}.\n"
    rows = [r for r in (wave or {}).get("packages") or [] if isinstance(r, dict) and r.get("release")]
    out: dict[str, dict[str, Any]] = {}
    while True:
        for r in rows:
            if not out.get(r["repository"], {}).get("found"):
                out[r["repository"]] = found(lookup, str(r["repository"]), str(r.get("package", "")),
                                             str(r.get("version", "")), read)
        if all(f["found"] for f in out.values()) or http.clock() + EVERY > deadline:
            break
        http.sleep(EVERY)
    try:
        retried(http, http.clock() + 300, lambda: call(http, engine, "POST", f"{path}/done",
                                                       {"packages": list(out.values())}))
    except Refused as e:
        return 1, f"{TOP} {clean(wave_id)}: not ended\n\n{str(e)[0].upper()}{str(e)[1:]}.\n"
    lines = "".join(f"- {clean(f['repository'])} {clean(f['tag'])}: "
                    + (f"on {f['registry']}" if f["found"] else "not confirmed in time") + "\n"
                    for f in out.values())
    return 0, f"{TOP} {clean(wave_id)}: ended\n\n" + (lines or "- nothing was released\n")
