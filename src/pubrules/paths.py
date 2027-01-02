"""Where a path given on the command line may point.

pubrules writes its reports and reads its inputs only inside the working
directory or a temporary directory (the system's, or the Actions runner's
`RUNNER_TEMP`), so a mistyped or malicious argument cannot reach a file
elsewhere.
"""

from __future__ import annotations

from pathlib import Path

from pubbase.errors import Outside
from pubbase.paths import bases as bases  # the working directory, the temporary directory and RUNNER_TEMP, resolved
from pubbase.paths import confined as _confined

from .stopped import Usage


def confined(path: Path | str, what: str, also: tuple[Path, ...] = ()) -> Path:
    """`path`, resolved, when it lies in the working directory, a temporary
    directory, or one of `also`; otherwise pubrules stops, naming `what`."""
    try:
        return _confined(path, what, also)
    except Outside as refusal:
        raise Usage(f"pubrules: {refusal}")
