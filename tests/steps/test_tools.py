"""Steps for tools.feature: `pubrules tools install`."""

from __future__ import annotations

import hashlib
import io
import json
import os
import subprocess
import sys
import tarfile
from pathlib import Path

import pytest
from pytest_bdd import given, parsers, scenarios, then, when

scenarios("tools.feature")


@pytest.fixture
def world(tmp_path):
    fakes = tmp_path / "fakes"
    fakes.mkdir()
    for tool in ("gh", "cargo"):
        # Each records its arguments; gh's exit status comes from a file.
        (fakes / tool).write_text(f'#!/bin/sh\necho "$@" >> "{tmp_path}/{tool}.args"\n'
                                  f'exit $(cat "{tmp_path}/{tool}.status" 2>/dev/null || echo 0)\n')
        (fakes / tool).chmod(0o755)
    return {"root": tmp_path, "dir": tmp_path / "bin", "fakes": fakes}


def script(says: str) -> bytes:
    return f'#!/bin/sh\necho "{says}"\n'.encode()


@given(parsers.parse('a prebuilt "{name}" {version} archive whose binary says "{says}"'))
def archive(world, name, version, says):
    path = world["root"] / f"{name}-{version}.tar.gz"
    data = script(says)
    with tarfile.open(path, "w:gz") as tar:
        info = tarfile.TarInfo(f"{name}-{version}/{name}")
        info.size, info.mode = len(data), 0o755
        tar.addfile(info, io.BytesIO(data))
    world.update(archive=path, name=name, version=version)


def pin(world, sha256: str, attested_by: str | None = None) -> None:
    entry = {"url": world["archive"].as_uri(), "sha256": sha256, "path": f"{world['name']}-{world['version']}/{world['name']}"}
    if attested_by:
        entry["attested_by"] = attested_by
    tools = {"tools": {world["name"]: {"crate": f"{world['name']}-crate", "bin": world["name"],
                                       "versions": {world["version"]: {"x86_64-unknown-linux-musl": entry}}}}}
    world["tools"] = world["root"] / "tools.json"
    world["tools"].write_text(json.dumps(tools))


@given(parsers.parse('tools.json pins "{name}" {version} to that archive\'s sha256'))
def pinned(world, name, version):
    pin(world, hashlib.sha256(world["archive"].read_bytes()).hexdigest())


@given(parsers.parse('tools.json pins "{name}" {version} to that archive\'s sha256, attested by "{repository}"'))
def pinned_attested(world, name, version, repository):
    pin(world, hashlib.sha256(world["archive"].read_bytes()).hexdigest(), repository)


@given(parsers.parse('tools.json pins "{name}" {version} to another sha256'))
def pinned_other(world, name, version):
    pin(world, "0" * 64)


@given("the archive's own .sha256 file matches the archive")
def sidecar(world):
    digest = hashlib.sha256(world["archive"].read_bytes()).hexdigest()
    Path(f"{world['archive']}.sha256").write_text(f"{digest}  {world['archive'].name}\n")


@given(parsers.parse("gh attestation verify {outcome}"))
def gh_outcome(world, outcome):
    (world["root"] / "gh.status").write_text("1" if outcome == "fails" else "0")


@given(parsers.parse('the directory holds a "{name}" that says "{says}"'))
def holds(world, name, says):
    world["dir"].mkdir(parents=True, exist_ok=True)
    (world["dir"] / name).write_bytes(script(says))
    (world["dir"] / name).chmod(0o755)


def run(world, args: list[str]) -> None:
    env = {**os.environ, "PATH": f"{world['fakes']}{os.pathsep}{os.environ['PATH']}"}
    world["run"] = subprocess.run([sys.executable, "-c", "import sys; from pubrules.cli import main; sys.exit(main())", "tools", *args], capture_output=True, text=True,
                                  env=env, check=False)


@when(parsers.parse('I run pubrules tools "{words}"'))
def run_tools(world, words):
    first, *rest = words.split()
    run(world, [first, *rest, "--dir", str(world["dir"]), "--target", "x86_64-unknown-linux-musl",
                "--tools", str(world["tools"])])


@when(parsers.parse('I run pubrules tools "{words}" on pubrules\' own tools.json'))
def run_own(world, words):
    run(world, words.split())


@then("it succeeds")
def succeeds(world):
    assert world["run"].returncode == 0, (world["run"].stdout, world["run"].stderr)


@then("it fails")
def fails(world):
    assert world["run"].returncode != 0, (world["run"].stdout, world["run"].stderr)


@then(parsers.parse('stdout mentions "{text}"'))
def stdout_mentions(world, text):
    assert text in world["run"].stdout, world["run"].stdout


@then(parsers.parse('stderr mentions "{text}"'))
def stderr_mentions(world, text):
    assert text in world["run"].stderr, world["run"].stderr


@then(parsers.parse('"{name}" in the directory says "{says}"'))
def installed(world, name, says):
    out = subprocess.run([str(world["dir"] / name), "--version"], capture_output=True, text=True, check=True)
    assert out.stdout.strip() == says


@then(parsers.parse('the directory has no "{name}"'))
def absent(world, name):
    assert not (world["dir"] / name).exists()


@then(parsers.parse('gh was asked to verify the archive with "{flag}"'))
def gh_asked(world, flag):
    args = (world["root"] / "gh.args").read_text()
    assert args.startswith("attestation verify ") and flag in args and world["archive"].name in args, args


@then(parsers.parse('cargo was asked to "{words}"'))
def cargo_asked(world, words):
    args = (world["root"] / "cargo.args").read_text()
    assert args.startswith(words), args
