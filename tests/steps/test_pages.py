"""Steps for the generated sections of SECURITY.md: `pubrules pages`, and sync's part in it."""

from __future__ import annotations

import json
import re
from pathlib import Path
from types import SimpleNamespace

import pubcli
import pytest
import yaml
from pytest_bdd import given, parsers, scenarios, then, when

from pubrules import audit_prepare, ci, pages, programs, standard

scenarios("pages.feature")

HERE = Path(__file__).parents[2]
MANIFEST = """[package]
name = "{name}"
version = "0.1.0"
edition = "2021"
{repository}
[lints.rust]
unsafe_code = "forbid"

[profile.release]
overflow-checks = true
"""
COLUMNS = {"pr": "Pull request", "queue": "Merge queue", "main": "Push to `main`", "nightly": "Nightly"}


def page(repo):
    return repo / "SECURITY.md"


def configure(repo, **given):
    path = repo / "pubrules.json"
    path.write_text(json.dumps(json.loads(path.read_text()) | given))


def release(repo, name, kind, path):
    (repo / "release.json").write_text(json.dumps({
        "name": name, "corpus": "corpus", "keys": {"someone": "pub:sha2-256:" + "a" * 52},
        "manifest": {"kind": kind, "path": path}}))


def rust(repo, run_pubrules, name, repository):
    assert run_pubrules("init", "--kind=rust").code == 0
    (repo / "Cargo.toml").write_text(MANIFEST.format(name=name, repository=repository))
    (repo / "src").mkdir(exist_ok=True)
    (repo / "src" / "lib.rs").write_text("")
    release(repo, name, "cargo-package", "Cargo.toml")
    assert run_pubrules("sync").code == 0


@pytest.fixture
def run_pubrules(repo, run):
    from conftest import pubrules  # noqa: PLC0415
    return lambda *args: run(pubrules(), *args, cwd=repo)


@given(parsers.parse('a Rust package "{name}" on GitHub as "{slug}"'))
def rust_package(repo, run_pubrules, name, slug):
    rust(repo, run_pubrules, name, f'repository = "https://github.com/{slug}"\n')


@given(parsers.parse('a Rust package "{name}" with no address'))
def rust_without_address(repo, run_pubrules, name):
    rust(repo, run_pubrules, name, "")


@given(parsers.parse('a Python package "{name}" on GitHub as "{slug}"'))
def python_package(repo, run_pubrules, name, slug):
    assert run_pubrules("init", "--kind=utility").code == 0
    (repo / "pyproject.toml").write_text(f'[project]\nname = "{name}"\nversion = "0.1.0"\n\n'
                                         f'[project.urls]\nRepository = "https://github.com/{slug}"\n')
    release(repo, name, "python-package", "pyproject.toml")
    configure(repo, ci={"language": "python"})
    run_pubrules("sync")


@given("its SECURITY.md is started")
@when("its SECURITY.md is started")
def started(run_pubrules):
    done = run_pubrules("pages", "--start")
    assert done.code == 0, done.stderr


@when(parsers.parse("its ci block becomes '{block}'"))
def ci_block(repo, run_pubrules, block):
    """The workflow alone, as a sync before the page's sections would have left it."""
    configure(repo, ci=json.loads(block))
    text = page(repo).read_text() if page(repo).is_file() else None
    done = run_pubrules("sync")
    assert done.code == 0, done.stderr
    if text is not None:
        page(repo).write_text(text)


@given(parsers.parse('its Makefile has "{line}"'))
def makefile(repo, line):
    with (repo / "Makefile").open("a") as f:
        f.write(f"\n{line}\n\t@true\n")


@given(parsers.parse('its workflow "{file}" has the line "{line}"'))
def broken_workflow(repo, file, line):
    (repo / ".github" / "workflows" / file).write_text(f"{line}\n")


@given(parsers.re(r'''its workflow "(?P<file>[^"]+)" is named "(?P<name>[^"]*)" and runs on '(?P<on>[^']+)\''''))
def other_workflow(repo, file, name, on):
    path = repo / ".github" / "workflows" / file
    named = f"name: {name}\n" if name else ""
    path.write_text(f"{named}on: {on}\njobs: {{}}\n")


