"""`pubrules audit`: a release cites a current quality audit (RS-REL-01).

The rust-crate-quality agent writes its report on a package's release to
`audit/<package>-<version>.md`, starting with a header:

    ---
    package: example-crate
    version: 0.1.1
    standard: <sha256 of the Rust crate standard it audited against>
    blocking: 0
    date: 2026-10-13
    auditor: rust-crate-quality
    ---

`pubrules audit --check [PACKAGE VERSION]` passes only when that report exists,
names that package and version, was made against the standard this pubrules
ships, and counts no finding that blocks a release. Without arguments it
checks the release `pubrel prepare` is cutting, which pubrel gives every
security check as `PUBREL_PACKAGE` and `PUBREL_VERSION`. A repository
declares it in `release.json` as a security check, so `pubrel prepare` cuts
no release without one, and the release's signed security record cites the
report. `pubrules audit --standard` prints the standard's sha256, for the
header.

`pubrules audit-prepare` writes a report with every machine-decidable rule
decided and each rule that needs judgement marked `[needs review]`;
`pubrules audit-draft` marks what Claude drafts for those rules
`[machine-drafted by MODEL: needs human review]`. Either mark fails the
check, so no report passes until a person has judged every rule. A report
`prepare` wrote ends in a scopes block: the hashes of what each judged rule
depends on, and the words of each rule it judged. The check hashes the tree
again and refuses the report when any of those changed after the commit it
audited. The commit a report names must be an ancestor of HEAD: a rebase or a
squash puts another in its place, and nobody can then find what was judged. A standard changed elsewhere since, in rules the report did not
judge, does not stale it; a report with no scopes block must name the
current standard's sha256.
"""

from __future__ import annotations

import os
import re
import sys
from pathlib import Path

from . import standard
from .audit_report import DIR, FIELDS, PENDING, current, header  # noqa: F401
from .stopped import Usage


def check(root: Path, package: str, version: str) -> tuple[str | None, str]:
    """(problem or None, the line that describes the report)."""
    rel = f"{DIR}/{package}-{version}.md"
    path = root / rel
    if not path.is_file():
        return (f"no {rel}: run `pubrules audit-prepare --package {package}`, which writes it "
                f"with every rule a machine can decide, then review the rules it marks (or have "
                f"the rust-crate-quality agent write it)"), rel
    text = path.read_text(encoding="utf-8")
    fields = header(text)
    if fields is None:
        return f"{rel} has no header (--- package, version, standard, blocking ... ---)", rel
    missing = [f for f in FIELDS if not fields.get(f)]
    if missing:
        return f"{rel}: its header gives no {', '.join(missing)}", rel
    if fields["package"] != package or fields["version"] != version:
        return (f"{rel} is a report on {fields['package']} {fields['version']}, "
                f"not {package} {version}"), rel
    if fields["standard"] != current():
        reworded = reworded_rules(text)
        if reworded is None:
            return (f"{rel} audited against another version of the standard "
                    f"({fields['standard'][:12]}, not {current()[:12]}): audit again"), rel
        if reworded:
            return (f"{rel} judged {len(reworded)} rule(s) whose words in the standard have changed "
                    f"since: {', '.join(reworded)}. Run `pubrules audit-prepare --package {package} "
                    f"--version {version} --force`, which keeps every other verdict the last release "
                    f"carried, and judge those again"), rel
    try:
        blocking = int(fields["blocking"])
    except ValueError:
        return f"{rel}: blocking is {fields['blocking']!r}, not a count", rel
    pending = PENDING.findall(text)
    if pending:
        return (f"{rel} has {len(pending)} rule(s) nobody has judged yet (marked {pending[0]}): "
                f"review each, record what you find, and remove its mark"), rel
    if blocking:
        return f"{rel} lists {blocking} finding(s) that block a release: resolve them and audit again", rel
    lost = unreachable_commit(root, fields.get("commit", ""), text)
    if lost:
        return f"{rel} {lost}", rel
    changed = stale_scopes(root, package, version, text)
    if changed:
        return (f"{rel} is stale: what {len(changed)} of its judged rule(s) depend on changed after "
                f"the commit it audited ({fields.get('commit', '?')[:12]}): {'; '.join(changed[:10])}"
                f"{'; ...' if len(changed) > 10 else ''}. Judge those rules again for the change, then "
                f"`pubrules audit-prepare --package {package} --version {version} --rescope` records "
                f"the tree as audited (or prepare the report anew)"), rel
    return None, (f"{rel}: {package} {version} audited on {fields['date']} by "
                  f"{fields['auditor']} against the current standard ({current()[:12]}); "
                  f"0 findings block a release")


