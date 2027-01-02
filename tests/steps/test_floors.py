"""Steps for pubrules.floors: the floors file, the check against the locks, and
raising locked copies, with cargo, npm and the Python lock standing in."""

from __future__ import annotations

import datetime as dt
import json
import re
import subprocess

import pytest
from pytest_bdd import given, parsers, scenarios, then, when

from pubrules import age, floors, locking

scenarios("floors.feature")

THREE = {"version": 1, "floors": [
    {"ecosystem": "npm", "package": "minimatch", "min": "11.0.10", "added": "2026-12-10",
     "advisories": [{"id": "GHSA-minimatch", "affected": [{"introduced": "10.0.0", "fixed": "11.0.10"}]}]},
    {"ecosystem": "crates", "package": "serde_json", "min": "1.0.157", "added": "2026-12-10",
     "advisories": [{"id": "RUSTSEC-serde_json", "affected": [{"introduced": "0", "fixed": "1.0.157"}]}]},
    {"ecosystem": "pypi", "package": "urllib3", "min": "2.6.0", "added": "2026-12-15",
     "advisories": [{"id": "GHSA-urllib3", "affected": [{"introduced": "2.0.0", "fixed": "2.6.0"}]}]},
]}
HASH = "--hash=sha256:" + "0" * 64


@pytest.fixture
def state():
    return {"ran": [], "moved": {}, "result": None}


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


@given("the floors file \"floors-in.json\" with the three floors", target_fixture="floors_path")
def three(repo):
    path = repo / "floors-in.json"
    write(path, json.dumps(THREE, indent=2))
    return path


@given(parsers.parse("the floors file holds '{text}'"))
def holds(floors_path, text):
    floors_path.write_text(text)


@given(parsers.parse('the floors file has a second pypi floor for "{name}"'))
def second(floors_path, name):
    block = json.loads(floors_path.read_text())
    block["floors"].append({**block["floors"][2], "package": name})
    floors_path.write_text(json.dumps(block))


@given(parsers.parse('the floors file is copied in as "{name}"'))
def copied(repo, floors_path, name):
    (repo / name).write_text(floors_path.read_text())


# --- Locks ---------------------------------------------------------------------------


@given(parsers.parse('the Python lock pins "{name}" at "{version}"'))
def python_lock(repo, name, version):
    write(repo / "tests/requirements.txt", f"{name}\n")
    write(repo / "tests/requirements.lock", f"{name}=={version} \\\n    {HASH}\n")


def npm_lock(repo):
    path = repo / "package-lock.json"
    if path.is_file():
        return json.loads(path.read_text())
    return {"name": "site", "lockfileVersion": 3, "packages": {"": {"name": "site"}}}


@given(parsers.parse('the npm lock has "{name}" "{version}" at "{where}"'))
def npm_copy(repo, name, version, where):
    lock = npm_lock(repo)
    lock["packages"][where] = {"version": version}
    (repo / "package-lock.json").write_text(json.dumps(lock, indent=2))
    if not (repo / "package.json").is_file():
        (repo / "package.json").write_text(json.dumps({"name": "site"}, indent=2) + "\n")


@given(parsers.parse('the npm lock has "{name}" "{version}" at "{where}", which needs "{needs}"'))
def npm_copy_needing(repo, name, version, where, needs):
    npm_copy(repo, name, version, where)
    lock = npm_lock(repo)
    lock["packages"][where]["dependencies"] = {needs: "*"}
    (repo / "package-lock.json").write_text(json.dumps(lock))


@given(parsers.parse('npm stands in, dropping "{where}"'))
def npm_drops(repo, monkeypatch, state, where):
    def act(_cwd, _argv):
        lock = npm_lock(repo)
        del lock["packages"][where]
        (repo / "package-lock.json").write_text(json.dumps(lock))
    stand_in(monkeypatch, state, act)


@given(parsers.parse('a package.json with the override {entry}'))
def with_override(repo, entry):
    overrides = json.loads("{" + entry + "}")
    (repo / "package.json").write_text(json.dumps({"name": "site", "overrides": overrides}, indent=2) + "\n")


@given(parsers.parse('Cargo.lock has the dependency "{name}" "{version}" and the workspace crate "{own}"'))
def cargo_lock(repo, name, version, own):
    write(repo / "Cargo.lock", "version = 4\n\n"
          f'[[package]]\nname = "{own}"\nversion = "0.1.0"\n\n'
          f'[[package]]\nname = "{name}"\nversion = "{version}"\n'
          'source = "registry+https://github.com/rust-lang/crates.io-index"\n')


