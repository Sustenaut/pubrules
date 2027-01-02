"""Steps for the nightly: `pubrules pins`, the parts of `pubrules crates` and
`pubrules nightly` that need no network, and `pubrules new` without a key."""

from __future__ import annotations

import json
import os
import re
import subprocess
from pathlib import Path

import pytest
from github_worlds import recorded, released as released_on_github, world
from pytest_bdd import given, parsers, scenarios, then, when

from pubrules import cbor, conform, integrations_file, new, nightly

scenarios("nightly.feature")



@then("it prints nothing")
def prints_nothing(result):
    out = result.stdout.decode() if isinstance(result.stdout, bytes) else result.stdout
    assert out.strip() == "", out


@when(parsers.parse('cargo vet reports "{first}" and "{second}"'), target_fixture="skipped")
def vet_reports(first, second):
    return nightly.failing("\n".join(s.replace('\\"', '"') for s in (first, second)))


@then(parsers.parse('the crates skipped are "{names}"'))
def crates_skipped(skipped, names):
    assert skipped == names.split(", ")


@when(parsers.parse('cargo update --dry-run says "{a}", "{b}" and "{c}"'),
      target_fixture="tried")
def dry_run(a, b, c):
    return nightly.upgrades("\n".join(f"    {line}" for line in (a, b, c)))


@then(parsers.parse('the upgrades tried are "{expected}"'))
def upgrades_tried(tried, expected):
    assert [f"{c} {a} -> {b}" for c, a, b in tried] == expected.split(", ")


@when(parsers.parse('a failing cargo vet ends with "{header}" and "{line}"'),
      target_fixture="reason")
def vet_fails(header, line):
    return nightly.recommended(f"Vetting Failed!\n  zeroize:1.9.1 missing\n{header}\n    {line}\n")


@then(parsers.parse('the reason starts at "{start}" and names "{line}"'))
def reason(reason, start, line):
    assert reason.startswith(start) and line in reason and "Vetting Failed" not in reason


@when(parsers.parse('the nightly writes a body with "{crate}" skipped because "{why}"'),
      target_fixture="body")
def writes_body(crate, why):
    return nightly.body(["pubrules 0.8.0 -> 0.9.0"], ["syn 3.0.6 -> 3.0.9"],
                        [{"crate": crate, "from": "1.9.0", "to": "1.9.1", "why": why}])


@then("the body says nothing merges it")
def nothing_merges(body):
    assert "Nothing merges it" in body


@then(parsers.parse('the body shows "{heading}" with "{why}"'))
def body_shows(body, heading, why):
    assert f"<summary>{heading}</summary>" in body
    assert why in body.split(heading, 1)[1]


@when(parsers.parse("the repository's pubrules.json reads '{text}'"))
def pubrules_json(repo, text):
    (repo / "pubrules.json").write_text(text)


@then(parsers.parse('the settings are update "{update}" and fuzz "{fuzz}"'))
def settings_are(repo, update, fuzz):
    on = lambda switches: [lang for lang, value in switches.items() if value]  # noqa: E731
    got = nightly.settings(repo)
    assert on(got["update"]) == [x for x in update.split(", ") if x != "none"]
    assert on(got["fuzz"]) == [x for x in fuzz.split(", ") if x != "none"]


@then(parsers.parse('reading the nightly settings stops with "{message}"'))
def settings_stop(repo, message):
    with pytest.raises(SystemExit) as stop:
        nightly.settings(repo)
    assert message in str(stop.value)


@given(parsers.parse('a package-lock.json where "{name}" is {version} and "{indirect}" is {other}'))
def package_lock(repo, name, version, indirect, other):
    (repo / "package-lock.json").write_text(json.dumps({"packages": {
        "": {"dependencies": {name: "^" + version}},
        f"node_modules/{name}": {"version": version},
        f"node_modules/{indirect}": {"version": other}}}))


@when("the nightly reads the npm packages locked")
def npm_listed(pubtest_ctx, repo):
    pubtest_ctx.attempt(lambda: nightly.npm_locked(repo))


