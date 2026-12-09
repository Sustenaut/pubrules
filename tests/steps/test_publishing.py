"""Steps for the publishing block and the make-public workflow `pubrules sync` writes."""

from __future__ import annotations

import json
from pathlib import Path

import yaml
from pytest_bdd import given, parsers, scenarios, then

scenarios("publishing.feature")

PUBLISHER = "pub:sha2-256:" + "a" * 52
COPY = "github:example-org/example/.github/workflows/make-public.yml@refs/heads/main"


def _config(repo: Path) -> dict:
    return json.loads((repo / "pubrules.json").read_text())


def _save(repo: Path, config: dict) -> None:
    (repo / "pubrules.json").write_text(json.dumps(config, indent=2) + "\n")


@given(parsers.parse('pubrules.json has a publishing block for the tenants "{private}" and "{public}"'))
def publishing_block(repo, private, public):
    config = _config(repo)
    config["publishing"] = {"version": 1, "tenants": [{"name": private, "private": True},
                                                      {"name": public, "private": False}],
                            "publishers": [PUBLISHER], "objects": ["objects"]}
    _save(repo, config)


@given("pubrules.json's deploy block declares both tenants, the public one written by the copy workflow alone")
def deploy_tenants(repo):
    config = _config(repo)
    private, public = (t["name"] for t in config["publishing"]["tenants"])
    common = {"type": "storage.tenant", "storage": "example-org/storage", "url": "https://storage.example.test"}
    config["deploy"] = {"needs": [{**common, "name": private, "private": True, "read": [COPY]},
                                  {**common, "name": public, "private": False, "write": [COPY]}]}
    _save(repo, config)


def _need(config: dict, name: str) -> dict:
    return next(n for n in config["deploy"]["needs"] if n["name"] == name)


@given(parsers.parse('the deploy block\'s storage.tenant "{name}" says "private": true'))
def says_private(repo, name):
    config = _config(repo)
    _need(config, name)["private"] = True
    _save(repo, config)


@given(parsers.parse('the deploy block\'s storage.tenant "{name}" may also be written by "{who}"'))
def also_written(repo, name, who):
    config = _config(repo)
    _need(config, name)["write"].append(who)
    _save(repo, config)


@given("pubrules.json has no publishing block")
def no_publishing(repo):
    config = _config(repo)
    config.pop("publishing", None)
    _save(repo, config)


@given(parsers.re(r"pubrules\.json's publishing block is (?P<block>.+)"))
def block_is(repo, block):
    config = _config(repo)
    config["publishing"] = json.loads(block)
    _save(repo, config)


@then("pubrules' job-make-public.yml checks with pub make-public and integrations, its tools pinned by sha256")
def reusable(shipped):
    flow = yaml.safe_load(shipped["workflows"]["job-make-public.yml"])
    inputs = flow[True]["workflow_call"]["inputs"]  # YAML reads `on` as true
    assert inputs["action"]["required"] is True and "private" in inputs
    assert "secrets" not in flow[True]["workflow_call"]
    job = flow["jobs"]["make-public"]
    assert {"PUB_VERSION", "PUB_SHA256", "PUBINT_VERSION", "PUBINT_SHA256"} <= set(job["env"])
    runs = "\n".join(step.get("run", "") for step in job["steps"])
    assert 'sha256sum -c -' in runs and "--require-hashes" in runs
    assert "pub make-public --verify --json" in runs
    assert "integrations make-public check" in runs and "integrations make-public copy" in runs


@given(parsers.re(r'I run pubrules (?P<args>(?:"[^"]*" ?)+)'))
def ran_pubrules(pubtest_ctx, repo, run, env, args):
    from conftest import run_pubrules  # noqa: PLC0415
    assert run_pubrules(pubtest_ctx, repo, run, env, args).code == 0


@then(parsers.parse('"{path}" lists "{listed}" under "{plugin}"'))
def lists_under(repo, path, listed, plugin):
    uses = json.loads((repo / path).read_text())["uses"]
    assert listed in next(u for u in uses if u["plugin"] == plugin)["paths"]
