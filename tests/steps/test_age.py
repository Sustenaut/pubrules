"""Steps for the wait before a third-party release is taken (age.py): local
indexes that say when each version was published, npm itself against a registry
on this machine, and cargo and uv standing in."""

from __future__ import annotations

import base64
import hashlib
import http.server
import io
import json
import re
import subprocess
import tarfile
import threading
import urllib.parse
import zipfile
from pathlib import Path

import pytest
from pytest_bdd import given, parsers, scenarios, then, when

from pubrules import age, floors, nightly, npm_age, npm_parents, releases

scenarios("age.feature")

VERSIONS = re.compile(r'(\S+) of "([^"]+)"')
_RUN = subprocess.run
NOW = "2026-12-27T12:00:00Z"


def when_of(text):
    """A day (its noon) or a time, as a registry writes it; anything else as it is."""
    if re.fullmatch(r"\d{4}-\d\d-\d\d", text):
        return f"{text}T12:00:00Z"
    return f"{text}Z" if text[:4].isdigit() else text


def times(text):
    return {version: when_of(day) for version, day in VERSIONS.findall(text)}


@given("it is noon on 2026-12-27")
def noon(env, monkeypatch):
    env["PUBRULES_AGE_NOW"] = NOW
    monkeypatch.setenv("PUBRULES_AGE_NOW", NOW)


# --- PyPI, on disk, for pubrules run as a program ----------------------------------


def on_pypi(tmp_path, env, name, versions, needs=None):
    links = tmp_path / "links"
    links.mkdir(exist_ok=True)
    pages = tmp_path / "index" / name
    listed = {}
    for version, published in versions.items():
        info = f"{name}-{version}.dist-info"
        wheel = links / f"{name}-{version}-py3-none-any.whl"
        with zipfile.ZipFile(wheel, "w") as z:
            z.writestr(f"{info}/METADATA", f"Metadata-Version: 2.1\nName: {name}\nVersion: {version}\n"
                       + (f"Requires-Dist: {needs}\n" if needs else ""))
            z.writestr(f"{info}/WHEEL", "Wheel-Version: 1.0\nRoot-Is-Purelib: true\nTag: py3-none-any\n")
            z.writestr(f"{info}/RECORD", "")
        (pages / version).mkdir(parents=True)
        digest = hashlib.sha256(wheel.read_bytes()).hexdigest()
        (pages / version / "json").write_text(json.dumps({"urls": [{"digests": {"sha256": digest}}]}))
        listed[version] = [{"upload_time_iso_8601": published}]
    (pages / "json").write_text(json.dumps({"releases": listed}))
    env.update(PIP_NO_INDEX="1", PIP_FIND_LINKS=str(links), PUBRULES_INDEX_JSON=(tmp_path / "index").as_uri())


@given(parsers.re(r'PyPI has "(?P<name>[^"]+)" (?P<text>[^,]* of "[^"]+"), which needs "(?P<needs>[^"]+)"'))
def pypi_needing(tmp_path, env, name, text, needs):
    on_pypi(tmp_path, env, name, times(text), needs)


@given(parsers.re(r'PyPI has "(?P<name>[^"]+)" (?P<text>.* of "[^"]+")$'))
def pypi_has(tmp_path, env, name, text):
    on_pypi(tmp_path, env, name, times(text))


@given(parsers.parse('PyPI has a source release of "{name}", {version} of "{day}", that leaves a mark when built'))
def source_release(tmp_path, name, version, day):
    top = f"{name}-{version}"
    files = {
        "pyproject.toml": '[build-system]\nrequires = []\nbuild-backend = "backend"\nbackend-path = ["."]\n',
        "PKG-INFO": f"Metadata-Version: 2.1\nName: {name}\nVersion: {version}\n",
        "backend.py": f"open({str(tmp_path / 'built')!r}, 'w').close()\n",
    }
    with tarfile.open(tmp_path / "links" / f"{top}.tar.gz", "w:gz") as tar:
        for path, text in files.items():
            entry = tarfile.TarInfo(f"{top}/{path}")
            entry.size = len(text.encode())
            tar.addfile(entry, io.BytesIO(text.encode()))
    path = tmp_path / "index" / name / "json"
    page = json.loads(path.read_text())
    page["releases"][version] = [{"upload_time_iso_8601": when_of(day)}]
    path.write_text(json.dumps(page))


@then("nothing of the source release ran")
def nothing_ran(tmp_path):
    assert not (tmp_path / "built").exists()