@when("the nightly reads the npm and Python updates and locks")
def updates_and_locks(pubtest_ctx, repo):
    pubtest_ctx.attempt(lambda: {"npm": nightly.npm(repo), "npm locked": nightly.npm_locked(repo),
                                 "python": nightly.python(repo), "python locked": nightly.python_locked(repo)})


@when(parsers.parse('the nightly compares the packages "{old}" with "{new}"'))
def moved(pubtest_ctx, old, new):
    parse = lambda text: dict(p.split("@") for p in text.split(", "))  # noqa: E731
    pubtest_ctx.attempt(lambda: nightly.changed(parse(old), parse(new)))


@when("the nightly writes a body for a repository that takes no updates", target_fixture="body")
def body_no_updates():
    return nightly.body(["pubrules 0.8.0 -> 0.9.0"], [], [], {"npm": ["marked 18.1.0 -> 18.2.0"]},
                        update=False)


@then(parsers.parse('the body says "{text}" and lists no "{other}"'))
def body_says(body, text, other):
    assert text in body and other not in body


@when("the nightly writes a body with npm updates", target_fixture="body")
def body_npm():
    return nightly.body([], [], [], {"npm packages": ["marked 18.1.0 -> 18.2.0"],
                                     "Python packages": []})


@then(parsers.parse('the body has the section "{heading}" with "{line}" and no "{absent}"'))
def body_section(body, heading, line, absent):
    assert heading in body and f"- {line}" in body and absent not in body


LOCK_TEXT = "pytest==9.0.0 \\\n    --hash=sha256:00\n"


@given("a git repository with a package-lock.json and a Python lock")
def git_repository(repo):
    (repo / "tests").mkdir()
    (repo / "tests" / "requirements.txt").write_text("pytest\n")
    (repo / "tests" / "requirements.lock").write_text(LOCK_TEXT)
    package_lock(repo, "marked", "18.1.0", "entities", "4.5.0")
    for argv in (["init", "-q"], ["add", "-A"],
                 ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "start"]):
        subprocess.run(["git", *argv], cwd=repo, check=True)


@given("its pubrules.json turns every language's updates off")
def updates_off(repo):
    (repo / "pubrules.json").write_text('{"update": false}')
    subprocess.run(["git", "add", "pubrules.json"], cwd=repo, check=True)
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "off"],
                   cwd=repo, check=True)


@when(parsers.parse('the nightly runs with npm moving "{name}" to {version} and the lock moving '
                    '"{package}" to {new}'), target_fixture="ran")
def nightly_runs(repo, monkeypatch, capsys, name, version, package, new):
    from pubrules import cli, locking  # noqa: PLC0415

    real = subprocess.run

    def fake(argv, *args, **kwargs):
        if argv[0] == "npm":
            package_lock(repo, name, version, "entities", "4.6.0")
            return subprocess.CompletedProcess(argv, 0, "", "")
        return real(argv, *args, **kwargs)

    monkeypatch.setattr(nightly.subprocess, "run", fake)
    monkeypatch.setattr(nightly, "pins", lambda *a, **k: [])
    monkeypatch.setattr(nightly, "record", lambda *a, **k: [])
    monkeypatch.setattr(locking, "lock", lambda root: (root / cli.LOCK).write_text(
        LOCK_TEXT.replace("9.0.0", new)))
    monkeypatch.chdir(repo)
    assert nightly.nightly(repo, "0.5.4", Path("body.md")) == 0
    return {"made": capsys.readouterr().out.strip(), "body": (repo / "body.md").read_text()}


@then(parsers.parse('it made the commits "{made}"'))
def made_commits(ran, made):
    assert ran["made"] == made


@then("it made no commits")
def made_none(ran):
    assert ran["made"] == ""


@then(parsers.parse('the body lists "{first}" and "{second}"'))
def body_lists(ran, first, second):
    assert f"- {first}" in ran["body"] and f"- {second}" in ran["body"]


@then(parsers.parse('its body says "{text}" and lists no "{other}"'))
def ran_body_says(ran, text, other):
    assert text in ran["body"] and other not in ran["body"]


@given(parsers.parse('Cargo.lock locks "{names}"'))
def cargo_lock(repo, names):
    (repo / "Cargo.lock").write_text("".join(
        f'[[package]]\nname = "{name}"\nversion = "1.0.0"\n\n' for name in names.split(", ")))


