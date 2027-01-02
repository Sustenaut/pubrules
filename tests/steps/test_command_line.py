"""Steps for pubrules' command line as a whole: what pubcli checks, what the
workflows type, and the code each kind of failure ends with."""

from __future__ import annotations

import ast
import os
import re
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

import yaml
from packaging.requirements import Requirement
from pytest_bdd import given, parsers, scenarios, then, when

from pubrules import cli, nightly, stopped, wave_pins
from pubtest.core import Result

SOURCE = Path(__file__).resolve().parents[2]
PACKAGE = SOURCE / "src" / "pubrules"
# A pubrules command where a shell or make runs it, up to the line's end. A
# word after `pubrules` in a sentence is none: those are not at a command's place.
TYPED = re.compile(r"""(?:^|[\s@])(?:\S*\.venv/bin/|\S*\.pubrules/bin/|\./|"\$RUNNER_TEMP/pubrules/bin/)pubrules"?\s+([a-z-]+(?:\s.*)?$)""")

scenarios("command-line.feature")


@when("pubcli checks the installed pubrules", target_fixture="result")
def pubcli_checks(pubtest_ctx):
    """With no token in the environment: pubcli refuses to run a program it could hand one."""
    here = Path(sys.executable).parent
    env = {"PATH": f"{here}{os.pathsep}/usr/bin{os.pathsep}/bin", "HOME": os.environ["HOME"]}
    argv = [str(here / "pubcli"), "check", "--program", f"pubrules={here / 'pubrules'}"]
    done = subprocess.run(argv, env=env, capture_output=True, text=True, check=False, timeout=120)
    return pubtest_ctx.ran(Result(argv=argv, code=done.returncode, stdout=done.stdout, stderr=done.stderr))


@when("I look for the modules that import pubcli", target_fixture="importers")
def importers():
    def takes(path):
        for node in ast.walk(ast.parse(path.read_text())):
            names = [a.name for a in node.names] if isinstance(node, ast.Import) else [node.module or ""] if isinstance(
                node, ast.ImportFrom) else []
            if any(name.split(".")[0] == "pubcli" for name in names):
                return True
        return False
    return sorted(p.relative_to(PACKAGE).as_posix() for p in PACKAGE.rglob("*.py") if takes(p))


@then(parsers.parse('they are "{name}"'))
def they_are(importers, name):
    assert importers == [name]


@when("I compare the suite's pins with what pubrules requires", target_fixture="left_out")
def left_out():
    import tomllib  # noqa: PLC0415
    pins = {}
    for line in (SOURCE / "tests/requirements.txt").read_text().splitlines():
        if "==" in line and not line.startswith("#"):
            one = Requirement(line.split(" #")[0])
            pins[one.name.lower()] = next(iter(one.specifier)).version
    needed = [Requirement(r) for r in tomllib.loads((SOURCE / "pyproject.toml").read_text())["project"]["dependencies"]]
    assert needed
    return [str(r) for r in needed if r.name.lower() not in pins or not r.specifier.contains(pins[r.name.lower()])]


@then("no requirement is left out")
def none_left_out(left_out):
    assert left_out == []


def _steps(node):
    """Every script a workflow's steps run."""
    if isinstance(node, dict):
        if isinstance(node.get("run"), str):
            yield node["run"]
        node = list(node.values())
    for one in node if isinstance(node, list) else []:
        yield from _steps(one)


