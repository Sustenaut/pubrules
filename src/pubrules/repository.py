"""A repository's managed and seeded files: init, sync and its checks, the config they read, and the pubtest pin."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from importlib import resources
from pathlib import Path

from pubbase.errors import Missing, Refused
from pubbase.files import json_object

from . import __version__
from .freshness import pinned_package
from .locking import (
    LOCK,
    REQUIREMENTS,
    _release,
    pins_pubdep,
    reads_crates,
)
from .refs import PUBRULES_PIN, owner_of, ref, release_commit, repin, stale_pins
from .stopped import Settings, Usage

KINDS = ("rust", "utility", "service", "content")


def bin_var(name: str) -> str:
    """The variable naming the directory that holds `name`: pub -> PUB_BIN_DIR,
    as pubtest's binary() reads it."""
    return re.sub(r"[^A-Za-z0-9]", "_", name).upper() + "_BIN_DIR"


# Kinds pubrules no longer has, and what each became. Not accepted: a
# repository says which it is in one way only.
RENAMED_KINDS = {"python": "utility", "python-utility": "utility"}


MANAGED = {
    # The pinned pubrules, and a way to run exactly it.
    # The rules agents and people follow in every repository (AGENTS.md).
    # The one install of a hash-locked file, retried and mirrored.
    "common": ["tests/requirements-pubrules.txt", "pubrules", "AGENTS.md", "tests/install-lock"],
    "rust": ["rust-toolchain.toml", "pubrules.mk"],
    "utility": [],
    # A private repository that deploys: the one secrets wrapper every
    # service runs its secret-needing commands through.
    "service": ["with-secrets", "pubsec"],
    # A private repository of authored content (documents, data) that pubrules
    # neither releases nor deploys: its own tooling builds and checks it, and
    # versions it, if anything does. The common files only.
    "content": [],
}


# Managed files that are programs, written executable.
EXECUTABLE = {"with-secrets", "pubrules", "pubsec", "pubdeploy", "tests/install-lock"}


WITH_SECRETS = "with-secrets"


# The pinned pubsec, which ./with-secrets runs and whose types the deploy walk loads.
PUBSEC = "pubsec"


# The pinned pubdeploy, the deploy walk, in a repository with a deploy block.
PUBDEPLOY = "pubdeploy"


# A Python package's shared make targets (templates/python/): managed, and
# included by its seeded Makefile.
PYTHON_MK = "pubrules-python.mk"


# The Python standard (templates/lint/): managed where the ci block's `with`
# gives a lint command, and taken in by pyproject.toml's [tool.ruff] extend.
RUFF_CONFIG = "pubrules-ruff.toml"


# The Ruff that reads it, pinned beside it in tests/requirements-pubrules.txt,
# so the rules and the tool move together, with pubrules.
RUFF = "0.17.6"


RUFF_REQUIREMENT = ("# Ruff, which the lint job runs with pubrules-ruff.toml's rules (the ci\n"
                    "# block's `with` gives a lint command):\n"
                    f"ruff=={RUFF}\n")


# The pubdep that checks a package's cublets record (cublets.json), pinned in
# tests/requirements-pubrules.txt where pyproject.toml has a [tool.pubdep]
# table, so the functional job's `pubdep cublets --check` keeps the record
# true, and where Cargo.toml has a [workspace.metadata.pubdep] table, for
# `make rules` and pubrel's calculated changes. The nightly moves it with pubrules.
PUBDEP = "0.4.2"


PUBDEP_REQUIREMENT = ("# pubdep, which the functional job runs as `pubdep cublets --check`, since\n"
                      "# pyproject.toml has a [tool.pubdep] table (its cublets record):\n"
                      f"pubdep=={PUBDEP}\n")
PUBDEP_RUST_REQUIREMENT = ("# pubdep, which `make rules` runs as `pubdep rules --check`, since Cargo.toml\n"
                           "# has a [workspace.metadata.pubdep] table:\n"
                           f"pubdep=={PUBDEP}\n")
# A repository's own pin of pubdep beside the managed one: `pubrules lock` takes one.
PUBDEP_PIN = re.compile(r"^pubdep\s*==.*$", re.M)


# What pyproject.toml's [tool.ruff] may not set over pubrules-ruff.toml: the
# standard itself. A repository makes it stricter (lint.extend-select) or
# names the files a rule does not fit (lint.per-file-ignores).
RUFF_HELD = {"line-length": ("line-length",), "lint.select": ("lint", "select"),
             "lint.ignore": ("lint", "ignore"), "lint.extend-ignore": ("lint", "extend-ignore"),
             "select": ("select",), "ignore": ("ignore",), "extend-ignore": ("extend-ignore",)}


CONFIG = "pubrules.json"


def templates(kind: str, layers: tuple[str, ...] | None = None) -> dict[str, str]:
    """Every template for `kind`, by repository path; later layers win."""
    out: dict[str, str] = {}
    for layer in layers or ("common", kind):
        root = resources.files("pubrules") / "templates" / layer
        if not root.is_dir():  # a kind with no templates of its own, such as utility
            continue
        stack = [(root, "")]
        while stack:
            node, prefix = stack.pop()
            for child in node.iterdir():
                # What an installer compiles beside a seeded .py template (pip
                # writes __pycache__ into site-packages) is no template.
                if child.name == "__pycache__" or child.name.endswith((".pyc", ".pyo")):
                    continue
                path = f"{prefix}{child.name}"
                if child.is_dir():
                    stack.append((child, path + "/"))
                else:
                    out[path] = child.read_text(encoding="utf-8")
    return out


def render(text: str, values: dict[str, str]) -> str:
    for key, value in values.items():
        text = text.replace("{" + key + "}", value)
    return text


def managed(kind: str) -> list[str]:
    return MANAGED["common"] + MANAGED[kind]


def is_python(config: dict, root: Path) -> bool:
    """A Python package: a utility whose CI is Python's (its ci block says
    so, or it has no package.json without a pyproject.toml beside it)."""
    if config.get("kind") != "utility":
        return False
    from .ci import is_node  # noqa: PLC0415
    given = (config.get("ci") or {}).get("language") if isinstance(config.get("ci"), dict) else None
    return given == "python" if given else not is_node(root)


def lints(config: dict) -> bool:
    """Whether the ci block's `with` gives a lint command: then the lint job
    runs, and pubrules-ruff.toml is managed here."""
    ci = config.get("ci")
    given = ci.get("with") if isinstance(ci, dict) else None
    return isinstance(given, dict) and isinstance(given.get("lint"), str) and given["lint"] != ""


