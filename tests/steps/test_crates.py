"""Steps for crates.feature: the crates workflow pubrules writes from pubrules.json's
crates block."""

from __future__ import annotations

import json
import os
import subprocess

import pytest
import yaml
from pytest_bdd import given, parsers, scenarios, then, when

from pubrules.crates import BINS, ORDER

scenarios("crates.feature")

CRATES = ".github/workflows/crates.yml"


@given(parsers.parse("a Rust repository whose ci block is '{text}'"))
def rust_repository(repo, text):
    # A crate with a library, which cargo metadata reads; nothing is built. tests/ is where
    # sync puts the suite, which ci.yml's layout reads.
    (repo / "tests").mkdir(exist_ok=True)
    (repo / "Cargo.toml").write_text('[package]\nname = "demo"\nversion = "0.1.0"\nedition = "2021"\n')
    (repo / "src").mkdir()
    (repo / "src" / "lib.rs").write_text("")
    (repo / "pubrules.json").write_text(json.dumps({"kind": "rust", "ci": json.loads(text)}, indent=2) + "\n")


@given(parsers.parse("a Python package whose ci block is '{text}'"))
def python_package(repo, text):
    (repo / "tests").mkdir(exist_ok=True)
    (repo / "pyproject.toml").write_text('[project]\nname = "demo"\nversion = "0.1.0"\n\n[tool.coverage.run]\npatch = ["subprocess"]\nparallel = true\n')
    (repo / "pubrules.json").write_text(json.dumps({"kind": "utility", "ci": json.loads(text)}, indent=2) + "\n")


@given(parsers.parse("pubrules.json's crates block is '{text}'"))
def crates_block(repo, text):
    config = json.loads((repo / "pubrules.json").read_text())
    config["crates"] = json.loads(text)
    (repo / "pubrules.json").write_text(json.dumps(config, indent=2) + "\n")


def workflow(repo) -> dict:
    data = yaml.safe_load((repo / CRATES).read_text())
    data["on"] = data.pop(True, data.get("on"))
    return data


def shown(perms: dict) -> str:
    return ", ".join(f"{k}: {v}" for k, v in perms.items())


@then(parsers.parse('crates.yml starts on "{events}" alone'))
def starts_on(repo, events):
    on = workflow(repo)["on"]
    assert sorted(on) == sorted(events.split(", ")) and on["release"] == {"types": ["published"]}, on


@then(parsers.parse('crates.yml\'s package job checks out "{ref}"'))
def checks_out(repo, ref):
    steps = workflow(repo)["jobs"]["package"]["steps"]
    assert [s["with"]["ref"] for s in steps if str(s.get("uses", "")).startswith("actions/checkout@")] == [ref]


@then(parsers.parse('crates.yml\'s permissions are "{top}", its package job\'s "{job}"'))
def permissions(repo, top, job):
    data = workflow(repo)
    assert shown(data["permissions"]) == top and shown(data["jobs"]["package"]["permissions"]) == job, data


@then(parsers.parse('crates.yml\'s crates-io job\'s permissions are "{perms}", in the environment "{environment}"'))
def crates_io_job(repo, perms, environment):
    job = workflow(repo)["jobs"]["crates-io"]
    assert shown(job["permissions"]) == perms and job["environment"] == environment and job["needs"] == "package", job


@then(parsers.parse('crates.yml\'s package job runs "{package}" and its crates-io job "{publish}"'))
def runs(repo, package, publish):
    jobs = workflow(repo)["jobs"]
    body = lambda job: "\n".join(s.get("run", "") for s in jobs[job]["steps"])
    assert package in body("package") and "cargo publish" not in body("package")
    assert publish in body("crates-io") and "cargo package" not in body("crates-io")
    token = [s for s in jobs["crates-io"]["steps"] if "CARGO_REGISTRY_TOKEN" in (s.get("env") or {})]
    assert len(token) == 1 and publish in token[0]["run"], token


@then(parsers.re(r'crates.yml says nothing of (?P<words>(?:"[^"]+"(?:, )?)+)'))
def says_nothing(repo, words):
    text = (repo / CRATES).read_text()
    for word in json.loads(f"[{words}]"):
        assert word not in text, word


