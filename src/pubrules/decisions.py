"""`pubrules decisions`: keep a repository's decision log whole.

Every choice is a Y-statement, one file in <root>/y/ named
YYYY-MM-DD-slug.md, linked to one or more ADRs in <root>/adr/ and to the
plans in <root>/plans/ it came from, and naming its contexts from
<root>/contexts.md. Gherkin features and scenarios tagged @adr-NNNN encode an
ADR. TIMELINE.md lists it all and is written by `pubrules decisions timeline`.

  pubrules decisions timeline          write <root>/TIMELINE.md
  pubrules decisions check             fail on a malformed statement, a broken
                                       link or a stale TIMELINE.md
  pubrules decisions require-new BASE  fail unless the commits since BASE add a
                                       Y-statement, or only move versions and a
                                       standing statement covers that
  pubrules decisions tests NNNN        list the scenarios tagged @adr-NNNN

pubrules.json's optional `decisions` block sets `root` (docs/decisions),
`features` (tests/features), `repository` (the https URL pull request numbers
link to; else the origin remote's) and `intro` (TIMELINE.md's opening text).

A pull request that adds no statement passes `require-new` when a statement
whose `covers` lists `dependency-bumps` is in the log, and every file it
changes is one of: a lockfile; a file whose change is only the versions and
hashes of pins (in a pin file, such as a workflow, pubrules.json, a
requirements file, Cargo.toml, package.json, pyproject.toml or a Dockerfile,
quoted and tagged versions count too); or a file `pubrules sync` writes the
same, versions aside, from the base's copy. The diff is judged, not who made it.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
from dataclasses import dataclass
from pathlib import Path

from .stopped import Settings, Stopped

CONFIG = "pubrules.json"
FIELDS = ("date", "title", "context", "adr", "plan", "pr", "decided-by", "tags", "reconstructed", "covers")
REQUIRED = ("date", "title", "context", "adr", "decided-by")
LISTS = ("context", "adr", "plan", "pr", "tags", "covers")
# What a standing statement may cover: the one kind of change that needs no statement of its own.
COVERS = ("dependency-bumps",)
# An ADR in one of these states should no longer have tests that encode it.
RETIRED = ("superseded", "deprecated", "rejected")
ADR_TAG = re.compile(r"@adr-(\S+)")
KEYWORD = re.compile(r"^\s*(Feature|Rule|Scenario Outline|Scenario|Example|Scenario Template):\s*(.*)")
# The six parts of a Y-statement, in the order they must appear.
PARTS = ("In the context of", "facing", "we decided for", "and neglected", "to achieve", "accepting")
NAME = re.compile(r"^(\d{4}-\d{2}-\d{2})-[a-z0-9]+(-[a-z0-9]+)*\.md$")
INTRO = ("Every choice, newest first, as a Y-statement. Each links to the ADRs that\n"
         "expand on it and the plans it came from. See [README.md](README.md) for the format.")

# Files that only ever record resolved versions.
LOCKFILES = ("Cargo.lock", "package-lock.json", "npm-shrinkwrap.json", "pnpm-lock.yaml", "yarn.lock",
             "uv.lock", "poetry.lock", "requirements.lock", "imports.lock")
# A change row `pubrel add` writes for the release notes: one a version move adds
# says it is internal or a security fix; any other category says behaviour changed.
CHANGE_ROW = re.compile(r"^(?:.*/)?corpus/publets/[^/]+/unreleased/[^/]+\.json$")
ROW_CATEGORIES = ("internal", "security")
# Files whose lines pin versions: a change there that moves only versions and
# hashes is a bump. Anywhere else a changed number is code.
PIN_FILES = re.compile(r"""^(?:
      \.github/workflows/[^/]+\.ya?ml
    | (?:.*/)?action\.ya?ml
    | (?:.*/)?pubrules\.json
    | (?:.*/)?requirements[^/]*\.(?:txt|in)
    | (?:.*/)?Cargo\.toml
    | (?:.*/)?package\.json
    | (?:.*/)?pyproject\.toml
    | (?:.*/)?rust-toolchain\.toml
    | (?:.*/)?(?:[^/]+\.)?Dockerfile(?:\.[^/]+)?
    | (?:.*/)?supply-chain/(?:audits|config)\.toml
)$""", re.VERBOSE)
VERSION = r"v?\d+(?:\.\d+)+(?:[.-]?(?:a|b|rc|dev|post|alpha|beta)\.?\d*)*(?:\+[\w.]+)?"
# What a pin's version or hash looks like. Each match is replaced by one mark,
# so two texts that differ only there compare equal. These shapes are pins
# wherever they stand...
PINNED = [
    rf"(?<=releases/download/){VERSION}\b", rf"(?<=-){VERSION}(?=-py|-cp|\.tar|\.whl|\.zip|\.tgz)",
    rf"(?<=[=<>~!]=){VERSION}\b",                               # name==1.2.3, name>=1.2
    rf"(?<=Managed by )([a-z][a-z0-9-]* ){VERSION}\b",          # a managed file's header
]
# ...and these only in a pin file: elsewhere a hash or a tagged version (a CDN
# script's pkg@1.2.3 and its SRI integrity) is a choice made in code.
PIN_FILE_ONLY = [
    r"\b[0-9a-f]{40}\b", r"\b[0-9a-f]{64}\b",                  # a commit, a sha256
    r"\bsha(?:256|384|512)-[A-Za-z0-9+/]+=*",                   # an SRI or npm integrity hash
    rf"(?<=@){VERSION}\b", rf"(?<=# ){VERSION}\b",              # an action's tag and its comment
    rf"(?<=[\"'])[~^=<>]*\s*{VERSION}(?=[\"'])",                # "1.2.3", "^1.2", ">=6"
    r"(?<=[\"'])\d+(?=[\"'])",                                 # "1" in Cargo.toml
    rf"(?<=[<>~^])\s*{VERSION}\b",
    rf"(?<=:){VERSION}\b",                                      # image:1.2.3
    rf"(?<=_VERSION=){VERSION}\b",                              # ARG KEYCLOAK_VERSION=26.8.0
]
ANYWHERE = re.compile("|".join(PINNED))
IN_PIN_FILE = re.compile("|".join(PINNED + PIN_FILE_ONLY))


@dataclass(frozen=True)
class Log:
    root: Path
    features: Path
    repository: str
    intro: str


def settings(repo: Path) -> Log:
    path = repo / CONFIG
    block = {}
    if path.is_file():
        block = json.loads(path.read_text(encoding="utf-8")).get("decisions") or {}
    if not isinstance(block, dict):
        raise Settings(f"pubrules: {CONFIG}'s decisions block must be an object")
    unknown = sorted(set(block) - {"root", "features", "repository", "intro", "comment"})
    if unknown:
        raise Settings(f"pubrules: {CONFIG}'s decisions block has no {', '.join(unknown)} "
                       "(root, features, repository, intro)")
    return Log(repo / block.get("root", "docs/decisions"), repo / block.get("features", "tests/features"),
               block.get("repository") or origin(repo), block.get("intro", INTRO))


def origin(repo: Path) -> str:
    """The https URL of the origin remote, for pull request links, or ""."""
    done = _git(repo, "remote", "get-url", "origin")
    url = done.text().strip() if done.ok else ""
    url = re.sub(r"^git@([^:]+):", r"https://\1/", url)
    url = re.sub(r"\.git$", "", url)
    return url if url.startswith("https://") else ""


def front_matter(path: Path) -> tuple[dict, str]:
    """The fields between the --- lines, and the text after them."""
    text = path.read_text(encoding="utf-8")
    if not text.startswith("---\n") or "\n---\n" not in text[3:]:
        raise ValueError("starts without front matter between --- lines")
    head, body = text[4:].split("\n---\n", 1)
    fields: dict = {}
    for number, line in enumerate(head.splitlines(), 2):
        key, sep, value = line.partition(":")
        if not sep:
            raise ValueError(f"line {number}: expected `key: value`")
        key, value = key.strip(), value.strip()
        if value.startswith("[") and value.endswith("]"):
            fields[key] = [v.strip() for v in value[1:-1].split(",") if v.strip()]
        else:
            fields[key] = value
    return fields, " ".join(body.split())


def contexts(log: Log) -> dict[str, str]:
    """The contexts contexts.md lists, as `- `name`: what it covers` lines."""
    path = log.root / "contexts.md"
    if not path.exists():
        return {}
    return dict(re.findall(r"^- `([a-z0-9-]+)`: (.+)$", path.read_text(encoding="utf-8"), re.MULTILINE))


def adr_status(path: Path) -> str:
    try:
        return front_matter(path)[0].get("status", "")
    except ValueError:
        return ""


def scenarios(log: Log):
    """(feature file, scenario name, ADR numbers its tags or its feature's name), in file order."""
    for path in sorted(log.features.glob("**/*.feature")):
        pending: set[str] = set()
        feature_tags: set[str] = set()
        rule_tags: set[str] = set()
        for line in path.read_text(encoding="utf-8").splitlines():
            stripped = line.strip()
            if stripped.startswith("@"):
                pending |= set(ADR_TAG.findall(stripped))
                continue
            keyword = KEYWORD.match(line)
            if not keyword:
                continue
            kind, name = keyword.groups()
            if kind == "Feature":
                feature_tags = pending
            elif kind == "Rule":
                rule_tags = pending
            else:
                yield path, name, sorted(feature_tags | rule_tags | pending)
            pending = set()


def tagged(log: Log, number: str) -> list[tuple[Path, str]]:
    return [(path, name) for path, name, adrs in scenarios(log) if number in adrs]


def test_problems(log: Log) -> list[str]:
    """Tags that name no ADR, or an ADR that no longer holds."""
    found = []
    for path, name, adrs in scenarios(log):
        for number in adrs:
            adr = find(log, "adr", number) if re.fullmatch(r"\d{4}", number) else None
            if not adr:
                found.append(f"{path}: “{name}” is tagged @adr-{number}, which is not in {log.root / 'adr'}")
            elif adr_status(adr).startswith(RETIRED):
                found.append(f"{path}: “{name}” is tagged @adr-{number}, which is {adr_status(adr)}: "
                             "change the test, or tag it with the ADR that replaced it")
    return found


def heading(path: Path) -> str:
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("# "):
            return line[2:].strip()
    return path.stem


def find(log: Log, folder: str, key: str) -> Path | None:
    """The file in folder that key names: an ADR number or a plan's stem."""
    pattern = f"{key}-*.md" if folder == "adr" else f"{key}.md"
    found = sorted((log.root / folder).glob(pattern))
    return found[0] if len(found) == 1 else None


def problems(log: Log, path: Path, fields: dict, body: str) -> list[str]:
    """What is wrong with one Y-statement."""
    found = []
    named = NAME.match(path.name)
    if not named:
        found.append("name it YYYY-MM-DD-slug.md, in lower case")
    found += [f"`{key}` is missing" for key in REQUIRED if not fields.get(key)]
    found += [f"`{key}` is not a field ({', '.join(FIELDS)})" for key in fields if key not in FIELDS]
    if named and fields.get("date") and fields["date"] != named.group(1):
        found.append(f"`date` {fields['date']} differs from the file name's")
    found += [f"`{key}` must be a list: [a, b]" for key in LISTS if key in fields and not isinstance(fields[key], list)]
    found += [f"`covers` names {c}, which is not one of {', '.join(COVERS)}"
              for c in fields.get("covers") or [] if isinstance(fields.get("covers"), list) and c not in COVERS]
    known = contexts(log)
    found += [f"context {name} is not in {log.root / 'contexts.md'} ({', '.join(known) or 'none listed'})"
              for name in fields.get("context") or [] if name not in known]
    found += [f"ADR {adr} is not in {log.root / 'adr'}" for adr in fields.get("adr") or []
              if not re.fullmatch(r"\d{4}", adr) or not find(log, "adr", adr)]
    found += [f"plan {plan} is not in {log.root / 'plans'}" for plan in fields.get("plan") or []
              if not find(log, "plans", plan)]
    found += [f"PR {pr} is not a number" for pr in fields.get("pr") or [] if not pr.isdigit()]
    at = 0
    for part in PARTS:
        at = body.find(part, at)
        if at < 0:
            found.append(f"the statement lacks “{part} …” (after the parts before it)")
            break
        at += len(part)
    return found


def statements(log: Log):
    """Every Y-statement, with its problems."""
    for path in sorted((log.root / "y").glob("*")):
        try:
            fields, body = front_matter(path)
        except (ValueError, UnicodeDecodeError) as error:
            yield path, {}, "", [str(error)]
            continue
        yield path, fields, body, problems(log, path, fields, body)


def _order(row) -> tuple[int, str]:
    path, fields, _ = row
    prs = [int(n) for n in fields.get("pr", [])]
    return (max(prs) if prs else 10**9, path.name)


def timeline(log: Log) -> str:
    """TIMELINE.md's text: the statements by date, then by context and by ADR."""
    rows = [(p, f, b) for p, f, b, bad in statements(log) if not bad]
    lines = ["# Decision timeline", "",
             "<!-- Written by `pubrules decisions timeline` from y/. Don't edit by hand. -->", "",
             log.intro.rstrip("\n"), ""]
    for date in sorted({f["date"] for _, f, _ in rows}, reverse=True):
        lines += [f"## {date}", ""]
        # Within a day, latest pull request first; a statement without one is newest.
        for path, fields, body in sorted((r for r in rows if r[1]["date"] == date), key=_order, reverse=True):
            links = [f"[ADR {a}](adr/{find(log, 'adr', a).name})" for a in fields["adr"]]
            links += [f"[plan: {heading(find(log, 'plans', p))}](plans/{p}.md)" for p in fields.get("plan", [])]
            links += [f"[#{n}]({log.repository}/pull/{n})" if log.repository else f"#{n}"
                      for n in fields.get("pr", [])]
            notes = [f"decided by {fields['decided-by']}"]
            notes += [f"[{c}](#context-{c})" for c in fields["context"]]
            notes += [f"`{t}`" for t in fields.get("tags", [])]
            notes += [f"covers {c}" for c in fields.get("covers", [])]
            if fields.get("reconstructed") == "true":
                notes.append("*reconstructed*")
            lines += [f"### [{fields['title']}](y/{path.name})", "", body, "",
                      f"{' · '.join(links)} — {', '.join(notes)}", ""]
    oldest = sorted(rows, key=lambda r: (r[1]["date"], r[0].name))
    lines += ["## By context", ""]
    for name, covers in contexts(log).items():
        lines += [f'<a id="context-{name}"></a>', f"### {name}", "", f"{covers[:1].upper()}{covers[1:]}.", ""]
        lines += [f"- {f['date']} [{f['title']}](y/{p.name})" for p, f, _ in oldest if name in f["context"]]
        lines.append("")
    lines += ["## By ADR", ""]
    tests = list(scenarios(log))
    for adr in sorted((log.root / "adr").glob("[0-9][0-9][0-9][0-9]-*.md")):
        number = adr.name[:4]
        lines.append(f"- [ADR {number}: {heading(adr)}](adr/{adr.name})")
        lines += [f"  - {f['date']} [{f['title']}](y/{p.name})" for p, f, _ in oldest if number in f["adr"]]
        files: dict[Path, int] = {}
        for path, _, adrs in tests:
            if number in adrs:
                files[path] = files.get(path, 0) + 1
        if files:
            encoded = ", ".join(f"[{p.name}]({os.path.relpath(p, log.root)}) ({n} scenario{'s' * (n > 1)})"
                                for p, n in files.items())
            lines.append(f"  - *Tested by* {encoded}")
    return "\n".join(lines) + "\n"


def check(log: Log) -> int:
    failed = 0
    for path, _, _, bad in statements(log):
        for problem in bad:
            print(f"{path}: {problem}", file=sys.stderr)
            failed += 1
    for problem in test_problems(log):
        print(problem, file=sys.stderr)
        failed += 1
    target = log.root / "TIMELINE.md"
    if failed == 0 and (not target.exists() or target.read_text(encoding="utf-8") != timeline(log)):
        print(f"{target} is out of date: run `pubrules decisions timeline`", file=sys.stderr)
        failed += 1
    if failed:
        print(f"decisions: {failed} problem(s); see {log.root / 'README.md'}", file=sys.stderr)
        return 1
    print(f"decisions: {sum(1 for _ in statements(log))} statements, all valid; TIMELINE.md is current")
    return 0


@dataclass(frozen=True)
class _Ran:
    ok: bool
    out: str
    err: str

    def text(self) -> str:
        return self.out

    def error_text(self) -> str:
        return self.err


def _git(repo: Path, *args: str) -> _Ran:
    """git, run in `repo`. Outside Caller.run for now, as pubrules' other git calls
    are (integrations.json's outside_caller): declaring local.tools would replay every
    program the suite runs, which the cassettes don't hold yet."""
    try:
        done = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True,
                              errors="replace", check=False)
    except OSError as e:
        return _Ran(False, "", str(e))
    return _Ran(done.returncode == 0, done.stdout, done.stderr)