def add_job(repo, name, job):
    path = repo / ".github" / "workflows" / "ci.yml"
    path.write_text(path.read_text() + f"\n  {name}: {json.dumps(job)}\n")


@given("its ci.yml has the release job too")
def release_job(repo):
    add_job(repo, "release", {"needs": "ci", "uses": "example-org/pubrel/.github/workflows/release.yml@v0.12.0"})


@when(parsers.re(r'its ci.yml has the job "(?P<job>[^"]+)" named "(?P<name>[^"]*)" too'))
def own_job(repo, job, name):
    add_job(repo, job, {"runs-on": "ubuntu-latest", "steps": [], **({"name": name} if name else {})})


@given(parsers.parse('its workspace has the library "{library}" and the program "{program}"'))
def workspace(repo, library, program):
    with (repo / "Cargo.toml").open("a") as f:
        f.write('\n[workspace]\nmembers = ["crates/*"]\n')
    for name, file in ((library, "lib.rs"), (program, "main.rs")):
        (repo / "crates" / name / "src").mkdir(parents=True)
        (repo / "crates" / name / "src" / file).write_text("")
        (repo / "crates" / name / "Cargo.toml").write_text(f'[package]\nname = "{name}"\nversion = "0.1.0"\n')


@when(parsers.parse('a person writes "{text}" in the page'))
def person_writes(repo, text):
    page(repo).write_text(page(repo).read_text().replace("## Supported", f"{text}\n\n## Supported", 1))


@when(parsers.re(r'a person changes "(?P<old>.+)" to "(?P<new>.*)" in the page'))
def person_changes(pubtest_ctx, repo, old, new):
    text = page(repo).read_text()
    assert old in text, old
    changed = text.replace(old, new)
    page(repo).write_text(changed)
    pubtest_ctx.page_left = changed


@when(parsers.parse('a person names the section "{old}" "{new}" in the page'))
def person_renames(pubtest_ctx, repo, old, new):
    text = page(repo).read_text()
    for end in ("begin", "end"):
        text = text.replace(f"pubrules:{end} {old} -->", f"pubrules:{end} {new} -->")
    page(repo).write_text(text)
    pubtest_ctx.page_left = text


@then("the page is as the person left it")
def page_left(pubtest_ctx, repo):
    assert page(repo).read_text() == pubtest_ctx.page_left


@given(parsers.parse('the page is a symbolic link to "{path}"'))
def linked(repo, path):
    (repo / path).parent.mkdir(parents=True, exist_ok=True)
    page(repo).rename(repo / path)
    page(repo).symlink_to(path)


@then("the page is still a symbolic link")
def still_linked(repo):
    assert page(repo).is_symlink()


@then(parsers.parse('the page has the sections "{names}"'))
def sections(repo, names):
    assert re.findall(r"pubrules:begin (\S+)", page(repo).read_text()) == names.split(", ")


@then("the page's table says")
def table(repo, datatable):
    rows = [[c.strip() for c in line.strip("|").split(" | ")]
            for line in page(repo).read_text().splitlines() if line.startswith("| ")]
    said = {row[0]: dict(zip(rows[0][1:], row[1:], strict=True)) for row in rows[1:]}
    events = datatable[0][1:]
    for check, *wanted in datatable[1:]:
        assert said[check] == {COLUMNS[e]: yes for e, yes in zip(events, wanted, strict=True)}, check


@then("the audit's check of SECURITY.md finds nothing")
def audit_finds_nothing(repo):
    found = []
    audit = SimpleNamespace(find=lambda *what: found.append(what), evidence=lambda *_: None)
    audit_prepare.check_security(SimpleNamespace(dir=repo, root=repo, rel=lambda p: p.name), audit)
    assert not found, found


