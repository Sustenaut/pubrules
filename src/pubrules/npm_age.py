"""npm run so that it can choose no version that still waits (age.py).

npm asks its registry which versions a package has. For the length of one
command, pubrules answers in the registry's place, on this machine only, with
the versions that wait left out, so npm resolves the rest as it always does:
the newest old enough within each range, for what a package brings along too.
The packages themselves still come from the registry: the lock keeps its
addresses and hashes. Then the lock npm made is read, and put back as it was
if a version that waits is in it all the same, or is missing from it: npm leaves
an optional dependency it can't find out of the lock without a word, and a
package's platform builds are optional dependencies published with it.
"""

from __future__ import annotations

import contextlib
import http.server
import json
import os
import re
import subprocess
import sys
import threading
import urllib.error
import urllib.parse
from collections.abc import Callable, Iterator
from pathlib import Path

from . import age
from .refs import OWNER

# How `aged` begins the reason when npm itself stopped.
FAILED = "npm failed"
# Where a lock says a package comes from, when that is a git repository of ours.
OUR_GIT = re.compile(rf"git\+(?:ssh|https)://(?:git@)?github\.com/{OWNER}/", re.I)


def versions(lock: Path) -> dict[str, set[str]]:
    """Package -> the versions package-lock.json has of it. An alias is read
    by the name of the package it stands for. Those from our own git
    repositories are left out: they don't come from npm's registry."""
    found: dict[str, set[str]] = {}
    for where, entry in json.loads(lock.read_text(encoding="utf-8")).get("packages", {}).items():
        if "node_modules/" in where and "version" in entry and not entry.get("link") \
                and not OUR_GIT.match(str(entry.get("resolved", ""))):
            name = entry.get("name") or where.rsplit("node_modules/", 1)[1]
            found.setdefault(name, set()).add(entry["version"])
    return found


def missing(lock: Path) -> dict[tuple[str, str], str]:
    """The optional dependencies a package in the lock names and the lock does
    not hold: (the package with its version, the dependency) -> the range asked for."""
    packages = json.loads(lock.read_text(encoding="utf-8")).get("packages", {})
    out = {}
    for where, entry in packages.items():
        for name, wanted in entry.get("optionalDependencies", {}).items():
            at = where
            while f"{at}/node_modules/{name}".lstrip("/") not in packages:
                if not at:
                    out[(f"{where.rsplit('node_modules/', 1)[-1]} {entry.get('version', '')}".strip(), name)] = wanted
                    break
                at = at.rpartition("node_modules/")[0].rstrip("/")
    return out


def without(page: dict, hidden: set[str]) -> dict:
    """A registry's page of a package with the `hidden` versions left out. A
    tag that named one of them goes, and `latest` moves to the newest left."""
    left = {v: m for v, m in page.get("versions", {}).items() if v not in hidden}
    tags = {t: v for t, v in page.get("dist-tags", {}).items() if v in left}
    if left and "latest" not in tags:
        stable = [v for v in left if age.STABLE.fullmatch(v)]
        was = page.get("dist-tags", {}).get("latest")
        under = [v for v in stable if was and age.key(v) < age.key(was)]
        tags["latest"] = max(under or stable or left, key=age.key)
    return {**page, "versions": left, "dist-tags": tags}


class Page(http.server.BaseHTTPRequestHandler):
    """One package's page, without what waits."""

    hidden: Callable[[str], set[str]]

    def do_GET(self) -> None:  # noqa: N802 - http.server's name
        asked = urllib.parse.unquote(self.path.split("?", 1)[0])
        if "/-/" in asked:
            # A tarball, which npm opens for what a package bundles: the registry's own.
            self.send_response(302)
            self.send_header("Location", age.npm_registry() + urllib.parse.quote(asked, safe="/@"))
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        name = asked.lstrip("/")
        try:
            page = json.loads(age.read(f"{age.npm_registry()}/{urllib.parse.quote(name, safe='@')}",
                                       self.headers.get("Accept", "application/json")))
            body, code = json.dumps(without(page, self.hidden(name))).encode(), 200
        except urllib.error.HTTPError as e:
            body, code = b"{}", e.code
        except (OSError, ValueError, AttributeError):
            body, code = b"{}", 502
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_: object) -> None:
        """Nothing: npm says what it could not find."""


@contextlib.contextmanager
def registry(hidden: Callable[[str], set[str]]) -> Iterator[None]:
    """npm's registry, for the commands run inside: the real one's pages without what is `hidden`."""
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), type("Filtered", (Page,), {"hidden": staticmethod(hidden)}))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    name = "npm_config_registry"
    before = os.environ.get(name)
    os.environ[name] = f"http://127.0.0.1:{server.server_address[1]}/"
    try:
        yield
    finally:
        if before is None:
            del os.environ[name]
        else:
            os.environ[name] = before
        server.shutdown()
        server.server_close()


def aged(lock: Path, fixes: Callable[[str, set[str]], set[str]],
         run: Callable[[], subprocess.CompletedProcess]) -> str:
    """`run`, an npm command that writes `lock`, with the versions that wait
    out of its reach. `fixes` says which are security fixes for the versions
    locked of a package, whose wait is shorter. Empty when all went well. When
    npm fails, or its lock has a version that waits or lacks an optional one
    that does, the lock and package.json are put back, and why is said and returned."""
    saved = {p: p.read_bytes() for p in (lock, lock.parent / "package.json") if p.is_file()}
    had, lacked = versions(lock), missing(lock)

    def limits(name: str) -> dict:
        has = had.get(name, set())
        return {"has": has, "fixes": fixes(name, has)}

    def hidden(name: str) -> set[str]:
        out = age.young("npm", name, **limits(name))
        # Said for the newest in a major the lock has, which npm might have taken.
        for version in had.get(name, set()):
            newer = [v for v in out if age.STABLE.fullmatch(v) and age.key(v) > age.key(version)
                     and age.key(v)[0][:1] == age.key(version)[0][:1]]
            if newer:
                age.note("npm", name, max(newer, key=age.key), limits(name)["fixes"])
        return out

    with registry(hidden):
        done = run()
    why = ""
    if done.returncode:
        said = [line for line in str(done.stderr or "").splitlines() if line.strip()]
        why = f"{FAILED}: {' '.join(said[:2]) or f'exit {done.returncode}'}"
    taken = [f"{name} {v}" for name, found in sorted(versions(lock).items())
             for v in sorted(found) if age.waits("npm", name, v, **limits(name))]
    # Asked for by a range, any version of it that waits may be the one npm wanted.
    dropped = [f"{name} (of {of})" for (of, name), wanted in ({} if why else missing(lock)).items()
               if (of, name) not in lacked and (young := age.young("npm", name, **limits(name)))
               and (wanted in young or not age.STABLE.fullmatch(wanted))]
    if not why and taken:
        why = f"npm took {', '.join(taken)}, which {'waits' if len(taken) == 1 else 'wait'}"
    if not why and dropped:
        why = f"npm left out {', '.join(dropped)}, which {'waits' if len(dropped) == 1 else 'wait'}"
    if not why:
        return ""
    for path, data in saved.items():
        path.write_bytes(data)
    print(f"pubrules: warning: {lock.name} stays as it was: {why}", file=sys.stderr)
    return why