def git(repo: Path, *args: str) -> str:
    done = _git(repo, *args)
    if not done.ok:
        raise Stopped(f"pubrules: git {' '.join(args)} failed: {done.error_text().strip()}")
    return done.text()


def standing(log: Log, kind: str = "dependency-bumps") -> Path | None:
    """A valid statement whose `covers` names `kind`."""
    for path, fields, _, bad in statements(log):
        if not bad and kind in (fields.get("covers") or []):
            return path
    return None


def masked(text: str, path: str) -> str:
    """`text` with each version and hash of a pin replaced by one mark."""
    return (IN_PIN_FILE if PIN_FILES.match(path) else ANYWHERE).sub("\0", text)


def at(repo: Path, rev: str, path: str) -> str | None:
    """A file's text at `rev`, or None where it is not there."""
    done = _git(repo, "show", f"{rev}:{path}")
    return done.text() if done.ok else None


def changed_files(repo: Path, base: str) -> list[str]:
    out = git(repo, "diff", "--name-only", "--no-renames", f"{base}...HEAD")
    return [line for line in out.splitlines() if line]


def bump_row(text: str) -> bool:
    """A change row whose category a version move may give: internal or security."""
    try:
        row = json.loads(text)
    except ValueError:
        return False
    return (isinstance(row, dict) and set(row) <= {"category", "change"}
            and row.get("category") in ROW_CATEGORIES and isinstance(row.get("change"), str))