@then("each CI job pubrules has is described, and no other")
def jobs_described():
    assert {k: set(v) for k, v in pages.WORDS.items()} == {k: set(v) for k, v in ci.JOBS.items()}
    assert {job for job, words in pages.WORDS["rust"].items() if words is None} <= set(standard.JOBS)


@then("each job pubrules writes into ci.yml beside the plan's is described, and no other")
def ci_jobs_described():
    """Every job ci_workflow writes, by the keys its source gives them."""
    source = (HERE / "src" / "pubrules" / "ci.py").read_text()
    writer = source[source.index("def ci_workflow("):source.index("# What each kind's entry workflow is for")]
    written = set(re.findall(r'(?:"|\\n)  ([a-z-]+):\\n', writer))
    assert written == {"ci", *pages.CI_JOBS}


@then("each make target of the Rust standard that CI runs is described, and no other")
def targets_described():
    assert set(pages.TARGETS) == {t for targets in standard.JOBS.values() for t in targets}


@then("what a job runs where the ci block doesn't say is what its workflow runs")
def defaults_held():
    shipped = HERE / ".github" / "workflows"
    inputs = {name: yaml.safe_load((shipped / name).read_text())[True]["workflow_call"]["inputs"]
              for name in ("rust-ci.yml", "python-ci.yml", "node-ci.yml")}
    for name, value in pages.DEFAULTS.items():
        assert json.loads(inputs["rust-ci.yml"][name]["default"]) == json.loads(value), name
    for language, command in pages.DEFAULT_TEST.items():
        assert inputs[f"{language}-ci.yml"]["test"]["default"] == command, language


@then("each kind of file CI's plan leaves unread is described, and no other")
def unread_described():
    assert tuple(sorted(pages.UNREAD)) == tuple(sorted(ci.NOCODE))


def sectioned(path, names):
    path.write_text("# demo\n\n" + "\n".join("\n".join(pages.marks(n)) for n in names.split(", ")) + "\n")


@given(parsers.re(r'its README has the sections "(?P<names>[^"]+)"$'))
def readme(pubtest_ctx, repo, names):
    sectioned(repo / "README.md", names)
    pubtest_ctx.readme = (repo / "README.md").read_text()


@given(parsers.re(r'its README has the sections "(?P<names>[^"]+)" and the line "(?P<line>.+)"'))
def readme_line(repo, names, line):
    sectioned(repo / "README.md", names)
    with (repo / "README.md").open("a") as f:
        f.write(f"\n{line}\n")


@given(parsers.parse('the README in "{folder}" has the sections "{names}"'))
def readme_in(repo, folder, names):
    sectioned(repo / folder / "README.md", names)


@given("its README only shows the comments")
def readme_shows(pubtest_ctx, repo):
    begin, end = pages.marks("install")
    pubtest_ctx.readme = f"# demo\n\nPut `{begin}` in it:\n\n````markdown\n```\n{begin}\n```\n{end}\n````\n"
    (repo / "README.md").write_text(pubtest_ctx.readme)


@given("its README has a section between code within a line and a code block")
def readme_between(repo):
    begin, end = pages.marks("security")
    (repo / "README.md").write_text(f"# demo\n\n```x``` is code.\n\n{begin}\n{end}\n\n```sh\ndemo\n```\n\n" + "\n".join(pages.marks("versioning")) + "\n")


@then("its README is as it was")
def readme_same(pubtest_ctx, repo):
    assert (repo / "README.md").read_text() == pubtest_ctx.readme


@then(parsers.parse('the README has "{one}" under "{first}" and "{two}" under "{second}"'))
def readme_under(repo, one, first, two, second):
    heading, held = None, {}
    for line in (repo / "README.md").read_text().splitlines():
        if line.startswith("#"):
            heading = line.lstrip("# ")
        elif "pubrules:begin" in line:
            held[line.split()[2]] = heading
    assert (held[one], held[two]) == (first, second), held


@given("nothing releases it")
def nothing_releases(repo):
    (repo / "release.json").unlink()


