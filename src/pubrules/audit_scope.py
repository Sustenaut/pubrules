"""What each judged rule's verdict depends on, hashed, so a verdict carries
from one release's audit to the next while nothing it depends on changes.

`standard.json` gives each judged rule a `scope` (the parts listed in
standard.py's SCOPES) and a `text_sha256` of its words. `pubrules audit
prepare` hashes every part from the tree and writes the hashes in a fenced
block at the end of the report, with the commit audited:

    ```json pubrules-audit-scopes
    {"version": 1, "package": ..., "commit": ..., "rules": {...}, "files": {...}}
    ```

On the next release, prepare reads the report at the last release tag. When
that report was accepted (no rule left marked, nothing blocking), each rule
whose words and scope are unchanged keeps its verdict, labelled "carried
from VERSION", and needs nobody. A rule judged per file is marked again only
for the files that changed. `pubrules audit --check` hashes the tree again
and refuses a report whose judged rules' scopes changed after it was made.
"""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
from pathlib import Path

BLOCK = "json pubrules-audit-scopes"
BLOCK_RE = re.compile(r"```json pubrules-audit-scopes\n(.*?)\n```", re.S)
SEMVER = re.compile(r"\b\d+\.\d+\.\d+(?:[-+][\w.]+)?\b")
PIN = re.compile(r"(uses:\s*[^\s@]+)@\S+(?:\s+#.*)?")
# What a nightly moves in a workflow: commits, release versions, and the
# tags a tool is installed from (`"tag": "publet-core-v0.2.1"`).
TAG = re.compile(r"""(\btag\\?["']?\s*[:=]\s*\\?["']?)[\w./+-]+""")
MOVES = re.compile(r"\b[0-9a-f]{40}\b|\bv?\d+\.\d+\.\d+(?:[-+][\w.]+)?\b")
# The `release` block of the plan pubrules writes into ci.yml: the paths a
# release pull request changes (ci.RELEASE_ONLY). Which jobs run is what CI
# runs; that list of files is not, and it changes when pubrules does.
PLAN_RELEASE = re.compile(r',\s*"release":\s*\{\s*"records":[^{}]*\}')
# A two-part version given to a version input (`python-version: "3.14"`),
# which moves as an x.y.z one does.
VERSION_INPUT = re.compile(r"""(\b[\w-]*version\\?["']?[ \t]*:[ \t]*\\?["']?)v?\d+\.\d+(?![\w.])""")
USAGE_CONST = re.compile(r"^\s*(?:pub(?:\([\w:]+\))?\s+)?(?:const|static)\s+\w*(?:USAGE|HELP)\w*\s*:\s*&(?:'static\s+)?str\s*=")
NOT_TESTS = re.compile(r"(\.lock|requirements[\w.-]*\.txt|install-lock|\.pyc)$")
# What a rule's block holds once judged: any status but the two that leave
# it for a person.
RULE_BLOCK = re.compile(r"^<!-- rule ([\d.]+) (\w+) -->\n(.*?)^<!-- /rule -->", re.S | re.M)


def sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def git(root: Path, *args: str) -> subprocess.CompletedProcess:
    from .audit_package import run
    return run(["git", *args], root)


# --- normalising the parts ---------------------------------------------------------


def blank_versions(text: str, name: str) -> str:
    """Each version number on a line that names the package, blanked: the
    package's own version moves with every release and changes no verdict."""
    out = []
    for line in text.splitlines():
        if re.search(rf"(?<![\w-]){re.escape(name)}(?![\w-])", line):
            line = SEMVER.sub("X.Y.Z", line)
        out.append(line)
    return "\n".join(out)


def read(path: Path | None) -> str:
    if path is None or not path.is_file():
        return ""
    try:
        return path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return sha(path.read_bytes().hex())


def kept_files(pkg, directory: Path) -> set[Path]:
    """Every file under a directory that git would not ignore: tracked, or
    untracked but not ignored. A checkout that ran the tests holds caches
    (`.pytest_cache`) that a fresh worktree lacks; they are not the tests,
    and a scope that hashed them would call the report stale there. Outside
    a git repository, every file."""
    listed = git(pkg.root, "ls-files", "-z", "--cached", "--others", "--exclude-standard",
                 "--", str(directory))
    if listed.returncode:
        return {p for p in directory.rglob("*") if p.is_file()}
    return {p for p in (pkg.root / n for n in listed.stdout.split("\0") if n) if p.is_file()}