# What `pubrules floors apply` writes (floors.py): the floors, copied in, and the
# constraints the Python lock resolves within.
FLOOR_FILES = ("floors.json", "tests/constraints.txt")


def floor_packages(*texts: str | None) -> set[str]:
    """The npm packages the floors.json texts name (before and after): only an
    override keyed by one of them is the floors'; a person's stays theirs."""
    from .floors import problems, upgraded

    out: set[str] = set()
    for text in texts:
        try:
            block = upgraded(json.loads(text)) if text is not None else None
        except ValueError:
            continue
        if block is not None and not problems(block):
            out |= {f["package"] for f in block["floors"] if f["ecosystem"] == "npm"}
    return out


def floor_overrides_only(old: str, new: str, path: str, packages: set[str]) -> bool:
    """A package.json whose only change is overrides pubrules' floors write for
    `packages`."""
    from .floors import ours

    if path.rsplit("/", 1)[-1] != "package.json":
        return False
    try:
        before, after = json.loads(old), json.loads(new)
    except ValueError:
        return False
    if not isinstance(before, dict) or not isinstance(after, dict):
        return False
    a, b = before.pop("overrides", {}), after.pop("overrides", {})
    if before != after or not isinstance(a, dict) or not isinstance(b, dict):
        return False
    changed = {k for k in set(a) | set(b) if a.get(k) != b.get(k)}
    return bool(changed) and all(ours(k, packages) for k in changed)


