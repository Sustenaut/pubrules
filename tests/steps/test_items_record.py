"""Steps for the items record check: pubdep pinned where pyproject.toml has [tool.pubdep]."""

from __future__ import annotations

import hashlib
import json
import re
import zipfile

from pytest_bdd import given, parsers, scenarios, then

from pubrules import __version__, repository

scenarios("items-record.feature")

HASH = "--hash=sha256:" + "0" * 64
# The coverage settings a Python package's check asks for, as test_lint's.
COVERAGE = '[tool.coverage.run]\npatch = ["subprocess"]\nparallel = true\n'


@given("a Python repository that does not lint")
def python_package(repo):
    config = {"kind": "utility", "ci": {"with": {"test": "make functional"}, "release": False}}
    (repo / "pyproject.toml").write_text('[project]\nname = "demo"\nversion = "0.1.0"\n\n' + COVERAGE)
    (repo / "pubrules.json").write_text(json.dumps(config))


@given("its pyproject.toml has a [tool.pubdep] table")
def pubdep_table(repo):
    path = repo / "pyproject.toml"
    path.write_text(path.read_text() + "\n[tool.pubdep]\ntier = 2\n")


@given(parsers.re(r"a Rust workspace(?P<read> that pubdep reads)?"))
def rust_workspace(repo, read):
    (repo / "Cargo.toml").write_text(
        '[workspace]\nmembers = []\n' + ('\n[workspace.metadata.pubdep]\nname = "demo"\n' if read else ""))
    (repo / "pubrules.json").write_text(json.dumps({"kind": "rust"}))


@given(parsers.re(r"a lock that pins this pubrules and (?P<pubdep>no pubdep|the pubdep it checks records with)"))
def lock(repo, pubdep):
    lines = [f"pubrules=={__version__} \\\n    {HASH}\n"]
    if pubdep.startswith("the"):
        lines.append(f"pubdep=={repository.PUBDEP} \\\n    {HASH}\n")
    (repo / "tests").mkdir(exist_ok=True)
    (repo / "tests" / "requirements.lock").write_text("".join(lines))


@then("tests/requirements-pubrules.txt pins the pubdep this pubrules checks records with")
def pins_pubdep(repo):
    text = (repo / "tests" / "requirements-pubrules.txt").read_text()
    assert re.search(rf"^pubdep=={re.escape(repository.PUBDEP)}$", text, re.M), text


@then("tests/requirements-pubrules.txt names no pubdep")
def no_pubdep(repo):
    text = (repo / "tests" / "requirements-pubrules.txt").read_text()
    assert "pubdep" not in text, text


# A stand-in for pubdep: `pubdep items --write` (`cublets` from pubdep 0.2)
# writes, in the directory it runs in, its arguments and the version of "demo"
# it finds installed. Another command fails, as argparse's does; `--help` answers.
STAND_IN = """import importlib.metadata, json, pathlib, sys

KNOWN = "items"


def main():
    if sys.argv[1:2] != [KNOWN]:
        sys.exit(2)
    if "--help" in sys.argv:
        return
    pathlib.Path(KNOWN + ".json").write_text(json.dumps(
        {"argv": sys.argv[1:], "demo": importlib.metadata.version("demo")}))
"""


def _wheel(links, name, version, files=None, entry_points=""):
    wheel = links / f"{name}-{version}-py3-none-any.whl"
    info = f"{name}-{version}.dist-info"
    with zipfile.ZipFile(wheel, "w") as z:
        for path, text in (files or {}).items():
            z.writestr(path, text)
        z.writestr(f"{info}/METADATA", f"Metadata-Version: 2.1\nName: {name}\nVersion: {version}\n")
        z.writestr(f"{info}/WHEEL", "Wheel-Version: 1.0\nRoot-Is-Purelib: true\nTag: py3-none-any\n")
        if entry_points:
            z.writestr(f"{info}/entry_points.txt", entry_points)
        z.writestr(f"{info}/RECORD", "")
    return wheel


@given(parsers.re(r'an index holding "(?P<name>[^"]+)" (?P<version>\S+) and a pubdep(?P<newer> 0\.2)? that records '
                  r'the "(?P<same>[^"]+)" it finds installed'))
def index(tmp_path, env, name, version, same, newer):
    """Local wheels pip resolves and installs with no network, and an index
    JSON API on disk that lists each one's own file."""
    links = tmp_path / "links"
    links.mkdir()
    wheels = [_wheel(links, name, version),
              _wheel(links, "pubdep", repository.PUBDEP,
                     {"pubdep_stand_in.py": STAND_IN.replace('KNOWN = "items"', 'KNOWN = "cublets"') if newer else STAND_IN},
                     "[console_scripts]\npubdep = pubdep_stand_in:main\n")]
    for wheel in wheels:
        package, release = wheel.name.split("-")[:2]
        api = tmp_path / "index" / package / release
        api.mkdir(parents=True)
        (api / "json").write_text(json.dumps(
            {"urls": [{"digests": {"sha256": hashlib.sha256(wheel.read_bytes()).hexdigest()}}]}))
        (api.parent / "json").write_text(json.dumps(
            {"releases": {release: [{"upload_time_iso_8601": "2020-01-01T00:00:00Z"}]}}))
    env.update(PIP_NO_INDEX="1", PIP_FIND_LINKS=str(links), PUBRULES_INDEX_JSON=(tmp_path / "index").as_uri())


@given(parsers.parse('the package is pubdep itself, whose source records "{name}" as "{seen}"'))
def own_source(repo, name, seen):
    path = repo / "pyproject.toml"
    path.write_text(path.read_text().replace('name = "demo"', 'name = "pubdep"'))
    package = repo / "src" / "pubdep"
    package.mkdir(parents=True)
    (package / "__init__.py").write_text("")
    (package / "__main__.py").write_text(
        STAND_IN.replace(f'importlib.metadata.version("{name}")', repr(seen)) + "\nmain()\n")


@then(parsers.parse('the source tree\'s pubdep wrote the record, with "{name}" as "{seen}"'))
def record_from_source(repo, name, seen):
    assert json.loads((repo / "items.json").read_text())[name] == seen


@then(parsers.parse('pubdep wrote the record, with "{name}" {version} installed beside it'))
def record_written(repo, name, version):
    record = json.loads((repo / "items.json").read_text())
    assert record == {"argv": ["items", "--write"], name: version}, record


@then(parsers.parse('pubdep 0.2 wrote its cublets record, with "{name}" {version} installed beside it'))
def cublets_written(repo, name, version):
    assert not (repo / "items.json").exists()
    record = json.loads((repo / "cublets.json").read_text())
    assert record == {"argv": ["cublets", "--write"], name: version}, record