def lint_problems(root: Path) -> list[str]:
    """What keeps a repository that lints from Ruff's shared rules:
    pyproject.toml's [tool.ruff] must extend pubrules-ruff.toml, and may not
    set the standard's own settings over it."""
    pyproject = root / "pyproject.toml"
    extend = f'[tool.ruff] extend = "{RUFF_CONFIG}"'
    if not pyproject.is_file():
        return [f"the ci block gives a lint command, but there is no pyproject.toml to hold {extend}"]
    import tomllib  # noqa: PLC0415
    try:
        ruff = tomllib.loads(pyproject.read_text(encoding="utf-8")).get("tool", {}).get("ruff", {})
    except tomllib.TOMLDecodeError as e:
        return [f"pyproject.toml is not TOML ({e})"]
    out = []
    if ruff.get("extend") != RUFF_CONFIG:
        out.append(f"pyproject.toml must take in the Python standard with {extend}, "
                   "since the ci block gives a lint command")
    for name, keys in RUFF_HELD.items():
        node = ruff
        for key in keys:
            node = node.get(key) if isinstance(node, dict) else None
        if node is not None:
            out.append(f"pyproject.toml's [tool.ruff] sets {name}, which is {RUFF_CONFIG}'s: make it stricter "
                       "with lint.extend-select, name the files a rule does not fit in lint.per-file-ignores, "
                       "or put `# noqa: CODE` on the one line")
    return out


# The Makefile's line that takes pubrules-python.mk in.
INCLUDES_PYTHON_MK = re.compile(r"^[ \t]*-?include[ \t]+(?:\$\(CURDIR\)/)?pubrules-python\.mk[ \t]*$", re.M)


def python_problems(root: Path) -> list[str]:
    """What keeps a Python package's suite from following the shared rules:
    a Makefile that does not include pubrules-python.mk, and coverage.py
    settings that would lose what xdist's workers and the programs the suite
    starts run ([tool.coverage.run] patch = ["subprocess"], parallel = true)."""
    out = []
    makefile = root / "Makefile"
    if not makefile.is_file():
        out.append(f"there is no Makefile; `pubrules sync` seeds one that includes {PYTHON_MK}")
    elif not INCLUDES_PYTHON_MK.search(makefile.read_text(encoding="utf-8")):
        out.append(f"the Makefile does not include {PYTHON_MK}: put `include {PYTHON_MK}` at its top, "
                   f"and drop the targets it defines (venv, functional, lint, fmt, lock, sync-check, wheel, clean, help)")
    pyproject = root / "pyproject.toml"
    if pyproject.is_file():
        import tomllib  # noqa: PLC0415
        try:
            run = tomllib.loads(pyproject.read_text(encoding="utf-8")).get("tool", {}).get(
                "coverage", {}).get("run", {})
        except tomllib.TOMLDecodeError as e:
            return [*out, f"pyproject.toml is not TOML ({e})"]
        patch = run.get("patch", [])
        if not isinstance(patch, list) or "subprocess" not in patch or run.get("parallel") is not True:
            out.append('pyproject.toml\'s [tool.coverage.run] must set patch = ["subprocess"] and '
                       "parallel = true, so the coverage of xdist's workers and of the programs the "
                       "suite starts is combined")
    return out


def read_config(root: Path) -> dict[str, str]:
    try:
        config = json_object(root / CONFIG)
    except Missing:
        raise Settings(f"pubrules: no {CONFIG} here; run `pubrules init --kind={'|'.join(KINDS)}` first")
    except Refused as error:
        raise Settings(f"pubrules: {error}")
    if config.get("kind") in RENAMED_KINDS:
        raise Settings(f"pubrules: the kind \"{config['kind']}\" is now \"{RENAMED_KINDS[config['kind']]}\" "
                       f"(pubrules 0.10.0); change it in {CONFIG}")
    if config.get("kind") not in KINDS:
        raise Settings(f"pubrules: {CONFIG} must give a kind: one of {', '.join(KINDS)}")
    return config


# The launcher's wheels, each fetched once into the user's cache and checked
# against its sha256 on every run before uv is given the file: uv does not
# check a --with URL's #sha256. With a wheel mirror, a wheel GitHub fails to
# give is taken from the mirror, by its sha256; the check is the same.
FETCH = """# A wheel, fetched once into the user's cache, checked against its sha256 on every run.
fetch() {
  local dir="${XDG_CACHE_HOME:-$HOME/.cache}/pubrules/$3/$2" sum
  fetched="$dir/${1##*/}"
  if [ ! -f "$fetched" ]; then
    mkdir -p "$dir"
    curl -fsSL -o "$fetched.part" "$1"{fallback} \\
      || { rm -f "$fetched.part"; echo "pubrules: could not fetch $1" >&2; exit 1; }
    mv "$fetched.part" "$fetched"
  fi
  if command -v sha256sum >/dev/null 2>&1; then sum=$(sha256sum "$fetched"); else sum=$(shasum -a 256 "$fetched"); fi
  if [ "${sum%% *}" != "$2" ]; then
    rm -f "$fetched"
    echo "pubrules: $1 is not the wheel $4 pins (sha256 $2)" >&2
    exit 1
  fi
}
"""


FALLBACK = ' \\\n      || curl -fsSL -o "$fetched.part" "{mirror}/f/$2/${{1##*/}}"'


PROVIDER = """# The packages pubrules.json's deploy.providers names, each wheel checked against its sha256.
with=()
provider() {
  fetch "$1" "$2" providers deploy.providers
  with+=(--with "$fetched")
}
"""


# With a wheel mirror, pubrules' own wheel, by the sha256 tests/requirements.lock
# pins for this version of it: from its GitHub release, else the mirror, and
# checked either way. Without one, or a lock with no hash for it, uvx takes
# pubrules==X from PyPI.
OWN = """# pubrules' own wheel, by the sha256 tests/requirements.lock pins, from the mirror when GitHub fails.
from="pubrules=={version}"
pin=$(sed -n "/^pubrules=={version} /,/--hash=sha256:/s/.*--hash=sha256:\\([0-9a-f]\\{{64\\}}\\).*/\\1/p" tests/requirements.lock 2>/dev/null | head -n 1)
if [ -n "$pin" ]; then
  fetch "https://github.com/Sustenaut/pubrules/releases/download/v{version}/pubrules-{version}-py3-none-any.whl" "$pin" wheels tests/requirements.lock
  from="$fetched"
fi
"""


def providers(config: dict) -> list[dict[str, str]]:
    deploy = config.get("deploy")
    given = deploy.get("providers") if isinstance(deploy, dict) else None
    return [p for p in given or [] if isinstance(p, dict) and isinstance(p.get("wheel"), str)
            and isinstance(p.get("sha256"), str)]