def classify(repo: Path, base: str, paths: list[str]) -> tuple[dict[str, str], list[str]]:
    """Why each file is only a version move, and the files that are not, yet."""
    why: dict[str, str] = {}
    rest = []
    merge_base = git(repo, "merge-base", base, "HEAD").strip()
    floored = floor_packages(at(repo, merge_base, "floors.json"), at(repo, "HEAD", "floors.json"))
    for path in paths:
        name = path.rsplit("/", 1)[-1]
        if name in LOCKFILES:
            why[path] = "lockfile"
            continue
        old, new = at(repo, merge_base, path), at(repo, "HEAD", path)
        if old is None and new is not None and CHANGE_ROW.match(path) and bump_row(new):
            why[path] = "a change row for the release notes"
            continue
        if path in FLOOR_FILES:
            why[path] = "advisory floors"
            continue
        if old is not None and new is not None and floor_overrides_only(old, new, path, floored):
            why[path] = "only the advisory floors' npm overrides change"
            continue
        if old is not None and new is not None and masked(old, path) == masked(new, path):
            why[path] = "only versions and hashes change"
            continue
        rest.append(path)
    return why, rest


def supply_chain_reports(tree: Path, paths: list[str]) -> dict[str, str]:
    """Each SUPPLY-CHAIN.md in `paths` as `pubrules supply-chain` writes it in `tree`
    from supply-chain/ and Cargo.lock there, by the crate whose manifest is beside it;
    none where that crate or the command fails."""
    crates = {}
    for path in paths:
        manifest = tree / path.rsplit("/", 1)[0] / "Cargo.toml" if "/" in path else tree / "Cargo.toml"
        try:
            name = tomllib.loads(manifest.read_text(encoding="utf-8"))["package"]["name"]
        except (OSError, ValueError, KeyError, TypeError):
            continue
        crates[name] = path
    if not crates:
        return {}
    done = subprocess.run([sys.executable, "-m", "pubrules.cli", "supply-chain", *crates], cwd=tree,
                          capture_output=True, text=True, check=False)
    if done.returncode != 0:
        print(f"decisions: `pubrules supply-chain` could not run, so it can't say what it writes:\n"
              f"{done.stderr.strip()}", file=sys.stderr)
        return {}
    return {path: (tree / path).read_text(encoding="utf-8") for path in crates.values()}