@then(parsers.parse('the README has the headings "{names}"'))
def readme_headings(pubtest_ctx, repo, names):
    pubtest_ctx.readme = (repo / "README.md").read_text()
    assert re.findall(r"^#+ (.+)$", pubtest_ctx.readme, re.M) == names.split(", ")


@then("the README is as the first run left it")
def readme_again(pubtest_ctx, repo):
    assert (repo / "README.md").read_text() == pubtest_ctx.readme


@given(parsers.parse('its pyproject.toml has the command "{command}" and goes to PyPI'))
def to_pypi(repo, run_pubrules, command):
    path = repo / "pyproject.toml"
    path.write_text(path.read_text().replace(
        'version = "0.1.0"\n', 'version = "0.1.0"\nrequires-python = ">=3.11"\nlicense = "Apache-2.0"\n')
        + f'\n[project.scripts]\n{command} = "demo:main"\n')
    (repo / "LICENSE").write_text("Apache\n")
    configure(repo, wheel={"pypi": True})
    run_pubrules("sync")


@given(parsers.parse('its workspace releases the library "{library}" and the program "{program}"'))
def released_workspace(repo, library, program):
    workspace(repo, library, program)
    with (repo / "Cargo.toml").open("a") as f:
        f.write('\n[workspace.package]\nrust-version = "1.88"\nlicense = "MIT"\n')
    (repo / "LICENSE").write_text("MIT\n")
    for name in (library, program):
        path = repo / "crates" / name / "Cargo.toml"
        path.write_text(path.read_text() + "rust-version.workspace = true\nlicense.workspace = true\n")
    held = json.loads((repo / "release.json").read_text())
    (repo / "release.json").write_text(json.dumps({"corpus": "corpus", "keys": held["keys"], "packages": [
        {"name": n, "manifest": {"kind": "cargo-package", "path": f"crates/{n}/Cargo.toml"}} for n in (library, program)]}))
    configure(repo, crates={"crates_io": True, "binaries": ["x86_64-unknown-linux-musl"]})


@given(parsers.parse('a Node package "{name}" on GitHub as "{slug}"'))
def node_package(repo, run_pubrules, name, slug):
    assert run_pubrules("init", "--kind=utility").code == 0
    (repo / "package.json").write_text(json.dumps({
        "name": name, "version": "0.1.0", "engines": {"node": ">=20"}, "repository": f"https://github.com/{slug}"}))
    release(repo, name, "npm", "package.json")


def _option(*flags, metavar=None, required=False, said=""):
    return {"flags": list(flags), "metavar": metavar, "takes_value": metavar is not None, "repeatable": False,
            "required": required, "help": said}


def _command(path, said, writes, kind=("person", "llm"), **more):
    return {"name": path.split()[-1], "path": path, "help": said, "for": list(kind), "writes": writes, "json": False,
            "options": [], "operands": [], "variables": [], "examples": [], "commands": [], **more}


def answer(repo, name, said):
    """A stand-in for the program in the repository's .venv, which answers --describe with `said`."""
    bin_ = repo / ".venv" / "bin"
    bin_.mkdir(parents=True, exist_ok=True)
    (repo / ".venv" / f"{name}.json").write_text(json.dumps(said))
    path = bin_ / name
    path.write_text(f'#!/bin/sh\n[ "$1" = --describe ] || exit 2\ncat "{repo}/.venv/{name}.json"\n')
    path.chmod(0o755)


def _said(repo, name):
    return json.loads((repo / ".venv" / f"{name}.json").read_text())


def has_script(repo, name):
    with (repo / "pyproject.toml").open("a") as f:
        f.write(f'\n[project.scripts]\n{name} = "demo:main"\n')