@given("cargo stands in, recording what it is asked")
def fake_cargo(tmp_path, env):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    cargo = bin_dir / "cargo"
    cargo.write_text('#!/bin/sh\necho "$*" >> "$CARGO_ASKED"\n')
    cargo.chmod(0o755)
    env["CARGO_ASKED"] = str(tmp_path / "cargo-asked")
    env["PATH"] = f"{bin_dir}{os.pathsep}{os.environ['PATH']}"


IMPORTS = '[[publisher.my-core]]\nversion = "1.0.0"\n'
MOVES = """#!/bin/sh
case "$1" in
  update) sed -i.bak '/name = "my-core"/{n;s/1\\.0\\.0/1.0.1/;}' Cargo.lock; rm Cargo.lock.bak ;;
  vet) VET ;;
  metadata) echo '{"packages": [], "workspace_members": []}' ;;
esac
"""


def _moving_cargo(repo, tmp_path, env, vet):
    (repo / "supply-chain").mkdir()
    (repo / "supply-chain" / "imports.lock").write_text(IMPORTS)
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (bin_dir / "cargo").write_text(MOVES.replace("VET", vet))
    (bin_dir / "cargo").chmod(0o755)
    env["PATH"] = f"{bin_dir}{os.pathsep}{os.environ['PATH']}"


# cargo vet writes what it fetched to imports.lock whether or not it passes.
RECORDS = "echo '[[publisher.my-core]]' > supply-chain/imports.lock; " \
          "echo 'version = \"1.0.1\"' >> supply-chain/imports.lock"


@given('cargo stands in, moving "my-core" to 1.0.1, which cargo vet covers by its publisher')
def cargo_covered(repo, tmp_path, env):
    _moving_cargo(repo, tmp_path, env, RECORDS)


@given('cargo stands in, moving "my-core" to 1.0.1, which cargo vet does not cover')
def cargo_uncovered(repo, tmp_path, env):
    _moving_cargo(repo, tmp_path, env,
                  RECORDS + """; echo '  my-core:1.0.1 missing ["safe-to-deploy"]'; exit 255""")


@given('cargo stands in, moving "my-core" to 1.0.1, while cargo vet misses "serde"')
def cargo_misses_another(repo, tmp_path, env):
    _moving_cargo(repo, tmp_path, env, """echo '  serde:1.0.0 missing ["safe-to-deploy"]'; exit 255""")


@then(parsers.parse('Cargo.lock has "{crate}" at "{version}", and imports.lock its publisher at "{recorded}"'))
def lock_and_publisher(repo, crate, version, recorded):
    assert nightly.locked(repo)[crate] == version
    assert f'version = "{recorded}"' in (repo / "supply-chain" / "imports.lock").read_text()


@when(parsers.parse('the nightly writes a body with the pinned crate "{crate}" kept back because "{why}"'),
      target_fixture="body")
def body_kept_back(crate, why):
    return nightly.body([], [], [], update=False,
                        held=[{"crate": crate, "from": "1.9.0", "to": "1.9.1", "why": why}])


def _updated(tmp_path):
    asked = tmp_path / "cargo-asked"
    return re.findall(r"-p (\S+)", asked.read_text()) if asked.exists() else []


@then(parsers.parse('cargo was asked to update "{crate}" alone'))
def updated_alone(tmp_path, crate):
    assert _updated(tmp_path) == [crate]


@then("cargo was asked to update nothing")
def updated_nothing(tmp_path):
    assert _updated(tmp_path) == []


@when(parsers.parse('cargo update --dry-run here says "{a}" and "{b}"'), target_fixture="tried")
def dry_run_here(repo, monkeypatch, a, b):
    said = subprocess.CompletedProcess([], 0, "", f"    {a}\n    {b}\n")
    monkeypatch.setattr(nightly, "cargo", lambda *_: said)
    return nightly.candidates(repo)


@given(parsers.parse('the origin remote is "{url}"'))
def origin_remote(repo, url):
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    subprocess.run(["git", "-C", str(repo), "remote", "add", "origin", url], check=True)