@then("crates.yml's checkouts keep no credentials")
def no_credentials(repo):
    for job in workflow(repo)["jobs"].values():
        for s in job["steps"]:
            if str(s.get("uses", "")).startswith("actions/checkout@"):
                assert s["with"]["persist-credentials"] is False, s


@then("crates.yml's package job stops unless GitHub says the repository is public")
def public_only(repo):
    steps = workflow(repo)["jobs"]["package"]["steps"]
    guard = next(s for s in steps if "visibility" in s.get("run", ""))
    assert '[ "$visibility" = public ] ||' in guard["run"] and "exit 1" in guard["run"]
    assert steps.index(guard) < next(i for i, s in enumerate(steps) if str(s.get("uses", "")).startswith("actions/checkout@"))


@then("crates.yml's package job runs cargo package once, with every listed crate, before attaching any")
def package_once(repo):
    step = next(s for s in workflow(repo)["jobs"]["package"]["steps"] if s.get("id") == "attach")
    run = step["run"]
    assert run.count("cargo package") == 1 and 'cargo package --locked "${args[@]}"' in run, run
    assert 'args+=(-p "$name")' in run and run.index("cargo package") < run.index("gh release upload"), run


@then("crates.yml's crates-io job installs the toolchain the package job used")
def same_toolchain(repo):
    jobs = workflow(repo)["jobs"]
    assert jobs["package"]["outputs"]["toolchain"] == "${{ steps.toolchain.outputs.version }}"
    step = next(s for s in jobs["crates-io"]["steps"] if "TOOLCHAIN" in (s.get("env") or {}))
    assert step["env"]["TOOLCHAIN"] == "${{ needs.package.outputs.toolchain }}" and 'rustup default "$TOOLCHAIN"' in step["run"]
    assert "rustup update stable" not in "\n".join(s.get("run", "") for s in jobs["crates-io"]["steps"])


@then("crates.yml has no crates-io job")
def no_crates_io(repo):
    assert list(workflow(repo)["jobs"]) == ["package"]
    assert "id-token" not in (repo / CRATES).read_text()


@then(parsers.parse('integrations.json declares "{path}" under "{first}" and "{second}"'))
def declares(repo, path, first, second):
    uses = {u["plugin"]: u["paths"] for u in json.loads((repo / "integrations.json").read_text())["uses"]}
    assert path in uses.get(first, []) and path in uses.get(second, []), uses


@then(parsers.re(r'integrations\.json declares "(?P<path>[^"]+)" under "(?P<plugin>[^"]+)"$'))
def declares_one(repo, path, plugin):
    uses = {u["plugin"]: u["paths"] for u in json.loads((repo / "integrations.json").read_text())["uses"]}
    assert path in uses.get(plugin, []), uses


@then(parsers.parse('integrations.json declares nothing under "{plugin}"'))
def declares_none(repo, plugin):
    uses = json.loads((repo / "integrations.json").read_text())["uses"]
    assert plugin not in {u["plugin"] for u in uses}, uses


@given(parsers.parse('a workspace of crates "app" depending on "core", "core", and "tools" with publish = false'))
def workspace(tmp_path):
    root = tmp_path / "ws"
    (root / "crates").mkdir(parents=True)
    (root / "Cargo.toml").write_text('[workspace]\nresolver = "2"\nmembers = ["crates/*"]\n')
    for name, version, extra in (("core", "0.2.0", ""), ("app", "0.3.0", 'core = { path = "../core", version = "0.2.0" }\n'),
                                 ("tools", "0.1.0", "")):
        crate = root / "crates" / name
        (crate / "src").mkdir(parents=True)
        (crate / "src" / "lib.rs").write_text("")
        publish = "publish = false\n" if name == "tools" else ""
        (crate / "Cargo.toml").write_text(f'[package]\nname = "{name}"\nversion = "{version}"\nedition = "2021"\n'
                                          f'{publish}\n[dependencies]\n{extra}')
    subprocess.run(["cargo", "generate-lockfile", "--offline"], cwd=root, check=True, capture_output=True)
    return root