@given(parsers.parse('its program "{name}" describes itself'))
def describes(repo, name):
    has_script(repo, name)
    answer(repo, name, {
        "schema": "pubcli.describe/1", "program": name, "version": "1.2.3", "summary": "Paint.",
        "options": [_option("-h", "--help", said="show this help and exit")],
        "variables": [{"name": "DEMO_HOME", "help": "where paint is"}, {"name": "NO_COLOR", "help": "no colour when set"}],
        "exit_codes": [{"code": 0, "name": "ok"}, {"code": 2, "name": "usage"}],
        "commands": [
            _command("paint", "Paint a *wall*, `a|b` at a time.", "local",
                     operands=[{"name": "colour", "metavar": "COLOUR", "optional": True, "repeatable": True, "help": "which"}],
                     options=[_option("-s", "--size", metavar=["OLD", "NEW"], required=True, said="how large"),
                              _option("--check", said="change nothing")]),
            _command("shared", "What others share.", None, commands=[_command("shared wash", "Wash it.", "remote")]),
            _command("tick", "Tick.", False, kind=("machine",))]})


@given(parsers.parse('its program "{name}" has the option "{flag}" too'))
def another_option(repo, name, flag):
    said = _said(repo, name)
    said["commands"][0]["options"].append(_option(flag))
    answer(repo, name, said)


@given(parsers.parse('a newer pubcli words what it gives "{name}" differently, and says more'))
def newer_pubcli(repo, name):
    said = _said(repo, name)
    for given in (*said["options"], said["variables"][1], said["commands"][0]["options"][-1]):
        given["help"] = "other words"
    said["exit_codes"].append({"code": 99, "name": "new"})
    said["options"][0]["default"] = said["commands"][0]["options"][0]["default"] = None
    said["commands"][0]["exit_codes"] = [0, 1]
    answer(repo, name, said)


@when("a program with one command of each kind is built with pubcli", target_fixture="plain")
def plain_program():
    program = pubcli.Program("demo", "1", summary="Demo.")
    for kind in (None, "local", "remote", "severe"):
        program.command(f"do-{kind or 'read'}", help="Do it.", writes=kind, examples=["demo"], audience=("person",),
                        **({"confirm": "NAME"} if kind == "severe" else {}))(lambda ctx: 0)
    program.commands["do-read"].json().plain()
    return program.describe()


@then("interface.json would have none of its options but those for what each command changes")
def only_by_change(plain):
    assert not programs.does(plain)["options"]
    assert not programs.variables_of(plain)
    for command in plain["commands"]:
        assert {tuple(o["flags"]) for o in programs.does(command)["options"]} <= programs.shared_options(command), command["path"]


@then("none of those options would be in the section")
def none_told(plain):
    assert all("help" not in o for c in plain["commands"] for o in programs.does(c)["options"])


@given(parsers.parse('the program "{name}" is gone'))
def gone(repo, name):
    (repo / ".venv" / "bin" / name).unlink()


@given(parsers.parse('its manifest installs the program "{name}"'))
def manifest_installs(repo, name):
    has_script(repo, name)


@given("its interface.json is of another schema")
def other_schema(repo):
    has_script(repo, "demo")
    (repo / "interface.json").write_text('{"schema": "pubrules.interface/9", "interface": []}\n')


@given("it installs no program")
def installs_none():
    """As the package starts."""


@when(parsers.parse('a person changes "{old}" to "{new}" in the README'))
def readme_changes(repo, old, new):
    text = (repo / "README.md").read_text()
    assert old in text, old
    (repo / "README.md").write_text(text.replace(old, new))


@given(parsers.parse('its program "{name}" isn\'t installed'))
def not_installed(repo, name):
    has_script(repo, name)


@given(parsers.parse('its program "{name}" doesn\'t know --describe'))
def no_describe(repo, name):
    has_script(repo, name)
    answer(repo, name, {"usage": name})


def interface(repo):
    return (repo / "interface.json").read_text()


@then(parsers.parse('interface.json has a line for the program and for each of "{paths}"'))
def interface_lines(repo, paths):
    lines = [json.loads(line.rstrip(",")) for line in interface(repo).splitlines()[1:-1]]
    assert [line.get("command") for line in lines] == [None, *paths.split(", ")]
    assert json.loads(interface(repo))["interface"] == lines


@then("interface.json has no version")
def interface_bare(repo):
    for word in ("version", "1.2.3"):
        assert f'"{word}"' not in interface(repo)