def files_text(pkg, paths) -> str:
    """Several files as one text, each under its path."""
    return "\n".join(f"== {pkg.rel(p)} ==\n{read(p)}" for p in sorted(paths))


def deps(table: dict) -> dict:
    """A dependency table without version requirements: each dependency's
    name, package, features, optional flag and source."""
    out = {}
    for dep, spec in sorted((table or {}).items()):
        if isinstance(spec, str):
            out[dep] = {}
        elif isinstance(spec, dict):
            out[dep] = {k: v for k, v in sorted(spec.items()) if k != "version"}
    return out


def dependency_tables(toml: dict, kind: str) -> dict:
    tables = {"": {k: deps(toml.get(k)) for k in kind}}
    for target, spec in sorted((toml.get("target") or {}).items()):
        tables[target] = {k: deps(spec.get(k)) for k in kind}
    return tables


def headed(doc: list[tuple[int, str]], pattern: re.Pattern) -> str:
    """Every section of a Markdown text whose heading matches, with the
    sections under it."""
    from .audit_package import headings
    heads = headings(doc)
    lines: set[int] = set()
    for line, level, text in heads:
        if not pattern.search(text):
            continue
        end = next((n for n, lv, _ in heads if n > line and lv <= level), None)
        lines |= {n for n, _ in doc if line <= n and (end is None or n < end)}
    return "\n".join(t for n, t in doc if n in lines)


def related_rows(pkg) -> list[tuple[str, str]]:
    """(crate, version claimed) for each row of the Related tables: the
    crate root's and the README's."""
    from .audit_package import VERSION, crate_root_docs, markdown, section_of
    docs = []
    if pkg.lib is not None:
        docs.append(section_of(crate_root_docs(pkg.lib), re.compile(r"related", re.I)))
    readme = pkg.readme()
    if readme is not None:
        docs.append(section_of(markdown(readme), re.compile(r"related", re.I)))
    rows = set()
    for doc in docs:
        table = [t.strip() for _, t in doc if t.strip().startswith("|")]
        for i, t in enumerate(table):
            if re.match(r"\|\s*:?-", t) or (i + 1 < len(table) and re.match(r"\|\s*:?-", table[i + 1])):
                continue
            cells = [c.strip() for c in t.strip("|").split("|")]
            word = re.sub(r"[`*\[\]]|\(.*?\)", "", cells[0]).strip().split()
            if not word:
                continue
            found = next((m for c in cells[1:] for m in [re.fullmatch(r"v?(\d+(?:\.\d+){0,2})", c)] if m), None) \
                or VERSION.search(" ".join(cells[1:]))
            rows.add((word[0], found.group(1) if found else ""))
    return sorted(rows)


def lock_related(pkg) -> dict:
    """For each Related row, whether the version it claims covers what
    Cargo.lock holds of that crate: a lock move inside the claim ("1" and
    1.0.156 to 1.0.157) changes nothing a person judged; one out of it does."""
    lock = pkg.lock_versions()
    out = {}
    for name, version in related_rows(pkg):
        locked = lock.get(name) or lock.get(name.replace("-", "_")) or set()
        covered = bool(version) and any(v == version or v.startswith(version + ".") for v in locked)
        out[f"{name} {version}"] = "not a dependency" if not locked else "covers the lock" if covered else "differs"
    return out


def usage(pkg) -> str:
    """The usage and help text in the sources, as written: each string
    constant named USAGE or HELP, to the `;` that ends it. A binary with none
    depends on its whole main file, which holds its argument handling."""
    found = []
    for path in pkg.sources():
        lines = read(path).splitlines()
        i = 0
        while i < len(lines):
            if USAGE_CONST.match(lines[i]):
                start = i
                while i < len(lines) and not lines[i].rstrip().endswith(";"):
                    i += 1
                found.append(f"== {pkg.rel(path)} ==\n" + "\n".join(lines[start:i + 1]))
            i += 1
    if found:
        return "\n".join(found)
    return files_text(pkg, [Path(b["src_path"]) for b in pkg.bins])


def release_field(pkg, key: str):
    entry = {k: v for k, v in pkg.release.items() if not k.startswith("_")}
    return entry.get(key)


