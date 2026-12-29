"""Steps for `pubrules audit`, against reports written into a scratch
repository."""

from __future__ import annotations

import subprocess
import shutil
from pytest_bdd import given, parsers, scenarios, then

from pubrules import audit

scenarios("audit.feature")


def report(repo, package, version, standard, blocking, header=True, body="Nothing blocks a release.\n"):
    path = repo / "audit" / f"{package}-{version}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    head = (f"---\npackage: {package}\nversion: {version}\nstandard: {standard}\n"
            f"blocking: {blocking}\ndate: 2026-10-13\nauditor: rust-crate-quality\n---\n")
    path.write_text((head if header else "") + "# Audit\n\n" + body)


@given(parsers.parse('an audit report on "{package}" "{version}" against the current standard with {blocking:d} blocking'))
def current_report(repo, package, version, blocking):
    report(repo, package, version, audit.current(), blocking)


@given(parsers.parse('an audit report on "{package}" "{version}" against the current standard with {blocking:d} blocking, and a rule marked "{mark}"'))
def marked_report(repo, package, version, blocking, mark):
    report(repo, package, version, audit.current(), blocking,
           body=f"## Needs review\n\n### §1.6 Related crates **{mark}**\n")


@given(parsers.parse('an audit report on "{package}" "{version}" against an older standard with {blocking:d} blocking'))
def old_report(repo, package, version, blocking):
    report(repo, package, version, "0" * 64, blocking)


@given(parsers.parse('an audit report on "{package}" "{version}" with no header'))
def bare_report(repo, package, version):
    report(repo, package, version, "", 0, header=False)


@given(parsers.parse('that report is renamed as if it were on "{package}" "{version}"'))
def renamed(repo, package, version):
    written, = (repo / "audit").iterdir()
    written.rename(written.with_name(f"{package}-{version}.md"))


@given(parsers.parse('pubrel is cutting "{package}" "{version}"'))
def cutting(env, package, version):
    env["PUBREL_PACKAGE"] = package
    env["PUBREL_VERSION"] = version


def git(at, *args: str) -> str:
    done = subprocess.run(["git", "-C", str(at), "-c", "user.name=t", "-c", "user.email=t@example.com", *args],
                          check=True, capture_output=True, text=True)
    return done.stdout.strip()


def commit(at, message: str) -> str:
    git(at, "commit", "-q", "--allow-empty", "-m", message)
    return git(at, "rev-parse", "HEAD")


def audit_naming(at, package: str, version: str, audited: str) -> None:
    report(at, package, version, audit.current(), 0)
    path = at / "audit" / f"{package}-{version}.md"
    path.write_text(path.read_text().replace("---\n", f"---\ncommit: {audited}\n", 1))
    git(at, "add", "-A")
    git(at, "commit", "-q", "-m", "the audit")


@given(parsers.parse('an audit of "{package}" "{version}" naming a commit of a branch that main took {how}'))
def landed(repo, package, version, how):
    git(repo, "init", "-q", "-b", "main")
    commit(repo, "the start")
    git(repo, "switch", "-q", "-c", "work")
    (repo / "code").write_text("the change\n")
    git(repo, "add", "code")
    audit_naming(repo, package, version, commit(repo, "the change"))
    git(repo, "switch", "-q", "main")
    if how == "by a merge commit":
        git(repo, "merge", "-q", "--no-ff", "-m", "merge work", "work")
    else:
        assert how == "squashed", how
        git(repo, "merge", "-q", "--squash", "work")
        git(repo, "commit", "-q", "-m", "work, squashed")


@given(parsers.parse('an audit of "{package}" "{version}" naming a commit older than a shallow clone holds'))
def shallow(repo, tmp_path, package, version):
    full = tmp_path / "full"
    full.mkdir()
    git(full, "init", "-q", "-b", "main")
    audit_naming(full, package, version, commit(full, "the change"))
    subprocess.run(["git", "clone", "-q", "--depth", "1", full.as_uri(), str(repo / "clone")], check=True)
    shutil.copytree(repo / "clone", repo, dirs_exist_ok=True)
    shutil.rmtree(repo / "clone")


@then("it prints the sha256 of the standard pubrules ships")
def prints_digest(result):
    out = result.stdout.decode() if isinstance(result.stdout, bytes) else result.stdout
    assert out.strip() == audit.current()
