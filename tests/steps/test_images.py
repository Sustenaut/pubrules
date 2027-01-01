"""Steps for images.feature. What the registries answer is given here: `images.fetch`
reads `pages`, and GitHub's releases come from `gh_api`, as in test_age.py."""

from __future__ import annotations

import datetime as dt
import hashlib
import http.client
import json
import re
import subprocess
from email.utils import format_datetime

import pytest
from pubrules import age, images, nightly, releases
from pytest_bdd import given, parsers, scenarios, then, when

scenarios("../features/images.feature")

NOW = "2026-12-27T12:00:00Z"


def sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


@pytest.fixture(autouse=True)
def world(monkeypatch):
    """What each address and each repository's releases answer, and what was asked."""
    found = {"pages": {}, "releases": {}, "asked": []}

    def fetch(url, method="GET", **_):
        found["asked"].append(url)
        if url not in found["pages"]:
            raise OSError(f"no answer from {url}")
        headers, body = found["pages"][url]
        if body is None:
            raise http.client.IncompleteRead(b"half")
        return headers, b"" if method == "HEAD" else body.encode()

    def api(_caller, _method, path, operation):
        found["asked"].append(path)
        repo, _, rest = path.removeprefix("repos/").partition("/releases")
        return {"assets": []} if rest.startswith("/tags/") else found["releases"].get(repo, [])

    monkeypatch.setattr(images, "fetch", fetch)
    monkeypatch.setattr(releases, "gh_api", api)
    images.hub_tags.cache_clear()
    images.digest_of.cache_clear()
    return found


@given("it is noon on 2026-12-27")
def noon(monkeypatch):
    monkeypatch.setenv("PUBRULES_AGE_NOW", NOW)


@given(parsers.re(r'GitHub\'s releases of "(?P<slug>[^"]+)" are (?P<text>.+)'))
def github_releases(world, slug, text):
    world["releases"][slug] = [{"tag_name": t, "published_at": f"{d}T00:00:00Z"}
                               for t, d in re.findall(r'"([^"]+)" of "([^"]+)"', text)]


@given(parsers.re(r'"(?P<url>https://[^"]+)"(?: of "(?P<day>[^"]+)")? serves "(?P<body>[^"]+)"'))
def serves(world, url, day, body):
    world["pages"][url] = ({"last-modified": format_datetime(age.moment(f"{day}T00:00:00Z"), usegmt=True)} if day else {}, body)


@given(parsers.parse('"{url}" is cut off'))
def cut_off(world, url):
    world["pages"][url] = ({}, None)


@given(parsers.parse('Google\'s channel gives gcloud "{version}"'))
def gcloud_channel(world, version):
    page = {"components": [{"id": "gcloud", "version": {"build_number": 0, "version_string": "1.0"}}], "version": version}
    world["pages"]["https://dl.google.com/dl/cloudsdk/channels/rapid/components-2.json"] = ({}, json.dumps(page, indent=2))


def registry_answers(world, registry, image, digest, day):
    name, tag = image.rsplit(":", 1)
    if registry == "quay.io":
        pushed = int(dt.datetime.fromisoformat(f"{day}T00:00:00+00:00").timestamp())
        tags = [{"name": tag, "manifest_digest": digest, "start_ts": pushed}] if digest else []
        world["pages"][f"https://quay.io/api/v1/repository/{name}/tag/?onlyActiveTags=true&specificTag={tag}"] = (
            {}, json.dumps({"tags": tags}))
        return
    world["pages"][f"https://ghcr.io/token?service=ghcr.io&scope=repository:{name}:pull"] = ({}, '{"token": "t"}')
    world["pages"][f"https://ghcr.io/v2/{name}/manifests/{tag}"] = ({"docker-content-digest": digest} if digest else {}, "")


@given(parsers.re(r'"(?P<registry>[^"]+)" has "(?P<image>[^"]+)" at the digest of "(?P<content>[^"]+)"(?:, pushed on "(?P<day>[^"]+)")?'))
def registry_has(world, registry, image, content, day):
    registry_answers(world, registry, image, f"sha256:{sha(content)}", day or "2026-12-10")


@given(parsers.parse('"{registry}" answers "{image}" without a digest'))
def registry_without(world, registry, image):
    registry_answers(world, registry, image, "", "2026-12-10")


@given(parsers.parse('Docker Hub has "{name}" with "{rest}" as:'))
def hub_has(world, name, rest, datatable):
    """In two pages, the second for the last tag."""
    tags = [{"name": t, "tag_last_pushed": f"{d}T00:00:00Z", "digest": f"sha256:{sha(c)}"} for t, d, c in datatable[1:]]
    first = f"{images.HUB}/{name}/tags?page_size=100&ordering=last_updated&name={rest}"
    world["pages"][first] = ({}, json.dumps({"results": tags[:-1], "next": f"{images.HUB}/{name}/tags?page=2"}))
    world["pages"][f"{images.HUB}/{name}/tags?page=2"] = ({}, json.dumps({"results": tags[-1:], "next": None}))