@given(parsers.parse('PyPI does not answer when the versions of "{name}" came'))
def no_page(tmp_path, name):
    (tmp_path / "index" / name / "json").unlink()


@given(parsers.parse('a file of "{name}" {version} came on "{day}"'))
def later_file(tmp_path, name, version, day):
    path = tmp_path / "index" / name / "json"
    page = json.loads(path.read_text())
    page["releases"][version].append({"upload_time_iso_8601": when_of(day)})
    path.write_text(json.dumps(page))


@then(parsers.re(r'"(?P<path>[^"]+)" pins "(?P<pin>[^"]+)"$'))
def pins(repo, path, pin):
    lines = [line.split(" ")[0] for line in (repo / path).read_text().splitlines()]
    assert pin in lines, lines


def floor(ecosystem, name, fixed):
    return {"version": 1, "floors": [{
        "ecosystem": ecosystem, "package": name, "min": fixed, "added": "2026-12-27",
        "advisories": [{"id": "GHSA-demo", "affected": [{"introduced": "0", "fixed": fixed}]}]}]}


@given(parsers.re(r'a floors\.json whose advisory gives (?P<npm>the npm package )?"(?P<name>[^"]+)" (?P<fixed>\S+) as fixed'))
def floors_json(repo, npm, name, fixed):
    (repo / "floors.json").write_text(json.dumps(floor("npm" if npm else "pypi", name, fixed)))


@given("PyPI can't be reached")
def unreached(tmp_path, env):
    env.update(PIP_INDEX_URL="http://127.0.0.1:9/simple", PIP_RETRIES="1", PIP_CONFIG_FILE="/dev/null",
               NO_PROXY="127.0.0.1", no_proxy="127.0.0.1", PUBRULES_INDEX_JSON=(tmp_path / "index").as_uri())


@pytest.fixture
def simple_index(tmp_path, env):
    """A simple index on this machine: `start(status, drop)` serves demo 1.0, or only `status`,
    after dropping `drop` connections."""
    servers = []

    def start(status=200, drop=0):
        dropped = []

        class Pages(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                self.close_connection = True
                if len(dropped) < drop:
                    dropped.append(self.path)
                    return
                found = status == 200 and self.path == "/demo/"
                body = b'<a href="demo-1.0-py3-none-any.whl">demo-1.0-py3-none-any.whl</a>' if found else b""
                self.send_response(status if status != 200 or found else 404)
                self.send_header("Content-Type", "text/html")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *_):
                pass

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Pages)
        servers.append(server)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        env.update(PIP_INDEX_URL=f"http://127.0.0.1:{server.server_address[1]}", PIP_RETRIES="1",
                   PIP_CONFIG_FILE="/dev/null", NO_PROXY="127.0.0.1", no_proxy="127.0.0.1",
                   PUBRULES_INDEX_JSON=(tmp_path / "index").as_uri())

    yield start
    for server in servers:
        server.shutdown()
        server.server_close()


@given(parsers.parse("PyPI answers {status:d} to every request"))
def pypi_answers(simple_index, status):
    simple_index(status)


@given(parsers.re(r'PyPI has only "demo" 1.0, and (?P<how>drops one connection first|has no page for the package)'))
def pypi_has_only(simple_index, how):
    simple_index(drop=1 if how.startswith("drops") else 0)


@given(parsers.parse('uv can\'t compile a moved lock, and says "{words}"'))
def uv_says(repo, monkeypatch, words):
    (repo / "requirements.in").write_text("demo>=3\n")
    (repo / "requirements.lock").write_text("#    uv pip compile requirements.in -o requirements.lock\ndemo==1.0\n")
    monkeypatch.setattr(nightly, "compiled", lambda *_: subprocess.CompletedProcess([], 1, "", words))
    monkeypatch.setattr(nightly, "NO_VERSIONS", set())


@when("the nightly compiles the moved lock again")
def compiles_again(repo):
    nightly.recompile(repo, [repo / "requirements.in"], [])


@then(parsers.re(r'the files without versions are "(?P<files>[^"]*)"'))
def files_without(files):
    assert nightly.NO_VERSIONS == set(files.split())