@given(parsers.parse('Cargo.lock has "{name}" "{version}" too'))
def cargo_second(repo, name, version):
    with (repo / "Cargo.lock").open("a") as lock:
        lock.write(f'\n[[package]]\nname = "{name}"\nversion = "{version}"\n'
                   'source = "registry+https://github.com/rust-lang/crates.io-index"\n')


@given(parsers.parse('the crates floor for "{name}" is "{least}", fixed in "{first}" for 1 and "{second}" for 2'))
def two_fixes(floors_path, name, least, first, second):
    block = json.loads(floors_path.read_text())
    floor = next(f for f in block["floors"] if f["package"] == name)
    floor["min"] = least
    floor["advisories"][0]["affected"] = [{"introduced": "0", "fixed": first},
                                          {"introduced": "2.0.0", "fixed": second}]
    floors_path.write_text(json.dumps(block))


@given("the repository has supply-chain audits")
def audits(repo):
    write(repo / "supply-chain/audits.toml", "[audits]\n")


@given(parsers.parse('the repository pins pubrules "{version}"'))
def pins_pubrules(repo, version):
    write(repo / "tests/requirements.lock", f"pubrules=={version} \\\n    {HASH}\n")


# --- Stand-ins ---------------------------------------------------------------------


def stand_in(monkeypatch, state, act):
    def fake(cwd, *argv):
        state["ran"].append(" ".join(argv))
        code = act(cwd, list(argv))
        return subprocess.CompletedProcess(list(argv), code or 0, state.get("stdout", ""), state.get("stderr", ""))
    monkeypatch.setattr(floors, "run", fake)


@given(parsers.parse('npm stands in, moving "{where}" to "{version}"'))
def npm_stands_in(repo, monkeypatch, state, where, version):
    def act(cwd, argv):
        lock = npm_lock(repo)
        lock["packages"].setdefault(where, {})["version"] = version
        (repo / "package-lock.json").write_text(json.dumps(lock))
    stand_in(monkeypatch, state, act)


@given(parsers.parse('the floors file has a second npm floor for "{name}"'))
def second_npm(floors_path, name):
    block = json.loads(floors_path.read_text())
    block["floors"].append({**block["floors"][0], "package": name})
    floors_path.write_text(json.dumps(block))


@given(parsers.parse('npm stands in, moving what is overridden to its fix, but "{name}" to "{version}"'))
def npm_moves_overridden(repo, monkeypatch, state, name, version):
    def act(_cwd, _argv):
        lock = npm_lock(repo)
        for key in json.loads((repo / "package.json").read_text())["overrides"]:
            package = key.split("@")[0]
            lock["packages"][f"node_modules/{package}"] = {"version": version if package == name else "11.0.12"}
        (repo / "package-lock.json").write_text(json.dumps(lock))
    stand_in(monkeypatch, state, act)


@given(parsers.parse('npm stands in, refusing with "{said}"'))
def npm_refuses(monkeypatch, state, said):
    state["stderr"] = said
    stand_in(monkeypatch, state, lambda _cwd, _argv: 1)


@given(parsers.re(r'npm\'s registry has "(?P<name>[^"]+)" (?P<old>.+) of long ago, (?P<major>\S+) of long ago '
                  r'and (?P<new>\S+) of today'))
def npm_registry(listed, name, old, major, new):
    known = dict.fromkeys([*re.findall(r"[\d.]+\d", old), major], age.now() - dt.timedelta(days=365))
    listed["npm", name] = {**known, new: age.now()}


def relock(repo, name, version):
    text = (repo / "Cargo.lock").read_text()
    head, _, tail = text.partition(f'name = "{name}"\nversion = "')
    (repo / "Cargo.lock").write_text(head + f'name = "{name}"\nversion = "{version}"' + tail.split('"', 1)[1])


def cargo_moves(repo, name, version, code=0):
    """cargo update --precise: moves the copy to `version` (none: leaves it) and
    exits with `code`; cargo vet fails."""
    def act(cwd, argv):
        if argv[:2] == ["cargo", "update"]:
            assert "--precise" in argv, "cargo update ran without --precise"
            if version:
                relock(repo, name, version)
            return code if version else 101  # the requirement excludes it
        return 1 if argv[:2] == ["cargo", "vet"] else 0
    return act


