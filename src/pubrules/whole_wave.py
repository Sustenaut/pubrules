"""The stages of pubrules' whole-wave workflow (.github/workflows/whole-wave.yml) and of the tiers it
calls (release-tier.yml), which `pubrules label-release` runs: everything that was due when a person
pressed Start in the console, released tier after tier on one approval (convergence-engine's
whole_waves.py; the design is "One approval for a whole wave").

- `whole-list` reads the wave from the engine (`GET /whole-waves/ID`), checks that its list has the
  SHA-256 the run was started with, and shows it in the run's summary: what the approver approves.
- `whole-approve` posts that SHA-256 from the approve job, held in the environment `release-wave`
  until a squad member approves (`POST /whole-waves/ID/approve`). It fails unless the engine answers
  that the wave is approved.
- `tier-look` begins a tier: whether another one may be opened, and what is left of the list. Outputs
  `go` (`yes`, or `no` when the wave is over), `tier` (its number, the engine's), `repos` (the
  repositories still waiting, whose reports the tier needs) and `packages` (the whole list with what
  became of each, which `pubfleet waves --next --wave` reads). With nothing left it ends the wave.
  Its question may start an update: the packages that waited move to the versions the wave has just
  released (the engine's wave_updates.py). It waits for that, and `packages` then has each at the
  commit the wave takes now.
- `tier-plan` posts the tier pubfleet found (`POST /whole-waves/ID/tiers`), which the engine releases
  at once. Outputs `more` (`no` when this was the last), and for a tier that holds something `wave`
  (its id, which `wave-done` takes), `legs` and `cuts`, as `wave-approve` gives them.

The cut legs and the done job of a tier are release_wave.py's `wave-take` and `wave-done`.
"""

from __future__ import annotations

import hashlib
import json
import re
import urllib.parse
from collections.abc import Callable
from typing import Any

from .engine_calls import call
from .release_wave import HEX64, ID, SHA, legs_of
from .service_needs import Http, Refused, Unanswered, clean, retried

REPOSITORY = re.compile(r"[A-Za-z0-9-]+/[A-Za-z0-9._-]+")
APPROVED = ("repository", "package", "sha", "size")  # what the approval is of, in the list's SHA-256
UPDATE_MINUTES = 95.0  # the engine gives an update up after 90
PROCESS = ("name", "does", "workflow", "calls", "app")  # what is said of a process, beside the files it may touch
WHY = 300  # of a reason, as the engine keeps it: pubfleet joins every one `pubrel ready` gave
TOP = "### Release wave"
Answer = tuple[int, dict[str, str], str]  # the exit code, the step's outputs, the summary


def _path(wave_id: str, rest: str = "") -> str:
    return f"/whole-waves/{urllib.parse.quote(wave_id)}{rest}"


def _asked(http: Http, minutes: float, what: Callable[[], dict[str, Any]],
           late: str = "the engine did not answer, or does not know this run as the wave's") -> dict[str, Any]:
    """`what`, asked again for `minutes` while the engine doesn't answer, or doesn't know this run as the
    wave's yet: GitHub may list a run later than it starts its first job. Refused says why it has no answer:
    `late` when the time is up."""
    def patient() -> dict[str, Any]:
        try:
            return what()
        except Refused as e:
            if "not-your-wave" in str(e):
                raise Unanswered(str(e)) from None
            raise
    answer = retried(http, http.clock() + minutes * 60, patient)
    if answer is None:
        raise Refused(late)
    return answer


def _rows(answer: dict[str, Any]) -> list[dict[str, str]]:
    """The wave's list; Refused when the answer holds none."""
    rows = answer.get("packages")
    keys = (*APPROVED, "outcome")
    if not isinstance(rows, list) or not rows or not all(
            isinstance(r, dict) and all(isinstance(r.get(k), str) for k in keys)
            and REPOSITORY.fullmatch(r["repository"]) and SHA.fullmatch(r["sha"])
            and SHA.fullmatch(str(r.get("now") or r["sha"])) for r in rows):
        raise Refused("the engine's answer holds no list")
    return rows


def _no(title: str, why: object) -> str:
    said = clean(why)
    return f"{TOP}{title}\n\n{said[:1].upper()}{said[1:]}.\n"