@when(parsers.parse('the nightly runs with "--result {result}"'), target_fixture="nightly_code")
def nightly_with_result(repo, env, monkeypatch, result):
    for name in ("PIP_NO_INDEX", "PIP_FIND_LINKS", "PIP_INDEX_URL", "PIP_RETRIES", "PIP_CONFIG_FILE", "NO_PROXY",
                 "no_proxy", "PUBRULES_INDEX_JSON"):
        if name in env:
            monkeypatch.setenv(name, env[name])
    monkeypatch.setattr(nightly, "pins", lambda root, *_, **__: nightly.relocked(root) or [])
    monkeypatch.setattr(nightly, "record", lambda *_, **__: [])
    monkeypatch.chdir(repo)
    return nightly.nightly(repo, "0.5.4", Path("body.md"), Path(result))


@then("the nightly succeeds")
def nightly_succeeds(nightly_code):
    assert nightly_code == 0


# --- What a registry lists, for pubrules run in this process -----------------------


@given(parsers.re(r'the registry lists the "(?P<ecosystem>\w+)" package "(?P<name>[^"]+)" with (?P<text>.+)'))
def registry_lists(listed, ecosystem, name, text):
    listed[(ecosystem, name)] = {v: age.moment(t) for v, t in times(text).items()}


@then(parsers.parse('what waits is "{line}"'))
def what_waits(line):
    assert age.waiting() == [line]


@given(parsers.parse('a uv that locks "{name}" at {first}, or {second} when asked for what is older'))
def uv_stands_in(monkeypatch, tmp_path, name, first, second):
    tool = tmp_path / "tools" / "uv"
    tool.parent.mkdir()
    tool.write_text(f"""#!/bin/sh
echo "$*" >> "{tmp_path}/uv-asked"
case "$*" in *--exclude-newer*) version={second} ;; *) version={first} ;; esac
printf '#    uv pip compile requirements.in -o requirements.lock\\n{name}==%s\\n' "$version" > requirements.lock
""")
    tool.chmod(0o755)
    monkeypatch.setenv("PATH", str(tool.parent), prepend=":")


@then(parsers.parse('uv was asked for what was published before "{until}", but "{own}" now'))
def uv_asked(tmp_path, until, own):
    last = (tmp_path / "uv-asked").read_text().splitlines()[-1]
    assert f"--exclude-newer {until}" in last and f"--exclude-newer-package {own}={NOW}" in last, last


# --- npm ---------------------------------------------------------------------------


def manifest_of(found, name, version):
    """What a version's package.json says: `needs` of any version, `same` and `optional` of its own."""
    return {"name": name, "version": version,
            "dependencies": {**{n: "*" for n in found["needs"]}, **{n: version for n in found["same"]},
                             **found.get("asks", {}).get(version, {})},
            "optionalDependencies": {n: version for n in found["optional"]}}


def tarball(found, name, version):
    manifest = json.dumps(manifest_of(found, name, version)).encode()
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w:gz") as tar:
        entry = tarfile.TarInfo("package/package.json")
        entry.size = len(manifest)
        tar.addfile(entry, io.BytesIO(manifest))
    return out.getvalue()


@pytest.fixture
def registry(monkeypatch, tmp_path):
    """An npm registry on this machine: its packages, and its address."""
    packages = {}

    class Pages(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            name, _, file = urllib.parse.unquote(self.path[1:]).partition("/-/")
            found = packages.get(name)
            if found is None:
                self.send_response(404)
                self.end_headers()
                return
            if file:
                body = tarball(found, name, file[:-4].rsplit("-", 1)[1])
            else:
                body = json.dumps({
                    "name": name, "dist-tags": {"latest": max(found["times"], key=age.key)}, "time": found["times"],
                    "versions": {v: {**manifest_of(found, name, v),
                                     "dist": {"tarball": f"{address}/{name}/-/{name.split('/')[-1]}-{v}.tgz",
                                              "integrity": "sha512-" + base64.b64encode(hashlib.sha512(
                                                  tarball(found, name, v)).digest()).decode()}}
                                 for v in found["times"]}}).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Pages)
    address = f"http://127.0.0.1:{server.server_address[1]}"
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setenv("PUBRULES_NPM_REGISTRY", address)
    monkeypatch.setenv("npm_config_cache", str(tmp_path / "npm-cache"))
    monkeypatch.setenv("npm_config_update_notifier", "false")
    yield {"packages": packages, "address": address}
    server.shutdown()
    server.server_close()


@given(parsers.re(r'an npm registry with "(?P<name>[^"]+)" (?P<text>.+)'))
def npm_registry(registry, listed, name, text):
    registry["packages"][name] = {"times": times(text), "needs": [], "same": [], "optional": []}
    listed[("npm", name)] = {v: age.moment(t) for v, t in times(text).items()}