@pytest.fixture
def ordering():
    return {}


def order(root, published, ordering):
    env = {**os.environ, "PUBLISHED": published}
    ordering["run"] = subprocess.run(["python3", "-c", ORDER], cwd=root, env=env, capture_output=True, text=True,
                                     check=False)


@when(parsers.parse("crates.yml's ordering runs there with published '{names}'"))
def order_named(tmp_path, names, ordering):
    order(tmp_path / "ws", names, ordering)


@when("crates.yml's ordering runs there with no published list")
def order_all(tmp_path, ordering):
    order(tmp_path / "ws", "null", ordering)


@then(parsers.parse('it lists "{first}", then "{second}"'))
def lists(ordering, first, second):
    run = ordering["run"]
    assert run.returncode == 0 and run.stdout.splitlines() == [first, second], (run.stdout, run.stderr)


@then(parsers.parse('it stops, saying "{says}"'))
def stops(ordering, says):
    run = ordering["run"]
    assert run.returncode != 0 and says in run.stderr, run.stderr


@then(parsers.parse('crates.yml\'s binaries job builds for "{target}" from "{ref}"'))
def binaries_builds(repo, target, ref):
    job = workflow(repo)["jobs"]["binaries"]
    assert job["needs"] == "package" and job["strategy"]["matrix"]["target"] == [target], job
    assert [s["with"]["ref"] for s in job["steps"] if str(s.get("uses", "")).startswith("actions/checkout@")] == [ref]
    assert any('cargo build --locked --release --target "$TARGET"' in s.get("run", "") for s in job["steps"])


@then(parsers.parse('crates.yml\'s binaries job\'s permissions are "{perms}"'))
def binaries_permissions(repo, perms):
    assert shown(workflow(repo)["jobs"]["binaries"]["permissions"]) == perms


@then(parsers.parse('crates.yml\'s binaries job packs "{archive}" with its "{suffix}", attests the archives and attaches '
                    'what the release lacks'))
def binaries_attach(repo, archive, suffix):
    steps = workflow(repo)["jobs"]["binaries"]["steps"]
    text = "\n".join(s.get("run", "") for s in steps)
    assert f'archive="{archive}"' in text and f'> "$archive{suffix}"' in text, text
    attest = [s for s in steps if str(s.get("uses", "")).startswith("actions/attest-build-provenance@")]
    assert len(attest) == 1 and attest[0]["with"]["subject-path"].endswith("/out/*.tar.gz"), attest
    assert 'grep -qxF "$(basename "$file")" <<<"$attached" || gh release upload "$TAG" "$file"' in text


@then("crates.yml has no binaries job")
def no_binaries(repo):
    assert "binaries" not in workflow(repo)["jobs"]


@given(parsers.parse('the crate "{crate}" has a binary "{binary}"'))
def crate_binary(tmp_path, crate, binary):
    root = tmp_path / "ws" / "crates" / crate
    (root / "src" / "bin").mkdir(parents=True, exist_ok=True)
    (root / "src" / "bin" / f"{binary}.rs").write_text("fn main() {}\n")


@when("crates.yml's binary listing reads what it lists")
def binary_listing(tmp_path, ordering):
    assert ordering["run"].returncode == 0, ordering["run"].stderr
    ordering["bins"] = subprocess.run(["python3", "-c", BINS], cwd=tmp_path / "ws", input=ordering["run"].stdout,
                                      capture_output=True, text=True, check=False)


@then(parsers.parse('the binary listing names "{line}" alone'))
def binary_names(ordering, line):
    run = ordering["bins"]
    assert run.returncode == 0 and run.stdout.splitlines() == [line], (run.stdout, run.stderr)


@then("crates.yml's binaries job refuses a binary whose --version is not its crate's, or a musl one that is not static")
def binaries_guards(repo):
    text = "\n".join(s.get("run", "") for s in workflow(repo)["jobs"]["binaries"]["steps"])
    assert '"$built" --version | grep -qwF "$version" ||' in text, text
    assert "statically linked|static-pie linked" in text and "sudo apt-get update -qq && sudo apt-get install" in text
