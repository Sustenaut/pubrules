"""What `pubrules audit prepare` reads of a package's interface and its
untrusted input, against the package's last release.

- **The usage text (§9.1, §9.3, §9.5).** A command-line tool's usage is the
  string constant named USAGE or HELP in its sources, read from source with
  no build. Its commands (each line of the text that starts, indented, with a
  word) and its flags (each `--word` or `-x`) are compared with the same
  text at the last release tag: what was added, and what was removed. Each
  command and flag is looked for in the README. A command or flag removed
  with no `removed` or `changed` row among the unreleased changes is a
  release that breaks its users unannounced.
- **Entry points for untrusted input (§4.1).** Each function, `pub` or
  `pub(crate)`, whose name says it parses, reads, decodes or verifies and
  which takes `&str`, `&[u8]` or a reader, with whether a fuzz target reaches
  it: the functions the targets in `fuzz/fuzz_targets/` call, and those they
  call in turn, each call matched by its module path or its file. One no target reaches that the last release had too is a finding;
  one that is new since is left for a person to judge.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

USAGE_CONST = re.compile(r"^\s*(?:pub(?:\([\w:]+\))?\s+)?(?:const|static)\s+\w*(?:USAGE|HELP)\w*\s*:\s*&(?:'static\s+)?str\s*=")
FLAG = re.compile(r"(?<![\w-])(--[a-z][\w-]*|-[a-zA-Z])(?![\w-])")
# A command's line: indented, a lower-case word, then the line's end, two
# spaces before its description, or its arguments (`FILE`, `<name>`,
# `[--flag]`, `--flag`, `...`). A description wrapped onto a line of its own
# ("  of the world") is none.
COMMAND = re.compile(r"^ {1,4}([a-z][\w-]*)(?=$| {2}| +(?:[A-Z<\[-]|\.\.\.))")
FN = re.compile(r"^\s*(pub(?:\([\w:]+\))?\s+)?(?:const\s+|async\s+|unsafe\s+|extern\s+\"\w+\"\s+)*fn\s+(\w+)")
PARSE_LIKE = re.compile(r"^(parse|from_bytes|from_slice|from_str|from_reader|from_json|decode|verify|read|load|"
                        r"deserialize)", re.I)
INPUT = re.compile(r"&\s*(?:'\w+\s+)?(?:mut\s+)?(?:str\b|\[u8\])|\bimpl\s+(?:std::io::)?(?:Buf)?Read\b|"
                   r"\b\w+\s*:\s*(?:std::io::)?(?:Buf)?Read\b|dyn\s+(?:std::io::)?(?:Buf)?Read\b|:\s*R\b")
BREAKING = {"removed", "changed"}


# --- the usage text ------------------------------------------------------------------


def unescape(literal: str) -> str:
    """A Rust string literal's text: a `\\` at a line's end joins it to the
    next with that line's leading spaces dropped, as rustc does."""
    text = re.sub(r"\\\n\s*", "", literal)
    return re.sub(r"\\(.)", lambda m: {"n": "\n", "t": "\t"}.get(m.group(1), m.group(1)), text)


def usage_in(text: str) -> str:
    """The usage or help text a Rust source file holds, or ""."""
    lines = text.splitlines()
    found = []
    for i, line in enumerate(lines):
        if not USAGE_CONST.match(line):
            continue
        rest = "\n".join(lines[i:])
        body = rest.split("=", 1)[1]
        raw = re.match(r"\s*r(#*)\"(.*?)\"\1", body, re.S)
        if raw:
            found.append(raw.group(2))
            continue
        plain = re.match(r'\s*"((?:[^"\\]|\\.)*)"', body, re.S)
        if plain:
            found.append(unescape(plain.group(1)))
    return "\n".join(found)


@dataclass
class Interface:
    commands: set[str]
    flags: set[str]
    text: str


def interface(text: str) -> Interface:
    commands = {m.group(1) for line in text.splitlines() for m in [COMMAND.match(line)] if m}
    return Interface(commands, set(FLAG.findall(text)), text)


def usage_now(pkg) -> str:
    return "\n".join(t for p in pkg.sources() for t in [usage_in(p.read_text(encoding="utf-8"))] if t)


def usage_at(pkg, tag: str) -> str | None:
    """The usage text at a tag, or None when the tag has no sources there."""
    from .audit_package import run
    src = pkg.rel(pkg.sources()[0].parent) if pkg.sources() else "src"
    listed = run(["git", "ls-tree", "-r", "--name-only", tag, "--", src], pkg.root)
    if listed.returncode:
        return None
    out = []
    for name in sorted(listed.stdout.split()):
        if name.endswith(".rs"):
            shown = run(["git", "show", f"{tag}:{name}"], pkg.root)
            if shown.returncode == 0 and (t := usage_in(shown.stdout)):
                out.append(t)
    return "\n".join(out)