def part(pkg, name: str) -> str:
    """One shared part of a scope, normalised, as text."""
    from .audit_package import crate_root_docs, markdown, section_of
    if name == "crate-docs":
        return blank_versions("\n".join(t for _, t in crate_root_docs(pkg.lib)), pkg.name) if pkg.lib else ""
    if name == "crate-docs:related":
        if pkg.lib is None:
            return ""
        doc = section_of(crate_root_docs(pkg.lib), re.compile(r"related", re.I))
        return "\n".join(t for _, t in doc)
    readme = pkg.readme()
    if name == "readme":
        return blank_versions(read(readme), pkg.name)
    if name == "readme:commands":
        doc = markdown(readme) if readme else []
        return blank_versions(headed(doc, re.compile(r"command|usage|using|option|flag", re.I)), pkg.name)
    if name == "readme:related":
        doc = markdown(readme) if readme else []
        return "\n".join(t for _, t in section_of(doc, re.compile(r"related", re.I)))
    if name == "usage":
        return usage(pkg)
    if name == "security":
        return read(next((p for p in (pkg.dir / "SECURITY.md", pkg.root / "SECURITY.md") if p.is_file()), None))
    if name == "workflows":
        flows = sorted((pkg.root / ".github" / "workflows").glob("*.y*ml"))
        text = PLAN_RELEASE.sub("", files_text(pkg, flows))
        text = TAG.sub(r"\1<pin>", PIN.sub(r"\1@<pin>", text))
        return VERSION_INPUT.sub(r"\1<pin>", MOVES.sub("<pin>", text))
    if name == "release-json:security":
        return json.dumps(release_field(pkg, "security"), sort_keys=True)
    if name == "release-json:semver-checks":
        return json.dumps(release_field(pkg, "semver-checks"), sort_keys=True)
    toml = pkg.toml
    if name == "manifest:metadata":
        package = {k: v for k, v in (toml.get("package") or {}).items() if k != "version"}
        return json.dumps(package, sort_keys=True, default=str)
    if name == "manifest:features":
        return json.dumps(toml.get("features") or {}, sort_keys=True)
    if name == "manifest:rust-version":
        return json.dumps(pkg.field("rust-version"))
    if name == "manifest:dependencies":
        return json.dumps(dependency_tables(toml, ("dependencies", "build-dependencies")), sort_keys=True)
    if name == "manifest:dev-dependencies":
        return json.dumps(dependency_tables(toml, ("dev-dependencies",)), sort_keys=True)
    if name == "lock:related":
        return json.dumps(lock_related(pkg), sort_keys=True)
    if name == "tests":
        tests = sorted(p for d in {pkg.dir / "tests", pkg.root / "tests"} if d.is_dir()
                       for p in kept_files(pkg, d) if not NOT_TESTS.search(p.name)
                       and "__pycache__" not in p.parts)
        return files_text(pkg, tests)
    if name == "testdata":
        data = sorted(p for d in {pkg.dir / "testdata", pkg.root / "testdata"} if d.is_dir()
                      for p in kept_files(pkg, d))
        return files_text(pkg, data)
    if name == "fuzz":
        fuzz = sorted(p for d in ("fuzz_targets", "src") for p in (pkg.root / "fuzz" / d).rglob("*.rs"))
        return files_text(pkg, fuzz)
    raise ValueError(f"unknown scope part {name}")


def each(pkg, name: str) -> dict[str, str]:
    """A per-file part: each file's path and hash."""
    if name == "each:sources":
        paths = pkg.sources()
    elif name == "each:features":
        found = {p for d in {pkg.dir / "tests" / "features", pkg.root / "tests" / "features"} if d.is_dir()
                 for p in d.glob("*.feature")}
        paths = sorted(found)
    elif name == "each:docs":
        paths = [p for p in (pkg.readme(), pkg.dir / "SECURITY.md", pkg.root / "SECURITY.md")
                 if p is not None and p.is_file()]
        paths = sorted(set(paths))
    else:
        raise ValueError(f"unknown scope part {name}")
    return {pkg.rel(p): sha(blank_versions(read(p), pkg.name)) for p in paths}


class Scopes:
    """The tree's hashes, each part computed once."""

    def __init__(self, pkg):
        self.pkg = pkg
        self._parts: dict[str, str] = {}
        self._each: dict[str, dict[str, str]] = {}

    def part(self, name: str) -> str:
        if name not in self._parts:
            self._parts[name] = sha(part(self.pkg, name))
        return self._parts[name]

    def each(self, name: str) -> dict[str, str]:
        if name not in self._each:
            self._each[name] = each(self.pkg, name)
        return self._each[name]

    def shared(self, rule: dict) -> dict[str, str]:
        return {p: self.part(p) for p in rule["scope"] if not p.startswith("each:")}

    def files(self, rule: dict) -> dict[str, str]:
        out: dict[str, str] = {}
        for p in rule["scope"]:
            if p.startswith("each:"):
                out.update(self.each(p))
        return out


