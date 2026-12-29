"""Label-triggered releases: a pull request labelled `release-<package>` merges, and
pubrules' release workflow (.github/workflows/release.yml) checks the release, waits for a
member of the squad to approve it in GitHub, and asks the convergence engine to cut it.

    pubrules label-release label --pulls FILE [--release-json release.json] [--comment FILE]
    pubrules label-release plan  --ready FILE --package P [--comment FILE]
    pubrules label-release ask   --package P --plan SHA256 [--engine URL] [--minutes 60] [--hand-off FILE]
                                 [--comment FILE]
    pubrules label-release bundle --package P --release ID --cut FILE --ready FILE --bundle FILE [--engine URL]
                                 [--comment FILE]
    pubrules label-release cut   --package P --plan SHA256 --release ID --cut FILE --approval URL
                                 --approved-sha SHA --ready FILE --bundle FILE [--engine URL] [--comment FILE]

The workflow makes the GitHub calls itself (`gh api`, with the job's own token) and hands
this command what GitHub said, so each stage is a function of files and answers:

- `label` reads the pull requests GitHub lists for the merge commit
  (`GET /repos/R/commits/SHA/pulls`) and the `release-*` labels of the one merged into
  main. None: nothing to release, the step output `package` is empty. More than one, or one
  naming no package of release.json: refused, with a comment for the pull request.
- `plan` reads what `pubrel ready --json` printed on the merge commit. Ready, with the
  package in its plan: the step outputs `plan_sha256` and the comment says what is to be
  released and who may approve it. Not ready, or nothing of the package to release: refused,
  with each reason in the comment.
- `ask` runs in the job GitHub holds for the environment `release-<package>` until a member
  of the squad approves it. It asks the engine (`POST /releases`, with the run's OIDC token
  for the engine's address as audience, asked afresh for every call and masked) and polls
  `GET /releases/ID` every 15 seconds until the release ends or the time is up:
  `released` (the release pull request merged) and `verified` (an engine that cuts nothing
  yet) succeed; `refused` and `failed` fail, with the engine's reason. With `--hand-off
  FILE`, an engine that cuts on the run's own runner (convergence-engine's runner_cuts.py)
  hands the cut's tokens to the first look: they are written to FILE (mode 0600, never
  printed), the step output `cut` is `true`, and the step ends there so the job can cut.
- `cut` cuts it on this runner, as the engine's cut Job did (release_cut.py): the base
  corpus at the engine's commit, `make venv`, `pubrel prepare --no-pr` with each object
  signed by the engine, and a git bundle of the release commit.
- `bundle` posts that cut to the engine (`POST /releases/ID/bundle`, with the release's
  own token from the hand-off): the plan `pubrel ready --json` printed and the git bundle
  of the commit `pubrel prepare --no-pr` made. The engine checks it, pushes it and opens
  the release pull request; `ask` then follows the release to its end.

The `wave-*` stages are the release-wave workflow's (release_wave.py): `wave-plan`,
`wave-approve`, `wave-take` and `wave-done`. The `whole-*` and `tier-*` stages are the
whole-wave workflow's and its tiers' (whole_wave.py).

Every refusal and end writes the comment file (when one is named), which the workflow posts
on the pull request, and the job summary. Nothing printed holds an email.
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import re
import sys
import tempfile
import urllib.parse
from collections.abc import Callable
from pathlib import Path
from typing import Any

from .environments import SQUAD, packages
from .engine_calls import call, took  # noqa: F401 - the stages' calls; tests read them here
from .paths import confined
from .release_cut import CutFailed, Run, cut
from .service_needs import (
    ENGINE,
    EVERY,
    Http,
    Refused,
    actions_token,
    clean,
    retried,
    said,
    send,
)

LABEL = re.compile(r"release-(?P<package>[A-Za-z0-9][A-Za-z0-9._-]*)")
WAITING = ("verifying", "cutting", "merging")
ENDS = {"released": 0, "verified": 0, "refused": 1, "failed": 1}
SAID = {"verifying": "the engine is verifying the approval",
        "verified": "verified: this engine cuts no releases yet",
        "cutting": "the engine is cutting the release",
        "merging": "the release pull request is open, waiting for its checks to merge it",
        "released": "released",
        "refused": "refused",
        "failed": "failed"}
TOP = "### Release"
BUNDLE_SECONDS = 300.0  # the engine checks the cut, pushes it and opens its pull request before it answers


def merged_pull(pulls: Any, sha: str) -> dict[str, Any] | None:
    """The pull request the commit `sha` merged: the one GitHub lists for it whose merge
    commit it is, else the only merged one listed."""
    merged = [p for p in pulls or [] if isinstance(p, dict) and p.get("merged_at")]
    exact = [p for p in merged if p.get("merge_commit_sha") == sha]
    if exact:
        return exact[0]
    return merged[0] if len(merged) == 1 else None


def label(pulls: Any, sha: str, release_json: dict[str, Any]) -> tuple[int, dict[str, str], str]:
    """The pull request's release label: (exit code, step outputs, comment). Outputs `pr` and
    `package`; an empty `package` when there is nothing to release."""
    pull = merged_pull(pulls, sha)
    if pull is None:
        return 0, {"pr": "", "package": ""}, ""
    number = str(pull.get("number", ""))
    names = sorted({str(l.get("name")) for l in pull.get("labels") or [] if isinstance(l, dict)
                    and LABEL.fullmatch(str(l.get("name", "")))})
    if not names:
        return 0, {"pr": number, "package": ""}, ""
    if len(names) > 1:
        return 1, {"pr": number, "package": ""}, (
            f"{TOP}: not released\n\nThis pull request has {len(names)} release labels "
            f"({', '.join(f'`{clean(n)}`' for n in names)}). A merge releases one package: keep one label "
            "and release the others from pull requests of their own.\n")
    package = LABEL.fullmatch(names[0])["package"]
    known = packages(release_json)
    if package not in known:
        return 1, {"pr": number, "package": ""}, (
            f"{TOP}: not released\n\n`{clean(names[0])}` names no package of release.json "
            f"(it lists {', '.join(f'`{clean(k)}`' for k in known) or 'none'}).\n")
    return 0, {"pr": number, "package": package}, ""


def plan(ready: Any, package: str, owner: str = "", pubrel: str = "") -> tuple[int, dict[str, str], str]:
    """What `pubrel ready --json` said, for the package the label names: (exit code, step
    outputs, comment). Outputs `plan_sha256` when it is ready."""
    if not isinstance(ready, dict):
        return 1, {}, f"{TOP} of {clean(package)}: not ready\n\n`pubrel ready` printed no report.\n"
    failures = [f for f in ready.get("failures") or [] if isinstance(f, dict)]
    planned = [p for p in ready.get("packages") or [] if isinstance(p, dict)]
    mine = next((p for p in planned if p.get("name") == package), None)
    sha = str(ready.get("plan_sha256") or "")
    if failures or not ready.get("ready"):
        lines = "".join(f"- not ready: {said(f.get('reason', ''))}"
                        + (f"\n  ```\n  {said(f.get('detail', ''))}\n  ```" if f.get("detail") else "") + "\n"
                        for f in failures) or "- not ready\n"
        return 1, {}, f"{TOP} of {clean(package)}: not ready\n\n{lines}"
    if mine is None:
        return 1, {}, (f"{TOP} of {clean(package)}: not ready\n\n- not ready: nothing of {clean(package)} "
                       "to release (no change recorded since its last release)\n")
    if not re.fullmatch(r"[0-9a-f]{64}", sha):
        return 1, {}, f"{TOP} of {clean(package)}: not ready\n\n`pubrel ready` printed no plan SHA-256.\n"
    rows = "".join(f"- {clean(r.get('category', ''))}: {said(r.get('change', ''))}\n"
                   for r in mine.get("rows") or [] if isinstance(r, dict))
    others = [clean(p.get("name", "")) for p in planned if p is not mine]
    squad = f"@{owner}/{SQUAD}" if owner else f"the team {SQUAD}"
    return 0, {"plan_sha256": sha}, (
        f"{TOP} of {clean(package)} {clean(mine.get('from', ''))} \u2192 {clean(mine.get('to', ''))}: "
        "waiting for approval\n\n"
        f"{rows}\n"
        + (f"The plan also holds {', '.join(others)}, which this label does not release.\n\n" if others else "")
        + f"Plan SHA-256: `{sha}`" + (f", from {clean(pubrel)}" if pubrel else "") + "\n\n"
        f"A member of {squad} approves the environment `release-{clean(package)}` on this release's run. "
        "The release is then signed with the approver's key. A release of several packages at once "
        "is still prepared on a laptop with `pubrel prepare`.\n")


def ask(http: Http, engine: str, package: str, plan_sha256: str, minutes: float,
        hand_off: str = "") -> tuple[int, str]:
    """Ask the engine to cut the approved release, and follow it until it ends or the time is
    up: (exit code, comment). With `hand_off`, a cut the engine hands this run is written
    there, and the run stops following it: (0, "")."""
    engine = engine.rstrip("/")
    deadline = http.clock() + minutes * 60
    body = {"package": package, "plan_sha256": plan_sha256}
    try:
        answer = retried(http, deadline, lambda: call(http, engine, "POST", "/releases", body))
    except Refused as e:
        http.out(f"label-release: {e}")
        return 1, f"{TOP} of {clean(package)}: not cut\n\n{str(e)[0].upper()}{str(e)[1:]}.\n"
    if answer is None:
        return 1, f"{TOP} of {clean(package)}: not cut\n\nThe engine did not answer.\n"
    release = clean(answer.get("id", ""))
    http.out(f"label-release: asked the engine to cut {package}: release {release}")
    http.output("release", release)
    seen: list[str] = []
    while True:
        cut = answer.get("cut")
        if hand_off and isinstance(cut, dict):
            return took(http, hand_off, {**cut, "approver": str(answer.get("approver", ""))})
        state = str(answer.get("state", ""))
        if state not in seen:
            seen.append(state)
            http.out(f"label-release: {SAID.get(state, clean(state))}")
        if state in ENDS:
            return ended(package, answer)
        if http.clock() + EVERY > deadline:
            # The engine cuts the release whether or not the run still waits.
            http.out(f"::notice title=Still {clean(state)}::the run stopped waiting; the engine goes on")
            return 0, (f"{TOP} of {clean(package)}: still {SAID.get(state, clean(state))}\n\n"
                       f"The run stopped waiting; the engine goes on with release {release}.\n")
        http.sleep(EVERY)
        try:
            later = retried(http, deadline,
                            lambda: call(http, engine, "GET", f"/releases/{urllib.parse.quote(release)}"))
        except Refused as e:
            http.out(f"label-release: {e}")
            return 1, f"{TOP} of {clean(package)}: unknown\n\nThe engine stopped answering this run: {e}.\n"
        if later is not None:
            answer = later


def bundle(http: Http, engine: str, package: str, release: str, cut: Any, ready: Any,
           data: bytes) -> tuple[int, str]:
    """Post the cut this run made to the engine, with the release's own token: (exit code,
    comment). One try: a cut the engine took is not taken twice."""
    token = cut.get("release_token") if isinstance(cut, dict) else None
    plan_ = ready.get("packages") if isinstance(ready, dict) else None
    if not isinstance(token, str) or not token or not isinstance(plan_, list) or not data:
        return 1, f"{TOP} of {clean(package)}: not cut\n\nThis run had no cut, plan or bundle to hand the engine.\n"
    body = json.dumps({"plan": plan_, "bundle": base64.b64encode(data).decode()}).encode()
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/json", "Content-Type": "application/json"}
    try:
        status, raw = http.send("POST", f"{engine.rstrip('/')}/releases/{urllib.parse.quote(release)}/bundle",
                                headers, body)
    except OSError as e:
        return 1, f"{TOP} of {clean(package)}: not cut\n\nThe engine did not answer ({type(e).__name__}).\n"
    try:
        answer = json.loads(raw or b"{}")
    except ValueError:
        answer = {}
    answer = answer if isinstance(answer, dict) else {}
    if status >= 300:
        reason = clean(answer.get("refused") or "")
        return 1, (f"{TOP} of {clean(package)}: not cut\n\n"
                   f"The engine refused the cut ({status}{', ' + reason if reason else ''}).\n")
    pr = answer.get("pr")
    http.out(f"label-release: the engine took the cut{f': pull request {pr}' if isinstance(pr, int) else ''}")
    return 0, ""


def ended(package: str, answer: dict[str, Any]) -> tuple[int, str]:
    state = str(answer["state"])
    approver = clean(answer.get("approver", ""))
    by = f", approved by @{approver}" if approver and re.fullmatch(r"[A-Za-z0-9-]+", approver) else ""
    pr = answer.get("pr")
    repo = clean(answer.get("repository", ""))
    link = (f" in https://github.com/{repo}/pull/{pr}" if isinstance(pr, int) and pr > 0
            and re.fullmatch(r"[A-Za-z0-9-]+/[A-Za-z0-9._-]+", repo) else "")
    if state == "released":
        return 0, f"{TOP} of {clean(package)}: released{by}{link}.\n"
    if state == "verified":
        note = said(answer.get("note", ""))
        return 0, f"{TOP} of {clean(package)}: verified{by}, not cut.\n\n{note}\n"
    reason = said(answer.get("reason", ""))
    return 1, f"{TOP} of {clean(package)}: {state}{by}{link}\n\nThe engine's reason: {reason or 'none given'}.\n"


def _read_json(path: str, what: str) -> Any:
    """The JSON of `path`, which must lie in the working or a temporary directory, or None."""
    try:
        return json.loads(confined(path, what).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def main(argv: list[str], env: dict[str, str] | None = None,
         http: Http | None = None, run: Run | None = None, lookup: Callable[[str], int] | None = None,
         read: Callable[[str], str | None] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="pubrules label-release", description=__doc__.split("\n")[0])
    stages = parser.add_subparsers(dest="stage", required=True)
    one = stages.add_parser("label", help="the merged pull request's release label")
    one.add_argument("--pulls", required=True, help="GitHub's pull requests of the commit, as JSON")
    one.add_argument("--sha", default="", help="the merge commit (GITHUB_SHA)")
    one.add_argument("--release-json", default="release.json")
    two = stages.add_parser("plan", help="what `pubrel ready --json` said")
    two.add_argument("--ready", required=True)
    two.add_argument("--package", required=True)
    two.add_argument("--pubrel", default="", help="the pubrel that printed it, as `pubrel --version` says")
    three = stages.add_parser("ask", help="ask the engine to cut the approved release, and wait")
    three.add_argument("--package", required=True)
    three.add_argument("--plan", required=True, help="the plan's SHA-256 the check job printed")
    three.add_argument("--engine", default=ENGINE)
    three.add_argument("--minutes", type=float, default=60.0)
    three.add_argument("--hand-off", default="", help="write a cut the engine hands this run here, and stop")
    four = stages.add_parser("bundle", help="hand the engine the cut this run made")
    four.add_argument("--package", required=True)
    four.add_argument("--release", required=True, help="the release's id, the ask step's output")
    four.add_argument("--cut", required=True, help="the file the ask step wrote with --hand-off")
    four.add_argument("--ready", required=True, help="what `pubrel ready --json` printed")
    four.add_argument("--bundle", required=True, help="the git bundle of the release commit")
    four.add_argument("--engine", default=ENGINE)
    five = stages.add_parser("cut", help="cut the release the engine handed this run, on this runner")
    five.add_argument("--package", required=True, action="append", help="a package to cut; repeat for several")
    five.add_argument("--plan", required=True, help="the approved plan's SHA-256")
    five.add_argument("--release", required=True, help="the release's id, the ask step's output")
    five.add_argument("--cut", required=True, help="the file the ask step wrote with --hand-off")
    five.add_argument("--approval", required=True, help="the approving run's address")
    five.add_argument("--approved-sha", required=True, help="the approved commit")
    five.add_argument("--ready", required=True, help="write what `pubrel ready --json` prints here")
    five.add_argument("--bundle", required=True, help="write the git bundle of the release commit here")
    five.add_argument("--engine", default=ENGINE)
    six = stages.add_parser("wave-plan", help="post the next wave to the engine (release-wave.yml)")
    six.add_argument("--wave", required=True, help="the wave `pubfleet waves --next` wrote")
    seven = stages.add_parser("wave-approve", help="post the approved wave's SHA-256 (release-wave.yml)")
    seven.add_argument("--wave", required=True, help="the wave's id, the plan job's output")
    seven.add_argument("--sha256", required=True, help="the wave's SHA-256, the plan job's output")
    eight = stages.add_parser("wave-take", help="take a release's cut, once, in a cut leg (release-wave.yml)")
    eight.add_argument("--release", required=True, help="the release's id, from the approve job's legs")
    eight.add_argument("--hand-off", required=True, help="write the cut here")
    nine = stages.add_parser("wave-done", help="wait for the wave's tags and registries, and post them")
    nine.add_argument("--wave", required=True, help="the wave's id, the plan job's output")
    ten = stages.add_parser("whole-list", help="show the list one approval releases (whole-wave.yml)")
    eleven = stages.add_parser("whole-approve", help="post the approved list's SHA-256 (whole-wave.yml)")
    for each in (ten, eleven):
        each.add_argument("--sha256", required=True, help="the list's SHA-256, the run's input")
    twelve = stages.add_parser("tier-look", help="what is left of the wave, for its next tier (release-tier.yml)")
    thirteen = stages.add_parser("tier-plan", help="open the wave's next tier (release-tier.yml)")
    thirteen.add_argument("--tier", required=True, type=int, help="its number, the look job's output")
    thirteen.add_argument("--found", required=True, help="the tier `pubfleet waves --next --wave` wrote")
    whole = (ten, eleven, twelve, thirteen)
    for each in whole:
        each.add_argument("--wave", required=True, help="the whole wave's id, the run's input")
    for each in (six, seven, eight, nine, *whole):
        each.add_argument("--engine", default=ENGINE)
        each.add_argument("--minutes", type=float, default=30.0)
    for each in (one, two, three, four, five, six, seven, eight, nine, *whole):
        each.add_argument("--comment", default="", help="write the pull request's comment here")
    args = parser.parse_args(argv)
    env = dict(os.environ) if env is None else env

    def appender(path: str | None) -> Callable[[str], None]:
        def write(text: str) -> None:
            if path:
                with open(path, "a", encoding="utf-8") as f:
                    f.write(text + "\n")
        return write
    summary, output = appender(env.get("GITHUB_STEP_SUMMARY")), appender(env.get("GITHUB_OUTPUT"))

    if args.stage == "label":
        release_json = _read_json(args.release_json, "the --release-json file")
        if not isinstance(release_json, dict):
            print(f"label-release: no {args.release_json} to read the packages from")
            return 1
        code, outputs, comment = label(_read_json(args.pulls, "the --pulls file"), args.sha or env.get("GITHUB_SHA", ""), release_json)
    elif args.stage == "plan":
        code, outputs, comment = plan(_read_json(args.ready, "the --ready file"), args.package,
                                      env.get("GITHUB_REPOSITORY_OWNER", ""), args.pubrel)
    elif args.stage == "cut":
        handed = _read_json(args.cut, "the --cut file")
        try:
            if not isinstance(handed, dict):
                raise CutFailed("this run holds no hand-off")
            cut(workdir=Path.cwd(), temp=Path(env.get("RUNNER_TEMP") or tempfile.gettempdir()), handed=handed,
                packages=args.package, plan=args.plan, release=args.release, engine=args.engine,
                approval=args.approval, approved_sha=args.approved_sha,
                ready=confined(args.ready, "the --ready file"), bundle=confined(args.bundle, "the --bundle file"),
                http=http or Http(send=send, token=lambda _audience: ""), env=env, **({"run": run} if run else {}))
            code, comment = 0, ""
        except CutFailed as e:
            print(f"label-release: {e}")
            code = 1
            comment = f"{TOP} of {clean(', '.join(args.package))}: not cut\n\nThe cut on this runner stopped: {e}.\n"
        outputs = {}
    elif args.stage.startswith(("wave-", "whole-", "tier-")):
        from . import release_wave, whole_wave  # noqa: PLC0415
        if http is None:  # pragma: no cover - the network
            http = Http(send=send, token=actions_token(env))
        http.output = lambda name, value: output(f"{name}={value}")
        outputs = {}
        if args.stage == "wave-plan":
            code, outputs, comment = release_wave.plan(http, args.engine, _read_json(args.wave, "the --wave file"),
                                                       args.minutes)
        elif args.stage == "wave-approve":
            code, outputs, comment = release_wave.approve(http, args.engine, args.wave, args.sha256, args.minutes)
        elif args.stage in ("whole-list", "whole-approve"):
            stage = whole_wave.listing if args.stage == "whole-list" else whole_wave.approve
            code, outputs, comment = stage(http, args.engine, args.wave, args.sha256, args.minutes)
        elif args.stage == "tier-look":
            code, outputs, comment = whole_wave.look(http, args.engine, args.wave, args.minutes)
        elif args.stage == "tier-plan":
            code, outputs, comment = whole_wave.plan(http, args.engine, args.wave, args.tier,
                                                     _read_json(args.found, "the --found file"), args.minutes)
        elif args.stage == "wave-take":
            code, comment = release_wave.take(http, args.engine, args.release, args.hand_off, args.minutes)
        else:
            code, comment = release_wave.done(http, lookup or release_wave.github_lookup(env), args.engine,
                                              args.wave, args.minutes,
                                              read or release_wave.github_read(env))
    elif args.stage == "bundle":
        if http is None:  # pragma: no cover - the network: the engine checks, pushes and opens before it answers
            http = Http(send=lambda *call: send(*call, timeout=BUNDLE_SECONDS), token=lambda _audience: "")
        data = confined(args.bundle, "the --bundle file")
        code, comment = bundle(http, args.engine, args.package, args.release, _read_json(args.cut, "the --cut file"),
                               _read_json(args.ready, "the --ready file"), data.read_bytes() if data.is_file() else b"")
        outputs = {}
    else:
        if http is None:  # pragma: no cover - the network
            http = Http(send=send, token=actions_token(env))
        http.output = lambda name, value: output(f"{name}={value}")
        code, comment = ask(http, args.engine, args.package, args.plan, args.minutes, args.hand_off)
        outputs = {}
    for name, value in outputs.items():
        output(f"{name}={value}")
    if comment:
        print(comment)
        summary(comment)
        if args.comment:
            confined(args.comment, "the --comment file").write_text(comment, encoding="utf-8")
    return code


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main(sys.argv[1:]))