def unreachable_commit(root: Path, named: str, text: str) -> str | None:
    """Why the commit a report audited (its header's, and its scopes block's)
    cannot be found from HEAD, or None when it can: the report names none, or
    this is no git repository."""
    from . import audit_scope
    git = audit_scope.git
    if git(root, "rev-parse", "--verify", "--quiet", "HEAD").returncode:
        return None
    block = (audit_scope.parse(text) or {}).get("commit", "")
    for commit in dict.fromkeys(c for c in (named, block) if c):
        if not re.fullmatch(r"[0-9a-f]{7,64}", str(commit)):
            return f"names {commit!r} as the commit it audited, which is no commit's hash"
        if not git(root, "merge-base", "--is-ancestor", commit, "HEAD").returncode:
            continue
        if git(root, "rev-parse", "--is-shallow-repository").stdout.strip() == "true":
            return (f"audited commit {commit[:12]}, which this shallow clone cannot show is an ancestor "
                    f"of HEAD: fetch more history (`git fetch --unshallow`; in a workflow, "
                    f"actions/checkout with `fetch-depth: 0`)")
        return (f"audited commit {commit[:12]}, which is not an ancestor of HEAD: a rebase, or a "
                f"squash or rebase merge, put another commit in its place (main takes merge commits "
                f"only, by the ruleset `pubrules protect` applies). Check that what was judged still "
                f"holds, then `pubrules audit-prepare --rescope` with this report's --package and "
                f"--version records the commit at HEAD")
    return None


def reworded_rules(text: str) -> list[str] | None:
    """The judged rules a report's scopes block names whose words in the
    standard have changed since (or which the standard no longer has); None
    for a report with no scopes block, which only the whole standard's sha256
    can date."""
    from . import audit_scope
    data = audit_scope.parse(text)
    if data is None:
        return None
    now = {r["id"]: r for r in standard.load()["judged"]}
    out = []
    for key, was in sorted(data.get("rules", {}).items(), key=lambda kv: [int(n) for n in kv[0].split(".")]):
        if was.get("status") not in ("judged", "carried"):
            continue
        rule = now.get(key)
        if rule is None or rule["text_sha256"] != was.get("text"):
            out.append(f"§{key}" + (f" {rule['title']}" if rule else " (no longer in the standard)"))
    return out


def stale_scopes(root: Path, package: str, version: str, text: str) -> list[str]:
    """Each judged rule whose scope changed after the report was made, from
    the scopes block `pubrules audit-prepare` writes; none for a report
    without one."""
    from . import audit_scope
    if audit_scope.parse(text) is None:
        return []
    from .audit_package import Package
    return audit_scope.stale(Package(root, package, version), text)


def run(root: Path, args: list[str], show_standard: bool) -> int:
    if show_standard:
        print(current())
        return 0
    if not args:
        args = [os.environ.get("PUBREL_PACKAGE", ""), os.environ.get("PUBREL_VERSION", "")]
    if len(args) != 2 or not all(args):
        raise Usage("pubrules: audit --check takes PACKAGE VERSION, or runs as a security check of "
                    "`pubrel prepare`, which sets PUBREL_PACKAGE and PUBREL_VERSION")
    problem, line = check(root, args[0], args[1])
    if problem:
        print(f"pubrules: {problem}", file=sys.stderr)
        return 1
    print(line)
    return 0
