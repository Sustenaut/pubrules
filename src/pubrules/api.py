"""pubrules' library surface: the names a package that uses pubrules as a
library may import, and the only module it imports them from.

Nothing is defined here: each name lives in its own module, which keeps its
own name for it, and nothing inside pubrules imports this module. Moving or
renaming an internal therefore changes nothing such a package sees, as long as the
name below still points at it. tests/features/api.feature holds this surface
to tests/fixtures/api.txt, the names with their signatures, so any change to
it fails the suite until the fixture is updated and the change recorded.
"""

from . import __version__ as version
from .conform import run as conform
from .floors import CAUSES as FLOOR_CAUSES
from .floors import Below as CopyBelow
from .floors import Copy as LockedCopy
from .floors import Left as LeftCopy
from .floors import Raised as RaisedFloors
from .floors import apply as raise_floors
from .floors import below as copies_below
from .floors import change_npm
from .floors import copies as locked_copies
from .floors import fixes_waiting
from .floors import inside as in_affected_range
from .floors import key as version_key
from .floors import newest_fix
from .floors import problems as floors_problems
from .freshness import PIN as PUBRULES_LOCK_PIN
from .freshness import pinned as pinned_pubrules
from .hosting import SEP as HOSTING_SEP
from .hosting import dnskey
from .hosting import settings as hosting_settings
from .jobs import offered as repository_jobs
from .nightly import PUBREL_VERSION as PUBREL_VERSION_INPUT
from .npm_parents import newest_parents
from .paths import confined
from .protect import NoPubrulesJson, github_caller, on_default_branch, on_release_tags, remote_config, ruleset, tag_ruleset
from .protect import differences as ruleset_differences
from .protect import entry as protection_entry
from .protect import remote as remote_protection_entry
from .refs import ANY_OWNER, AT, RELEASE_PIN, VERSION
from .repos import entries as repo_entries
from .repos import read as read_repos
from .variables import BLOCK as VARIABLES_BLOCK
from .variables import block_problems as variables_problems
from .variables import defaults as variable_defaults
from .variables import name_problem as variable_name_problem

__all__ = [
    # The version installed.
    "version",
    # The standard's protection: a repository's entry and the rulesets it implies.
    "protection_entry", "remote_protection_entry", "ruleset", "tag_ruleset", "ruleset_differences",
    "on_default_branch", "on_release_tags",
    # GitHub: the Caller a tool makes its calls through (integrations.clients.gh makes
    # them), and a repository's pubrules.json read through it, with what is raised where there is none.
    "github_caller", "remote_config", "NoPubrulesJson",
    # The repos file.
    "read_repos", "repo_entries",
    # The variables block's shape and defaults.
    "VARIABLES_BLOCK", "variables_problems", "variable_name_problem", "variable_defaults",
    # The pins a repository's files carry.
    "ANY_OWNER", "AT", "VERSION", "RELEASE_PIN", "PUBRULES_LOCK_PIN", "pinned_pubrules", "PUBREL_VERSION_INPUT",
    # The standard a repository is judged by.
    "conform",
    # A path a command is given, kept inside the repository.
    "confined",
    # The hosting block's shape.
    "HOSTING_SEP", "dnskey", "hosting_settings",
    # The jobs a person can start for a repository, from every installed package's hook.
    "repository_jobs",
    # Advisory floors: a floors file's problems, a repository's locked copies, a
    # version's sort key, whether one lies in an advisory's affected ranges, and which
    # of an advisory's fixes are too new to take yet.
    # What raises them: every copy an update alone can move, with the rest by cause; the
    # copies still below; the newest version one may go to; the packages that would bring
    # a fix in a newer major, each with the version that does; and a change of an npm
    # package's package.json, put back when it can't stay.
    "raise_floors", "copies_below", "newest_fix", "newest_parents", "change_npm",
    # What those answer with, and every cause a copy can be left for.
    "RaisedFloors", "LeftCopy", "CopyBelow", "LockedCopy", "FLOOR_CAUSES",
    "floors_problems", "locked_copies", "version_key", "in_affected_range", "fixes_waiting",
]