@when("I read the pubrules commands in the workflows and templates", target_fixture="typed")
def typed():
    """Each one's words, a continued line joined, a variable standing for a 1."""
    found = []
    files = [*(SOURCE / ".github/workflows").glob("*.yml"), *SOURCE.glob("*.mk"), SOURCE / "Makefile",
             *(p for p in (PACKAGE / "templates").rglob("*") if p.suffix in {".yml", ".mk"})]
    for path in files:
        text = "\n".join(_steps(yaml.safe_load(path.read_text()))) if path.suffix == ".yml" else path.read_text()
        text = re.sub(r"\\\n\s*", " ", text)
        for line in text.splitlines():
            if line.lstrip().startswith("#") or not (said := TYPED.search(line)):
                continue
            words = re.split(r"\s(?:\||>|2>|&&|#)|;", said[1])[0]
            words = re.sub(r"\$\$?(?:\([^)]*\)|\{[^}]*\}|\w+)", "1", words)
            # An array's words, given only sometimes: `"${more[@]}"`.
            found.append((path.name, shlex.split(words)))
    assert len(found) > 25, found
    return found


def _taken(words):
    return cli.program.parser.parse_args(words)


@then("pubrules takes each of them")
def takes_each(typed):
    wrong = []
    for name, words in typed:
        try:
            _taken(words)
        except (Exception, SystemExit) as e:  # noqa: BLE001 - whatever a parser refuses with
            if getattr(e, "code", None) == 0:  # --help
                continue
            wrong.append((name, " ".join(words), str(e)))
    assert wrong == []


@then('each one that asks first has "--yes"')
def each_says_yes(typed):
    """`make protect` is left to ask: a person runs it. So is `--stage wait`, which only reads."""
    def asks(words):
        return "--help" not in words and hasattr(_taken(words), "yes") and "wait" not in words and "--check" not in words
    silent = [(name, words) for name, words in typed
              if name.endswith(".yml") and asks(words) and "--yes" not in words]
    assert silent == []
    assert any("--yes" in words for _, words in typed)


@given(parsers.re(r'pubrules\' library stops as (?P<kind>\w+), saying "(?P<text>[^"]+)"'))
def library_stops(monkeypatch, repo, kind, text):
    from pubrules import gherkin  # noqa: PLC0415
    (repo / "pubrules.json").write_text('{"kind": "utility"}')

    def stop(*_):
        raise getattr(stopped, kind)(f"pubrules: {text}")
    monkeypatch.setattr(gherkin, "main", stop)


@given(parsers.parse('pubrules\' record stops, saying "{text}"'))
def record_stops(monkeypatch, text):
    def stop(*_):
        raise stopped.Bad(text)
    monkeypatch.setattr(nightly, "record", stop)


@given(parsers.parse('"{program}" is not installed'))
def not_installed(monkeypatch, tmp_path_factory, program):
    """A PATH that holds git alone."""
    git = shutil.which("git")
    assert git and program != "git"
    only = tmp_path_factory.mktemp("bin")
    (only / "git").symlink_to(git)
    monkeypatch.setenv("PATH", str(only))


@given(parsers.re(r'pubrules\' (?P<library>record|wave pins) breaks, saying "(?P<text>[^"]+)"'))
def library_breaks(monkeypatch, library, text):
    def broken(*_):
        raise RuntimeError(text)
    monkeypatch.setattr(*((nightly, "record") if library == "record" else (wave_pins, "run")), broken)


@given("pubrules' record opens a file that isn't there")
def record_misses_a_file(monkeypatch, tmp_path):
    monkeypatch.setattr(nightly, "record", lambda *_: (tmp_path / "gone.json").read_text())


@then(parsers.parse('the last line on stderr mentions "{text}"'))
def last_line_mentions(pubtest_ctx, text):
    assert text in pubtest_ctx.outcome.stderr.splitlines()[-1]


@when("I list the kinds pubrules' library stops with", target_fixture="kinds")
def kinds():
    return [k for k in vars(stopped).values() if isinstance(k, type) and issubclass(k, stopped.Stopped) and k is not stopped.Stopped]


@then("each has its own code")
def each_coded(kinds):
    codes = [cli.KINDS[k]("").code for k in kinds]
    assert kinds and len(set(codes)) == len(codes) and 1 not in codes, codes


@then(parsers.parse('the last line on stderr is "{line}"'))
def last_line(pubtest_ctx, line):
    assert pubtest_ctx.outcome.stderr.splitlines()[-1] == line
