"""Steps for `pubrules audit prepare` and `pubrules audit draft`, against the
fixture crates in tests/fixtures/audit, each copied into a scratch git
repository with a release tag and a change after it.

`audit draft` talks to a fake Claude API: an HTTP server on 127.0.0.1 that
records each request and answers in the Messages API's event stream, so
nothing here reaches the network.
"""

from __future__ import annotations

import json
import re
import shutil
import stat
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from pytest_bdd import given, parsers, scenarios, then, when

from pubrules import audit, audit_scope
from pubrules.audit_draft import SCHEMA

scenarios("audit-prepare.feature")
scenarios("audit-draft.feature")

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "audit"


def git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, text=True,
                          env={"GIT_AUTHOR_NAME": "Test", "GIT_AUTHOR_EMAIL": "test@example.org",
                               "GIT_COMMITTER_NAME": "Test", "GIT_COMMITTER_EMAIL": "test@example.org",
                               "HOME": str(repo), "PATH": "/usr/bin:/bin"}).stdout.strip()


def crate(repo: Path, name: str, tag: str):
    shutil.copytree(FIXTURES / name, repo, dirs_exist_ok=True)
    git(repo, "init", "-q", "-b", "main")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "the release")
    git(repo, "tag", tag)
    source = next(p for p in (repo / "src" / "lib.rs", repo / "src" / "main.rs") if p.is_file())
    source.write_text(source.read_text() + "\n// A change since the release.\n")
    git(repo, "commit", "-q", "-am", "a change since the release")


@given("crates.io has none of the crates the Related rows name")
def crates_io_has_none(pubtest_ctx):
    """Every crates.io lookup answers 404, as for a crate it does not have:
    a feature that is not about crates.io keeps its rows as they are. A
    fault given before it, in the scenario, decides first."""
    from pubtest.steps.integrations import tape  # noqa: PLC0415
    tape(pubtest_ctx).fault("crates-io.publish", "status 404",
                            body='{"errors": [{"detail": "Not Found"}]}')


@given(parsers.parse('the crate "{name}" released as "{tag}" and changed since, with pubrel giving "{version}"'))
def released_crate(repo, env, tmp_path, name, tag, version):
    crate(repo, name, tag)
    pubrel = tmp_path / "fake-pubrel"
    pubrel.write_text(f'#!/bin/sh\n[ "$1" = next ] && echo "{version}"\n')
    pubrel.chmod(pubrel.stat().st_mode | stat.S_IEXEC)
    env["PUBREL"] = str(pubrel)
    env["PUBRULES_TODAY"] = "2026-10-28"


@given(parsers.parse('the crate "{name}" released as "{tag}" and changed since, with no pubrel'))
def released_crate_no_pubrel(repo, env, tmp_path, name, tag):
    crate(repo, name, tag)
    env["PUBREL"] = str(tmp_path / "no-such-pubrel")


def report_text(repo, package, version) -> str:
    return (repo / "audit" / f"{package}-{version}.md").read_text()


@then(parsers.parse('the report "{package}" "{version}" has the header "{line}"'))
def has_header(repo, package, version, line):
    head = report_text(repo, package, version).split("\n---\n", 1)[0]
    assert any(l.startswith(line) for l in head.splitlines()), head


@then(parsers.parse('the report "{package}" "{version}" names the current standard and the commit audited'))
def names_standard(repo, package, version):
    fields = audit.header(report_text(repo, package, version))
    assert fields["standard"] == audit.current()
    assert fields["commit"] == git(repo, "rev-parse", "HEAD")


@then(parsers.parse('the report "{package}" "{version}" lists under "{section}" "{finding}"'))
def lists_under(repo, package, version, section, finding):
    text = report_text(repo, package, version)
    body = text.split(f"\n## {section}\n", 1)[1].split("\n## ", 1)[0]
    assert finding in body, body


