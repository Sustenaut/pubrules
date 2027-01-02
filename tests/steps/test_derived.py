"""Steps for the generated files: `pubrules derived`, and what sync makes of a built one."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import yaml
from pytest_bdd import given, parsers, scenarios, then, when

scenarios("derived.feature")

# The generator: gen.txt holds what source.txt says, once it has run.
MAKE = 'import pathlib\npathlib.Path("gen.txt").write_text(pathlib.Path("source.txt").read_text())\n'


def _git(repo, *args):
    subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True)


def _config(repo):
    return json.loads((repo / "pubrules.json").read_text())


def _write_config(repo, config):
    (repo / "pubrules.json").write_text(json.dumps(config, indent=2) + "\n")


def _file(repo, path, write):
    config = _config(repo)
    for entry in config["derived"]["files"]:
        if entry["path"] == path:
            entry["write"] = write
    _write_config(repo, config)


@given(parsers.parse('a git repository whose "{made}" is made from "{source}" by "{script}"'))
def generated(repo, made, source, script):
    (repo / script).write_text(MAKE)
    (repo / source).write_text("one")
    (repo / made).write_text("one")
    _write_config(repo, {"kind": "utility", "derived": {"files": [{"path": made, "write": ["python3", script]}]}})
    _git(repo, "init", "--quiet")
    _git(repo, "add", "-A")
    _git(repo, "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "--quiet", "-m", "seed")


@given(parsers.parse('its pyproject.toml has a [tool.pubdep] table for the package "{name}"'))
def pubdep_table(repo, name):
    (repo / "pyproject.toml").write_text(f'[project]\nname = "{name}"\nversion = "0.1.0"\n\n'
                                         '[tool.coverage.run]\npatch = ["subprocess"]\nparallel = true\n\n'
                                         "[tool.pubdep]\ntier = 2\n")
    (repo / "src" / name).mkdir(parents=True)
    (repo / "src" / name / "__init__.py").write_text("")
    pubdep(repo, "exit 0")


def pubdep(repo, then):
    """A stand-in pubdep in the repository's .venv, which `derived` puts first on PATH:
    `cublets --write` writes the record where pubdep would. Another command fails, as argparse's does."""
    bin_ = repo / ".venv" / "bin"
    bin_.mkdir(parents=True, exist_ok=True)
    path = bin_ / "pubdep"
    path.write_text(f'#!/bin/sh\n[ "$1" = cublets ] || exit 2\n'
                    f'if [ "$2" = --write ]; then for d in src/*/; do echo "{{}}" > "$d/cublets.json"; done; '
                    f"exit 0; fi\n{then}\n")
    path.chmod(0o755)


@given("the package it names has no directory")
def no_directory(repo):
    (repo / "src" / "demo" / "__init__.py").unlink()


@then(parsers.parse('it lists only "{path}"'))
def lists_only(result, path):
    assert [d["path"] for d in json.loads(result.stdout)] == [path], result.stdout


@given("a pubdep whose check fails")
def failing_pubdep(repo):
    pubdep(repo, 'echo "item x uses a higher tier" >&2; exit 1')


@given(parsers.parse('"{source}" changes, and nothing makes "{made}" again'))
def source_changes(repo, source, made):
    (repo / source).write_text("two")


@given(parsers.parse('the derived block\'s file "{path}" is made by a command that fails'))
def fails(repo, path):
    _file(repo, path, ["python3", "-c", "raise SystemExit(3)"])


@given(parsers.parse('the derived block\'s file "{path}" is made by a command that spoils it and fails'))
def spoils(repo, path):
    _file(repo, path, ["python3", "-c", f"open({path!r}, 'w').write('spoiled'); raise SystemExit(3)"])


@given(parsers.parse('the file "{path}" was edited by hand to "{text}", not committed'))
def edited_by_hand(repo, path, text):
    (repo / path).write_text(text)


@given(parsers.parse('the derived block\'s file "{path}" is made by a command that makes nothing'))
def makes_nothing(repo, path):
    _file(repo, path, ["python3", "-c", "pass"])


@given(parsers.re(r'the derived block\'s file "(?P<path>[^"]+)" is made by "(?P<command>[^"]+)"$'))
def made_by(repo, path, command):
    _file(repo, path, command.split())