@given(parsers.parse('every version of "{name}" there needs "{needs}"'))
def npm_needs(registry, name, needs):
    registry["packages"][name]["needs"].append(needs)


@given(parsers.re(r'each version of "(?P<name>\w+)" there (?P<how>needs|has) the (?:optional )?"(?P<other>\w+)" of the same version'))
def npm_same(registry, name, how, other):
    registry["packages"][name]["same" if how == "needs" else "optional"].append(other)


@given(parsers.parse('"{name}" {version} there asks for "{other}" {wanted}'))
def npm_asks(registry, name, version, other, wanted):
    registry["packages"][name].setdefault("asks", {}).setdefault(version, {})[other] = wanted


@when(parsers.parse('the packages that bring "{name}" are read'), target_fixture="parents")
def parents_read(repo, name):
    found = floors.below(repo, floors.read(repo / "floors-in.json"))
    return npm_parents.newest_parents(repo, next(b for b in found if b.copy.package == name))


@then(parsers.parse("raising {them} brings the fix"))
def parents_are(parents, them):
    assert parents == ({} if them == "none" else dict(re.findall(r'"([^"]+)" to ([\d.]+)', them)))


@when(parsers.parse('package.json asks for them, and "{name}" may come in a newer major'))
def parents_raised(repo, parents, name):
    why = floors.change_npm(repo, "package-lock.json", floors.read(repo / "floors-in.json"),
                            lambda config: config["dependencies"].update(parents), {name})
    assert why == ""


@given(parsers.parse('an npm lock with "{name}" and its "{other}" at {version}'))
def npm_locked_both(repo, registry, name, other, version):
    lock_npm(repo, registry, {name: version, other: version})


@given(parsers.re(r'an npm lock of (?P<copies>"\w+" \S+, .+)'))
def npm_locked_all(repo, registry, copies):
    lock_npm(repo, registry, dict(re.findall(r'"(\w+)" ([\d.]+)', copies)))


def lock_npm(repo, registry, copies):
    """A lock npm would make of these copies, of which package.json needs the first."""
    npm_locked(repo, *next(iter(copies.items())))
    lock = json.loads((repo / "package-lock.json").read_text())
    for name, version in sorted(copies.items()):
        lock["packages"].pop(f"node_modules/{name}", None)  # in npm's order, which npm 10 minds
        said = {k: v for k, v in manifest_of(registry["packages"][name], name, version).items() if v and k != "name"}
        lock["packages"][f"node_modules/{name}"] = said
    (repo / "package-lock.json").write_text(json.dumps(lock))


@given(parsers.parse('an npm lock with "{name}" at {version} from "{address}"'))
def npm_locked_from(repo, name, version, address):
    npm_locked(repo, name, version)
    path = repo / "package-lock.json"
    lock = json.loads(path.read_text())
    lock["packages"][f"node_modules/{name}"]["resolved"] = address
    path.write_text(json.dumps(lock))


@when("the versions in the npm lock are read")
def npm_lock_read(ctx, repo):
    ctx.attempt(lambda: npm_age.versions(repo / "package-lock.json"))


@given(parsers.re(r'an npm lock with "(?P<name>[^"]+)" at (?P<version>[\d.]+)$'))
def npm_locked(repo, name, version):
    (repo / "package.json").write_text(json.dumps({"name": "site", "version": "1.0.0", "dependencies": {name: "^1.0.0"}}))
    (repo / "package-lock.json").write_text(json.dumps({
        "name": "site", "version": "1.0.0", "lockfileVersion": 3, "requires": True, "packages": {
            "": {"name": "site", "version": "1.0.0", "dependencies": {name: "^1.0.0"}},
            f"node_modules/{name}": {"version": version}}}))


@given(parsers.parse('an npm that takes "{name}" {version} whatever it is offered'))
def stubborn_npm(repo, monkeypatch, name, version):
    def run(command, *a, **k):
        if command[0] != "npm":
            return _RUN(command, *a, **k)
        npm_locked(repo, name, version)
        return subprocess.CompletedProcess(command, 0, "", "")
    monkeypatch.setattr(nightly.subprocess, "run", run)


@when("the nightly updates the npm packages")
def npm_updated(pubtest_ctx, repo):
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    pubtest_ctx.attempt(lambda: nightly.npm(repo))


@then(parsers.re(r'the npm lock has "(?P<name>[^"]+)" at (?P<version>\S+)(?: and "(?P<other>[^"]+)" at (?P<at>\S+))?$'))
def npm_lock_has(repo, name, version, other, at):
    found = npm_age.versions(repo / "package-lock.json")
    assert found[name] == {version}, found
    assert not other or found[other] == {at}, found