def provider_requirements(wheels: list[dict[str, str]]) -> str:
    """deploy.providers' wheels, as requirements: `pubrules sync --check` runs in
    the tests' environment, and reads the need types these packages offer.
    Each URL ends in #sha256=, the provider's, as `pins` writes a hand-written
    pin: pip takes two pins of one wheel only when their URLs are the same."""
    named = [p for p in wheels if isinstance(p.get("distribution"), str)]
    if not named:
        return ""
    return ("# deploy.providers' packages, whose need types `pubrules sync --check` reads:\n"
            + "".join(f"{p['distribution']} @ {p['wheel']}#sha256={p['sha256']}\n" for p in named))


MIRRORS = {
    # tests/install-lock and ./pubrules: <base>/f/<sha256>/<file>.whl.
    "wheels": "the base its files are at as <base>/f/<sha256>/<file>.whl",
    # The Terraform workflows' last init: a provider network mirror.
    "terraform": "a Terraform provider network mirror",
    # tests/install-lock's last try: a simple repository index at <base>/simple/.
    "pypi": "a simple repository index (PEP 503) at <base>/simple/",
}


def mirrors(config: dict) -> dict[str, str]:
    """pubrules.json's mirror block: where installs find what GitHub's release
    downloads (and the registries) fail to give, each checked against its
    pinned hash, so a mirror only has to be there, never trusted."""
    mirror = config.get("mirror")
    if mirror is None:
        return {}
    known = ", ".join(f"{k}: {v}" for k, v in MIRRORS.items())
    if not isinstance(mirror, dict) or set(mirror) - set(MIRRORS) or not all(
            isinstance(url, str) and re.fullmatch(r"https://[A-Za-z0-9.-]+(/[A-Za-z0-9._~-]+)*", url)
            for url in mirror.values()):
        raise Settings(f'pubrules: {CONFIG}\'s mirror is {{"wheels": "https://host/path", "terraform": "https://host/path", "pypi": "https://host/path"}}, '
                       f"each an https base with no / at its end ({known})")
    return mirror


def wheel_mirror(config: dict) -> str:
    """mirror.wheels, or empty for none."""
    return mirrors(config).get("wheels", "")


def values(config: dict[str, str], root: Path | None = None, launchers: frozenset[str] = frozenset()) -> dict[str, str]:
    """What the templates are filled with; the pubsec and pubdeploy launchers'
    only for those of `launchers` written, each the repository's own pin
    (providers.pinned)."""
    import shlex  # noqa: PLC0415
    wheels = providers(config)
    mirror = wheel_mirror(config)
    fetch = FETCH.replace("{fallback}", FALLBACK.format(mirror=mirror) if mirror else "")
    launched = PROVIDER + "".join(f"provider {shlex.quote(p['wheel'])} {shlex.quote(p['sha256'])}\n"
                                  for p in wheels) + "\n" if wheels else ""
    own = OWN.format(version=__version__) if mirror else ""
    launch = 'exec uvx --from "$from" ' if own else f'exec uvx --from "pubrules=={__version__}" '
    out = {"version": __version__, "bin_var": bin_var(config.get("bin", "app")),
           "providers": (fetch + "\n" if wheels or own else "") + launched + own,
           "launch": launch, "with": '"${with[@]}" ' if wheels else "", "mirror": mirror,
           "pypi": mirrors(config).get("pypi", ""),
           "provider_requirements": provider_requirements(wheels), "pubtest": pubtest_requirement(root),
           "ruff": RUFF_REQUIREMENT if lints(config) else "",
           "pubdep": pubdep_requirement(root)}
    from .providers import PUBDEPLOY as DEPLOYS  # noqa: PLC0415
    from .providers import PUBSEC as SECRETS
    from .providers import pinned
    if SECRETS in launchers:
        wheel = pinned(root, config, SECRETS)
        out["pubsec"] = (fetch + f"\nfetch {shlex.quote(wheel['wheel'])} {shlex.quote(wheel['sha256'])} providers "
                         f"deploy.providers\n")
    if DEPLOYS in launchers:
        walker = pinned(root, config, DEPLOYS)
        others = [p for p in wheels if p.get("distribution") != DEPLOYS]
        out["pubdeploy"] = (fetch + "\n" + (PROVIDER + "".join(
            f"provider {shlex.quote(p['wheel'])} {shlex.quote(p['sha256'])}\n" for p in others) + "\n"
            if others else "with=()\n")
            + f"fetch {shlex.quote(walker['wheel'])} {shlex.quote(walker['sha256'])} providers deploy.providers\n")
    return out


def init_files(root: Path, config: dict[str, str], layers: tuple[str, ...] | None = None,
               extra: dict[str, str] | None = None, keep: set[str] | None = None) -> None:
    """Write pubrules.json and the templates of `layers`: managed files always,
    seeded ones unless already present."""
    kind = config["kind"]
    (root / CONFIG).write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")
    owned = set(managed(kind)) | ({PYTHON_MK} if is_python(config, root) else set())
    files = templates(kind, layers)
    fill = {**values(config, root, frozenset(files) & {PUBSEC, PUBDEPLOY}), **(extra or {})}
    for path, text in sorted(files.items()):
        target = root / path
        if target.exists() and path not in owned:
            print(f"kept     {path} (already present)")
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(render(text, fill), encoding="utf-8")
        if (path.endswith(".py") and text.startswith("#!")) or path in EXECUTABLE:
            target.chmod(0o755)
        print(f"{'managed' if path in owned else 'seeded '}  {path}")
    for line in pubtest_pin(root, check=False)[0]:
        print(line)
    from .ci import default_switch, generated as workflows  # noqa: PLC0415
    from .security import DEPENDABOT_PATH, dependabot  # noqa: PLC0415
    written = workflows(config, root)
    from . import wheel  # noqa: PLC0415
    if (wheel_block := wheel.block(config, root, is_python(config, root))[0]) is not None:
        written.append((wheel.PATH, wheel.render(wheel_block, runs_on=default_switch(config))))
    from . import crates  # noqa: PLC0415
    if (crates_block := crates.block(config)) is not None:
        written.append((crates.PATH, crates.render(crates_block, config.get("published"))))
    if (generated := dependabot(config)) is not None:
        written.append((DEPENDABOT_PATH, generated))
    from . import updates_report  # noqa: PLC0415
    from .refs import owner  # noqa: PLC0415
    written.append(updates_report.caller(root, owner(config)))
    from .ci import review_licenses  # noqa: PLC0415
    if (licenses := review_licenses(config, root, written)) is not None:
        written.append(licenses)
    for path, text in written:
        target = root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
        print(f"managed  {path}")
    from .ignores import GITIGNORE, heal  # noqa: PLC0415
    if added := heal(root):
        print(f"ignored  {', '.join(added)} (in {GITIGNORE})")