def unreleased_categories(pkg) -> set[str]:
    """The categories of the package's unreleased change rows (pubrel add)."""
    corpus = pkg.release.get("corpus", "corpus")
    package = pkg.release.get("package", "")
    folder = pkg.root / corpus / "publets" / package / "unreleased"
    out = set()
    for f in sorted(folder.glob("*.json")) if package and folder.is_dir() else []:
        try:
            out.add(json.loads(f.read_text(encoding="utf-8")).get("category", ""))
        except (json.JSONDecodeError, AttributeError):
            continue
    return out


def ticks(names) -> str:
    return ", ".join(f"`{n}`" for n in sorted(names)) or "none"


def check_usage(pkg, audit) -> None:
    """§9.1, §9.3 and §9.5: the usage text against the last release, and
    against the README."""
    now = usage_now(pkg)
    if not now:
        audit.evidence("9.5", "no USAGE or HELP string constant in the sources, so the usage text "
                              "was not compared with the last release: read `--help`")
        return
    cur = interface(now)
    readme = pkg.readme()
    text = readme.read_text(encoding="utf-8") if readme else ""
    name = pkg.bins[0]["name"] if pkg.bins else pkg.name
    missing = sorted(c for c in cur.commands
                     if not re.search(rf"`{re.escape(c)}\b|\b{re.escape(name)} {re.escape(c)}\b", text))
    missing += sorted(f for f in cur.flags if f not in text)
    audit.evidence("9.1", f"the usage text names {len(cur.commands)} command(s) and {len(cur.flags)} flag(s); "
                          + (f"the README does not name {ticks(missing)}" if missing else "the README names each"))
    if missing:
        audit.find("short", "§9.1 README and `--help`", pkg.rel(readme) if readme else "",
                   f"the usage text names {ticks(missing)}, which the README does not")
    if not pkg.last_tag:
        return
    before_text = usage_at(pkg, pkg.last_tag)
    if before_text is None:
        return
    if before_text == now:
        audit.evidence("9.3", f"the usage text is the same, byte for byte, as at {pkg.last_tag}")
        audit.evidence("9.5", f"the usage text is the same as at {pkg.last_tag}")
        return
    before = interface(before_text)
    added_c, removed_c = cur.commands - before.commands, before.commands - cur.commands
    added_f, removed_f = cur.flags - before.flags, before.flags - cur.flags
    audit.evidence("9.3", f"since {pkg.last_tag}: commands added {ticks(added_c)}, removed {ticks(removed_c)}; "
                          f"flags added {ticks(added_f)}, removed {ticks(removed_f)}")
    changed = sorted(c for c in cur.commands & before.commands
                     if _lines(cur.text, c) != _lines(before.text, c))
    if changed:
        audit.evidence("9.3", f"commands whose usage lines changed: {ticks(changed)}")
    audit.evidence("9.5", f"the usage text changed since {pkg.last_tag}: read the new lines")
    gone = removed_c | removed_f
    if gone and not unreleased_categories(pkg) & BREAKING:
        audit.find("blocks", "§9.3 versioned interface", "",
                   f"{ticks(gone)} left the usage text since {pkg.last_tag}, and no unreleased change is "
                   f"`removed` or `changed`: record the removal with `pubrel add removed`, or restore it")


def _lines(text: str, command: str) -> list[str]:
    """A command's lines in the usage text: its own, and the ones indented
    under it."""
    lines = text.splitlines()
    out, inside = [], False
    for line in lines:
        m = COMMAND.match(line)
        if m:
            inside = m.group(1) == command
        elif line.strip() and not line.startswith(" "):
            inside = False
        if inside:
            out.append(line.strip())
    return out


# --- entry points for untrusted input ------------------------------------------------


@dataclass
class Function:
    name: str
    public: bool
    path: Path
    line: int
    signature: str
    body: str


def functions(path: Path, text: str) -> list[Function]:
    """Every function outside `#[cfg(test)]`, with its signature and body."""
    from .doc_coverage import strip
    lines = text.splitlines()
    out, depth, in_test = [], 0, None
    i = 0
    while i < len(lines):
        line = lines[i]
        if in_test is None and re.match(r"\s*#\[cfg\(test\)\]", line):
            in_test = depth
        m = FN.match(line)
        if m and in_test is None:
            sig, k = [], i
            while k < len(lines) and k < i + 30:
                sig.append(lines[k])
                if "{" in strip(lines[k]) or strip(lines[k]).rstrip().endswith(";"):
                    break
                k += 1
            body, level = [], 0
            for n in range(k, min(len(lines), k + 2000)):
                body.append(lines[n])
                level += strip(lines[n]).count("{") - strip(lines[n]).count("}")
                if level <= 0 and "}" in strip(lines[n]):
                    break
            out.append(Function(m.group(2), bool(m.group(1)), path, i + 1, " ".join(s.strip() for s in sig),
                                "\n".join(body)))
        code = strip(line)
        depth += code.count("{") - code.count("}")
        if in_test is not None and depth <= in_test and "}" in code:
            in_test = None
        i += 1
    return out