@then("the npm lock's addresses are the registry's")
def npm_addresses(repo, registry):
    resolved = [p["resolved"] for p in json.loads((repo / "package-lock.json").read_text())["packages"].values()
                if "resolved" in p]
    assert resolved and all(r.startswith(registry["address"]) for r in resolved), resolved


# --- crates ------------------------------------------------------------------------


def write_cargo(repo, crates):
    (repo / "Cargo.lock").write_text("version = 4\n\n" + "\n".join(
        f'[[package]]\nname = "{n}"\nversion = "{v}"\n'
        'source = "registry+https://github.com/rust-lang/crates.io-index"\n' for n, v in crates.items()))


def read_cargo(repo):
    return {c.package: c.version for c in floors.cargo_copies(repo)}


@given(parsers.parse('Cargo.lock has "{name}" at {version}'))
def cargo_has(repo, name, version):
    write_cargo(repo, {name: version})


@given(parsers.re(r'a cargo that would upgrade "(?P<name>\w+)" to (?P<new>[\d.]+)(?:, bringing "(?P<brought>\w+)" at (?P<at>\S+))?$'))
def cargo_stands_in(repo, monkeypatch, name, new, brought, at):
    def cargo(root, *args):
        have = read_cargo(repo)
        said = ""
        if "--dry-run" in args:
            said = f"    Updating {name} v{have[name]} -> v{new}\n"
        elif args[0] == "update":
            crate = args[args.index("-p") + 1].split("@")[0]
            have[crate] = args[args.index("--precise") + 1] if "--precise" in args else new
            if crate == name and brought:
                have.setdefault(brought, at)
            write_cargo(repo, have)
        return subprocess.CompletedProcess(args, 0, "", said)
    monkeypatch.setattr(nightly, "cargo", cargo)


@when("the nightly tries the crate upgrades", target_fixture="updated")
def tries(repo, monkeypatch):
    monkeypatch.setattr(nightly, "refresh_reports", lambda root: None)
    lines, skipped = nightly.upgrade(repo)
    return {"updated": lines, "skipped": skipped}


@then(parsers.parse('the crates updated are "{lines}"'))
def crates_updated(updated, lines):
    assert updated["updated"] == ([] if lines == "none" else lines.split(", ")), updated


@then(parsers.parse('Cargo.lock now has "{name} {version}"'))
def cargo_now(repo, name, version):
    assert read_cargo(repo)[name] == version


@when(parsers.parse('the nightly moves the pinned crate "{name}"'), target_fixture="stays")
def moves_pinned(repo, name):
    (repo / "pubrules.json").write_text(json.dumps({"nightly": {"pins": {"crates": [name]}}}))
    return nightly.move_pinned(repo, name)


@then(parsers.parse('it stays, because "{why}"'))
def it_stays(stays, why):
    assert why in stays["why"]


# --- GitHub ------------------------------------------------------------------------


@given(parsers.re(r'GitHub\'s releases of "(?P<repo_>[^"]+)" are (?P<text>.+)'))
def github_releases(monkeypatch, repo_, text):
    found = [{"tag_name": t, "published_at": when_of(d)} for t, d in re.findall(r'"([^"]+)" of "([^"]+)"', text)]

    def api(_caller, _method, path, operation):
        assert path.startswith(f"repos/{repo_}/releases")
        return found[-1] if path.endswith("/latest") else found[::-1]
    monkeypatch.setattr(releases, "gh_api", api)


@when(parsers.parse('the latest release of "{slug}" is read'))
def latest_read(pubtest_ctx, slug):
    pubtest_ctx.attempt(lambda: releases.latest_release(slug))


# --- Floors ------------------------------------------------------------------------


@given(parsers.parse('a floors file whose advisory gives the "{ecosystem}" package "{name}" {fixed} as fixed'))
def floors_in(repo, ecosystem, name, fixed):
    (repo / "floors-in.json").write_text(json.dumps(floor(ecosystem, name, fixed)))


@given(parsers.parse('the "{ecosystem}" lock has "{name}" at {version}'))
def lock_has(repo, ecosystem, name, version):
    if ecosystem == "crates":
        write_cargo(repo, {name: version})
    elif ecosystem == "npm":
        npm_locked(repo, name, version)
    else:
        (repo / "tests").mkdir()
        (repo / "tests" / "requirements.lock").write_text(f"{name}=={version} \\\n    --hash=sha256:00\n")