@given("the derived block says the files are built")
def built(repo):
    config = _config(repo)
    config["derived"]["built"] = True
    _write_config(repo, config)


@given(parsers.parse('"{path}" is not committed'))
def not_committed(repo, path):
    _git(repo, "rm", "--cached", "--quiet", path)
    (repo / path).unlink()


@given("a .gitignore whose last line has no line end")
def gitignore(repo):
    (repo / ".gitignore").write_text(".env\n.venv\n/scratch")


@given(parsers.parse("pubrules.json's derived block is '{text}'"))
def derived_block(repo, text):
    config = _config(repo)
    config["derived"] = json.loads(text)
    _write_config(repo, config)


@given(parsers.parse("pubrules.json's wheel block is '{text}'"))
def wheel_block(repo, text):
    config = _config(repo)
    config["wheel"] = json.loads(text)
    _write_config(repo, config)


@then(parsers.re(r'it lists "(?P<path>[^"]+)" made by "(?P<write>[^"]+)"(?:, checked by "(?P<check>[^"]+)")?, '
                 r"(?P<kind>committed|built)$"))
def lists(result, path, write, check, kind):
    found = {d["path"]: d for d in json.loads(result.stdout)}
    assert found[path] == {"path": path, "write": write.split(), **({"check": check.split()} if check else {}),
                           "kind": "commit" if kind == "committed" else "build"}, found


@then(parsers.parse('git no longer tracks "{path}", which is still there'))
def untracked(repo, path):
    done = subprocess.run(["git", "ls-files", "--", path], cwd=repo, capture_output=True, text=True, check=True)
    assert done.stdout == "" and (repo / path).is_file()


WHEEL = os.path.join(".github", "workflows", "wheel.yml")


@then(parsers.parse('wheel.yml makes the built files with "{command}" before it builds the wheel'))
def wheel_makes(repo, command):
    text = (repo / WHEEL).read_text()
    assert "tests/install-lock .venv/bin/pip" in text
    assert text.index("tests/install-lock") < text.index(command) < text.index("pip wheel"), text


@then("wheel.yml holds the wheel to what the release records before it attaches it")
def wheel_held(repo):
    text = (repo / WHEEL).read_text()
    command = '.venv/bin/pubrules derived --wheel "dist/$wheel"'
    assert text.index("pip wheel") < text.index(command) < text.index("gh release upload"), text


def _sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


@given(parsers.parse('the command that makes "{path}" prints "{text}" too'))
def prints_too(repo, path, text):
    (repo / "make.py").write_text(MAKE + f"print({text!r}, flush=True)\n")


@then(parsers.parse('it prints the SHA-256 of "{text}" as the sum of "{path}", and nothing else'))
def prints_sum(result, text, path):
    assert result.stdout == f"{path} sha256:{_sha(text)}\n", result.stdout


@then("it prints nothing on stdout")
def prints_nothing(result):
    assert result.stdout == ""


@given(parsers.parse("its release.json is '{text}'"))
def release_json(repo, text):
    (repo / "release.json").write_text(text)


@then(parsers.parse('release.json\'s {where} has the security facts "{facts}"'))
def has_facts(repo, where, facts):
    found = json.loads((repo / "release.json").read_text())
    holder = found if where == "top" else found["packages"][0]
    assert [f["name"] for f in holder["security"]["facts"]] == facts.split(", "), found
    assert holder["security"]["facts"][-1]["run"] == ".venv/bin/pubrules derived --sums"


@given(parsers.parse('its pyproject.toml is at version "{version}"'))
def at_version(repo, version):
    path = repo / "pyproject.toml"
    text = path.read_text() if path.is_file() else '[project]\nname = "demo"\nversion = "0"\n'
    path.write_text(re.sub(r'^version = .*$', f'version = "{version}"', text, flags=re.M))


def _line(sums):
    """`PATH=TEXT,...` as the changelog's line of the built files holding those texts."""
    parts = [part.split("=") for part in sums.split(",")]
    return "- built files: `" + ", ".join(f"{path} sha256:{_sha(text)}" for path, text in parts) + "`"