def init(root: Path, kind: str, binary: str | None, project: str | None = None) -> int:
    config: dict = {"kind": kind}
    if binary:
        config["bin"] = binary
    if kind == "service" and not project:
        raise Usage("pubrules: a service names the Bitwarden Secrets Manager project its secrets are in: --project=NAME")
    # The CI is generated from the ci block (ci.py): a utility's is Node's
    # for a package.json without a pyproject.toml, Python's otherwise.
    config["ci"] = {}
    if kind == "service":
        # pubsec's bitwarden block (bitwarden_block.py): the project ./with-secrets reads.
        # Terraform, if the service has any, is added to the block by hand.
        config["bitwarden"] = {"version": 1, "project": project}
    layers = ("common", kind, "python") if is_python(config, root) else None
    init_files(root, config, layers)
    print("next: add your requirements to tests/requirements.txt, then `pubrules lock`")
    return 0


def sync(root: Path, check: bool) -> int:
    config = read_config(root)
    from .hosting import settings  # noqa: PLC0415
    settings(config)
    if "cache" in config:
        from .cache import CacheError  # noqa: PLC0415
        from .cache import check as check_cache
        try:
            check_cache(config["cache"])
        except CacheError as e:
            raise Settings(f"pubrules: {e}")
    if "site" in config:
        from .ci import site  # noqa: PLC0415
        site(config, root)
    from .nightly_settings import named_crates  # noqa: PLC0415
    named_crates(config)
    if "protect" in config:
        from .protect import entry  # noqa: PLC0415
        try:
            entry("", config, CONFIG)
        except ValueError as e:
            raise Settings(f"pubrules: {e}")
    # with-secrets.json and the top-level signing_keys, github_app, secrets and
    # org_secrets of earlier releases: sync moves them into the bitwarden block,
    # which pubsec reads, and --check says they are left.
    from . import bitwarden_block  # noqa: PLC0415
    left = bitwarden_block.pending(root, config)
    if left and check:
        print(f"pubrules: {', '.join(left)}: pubsec reads these from {CONFIG}'s {bitwarden_block.BLOCK} block "
              f"now; run `pubrules sync`, which moves them there", file=sys.stderr)
    elif left:
        config = bitwarden_block.moved(root, config)
        (root / CONFIG).write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")
        if (root / bitwarden_block.OLD_FILE).is_file():
            (root / bitwarden_block.OLD_FILE).unlink()
            print(f"deleted  {bitwarden_block.OLD_FILE}")
        print(f"updated  {CONFIG} ({', '.join(left)} moved into its {bitwarden_block.BLOCK} block)")
        config = read_config(root)
    if bitwarden_block.BLOCK in config:
        if bad := bitwarden_block.problems(config[bitwarden_block.BLOCK]):
            raise Settings(f"pubrules: {CONFIG}'s {bitwarden_block.BLOCK} block: {'; '.join(bad)}")
    secrets = config.get(bitwarden_block.BLOCK) or {}
    cassettes = (config.get("pubtest") or {}).get("cassettes") if isinstance(config.get("pubtest"), dict) else None
    if cassettes is True and not bitwarden_block.needs_project(secrets) and not left:
        raise Settings(f"pubrules: {CONFIG}'s pubtest block records cassettes, and `pubtest record-branch` runs the suite "
                       f"through ./with-secrets for the recorder app's credentials: name the Bitwarden project in "
                       f"{CONFIG}'s {bitwarden_block.BLOCK} block (\"project\")")
    from . import publishing  # noqa: PLC0415
    if publishing.BLOCK in config:
        if bad := publishing.problems(config[publishing.BLOCK]):
            raise Settings(f"pubrules: {CONFIG}'s {publishing.BLOCK} block: {'; '.join(bad)}")
        if bad := publishing.deploy_problems(config):
            raise Settings(f"pubrules: {CONFIG}'s {publishing.BLOCK} block: {'; '.join(bad)}")
    if "variables" in config:
        from .variables import block_problems  # noqa: PLC0415
        if bad := block_problems(config["variables"]):
            raise Settings(f"pubrules: {CONFIG}'s variables block: {'; '.join(bad)}")
    # pubrules 0.43.2's go-live block is the service-needs block, with the same keys: sync
    # renames the key in pubrules.json, as the rest of it reads, and --check says it is stale.
    from .service_needs import OLD_BLOCK, renamed_block  # noqa: PLC0415
    renamed = OLD_BLOCK in config or bool(left and check)
    if OLD_BLOCK in config and check:
        print(f"pubrules: {CONFIG}'s {OLD_BLOCK} block is the service-needs block now; run `pubrules sync`, "
              f"which renames it", file=sys.stderr)
    elif OLD_BLOCK in config:
        (root / CONFIG).write_text(renamed_block((root / CONFIG).read_text(encoding="utf-8")), encoding="utf-8")
        print(f"updated  {CONFIG} ({OLD_BLOCK} is service-needs now)")
        config = read_config(root)
    if "service-needs" in config:
        from .service_needs import (
            block_problems as service_needs_problems,  # noqa: PLC0415
        )
        if bad := service_needs_problems(config["service-needs"]):
            raise Settings(f"pubrules: {CONFIG}'s service-needs block: {'; '.join(bad)}")
    deploy_failed = False
    if "deploy" in config:
        # pubsec and pubdeploy, whose types and walk a deploy block needs, in
        # deploy.providers, each the repository's own pin.
        from .providers import ensure  # noqa: PLC0415
        lines, deploy_failed = ensure(root, config, check)
        for line in lines:
            print(line, file=sys.stderr if check else sys.stdout)
        if lines and not check:
            config = read_config(root)
    # What the installed packages check and seed (pubdeploy's: the deploy
    # block's offline check, and the scheduled walk's caller).
    from .hooks import sync as sync_hooks  # noqa: PLC0415
    lines, hooks_failed = sync_hooks(root, config, check)
    deploy_failed = deploy_failed or hooks_failed
    for line in lines:
        print(line, file=sys.stderr if line.startswith(("pubrules:", "pubdeploy:")) else sys.stdout)
    lines, unpinned = pubtest_pin(root, check)
    deploy_failed = deploy_failed or unpinned
    for line in lines:
        print(line, file=sys.stderr if check else sys.stdout)
    lines, twice = pubdep_pin(root, check)
    deploy_failed = deploy_failed or twice
    for line in lines:
        print(line, file=sys.stderr if check else sys.stdout)
    kind = config["kind"]
    every = templates(kind)
    stale = []
    from .ci import (  # noqa: PLC0415
        INTEGRATIONS,
        declared,
        default_switch,
        leftovers,
        moved_triggers,
        review_licenses,
    )
    from .ci import generated as workflows
    from .security import DEPENDABOT_PATH, dependabot  # noqa: PLC0415
    owned = managed(kind)
    # A bitwarden block that names a project gets the managed with-secrets,
    # which reads it; that, a block pubsec's commands write or send from, or a
    # deploy block, gets ./pubsec.
    if WITH_SECRETS not in owned and bitwarden_block.needs_project(secrets):
        owned = [*owned, WITH_SECRETS]
        every = {**every, WITH_SECRETS: templates("service", ("service",))[WITH_SECRETS]}
    if PUBSEC not in owned and (WITH_SECRETS in owned or bitwarden_block.implies_pubsec(secrets)
                                or "deploy" in config):
        owned = [*owned, PUBSEC]
        every = {**every, PUBSEC: templates("service", ("service",))[PUBSEC]}
    if "deploy" in config:
        owned = [*owned, PUBDEPLOY]
        every = {**every, PUBDEPLOY: templates("deploy", ("deploy",))[PUBDEPLOY]}
    python = is_python(config, root)
    if python:
        python_templates = templates("utility", ("python",))
        owned = [*owned, PYTHON_MK]
        every = {**every, PYTHON_MK: python_templates[PYTHON_MK]}
        if not check and not (root / "Makefile").exists():
            (root / "Makefile").write_text(python_templates["Makefile"], encoding="utf-8")
            print("seeded   Makefile")
    from . import wheel  # noqa: PLC0415
    wheel_block, wheel_missing = wheel.block(config, root, python)
    if wheel_block is not None:
        if bad := wheel.problems(wheel_block, config, root):
            raise Settings(f"pubrules: {CONFIG}: {'; '.join(bad)}")
        if wheel_missing and check:
            print(f"pubrules: {CONFIG} has no wheel block, and pubrules writes {wheel.PATH} now; run `pubrules sync`, "
                  f"which adds {json.dumps(wheel_block)} as the wheel.yml here does", file=sys.stderr)
            renamed = True
        elif wheel_missing:
            (root / CONFIG).write_text(wheel.with_block((root / CONFIG).read_text(encoding="utf-8"), wheel_block),
                                       encoding="utf-8")
            print(f"updated  {CONFIG} (its wheel block, as the wheel.yml here did)")
            config = read_config(root)
    linted = lints(config)
    if linted:
        owned = [*owned, RUFF_CONFIG]
        every = {**every, RUFF_CONFIG: templates("lint", ("lint",))[RUFF_CONFIG]}
    filled = values(config, root, frozenset(owned) & {PUBSEC, PUBDEPLOY})
    wanted = [(path, render(every[path], filled)) for path in owned]
    wanted += workflows(config, root)
    from . import derived  # noqa: PLC0415
    if bad := derived.problems(config.get(derived.BLOCK, {})):
        raise Settings(f"pubrules: {CONFIG}: {'; '.join(bad)}")
    built = [d.path for d in derived.files(root, config) if d.built]
    from . import jobs  # noqa: PLC0415
    if bad := jobs.problems(config.get(jobs.BLOCK, {})) or jobs.stopped(config, root):
        raise Settings(f"pubrules: {CONFIG}: {'; '.join(bad)}")
    if wheel_block is not None:
        wanted.append((wheel.PATH, wheel.render(wheel_block, built, default_switch(config))))
    from . import crates  # noqa: PLC0415
    if (crates_block := crates.block(config)) is not None:
        if bad := crates.problems(crates_block, config, root):
            raise Settings(f"pubrules: {CONFIG}: {'; '.join(bad)}")
        wanted.append((crates.PATH, crates.render(crates_block, config.get("published"))))
    from .refs import owner, ref, release_commit  # noqa: PLC0415
    from .service_needs import CALLER, OLD_CALLER, caller, is_caller  # noqa: PLC0415
    if (service_needs := caller(config, owner(config), ref(__version__, release_commit()))) is not None:
        wanted.append((CALLER, service_needs))
    if (make_public := publishing.caller(config, owner(config), ref(__version__, release_commit()))) is not None:
        wanted.append((publishing.CALLER, make_public))
    elif (root / publishing.CALLER).is_file() and publishing.is_caller(
            (root / publishing.CALLER).read_text(encoding="utf-8")):
        print(f"pubrules: delete {publishing.CALLER}: {CONFIG} has no publishing block, so nothing is published",
              file=sys.stderr)
    from . import updates_report  # noqa: PLC0415
    wanted.append(updates_report.caller(root, owner(config)))
    if (generated := dependabot(config)) is not None:
        wanted.append((DEPENDABOT_PATH, generated))
    # The go-live workflow pubrules 0.43.2 wrote is the service-needs workflow now: sync takes it
    # away below, and what names it (integrations.json, the review's exceptions) forgets it now.
    old = root / OLD_CALLER
    gone = frozenset({OLD_CALLER} if old.is_file() and is_caller(old.read_text(encoding="utf-8")) else ())
    # The per-event workflows an earlier pubrules wrote, which ci.yml replaces: sync removes them below.
    replaced_ci = leftovers(config, root)
    if (integrations := declared(root, wanted, gone | frozenset(replaced_ci))) is not None:
        wanted.append(integrations)
    if (licenses := review_licenses(config, root, wanted, gone | frozenset(replaced_ci))) is not None:
        wanted.append(licenses)
    # The repository's own workflows that ran after main.yml run after ci.yml now.
    after_main = moved_triggers(config, root)
    wanted += after_main
    replaced = []
    if service_needs is None and (root / CALLER).is_file() and is_caller((root / CALLER).read_text(encoding="utf-8")):
        replaced.append(CALLER)
    if gone:
        if check:
            print(f"pubrules: {OLD_CALLER} is the service-needs workflow now; run `pubrules sync`, which removes it",
                  file=sys.stderr)
            stale.append(OLD_CALLER)
        else:
            old.unlink()
            print(f"removed  {OLD_CALLER} (now {CALLER})")
    for path in replaced_ci:
        if check:
            print(f"pubrules: {path} is written by an earlier pubrules; ci.yml runs its jobs now: "
                  "run `pubrules sync`, which removes it", file=sys.stderr)
            stale.append(path)
        else:
            (root / path).unlink()
            print(f"removed  {path} (ci.yml runs its jobs now)")
    from .ignores import GITIGNORE, REQUIRED, heal, missing  # noqa: PLC0415
    unignored = missing(root) if check else heal(root)
    if unignored and not check:
        print(f"updated  {GITIGNORE} (now ignores {', '.join(unignored)})")
    from .ignores import heal_built, unignored_built  # noqa: PLC0415
    for path in unignored_built(root, built) if check else heal_built(root, built):
        if check:
            print(f"pubrules: {GITIGNORE} does not ignore {path}, which builds make (pubrules.json derived): "
                  "run `pubrules sync`", file=sys.stderr)
            stale.append(GITIGNORE)
        else:
            print(f"updated  {GITIGNORE} (now ignores {path}, which builds make)")
    for path in derived.tracked(root, built):
        if check:
            print(f"pubrules: {path} is built (pubrules.json derived), but the commit carries it: "
                  "run `pubrules sync`, which stops tracking it", file=sys.stderr)
            stale.append(path)
        else:
            subprocess.run(["git", "rm", "--cached", "--quiet", "--", path], cwd=root, check=True)
            print(f"untracked {path} (builds make it now)")
    from . import built_sums  # noqa: PLC0415
    if built_sums.undeclared(root, built):
        if check:
            print(f"pubrules: {built_sums.RELEASE} does not record the files builds make (pubrules.json derived): "
                  f"run `pubrules sync`, which adds the security fact \"{built_sums.NAME}\"", file=sys.stderr)
            stale.append(built_sums.RELEASE)
        else:
            built_sums.declare(root)
            print(f"updated  {built_sums.RELEASE} (a release records the files builds make)")
    for path, want in wanted:
        target = root / path
        have = target.read_text(encoding="utf-8") if target.exists() else None
        if have == want:
            continue
        stale.append(path)
        if not check:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(want, encoding="utf-8")
            if path in EXECUTABLE:
                target.chmod(0o755)
            print(f"updated  {path}")
    # The generated sections of SECURITY.md and the READMEs, which ci.yml above is one source of (pages.py).
    from . import pages  # noqa: PLC0415
    page_lines, pages_bad = pages.run(root, config, check=check)
    for line in page_lines:
        print(line, file=sys.stderr if line.startswith("pubrules:") else sys.stdout)
    lock = root / LOCK
    lock_stale = lock.exists() and not re.search(rf"^pubrules=={re.escape(__version__)}\b",
                                                 lock.read_text(encoding="utf-8"), re.M)
    # The lint job runs the Ruff requirements-pubrules.txt pins, from the lock.
    ruff_stale = linted and lock.exists() and not re.search(rf"^ruff=={re.escape(RUFF)}\b",
                                                            lock.read_text(encoding="utf-8"), re.M)
    # The functional job runs the pubdep requirements-pubrules.txt pins, from the lock.
    pubdep_stale = (pins_pubdep(root) and lock.exists()
                    and not re.search(rf"^pubdep=={re.escape(PUBDEP)}\b", lock.read_text(encoding="utf-8"), re.M))
    for path in replaced:
        print(f"pubrules: delete {path}: pubrules.json has no deploy block, so it has no needs to check",
              file=sys.stderr)
    if check:
        for path in stale:
            held = root / path
            if path == WITH_SECRETS and held.is_file() and "Managed by pubrules" not in held.read_text(
                    encoding="utf-8", errors="replace"):
                print(f"pubrules: {path} differs from pubrules {__version__}'s: it is an older script, which does not "
                      f"say which Bitwarden project it read (PUBRULES_SECRETS_PROJECT), so pubdeploy finds every bitwarden.* need "
                      f"unknown through it; run `pubrules sync`, which writes the managed one", file=sys.stderr)
                continue
            if path == OLD_CALLER or path in replaced_ci:
                continue  # said above
            if path in dict(after_main):
                print(f"pubrules: {path} runs after the workflow named main, main.yml, which ci.yml (named ci) "
                      "replaces; run `pubrules sync`, which moves its trigger to ci", file=sys.stderr)
                continue
            if path == INTEGRATIONS:
                print(f"pubrules: {path} doesn't declare what the files pubrules writes use (the "
                      f"sonar job's token, or pubrules.json's bitwarden block for Bitwarden); run `pubrules sync`",
                      file=sys.stderr)
                continue
            print(f"pubrules: {path} differs from pubrules {__version__}'s; run `pubrules sync`",
                  file=sys.stderr)
        for name in unignored:
            print(f"pubrules: {GITIGNORE} doesn't ignore {name}. {REQUIRED[name]} "
                  f"Run `pubrules sync`, which adds it.", file=sys.stderr)
        if lock_stale:
            print(f"pubrules: {LOCK} does not pin pubrules {__version__}; run `pubrules lock`",
                  file=sys.stderr)
        if ruff_stale:
            print(f"pubrules: {LOCK} does not pin ruff {RUFF}, which the lint job runs; run `pubrules lock`",
                  file=sys.stderr)
        if pubdep_stale:
            print(f"pubrules: {LOCK} does not pin pubdep {PUBDEP}, which requirements-pubrules.txt pins; "
                  "run `pubrules lock`", file=sys.stderr)
        from .refs import branch_pins, release_commit, stale_pins  # noqa: PLC0415
        actions, unversioned = stale_pins(root, __version__, release_commit())
        for use in branch_pins(root):
            print(f"pubrules: warning: {use}", file=sys.stderr)
        for problem in actions:
            print(f"pubrules: {problem}", file=sys.stderr)
        for use in unversioned:
            print(f"pubrules: {use} names no pubrules version, so `pubrules bump` leaves it as it is",
                  file=sys.stderr)
        unreported = unreported_checks(root, config)
        python_bad = (python_checks(root) if python else []) + (lint_checks(root) if linted else [])
        from .releases import unhashed_wheels  # noqa: PLC0415
        unhashed = unhashed_wheels(root)
        for pin in unhashed:
            print(f"pubrules: {pin} has no #sha256=, so pip installs whatever that URL serves; run "
                  "`pubrules pins`, which adds the wheel's", file=sys.stderr)
        from .gherkin import run as gherkin  # noqa: PLC0415
        gherkin_lines, gherkin_bad = gherkin(root, config)
        for problem in gherkin_bad:
            print(f"pubrules: {problem}", file=sys.stderr)
        from .ci import literal_runners  # noqa: PLC0415
        literal = literal_runners(root, config, {path for path, _ in wanted})
        for problem in literal:
            print(f"pubrules: {problem}", file=sys.stderr)
        # A locked copy below the advisory floors the nightly copied in (floors.py).
        from .floors import sync_problems as floor_problems  # noqa: PLC0415
        floored = floor_problems(root)
        for problem in floored:
            print(f"pubrules: {problem}", file=sys.stderr)
        from .environments import unnamed_requires  # noqa: PLC0415
        unnamed = unnamed_requires(root)
        for problem in unnamed:
            print(f"pubrules: {problem}", file=sys.stderr)
        if (stale or lock_stale or ruff_stale or pubdep_stale or replaced or actions or unignored or deploy_failed or unreported or renamed
                or python_bad or gherkin_bad or literal or unnamed or floored or unhashed or pages_bad):
            return 1
        print(f"in step with pubrules {__version__}")
        for line in gherkin_lines:
            if line.startswith("open exception"):
                print(line)
        if kind == "rust":
            if not (root / "Cargo.toml").exists():
                print("no Cargo.toml yet: the standard's checks wait for a crate")
                return 0
            return conform(root)
        return 0
    unreported = unreported_checks(root, config)
    python_bad = (python_checks(root) if python else []) + (lint_checks(root) if linted else [])
    if not stale and not unignored and not unreported and not python_bad and not page_lines:
        print(f"already in step with pubrules {__version__}")
    if lock_stale:
        print(f"now run `pubrules lock`: {LOCK} pins another pubrules")
    elif ruff_stale:
        print(f"now run `pubrules lock`: {LOCK} does not pin ruff {RUFF}, which the lint job runs")
    elif pubdep_stale:
        print(f"now run `pubrules lock`: {LOCK} does not pin pubdep {PUBDEP}, which requirements-pubrules.txt pins")
    return 1 if unreported or python_bad or pages_bad else 0


