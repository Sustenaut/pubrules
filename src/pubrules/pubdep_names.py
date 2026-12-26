"""The names the installed pubdep uses for its record: `cublets` and cublets.json
from pubdep 0.2, `items` and items.json before it.

pubdep 0.2 renamed the item to a cublet (David 2026-12-26), with no alias. A
repository moves its pubdep pin on its own night, so until every one has moved,
pubrules asks the pubdep beside it (`pubdep cublets --help` answers only from
0.2) and uses its names. This module goes once no supported pubrules runs a
pubdep before 0.2.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

CUBLETS = ("cublets", "cublets.json")
ITEMS = ("items", "items.json")


def names(pubdep: str | Path | list[str], *, cwd: Path, env: dict[str, str] | None = None) -> tuple[str, str]:
    """(command, record file name) of the pubdep that `pubdep` runs: a program,
    or the words that start one (`python -m pubdep`). A pubdep that can't be
    started is taken as a current one, so its own error says why."""
    argv = list(pubdep) if isinstance(pubdep, list) else [str(pubdep)]
    try:
        done = subprocess.run([*argv, CUBLETS[0], "--help"], cwd=cwd, env=env,
                              capture_output=True, check=False)
    except OSError:
        return CUBLETS
    return CUBLETS if done.returncode == 0 else ITEMS