@then(parsers.parse('the report "{package}" "{version}" does not say "{words}"'))
def does_not_say(repo, package, version, words):
    text = report_text(repo, package, version)
    assert words not in text, text


@then(parsers.parse('the report "{package}" "{version}" marks "{rule}" for review, having found "{evidence}"'))
def marks_for_review(repo, package, version, rule, evidence):
    text = report_text(repo, package, version)
    block = text.split(f"### {rule}", 1)[1].split("<!-- /rule -->", 1)[0]
    assert "**[needs review]**" in block.splitlines()[0], block
    assert evidence in block, block


@given(parsers.parse('a person reviews the report "{package}" "{version}" and resolves what blocks'))
@when(parsers.parse('a person reviews the report "{package}" "{version}" and resolves what blocks'))
def person_reviews(repo, package, version):
    path = repo / "audit" / f"{package}-{version}.md"
    text = audit.PENDING.sub("[reviewed]", path.read_text())
    text = re.sub(r"<!-- rule (\S+) (review|drafted) -->", r"<!-- rule \1 reviewed -->", text)
    path.write_text(re.sub(r"^blocking: \d+$", "blocking: 0", text, count=1, flags=re.M))


@given(parsers.parse('the report "{package}" "{version}" marks the rule "{rule}" for review, which the standard does not have'))
def marks_unknown_rule(repo, package, version, rule):
    path = repo / "audit" / f"{package}-{version}.md"
    path.write_text(path.read_text() + f"\n<!-- rule {rule} review -->\n[needs review]\n<!-- /rule -->\n")


# --- a fake Claude API -----------------------------------------------------------


class FakeAPI:
    def __init__(self):
        self.requests: list[dict] = []
        self.mode = ("draft", 200, "")
        api = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["content-length"])))
                api.requests.append({"path": self.path, "body": body,
                                     "headers": {k.lower(): v for k, v in self.headers.items()}})
                mode, status, message = api.mode
                if status != 200:
                    payload = json.dumps({"type": "error", "error": {"type": "authentication_error",
                                                                     "message": message}}).encode()
                    self.send_response(status)
                    self.send_header("content-type", "application/json")
                    self.send_header("content-length", str(len(payload)))
                    self.end_headers()
                    self.wfile.write(payload)
                    return
                self.send_response(200)
                self.send_header("content-type", "text/event-stream")
                self.end_headers()
                self.wfile.write(api.events(body, mode).encode())

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.server.server_address[1]}"

    def events(self, body: dict, mode: str) -> str:
        ids = re.findall(r'<rule id="([^"]+)"', body["messages"][0]["content"])
        drafts = [{"id": key, "verdict": "falls short" if i == 0 else "met",
                   "rationale": f"The fake API's reasoning on §{key}.",
                   "findings": [{"severity": "blocks", "file": "src/lib.rs", "line": 1,
                                 "text": f"drafted for §{key}"}] if i == 0 else []}
                  for i, key in enumerate(ids)]
        text = json.dumps({"rules": drafts})
        half = len(text) // 2
        stop = "refusal" if mode == "refuse" else "end_turn"
        chunks = [] if mode == "refuse" else [text[:half], text[half:]]
        events = [("message_start", {"type": "message_start", "message": {"model": body["model"]}}),
                  ("ping", {"type": "ping"})]
        events += [("content_block_delta", {"type": "content_block_delta", "index": 0,
                                            "delta": {"type": "text_delta", "text": c}}) for c in chunks]
        events += [("message_delta", {"type": "message_delta", "delta": {"stop_reason": stop}}),
                   ("message_stop", {"type": "message_stop"})]
        return "".join(f"event: {e}\ndata: {json.dumps(d)}\n\n" for e, d in events)

    def close(self):
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture
def fake_api():
    api = FakeAPI()
    yield api
    api.close()


