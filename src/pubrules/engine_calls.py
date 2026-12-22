"""The calls `pubrules label-release` makes to the convergence engine, as the run, for its
label stages (label_release.py) and its wave stages (release_wave.py)."""

from __future__ import annotations

import json
import os
from typing import Any

from .paths import confined
from .service_needs import Http, Refused, Unanswered, clean


def call(http: Http, engine: str, method: str, path: str, body: dict | None = None) -> dict[str, Any]:
    """One call to the engine, as the run: its JSON answer, or Unanswered or Refused."""
    headers = {"Authorization": f"Bearer {http.token(engine)}", "Accept": "application/json"}
    data = json.dumps(body).encode() if body is not None else None
    if data is not None:
        headers["Content-Type"] = "application/json"
    try:
        status, raw = http.send(method, engine + path, headers, data)
    except OSError as e:
        raise Unanswered(f"no answer ({type(e).__name__})") from None
    if status >= 500:
        raise Unanswered(f"the engine answered {status}")
    try:
        answer = json.loads(raw or b"{}")
    except ValueError:
        answer = {}
    if status >= 400:
        reason = answer.get("refused") if isinstance(answer, dict) else None
        raise Refused(f"the engine refused the release ({status}{', ' + clean(reason) if reason else ''})")
    if not isinstance(answer, dict) or not isinstance(answer.get("state"), str):
        raise Unanswered("the engine's answer is not a release")
    return answer


def took(http: Http, path: str, cut: dict[str, Any]) -> tuple[int, str]:
    """The cut the engine handed this run, written to `path` for the job's cut, readable by
    this user alone; its tokens masked in the log and never printed."""
    for name in ("release_token", "corpus_token"):
        if isinstance(cut.get(name), str) and cut[name]:
            http.out(f"::add-mask::{cut[name]}")
    target = confined(path, "the --hand-off file")
    descriptor = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as f:
        json.dump(cut, f)
    http.output("cut", "true")
    http.out("label-release: the engine handed this run the cut: it is cut on this runner")
    return 0, ""