def python_checks(root: Path) -> list[str]:
    """python_problems, each printed."""
    problems = python_problems(root)
    for problem in problems:
        print(f"pubrules: {problem}", file=sys.stderr)
    return problems


def lint_checks(root: Path) -> list[str]:
    """lint_problems, each printed."""
    problems = lint_problems(root)
    for problem in problems:
        print(f"pubrules: {problem}", file=sys.stderr)
    return problems


def unreported_checks(root: Path, config: dict) -> list[str]:
    """The checks pubrules.json's protect block requires that none of the
    repository's workflows, as sync leaves them, reports where the ruleset
    waits for them; each is printed."""
    if "protect" not in config:
        return []
    from .protect import entry, unreported  # noqa: PLC0415
    protected = entry("", config, CONFIG)
    missing = unreported(root, protected["checks"], protected["queue"])
    for problem in missing:
        print(f"pubrules: {CONFIG}'s protect.checks: {problem}", file=sys.stderr)
    return missing


# The repository's own pin of pubtest, in its tests/requirements.txt: by its
# PyPI name, pubtestrules (PyPI's "pubtest" is another project), which the
# nightly moves. requirements-pubrules.txt names the floor.
PUBTEST_PIN = re.compile(r"^pubtestrules==(?P<version>[0-9]+\.[0-9]+\.[0-9]+)[ \t]*$", re.M)