@given("a fake Claude API that drafts every rule it is sent")
def fake_claude(fake_api, env, repo):
    env["ANTHROPIC_BASE_URL"] = fake_api.url
    env["ANTHROPIC_API_KEY"] = "test-key"
    env["PUBRULES_AUDIT_MODEL"] = None
    blocking = audit.header(report_text(repo, "demo", "0.1.1"))["blocking"]
    env["resolved"] = {"blocking": int(blocking)}


@given("the fake Claude API declines")
def api_declines(fake_api):
    fake_api.mode = ("refuse", 200, "")


@given(parsers.parse('the fake Claude API answers {status:d} "{message}"'))
def api_errors(fake_api, status, message):
    fake_api.mode = ("draft", status, message)


@given(parsers.parse('PUBRULES_AUDIT_MODEL is "{model}"'))
def audit_model(env, model):
    env["PUBRULES_AUDIT_MODEL"] = model


@given("no ANTHROPIC_API_KEY")
def no_key(env):
    env["ANTHROPIC_API_KEY"] = None


@then("the report's blocking count rose by the drafted findings that block")
def blocking_rose(repo, env):
    fields = audit.header(report_text(repo, "demo", "0.1.1"))
    assert int(fields["blocking"]) == env["resolved"]["blocking"] + 1, fields


@then(parsers.parse('the API was asked by model "{model}" with the key "{key}"'))
def asked_by(fake_api, model, key):
    (request,) = fake_api.requests
    assert request["path"] == "/v1/messages"
    assert request["body"]["model"] == model
    assert request["headers"]["x-api-key"] == key
    assert request["headers"]["anthropic-version"]
    assert request["body"]["stream"] is True


@then("the API was asked for JSON matching the draft schema")
def asked_for_json(fake_api):
    (request,) = fake_api.requests
    assert request["body"]["output_config"]["format"] == {"type": "json_schema", "schema": SCHEMA}


@then(parsers.parse('the API was sent the rule "{judged}" and not the checked rule "{checked}"'))
def sent_rules(fake_api, judged, checked):
    content = fake_api.requests[0]["body"]["messages"][0]["content"]
    assert f'<rule id="{judged}"' in content
    assert checked not in content.split("<diff>", 1)[0]


@then(parsers.parse('the API was sent the diff since "{tag}"'))
def sent_diff(fake_api, tag):
    content = fake_api.requests[0]["body"]["messages"][0]["content"]
    assert f"Its last release is {tag}" in content
    diff = content.split("<diff>", 1)[1]
    assert "+// A change since the release." in diff, diff
    assert "+pub fn thrice" not in diff


@then("the API was asked nothing")
def asked_nothing(fake_api):
    assert fake_api.requests == []


@given(parsers.parse('the audit of "{package}" has been prepared'))
def prepared(repo, run, env, package):
    from conftest import pubrules
    variables = {k: v for k, v in env.items() if k != "resolved"}
    done = run(pubrules(), "audit", "prepare", "--package", package, "--quick", cwd=repo, env=variables)
    assert done.code == 0, done


@then(parsers.parse('the report "{package}" "{version}" accounts for the docs.rs build and the MSRV build'))
def accounts_for_slow(repo, package, version):
    # Each ran, or the report says what was missing: a nightly toolchain, or
    # the crate's rust-version.
    text = report_text(repo, package, version)
    assert "docs.rs build" in text, text
    assert "(MSRV)" in text or "MSRV build (Rust 1.85)" in text, text


# --- the interface and the entry points (audit-interface.feature) ----------------

scenarios("audit-interface.feature")

