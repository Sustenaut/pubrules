"""Steps for what pubrules reads about secrets (secrets_config.py), and the
commands that moved to pubsec: the shared ones are conftest's."""

from __future__ import annotations

import json
import re

from pytest_bdd import given, parsers, scenarios, then, when

from pubrules import secrets_config

scenarios("secrets-config.feature")

BLOCK = {"id": {"from": "the-app-id", "to": "THE_APP_ID"},
         "installation_id": {"from": "the-app-installation-id", "to": "THE_APP_INSTALLATION_ID"},
         "key": {"from": "the-app-key", "to": "THE_APP_KEY"}}


CLIENT_ID = {"from": "the-app-client-id", "to": "THE_APP_CLIENT_ID"}


def _change(repo, how):
    config = json.loads((repo / "pubrules.json").read_text())
    how(config)
    (repo / "pubrules.json").write_text(json.dumps(config))


@given(parsers.parse("its pubrules.json's bitwarden block has a sound github_app {which}"))
def sound(repo, which):
    app = {**BLOCK, "client_id": CLIENT_ID} if which == "with a client id" else BLOCK
    _change(repo, lambda c: c.setdefault("bitwarden", {"version": 1}).update(github_app=app))


@given(parsers.parse("its pubrules.json's bitwarden block is {block}"))
def bitwarden_is(repo, block):
    _change(repo, lambda c: c.update(bitwarden=json.loads(block)))


@given(parsers.parse("its pubrules.json's top-level {key} is {value}"))
def top_level_is(repo, key, value):
    _change(repo, lambda c: c.update({key: json.loads(value)}))


@when(parsers.re(r'pubrules checks "(?P<value>[^"]*)" as a client_id'), target_fixture="verdict")
def check_client_id(value):
    return secrets_config.wrong_value("client_id", value)


@then(parsers.re(r'its verdict is (?P<expected>nothing|"[^"]+")$'))
def verdict_is(verdict, expected):
    if expected == "nothing":
        assert verdict is None, verdict
    else:
        assert verdict and verdict.startswith(expected.strip('"')), verdict


@given(parsers.parse("its bitwarden block's signing_keys is {block}"))
def block(repo, block):
    _change(repo, lambda c: c.update(bitwarden={"version": 1, "signing_keys": json.loads(block)}))


@then(parsers.parse("pubrules.json's bitwarden block is {block}"))
def bitwarden_block_is(repo, block):
    held = json.loads((repo / "pubrules.json").read_text())["bitwarden"]
    assert held == json.loads(block), held


@then(parsers.re(r'pubrules.json has no (?P<keys>.+)$'))
def has_none(repo, keys):
    held = json.loads((repo / "pubrules.json").read_text())
    named = re.findall(r'"([^"]+)"', keys)
    assert named and not set(named) & set(held), sorted(held)