@when("the floors the night can raise are read", target_fixture="applied")
def floors_applied(repo, monkeypatch):
    monkeypatch.setattr(floors, "run", lambda *a: subprocess.CompletedProcess(a, 0, "", ""))
    return floors_applied_for_real(repo)


@then(parsers.re(r'the floors file copied in names "(?P<named>[^"]*)"'))
def floors_named(repo, named):
    assert [f["package"] for f in json.loads((repo / "floors.json").read_text())["floors"]] == named.split()


@given(parsers.parse('package.json holds "{name}" up to the floors.json'))
def held_up(repo, name):
    block = json.loads((repo / "floors.json").read_text())["floors"][0]
    config = json.loads((repo / "package.json").read_text())
    config["overrides"] = dict([floors.npm_override(block)])
    (repo / "package.json").write_text(json.dumps(config))


@given(parsers.parse('a floors file whose advisory gives the crate "{name}" {a} and {b} as fixed'))
def floors_two(repo, name, a, b):
    block = floor("crates", name, b)
    block["floors"][0]["advisories"][0]["affected"] = [
        {"introduced": "0", "fixed": a}, {"introduced": b.split(".")[0] + ".0.0", "fixed": b}]
    (repo / "floors-in.json").write_text(json.dumps(block))


@given(parsers.parse('a Cargo.lock with two copies of "{name}", {a} and {b}'))
def cargo_two(repo, name, a, b):
    write_cargo(repo, {name: a})
    first = (repo / "Cargo.lock").read_text()
    write_cargo(repo, {name: b})
    second = (repo / "Cargo.lock").read_text().removeprefix("version = 4\n\n")
    (repo / "Cargo.lock").write_text(first + "\n" + second)


@given("a cargo that moves a crate where it is told")
def cargo_moves(repo, monkeypatch):
    def run(_at, *argv):
        if "--precise" in argv:
            old = argv[argv.index("-p") + 1].split("@")[1]
            lock = repo / "Cargo.lock"
            lock.write_text(lock.read_text().replace(f'"{old}"', f'"{argv[-1]}"'))
        return subprocess.CompletedProcess(argv, 0, "", "")
    monkeypatch.setattr(floors, "run", run)


@then(parsers.parse('the copies of "{name}" are now {a} and {b}'))
def copies_now(repo, name, a, b):
    assert sorted(c.version for c in floors.cargo_copies(repo) if c.package == name) == [a, b]


@when("the floors are applied", target_fixture="applied")
def floors_applied_for_real(repo):
    before = (repo / "package.json").read_text() if (repo / "package.json").is_file() else ""
    return {"package.json": before, "left": [x.why for x in floors.apply(repo, repo / "floors-in.json").left]}


@then("package.json is as it was")
def manifest_kept(repo, applied):
    assert (repo / "package.json").read_text() == applied["package.json"]


@then(parsers.parse('what is left says "{one}" and "{other}"'))
def left_says(applied, one, other):
    assert any(one in line and other in line for line in applied["left"]), applied["left"]


@then(parsers.parse('the floor of "{name}" copied in is {version}'))
def floor_copied(repo, name, version):
    assert {f["package"]: f["min"] for f in json.loads((repo / "floors.json").read_text())["floors"]} == {name: version}


@when(parsers.parse('the fixes of "{name}" {version} are read, where one branch is fixed in {a} and another in {b}'))
def fixes_read(pubtest_ctx, name, version, a, b):
    block = floor("npm", name, b)["floors"]
    block[0]["advisories"][0]["affected"] = [{"introduced": "0", "fixed": a}, {"introduced": "6.0.0", "fixed": b}]
    pubtest_ctx.attempt(lambda: sorted(floors.fixes(block, "npm", name, [version])))


@when(parsers.parse('the fixes that wait are read for "{name}" {one} and {other}, fixed in {a} and {b}'))
def fixes_waiting_read(pubtest_ctx, name, one, other, a, b):
    affected = [{"introduced": "0", "fixed": a}, {"introduced": "6.0.0", "fixed": b}]
    pubtest_ctx.attempt(lambda: floors.fixes_waiting("npm", name, affected, [one, other]))


@when(parsers.parse('the nightly writes a body while "{line}" waits'), target_fixture="body")
def body_waits(line):
    return nightly.body([], [], [], waiting=[line])


@then(parsers.parse('the body has "{heading}" and "{line}"'))
def body_has(body, heading, line):
    assert heading in body.splitlines() and line in body.splitlines(), body