TOOL_MAIN = '''//! A tool with commands.

mod input;

/// What `--help` prints.
const USAGE: &str = "\\
usage: demo-tool <command>

{commands}
  --help              this text";

fn main() {{
    if std::env::args().any(|a| a == "--help") {{
        println!("{{USAGE}}");
        return;
    }}
    println!("{{}}", input::parse_line("1").unwrap_or(0) + input::decode(b"1"));
}}
'''
TOOL_INPUT = '''//! What the tool reads.

/// A number from a line.
pub fn parse_line(text: &str) -> Option<usize> {
    text.trim().parse().ok()
}

/// A byte count.
pub fn decode(bytes: &[u8]) -> usize {
    bytes.len()
}
'''
FUZZ_TARGET = '''#![no_main]
use libfuzzer_sys::fuzz_target;

fuzz_target!(|text: &str| {
    let _ = demo_fuzz::input::parse_line(text);
});
'''


def usage_lines(commands: list[str]) -> str:
    return "\n".join(f"  {c:<18}does {c.split()[0]}" for c in commands)


def write_main(repo, commands):
    (repo / "src" / "main.rs").write_text(TOOL_MAIN.format(commands=usage_lines(commands)))


@given(parsers.parse('the tool "demo-tool" released as "{tag}" with the usage "{first}" and "{second}"'))
def tool_with_usage(repo, env, tag, first, second):
    shutil.copytree(FIXTURES / "tool", repo, dirs_exist_ok=True)
    write_main(repo, [first, second])
    (repo / "src" / "input.rs").write_text(TOOL_INPUT)
    (repo / "fuzz" / "fuzz_targets").mkdir(parents=True)
    (repo / "fuzz" / "fuzz_targets" / "parse_line.rs").write_text(FUZZ_TARGET)
    readme = repo / "README.md"
    readme.write_text(readme.read_text() + "\n`demo-tool greet --loud` greets; `demo-tool count FILE` counts. "
                      "`--help` prints the usage.\n")
    (repo / "SECURITY.md").write_text("# Security\n\nReport privately, through GitHub's security advisories.\n")
    (repo / "release.json").write_text(json.dumps({"name": "demo-tool", "package": "pkg.demo-tool",
                                                   "corpus": "corpus"}))
    git(repo, "init", "-q", "-b", "main")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "the release")
    git(repo, "tag", tag)
    env["PUBRULES_TODAY"] = "2026-12-15"


@given(parsers.parse('its usage now reads "{first}" and "{second}" and "{third}"'))
def usage_three(repo, first, second, third):
    write_main(repo, [first, second, third])
    git(repo, "commit", "-q", "-am", "usage")


@given(parsers.parse('its usage now reads "{first}" and "{second}"'))
def usage_two(repo, first, second):
    write_main(repo, [first, second])
    git(repo, "commit", "-q", "-am", "usage")


@given(parsers.parse('an unreleased "{category}" change of "{package}"'))
def unreleased_change(repo, category, package):
    folder = repo / "corpus" / "publets" / f"pkg.{package}" / "unreleased"
    folder.mkdir(parents=True)
    (folder / "20261215T000000Z-change.json").write_text(json.dumps({"category": category, "change": "x"}))


@given(parsers.parse('its source "{name}" gains "{code}"'))
def source_gains(repo, name, code):
    path = repo / name
    path.write_text(path.read_text() + f"\n/// More.\n{code}\n")
    git(repo, "commit", "-q", "-am", "more")


@given(parsers.parse('its fuzz targets reach "{name}" too'))
def fuzz_reaches(repo, name):
    (repo / "fuzz" / "fuzz_targets" / f"{name}.rs").write_text(
        FUZZ_TARGET.replace("|text: &str|", "|bytes: &[u8]|").replace("parse_line(text)", f"{name}(bytes)"))
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "fuzz")


# --- carrying verdicts (audit-carry.feature) -------------------------------------

scenarios("audit-carry.feature")
scenarios("audit-crates.feature")

TOOL_README = """
## Related tools

| Tool | Version | Why not |
|---|---|---|
| `ripgrep` | 14.1.0 | It searches. |

## Install

```
cargo install demo-tool --version 0.1.0
```
"""
WORKFLOW = """name: ci
on: [pull_request]
jobs:
  ci:
    uses: Sustenaut/pubrules/.github/workflows/rust-ci.yml@{pin} # v{version}
"""


