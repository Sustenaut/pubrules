"""Where a path given on the command line may point.

pubrules writes its reports and reads its inputs only inside the working
directory or a temporary directory (the system's, or the Actions runner's
`RUNNER_TEMP`), so a mistyped or malicious argument cannot reach a file
elsewhere.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pubbase
from pubbase import Outside

# pubbase's: the working directory, the temporary directory and RUNNER_TEMP, resolved.
bases = pubbase.bases


def confined(path: Path | str, what: str, also: tuple[Path, ...] = ()) -> Path:
    """`path`, resolved, when it lies in the working directory, a temporary
    directory, or one of `also`; otherwise pubrules stops, naming `what`."""
    try:
        return pubbase.confined(path, what, also)
    except Outside as refusal:
        sys.exit(f"pubrules: {refusal}")