@given(parsers.parse('pub stands in, printing the key "{cid}"'))
def fake_pub(tmp_path, monkeypatch, cid):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    pub = bin_dir / "pub"
    asked = tmp_path / "pub-asked"
    pub.write_text(f'#!/bin/sh\necho "$*" >> "{asked}"\necho "key {cid}"\n')
    pub.chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")


@when(parsers.parse('I start the package "{name}" with a key, owned by "{owner}"'),
      target_fixture="stopped")
def start_with_key(repo, monkeypatch, name, owner):
    monkeypatch.setattr(new, "check_tools", lambda: [])
    with pytest.raises(SystemExit) as stop:
        new.run(repo, name, f"PKG-{name.upper():<6.6}-10-2026".replace(" ", "X"), "",
                owner=owner, lock=False)
    return str(stop.value)


@then(parsers.parse('it stops, saying "{text}"'))
def stops_saying(stopped, text):
    assert text in stopped, stopped


@then("pub was not asked to set the policy")
def no_policy(tmp_path):
    assert "policy" not in (tmp_path / "pub-asked").read_text()


@when(parsers.parse('pubrules makes the identifier of "{text}"'))
def identifier(pubtest_ctx, text):
    pubtest_ctx.attempt(lambda: cbor.cid(text.encode()))


@when(parsers.parse('pubrules makes the {hash_name} identifier of "{text}"'))
def identifier_by(pubtest_ctx, hash_name, text):
    pubtest_ctx.attempt(lambda: cbor.cid(text.encode(), hash_name))


@when("pubrules new reads it as a key")
def reads_as_key(pubtest_ctx):
    made = pubtest_ctx.result
    pubtest_ctx.attempt(lambda: new.CID.fullmatch(made) is not None)


@when(parsers.parse('I start the package "{name}" owned by "{owner}"'), target_fixture="printed")
def start_owned(repo, monkeypatch, capsys, name, owner):
    monkeypatch.setattr(new, "check_tools", lambda: [])
    assert new.run(repo, name, f"PKG-{name.upper():<6.6}-10-2026".replace(" ", "X"), "",
                   owner=owner, key=False, lock=False) == 0
    return capsys.readouterr().out


@then(parsers.parse('what it printed says "{first}" and "{second}"'))
def printed_says(printed, first, second):
    flat = " ".join(printed.split())
    assert first in flat and second in flat, printed


@then(parsers.parse('what it printed does not say "{first}" or "{second}"'))
def printed_lacks(printed, first, second):
    assert first not in printed and second not in printed, printed


@when("the tools are checked with no pub installed", target_fixture="problems")
def tools_checked(monkeypatch):
    monkeypatch.setattr(new, "version_of", lambda tool: None)
    return new.check_tools()


@then(parsers.parse('the install line names "{url}"'))
def install_line(problems, url):
    assert any(p.startswith("pub is not installed") and f"--git {url} " in p for p in problems)
    assert new.PUB_GIT == url


@when(parsers.parse('I start the package "{name}" without a key'))
def start(repo, monkeypatch, name):
    monkeypatch.setattr(new, "check_tools", lambda: [])
    assert new.run(repo, name, f"PKG-{name.upper():<6.6}-10-2026".replace(" ", "X"), "",
                   key=False, lock=False) == 0


@then(parsers.parse('it conforms to the standard but for "{rule}"'))
def conforms_but(repo, rule):
    _, problems = conform.run(repo, json.loads((repo / "pubrules.json").read_text()))
    assert problems and all(p.startswith(f"{rule}:") for p in problems), problems


# Another repository's releases: its tags in a git repository here, and its
# latest release from a stand-in `gh`.

@pytest.fixture
def released():
    """The commit each stand-in repository's latest tag names, by OWNER/NAME."""
    return {}


@given(parsers.parse('"{slug}" releases "{tag}"'))
def releases(ctx, tmp_path, env, released, slug, tag):
    _released(ctx, tmp_path, env, released, slug, tag)