@given(parsers.parse('cargo stands in, moving "{name}" to "{version}"'))
def cargo_stands_in(repo, monkeypatch, state, name, version):
    stand_in(monkeypatch, state, cargo_moves(repo, name, version))


@given(parsers.parse('cargo stands in, moving "{name}" to "{version}" and then failing'))
def cargo_half_moves(repo, monkeypatch, state, name, version):
    state["lock"] = (repo / "Cargo.lock").read_text()
    stand_in(monkeypatch, state, cargo_moves(repo, name, version, code=101))


@given(parsers.parse('cargo stands in, moving "{name}" to "{version}" alone'))
def cargo_takes_only(repo, monkeypatch, state, name, version):
    """cargo moves the copy to `version`, and refuses any other one asked for."""
    moves = cargo_moves(repo, name, version)
    stand_in(monkeypatch, state, lambda cwd, argv: 101 if "--precise" in argv and argv[-1] != version
             else moves(cwd, argv))


@given("cargo stands in, moving nothing")
def cargo_moves_nothing(repo, monkeypatch, state):
    stand_in(monkeypatch, state, cargo_moves(repo, "", ""))


@given(parsers.parse('cargo stands in, moving "{name}" to "{version}", with cargo vet missing "{missing}"'))
def cargo_vet_misses(repo, monkeypatch, state, name, version, missing):
    state["stdout"] = f"  {missing} missing [\"safe-to-deploy\"]\n"
    stand_in(monkeypatch, state, cargo_moves(repo, name, version))


@given(parsers.parse('the lock stands in, moving "{name}" to "{version}"'))
def lock_stands_in(repo, monkeypatch, state, name, version):
    def fake(root, floors):
        assert (root / "tests/constraints.txt").is_file(), "the lock ran before the constraints were written"
        write(root / "tests/requirements.lock", f"{name}=={version} \\\n    {HASH}\n")
        return 0
    monkeypatch.setattr(locking, "lock", fake)


# --- Whens -------------------------------------------------------------------------


@when("pubrules reads the floors file", target_fixture="found")
def reads(floors_path):
    return floors.problems(json.loads(floors_path.read_text()))


@when("pubrules lists what sync --check finds about the floors", target_fixture="found")
def sync_finds(repo):
    return floors.sync_problems(repo)


@when("pubrules applies the floors")
def applies(repo, floors_path, state):
    state["audits"] = (repo / "supply-chain/audits.toml").read_text() \
        if (repo / "supply-chain/audits.toml").is_file() else None
    state["result"] = floors.apply(repo, floors_path)


# --- Thens -------------------------------------------------------------------------


@then(parsers.parse('one floors problem is "{problem}"'))
def one_problem(found, problem):
    assert found == [problem], found


@then(parsers.parse('the floors problems are "{text}"'))
def problems_are(found, text):
    assert found == ([text] if text else []), found


@then("there are no floors problems")
def no_problems(found):
    assert found == [], found


@then(parsers.parse('package.json overrides "{name}" with "{value}"'))
def overrides(repo, name, value):
    assert json.loads((repo / "package.json").read_text()).get("overrides", {}).get(name) == value


@then(parsers.parse('package.json\'s only override is "{name}" with "{value}"'))
def only_override(repo, name, value):
    assert json.loads((repo / "package.json").read_text())["overrides"] == {name: value}


@then("package.json has no overrides")
def no_overrides(repo):
    assert "overrides" not in json.loads((repo / "package.json").read_text())


@then(parsers.parse('npm was run as "{line}"'))
@then(parsers.parse('cargo was run as "{line}"'))
def was_run(state, line):
    assert line in state["ran"], state["ran"]


@then("npm was not run")
def npm_not_run(state):
    assert not any(r.startswith("npm ") for r in state["ran"]), state["ran"]


@then(parsers.parse('the floors moved "{line}"'))
def moved(state, line):
    assert line in state["result"].moved, state["result"]


@then("the floors moved nothing")
def moved_nothing(state):
    assert state["result"].moved == [], state["result"]


@then(parsers.parse('the floors left "{line}"'))
def left(state, line):
    assert line in [x.why for x in state["result"].left], state["result"]


@then(parsers.parse('the floors left "{name}" for the cause "{cause}"'))
def left_cause(state, name, cause):
    assert [x.cause for x in state["result"].left if x.why.startswith(f"{name} ")] == [cause], state["result"]