def prepare_report(repo, run, env, package, version):
    from conftest import pubrules
    variables = {k: v for k, v in env.items() if k != "resolved"}
    done = run(pubrules(), "audit", "prepare", "--package", package, "--version", version, "--quick",
               "--force", cwd=repo, env=variables)
    assert done.code == 0, done


def accept(path: Path, version: str):
    """A person's review: each rule left for review judged in its block,
    and nothing left blocking."""
    def judged(m):
        key, heading = m.group(1), m.group(2).replace(" **[needs review]**", "")
        return (f"<!-- rule {key} reviewed -->\n{heading}\n\nMet: judged for {version} (§{key}).\n"
                f"<!-- /rule -->")
    text = re.sub(r"<!-- rule (\S+) review -->\n(### [^\n]*)\n.*?<!-- /rule -->", judged,
                  path.read_text(), flags=re.S)
    path.write_text(re.sub(r"^blocking: \d+$", "blocking: 0", text, count=1, flags=re.M))


def release_tool(repo, run, env, tag, accepted, reworded="", finding=None):
    shutil.copytree(FIXTURES / "tool", repo, dirs_exist_ok=True)
    readme = repo / "README.md"
    readme.write_text(readme.read_text() + TOOL_README)
    (repo / ".github" / "workflows").mkdir(parents=True)
    (repo / ".github" / "workflows" / "ci.yml").write_text(WORKFLOW.format(pin="a" * 40, version="0.59.0"))
    (repo / "tests").mkdir(exist_ok=True)
    (repo / "tests" / "requirements.lock").write_text("pytest==8.3.0\n")
    (repo / "SECURITY.md").write_text("# Security\n\nReport privately, through GitHub's security advisories.\n")
    git(repo, "init", "-q", "-b", "main")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "the release")
    env["PUBRULES_TODAY"] = "2026-12-15"
    version = tag.removeprefix("v")
    prepare_report(repo, run, env, "demo-tool", version)
    path = repo / "audit" / f"demo-tool-{version}.md"
    if accepted:
        accept(path, version)
    if finding:
        text = path.read_text()
        label, words = finding
        text = text.replace("## Worth considering\n\n", f"## Worth considering\n\n99. **{label}**. {words}.\n", 1)
        path.write_text(text)
    if reworded:
        # The standard's words for the rule, as the report recorded them,
        # are not today's: as if the standard had changed since.
        text = path.read_text()
        text = re.sub(rf'("{re.escape(reworded)}": \{{.*?"text": ")[0-9a-f]+', r"\g<1>" + "0" * 64,
                      text, count=1, flags=re.S)
        path.write_text(text)
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "the audit")
    git(repo, "tag", tag)


GENERATED = """name: ci
on:
  pull_request:
  merge_group:
jobs:
  ci:
    uses: Sustenaut/pubrules/.github/workflows/rust-ci.yml@{pin} # v{version}
    with:
      plan: |
        {{
          "nocode": ["audit/**"]{release}
        }}
      python-version: "{python}"
  deny:
    runs-on: ubuntu-latest
    steps:
      - run: cargo deny check
"""
RELEASE_LIST = """,
          "release": {
            "records": [
              "corpus/**"
            ],
            "versions": [
              "Cargo.toml",
              "**/Cargo.toml"
            ]
          }"""


def generated(pin="a" * 40, version="0.59.0", release="", python="3.13") -> str:
    return GENERATED.format(pin=pin, version=version, release=release, python=python)


def workflow(repo) -> Path:
    return repo / ".github" / "workflows" / "ci.yml"


@given("the workflow is the one pubrules generates")
def workflow_generated(repo):
    workflow(repo).write_text(generated())
    git(repo, "commit", "-q", "-am", "the generated workflow")


