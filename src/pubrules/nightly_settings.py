"""The settings in pubrules.json the nightly and security read: `update`, `security.fuzz` per language, and `nightly.pins`."""

from __future__ import annotations


from .stopped import Settings

# The languages pubrules' settings name, each by the ecosystem pubrules works
# with: crates, npm packages, and the hash-locked Python requirements.
LANGUAGES = ("rust", "node", "python")


# What `update` and `security.fuzz` default to for each language: all on.
# `update` also takes `actions`, the third-party GitHub Actions the
# repository's workflows and composite actions use (see `actions`), and
# `images`, the tools its Dockerfiles pin and the images it does not build
# (images.py), off until the repository turns it on: where merging deploys,
# moving one restarts the service.
# Fuzzing is cargo-fuzz for Rust, and the property tests (Hypothesis,
# fast-check) for Python and Node; on, a scheduled run fuzzes for longer.
UPDATES = {**dict.fromkeys((*LANGUAGES, "actions"), True), "images": False}


FUZZ = dict.fromkeys(LANGUAGES, True)


# The keys `security` takes (security.py reads dependabot and sonar). The
# advisory checks have none: they always run.
SECURITY = ("fuzz", "dependabot", "sonar")


def by_language(name: str, given: object, defaults: dict[str, bool]) -> dict[str, bool]:
    """A per-language switch: an object naming some languages, or one
    boolean for all of them, over the defaults. `true` turns on no more than
    the defaults do: what is off by default (`images`) is turned on by name."""
    if isinstance(given, bool):
        return dict(defaults) if given else dict.fromkeys(defaults, False)
    if not isinstance(given, dict):
        raise Settings(f"pubrules: pubrules.json's {name} must be an object, such as "
                       '{"rust": true, "python": false}, or true or false for every language')
    unknown = sorted(set(given) - set(defaults))
    if unknown:
        raise Settings(f"pubrules: pubrules.json's {name} has no language {', '.join(unknown)}; "
                       f"it takes {', '.join(defaults)}")
    for key, value in given.items():
        if not isinstance(value, bool):
            raise Settings(f"pubrules: pubrules.json's {name}.{key} must be true or false, not {value!r}")
    return {**defaults, **given}


def named_crates(config: dict) -> tuple[str, ...] | None:
    """The crates pubrules.json's `nightly.pins.crates` names, or None when it
    names none. Anything else in the nightly block stops the command."""
    from .ci import CRATE  # noqa: PLC0415
    block = config.get("nightly", {})
    if not isinstance(block, dict):
        raise Settings('pubrules: pubrules.json\'s nightly must be an object, such as '
                       '{"pins": {"crates": ["some-crate"]}}')
    unknown = sorted(set(block) - {"pins"})
    if unknown:
        raise Settings(f"pubrules: pubrules.json's nightly has no setting {', '.join(unknown)}; "
                       "it takes pins")
    pinned = block.get("pins", {})
    if not isinstance(pinned, dict):
        raise Settings('pubrules: pubrules.json\'s nightly.pins must be an object, such as '
                       '{"crates": ["some-crate"]}')
    unknown = sorted(set(pinned) - {"crates"})
    if unknown:
        raise Settings(f"pubrules: pubrules.json's nightly.pins has no setting {', '.join(unknown)}; "
                       "it takes crates")
    if "crates" not in pinned:
        return None
    names = pinned["crates"]
    if not isinstance(names, list) or not all(isinstance(n, str) and CRATE.fullmatch(n)
                                              for n in names):
        raise Settings("pubrules: pubrules.json's nightly.pins.crates must list crate names, "
                       f"not {names!r}")
    return tuple(names)