@when(parsers.parse('package.json\'s override of "{name}" is changed to "{version}"'))
def changed_npm(repo, floors_path, state, name, version):
    state["files"] = {p: (repo / p).read_bytes() for p in ("package.json", "package-lock.json")}
    state["why"] = floors.change_npm(repo, "package-lock.json", floors.read(floors_path),
                                     lambda config: config.setdefault("overrides", {}).update({name: version}))


@when(parsers.parse('package.json\'s "{parent}" is raised to "{version}", which may bring a new major of "{name}"'))
def raised_parent(repo, floors_path, state, parent, version, name):
    state["files"] = {p: (repo / p).read_bytes() for p in ("package.json", "package-lock.json")}
    state["why"] = floors.change_npm(repo, "package-lock.json", floors.read(floors_path),
                                     lambda config: config.update(dependencies={parent: version}), {name})


@given(parsers.parse('npm stands in, moving "{where}" to "{version}" and "{other}" to "{at}"'))
def npm_moves_two(repo, monkeypatch, state, where, version, other, at):
    def act(_cwd, _argv):
        lock = npm_lock(repo)
        for place, v in ((where, version), (other, at)):
            lock["packages"].setdefault(place, {})["version"] = v
        (repo / "package-lock.json").write_text(json.dumps(lock))
    stand_in(monkeypatch, state, act)


@then("the change stays")
def change_stays(state):
    assert state["why"] == ""


@then(parsers.parse('the change is put back: "{why}"'))
def change_put_back(repo, state, why):
    assert state["why"] == why
    assert {p: (repo / p).read_bytes() for p in state["files"]} == state["files"]


@then("Cargo.lock is as it was")
def lock_kept(repo, state):
    assert (repo / "Cargo.lock").read_text() == state["lock"]


@given(parsers.parse('the urllib3 advisory ends at last_affected "{version}"'))
def last_affected(floors_path, version):
    block = json.loads(floors_path.read_text())
    block["floors"][2]["advisories"][0]["affected"] = [{"introduced": "2.0.0", "last_affected": version}]
    block["floors"][2]["min"] = "2.6.0"
    floors_path.write_text(json.dumps(block))


@then("the supply-chain audits are as they were")
def audits_kept(repo, state):
    assert (repo / "supply-chain/audits.toml").read_text() == state["audits"]


@then(parsers.parse('"{path}" lists the same floors as "{source}"'))
def same_floors(repo, path, source):
    assert json.loads((repo / path).read_text())["floors"] == json.loads((repo / source).read_text())["floors"]


# --- npm packages in subdirectories -----------------------------------------------


@given(parsers.parse('the npm package "{package}" locks "{name}" "{version}" at "{where}"'))
def package_copy(repo, package, name, version, where):
    write(repo / package / "package-lock.json", json.dumps(
        {"name": "client", "lockfileVersion": 3, "packages": {"": {"name": "client"}, where: {"version": version}}},
        indent=2))
    write(repo / package / "package.json", json.dumps({"name": "client"}, indent=2) + "\n")


@given(parsers.parse('a lock alone at "{package}" has "{name}" "{version}" at "{where}"'))
def lock_alone(repo, package, name, version, where):
    write(repo / package / "package-lock.json", json.dumps(
        {"name": "fixture", "lockfileVersion": 3, "packages": {"": {"name": "fixture"}, where: {"version": version}}},
        indent=2))


@given(parsers.parse('npm stands in for "{package}", moving "{where}" to "{version}"'))
def package_npm_stands_in(repo, monkeypatch, state, package, where, version):
    def act(cwd, argv):
        state["cwd"] = cwd
        lock = json.loads((repo / package / "package-lock.json").read_text())
        lock["packages"].setdefault(where, {})["version"] = version
        (repo / package / "package-lock.json").write_text(json.dumps(lock))
    stand_in(monkeypatch, state, act)


@when("pubrules checks the floors", target_fixture="found")
def checks(repo, floors_path):
    return [b.line() for b in floors.below(repo, floors.read(floors_path))]


@then(parsers.parse('"{manifest}" overrides "{name}" with "{value}"'))
def package_overrides(repo, manifest, name, value):
    assert json.loads((repo / manifest).read_text()).get("overrides", {}).get(name) == value


@then(parsers.parse('npm ran in "{package}"'))
def npm_ran_in(repo, state, package):
    assert state["cwd"] == repo / package, state