def _released(ctx, tmp_path, env, released, slug, tag):
    """SLUG's latest release on GitHub is TAG, unless TAG is a branch ("main"): then it has
    none. Its tags are in a local git repository too, named as the code under test calls
    SLUG (the test org's name while recording), which `git ls-remote` reads."""
    released_on_github(ctx, slug, [tag] if tag.startswith("v") else [])
    stand_in = tmp_path / "stand-ins" / slug.replace("/", "-")
    stand_in.mkdir(parents=True)
    who = ["-c", "user.name=t", "-c", "user.email=t@example.com"]
    git = ["git", "-C", str(stand_in), *who]
    subprocess.run(["git", "init", "-q", str(stand_in)], check=True)
    subprocess.run([*git, "commit", "-q", "--allow-empty", "-m", tag], check=True)
    if tag.startswith("v"):
        subprocess.run([*git, "tag", "-a", tag, "-m", tag], check=True)
    if tag.startswith("v"):
        # The release's wheel, where a sha256 GitHub records none of is read from.
        name = slug.split("/")[1]
        asset = stand_in / "releases" / "download" / tag / f"{name}-{tag[1:]}-py3-none-any.whl"
        asset.parent.mkdir(parents=True)
        asset.write_text(f"the wheel of {name} {tag}\n")
    released[slug] = subprocess.run(
        [*git, "rev-parse", "HEAD"], check=True, capture_output=True, text=True).stdout.strip()
    env["PUBRULES_GIT_BASE"] = str(tmp_path / "remotes")

    def place(name):
        (tmp_path / "remotes" / name).parent.mkdir(parents=True, exist_ok=True)
        stand_in.rename(tmp_path / "remotes" / name)
    recorded(ctx, slug, place)
    return stand_in


# A stand-in integrations release: its command, as `python -m integrations`.
MIGRATES = """
import json, os, sys
if sys.argv[1:] == ["migrate", "--help"]:
    sys.exit(0)
assert sys.argv[1] == "migrate", sys.argv
with open({seen!r}, "w") as out:
    json.dump(dict(os.environ), out)
data = json.load(open("integrations.json"))
does = {does!r}
if does == "changes nothing":
    sys.exit(0)
data = {{"version": 2, **data}}
if "--except-until" in sys.argv:
    data["outside_caller"] = [{{"until": sys.argv[sys.argv.index("--except-until") + 1]}}]
json.dump(data, open("integrations.json", "w"))
if does == "fails after writing":
    sys.exit("it is not to be migrated")
"""


@given(parsers.parse('"{slug}" releases "{tag}", with no migrate command'))
def releases_no_migrate(ctx, tmp_path, env, released, slug, tag):
    release_of(ctx, tmp_path, env, released, slug, tag, "import sys; sys.exit(2)\n")


@given(parsers.parse('"{slug}" releases "{tag}", whose migrate command {does}'))
def releases_migrate(ctx, tmp_path, env, released, slug, tag, does):
    if not os.environ.get("GH_TOKEN"):  # recording, the recorder's: a made-up one would read nothing
        env["GH_TOKEN"] = "a-token"  # a token pubrules has, which migrate must not be given
    release_of(ctx, tmp_path, env, released, slug, tag, MIGRATES.format(seen=str(tmp_path / "seen.json"), does=does))


def release_of(ctx, tmp_path, env, released, slug, tag, command):
    stand_in = _released(ctx, tmp_path, env, released, slug, tag)
    source = stand_in / "src" / "integrations"
    source.mkdir(parents=True)
    (source / "__init__.py").write_text("")
    (source / "__main__.py").write_text(command)
    git = ["git", "-C", str(stand_in), "-c", "user.name=t", "-c", "user.email=t@example.com"]
    subprocess.run([*git, "add", "-A"], check=True)
    subprocess.run([*git, "commit", "-q", "-m", "its command"], check=True)
    subprocess.run([*git, "tag", "-f", "-a", tag, "-m", tag], check=True, capture_output=True)
    released[slug] = subprocess.run([*git, "rev-parse", "HEAD"], check=True, capture_output=True,
                                    text=True).stdout.strip()


@given(parsers.parse('the day is "{day}"'))
def the_day(env, day):
    env["PUBRULES_TODAY"] = day


