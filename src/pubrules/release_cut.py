"""A release cut on the runner of the job the engine handed it to: what the engine's cut Job
did, run by pubrules' release workflows (release.yml's approve job, and a wave's cut legs).

    pubrules label-release cut --package P --plan SHA256 --release ID --cut FILE
                               --approval URL --approved-sha SHA --ready FILE --bundle FILE [--engine URL]

The job checked out the approved commit (with main's history and tags, and no token kept in
.git/config) and installed pubrel, cargo-deny and cargo-vet as the check job had them. Then:

1. The base corpus, at the commit the engine named, is cloned beside the checkout, with the
   corpus token the engine handed out (read only, revoked once the engine takes the cut).
2. The commit's author is the approver, as GitHub's noreply address names them.
3. `make venv` installs the repository's own pinned pubrules, which its release.json checks run,
   where the repository has a venv target (`make -n venv`); an npm package's has none.
4. Each object pub signs is signed by the engine (`POST /releases/ID/sign`, with the release's
   own token) through a PUB_SIGNER the cut writes: the approver's key never leaves the engine.
   The corpus signs as the one ML-DSA-87 key release.json enrols for the approver
   (`pubrel signer`), whose key reference the engine names (`GET /releases/ID/key`).
5. `pubrel ready --json` writes the plan the engine compares with the approved one, and
   `pubrel prepare --no-pr` makes the release commit. One package: pubrel prepare takes the
   first `--package` alone, so a cut of several is refused before anything is signed.
6. The commit is bundled on its own (`git bundle`, the release branch less its parent) for
   `label-release bundle` to hand the engine.

Each command's output goes to the log; nothing printed holds a token. The tokens stay in the
hand-off file, which the workflow removes once the cut is handed over or failed.
"""

from __future__ import annotations

import base64
import json
import subprocess
import urllib.parse
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from .service_needs import Http, clean

# The engine's hand-off names the base corpus it pins; an engine from before that names none.
CORPUS = "Sustenaut/publet-corpus"

# PUB_SIGNER: pub's request and its object on stdin, the signature (hex) on stdout.
SIGNER = """#!/bin/sh
answer=$(curl -sS --retry 3 --fail-with-body -H "Authorization: Bearer $RELEASE_TOKEN" \\
  -H 'Content-Type: application/json' --data-binary @- "$ENGINE/releases/$RELEASE/sign") \\
  || { echo "the engine refused to sign: $answer" >&2; exit 1; }
printf '%s' "$answer" | python3 -c 'import json,sys; print(json.load(sys.stdin)["signature"])'
"""

Run = Callable[..., subprocess.CompletedProcess]


class CutFailed(Exception):
    """A step of the cut failed: the release is not cut, and the engine fails it."""


def _run(command: Sequence[str], *, cwd: Path, env: dict[str, str] | None = None,
         stdout: Any = None) -> subprocess.CompletedProcess:  # pragma: no cover - the commands themselves
    return subprocess.run(list(command), cwd=cwd, env=env, stdout=stdout, check=False, text=True)


def _basic(token: str) -> str:
    return "Authorization: Basic " + base64.b64encode(f"x-access-token:{token}".encode()).decode()