def _processes(answer: dict[str, Any]) -> list[dict[str, Any]]:
    """The automated processes whose merges the wave takes too, each with what it may touch. One with a
    field _covered wouldn't show is refused: the approval would cover what nobody was shown."""
    found = answer.get("processes") or []
    if not isinstance(found, list) or not all(
            isinstance(p, dict) and all(isinstance(p.get(k), str) and p[k] for k in PROCESS)
            and all(isinstance(v, list) and v and all(isinstance(path, str) for path in v) for k, v in p.items() if k not in PROCESS)
            for p in found):
        raise Refused("the engine's answer names processes that can't be read")
    return found


def _covered(process: dict[str, Any]) -> str:
    may = "".join(f"- {clean(key)}: {', '.join(f'`{clean(path)}`' for path in paths)}\n"
                  for key, paths in process.items() if isinstance(paths, list))
    return (f"\nThe approval covers {clean(process['name'])} between the tiers too: a process that {clean(process['does'])}, once "
            f"the checks pass. `{clean(process['workflow'])}` does it with `{clean(process['calls'])}`, "
            f"{clean(process['app'])}[bot] merges it, and the engine checks that it touches nothing but this:\n\n{may}")


def list_sha256(rows: list[dict[str, str]], processes: list[dict[str, Any]]) -> str:
    """The SHA-256 of what is approved, in pubrel's canonical form, as the engine makes it: of the list,
    and of the processes where there are any."""
    listed = [{k: r[k] for k in APPROVED} for r in rows]
    approved = {"packages": listed, "processes": processes} if processes else listed
    text = json.dumps(approved, separators=(",", ":"), sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(text.encode()).hexdigest()


def listing(http: Http, engine: str, wave_id: str, sha256: str, minutes: float) -> Answer:
    """The list the run was started for, shown once its SHA-256 is the run's own."""
    if not ID.fullmatch(wave_id) or not HEX64.fullmatch(sha256):
        return 1, {}, _no(": no list", "this run was started for no wave")
    title = f" {clean(wave_id)}"
    try:
        answer = _asked(http, minutes, lambda: call(http, engine.rstrip("/"), "GET", _path(wave_id)))
        rows, processes = _rows(answer), _processes(answer)
    except Refused as e:
        return 1, {}, _no(f"{title}: no list", e)
    if list_sha256(rows, processes) != sha256:
        return 1, {}, _no(f"{title}: don't approve it", "the engine's list is not the one this run was started for")
    table = "".join(f"| {clean(r.get('tier', ''))} | {clean(r['package'])} | {clean(r.get('version', '')) or 'none'} | "
                    f"{clean(r['size'])} | {clean(r['repository'])} | `{r['sha'][:12]}` |\n" for r in rows)
    return 0, {}, (
        f"{TOP}{title}: everything one approval releases\n\n"
        "| tier | package | newest version | its changes | repository | commit |\n|---|---|---|---|---|---|\n" + table +
        f"\nList SHA-256: `{sha256}`\n\nA member of the team package-release-squad approves the environment "
        "`release-wave` on this run, once. That covers "
        f"{'this list and what is said below' if processes else 'this list'} and nothing else, for six hours: the tiers follow "
        "each other, and each release is signed with the approver's key. The tier of a package is a forecast.\n"
        + "".join(_covered(p) for p in processes))


def approve(http: Http, engine: str, wave_id: str, sha256: str, minutes: float) -> Answer:
    """Post the list's SHA-256 from the approved job; it fails unless the wave is approved then."""
    if not ID.fullmatch(wave_id) or not HEX64.fullmatch(sha256):
        return 1, {}, _no(": not approved", "this run was started for no wave")
    title = f" {clean(wave_id)}"
    try:
        answer = _asked(http, minutes, lambda: call(http, engine.rstrip("/"), "POST", _path(wave_id, "/approve"),
                                                    {"sha256": sha256}))
    except Refused as e:
        return 1, {}, _no(f"{title}: not approved", e)
    if answer["state"] != "approved":
        return 1, {}, _no(f"{title}: not approved", answer.get("why") or f"the wave is {answer['state']}")
    approver = clean(answer.get("approver", ""))
    by = f" by @{approver}" if re.fullmatch(r"[A-Za-z0-9-]+", approver) else ""
    return 0, {}, f"{TOP}{title}: approved{by}\n\nIts tiers follow each other now, with no other approval.\n"


def look(http: Http, engine: str, wave_id: str, minutes: float) -> Answer:
    """What is left of the wave, for the tier that begins. A wave with nothing left is ended."""
    if not ID.fullmatch(wave_id):
        return 1, {"go": "no"}, _no(": no tier", "this run was started for no wave")
    title, engine = f" {clean(wave_id)}", engine.rstrip("/")
    try:
        answer = _asked(http, minutes, lambda: call(http, engine, "GET", _path(wave_id)))
        if answer.get("updating") is True:
            answer = _asked(http, UPDATE_MINUTES, lambda: _updated(call(http, engine, "GET", _path(wave_id))),
                            f"its packages were still moving to the versions just released after {UPDATE_MINUTES:.0f} minutes, "
                            "or the engine stopped answering")
        rows, tier = _rows(answer), answer.get("tier")
        if type(tier) is not int:
            raise Refused("the engine's answer names no tier")
        waiting = [r["repository"] for r in rows if r["outcome"] == "waiting"]
        over = answer.get("next") is not True
        if not over and not waiting:
            answer = _asked(http, minutes, lambda: call(http, engine, "POST", _path(wave_id, "/tiers"),
                                                        {"tier": tier, "packages": [], "out": [], "held": []}))
    except Refused as e:
        return 1, {}, _no(f"{title}: no other tier", e)
    if over or not waiting:
        why = f" ({clean(answer['why'])})" if answer.get("why") else ""
        return 0, {"go": "no"}, f"{TOP}{title}: over{why}\n\n{_became(rows)}"
    packages = [{"repository": r["repository"], "package": r["package"], "sha": r.get("now") or r["sha"], "outcome": r["outcome"]}
                for r in rows]
    return 0, {"go": "yes", "tier": str(tier), "repos": json.dumps(waiting, separators=(",", ":")),
               "packages": json.dumps(packages, separators=(",", ":"))}, ""


def _updated(answer: dict[str, Any]) -> dict[str, Any]:
    """The answer, once no update is under way."""
    if answer.get("updating") is True:
        raise Unanswered("the next packages are moving to the versions just released")
    return answer


def _became(rows: list[dict[str, str]]) -> str:
    return "".join(f"- {clean(r['package'])}: {clean(r['outcome'])}{_why(r)}\n" for r in rows)


def _why(row: dict[str, Any]) -> str:
    return f" ({clean(row['why'])})" if row.get("why") else ""


def plan(http: Http, engine: str, wave_id: str, tier: int, found: Any, minutes: float) -> Answer:
    """Post the tier `pubfleet waves --next --wave` found; the engine opens it, approved already."""
    title = f" {clean(wave_id)}, tier {tier}"
    if not ID.fullmatch(wave_id) or not isinstance(found, dict) \
            or not all(isinstance(found.get(k), list) for k in ("packages", "out", "held")):
        return 1, {}, _no(f"{title}: not opened", "`pubfleet waves --next --wave` wrote no tier")
    body = {"tier": tier, "packages": found["packages"], **{
        k: [{**r, "why": str(r["why"])[:WHY]} if isinstance(r, dict) and "why" in r else r for r in found[k]] for k in ("out", "held")}}
    try:
        answer = _asked(http, minutes, lambda: call(http, engine.rstrip("/"), "POST", _path(wave_id, "/tiers"), body))
    except Refused as e:
        return 1, {}, _no(f"{title}: not opened", e)
    more = {"more": "yes" if answer.get("next") is True else "no"}
    left = "".join(f"- {clean(r.get('package', ''))}: {what}{_why(r)}\n" for key, what in (("out", "out of this wave"), ("held", "waits"))
                   for r in found[key] if isinstance(r, dict))
    opened = answer.get("opened")
    if not isinstance(opened, dict):
        why = f" ({clean(answer['why'])})" if answer.get("why") else ""
        return 0, {**more, "cuts": "false"}, f"{TOP}{title}: nothing to release{why}\n\n{left}"
    tier_id = str(opened.get("id", ""))
    if not ID.fullmatch(tier_id):
        return 1, {}, _no(f"{title}: not opened", "the engine did not answer with a tier")
    outputs, lines = legs_of(opened)
    return 0, {**more, "wave": tier_id, **outputs}, f"{TOP}{title}\n\n{lines}{left}"