def entry_points(fns: list[Function]) -> list[Function]:
    return [f for f in fns if f.public and PARSE_LIKE.match(f.name)
            and INPUT.search(f.signature.split("->")[0])]


CALL = re.compile(r"(?<![\w.])(?:(\w+)\s*::\s*)?(\w+)\s*(?:::\s*<[^>]*>\s*)?\(")


def calls(code: str, here: Path | None, fns: list[Function]) -> set[int]:
    """The functions `code` calls, by index into `fns`: `module::name(`
    picks the one in that module's file, a bare `name(` the one in the same
    file (or the only one so named), `Type::name(` every one so named. A
    method call (`.name(`) is not followed: its receiver's type is unknown."""
    out = set()
    for module, name in CALL.findall(code):
        named = [i for i, f in enumerate(fns) if f.name == name]
        if not named:
            continue
        if module and module[0].islower():
            named = [i for i in named if fns[i].path.stem == module] or named
        elif not module and len(named) > 1:
            named = [i for i in named if here is not None and fns[i].path == here]
        out |= set(named)
    return out


def reached(fns: list[Function], fuzz_code: str) -> set[str]:
    """The names of the functions a fuzz target reaches: those the targets
    call, then those they call, and so on."""
    seen: set[int] = set()
    todo = list(calls(fuzz_code, None, fns))
    while todo:
        i = todo.pop()
        if i in seen:
            continue
        seen.add(i)
        body = fns[i].body.split("{", 1)[1] if "{" in fns[i].body else ""
        todo += [j for j in calls(body, fns[i].path, fns) if j not in seen]
    return {fns[i].name + "@" + str(fns[i].path) for i in seen}


def check_fuzz(pkg, audit) -> None:
    """§4.1: each parse-like entry point, and whether a fuzz target reaches it."""
    from .audit_package import run
    fns = [f for p in pkg.sources() for f in functions(p, p.read_text(encoding="utf-8"))]
    fuzz = pkg.root / "fuzz"
    fuzz_files = sorted((fuzz / "fuzz_targets").rglob("*.rs")) if fuzz.is_dir() else []
    targets = sorted(p.stem for p in (fuzz / "fuzz_targets").glob("*.rs")) if fuzz.is_dir() else []
    audit.evidence("4.1", f"fuzz targets: {', '.join(targets) or 'none'}")
    reach = reached(fns, "\n".join(p.read_text(encoding="utf-8") for p in fuzz_files))
    points = entry_points(fns)
    if not points:
        audit.evidence("4.1", "no `pub` or `pub(crate)` function whose name says it parses, reads, decodes or "
                              "verifies takes `&str`, `&[u8]` or a reader: is any other function given "
                              "outside input?")
        return
    old: set[str] | None = None
    if pkg.last_tag:
        listed = run(["git", "ls-tree", "-r", "--name-only", pkg.last_tag, "--",
                      pkg.rel(pkg.sources()[0].parent)], pkg.root)
        if listed.returncode == 0:
            old = set()
            for name in listed.stdout.split():
                if name.endswith(".rs"):
                    shown = run(["git", "show", f"{pkg.last_tag}:{name}"], pkg.root)
                    if shown.returncode == 0:
                        old |= {f.name for f in entry_points(functions(Path(name), shown.stdout))}
    new_unreached = []
    for f in points:
        where = f"{pkg.rel(f.path)}:{f.line}"
        if f"{f.name}@{f.path}" in reach:
            audit.evidence("4.1", f"`{where}`: `{f.name}` is reached by a fuzz target")
        elif old is not None and f.name in old:
            audit.find("short", "§4.1 fuzz targets", where,
                       f"`{f.name}` reads outside input and no fuzz target reaches it, as far as calls can be "
                       f"followed, as at {pkg.last_tag}")
        else:
            new_unreached.append(f)
            audit.evidence("4.1", f"`{where}`: `{f.name}` reads outside input, no fuzz target reaches it as far as "
                                  f"calls can be followed, and "
                                  f"it is new since {pkg.last_tag or 'the first release'}: does it need one?")
    if not new_unreached:
        audit.decide("4.1", "**§4, fuzzing:** every parse-like entry point is reached by a fuzz target, or "
                            "was judged at the last release.")