@given("pubrules.json is a Node repository's, and its lock pins this pubrules")
def node_repository(repo):
    (repo / "pubrules.json").write_text(json.dumps({"kind": "utility", "ci": {"language": "node"}}) + "\n")
    lock = repo / "tests" / "requirements.lock"
    lock.parent.mkdir(exist_ok=True)
    lock.write_text(f"pubrules=={nightly.__version__} \\\n    --hash=sha256:{'0' * 64}\n")


@given(parsers.parse('"{path}" calls its scan at that release'))
def calls_scan(repo, released, path):
    (slug, commit), = released.items()
    file = repo / path
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(f"    uses: {slug}/.github/workflows/scan.yml@{commit} # v0.20.0\n")


@when(parsers.parse('integrations.json follows "{slug}" to "{version}" at "{commit}"'), target_fixture="said")
def follows(repo, env, monkeypatch, capsys, slug, version, commit):
    monkeypatch.setenv("PUBRULES_GIT_BASE", env["PUBRULES_GIT_BASE"])
    assert integrations_file.migrate(repo, slug, version, commit) == []
    return capsys.readouterr().err


@then(parsers.parse('what it said mentions "{text}"'))
def said_mentions(said, text):
    assert text in said, said


@then("the migrate command was given no token")
def no_token(tmp_path):
    seen = json.loads((tmp_path / "seen.json").read_text())
    assert "PATH" in seen and not [name for name in seen if "TOKEN" in name], seen


@given(parsers.parse('pubrules.json lists "{wheel}" in deploy.providers'))
def lists_provider(repo, wheel):
    (repo / "pubrules.json").write_text(json.dumps(
        {"kind": "utility", "deploy": {"providers": [{"distribution": "somedeploy", "wheel": wheel,
                                                      "sha256": "0" * 64}]}}) + "\n")


@then(parsers.parse('"{path}" pins "{slug}" to the commit of "{tag}"'))
def pins_other(repo, released, path, slug, tag):
    text = (repo / path).read_text()
    assert f"{slug}/.github/workflows/" in text or f"{slug}/actions/" in text
    assert f"@{released[slug]} # {tag}\n" in text, text


@then(parsers.parse('"{path}" sources "{module}" at the commit of "{tag}"'))
def sources_at(repo, released, path, module, tag):
    slug = module.split("//", 1)[0]
    text = (repo / path).read_text()
    assert f'"github.com/{module}?ref={released[slug]}" # {tag}' in text, text


# Third-party actions: `pubrules actions`.

@given(parsers.parse('the workflow "{name}" uses "{first}" and "{second}" at "{pin}"'))
def workflow_uses_both(repo, name, first, second, pin):
    path = repo / ".github" / "workflows" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(f"      - uses: {action}@{pin}\n" for action in (first, second)))


@given(parsers.parse('the generated workflow "{name}" uses "{pin}"'))
def generated_uses(repo, name, pin):
    from pubrules.ci import HEADER
    path = repo / ".github" / "workflows" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"{HEADER}      - uses: {pin}\n")


@then(parsers.parse('it prints "{line}" once'))
def prints_once(result, line):
    out = result.stdout.decode() if isinstance(result.stdout, bytes) else result.stdout
    assert out.splitlines().count(line) == 1, out


@then(parsers.parse('"{path}" uses "{action}" at the commit of "{tag}"'))
def uses_at(repo, released, path, action, tag):
    slug = "/".join(action.split("/")[:2])
    text = (repo / path).read_text()
    assert f"{action}@{released[slug]} # {tag}" in text, text


@given(parsers.parse('a committed workflow pins "{slug}" at v{old}, whose latest release is v{latest}'))
def committed_action(repo, monkeypatch, slug, old, latest):
    path = repo / ".github" / "workflows" / "ci.yml"
    path.parent.mkdir(parents=True)
    path.write_text(f"      - uses: {slug}@{'1' * 40} # v{old}\n")
    subprocess.run(["git", "add", "-A"], cwd=repo, check=True)
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "ci"],
                   cwd=repo, check=True)
    monkeypatch.setattr(nightly, "latest_tag", lambda s: f"v{latest}" if s == slug else None)
    monkeypatch.setattr(nightly, "tag_commit", lambda s, tag: "2" * 40)