def derived(repo: Path, base: str, paths: list[str]) -> tuple[dict[str, str], list[str]]:
    """Of `paths`, the ones pubrules writes as they are at HEAD, run in a copy of
    HEAD where each holds its base's text; and the rest. `pubrules sync` writes
    the managed files (a pin file compared with its versions and hashes masked,
    since sync keeps the base's), and `pubrules supply-chain` each SUPPLY-CHAIN.md."""
    reported = [p for p in paths if p.rsplit("/", 1)[-1] == "SUPPLY-CHAIN.md"]
    synced = (repo / CONFIG).is_file()
    if not paths or not (synced or reported):
        return {}, paths
    merge_base = git(repo, "merge-base", base, "HEAD").strip()
    scratch = Path(tempfile.mkdtemp(prefix="pubrules-decisions-"))
    tree = scratch / "tree"
    try:
        git(repo, "worktree", "add", "--detach", "--quiet", str(tree), "HEAD")
        for path in paths:
            old = at(repo, merge_base, path)
            target = tree / path
            if old is None:
                target.unlink(missing_ok=True)
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(old, encoding="utf-8")
        reports = supply_chain_reports(tree, reported)
        if synced:
            done = subprocess.run([sys.executable, "-m", "pubrules.cli", "sync"], cwd=tree, capture_output=True,
                                  text=True, check=False)
            if done.returncode != 0:
                print(f"decisions: `pubrules sync` could not run on the base's copies, so it can't say what it "
                      f"writes:\n{done.stderr.strip()}", file=sys.stderr)
                synced = False
        why, rest = {}, []
        for path in paths:
            wanted = at(repo, "HEAD", path)
            if path in reports:
                if reports[path] == wanted:
                    why[path] = "written by `pubrules supply-chain`"
                else:
                    rest.append(path)
                continue
            made = (tree / path).read_text(encoding="utf-8") if (tree / path).is_file() else None
            # What sync writes is machine-made: compared with every pin's versions and hashes
            # masked, since the base's copies hold the base's pins.
            same = synced and (made == wanted or (made is not None and wanted is not None and
                                                  IN_PIN_FILE.sub("\0", made) == IN_PIN_FILE.sub("\0", wanted)))
            if same:
                why[path] = "written by `pubrules sync`"
            else:
                rest.append(path)
        return why, rest
    finally:
        _git(repo, "worktree", "remove", "--force", str(tree))
        shutil.rmtree(scratch, ignore_errors=True)