def cut(*, workdir: Path, temp: Path, handed: dict[str, Any], packages: Sequence[str], plan: str,
        release: str, engine: str, approval: str, approved_sha: str, ready: Path, bundle: Path,
        http: Http, env: dict[str, str], run: Run = _run) -> str:
    """Cut the release in `workdir` and bundle its commit into `bundle`: the release branch's
    name. CutFailed names the step that failed."""
    engine = engine.rstrip("/")
    approver = str(handed.get("approver", ""))
    token, corpus_token = handed.get("release_token"), handed.get("corpus_token")
    commit = handed.get("corpus_commit")
    if not approver or not all(isinstance(x, str) and x for x in (token, corpus_token, commit)):
        raise CutFailed("the hand-off lacks the approver, a token or the corpus commit")
    corpus = str(handed.get("corpus_repository") or CORPUS)
    if len(packages) != 1:  # pubrel prepare takes the first --package alone
        raise CutFailed("a cut on a runner prepares one package; release several with `pubrel prepare` by hand")

    def step(what: str, command: Sequence[str], *, cwd: Path = workdir, extra: dict[str, str] | None = None,
             stdout: Any = None) -> subprocess.CompletedProcess:
        done = run(command, cwd=cwd, env={**env, **(extra or {})}, stdout=stdout)
        if done.returncode != 0:
            raise CutFailed(f"{what} failed (exit {done.returncode})")
        return done

    # 1. The base corpus, beside the checkout, as corpus.json names it.
    there = workdir.parent / corpus.split("/")[1]
    step("cloning the base corpus",
         ["git", "-c", f"http.https://github.com/.extraheader={_basic(corpus_token)}", "clone", "-q",
          f"https://github.com/{corpus}.git", str(there)])
    step("checking out the corpus commit", ["git", "-C", str(there), "checkout", "-q", "--detach", commit])
    # 2. The approver authors the commit.
    step("naming the author", ["git", "config", "user.name", approver])
    step("naming the author", ["git", "config", "user.email", f"{approver}@users.noreply.github.com"])
    # 3. The repository's own pinned pubrules.
    if run(["make", "-n", "venv"], cwd=workdir, env=env, stdout=subprocess.DEVNULL).returncode == 0:
        step("make venv", ["make", "venv"])
    # 4. The signer, and the key the corpus signs as.
    signer = temp / "bin" / "release-sign"
    signer.parent.mkdir(parents=True, exist_ok=True)
    signer.write_text(SIGNER, encoding="utf-8")
    signer.chmod(0o755)
    status, raw = http.send("GET", f"{engine}/releases/{urllib.parse.quote(release)}/key",
                            {"Authorization": f"Bearer {token}", "Accept": "application/json"}, None)
    try:
        key = json.loads(raw or b"{}")
    except ValueError:
        key = {}
    if status >= 300 or not isinstance(key, dict) or not isinstance(key.get("key_ref"), str):
        raise CutFailed(f"the engine named no key ({status})")
    signing = {"RELEASE_TOKEN": token, "ENGINE": engine, "RELEASE": release}
    release_json = json.loads((workdir / "release.json").read_text(encoding="utf-8"))
    config = workdir / release_json.get("corpus", "corpus") / ".publet" / "config"
    author = step("pubrel signer", ["pubrel", "signer", "--package", packages[0], approver],
                  stdout=subprocess.PIPE).stdout.strip()
    if not author:
        raise CutFailed(f"release.json enrols no key of {clean(approver)} for {clean(packages[0])}")
    config.parent.mkdir(parents=True, exist_ok=True)
    kept = [line for line in (config.read_text(encoding="utf-8").splitlines() if config.exists() else [])
            if not line.startswith(("author=", "key-ref="))]
    config.write_text("\n".join([*kept, f"author={author}", f"key-ref={key['key_ref']}"]) + "\n", encoding="utf-8")
    # 5. The plan, then the release commit.
    with ready.open("w", encoding="utf-8") as out:
        run(["pubrel", "ready", "--json"], cwd=workdir, env=dict(env), stdout=out)  # not ready: the engine says why
    named = [arg for package in packages for arg in ("--package", package)]
    step("pubrel prepare",
         ["pubrel", "prepare", "--no-pr", *named, "--approved-by", approver, "--approval", approval,
          "--approved-plan", plan, "--approved-sha", approved_sha],
         extra={**signing, "PUB_SIGNER": str(signer)})
    # 6. The commit, on its own.
    branches = step("finding the release branch",
                    ["git", "for-each-ref", "--format=%(refname:short)", "refs/heads/release/*"],
                    stdout=subprocess.PIPE).stdout.split()
    if not branches:
        raise CutFailed("pubrel prepare made no release branch")
    branch = branches[0]
    parent = step("reading the release commit's parent", ["git", "rev-parse", f"{branch}^"],
                  stdout=subprocess.PIPE).stdout.strip()
    step("bundling the release commit", ["git", "bundle", "create", str(bundle), branch, f"^{parent}"])
    http.out(f"label-release: cut {', '.join(clean(p) for p in packages)} on this runner: {clean(branch)}")
    return branch