@when(parsers.parse('I find the pubrules pins in a lock pinning "{wheel}"'))
def pins_in_lock(pubtest_ctx, wheel):
    from pubrules.freshness import PIN  # noqa: PLC0415
    pubtest_ctx.attempt(lambda: PIN.findall(f"pubrules @ {wheel}\n"))


# A row's category follows what the commit moves: a run-time requirement is
# something a package's users install, so pubrel prepare must see it.

PYPROJECT = '[project]\nname = "demo"\ndependencies = ["{requires}"]\n{extra}'
WHO = ["-c", "user.name=t", "-c", "user.email=t@t"]


@given(parsers.parse('a git repository whose pyproject.toml requires "{requires}"'))
def pyproject_repository(repo, requires):
    (repo / "pyproject.toml").write_text(PYPROJECT.format(requires=requires, extra=""))
    for argv in (["init", "-q"], ["add", "-A"], [*WHO, "commit", "-q", "-m", "start"]):
        subprocess.run(["git", *argv], cwd=repo, check=True)


@given(parsers.parse('a pubrel that asks for a row for the package "{package}", outside it'))
def pubrel_outside(repo, tmp_path, monkeypatch, package):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    script = bin_dir / "pubrel"
    script.write_text(
        "#!/bin/sh\n"
        f'if [ "$1" = check ]; then echo "run \\`pubrel add --package {package} CATEGORY"; exit 1; fi\n'
        f'echo "$@" >> "{tmp_path}/pubrel-calls"\n')
    script.chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")


@when(parsers.parse('its pyproject.toml comes to require "{requires}" and the nightly commits it'))
def requirement_moves(repo, requires):
    (repo / "pyproject.toml").write_text(PYPROJECT.format(requires=requires, extra=""))
    assert nightly.commit(repo, "Nightly", [])


@when(parsers.parse('its pyproject.toml comes to want "{wants}" for its tests and the nightly '
                    'commits it'))
def dev_requirement_moves(repo, wants):
    text = (repo / "pyproject.toml").read_text()
    (repo / "pyproject.toml").write_text(text + f'\n[dependency-groups]\ntest = ["{wants}"]\n')
    assert nightly.commit(repo, "Nightly", [])


@then(parsers.parse('pubrel add was run with the category "{category}"'))
def pubrel_category(tmp_path, category):
    calls = (tmp_path / "pubrel-calls").read_text().splitlines()
    assert calls == [f"add --package demo {category} Nightly"], calls


CARGO = '[workspace]\nmembers = []\n\n[workspace.dependencies]\n{name} = "{version}"\n'


@given(parsers.parse('a git repository whose Cargo.toml has the workspace requirement {name} '
                     '"{version}"'))
def cargo_repository(repo, name, version):
    (repo / "Cargo.toml").write_text(CARGO.format(name=name, version=version))
    for argv in (["init", "-q"], ["add", "-A"], [*WHO, "commit", "-q", "-m", "start"]):
        subprocess.run(["git", *argv], cwd=repo, check=True)


@when(parsers.parse('its Cargo.toml comes to have the workspace requirement {name} "{version}" '
                    'and the nightly commits it'))
def workspace_requirement_moves(repo, name, version):
    (repo / "Cargo.toml").write_text(CARGO.format(name=name, version=version))
    assert nightly.commit(repo, "Nightly", [])


@then(parsers.re(r'the file "(?P<name>[^"]+)" pins (?P<what>this pubrules|pubrules (?P<version>\S+))$'))
def pins_pubrules_by_name(repo, name, what, version):
    from pubrules import __version__  # noqa: PLC0415
    assert (repo / name).read_text().strip() == f"pubrules=={version or __version__}"


@when(parsers.parse('the nightly runs with npm failing with "{said}"'), target_fixture="ran")
def nightly_npm_fails(repo, monkeypatch, capsys, said):
    from pubrules import cli, locking  # noqa: PLC0415

    real = subprocess.run
    monkeypatch.setattr(nightly.subprocess, "run", lambda argv, *args, **kwargs:
                        subprocess.CompletedProcess(argv, 1, "", said + "\n") if argv[0] == "npm"
                        else real(argv, *args, **kwargs))
    monkeypatch.setattr(nightly, "pins", lambda *a, **k: [])
    monkeypatch.setattr(nightly, "record", lambda *a, **k: [])
    monkeypatch.setattr(locking, "lock", lambda root: (root / cli.LOCK).write_text(LOCK_TEXT.replace("9.0.0", "9.1.0")))
    monkeypatch.chdir(repo)
    assert nightly.nightly(repo, "0.5.4", Path("body.md")) == 0
    return {"made": capsys.readouterr().out.strip(), "body": (repo / "body.md").read_text()}