def per_file(rule: dict) -> bool:
    return any(p.startswith("each:") for p in rule["scope"])


# --- the block ---------------------------------------------------------------------


def render(pkg, rules: list[dict], statuses: dict[str, dict], scopes: Scopes) -> str:
    """The fenced block at the end of a report. `statuses` gives, for each
    judged rule a person must judge or that carried, its status ("judged"
    or "carried") and, when carried, the release that judged it."""
    data = {"version": 1, "package": pkg.name, "commit": pkg.commit, "rules": {}, "files": {}}
    for r in rules:
        state = statuses.get(r["id"])
        if state is None:
            continue
        entry = {"status": state["status"], "text": r["text_sha256"], "parts": scopes.shared(r)}
        if state.get("judged_in"):
            entry["judged_in"] = state["judged_in"]
        data["rules"][r["id"]] = entry
        for p in r["scope"]:
            if p.startswith("each:"):
                data["files"][p] = scopes.each(p)
    body = json.dumps(data, indent=1, sort_keys=True)
    return (f"## Scopes\n\nWhat each judged rule's verdict depends on, hashed by `pubrules audit-prepare` "
            f"at the commit audited: the next release carries each verdict whose rule and scope are "
            f"unchanged, and `pubrules audit --check` refuses this report if any changes before the "
            f"release. Do not edit it.\n\n```{BLOCK}\n{body}\n```\n")


def parse(text: str) -> dict | None:
    m = BLOCK_RE.search(text)
    if not m:
        return None
    try:
        data = json.loads(m.group(1))
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, dict) and data.get("version") == 1 else None


# --- carrying ----------------------------------------------------------------------


def previous(pkg) -> tuple[str, str] | None:
    """(version, text) of the report at the package's last release tag."""
    if not pkg.last_tag:
        return None
    version = pkg.last_tag.removeprefix(pkg.tag_prefix)
    shown = git(pkg.root, "show", f"{pkg.last_tag}:audit/{pkg.name}-{version}.md")
    if shown.returncode:
        return None
    return version, shown.stdout


def accepted(text: str) -> str | None:
    """Why a report cannot be carried from, or None when it was accepted:
    no rule left marked, nothing blocking, and a scopes block."""
    from .audit_report import PENDING, header
    fields = header(text) or {}
    if PENDING.search(text):
        return "it still marks rules for review"
    if fields.get("blocking", "").strip() != "0":
        return "it lists findings that block a release"
    data = parse(text)
    if data is None:
        return "it has no scopes block (written before pubrules recorded scopes)"
    return None


# What `pubrules audit-prepare` writes under a carried verdict, in every version so far.
UNCHANGED = re.compile(r"^Neither the rule's words nor what it depends on \(.*?\) changed since [^\n]*(?:\n|\Z)",
                       re.S | re.M)
SENTENCE = re.compile(r".*?[.](?=\s|\Z)", re.S)


def said_by_person(verdict_text: str) -> str:
    """A verdict without the lines earlier releases' prepare added to it."""
    return UNCHANGED.sub("", verdict_text).strip()


def kept(verdict_text: str) -> str:
    """What a carried verdict keeps: its first sentence, "Verdict: met, with
    finding 12.". The rest told what had changed in the release it was judged
    for, and would read as if it were about this one; that release's report has it."""
    said = said_by_person(verdict_text)
    first = said.split("\n\n", 1)[0]
    m = SENTENCE.match(first)
    return " ".join((m.group(0) if m else first).split())


def verdict(text: str, key: str) -> str:
    """A judged rule's verdict in a report, without its heading: the body of
    its `<!-- rule KEY ... -->` block, or "" when the report has none."""
    for m in RULE_BLOCK.finditer(text):
        if m.group(1) == key:
            body = m.group(3).strip().split("\n", 1)
            return body[1].strip() if len(body) > 1 and body[0].startswith("###") else m.group(3).strip()
    return ""


FINDING = re.compile(r"^(\d+)\. \*\*(.+?)\*\*(?: \(`([^`]*)`\))?\.? ?(.*)$")
SEVERITY_TITLES = {"Blocks a release": "blocks", "Falls short of the standard": "short",
                   "Worth considering": "consider"}


