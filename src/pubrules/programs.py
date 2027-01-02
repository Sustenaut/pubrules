"""What a package's programs say of themselves, for its README and for the next release.

Every pub* program answers `--describe` with its commands, options and variables (pubcli's
RULES.md, CLI-02). For a README with the section `commands`, that answer goes two steps:

- `interface.json` beside the README: each program, and each of its commands, a line each, so
  that two branches merge. It has no version. A release's tag holds it, so what a later version
  took away can be seen without building the old one. The programs have to be installed to
  answer, so `pubrules derived` makes it, where the tests run.
- the section itself, made from that file. So `pubrules sync` makes it as every other, with
  nothing installed, and a pubrules that words it differently updates it wherever sync runs.

interface.json has only the fields named here, and not what every program built with pubcli
shares (the options every command takes, its variables and the exit codes): pubcli's rules say
it. So a new pubcli changes no repository's file. To hold more, `SCHEMA` has to change, and a
file of the older one still has to be read and compared as it is until someone makes it again.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
from pathlib import Path
from typing import Any

from .page_facts import Unsaid, listed
from .readmes import Package

SECTION = "commands"
INTERFACE = "interface.json"
SCHEMA = "pubrules.interface/1"
ANSWER = "pubcli.describe/1"
SECONDS = 60
RULES = "https://github.com/Sustenaut/pubcli/blob/main/RULES.md"
# What pubcli gives every program: the options by their flags, and the variables.
SHARED_OPTIONS = {("-h", "--help"), ("-q", "--quiet"), ("-v", "--verbose"), ("-d", "--debug"), ("--no-input",),
                  ("--no-color",), ("-V", "--version"), ("--describe",)}
SHARED_VARIABLES = {"PUB_VERBOSITY", "NO_COLOR", "FORCE_COLOR"}
# What it gives a command by what the command changes, and by how it prints its result.
WRITE_OPTIONS = {"local": {("--check",)}, "remote": {("-n", "--dry-run"), ("-y", "--yes")},
                 "severe": {("-n", "--dry-run"), ("--confirm",)}}
JSON_OPTION, PLAIN_OPTION = ("--json",), ("--plain",)
OPTION = ("flags", "metavar", "takes_value", "repeatable", "required", "help")
OPERAND = ("name", "metavar", "optional", "repeatable", "help")
VARIABLE = ("name", "help")
CHANGES = {False: "nothing", "local": "files on this computer", "remote": "something beyond this computer, once you say yes",
           "severe": "something beyond this computer, once you type its name"}


def tool_env(root: Path) -> dict[str, str]:
    """The environment the commands run in: the repository's .venv first on PATH, as `make` runs them."""
    venv = root / ".venv" / "bin"
    env = dict(os.environ)
    if venv.is_dir():
        env["PATH"] = f"{venv}{os.pathsep}{env.get('PATH', '')}"
    return env


def programs(package: Package) -> list[str]:
    return sorted(package.python.get("scripts") or {})


def described(package: Package, name: str) -> dict[str, Any]:
    """What `NAME --describe` answers, or Unsaid."""
    try:
        done = subprocess.run([name, "--describe"], cwd=package.repo.root, env=tool_env(package.repo.root), check=False,
                              capture_output=True, text=True, timeout=SECONDS)
    except FileNotFoundError:
        raise Unsaid(f"{name} isn't installed here, so it can't say what its commands are; `make venv` installs it") from None
    except (OSError, subprocess.TimeoutExpired) as e:
        raise Unsaid(f"{name} --describe did not answer: {e}") from None
    try:
        said = json.loads(done.stdout) if done.returncode == 0 else None
    except ValueError:
        said = None
    if not isinstance(said, dict) or said.get("schema") != ANSWER:
        raise Unsaid(f"{name} --describe does not answer with {ANSWER}, as a program built with pubcli does")
    return said