@given(parsers.parse('its CHANGELOG.md\'s release "{version}" has the change "{change}" and the security lines "{lines}"'))
def changelog(repo, version, change, lines):
    said = {"none": [], "unreadable": ["- built files: `wrote gen.txt`"]}.get(lines)
    said = [_line(one) for one in lines.split()] if said is None else said
    change = _line(change) if "=" in change else f"- {change}"
    (repo / "CHANGELOG.md").write_text("\n".join([
        "# Changelog", "", f"## {version} - 2027-01-02", "", "### Fixed", change, "", "### Security checks",
        "- approved_by: octo-cat", *said, "", "## 1.0.0 - 2026-12-01", "", "### Security checks", _line("gen.txt=one"), ""]))


@given(parsers.parse('a wheel "{name}" whose "{inside}" holds "{text}"'))
def wheel_file(repo, name, inside, text):
    with zipfile.ZipFile(repo / name, "w") as held:
        held.writestr("demo/__init__.py", "")
        if text != "nothing":
            held.writestr(inside, text)


@then(parsers.parse("it exits {code:d}"))
def exits(result, code):
    assert result.code == code, result.stdout + result.stderr


@then(parsers.parse('what it says includes "{text}"'))
def says(result, text):
    assert text in result.stdout + result.stderr, result.stdout + result.stderr


OWN = Path(__file__).resolve().parents[2]

# Stands in for the lock: a .venv with pubrules, and a pip that installs the checkout's program
# only when it is asked to install the checkout.
LOCK = """#!/bin/sh
printf '#!/bin/sh\\nexec "{python}" -m pubrules.cli "$@"\\n' > .venv/bin/pubrules
printf '#!/bin/sh\\ncase "$*" in install*"-e .") cp own-program .venv/bin/{program};; *) exit 1;; esac\\n' > .venv/bin/pip
chmod +x .venv/bin/pubrules .venv/bin/pip
"""


@given(parsers.parse('its lock installs pubrules, and "{path}" is made by "{program}", the checkout\'s own program'))
def own_program(repo, path, program):
    _file(repo, path, [program])
    (repo / "own-program").write_text("#!/bin/sh\npython3 make.py\n")
    (repo / "own-program").chmod(0o755)
    (repo / "tests").mkdir(exist_ok=True)
    (repo / "tests" / "install-lock").write_text(LOCK.format(python=sys.executable, program=program))
    (repo / "tests" / "install-lock").chmod(0o755)


@when(parsers.parse("the steps of {workflow} that make the built files run"), target_fixture="made_again")
def steps_run(repo, workflow):
    if workflow == "wheel.yml":
        from pubrules import wheel  # noqa: PLC0415
        text, last = wheel.render({"pypi": False}, ["gen.txt"], "ubuntu-latest"), "derived --write --built"
    else:
        text, last = (OWN / ".github" / "workflows" / workflow).read_text(), "derived --recorded"
    script = next(step["run"] for step in next(iter(yaml.safe_load(text)["jobs"].values()))["steps"]
                  if last in step.get("run", "")).splitlines()
    start = next(n for n, line in enumerate(script) if "-m venv .venv" in line)
    end = next(n for n, line in enumerate(script) if last in line)
    return subprocess.run(["bash", "-eo", "pipefail", "-c", "\n".join(script[start:end + 1])], cwd=repo,
                          capture_output=True, text=True, check=False)


@then(parsers.parse('they succeed, and the file "{path}" holds "{text}"'))
def they_succeed(repo, made_again, path, text):
    assert made_again.returncode == 0, made_again.stdout + made_again.stderr
    assert (repo / path).read_text() == text
STANDARD = "plugins/rust-crate-quality/rust-crate-standard.md"


@given("a folder that holds only the standard's text", target_fixture="folder")
def standard_folder(tmp_path):
    folder = tmp_path / "worktree"
    (folder / STANDARD).parent.mkdir(parents=True)
    (folder / "src" / "pubrules").mkdir(parents=True)
    shutil.copy(OWN / STANDARD, folder / STANDARD)
    return folder


@when("python -m pubrules.standard runs there")
def standard_runs(folder):
    subprocess.run([sys.executable, "-m", "pubrules.standard"], cwd=folder, check=True, capture_output=True)


@then("the folder's src/pubrules/standard.json is made, and is pubrules' own")
def standard_made(folder):
    made = (folder / "src" / "pubrules" / "standard.json").read_bytes()
    assert made == (OWN / "src" / "pubrules" / "standard.json").read_bytes()