@when("the nightly moves the workflow's pins, gives its plan a release list and moves its python-version")
def workflow_moves(repo):
    workflow(repo).write_text(generated("b" * 40, "0.60.0", RELEASE_LIST, "3.14"))


@when("the workflow gains a job that fuzzes")
def workflow_gains(repo):
    workflow(repo).write_text(generated() + "  fuzz:\n    runs-on: ubuntu-latest\n    steps:\n      - run: cargo fuzz run parse\n")


@when("the workflow loses its cargo deny job")
def workflow_loses(repo):
    workflow(repo).write_text(generated().split("  deny:")[0])


@when("the workflow stops running on pull_request")
def workflow_events(repo):
    workflow(repo).write_text(generated().replace("  pull_request:\n", ""))


@given(parsers.parse('the tool "demo-tool" released as "{tag}" with its audit accepted'))
def tool_accepted(repo, run, env, tag):
    release_tool(repo, run, env, tag, accepted=True)


@given(parsers.parse('the tool "demo-tool" released as "{tag}" with its audit left unreviewed'))
def tool_unreviewed(repo, run, env, tag):
    release_tool(repo, run, env, tag, accepted=False)


@given(parsers.parse('the tool "demo-tool" released as "{tag}" with its audit accepted, though the '
                     'standard\'s words for "{rule}" have changed since'))
def tool_reworded(repo, run, env, tag, rule):
    release_tool(repo, run, env, tag, accepted=True, reworded=rule)


@given(parsers.parse('the tool "demo-tool" released as "{tag}" with its audit accepted, and the '
                     'person\'s finding "{words}" on "{label}"'))
def tool_with_finding(repo, run, env, tag, words, label):
    release_tool(repo, run, env, tag, accepted=True, finding=(label, words))


def rewrite_verdict(repo, version, key, change):
    """Rule `key`'s verdict in the tagged report, changed, and the tag moved to it."""
    path = repo / "audit" / f"demo-tool-{version}.md"
    text, found = re.subn(rf"(<!-- rule {re.escape(key)} \w+ -->\n### [^\n]*\n\n)(.*?)(<!-- /rule -->)",
                          lambda m: m[1] + change(m[2]) + m[3], path.read_text(), flags=re.S)
    assert found == 1, text
    path.write_text(text)
    git(repo, "commit", "-q", "-am", "the verdict")
    git(repo, "tag", "-f", f"v{version}")


@given(parsers.parse('its "{version}" report says of rule "{key}" "{words}"'))
def says_of(repo, version, key, words):
    rewrite_verdict(repo, version, key, lambda _: f"{words}\n")


@given(parsers.parse('that report already carries rule "{key}"\'s line on what has not changed'))
def already_unchanged(repo, key):
    """As a report of an earlier pubrules, whose carried verdict piled up one line a release."""
    line = "Neither the rule's words nor what it depends on (`usage`, `readme:commands`) changed since 0.0.{}.\n"
    rewrite_verdict(repo, "0.1.0", key, lambda said: said + "\n" + line.format(8) + "\n" + line.format(9))


@given("since then only versions moved: its own, a workflow pin and a test lock")
def versions_moved(repo):
    for name, old, new in (("Cargo.toml", 'version = "0.1.0"', 'version = "0.1.1"'),
                           ("Cargo.lock", 'version = "0.1.0"', 'version = "0.1.1"'),
                           ("README.md", "--version 0.1.0", "--version 0.1.1")):
        path = repo / name
        assert old in path.read_text(), name
        path.write_text(path.read_text().replace(old, new, 1))
    (repo / ".github" / "workflows" / "ci.yml").write_text(WORKFLOW.format(pin="b" * 40, version="0.60.0"))
    (repo / "tests" / "requirements.lock").write_text("pytest==8.4.0\n")
    git(repo, "commit", "-q", "-am", "move versions")


