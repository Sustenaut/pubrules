"""How pubrules' library stops: with why, and what kind of failure it is.

Each is a SystemExit whose code is the reason, as `sys.exit("pubrules: ...")` gives, so a
package that uses the library (pubfleet, pubhost, pubdep) catches it as it always did. The
command line (cli.py) alone turns the kind into an exit code.
"""

from __future__ import annotations


class Stopped(SystemExit):
    """pubrules can't go on, or what was asked for is not so (exit code 1)."""


class Usage(Stopped):
    """The words of the command don't make sense (2)."""


class Bad(Stopped):
    """A file or an answer that is there and can't be read for what it should be (65)."""


class Missing(Stopped):
    """A file that should be there isn't (66)."""


class NoAnswer(Stopped):
    """A service didn't answer, or refused (69)."""


class NotAllowed(Stopped):
    """A sign-in, a key or a permission is missing (77)."""


class Settings(Stopped):
    """pubrules.json, another file of settings, or a variable is wrong or missing (78)."""