@then(parsers.parse('its body has the section "{heading}" with "{line}"'))
def its_body_section(ran, heading, line):
    assert f"- {line}" in ran["body"].split(heading + "\n", 1)[1], ran["body"]


@then(parsers.parse('its body has no section "{heading}"'))
def its_body_lacks(ran, heading):
    assert heading not in ran["body"], ran["body"]


@given(parsers.parse('the committed script "{path}" runs "{slug}" at "{line}"'))
def committed_script(repo, path, slug, line):
    script = repo / path
    script.parent.mkdir(parents=True, exist_ok=True)
    name = slug.split("/")[1]
    script.write_text(f"#!/usr/bin/env bash\n{line}\n"
                      f'exec uvx --from "https://github.com/{slug}/releases/download/v$version/{name}-$version-py3-none-any.whl" {name}\n')
    for argv in (["init", "-q"], ["add", path]):
        subprocess.run(["git", *argv], cwd=repo, check=True)


@given(parsers.parse('the latest release of "{slug}" is "{tag}"'))
def latest_release_is(monkeypatch, slug, tag):
    monkeypatch.setattr(nightly, "latest_tag", lambda s: tag if s == slug else None)


@given(parsers.parse('pubrules.json\'s deploy.providers has the wheel of "{slug}" {version}'))
def provider_wheel(repo, slug, version):
    name = slug.split("/")[1]
    wheel = f"https://github.com/{slug}/releases/download/v{version}/{name}-{version}-py3-none-any.whl"
    (repo / "pubrules.json").write_text(json.dumps({"deploy": {"providers": [{"wheel": wheel, "sha256": "0" * 64}]}}))
    assert nightly.provided(repo) == {name}


@when("the nightly moves the pins alone", target_fixture="moves")
def moves_pins(repo):
    return nightly.pins(repo, "", lock=False)


@then(parsers.parse('it says "{line}"'))
def says_move(moves, line):
    assert line in moves, moves


@given(parsers.parse('a workspace whose crates "{one}" and "{two}" have a stale SUPPLY-CHAIN.md, and which publishes '
                     'only "{published}"'))
def workspace_reports(repo, one, two, published):
    (repo / "pubrules.json").write_text(json.dumps({"kind": "rust", "published": [published]}))
    (repo / "Cargo.toml").write_text(f'[workspace]\nresolver = "3"\nmembers = ["{one}", "{two}"]\n')
    for name in (one, two):
        (repo / name / "src").mkdir(parents=True)
        (repo / name / "src" / "lib.rs").write_text("")
        (repo / name / "Cargo.toml").write_text(f'[package]\nname = "{name}"\nversion = "0.1.0"\nedition = "2024"\n')
        (repo / name / "SUPPLY-CHAIN.md").write_text("stale\n")
    (repo / "supply-chain").mkdir()
    (repo / "supply-chain" / "config.toml").write_text('[cargo-vet]\nversion = "0.10"\n')
    (repo / "supply-chain" / "audits.toml").write_text("[audits]\n")
    (repo / "supply-chain" / "imports.lock").write_text("")
    (repo / "Cargo.lock").write_text("version = 4\n" + "".join(
        f'\n[[package]]\nname = "{name}"\nversion = "0.1.0"\n' for name in (one, two)))


@when("the nightly makes the supply-chain reports again")
def reports_again(repo):
    nightly.refresh_reports(repo)


@then(parsers.parse('the reports of "{one}" and "{two}" are both current'))
def reports_current(repo, one, two):
    from pubrules.supply_chain import run  # noqa: PLC0415
    assert run(repo, [one, two], check=True) in (0, None)
    assert "stale" != (repo / two / "SUPPLY-CHAIN.md").read_text().strip()