def change_file(repo, name):
    path = repo / name
    path.write_text(path.read_text() + "\n// A change.\n")


@given(parsers.parse('since then "{name}" changed'))
def since_changed(repo, name):
    change_file(repo, name)
    git(repo, "commit", "-q", "-am", f"change {name}")


@given(parsers.parse("since then this was released: {change}"))
def since_released(repo, change):
    if change == "the README's Commands section changes":
        readme_commands(repo)
    elif change == 'a new test file "tests/oracle.rs"':
        new_source(repo, "tests/oracle.rs")
    else:
        assert change == "a new SECURITY.md", change
        (repo / "SECURITY.md").write_text("# Security\n\nWrite to security@example.com.\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "the change")


@given(parsers.parse('"{name}" changes again'))
@when(parsers.parse('"{name}" changes again'))
def changes_again(repo, name):
    change_file(repo, name)


@when("the README's Commands section changes")
def readme_commands(repo):
    path = repo / "README.md"
    path.write_text(path.read_text().replace("`demo-tool` does nothing.", "`demo-tool` greets."))


@when(parsers.parse('a new source file "{name}" is added'))
@when(parsers.parse('a new test file "{name}" is added'))
def new_source(repo, name):
    (repo / name).parent.mkdir(parents=True, exist_ok=True)
    (repo / name).write_text("//! More.\n")


@when(parsers.parse('the test run leaves "{name}", which git ignores'))
def ignored_file(repo, name):
    ignore = repo / ".gitignore"
    ignore.write_text(ignore.read_text() + "tests/.pytest_cache/\n" if ignore.is_file()
                      else "tests/.pytest_cache/\n")
    (repo / name).parent.mkdir(parents=True, exist_ok=True)
    (repo / name).write_text("cache\n")


@given(parsers.parse('the audit of "{package}" "{version}" has been prepared and accepted'))
def prepared_accepted(repo, run, env, package, version):
    prepare_report(repo, run, env, package, version)
    accept(repo / "audit" / f"{package}-{version}.md", version)


def scopes_of(text: str) -> dict:
    from pubrules import audit_scope
    data = audit_scope.parse(text)
    assert data is not None, text
    return data


@then(parsers.parse('the report "{package}" "{version}" carries every rule the "{before}" report judged'))
def carries_every(repo, package, version, before):
    old = scopes_of((repo / "audit" / f"{package}-{before}.md").read_text())
    new = scopes_of(report_text(repo, package, version))
    judged = {k for k, v in old["rules"].items() if v["status"] == "judged"}
    carried = {k for k, v in new["rules"].items() if v["status"] == "carried"}
    assert judged and judged == carried, (judged, carried)
    assert all(v["judged_in"] == before for v in new["rules"].values()), new["rules"]


def carried_block(text: str, rule: str) -> str:
    assert f"### {rule}" in text, text
    return text.split(f"### {rule}", 1)[1].split("<!-- /rule -->", 1)[0]


@then(parsers.parse('the report "{package}" "{version}" carries "{rule}" from "{before}" with its verdict'))
@then(parsers.parse('the report "{package}" "{version}" carries from "{before}" with its verdict "{rule}"'))
def carries_rule(repo, package, version, rule, before):
    block = carried_block(report_text(repo, package, version), rule)
    head = block.splitlines()[0]
    assert f"(carried from {before})" in head, head
    key = rule.split()[0].removeprefix("§")
    assert f"Met: judged for {before} (§{key})." in block, block


@then(parsers.parse('the report "{package}" "{version}" says of rule "{key}" only "{words}" and that '
                    'nothing changed since "{judged}"'))
def says_only(repo, package, version, key, words, judged):
    block = report_text(repo, package, version).split(f"<!-- rule {key} carried -->\n", 1)[1].split("<!-- /rule -->", 1)[0]
    lines = [line for line in block.splitlines()[1:] if line]
    assert lines[0] == words, block
    assert len(lines) == 2 and lines[1].startswith("Neither the rule's words"), block
    assert f"changed since {judged}, whose report (`audit/{package}-{judged}.md`)" in lines[1], block


@then(parsers.parse('the report "{package}" "{version}" marks again for "{name}" only "{rule}"'))
def marks_again_for(repo, package, version, name, rule):
    block = carried_block(report_text(repo, package, version), rule)
    assert "**[needs review]**" in block.splitlines()[0], block
    assert f"changed since 0.1.0, so to judge again: `{name}`\n" in block, block
    key = rule.split()[0].removeprefix("§")
    assert f"0.1.0's verdict stands: Met: judged for 0.1.0 (§{key})." in block, block


@then(parsers.parse('the report "{package}" "{version}" has "{rule}" judged again, without its earlier verdict'))
def judged_again(repo, package, version, rule):
    block = carried_block(report_text(repo, package, version), rule)
    assert "**[needs review]**" in block.splitlines()[0], block
    assert "judged for 0.1.0" not in block, block


@then(parsers.parse('the report "{package}" "{version}" says "{words}" once'))
def says_once(repo, package, version, words):
    assert report_text(repo, package, version).count(words) == 1


@given(parsers.parse('its usage wraps the description of "{command}" onto "{line}"'))
def usage_wraps(repo, command, line):
    path = repo / "src" / "main.rs"
    lines = path.read_text().splitlines()
    at = next(i for i, t in enumerate(lines) if t.startswith(f"  {command} "))
    lines.insert(at + 1, line)
    path.write_text("\n".join(lines) + "\n")
    git(repo, "commit", "-q", "-am", "wrap")


@given(parsers.parse('the standard has changed since the report "{package}" "{version}", in no rule it judged'))
def standard_changed_elsewhere(repo, package, version):
    # The report names an older standard: as if the standard had changed
    # since, in words no rule the report judged holds.
    path = repo / "audit" / f"{package}-{version}.md"
    path.write_text(re.sub(r"^standard: \w+$", "standard: " + "0" * 64, path.read_text(), count=1, flags=re.M))


@given(parsers.parse('the standard has changed since the report "{package}" "{version}", in the words of "{rule}"'))
def standard_changed_in(repo, package, version, rule):
    standard_changed_elsewhere(repo, package, version)
    path = repo / "audit" / f"{package}-{version}.md"
    path.write_text(re.sub(rf'("{re.escape(rule)}": \{{.*?"text": ")[0-9a-f]+', r"\g<1>" + "0" * 64,
                           path.read_text(), count=1, flags=re.S))


@given(parsers.parse('the report "{package}" "{version}" has no scopes block'))
def no_scopes_block(repo, package, version):
    path = repo / "audit" / f"{package}-{version}.md"
    path.write_text(path.read_text().split("\n## Scopes\n", 1)[0] + "\n")


def rewrite_scopes(repo, package, version, change):
    """The report's scopes block, changed in place by `change`."""
    path = repo / "audit" / f"{package}-{version}.md"
    text = path.read_text()
    block = audit_scope.BLOCK_RE.search(text)
    data = json.loads(block[1])
    change(data)
    path.write_text(text[:block.start(1)] + json.dumps(data, indent=2) + text[block.end(1):])


@given(parsers.parse('the report "{package}" "{version}" judged a rule "{rule}" the standard has since dropped'))
def judged_dropped_rule(repo, package, version, rule):
    standard_changed_elsewhere(repo, package, version)
    rewrite_scopes(repo, package, version,
                   lambda data: data["rules"].update({rule: {"status": "judged", "text": "0" * 64}}))


@given(parsers.parse('the scopes block of the report "{package}" "{version}" names a commit HEAD does not have'))
def scopes_name_lost_commit(repo, package, version):
    rewrite_scopes(repo, package, version, lambda data: data.update(commit="0" * 40))
