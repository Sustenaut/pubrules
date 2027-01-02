"""What a package's programs say of themselves, for its README and for the next release.

Every pub* program answers `--describe` with its commands, options and variables (pubcli's
RULES.md, CLI-02). Two things are made from that answer, for a README with the section
`commands`:

- the section itself: every command, option, variable and exit code, with its help
- `interface.json` beside the README: the same without the help texts and the version, one
  command a line, so that two branches merge. A release's tag holds it, so what a later version
  took away can be seen without building the old one.

The programs have to be installed to answer, so `pubrules derived` makes these two, where the
tests run, and `pubrules sync` leaves the section as it is.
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
CODES = "https://github.com/Sustenaut/pubcli/blob/main/RULES.md"
# What a person reads, which may change without breaking a caller.
WORDS = {"help", "summary", "examples", "version", "docs", "issues"}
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


def one_program(said: dict[str, Any]) -> str:
    name, found = said["program"], leaves(said)
    shown = [c for c in found if c.get("for") != ["machine"]]
    hidden = [c for c in found if c.get("for") == ["machine"]]
    out = []
    if shown:
        out.append(table(["Command", "What it does", "What it changes"], [
            [code(called(name, c)), text(c.get("help") or c.get("summary")), CHANGES[c.get("writes") or False]] for c in shown]))
    if hidden:
        out.append("Only CI and other programs run "
                   f"{listed([code(called(name, c)) for c in hidden])}.")
    inner = []
    if said.get("commands"):
        for c in found:
            rows = [*([code(operand(o)), text(o.get("help"))] for o in c.get("operands") or []), *options(c.get("options") or [])]
            if rows:
                inner.append(f"{code(' '.join([name, c['path']]))}\n\n" + table(["Option", "What it does"], rows))
        inner.append("Every command\n\n" + table(["Option", "What it does"], options(said.get("options") or [])))
    else:
        inner.append(table(["Option", "What it does"], [
            *([code(operand(o)), text(o.get("help"))] for o in said.get("operands") or []), *options(said.get("options") or [])]))
    out.append("<details>\n<summary>Every option</summary>\n\n" + "\n\n".join(inner) + "\n\n</details>")
    if rows := variables(said):
        out.append(table(["Variable", "What it does"], rows))
    if codes := said.get("exit_codes"):
        out.append(f"It exits with {listed([f'{code(str(c['code']))} ({c['name']})' for c in codes])}: "
                   f"[what each means]({CODES}).")
    return "\n\n".join(out)


def commands(package: Package) -> str:
    """The section: each program's commands, and under its name where there are several."""
    said = answers(package)
    if len(said) == 1:
        return one_program(said[0])
    return "\n\n".join(f"{code(one['program'])}: {text(one.get('summary'))}\n\n{one_program(one)}" for one in said)


def bare(given: Any) -> Any:
    """The same without what only a person reads."""
    if isinstance(given, dict):
        return {k: bare(v) for k, v in given.items() if k not in WORDS}
    return [bare(v) for v in given] if isinstance(given, list) else given


def interface(package: Package) -> str:
    """interface.json: a line for each program, and one for each of its commands."""
    rows: list[dict[str, Any]] = []
    for said in answers(package):
        own = bare(said)
        rows.append({k: v for k, v in own.items() if k not in ("schema", "commands")})
        if said.get("commands"):
            rows += [{"program": said["program"], "command": c["path"],
                      **{k: v for k, v in c.items() if k not in ("name", "path", "commands")}} for c in map(bare, leaves(said))]
    lines = ",\n".join(json.dumps(row, ensure_ascii=False) for row in rows)
    return f'{{"schema": "{SCHEMA}", "interface": [\n{lines}\n]}}\n'