@given(parsers.parse('a Dockerfile pins "{name}" at "{version}" from "{url}"'))
def dockerfile_pins(repo, name, version, url):
    (repo / "Dockerfile").write_text(f"FROM python:3.14-slim\nARG {name}={version} {name}_SHA256={sha('old')}\n"
                                     f'RUN curl -fsSLo tool "{url}" \\\n    && echo "${{{name}_SHA256}}  tool" | sha256sum -c -\n')


def at(content):
    return f"@sha256:{sha(content)}" if content else ""


AT = r'(?: at the digest of "(?P<content>[^"]+)")?'


@given(parsers.re(r'a manifest runs "(?P<image>[^"]+)"' + AT))
def manifest_runs(repo, image, content):
    (repo / "k8s").mkdir()
    (repo / "k8s" / "app.yaml").write_text(f"containers:\n  - name: app\n    image: {image}{at(content)}\n    args: []\n")


@given(parsers.re(r'a Dockerfile builds from "(?P<image>[^"]+)"' + AT))
def dockerfile_from(repo, image, content):
    (repo / "Dockerfile").write_text(f"FROM {image}{at(content)} AS web\nCOPY . .\n")


@when("the images are moved", target_fixture="moved")
def images_moved(repo, capsys):
    before = {p: p.read_text() for p in repo.rglob("*") if p.is_file()}
    lines = images.run(repo)
    return {"lines": lines, "before": before, "err": capsys.readouterr().err}


@then(parsers.parse('it says only "{line}"'))
def says_only(moved, line):
    assert moved["lines"] == [line], moved


@then("nothing moves")
def nothing_moves(repo, moved):
    assert moved["lines"] == []
    assert all(p.read_text() == text for p, text in moved["before"].items())


@then("nothing was asked")
def nothing_asked(world):
    assert world["asked"] == []


@then(parsers.parse('stderr says "{text}"'))
def stderr_says(moved, text):
    assert text in moved["err"], moved["err"]


@then(parsers.parse('what waits includes "{text}"'))
def waits(text):
    assert any(text in line for line in age.waiting()), age.waiting()


@then(parsers.parse('the Dockerfile pins "{name}" at "{version}" with the hash of "{content}"'))
def pins_at(repo, name, version, content):
    assert f"ARG {name}={version} {name}_SHA256={sha(content)}\n" in (repo / "Dockerfile").read_text()


@then(parsers.parse('the manifest runs "{image}" at the digest of "{content}"'))
def manifest_at(repo, image, content):
    assert f"    image: {image}{at(content)}\n" in (repo / "k8s" / "app.yaml").read_text()


@then(parsers.parse('the Dockerfile builds from "{image}" at the digest of "{content}"'))
def dockerfile_at(repo, image, content):
    assert (repo / "Dockerfile").read_text().startswith(f"FROM {image}{at(content)} AS web\n")


# --- In the nightly ------------------------------------------------------------------


@given("a git repository whose Dockerfile pins a tool that has a newer release")
def tool_repository(repo, world):
    url = "https://github.com/cli/cli/releases/download/v{0}/gh_{0}.tar.gz"
    github_releases(world, "cli/cli", '"v2.103.3" of "2026-11-10", "v2.105.0" of "2026-12-01"')
    world["pages"][url.format("2.105.0")] = ({}, "the new gh")
    dockerfile_pins(repo, "GH", "2.103.3", url.format("${GH}"))
    (repo / "pubrules.json").write_text('{"kind": "utility"}')


@given("its pubrules.json turns the images on")
def images_on(repo):
    (repo / "pubrules.json").write_text('{"kind": "utility", "update": {"images": true}}')


@given(parsers.parse("its pubrules.json is '{config}'"))
def config_is(repo, config):
    (repo / "pubrules.json").write_text(config)


@when("the nightly runs on it", target_fixture="ran")
def nightly_runs(repo, monkeypatch, capsys):
    for argv in (["init", "-q"], ["add", "-A"], ["-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-qm", "start"]):
        subprocess.run(["git", *argv], cwd=repo, check=True)
    monkeypatch.chdir(repo)
    monkeypatch.setattr(nightly, "pins", lambda *_, **__: [])
    monkeypatch.setattr(nightly, "record", lambda *_: [])
    body = repo.parent / "body.md"
    monkeypatch.setattr(nightly, "confined", lambda path, _: path)
    nightly.nightly(repo, "1.0.0", body)
    return {"made": capsys.readouterr().out.strip(), "body": body.read_text()}


@then(parsers.parse('its commits are "{made}" and the body lists "{line}"'))
def commits_are(ran, made, line):
    assert ran["made"] == made and f"- {line}" in ran["body"], ran


@then("it made no commit for them")
def no_commit(ran):
    assert ran["made"] == "" and "gh 2.103.3" not in ran["body"], ran
