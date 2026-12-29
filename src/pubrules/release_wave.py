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
- `wave-done` waits, up to its own deadline, for each release to be everywhere its configuration
  at the tag publishes it (`destinations`: the tag, the GitHub release, PyPI, crates.io), or
  for the engine to say that it failed, and
  posts what it found (`POST /waves/ID/done`). A package not found everywhere in time is posted
  as not found: "not confirmed", not failed.
"""

from __future__ import annotations

import json
import re
import tomllib
import urllib.parse
from collections.abc import Callable
from typing import Any

from . import wheel
from .engine_calls import call, took
from .service_needs import EVERY, Http, Refused, Unanswered, clean, retried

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
    outputs, lines = legs_of(answer)
    approver = clean(answer.get("approver", ""))
    by = f" by @{approver}" if re.fullmatch(r"[A-Za-z0-9-]+", approver) else ""
    return 0, outputs, f"{TOP} {clean(wave_id)}: approved{by}\n\n" + lines


def legs_of(answer: dict[str, Any]) -> tuple[dict[str, str], str]:
    """The cut legs of the wave the engine answers, as the outputs `legs` and `cuts`, and a line for each package."""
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
    return {"legs": json.dumps(legs, separators=(",", ":")), "cuts": "true" if legs else "false"}, "".join(lines)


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


SECTIONS = {"pyproject": "project", "cargo-package": "package"}  # where a manifest names its package
WHEEL_PATH = wheel.PATH


def _json(read: Read, url: str) -> dict[str, Any]:
    """A JSON object read from `url`, or {} when it is not there or not one."""
    try:
        value = json.loads(read(url) or "{}")
    except ValueError:
        return {}
    return value if isinstance(value, dict) else {}


def destinations(read: Read, repository: str, tag: str) -> tuple[list[str], str, str]:
    """Where the release at `tag` must appear, from its configuration at that tag, and the name
    it is published under there, and the manifest's kind. The tag always; then what pubrules.json's blocks publish:
    a `wheel` block puts the wheel on the GitHub release (wheel.yml), and on PyPI too with
    `"pypi": true`; a `crates` block puts the .crate on the GitHub release (crates.yml), and
    on crates.io too with `"crates_io": true`. An npm package is installed from its tag. The
    name is the manifest's (pubtest is pubtestrules on PyPI). Configuration that can't be read
    leaves the tag alone: nothing is guessed."""
    base = f"https://raw.githubusercontent.com/{repository}/{urllib.parse.quote(tag)}/"
    manifest = _json(read, base + "release.json").get("manifest") or {}
    config = _json(read, base + "pubrules.json")
    section = SECTIONS.get(manifest.get("kind")) if isinstance(manifest, dict) else None
    path = manifest.get("path") if section else None
    if not (isinstance(path, str) and ".." not in path):
        return ["tag"], "", ""
    try:
        name = tomllib.loads(read(base + path) or "").get(section, {}).get("name")
    except (ValueError, AttributeError):
        name = None
    if not (isinstance(name, str) and name):
        return ["tag"], "", ""
    if section == "project":
        block, registry = wheel_block(config, read(base + WHEEL_PATH)), "pypi"
    else:
        block, registry = config.get("crates"), "crates"
    if not isinstance(block, dict):
        return ["tag"], name, section
    upload = block.get("pypi" if registry == "pypi" else "crates_io") is True
    return ["tag", "github-release", *([registry] if upload else [])], name, section


def wheel_block(config: dict[str, Any], workflow: str | None) -> dict[str, Any] | None:
    """The wheel block a Python release goes by, as `pubrules sync` resolves it (wheel.block):
    pubrules.json's, None for `"wheel": false`; with none there, a wheel.yml at the tag makes
    the wheel (on PyPI too when it uploads there), and no wheel.yml makes none."""
    given = config.get("wheel")
    if given is not None:
        return given if isinstance(given, dict) else None
    return None if workflow is None else {"pypi": wheel.own(workflow)["pypi"]}


def asset(name: str, version: str, section: str) -> re.Pattern[str]:
    """The GitHub release asset wheel.yml or crates.yml attaches for a version: the wheel of a
    Python package (pyproject's `project`), under its normalised name, or the .crate."""
    if section == "package":
        return re.compile(re.escape(f"{name}-{version}.crate"))
    norm = re.sub(r"[-_.]+", "_", name).lower()  # PEP 427: a-b's wheel is a_b-0.4.3-...
    return re.compile(re.escape(f"{norm}-{version.replace('-', '_')}-") + r".+\.whl")


def found(lookup: Lookup, repository: str, package: str, version: str,
          read: Read) -> dict[str, Any]:
    """What is out of one release: each place its configuration publishes it to (destinations),
    and whether every one of them has it. The tag is looked for first."""
    tag, quoted = f"v{version}", urllib.parse.quote(version)
    api = f"https://api.github.com/repos/{repository}"
    if lookup(f"{api}/git/ref/tags/{urllib.parse.quote(tag)}") != 200:
        return {"repository": repository, "tag": tag, "registry": "none", "found": False}
    where, name, kind = destinations(read, repository, tag)
    missing = []
    for place in where[1:]:
        if place == "github-release":
            assets = _json(read, f"{api}/releases/tags/{urllib.parse.quote(tag)}").get("assets")
            names = [a.get("name") for a in assets if isinstance(a, dict)] if isinstance(assets, list) else []
            wanted = asset(name, version, kind)
            ok = any(isinstance(n, str) and wanted.fullmatch(n) for n in names)
        elif place == "pypi":
            ok = lookup(f"https://pypi.org/pypi/{urllib.parse.quote(name)}/{quoted}/json") == 200
        else:
            ok = lookup(f"https://crates.io/api/v1/crates/{urllib.parse.quote(name)}/{quoted}") == 200
        if not ok:
            missing.append(place)
    return {"repository": repository, "tag": tag, "registry": ", ".join(where), "found": not missing}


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


def github_read(env: dict[str, str]) -> Read:  # pragma: no cover - the network
    """A GET's body, or None: a public file (raw.githubusercontent.com), or GitHub's API with the
    job's token (GH_TOKEN)."""
    from .service_needs import send  # noqa: PLC0415
    token = env.get("GH_TOKEN", "")

    def read(url: str) -> str | None:
        headers = {"Accept": "application/json", "User-Agent": "pubrules-release-wave"}
        if token and url.startswith("https://api.github.com/"):
            headers["Authorization"] = f"Bearer {token}"
        try:
            status, body = send("GET", url, headers, None)[:2]
        except OSError:
            return None
        return body.decode("utf-8", "replace") if status == 200 else None
    return read


def _failing(wave: dict[str, Any] | None) -> set[str]:
    """The repositories whose release the engine says is over with nothing released."""
    return {str(r.get("repository")) for r in (wave or {}).get("packages") or []
            if isinstance(r, dict) and r.get("state") in ("failed", "refused")}


def _failed(http: Http, engine: str, path: str) -> set[str]:
    """`_failing` of the wave as it is now; nothing when the engine doesn't say."""
    try:
        return _failing(call(http, engine, "GET", path))
    except (Refused, Unanswered):
        return set()


def done(http: Http, lookup: Lookup, engine: str, wave_id: str, minutes: float,
         read: Read) -> tuple[int, str]:
    """Wait, up to `minutes`, for each release of the wave to be out or to have failed, then post
    what was found: (exit code, summary)."""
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
    failed = _failing(wave)
    while True:
        for r in rows:
            if not out.get(r["repository"], {}).get("found"):
                out[r["repository"]] = found(lookup, str(r["repository"]), str(r.get("package", "")),
                                             str(r.get("version", "")), read)
        if all(f["found"] or repository in failed for repository, f in out.items()) or http.clock() + EVERY > deadline:
            break
        http.sleep(EVERY)
        failed |= _failed(http, engine, path)
    try:
        retried(http, http.clock() + 300, lambda: call(http, engine, "POST", f"{path}/done",
                                                       {"packages": list(out.values())}))
    except Refused as e:
        return 1, f"{TOP} {clean(wave_id)}: not ended\n\n{str(e)[0].upper()}{str(e)[1:]}.\n"
    lines = "".join(f"- {clean(f['repository'])} {clean(f['tag'])}: "
                    + (f"on {f['registry']}" if f["found"] else "failed" if repository in failed
                       else "not confirmed in time") + "\n"
                    for repository, f in out.items())
    return 0, f"{TOP} {clean(wave_id)}: ended\n\n" + (lines or "- nothing was released\n")