def shared_options(command: dict[str, Any]) -> set[tuple[str, ...]]:
    """The flags pubcli gives a command for what it changes and prints, whose meaning its rules say."""
    return WRITE_OPTIONS.get(command.get("writes") or "", set()) | {
        PLAIN_OPTION, *([JSON_OPTION] if command.get("json") else [])}


def answers(package: Package) -> list[dict[str, Any]]:
    names = programs(package)
    if not names:
        raise Unsaid("the manifest beside this README installs no Python program")
    return [described(package, name) for name in names]


def leaves(said: dict[str, Any]) -> list[dict[str, Any]]:
    """Each command that does something, those within a group after one another. A program that is
    one command is its own."""
    if not said.get("commands"):
        return [{**said, "path": ""}]
    out, groups = [], [*said["commands"]]
    while groups:
        one = groups.pop(0)
        if one.get("commands"):
            groups = [*one["commands"], *groups]
        else:
            out.append(one)
    return out


def text(said: str | None) -> str:
    """A help text within a table's cell: what would be markup or end the cell is escaped, but
    not between backticks, where only the cell's end is."""
    parts = re.split(r"(`[^`]*`)", " ".join((said or "").split()))
    shown = (p if p.startswith("`") and len(p) > 1 else re.sub(r"[*<\[\\]|(?<!\w)_|_(?!\w)", r"\\\g<0>", p) for p in parts)
    return "".join(shown).replace("|", r"\|")


def code(said: str) -> str:
    return f"`{said.replace('|', chr(92) + '|')}`"


def table(heads: list[str], rows: list[list[str]]) -> str:
    return "\n".join(f"| {' | '.join(r)} |" for r in [heads, ["---"] * len(heads), *rows])


def operand(given: dict[str, Any]) -> str:
    shown = (given.get("metavar") or given["name"]) + ("..." if given.get("repeatable") else "")
    return f"[{shown}]" if given.get("optional") else shown


def called(program: str, command: dict[str, Any]) -> str:
    return " ".join([program, *([command["path"]] if command["path"] else []),
                     *(operand(o) for o in command.get("operands") or [])])


def options(given: list[dict[str, Any]]) -> list[list[str]]:
    rows = []
    for one in given:
        metavar, said = one.get("metavar") or "VALUE", one.get("help") or ""
        value = f" {metavar if isinstance(metavar, str) else ' '.join(metavar)}" if one.get("takes_value") else ""
        flags = ", ".join(code(flag + (value if flag == one["flags"][-1] else "")) for flag in one["flags"])
        rows.append([flags, text(said) + (" (required)" if one.get("required") else "")
                     + (" (repeatable)" if one.get("repeatable") and "repeat" not in said else "")])
    return rows


def variables(said: dict[str, Any]) -> list[list[str]]:
    held = {v["name"]: v for one in (said, *leaves(said)) for v in one.get("variables") or []}
    return [[code(name), text(v.get("help"))] for name, v in held.items()]


def shared(found: list[dict[str, Any]]) -> str:
    """What these commands take that every pub* program's do."""
    writes = {c.get("writes") or False for c in found}
    out = []
    if "local" in writes:
        out.append("`--check` shows whether a command would change files here, and changes none.")
    further = [*(["`--yes`"] if "remote" in writes else []), *(["`--confirm` with the name"] if "severe" in writes else [])]
    if further:
        out.append("`--dry-run` shows what a command would change beyond this computer, and "
                   f"{' or '.join(further)} goes ahead without asking.")
    if any(c.get("json") for c in found):
        out.append("`--json` prints a command's result as JSON, where it has one.")
    if any(tuple(o["flags"]) == PLAIN_OPTION for c in found for o in c["options"]):
        out.append("`--plain` prints one record a line and no table, where a command has it.")
    out.append("The options every command takes, such as `--quiet` and `--no-input`, and the exit codes "
               f"are in [pubcli's rules]({RULES}).")
    return " ".join(out)