def findings(text: str) -> list[tuple[str, str, str, str]]:
    """The findings a report lists: (severity, label, where, text), each
    item with its continuation lines."""
    out, severity, item = [], None, None
    for line in text.splitlines():
        if line.startswith("## "):
            if item:
                out.append(item)
                item = None
            severity = SEVERITY_TITLES.get(line[3:].strip())
            continue
        if severity is None:
            continue
        m = FINDING.match(line)
        if m:
            if item:
                out.append(item)
            item = [severity, m.group(2), m.group(3) or "", m.group(4)]
        elif item and line.startswith(" ") and line.strip():
            item[3] += " " + line.strip()
        elif item and not line.strip():
            pass
    if item:
        out.append(item)
    return [tuple(i) for i in out]


def names_rule(label: str, body: str, key: str) -> bool:
    """Whether a finding belongs to a judged rule: its label starts `§KEY `,
    or it says "(section KEY" or "section KEY;"."""
    k = re.escape(key)
    return bool(re.match(rf"§{k}[ ,]", label) or re.search(rf"\(section {k}[;),]|section {k};", body))


def carry(pkg, rules: list[dict], pending: set[str], scopes: Scopes) -> dict:
    """What carries from the last release's accepted report.

    Returns {"from": version, "why_not": reason or None, "rules": {key:
    {"verdict", "judged_in"}}, "partial": {key: (changed files, verdict,
    judged_in)}, "findings": [...]}, for the rules in `pending`, the ones
    the machine left for a person."""
    out = {"from": "", "why_not": None, "rules": {}, "partial": {}, "findings": []}
    prev = previous(pkg)
    if prev is None:
        out["why_not"] = (f"{pkg.last_tag} has no audit/{pkg.name}-*.md" if pkg.last_tag
                          else "there is no earlier release")
        return out
    version, text = prev
    out["from"] = version
    reason = accepted(text)
    if reason:
        out["why_not"] = f"audit/{pkg.name}-{version}.md at {pkg.last_tag}: {reason}"
        return out
    data = parse(text)
    if data.get("package") != pkg.name:
        out["why_not"] = f"audit/{pkg.name}-{version}.md at {pkg.last_tag} is a report on {data.get('package')}"
        return out
    for r in rules:
        key = r["id"]
        was = data["rules"].get(key)
        if key not in pending or not was or was.get("status") not in ("judged", "carried"):
            continue
        if was.get("text") != r["text_sha256"] or was.get("parts") != scopes.shared(r):
            continue
        judged_in = was.get("judged_in") or version
        said = verdict(text, key)
        if per_file(r):
            changed = []
            for p in r["scope"]:
                if not p.startswith("each:"):
                    continue
                before = (data.get("files") or {}).get(p)
                if before is None:
                    changed = None
                    break
                changed += [f for f, h in scopes.each(p).items() if before.get(f) != h]
            if changed is None:
                continue
            if changed:
                out["partial"][key] = (sorted(changed), said_by_person(said), judged_in)
                continue
        out["rules"][key] = {"verdict": kept(said), "judged_in": judged_in}
        for f in findings(text):
            if names_rule(f[1], f[3], key):
                out["findings"].append(f)
    return out


# --- staleness ---------------------------------------------------------------------


def stale(pkg, text: str) -> list[str]:
    """Each judged rule whose scope changed since the report was made, with
    the part or file that changed."""
    from . import standard
    data = parse(text)
    if data is None:
        return []
    rules = {r["id"]: r for r in standard.load()["judged"]}
    scopes = Scopes(pkg)
    out = []
    for key, was in sorted(data.get("rules", {}).items(), key=lambda kv: [int(n) for n in kv[0].split(".")]):
        rule = rules.get(key)
        if rule is None or was.get("status") not in ("judged", "carried"):
            continue
        now = scopes.shared(rule)
        for name, h in sorted(now.items()):
            if (was.get("parts") or {}).get(name) != h:
                out.append(f"§{key} {rule['title']}: {name} changed")
        for p in rule["scope"]:
            if not p.startswith("each:"):
                continue
            before = (data.get("files") or {}).get(p, {})
            after = scopes.each(p)
            for f in sorted(set(before) | set(after)):
                if before.get(f) != after.get(f):
                    what = "added" if f not in before else "removed" if f not in after else "changed"
                    out.append(f"§{key} {rule['title']}: {f} {what}")
    return out


def rescope(text: str, block: str, commit: str) -> str:
    """A report with its scopes block, and the header's commit, made anew."""
    start = text.find("## Scopes\n")
    body = text[:start].rstrip("\n") + "\n\n" if start >= 0 else text.rstrip("\n") + "\n\n"
    body = re.sub(r"^commit: .*$", f"commit: {commit}", body, count=1, flags=re.M)
    return body + block
