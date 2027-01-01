"""Reading a registry or a download again when the connection fails.

One dropped connection is no answer, and stopping on it costs a repository its
whole nightly. An answer is never asked for twice, a 404 among them: only a
connection that fails, or a server that says 5xx, is.
"""

from __future__ import annotations

import http.client
import sys
import time
import urllib.error
from collections.abc import Callable
from typing import TypeVar

# The pauses before the second and the third try, in seconds.
PAUSES = (2, 10)
T = TypeVar("T")


def dropped(error: Exception) -> bool:
    """Whether `error` is a connection's or a failing server's, not an answer."""
    if isinstance(error, urllib.error.HTTPError):
        return error.code >= 500
    if isinstance(error, urllib.error.URLError):  # a file:// address that names no file is an answer
        return not isinstance(error.reason, FileNotFoundError)
    return isinstance(error, (ConnectionError, TimeoutError, http.client.IncompleteRead))


def again(read: Callable[[], T]) -> T:
    """What `read` gives, asked for up to three times. It must start over each time."""
    for pause in PAUSES:
        try:
            return read()
        except (OSError, http.client.HTTPException) as e:
            if not dropped(e):
                raise
            print(f"pubrules: {e}; reading again in {pause} seconds", file=sys.stderr)
            time.sleep(pause)
    return read()