# The pin pubrules 0.48.0 and before wrote: pubtest's release wheel, named
# pubtest or pubtestrules. sync pins the same release by name instead.
PUBTEST_WHEEL = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*\s*@\s*https://github\.com/[A-Za-z0-9-]+/pubtest/"
                           r"releases/download/v(?P<version>[0-9][^/\s]*)/[A-Za-z0-9_.]+-[^/\s]+\.whl", re.M)


# The line sync writes above the pubtest pin.
PUBTEST_COMMENT = "# The steps and plugin the suite runs with; the nightly moves the pin.\n"


FLOOR_LINE = re.compile(r"^#[ \t]*pubtest floor:[ \t]*(?P<version>[0-9]+\.[0-9]+\.[0-9]+)[ \t]*$", re.M)


def floor_in(text: str) -> str:
    """The pubtest floor a requirements-pubrules.txt template names on its
    `# pubtest floor: X.Y.Z` line. Exits, naming the line it wants, when the
    template has none, or more than one: a pubrules built so is broken, and
    sync must not guess which pubtest its steps need."""
    found = FLOOR_LINE.findall(text)
    if len(found) != 1:
        raise Settings("pubrules: this pubrules' requirements-pubrules.txt template must name the pubtest floor on "
                       f"one line `# pubtest floor: X.Y.Z`, and names {len(found) or 'no'} such line"
                       f"{'s' if len(found) > 1 else ''}; this pubrules is broken, so sync does not guess")
    return found[0]