def require_new(log: Log, repo: Path, base: str) -> int:
    rel = log.root.relative_to(repo).as_posix()
    added = [line for line in git(repo, "diff", "--name-only", "--diff-filter=A", f"{base}...HEAD", "--",
                                  f"{rel}/y").splitlines() if line]
    if added:
        print("decisions: new statements: " + ", ".join(added))
        for path in added:
            try:
                fields, _ = front_matter(repo / path)
            except (ValueError, OSError):
                continue
            for number in fields.get("adr") or []:
                found = tagged(log, number)
                print(f"\nADR {number}: {len(found)} scenario(s) encode it; check they still hold:")
                for feature, name in found:
                    print(f"  {feature}: {name}")
        return 0
    cover = standing(log)
    paths = changed_files(repo, base)
    if cover is None or not paths:
        print(f"decisions: this pull request adds no Y-statement. Add one to {log.root / 'y'}/ saying what you "
              f"chose and why (see {log.root / 'README.md'}), then run `pubrules decisions timeline`."
              + ("" if cover else " A change that only moves versions needs none once a statement whose "
                 "`covers` lists dependency-bumps is in the log."), file=sys.stderr)
        return 1
    why, rest = classify(repo, base, paths)
    more, rest = derived(repo, base, rest)
    why.update(more)
    if rest:
        print("decisions: this pull request adds no Y-statement, and these files change more than versions, "
              f"so {cover.relative_to(repo)} does not cover it:", file=sys.stderr)
        for path in rest:
            print(f"  {path}", file=sys.stderr)
        print(f"Add a statement to {log.root / 'y'}/ for that change (see {log.root / 'README.md'}).",
              file=sys.stderr)
        return 1
    print(f"decisions: no new Y-statement needed: every change moves versions, which "
          f"{cover.relative_to(repo)} covers.")
    for path in paths:
        print(f"  {path}: {why[path]}")
    return 0


def write_timeline(repo: Path, look: bool) -> int:
    """Write TIMELINE.md, or with `look` say whether it would change."""
    log = settings(repo)
    bad = [f"{p}: {m}" for p, _, _, ms in statements(log) for m in ms]
    if bad:
        print("\n".join(bad), file=sys.stderr)
        return 1
    target, text = log.root / "TIMELINE.md", timeline(log)
    if look:
        if target.is_file() and target.read_text(encoding="utf-8") == text:
            return 0
        print(f"{target} is out of date: run `pubrules decisions timeline`", file=sys.stderr)
        return 1
    target.write_text(text, encoding="utf-8")
    return 0


def list_tests(repo: Path, adr: str) -> int:
    """Print each scenario tagged with this ADR."""
    for path, name in tagged(settings(repo), adr):
        print(f"{path}: {name}")
    return 0