def one_program(said: dict[str, Any]) -> str:
    name, found = said["program"], leaves(said)
    shown = [c for c in found if c.get("for") != ["machine"]]
    hidden = [c for c in found if c.get("for") == ["machine"]]
    out = []
    if shown:
        out.append(table(["Command", "What it does", "What it changes"], [
            [code(called(name, c)), text(c["help"]), CHANGES[c.get("writes") or False]] for c in shown]))
    if hidden:
        out.append("Only CI and other programs run "
                   f"{listed([code(called(name, c)) for c in hidden])}.")
    inner = []
    for c in found:
        theirs = shared_options(c)
        rows = [*([code(operand(o)), text(o.get("help"))] for o in c["operands"]),
                *options([o for o in c["options"] if tuple(o["flags"]) not in theirs])]
        if rows:
            named = f"{code(f'{name} {c["path"]}')}\n\n" if c["path"] else ""
            inner.append(named + table(["Option", "What it does"], rows))
    if inner:
        out.append("<details>\n<summary>Every option</summary>\n\n" + "\n\n".join(inner) + "\n\n</details>")
    if rows := variables(said):
        out.append(table(["Variable", "What it does"], rows))
    out.append(shared(found))
    return "\n\n".join(out)


def interface_path(package: Package) -> Path:
    return package.dir / INTERFACE


def kept(package: Package) -> list[dict[str, Any]]:
    """The programs interface.json has, each with its commands."""
    if not programs(package):
        raise Unsaid("the manifest beside this README installs no Python program, and no other is asked yet; "
                     "take its two comments out")
    path = interface_path(package)
    if not path.is_file():
        raise Unsaid(f"it is made from {INTERFACE}, which isn't here; "
                     "`pubrules derived --write` makes it, where the programs are installed")
    try:
        held = json.loads(path.read_text(encoding="utf-8"))
        if held["schema"] != SCHEMA:
            raise ValueError
        out: list[dict[str, Any]] = []
        for row in held["interface"]:
            if "command" in row:
                out[-1]["commands"].append({**row, "path": row["command"]})
            else:
                out.append({**row, "commands": []})
    except (ValueError, KeyError, IndexError, TypeError):
        raise Unsaid(f"{INTERFACE} isn't one this pubrules reads ({SCHEMA}); `pubrules derived --write` makes it again") from None
    return out


def commands(package: Package) -> str:
    """The section: each program's commands, and under its name where there are several."""
    said = kept(package)
    if len(said) == 1:
        return one_program(said[0])
    return "\n\n".join(f"{code(one['program'])}: {text(one['help'])}\n\n{one_program(one)}" for one in said)


def only(given: dict[str, Any], fields: tuple[str, ...]) -> dict[str, Any]:
    return {k: given[k] for k in fields if k in given}


def does(command: dict[str, Any]) -> dict[str, Any]:
    """What interface.json says of a command, or of a program that is one."""
    theirs = shared_options(command)
    return {"for": command.get("for") or [], "writes": command.get("writes") or False, "json": bool(command.get("json")),
            "options": [only(o, OPTION[:-1] if tuple(o["flags"]) in theirs else OPTION) for o in command.get("options") or []
                        if tuple(o["flags"]) not in SHARED_OPTIONS],
            "operands": [only(o, OPERAND) for o in command.get("operands") or []]}


def variables_of(given: dict[str, Any]) -> list[dict[str, Any]]:
    return [only(v, VARIABLE) for v in given.get("variables") or [] if v["name"] not in SHARED_VARIABLES]


def interface(package: Package) -> str:
    """interface.json, from the installed programs."""
    rows: list[dict[str, Any]] = []
    for said in answers(package):
        several = bool(said.get("commands"))
        rows.append({"program": said["program"], "help": said.get("summary") or "", "variables": variables_of(said),
                     **({} if several else does(said))})
        rows += [{"program": said["program"], "command": c["path"], "help": c.get("help") or "", "variables": variables_of(c),
                  **does(c)} for c in (leaves(said) if several else [])]
    lines = ",\n".join(json.dumps(row, ensure_ascii=False) for row in rows)
    return f'{{"schema": "{SCHEMA}", "interface": [\n{lines}\n]}}\n'