def pubtest_floor() -> str:
    """The least pubtest this pubrules' steps need, as its
    requirements-pubrules.txt says (`# pubtest floor: X.Y.Z`, written out as
    `pubtestrules>=X.Y.Z`)."""
    return floor_in((resources.files("pubrules") / "templates" / "common" / "tests" / "requirements-pubrules.txt"
                     ).read_text(encoding="utf-8"))


def pubtest_requirement(root: Path | None) -> str:
    """requirements-pubrules.txt's pubtest line: the floor, by its PyPI name;
    none in pubtest's own repository, whose suite runs on its checkout."""
    return "" if root is not None and is_pubtest(root) else f"pubtestrules>={pubtest_floor()}\n"


def is_pubtest(root: Path) -> bool:
    """Whether the repository is pubtest itself: its pyproject.toml registers
    the pubtest pytest plugin. Its suite runs on its own checkout, installed
    editable, so it pins no released pubtest."""
    import tomllib  # noqa: PLC0415
    try:
        project = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8")).get("project", {})
    except (OSError, ValueError):
        return False
    return "pubtest" in project.get("entry-points", {}).get("pytest11", {})


def pubtest_pin(root: Path, check: bool) -> tuple[list[str], bool]:
    """tests/requirements.txt pins pubtest by name, `pubtestrules==X`: `sync`
    writes the release a wheel pin of an older pubrules names, else the one
    tests/requirements.lock has, else the release state's or latest release;
    whichever it takes, one below the floor requirements-pubrules.txt takes
    is raised to the floor. A prerelease (`0.5.0rc1`) in the lock or a wheel
    pin is not a release sync pins: it is passed over for the release
    state's or latest release, never read as the release it precedes.
    `--check` fails instead. Lines to print, and whether that fails."""
    path = root / REQUIREMENTS
    if not path.is_file() or is_pubtest(root):
        return [], False
    text = path.read_text(encoding="utf-8")
    floor = pubtest_floor()
    given = PUBTEST_PIN.search(text)
    if given and _release(given["version"]) >= _release(floor):
        return [], False
    old = PUBTEST_WHEEL.search(text)
    if check:
        if given:
            return [f"pubrules: {REQUIREMENTS} pins a pubtest older than the {floor} pubrules' "
                    f"steps need; run `pubrules sync`, which pins the latest release"], True
        if old:
            return [f"pubrules: {REQUIREMENTS} pins pubtest by its release wheel; it is pinned by its PyPI "
                    f"name now (`pubtestrules==X`); run `pubrules sync`, which pins the same release"], True
        return [f"pubrules: {REQUIREMENTS} does not pin pubtest (`pubtestrules==X`); run `pubrules sync`, "
                f"which pins the one {LOCK.name} has, or the latest release"], True
    # Each pin there is dropped, and the release it names pinned again below.
    held = (given or old)["version"] if given or old else None
    text = "".join(line for line in text.splitlines(keepends=True)
                   if line != PUBTEST_COMMENT and not PUBTEST_PIN.match(line) and not PUBTEST_WHEEL.match(line))
    if held is None:
        lock = root / LOCK
        locked = lock.read_text(encoding="utf-8") if lock.is_file() else ""
        # The whole version, up to the lock's ` \` or the line's end: a
        # prerelease (0.5.0rc1) is no X.Y.Z, so the release state's or latest is pinned.
        found = (re.search(r"^pubtestrules==([0-9][^\s;\\]*)", locked, re.M)
                 or PUBTEST_WHEEL.search(locked))
        held = found[1] if found else None
    if held is None or not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", held):
        from .releases import version  # noqa: PLC0415
        held = version("pubtest")
    if _release(held) < _release(floor):
        held = floor
    pin = f"{PUBTEST_COMMENT}pubtestrules=={held}\n"
    included = re.search(r"^-r requirements-pubrules\.txt$", text, re.M)
    at = included.start() if included else len(text)
    path.write_text(text[:at] + ("" if text[:at].endswith("\n") or not at else "\n") + pin + text[at:],
                    encoding="utf-8")
    return [f"updated  {REQUIREMENTS} (pubtest: {held})"], False


def pubdep_requirement(root: Path | None) -> str:
    """The pubdep requirements-pubrules.txt pins, with what runs it there."""
    if root is None or not pins_pubdep(root):
        return ""
    return PUBDEP_RUST_REQUIREMENT if reads_crates(root) else PUBDEP_REQUIREMENT


def pubdep_pin(root: Path, check: bool) -> tuple[list[str], bool]:
    """Where requirements-pubrules.txt pins pubdep, tests/requirements.txt,
    which includes it, pins none of its own: `sync` takes the line out, with
    the comment above it from the first line that names pubdep. `--check` fails instead.
    Lines to print, and whether that fails."""
    path = root / REQUIREMENTS
    if not path.is_file() or not pins_pubdep(root):
        return [], False
    lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
    at = next((n for n, line in enumerate(lines) if PUBDEP_PIN.match(line)), None)
    # Without the include, its own pin is the only one there is.
    if at is None or not any(line.strip() == "-r requirements-pubrules.txt" for line in lines):
        return [], False
    if check:
        return [f"pubrules: {REQUIREMENTS} pins pubdep, which requirements-pubrules.txt pins now; run "
                f"`pubrules sync`, which takes the line out"], True
    above = at
    while above and lines[above - 1].startswith("#"):
        above -= 1
    # A line about the file, such as its header, can stand right above too.
    above = next((n for n in range(above, at) if "pubdep" in lines[n]), at)
    path.write_text("".join(lines[:above] + lines[at + 1:]), encoding="utf-8")
    return [f"updated  {REQUIREMENTS} (pubdep: requirements-pubrules.txt pins it)"], False


def conform(root: Path) -> int:
    """The standard's file and setting checks, and the declared exceptions."""
    from . import conform as checks
    config = read_config(root)
    if config["kind"] != "rust":
        raise Settings("pubrules: conform checks the Rust crate standard; this is not a Rust repository")
    lines, problems = checks.run(root, config)
    for problem in problems:
        print(f"pubrules: {problem}", file=sys.stderr)
    if problems:
        return 1
    print("\n".join(lines))
    return 0


def required(root: Path, github_output: bool, event: str = "", head_ref: str = "",
             changed_file: str | None = None) -> int:
    """The make targets each rust-ci.yml job must run here, from the standard.

    Given the event, the pull request's branch and the files it changes, a
    pull request that touches no code skips fuzz and cross, and says
    slow=false."""
    from . import conform as checks
    from . import standard
    config = read_config(root)
    if config["kind"] != "rust":
        raise Settings("pubrules: required checks come from the Rust crate standard; this is not a Rust repository")
    rules = standard.load()
    waived, _, _ = checks.exceptions(config, {r["id"] for r in rules["rules"]})
    plan = standard.required(rules, standard.has_library(root), frozenset(waived))
    changed = None
    if changed_file is not None:
        from .paths import confined
        listed = confined(changed_file, "the --changed-files file")
        changed = [line.strip() for line in listed.read_text(encoding="utf-8").splitlines()
                   if line.strip()]
    reason = standard.skip_slow(event, head_ref, changed)
    if reason:
        plan["targets"]["fuzz"] = []
        plan["jobs"] = [j for j in plan["jobs"] if j not in standard.SLOW_JOBS]
    lines = [f"{job}={' '.join(targets)}" for job, targets in plan["targets"].items()]
    lines += [f"{job}_job={'true' if job in plan['jobs'] else 'false'}"
              for job in sorted(standard.WORKFLOW_JOBS)]
    # Whether this change can change what the slow jobs test: the generated
    # CI's fuzz and cross jobs read it, and pass at once when it is false.
    lines.append(f"slow={'false' if reason else 'true'}")
    if reason:
        print(f"pubrules: {reason}", file=sys.stderr)
    if github_output:
        path = os.environ.get("GITHUB_OUTPUT")
        if not path:
            raise Settings("pubrules: --github-output needs GITHUB_OUTPUT set, as in a GitHub Actions step")
        with open(path, "a", encoding="utf-8") as out:
            out.write("\n".join(lines) + "\n")
    print("\n".join(lines))
    return 0


def bump(root: Path) -> int:
    """Move this repository to this pubrules: managed files, lock, workflow pins."""
    # What installed packages move (pubdeploy's: deploy.providers, and the
    # uses of its workflows), before sync writes the launchers from them.
    from .hooks import bump as bump_hooks  # noqa: PLC0415
    from .locking import lock  # noqa: PLC0415
    for line in bump_hooks(root):
        print(line)
    before = pinned_package(root)
    sync(root, check=False)
    lock(root)
    # A rule this pubrules brings that the repository fails is waived, for a
    # while, by the move that brings it.
    from .gherkin import grandfather  # noqa: PLC0415
    for line in grandfather(root, *(before or (None, None))):
        print(line)
    from .ci import BY_TAG  # noqa: PLC0415
    commit, calls = release_commit(), owner_of(root)
    for path in sorted((root / ".github" / "workflows").glob("*.y*ml")):
        text = path.read_text(encoding="utf-8")
        # The callers of the releases' workflows move by tag, which the engine checks (ci.BY_TAG).
        new = repin(PUBRULES_PIN, text, calls, __version__, commit,
                    by_tag=lambda m: m["name"] in BY_TAG)
        if new != text:
            path.write_text(new, encoding="utf-8")
            print(f"updated  {path.relative_to(root)} (pubrules@{ref(__version__, commit)})")
    for use in stale_pins(root, __version__, commit)[1]:
        print(f"left     {use}: it names no pubrules version; pin it "
              f"@{ref(__version__, commit)} for `pubrules bump` to move it")
    print(f"bumped to pubrules {__version__}; run `make check`, record nothing (no code "
          f"changed), and open the pull request")
    return 0
