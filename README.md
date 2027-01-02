# pubrules

The testing and quality setup every package shares:
- the pin of pubtest, the pytest-bdd plugin and Gherkin steps every suite loads;
- the files each repository must hold, kept in step by a command;
- reusable CI workflows;
- the Rust crate standard, with a Claude Code agent that audits crates
  against it.

Every package tests its behaviour the same way: Gherkin feature files, run
by pytest-bdd (or cucumber-js and quickpickle in Node), with pubtest's steps,
driving the built program as a user would. pubrules is that setup, written once.

## Installing

<!-- pubrules:begin install -->

From PyPI:

```sh
pip install pubrules
```

It installs the command `pubrules`.

<!-- pubrules:end install -->

## The steps: pubtest

The pytest plugin and the Gherkin steps every suite loads are
[pubtest](https://github.com/Sustenaut/pubtest)'s: one grammar
([GRAMMAR.md](https://github.com/Sustenaut/pubtest/blob/main/GRAMMAR.md)), a
pytest-bdd plugin and an npm package for cucumber-js and quickpickle, on PyPI as
`pubtestrules` (PyPI's `pubtest` is another project; the package imported is still
`pubtest`). The managed `tests/requirements-pubrules.txt` names the oldest pubtest whose
steps pubrules' own files use (`pubtestrules>=X`, which `sync --check` holds the pin to)
and pins pubrules itself by name (`pubrules==X`), and each repository's
`tests/requirements.txt` pins `pubtestrules==X`, which its lock holds with every
published hash and the nightly moves to the newest release on PyPI (or the PyPI
mirror, `mirror.pypi`), so a pubtest release needs no pubrules release. `pubrules sync`
pins the one the lock has where `tests/requirements.txt` pins none (`sync --check`
fails), and pins by name the release a wheel pin of pubrules 0.48.0 and before
names; `pubrules lock` refuses any package named `pubtest`. So every suite gets `ctx`, `binary(name)`, `run(...)`, the tag markers and the steps
(`it succeeds`, `it prints "…"`, `the result is "V"`, the files, stand-ins, HTTP and
secrets steps) without writing them. pubrules carried the plugin itself until 0.42.0;
a suite that imported `pubrules.plugin` imports `pubtest.core` instead.

## Other packages' releases

pubrules holds no version of pubrel, pubtest, pubsec or pubdeploy. Each
repository pins them: pubrel in `ci.release.pubrel` (or the release workflow
sync wrote), pubtest in `tests/requirements.txt`, pubsec and pubdeploy in
`deploy.providers` (or the launcher sync wrote). The nightly moves each to
its latest release, as it moves any other pin. Only where a repository has
no pin yet (`pubrules new`, `pubrules init`, a launcher written for the
first time) is one read: from the release-state file `PUBRULES_RELEASES`
names, when its `releases` block lists the package, otherwise from the
package's latest GitHub release. The file's `latest` block, such as
`{"OWNER/REPO": {"version": "1.2.3", "commit": "..."}}`, answers for
GitHub when `pubrules pins` moves the pin of another repository's workflow.

pubdep is the exception: pubrules holds its version, and
`tests/requirements-pubrules.txt` pins it where pyproject.toml has a
`[tool.pubdep]` table (a cublets record to check) or Cargo.toml a
`[workspace.metadata.pubdep]` one (`make rules`, and pubrel's calculated
changes). So `tests/requirements.txt` pins none of its own there: `pubrules
sync` takes the line out, and `sync --check` fails on one. pubdep's own
repository gets no pin.

```json
{"releases": {"pubrel": "0.8.0", "pubtest": "0.2.2",
              "pubsec": {"version": "0.3.0", "sha256": "…"}}}
```

A version alone, or with its wheel's sha256 (without it, the wheel is
fetched and hashed). With neither, the command stops and says so.

## The commands

`./pubrules --help` lists the commands, `./pubrules COMMAND --help` says what one does, and `pubrules --describe`
prints them all as JSON, each with who it is for. They follow
[pubcli](https://github.com/Sustenaut/pubcli)'s rules:

- A command that changes something others share (`protect`, `service-needs`,
  most `label-release` steps) or costs money (`audit-draft`) asks first. With
  no terminal to ask on it stops with 77, unless it has `--yes`; `--dry-run`
  shows what it would do.
- The exit code says what went wrong: 1 a check found something, 2 the
  command's own words, 65 a file that is wrong, 66 one that is missing, 69 a
  service that didn't answer, 77 no permission or no answer, 78 pubrules.json or
  the pinned pubrules, and 70 a bug in pubrules.

## Keeping the files in step

```sh
pubrules init --kind=rust --bin=pub   # or --kind=utility, --kind=service --project=NAME, or --kind=content
pubrules lock                         # pin tests/requirements.txt, with hashes
pubrules lock --take NAME             # the same, taking NAME's newest version however new it is
pubrules sync --check                 # CI: fail if a managed file drifted
pubrules sync                         # after bumping pubrules: rewrite them
```

A repository is one of four kinds, named in `pubrules.json`:

| Kind | What it is |
|---|---|
| `rust` | A released Rust package, held to the Rust crate standard (below) |
| `utility` | A released tool or library in any language, or several, without the Rust package's extra checks |
| `service` | A repository that deploys rather than releases, and runs its secret-needing commands through `./with-secrets` (below) |
| `content` | An authored-content repository, private: pubrules neither releases nor deploys it; its own tooling builds and checks it through the ci tests job (below) |

The kind `python` (before 0.10.0) and `python-utility` (0.10.0) are now
`utility`: a package's language doesn't decide its kind. `sync` says so
when `pubrules.json` still names an old one.

Files are **managed**, owned by pubrules and rewritten by `sync`, or
**seeded**, written once by `init` and the repository's own after that.

- **Managed:** `tests/requirements-pubrules.txt` (the shared pins and the pubrules wheel), `pubrules` (below), and `AGENTS.md`, the working rules agents and people follow in every repository, starting with when a pull request is draft (below). For a Rust package, also `pubrules.mk`, `rust-toolchain.toml`, and the crate standard with its agent (below); its `make links`, `make rules` and `make retest` do what a Python package's do (next), on programs built with the compiler's coverage, and need a pubtestrules later than 0.8.10 and a pubdep later than 0.1.2. For a Python package (a utility whose CI is Python's), `pubrules-python.mk`: the make targets every Python package shares (`venv`, `functional`, `links`, `rules`, `retest`, `lint`, `fmt`, `lock`, `sync-check`, `wheel`, `clean`, `help`), with the suite on every core (`PYTEST_ARGS ?= -n auto`) and its coverage in `coverage/coverage.xml`. `make links` runs the suite traced and links each function to its tests (pubtest's README, "Links"), `make retest` then runs the tests of what changed since, and `make rules` holds each rule's id against that run (pubdep's README, "Rules"); they need pubtestrules 0.8.9 or later, and `rules` a pubdep later than 0.1.0. Set `PYTEST_ARGS`, `FUNCTIONAL_ENV` (variables the suite needs, such as `PYTHONPATH=$(CURDIR)/src`) or `EDITABLE` (what `venv` installs editable; empty for nothing) in the Makefile, before the include. `sync --check` fails until the Makefile includes it and `pyproject.toml`'s `[tool.coverage.run]` sets `patch = ["subprocess"]` and `parallel = true`, so the coverage of xdist's workers and of the programs the suite starts is combined. For a service, `with-secrets`. For a Python package or a service whose ci block gives a `lint` command, `pubrules-ruff.toml`, the Python standard (below). A content repository has the common files only.
- **Seeded:** `tests/requirements.txt` (includes the managed one), `tests/pytest.ini`, `.github/workflows/ci.yml`, for a Rust package a `Makefile` that includes `pubrules.mk` (for a Python package, one that includes `pubrules-python.mk` and adds `check`), and for a service a `bitwarden` block in `pubrules.json`.
- **Healed:** `.gitignore` is the repository's own, but it must ignore `.env`, where local tools read secrets (`./with-secrets` its Bitwarden token), `.venv`, and `/coverage/` and `.coverage`, which the suites write. `init` and `sync` append what's missing, with a comment above it, and leave the rest of the file as it is; `sync --check` fails until it's there. A pattern that already covers a name, such as `/.env` or `.env*`, counts, and a later `!.env` takes it back.

Extensions go in the seeded files, so nothing managed is ever edited by
hand. `sync --check` also fails when `tests/requirements.lock` pins another
pubrules, and in a Rust repository it runs `pubrules conform` (below).

Run as any release but the one `tests/requirements.lock` pins, pubrules
refuses the commands that judge or write the repository by its standard
(`sync`, `lock`, `supply-chain`, `doc-coverage`, `required`, `conform`,
`gherkin`, `jobs`, `derived`, `pages`, `audit`, `audit-prepare`, `audit-draft`, `record`) and says to run `make venv`, use `./pubrules`, or, when
it is the newer one, `pubrules bump`. `PUBRULES_ANY_VERSION=1` runs it anyway.
In a Rust repository, each `pubrules.mk` target that runs a tool from `.venv`
rebuilds `.venv` first when the lock has changed since `make venv` last
ran, so a moved pin never runs the old pubrules.
Its `functional` and `coverage` run the Gherkin suite on every core
(`PYTEST_ARGS ?= -n auto`, pytest-xdist, which the shared requirements
pin); `PYTEST_ARGS =` in the Makefile runs it on one. pubrules' own
`make functional` does the same.

**`./pubrules`** runs the pubrules this repository pins, whichever (if any) is
installed: `./pubrules sync --check`. It
runs `uvx` on that release's wheel, which uv fetches once and caches, in
the repository's root, from whichever directory it is called. Without uv
it says how to install it. It is managed, so `pubrules sync` moves it with
the rest when a repository moves to a new pubrules.

## Services: `./with-secrets` and `service-ci.yml`

A service runs every command that needs a secret through `./with-secrets`,
which reads the Bitwarden project `pubrules.json`'s `bitwarden` block names,
and runs the command with the secrets in its environment only:

```sh
./with-secrets terraform plan
./with-secrets scripts/setup-backup.sh
```

That script, managed in every repository whose `bitwarden` block names a
`project`, is one line: `./pubsec run --cwd "$PWD" -- COMMAND`. Holding a secret's value is
[pubsec](https://github.com/Sustenaut/pubsec)'s, not pubrules', so `pubrules
sync` writes `./pubsec` beside it, which runs the repository's pubsec
(`deploy.providers`' entry, or where a repository has no deploy block the one
`./pubsec` already fetches, which the nightly moves to pubsec's latest release), its wheel checked against its sha256 on every run. pubsec's README, "The
`bitwarden` block" and "Services: ./with-secrets", explains the block and
`pubsec run`.

### The `bitwarden` block

Everything a repository says about Bitwarden is in one block of
`pubrules.json`, and never a value: Bitwarden names and project ids only.
pubsec owns the block and its version (pubsec's README, "The `bitwarden`
block"); `pubrules sync --check` refuses one it can't use, or a value in it
that looks like a secret.

```json
"bitwarden": {
  "version": 1,
  "project": "Sustenaut",
  "signing_keys": [{"path": "corpus/.publet/signing.key", "project": "Pub", "name": "pub-signing-key-example"}],
  "github_app": {"id": {"from": "some-app-id", "to": "SOME_APP_ID"}, "...": "..."},
  "to_github": [{"from": "some-token", "to": "SOME_TOKEN", "kind": "secret"}]
}
```

| In the block | `pubrules sync` writes |
|---|---|
| `project` | `./with-secrets` and `./pubsec`: a command reads secrets with the read-only machine token |
| `signing_keys`, `github_app`, `to_github` or `org_secrets` alone | `./pubsec`: its commands ask for their own write token |

A `pubtest` block that records cassettes (`"cassettes": true`) needs
`project`, since `pubtest record-branch` runs the suite through
`./with-secrets` for the recorder app's credentials. `pubrules init
--kind=service --project=NAME` seeds the block.

Earlier releases kept these in `with-secrets.json` and in top-level
`signing_keys`, `github_app`, `secrets` and `org_secrets` blocks. `pubrules
sync` moves them into the block (`secrets` becomes `to_github`, and each
`signing_keys` entry `{path, project, name}`), deletes `with-secrets.json`,
and moves a Bitwarden use in `integrations.json` from `with-secrets` or
`with-secrets.json` to `pubrules.json`, where the integrations scan finds
the block. `sync --check` fails while any of them is left. The move and the
new `./pubsec` pin land in the same change, since pubsec reads only the
block.

`service-ci.yml` is a service's CI: `pubrules sync --check` and shellcheck,
`terraform fmt`, `init -backend=false` and `validate` when `terraform-dir`
is given, the repository's own tests when `test` is, and SonarQube Cloud's
scan (below). No job but the scan has secrets. Its `passed` job is the one check a ruleset would require; private
repositories on GitHub Free have no rulesets, so there it is a summary.

### The `publishing` block

A repository that makes signed records public (publet's `pub make-public`) says so in
a `publishing` block. publet owns the block and its version; pubrules checks its shape
(`version` 1; `tenants`, one private storage tenant where the records are and one
public one where they are published; `publishers`, the key objects that may sign a
`published` record; and optionally `list`, `carried`, `objects`, `blobs` and
`elsewhere`), and that the deploy block declares both tenants as `storage.tenant` needs
with the same `private` flag, the private one read by the copy workflow and the public
one written by it alone, so pubdeploy's walk compares them with storage's tenants.json.

`pubrules sync` then writes `.github/workflows/make-public.yml`, which calls this
release's `job-make-public.yml`: on a pull request that changes the list, it checks
the list from the checkout (`pub make-public --verify`) and looks up in the public
tenants the links the list does not settle (`integrations make-public check`); on
main, it checks again and copies what the list publishes from the private tenant to
the public one, the published record last (`integrations make-public copy`). Storage
knows the copy as `github:OWNER/NAME/.github/workflows/make-public.yml@refs/heads/main`.
Without the block, `sync --check` asks for a workflow it wrote to be deleted.

### Sending secrets to a repository

The `bitwarden` block's `github_app` and `to_github` name the values a
repository needs from Bitwarden and where each goes on GitHub, and `pubrules
sync --check` refuses one it can't use. An app has its `id`,
`installation_id` and `key`, and may have its `client_id`, a variable, which
`actions/create-github-app-token` takes as `client-id` in place of the
deprecated `app-id`: a value that starts `Iv`. Sending them is pubsec's:
`./with-secrets ./pubsec app-secrets [--check]` (pubsec's README, "Sending
secrets to a repository").

### Creating a GitHub App

`./pubsec github-app create MANIFEST` makes an app with GitHub's manifest
flow and puts its three values in Bitwarden, where `./pubsec app-secrets`
finds them (pubsec's README, "Creating a GitHub App").

### Making a service account key

`./pubsec service-account-key create` makes a Google Cloud service account
key and writes it to Bitwarden from memory (pubsec's README, "Making a
service account key").

## Content repositories

A content repository holds authored information, documents or data, and is
private. pubrules neither releases nor deploys it: it has no release, no
release tags and no secrets wrapper, and any versioning of what it holds is
its own tooling's, never pubrules' or pubrel's. What that looks like depends
on the content: one body of content with no versions, or a monorepo of
content projects, each versioned on its own (as publets are, each a version
of its project). pubrules sees one repository either way, and its CI runs
whatever checks the content's tooling gives it. The line between them:
pubrules, the packages split off it and pubrel converge and version code,
configuration and state; the content's own publet packages manage the
content itself, its versioning, publication and state. `pubrules init --kind=content`
writes the common managed files only (`./pubrules`, `AGENTS.md`,
`tests/requirements-pubrules.txt`, `tests/install-lock`) and the seeded test
files, and needs no `--project`.

- **CI:** `checks` (the managed files in step, and shellcheck on the
  repository's `**/*.sh` unless `with` gives `shellcheck`) and, when `with`
  gives a `test`, `tests`, which runs the checks the repository's own tooling
  makes, after `setup`. There is no scan: SonarQube Cloud has no code to
  analyse, and does not analyse a private repository for free. A `release`
  in the ci block stops sync.
- **Protect:** main's ruleset as for any repository; its protect block's
  `tags` defaults to false, since there are no release tags to keep, and
  `"tags": true` or a `release_app` stops sync.
- **Nightly:** governed like any other repository: the nightly moves its
  pubrules, its lock, the workflows' and actions' pins, any release wheel
  its requirements files pin and any pub* package they pin by name.

### Release wheel pins carry their sha256

A pin of another repository's release wheel in a requirements file or
pyproject.toml ends in `#sha256=<digest of the wheel>`, so pip installs those
bytes or nothing. `pubrules pins` writes the new wheel's digest when it moves a
pin, in place of the old one's, and adds it to a pin that has none: the digest
GitHub records for the release asset, or else that of the downloaded file. A
wheel whose digest cannot be had is not moved. `sync --check` refuses a wheel
pin without one; pubrules' own pins, which sync writes, are left to the lock.
The `deploy.providers` wheels sync lists in `tests/requirements-pubrules.txt`
carry theirs too: pip refuses two pins of one wheel whose URLs differ.

## The Python standard: Ruff, and the lint job

A Python package or a service turns the Python standard on with one setting, a
lint command in its ci block:

```json
"ci": {"with": {"setup": "make venv", "test": "make functional", "lint": "make lint"}}
```

Then:

- the CI `pubrules sync` writes runs a `lint` job (`job-python-lint.yml`,
  `ci / lint`, part of `ci / passed`): `setup` (by default `make venv`), then the
  lint command, with Ruff's findings shown on the pull request's lines;
- `pubrules-ruff.toml` is managed: the shared rules, Ruff's defaults (pyflakes
  and pycodestyle's errors) with flake8-bugbear (`B`), flake8-simplify (`SIM`),
  pyupgrade (`UP`), isort (`I`) and pylint's size limits (`PLR0911`, `PLR0912`,
  `PLR0913`, `PLR0915`, at pylint's own limits), a line length of 120, and Ruff's
  formatter;
- `tests/requirements-pubrules.txt` pins the Ruff those rules are written for,
  so the rules and the tool move together, with pubrules, and `sync --check`
  fails until `tests/requirements.lock` pins it (`pubrules lock`);
- `sync --check` fails until `pyproject.toml` takes the rules in, and while it
  loosens them:

```toml
[tool.ruff]
extend = "pubrules-ruff.toml"
```

A repository may make the rules stricter (`lint.extend-select`) and name the
files a rule does not fit (`lint.per-file-ignores`). It may not set
`line-length`, `lint.select`, `lint.ignore` or `lint.extend-ignore` (or their
top-level spellings): those are the standard's. A single exception is a
`# noqa: CODE` on its line, with the reason beside it.

`pubrules-python.mk` gives every Python package `make lint` (`ruff check .`,
then `ruff format --check .`, as CI runs them) and `make fmt` (Ruff's safe
fixes, then the formatter). A service writes the same two targets in its own
Makefile. CI is the gate: there are no pre-commit hooks. Without a lint
command, nothing here applies, so each repository turns the standard on when
its code is ready for it. A Node, Rust or content repository has no lint job.

## Hosting

A repository's hosting is [pubhost](https://github.com/Sustenaut/pubhost)'s: the
Terraform modules that turn `pubrules.json`'s `hosting` block into DNS, mail,
DNSSEC, Cloud Run and bucket resources, `terraform.yml`, which applies a stack
from CI, the `deploy-static` and `docker-build` actions, and `pubhost dns check`
and `pubhost site check`. Each is used from there by commit:
`Sustenaut/pubhost/actions/docker-build@<commit> # vX.Y.Z`,
`source = "github.com/Sustenaut/pubhost//terraform/hosting?ref=<commit>" # vX.Y.Z`.
pubhost's README describes every setting of the hosting block.

pubrules keeps the block's shape: `pubrules sync` (and `sync --check`, in CI) checks
it (`src/pubrules/hosting.py`) and stops on anything it does not know, since
Terraform drops a setting its types do not name. A new provider type is learnt
here first, then by pubhost's modules. pubrules also keeps
`job-service-terraform.yml`, which checks a stack without a backend, and the
`ci / site` job ("Generated CI" below).

## Actions

The composite actions pubrules' workflows run are
[pubactions](https://github.com/Sustenaut/pubactions)': `actions/retry`
(a bash script tried up to three times), `actions/apt-install` (apt
packages from the Actions cache), `actions/terraform-init` (`terraform
init`, tried again, then once from a provider mirror its `mirror` input
names) and `actions/pr-label` (whether a run's pull request carries a
label). Each is used from there by commit:
`Sustenaut/pubactions/actions/retry@<commit> # vX.Y.Z`. pubactions' README
describes their inputs.

pubrules' reusable workflows use them at one pubactions release, pinned by
its commit as any caller pins them: a reusable workflow runs in the
caller's checkout, where `./actions/` is the caller's. The nightly moves
that pin, as any other repository's, to pubactions' latest release.
`job-service-terraform.yml` and `service-ci.yml` read the caller's
pubrules.json `mirror.terraform` (see "A wheel mirror") and give it to
terraform-init as its `mirror`; none gives no mirror try.

pubrules keeps one action of its own:

- **`actions/cache`:** keeps what a build fetched or made between runs,
  by the entries of pubrules.json's `cache` block (see "Caching a build"
  below). Call it with `step: restore` before the build and `step: save`
  after it, which also drops what no run used; `fresh: true` restores no
  fetched entry, and `refresh: true` restores no entry at all, which
  pubactions' `actions/pr-label` can set from a label on the pull request:

  ```yaml
  permissions: { contents: read, pull-requests: read }
  steps:
    - id: refresh
      uses: Sustenaut/pubactions/actions/pr-label@<commit> # vX.Y.Z
    - uses: Sustenaut/pubrules/actions/cache@<commit> # vX.Y.Z
      with: { step: restore, refresh: "${{ steps.refresh.outputs.present }}" }
  ```

## Deploying a service to k3s

The deploy walk is [pubdeploy](https://github.com/Sustenaut/pubdeploy)'s:
`k8s-deploy.yml`, the kustomize component `k8s/components/app`, `pubdeploy k8s
preflight` and `diagnose`, and the scheduled `deploy-check.yml`. A caller pins
`Sustenaut/pubdeploy/.github/workflows/k8s-deploy.yml@<commit> # vX.Y.Z`;
pubdeploy's README, "Deploying a service to k3s", says what it takes.
`sync --check` fails where the call's `require` (`ci ?integrations` when it gives
none) names a workflow the repository has not, since no deploy would then start;
a name that begins with `?` may be missing.
`actions/deploy-ssh` is pubdeploy's too.

## Declaring what a service needs

pubrules.json's `deploy` block says what a service needs before it deploys,
and `./pubdeploy walk` checks and makes it (pubdeploy's README, "Declaring
what a service needs", "Making what a service needs" and "Provider
contract"). pubrules keeps three things of it:

- **`deploy.providers`** lists pubsec and pubdeploy, each the repository's
  own pin, which `pubrules bump` and the nightly move through pubdeploy's
  hook: `pubrules sync` adds one where none is listed (the one its launcher
  already runs, or else the latest release, below), changing nothing else of
  pubrules.json, and `sync --check` fails without one. pubrules holds no
  version of either.
- **The launchers.** In a repository with a deploy block, `sync` writes
  `./pubdeploy`, which runs the listed pubdeploy with every other
  `deploy.providers` wheel, and `./pubrules` runs with every wheel, pubdeploy's
  too, each fetched once into the user's cache and checked against its
  sha256 on every run.
- **The hooks.** `pubrules sync` calls each `sustenaut.sync` hook,
  `check(root, config, check) -> (lines, failed)`, after its own work, and
  `--check` fails when one says so; `pubrules bump` calls each
  `sustenaut.bump` hook, `bump(root) -> lines`, before it writes the
  launchers. pubdeploy's are the deploy block's offline check and the
  scheduled walk's caller, and moving deploy.providers and the uses of
  pubdeploy's workflows to their latest releases. A hook that fails is said
  by its name and its error's type alone. With a deploy block and no
  pubdeploy installed, `sync --check` fails, saying so: CI's environment
  installs it from the lock, since `tests/requirements-pubrules.txt` lists
  every deploy.providers wheel, and `./pubrules` runs with each.

## A service's needs from GitHub Actions

A step that used to be a per-repository `scripts/go-live*.sh` is a declared need
(pubdeploy's README), and the convergence engine
([Sustenaut/convergence-engine](https://github.com/Sustenaut/convergence-engine))
checks it, or fulfils it once a person approves the plan on the engine's page. In a
repository with a deploy block, `pubrules sync` writes `.github/workflows/service-needs.yml`:
run by hand (Actions, "service-needs", Run workflow) with an `action`, `check` (the
default) or `fulfil`, and a `unit` chosen from the block's units, it calls pubrules'
reusable `service-needs.yml` at this release, which runs `pubrules service-needs` in two
steps:

1. **ask the engine.** It asks GitHub for the run's OIDC token for the engine's address
   (`id-token: write`, the one permission the caller grants; no secret), masks it, and
   asks the engine, `POST /requests {"kind": "check"|"fulfil", "unit": U}`. The engine
   takes a run on the default branch of a repository of an owner it lists, and walks the
   unit read-only for its plan; this step follows the request until that walk ends. When a
   fulfil awaits a person, it writes a box to the job summary, "Approval needed", with the
   link to the request on the engine's page and the plan's needs, and an `Approval needed`
   notice, then ends: the box shows on the run's page while the next step waits.
2. **the needs of U.** It polls `GET /requests/ID` every 15 seconds, with a fresh token
   each time; after a 5xx or no answer it waits 15, 30, 60, then 120 seconds before asking
   again. At the end every need of the unit is shown on a line of its own: a log group
   titled with an icon, the need and its state (holding what the walk found and, for a
   fulfil, what it changes), an error annotation for a need missing, drifted or blocked and
   a warning for one unknown, and a row of the summary's table (icon, need, type, grade,
   state, found).

How the run ends:

| Action | The request ends | The run |
| --- | --- | --- |
| check | done | fails when a need is missing, drifted or blocked, naming them; otherwise succeeds |
| fulfil | done | succeeds, with each need's end state |
| fulfil | declined, expired or failed (a plan that changed since its approval, or one with nothing the engine can fulfil, among them) | fails, with the engine's reason |
| fulfil | still awaiting, or still running, when `timeout-minutes` (300) is up | succeeds, saying so: the engine runs it once approved |

A check asks no one and changes nothing. Nothing the run prints holds an email or other
value: the engine names no approver to a caller, the needs come by name, state and what
was found, and any email-shaped text is taken out. `sync` also lists the caller under
`github.actions-oidc` in integrations.json, removes the `go-live.yml` pubrules 0.43.2
wrote, and `sync --check` fails when the caller differs or is left behind without a deploy
block. pubrules.json's `service-needs` block, all optional, reaches the caller:

```json
"service-needs": {"engine": "https://convergence.sustenaut.eu", "timeout-minutes": 300, "claude-dispatch": false}
```

`engine` is the engine's address (and the token's audience), `timeout-minutes` how long a
run waits, and `claude-dispatch` whether Claude may start the workflow too. The engine does
not enforce `claude-dispatch` yet: a run's OIDC token names who started it (`actor`), and a
dispatch by Claude through a person's token reads as that person, so telling them apart
needs its own mark first. ci.runs-on's default label is the job's runner, which `CI_RUNS_ON` moves as it moves ci's. The scheduled
`deploy-check.yml` (pubdeploy's) stays until a check from here serves in its place.

## Terraform from CI

`terraform.yml`, the reusable workflow that applies a stack from the default
branch, is [pubhost](https://github.com/Sustenaut/pubhost)'s
(`Sustenaut/pubhost/.github/workflows/terraform.yml@<commit> # vX.Y.Z`).

## Caching a build

A build that downloads slow-changing data, or makes many outputs one by
one, can keep both between runs by entries the repository states in
pubrules.json. The cache block is one map of named entries, each with the
same keys:

```json
"cache": {
  "data": { "path": "data", "refresh": "week" },
  "packs": { "path": ".packcache", "unit": "data/areas/{unit}/",
             "inputs": ["data/boundaries.geojsonl", "mapbuild/*.py"],
             "tools": ["tippecanoe --version"] },
  "overview": { "path": ".packcache/overview",
                "inputs": ["data/national/", "data/boundaries.geojsonl", "mapbuild/*.py"],
                "tools": ["tippecanoe --version"] }
}
```

| Key | What |
|---|---|
| `path` | the file or directory kept between runs |
| `refresh` | `run`, `day`, `week` (ISO week), `month` or `never` |
| `version` | a free string; changing it fetches anew |
| `inputs` | files, directories or globs the key depends on |
| `tools` | commands whose output counts, such as `tippecanoe --version` |
| `unit` | one pattern with `{unit}`, filled from `--unit`, so each unit gets its own fingerprint |

An entry needs `refresh` or `inputs` (or both). An unknown key fails
`pubrules sync`, naming it. Each entry gets its own cache key, and a block
holds at most eight entries.

- A **fetched** entry (`refresh` other than `run`, and no `inputs` or
  `unit`) is kept for its period: the first run of a period fetches it,
  and later runs restore it. A fresh run restores none.
- A **made** entry (`inputs`, `unit` or `refresh: run`) is restored from
  the latest run. The build makes it through

  ```sh
  pubrules cache run packs --unit north/alpha --output pack.pmtiles -- bin/build-pack ...
  ```

  which fingerprints the unit (the entry's name, the unit, the `unit`
  pattern filled in, each `inputs` entry, each `tools` command's output,
  and the version), copies the outputs when that fingerprint was made
  before, and otherwise runs the command and keeps what it wrote. It
  prints `reused packs north/alpha` or `built packs north/alpha`; the
  command's own output goes to stderr.

In a workflow, `actions/cache` restores before the build and saves after
it. Saving first drops what no run used, so a made entry keeps one
build's worth (`pubrules cache prune` does the same by hand). With
`refresh: true` (`pubrules cache plan --refresh`) the restore step restores
nothing, so the build fetches and makes everything anew; pubactions'
`actions/pr-label` sets it from a `refresh cache` label on the pull request.

```yaml
- uses: Sustenaut/pubrules/actions/cache@vX.Y.Z
  with: { step: restore, fresh: "${{ inputs.fresh || false }}" }
- run: bin/build
- uses: Sustenaut/pubrules/actions/cache@vX.Y.Z
  with: { step: save }
```

## Checking a public site

`pubhost site check` and its WEB- rules are
[pubhost](https://github.com/Sustenaut/pubhost)'s, and its `deploy-static` runs
it before every deploy. Their exceptions are declared in `pubrules.json`'s
`exceptions`, beside the Rust standard's, which `pubrules conform` reads alone.

## What a third-party update can newly do

Every repository has `.github/workflows/third-party.yml`, which calls pubfleet's report on
the third-party versions a pull request brings
([pubfleet's README](https://github.com/Sustenaut/pubfleet#third-party-updates)).
`pubrules sync` writes it, all but the pin: it keeps the pin the file has, when that is
pubfleet's own workflow at a release's commit, and the nightly moves it to pubfleet's latest
release. The report blocks nothing. Don't make it a required check. The nightly leaves it out
of what a merge waits for by the workflow's name, `third-party`, so `sync --check` fails when
that, or anything else but the pin, is changed. In pubfleet itself the file is
`outside-packages.yml`.

## The supply-chain report

`pubrules supply-chain CRATE...` writes each crate's `SUPPLY-CHAIN.md` beside
its manifest, from the repository's `cargo vet` files (`supply-chain/`).
The report lists every crate it builds, for any target, and marks build
scripts and procedural macros. It says how each is vouched for: an imported
audit, a trusted publisher, or an exemption with its evidence. `pubrules.mk`
runs it as `make supply-chain`, and `make supply-chain-check` fails when a
committed report is stale. Set `SUPPLY_CHAIN_CRATES` in the Makefile to the
crates that are published.

## The checks the standard requires

Every `[checked]` rule in the Rust crate standard has a stable ID and names
what checks it: `[checked: RS-DOC-04, make doc-coverage-check, library]`.
`make standard` generates `standard.json` from those tags, and it ships in
pubrules. `pubrules required` reads it, and the repository's crates, and prints
the make targets each `rust-ci.yml` job must run:

```sh
$ pubrules required
gates=fmt-check lint doc doc-coverage-check publish-check
functional=functional vectors-check supply-chain-check
msrv=msrv
fuzz=fuzz-smoke
audit=deny vet
cross_job=true
...
```

A command-line tool, with no library target, is not held to the library
rules (`doc-coverage-check`). `pubrules.mk` provides every target the
standard names. A repository sets the variables they read in its Makefile:

| Variable | Default | Read by |
|---|---|---|
| `PUBLISHED_CRATES` | `SUPPLY_CHAIN_CRATES` | `doc-coverage`, `publish-check`, `msrv` |
| `VECTORS_GENERATE` | `./tools/vectors/generate.py` | `vectors`, `vectors-check` |
| `VECTORS_DIRS` | `testdata` and `crates/*/testdata`, where present | `vectors-check` |
| `FUZZ_TARGETS` | every `fuzz/fuzz_targets/*.rs` | `fuzz-smoke` |
| `MSRV` | the first `rust-version` in `Cargo.toml` | `msrv` |

`pubrules doc-coverage [--check] [CRATE...]` writes each published library's
`TESTING.md`: every public item, the examples its docs run, and the tests
whose `// covers:` comment names it. With `--check`, it fails on a public
function with no example, a `// covers:` naming no public item, or a stale
`TESTING.md`. It lives here so every repository runs
the same version.

## Conformance, and declared exceptions

`pubrules conform` checks what no make target can, and `pubrules sync --check`
runs it in every Rust repository:

| Rule | Checked |
|---|---|
| RS-DOC-01 | each published library declares `pub mod _documentation` |
| RS-DOC-03 | each published library sets `missing_docs` in its lints |
| RS-SAFE-01 | each published crate sets `unsafe_code = "forbid"` |
| RS-TEST-01 | `testdata/` (or `crates/*/testdata/`) exists |
| RS-FUZZ-01 | `fuzz/fuzz_targets/*.rs` exists |
| RS-SUP-01 | `deny.toml` keeps the shared baseline, and `supply-chain/config.toml` imports the shared audit sets |
| RS-SUP-04 | `SECURITY.md` exists |
| RS-SUP-05 | the release key `release.json` names is labelled for what it releases ("example-crate release key"), not with a person's name: its label is public in every release it signs |
| RS-REL-01 | `release.json` declares `pubrules audit --check` as a security check |

It also checks that every workflow calling `rust-ci.yml` pins the pubrules
version the lock pins, so a repository's CI cannot fall behind the standard
its lock names. The published crates are those that do not set
`publish = false`, or the list `"published"` in `pubrules.json` gives.

A repository that cannot meet a rule yet declares an exception in
`pubrules.json`:

```json
{ "kind": "rust",
  "exceptions": [
    { "rule": "RS-TEST-01", "reason": "no independent source for the version arithmetic yet", "until": "2027-01-01" } ] }
```

An excepted rule's conformance checks are skipped, its make targets leave
`pubrules required`'s plan, and `pubrules conform` lists it as open. An
exception past its `until` date, or naming no rule, fails.

## The decision log

`pubrules decisions` keeps a repository's decision log whole: every choice is
a Y-statement, one file in `docs/decisions/y/` named `YYYY-MM-DD-slug.md`,
linked to the ADRs in `docs/decisions/adr/` that expand on it, the plans in
`docs/decisions/plans/` it came from, and the contexts `contexts.md` lists.
Gherkin scenarios tagged `@adr-NNNN` encode an ADR.

- `pubrules decisions timeline` writes `docs/decisions/TIMELINE.md` from the statements.
- `pubrules decisions check` fails on a malformed statement, a broken link, a test tagged with a missing or retired ADR, or a stale TIMELINE.md.
- `pubrules decisions require-new BASE` is the guard a pull request runs: it fails unless the commits since BASE add a statement, and lists the scenarios that encode the ADRs the new one links.
- `pubrules decisions tests NNNN` lists the scenarios tagged `@adr-NNNN`.

A change that only moves versions needs no statement of its own once the log
holds a standing statement whose `covers` lists `dependency-bumps`. The guard
judges the diff, not who made it: every changed file must be a lockfile, a
file whose change is only the versions and hashes of pins (in a pin file, such
as a workflow, `pubrules.json`, a requirements file, `Cargo.toml`,
`package.json`, `pyproject.toml` or a Dockerfile, quoted and tagged versions
count too; an SRI hash or `name@version` counts only there, so a CDN pin in
code needs a statement), a new `internal` or `security` change row `pubrel add`
wrote for the release notes, a SUPPLY-CHAIN.md exactly as `pubrules supply-chain`
writes it from the head's `supply-chain/` and Cargo.lock, or a file `pubrules sync` writes the same,
versions aside, from the base's copy. That sync reads the releases it pins, so
the job needs a GitHub token or `PUBRULES_RELEASES`. One line more, such as an edited command or a constant, needs a
statement, whoever wrote it. It prints why each file passed.

pubrules.json's optional `decisions` block sets `root` (`docs/decisions`),
`features` (`tests/features`), `repository` (the URL pull request numbers link
to; else the origin remote's) and `intro` (TIMELINE.md's opening text).

## Every test is a Gherkin scenario

`pubrules sync --check` holds every repository but a content one to the
rule this README opens with, and `pubrules gherkin` runs that check alone:

| Rule | Checked |
|---|---|
| TEST-01 | there is a `.feature` file with a scenario, and no feature file without one |
| TEST-02 | no test runs outside a scenario: a test module's `test*` functions are pytest-bdd bindings (`scenarios(...)`, or an empty function decorated with `@scenario`); there is no `Test*` class, no `unittest.TestCase`, no Node test file (`*.test.js`, `*.spec.ts`, or a script in a `test/` directory that loads a test runner such as `node:test` or `vitest`) and no test shell script (`test-*.sh`, `*-test.sh`, `*.test.sh`) |
| TEST-03 | every feature file runs: a `scenarios()` or `@scenario` call names it or its directory, resolved as pytest-bdd resolves it (`bdd_features_base_dir` in the nearest `pytest.ini`, or the module's own directory), unless the repository runs a Node Gherkin runner (`@cucumber/cucumber`, `quickpickle` or `@amiceli/vitest-cucumber` in its own or a package's package.json, or a `cucumber.*` config), which runs every feature it is given |
| TEST-04 | every scenario has a `When` among its own steps, the one action it tests (an `And` or `But` takes the keyword before it); a `When` in a `Background`, or in a docstring, does not count |

A scenario sets something up (`Given`), takes one action (`When`) and checks
what came of it (`Then`), on the steps of pubtest's GRAMMAR.md: a suite
writes its own Givens and its own When, through `attempt`, and takes every
check from pubtest. A scenario of one `Then` that tests a function in one go
was the first step onto Gherkin, and TEST-04 retires it. TEST-04 came after
the repositories had suites, so the move from a pubrules before the release
that brings it (0.43.3), or from any pubkit (its name before 0.43.0),
(`pubrules bump`, or the nightly's pins) writes its exception, until 2026-12-31, into a
repository that fails it, with the count of scenarios that have no When;
one that passes gets none, and no later move adds one.

Fixtures, steps, fakes and setup files are not tests: a Node file that loads a Gherkin runner holds steps or their
support, even beside node:test's `mock`. A Rust crate's `#[test]`s and doc tests are the Rust crate
standard's (RS-DOC-02, RS-TEST-02), and stay. `pubrules init` seeds
`tests/features/repository.feature` and its steps, so a new repository
starts in step.

A repository that cannot meet a rule yet declares an exception, read as
the Rust crate standard's are:

```json
{ "exceptions": [
    { "rule": "TEST-02", "reason": "the worker's node:test tests move to cucumber-js", "until": "2027-01-31" } ] }
```

`sync --check` lists each open exception, and fails on one past its date.

## Releases from a label

A package whose repository sets `"release": {"label": true}` in pubrules.json's ci block is
released from a pull request label. Label a pull request `release-<package>`, with a package
named in release.json, and merge it. On the push to main, after `ci` and `release` pass,
ci.yml's `label-release` job calls pubrules' reusable `release.yml`. It pins that workflow
by this pubrules' tag, never by a commit. The convergence engine takes a release only from
that workflow at a tag, and checks for itself that the tag's commit is on pubrules' main.

The workflow has two jobs:

1. **check.** It finds the pull request the commit merged and its `release-*` label. With
   none, nothing happens. It refuses, with a comment on the pull request, when there are
   two labels or the label names no package. Otherwise it installs pubrel, cargo-deny and
   cargo-vet at the versions the engine's release image carries, then runs
   `pubrel ready --json` on the merge commit. It comments either the plan (each package's
   version from and to, its rows, the plan's SHA-256 and the pubrel that made it) or each
   `not ready:` reason. It holds no secret.
2. **approve.** It runs in the environment `release-<package>`. GitHub holds it there until
   a member of the team package-release-squad approves it on the run's page. A Claude
   session never approves one. The job then asks the engine,
   `POST /releases {"package", "plan_sha256"}`, with the run's OIDC token, and polls
   `GET /releases/ID` every 15 seconds. The engine checks the approver, signs with their
   key in a cut Job of its own, and merges the release pull request. Where the engine cuts
   on runners instead, its first answer hands this job the cut's tokens, once
   (`label-release ask --hand-off`, written to a file only the job's user reads, masked in
   the log). The job then clones the base corpus at the commit the engine named, runs
   `pubrel prepare --no-pr` with each object signed by the engine, and hands the commit
   back as a git bundle with the plan (`label-release bundle`). The engine checks it,
   pushes it and opens the release pull request as its App; the job follows the release
   to its end as before. The job keeps contents read and pushes nothing. It comments how
   it ended:

| The release | The job |
| --- | --- |
| released | succeeds, naming the approver and the release pull request |
| verified (an engine that cuts nothing yet) | succeeds, saying so |
| refused or failed | fails, with the engine's reason |
| still being cut when `timeout-minutes` (60) is up | succeeds, saying so: the engine goes on |

The engine takes only a run's first attempt, so a re-run cannot ask again. To ask again,
label a new pull request. A release of several packages at once is still prepared on a
laptop with `pubrel prepare`.

### The night's releases in waves

pubrules' reusable `release-wave.yml` releases every package that is due, in dependency
order, one approval per wave. release-controlplane calls it at a pubrules tag, with `repos`,
the public repositories that release a package; the convergence engine starts that caller.

1. **ready**, one job per repository: `pubrel ready --json` on its main, kept as a report.
2. **plan**: `pubfleet waves next` (the caller's locked pubfleet) picks every due
   repository with no due dependency below it; `label-release wave-plan` posts that wave to
   the engine (`POST /waves`), and the summary shows each package and the wave's SHA-256.
   An empty wave is posted nowhere. With the input `package`, the wave is that package
   alone; one that is not due, or waits for another, fails the job with the reason, and
   nothing is released.
3. **approve**, in the environment `release-wave`, which only package-release-squad
   approves: `label-release wave-approve` posts the SHA-256. The engine reads each package's
   main and release.json itself and makes a release of each it may cut, signed with the
   approver's key; the summary says why any other was dropped.
4. **cut**, one leg per release, in the same run: `label-release wave-take` takes the cut
   once, and the leg checks out the repository at the approved commit the hand-off names
   (never the run's own `GITHUB_SHA`, the controlplane's), then cuts and hands back the
   bundle as release.yml's approve job does.
5. **done**: `label-release wave-done` waits (45 minutes by default) for each release's tag
   and its version on PyPI or crates.io, and posts what it found (`POST /waves/ID/done`).

Every job runs pubrules from the workflow's own commit, `job_workflow_sha` in its OIDC
token, not from a pinned action. The next wave is a new run, once the nightly's bump moved
the pins to the new tags.

### Everything that is due, on one approval

`whole-wave.yml` releases tier after tier on one approval. A person presses Start in the
convergence engine's console; the engine lists every package that is due, each at main's commit,
and starts release-controlplane's thin caller with the wave's id and the SHA-256 of that list. The
caller names its run `Release wave ID` and calls `whole-wave.yml` at a pubrules tag.

1. **list** shows the list in the run's summary, once its SHA-256 is the one the run was started with.
2. **approve**, in the environment `release-wave`, is the run's only approval. It covers the list for
   six hours, and nothing else.
3. **tier 1** to **tier 8** call `release-tier.yml` one after the other. Each asks the engine what is
   left, runs `pubrel ready` in those repositories, has `pubfleet waves next --wave` find what can go
   now, and has the engine open that tier, whose releases are cut and waited for as above. The tiers
   after the engine said that the wave is over are skipped.

A package is tried once. One that failed, moved or isn't ready holds back only what needs it.
Cancelling the run on GitHub stops it at once, also in the middle of a cut; "Stop after this tier" in
the console lets the tier under way end first.

## A release cites a current audit

The judged rules need a reader, so a release needs a report by the
rust-crate-quality agent (RS-REL-01). For a release, the agent writes it to
`audit/<package>-<version>.md`, with a header:

```
---
package: example-crate
version: 0.1.1
standard: <pubrules audit --standard>
blocking: 0
date: 2026-10-13
auditor: rust-crate-quality
---
```

`pubrules audit --check [PACKAGE VERSION]` passes only on a report for that
release, made against the standard this pubrules ships, with no finding that
blocks a release and no rule left unjudged. Without arguments it reads the release `pubrel prepare` is
cutting from `PUBREL_PACKAGE` and `PUBREL_VERSION`. A repository declares it
in `release.json`:

```json
{ "name": "quality audit current", "run": ".venv/bin/pubrules audit --check",
  "version": ".venv/bin/pubrules --version" }
```

`pubrel prepare` runs every declared check before it changes anything, so it
cuts no release without a current audit. It records each check's last line
in the release's signed security record, so the release cites its report.
A report with a scopes block (below) is stale only when the words of a rule
it judged changed in the standard since; one without names the standard's
sha256, and any change to the standard makes it stale. A new audit judges
again only the rules whose words changed. A report `prepare` wrote ends in a scopes block, and
`--check` hashes the tree again: it refuses the report when what one of its
judged rules depends on changed after the commit it audited, and names the
rule and the file.

[models/](models/README.md) has a model of an audit's way to a release, and searches
it in every order of its steps: that a release names a commit found on main, and that a
moved version pin refuses none.

### Preparing the report

```sh
./pubrules audit-prepare --package example-crate        # audit/example-crate-<next>.md
./pubrules audit-prepare --package example-crate --rescope   # after judging a later change
with-secrets ./pubrules audit-draft --package example-crate   # optional: Claude drafts the judged rules
```

`pubrules audit-prepare --package NAME` writes the report for the release
`pubrel next --package NAME` gives (or `--version`). It decides every rule a
machine can decide, and leaves the rest for a person:

- **The header**, as above, adds `commit` (the commit audited) and
  `last-release` (the package's last release tag).
- **Each finding** goes under its severity, with its rule, file and line.
  Builds and lints:
  - `cargo doc` and `cargo clippy` warnings for the package, and its
    doctests;
  - a library's docs built from the packaged crate on nightly, as docs.rs
    builds them;
  - `cargo publish --dry-run`, and the build on the package's
    `rust-version`;
  - the make targets the standard names: `doc-coverage-check`,
    `supply-chain-check`, `vectors-check`, `deny` and `vet`.

  The docs and the manifest:
  - public functions with no example, or returning a `Result` with no
    `# Errors`;
  - examples that unwrap, or use `?` without the hidden `Ok`;
  - public error enums that are not `#[non_exhaustive]`;
  - crate-root sections that are missing or out of order, and
    features, MSRV and versioning against `Cargo.toml` and `release.json`;
  - each "Related crates" (or tools) row's version against `Cargo.lock`,
    and against the newest release crates.io has, asked through
    integrations' `crates-io.publish` with no token. A newer release is
    worth considering, with both versions and the day it was asked; it is
    asked again each release, never carried. A row crates.io has no crate
    for keeps its version for a person. When crates.io cannot be asked, or
    refuses, the rule is left for review with why, never carried, and the
    run still succeeds;
  - the README's sections, the `Cargo.toml` metadata, and unanchored
    `include` patterns;
  - each tool `SECURITY.md` names, against the workflows that run it and
    when, and its imported audit sets against `supply-chain/config.toml`;
  - for a command-line tool, `--help` run: does it exit 0 to stdout?
  - for a command-line tool, its usage text (the `USAGE` or `HELP` string
    constant, read from source) against the last release tag: the commands
    and flags added and removed, each looked for in the README, and a
    removal with no unreleased `removed` or `changed` row, which blocks;
  - each parse-like entry point (`pub` or `pub(crate)`, named parse, read,
    decode, verify and the like, taking `&str`, `&[u8]` or a reader), with
    whether a fuzz target reaches it. One the last release had too and no
    target reaches is a finding. Only one new since is left for review.
- **Each rule that needs judgement** is under "Needs review", marked
  `[needs review]`, with what the machine found for it. Examples: the
  hidden setup lines, the functions that can panic, `usize` in
  signatures, the Related crates rows, the test vectors' sources, the
  entry points beside the fuzz targets, and the sentences section 10
  rules out.

The judged rules have no IDs in the standard. `standard.json` keys them by
section and place (`1.6` is Related crates), which holds while the
standard's text does, and a report names that text's sha256. `--check`
fails while any `[needs review]` mark remains. A person judges each rule,
writes the verdict in the rule's block in place of the mark (keeping the
block's `<!-- rule ... -->` lines), moves what they find into the sections
above, and counts `blocking` again. `--quick` skips what takes minutes (the
docs.rs, MSRV and publish builds, and the make targets). An existing report
is written over only with `--force`, since it may hold a review.

**Verdicts carry from release to release.** `standard.json` gives each
judged rule a `scope`, what its verdict depends on, and a `text_sha256` of
its words; `src/pubrules/standard.py` lists the parts a scope is made of and
how each is normalised. Examples: §9.8 Related tools depends on the README's
Related section and on whether each row's version still covers Cargo.lock,
not on crates.io's newest releases, so a release there makes no report stale;
§7.1 on `SECURITY.md`, the workflows, release.json's security checks and the
dependencies' names; §9.1, §9.3 and §9.5 on the usage text in the sources
(the `USAGE` or `HELP` constants, read without a build) and the README's
command sections. Some rules, such as §9.2 module docs and §10.1 writing,
are judged per file. Every version a release or a nightly moves is blanked
first: the package's own on any line that names it, and the pins and tool
tags in workflows. So is each dependency's version requirement.

`prepare` writes the hashes of every judged rule's scope, and the commit
audited, in a fenced `json pubrules-audit-scopes` block at the end of the
report. On the next release it reads the report at the last release tag
(`git show <tag>:audit/<package>-<version>.md`). When that report was
accepted (no rule left marked, `blocking: 0`), each rule left for review
whose words and scope hashes are unchanged keeps its verdict's first
sentence ("Verdict: met, with finding 9.") and the
findings that name it (`§7.1 ...`), under "Carried from VERSION", and needs
nobody. The rest of the verdict told what that release had changed, so it
stays in the report that judged it, which the carried rule names. A rule judged per file is marked again for the files that changed
only, with the earlier verdict standing for the rest. A release that only
moves dependencies carries every rule. In the workflows' hash, pins, versions
(a version input's two-part one too) and the `release` file list of the plan
pubrules writes into ci.yml are blanked; a job, step, command, event or any
other input added, removed or changed still counts. A report that still marks a rule is
never carried from.

`--check` also refuses a report whose `commit:` is not an ancestor of HEAD:
after a rebase, or a squash, nobody can find from the release what was
judged. A shallow clone that cannot tell is refused too, so fetch the history
(`fetch-depth: 0`). Main takes merge commits only, so what a pull request's
audit names reaches main.

`--check` hashes the scopes again, so a change after the audit, such as a
doc fixed during review, makes the report stale. Once a person has judged
what changed, `audit-prepare --rescope` writes the tree's hashes, and the commit,
into the existing report and keeps its review.

`pubrules audit-draft --package NAME` asks Claude to draft those rules. It
says what it will send and asks first (`--yes` goes ahead), then
sends the Messages API:

- the package's diff since its last release tag, without lockfiles and
  generated files;
- the rules still marked, each with what the machine found;
- the last release's report, when there is one.

It asks for JSON matching a schema: per rule a verdict, findings with file
and line, and the reasoning. It merges each draft into the report, marked
`[machine-drafted by MODEL: needs human review]`, and adds the drafted
findings that block to `blocking`. `--check` refuses that mark too, so a
person still reads every draft. The key is `ANTHROPIC_API_KEY`: run it
through a `with-secrets` whose Bitwarden project holds a secret of that
name, or export it. The model is `--model`, `PUBRULES_AUDIT_MODEL`, or
`claude-opus-5-5`. `ANTHROPIC_BASE_URL` points it elsewhere, as the tests
do. A refusal, an error or an answer cut short writes nothing.

## The Rust crate standard, and an agent that audits against it

[**The Rust crate standard**](plugins/rust-crate-quality/rust-crate-standard.md)
is what a crate published from these repositories is held to, whether a
library or a command-line tool. It covers:
- crate and item docs in the style of BurntSushi's crates;
- test vectors and `// covers:` links;
- fuzzing and packaging;
- Cargo's version convention, with API checks;
- the supply-chain record;
- cross-platform CI;
- plain writing.

Each rule is marked *checked* (a tool enforces it) or *judged* (it needs
reading). The standard ends with what was deliberately not adopted.

The **`rust-crate-quality` agent** audits a crate against that standard, and
writes or fixes its docs to meet it. pubrules' repository is a Claude Code
plugin marketplace, so the agent installs once for every repository, and
none of them needs a `.claude/` folder. In Claude Code:

```
/plugin marketplace add Sustenaut/pubrules
/plugin install rust-crate-quality@pubrules
```

Then ask for it by name, in any repository:

- "Use rust-crate-quality to audit example-crate." It returns a report and
  edits nothing.
- "Use rust-crate-quality to fix the docs of pubrel." It edits
  documentation, then re-runs the checks.

Claude Code also offers it unprompted when you ask whether a crate is ready
to publish.

What it does:

1. Reads the standard. It ships with the agent, so the agent never works
   from memory.
2. Runs the checks the repository has (`make doc`, `lint`, `msrv`,
   `publish-check`, `doc-coverage-check` and the like) and reports what they
   say. It doesn't judge those rules again.
3. Builds the docs as docs.rs will: from the packaged crate, on nightly,
   with no warnings.
4. Reads the docs and code for the judged rules. It verifies claims, such
   as each "Related crates" row, rather than trusting them.
5. Reports each finding with its rule, file and line, from what blocks a
   release down to what is worth considering.

**What it changes:** documentation only. That means doc comments, the
README and `SECURITY.md`. Anything that needs a code change, such as
`#[non_exhaustive]` or a `u64` for a peer-supplied size, comes back as a
finding for you to decide.

**What it never does:** edit generated files, which it regenerates instead,
or record the change. Commit its edits as usual, with `pubrel add internal
"..."`.

`/plugin marketplace update pubrules` picks up a newer standard.

## Starting a package

    pubrules new --name=pubfoo --tag=PKG-PUBFOO-10-2026 [--description=TEXT]

In an empty repository, writes a crate that passes every check from its
first commit: the managed and seeded files, docs, test vectors, a fuzz
target, Gherkin scenarios, `deny.toml`, `supply-chain/`, `SECURITY.md`,
`release.json` with its security checks (the quality audit among them), and
a release key labelled "pubfoo release key", its secret in the gitignored
`corpus/.publet`. It pins pubrel (`ci.release.pubrel`) and pubtest
(`tests/requirements.txt`) at the releases the release state lists, or
else at their latest GitHub releases ("Other packages' releases", above).
Its repository is `--owner`'s, by default the owner the
`origin` remote names; without either it stops. It refuses a `pubrel` older
than 0.5.3 or a `pub` older than 0.2.1, and prints the steps it does not take
itself: the protect block to add to `pubrules.json`, and switching the repository
on in the release app.

## Backing up signing keys

A repository names every signing key it uses, and where it is backed up, in
its `bitwarden` block:

```json
"signing_keys": [
  {"path": "corpus/.publet/signing.key",
   "project": {"id": "PROJECT-UUID", "name": "Pub"}, "name": "pub-signing-key-example"}
]
```

The project is found by its `id`; `name` is a label for people, and a run
warns when Bitwarden's name for the project has changed. A plain string is
taken as an id when it is a UUID, else as a name, in any case.

`path` is from the repository's root, or from the home directory when it
starts with `~/`: a key kept outside any repository, such as one under
`~/.config`, is declared by the repository whose tools use it. `pubrules sync
--check` refuses a block it can't use.

Backing them up is pubsec's: `./pubsec signing-key backup [--under DIR]
[--dry-run]` writes each declared key on this machine that its project lacks,
from memory, never overwriting one (pubsec's README, "Backing up signing
keys").

## Protecting main and the release tags

Every repository's default branch carries the same ruleset,
[`src/pubrules/ruleset.json`](src/pubrules/ruleset.json), which ships in the
wheel: it cannot be deleted or force-pushed, it changes only by pull
request (no approval needed), merged by GitHub's merge queue, and nobody
may bypass it. "Merge when ready" puts a pull request in the queue, which
merges it into main as it stands then, together with the pull requests
ahead of it, runs the required checks on that merge (the `merge_group`
event, which the CI `pubrules sync` writes runs on), and merges only when
they pass. So the tree the checks passed is the tree main holds after the
merge, the run on main repeats the queue's, and tagging a release needs no
tests of its own, yet nobody has to bring a branch up to date by hand:
pull requests stacked behind one another merge one at a time. GitHub
offers a merge queue only to an organization's public repositories (and to
private ones on Enterprise Cloud); a repository without one, `"queue":
false` in its entry or `--no-queue`, instead merges only after the checks
pass on a branch that is up to date with main. `pubrules protect` works this
out itself: it reads each repository's owner and visibility (and a private
one's organization plan) and leaves the queue out, with a note, for a
personal account's repository or a private one off Enterprise Cloud, and
should GitHub still refuse the `merge_queue` rule, it warns and tries once
more without it. The generated `ci.yml`'s `merge_group` trigger then never
fires, and does no harm.

A pull request lands as a merge commit, with or without the queue: the
ruleset allows neither GitHub's squash nor its rebase. Both write new commits
in place of the pull request's, and a quality audit names the commit it
judged, which must be in main's history for a release to be checked against
it. So every commit of a branch reaches main, and a branch is tidied before
it is pushed ([below](#branches-tidy-before-the-push)). Read main one pull
request at a time with `git log --first-parent`, search it with
`git bisect start --first-parent`, and undo a pull request with
`git revert -m 1 MERGE`.

Which repositories carry it, and the checks each
requires, is local configuration, not part of pubrules:

    pubrules protect [--check | --dry-run | --yes] [--no-tags] [--no-queue] [--repos FILE | --require CHECK...] [REPO...]

creates the ruleset in each repository, or updates the ruleset already on
the default branch to match, renaming it. It does the same for the release
tags' ruleset, [`src/pubrules/tag-ruleset.json`](src/pubrules/tag-ruleset.json):
nobody may create, move or delete a `v*` tag, and only GitHub Actions may
bypass it. GitHub refuses the GitHub Actions app as a bypass actor in an
organization's repository, so such a repository names its release GitHub App
with `"release_app": ID` in its entry, and its tags let that app through
instead (without it, a repository of the one owner pubrules still knows gets that
owner's app, with a warning): installed on the organization, with contents
write only, and its client id and private key as the organization secrets
`RELEASE_APP_CLIENT_ID` (or a variable of that name, since a client id is no
secret) and `RELEASE_APP_KEY`, which the CI `pubrules sync`
writes passes to pubrel's release workflow (pubrel 0.9.0 and later; 0.6.1 to
0.8 take its id, `RELEASE_APP_ID`, in place of the client id), where `pubrel
tag` uses the app's token. So the one way to release is the signed one:
`pubrel prepare` on your machine, then merging the release pull request,
after which CI runs `pubrel tag` on main. Put the tag ruleset on a
repository only once its CI passes the two secrets, or `pubrel tag` is
refused there. From pubrel 0.13.0 the CI passes no key: where `release_app` is
named, pubrel's release workflow asks an engine that holds it for a token when
a release is due (the ci block's `release.engine`, an https address, the
convergence engine's by default, or false to pass the two secrets as before).
A repository the engine is built with names an environment that holds the key
for the day the engine is broken, `release.app-environment`, and `pubrules
protect` keeps that environment to main. The convergence engine takes a job in
no other environment than `release-app`, so call it that. A repository that
writes its own ci.yml allows the release job `id-token: write` before its
pubrel reaches 0.13.0, or GitHub starts nothing there, and declares the
environment in its protect block:
`"release-app": {"branches": ["main"], "reviewers": []}`. A tag pushed by hand is refused. A repository
that releases no tags, such as a site, goes without the tag ruleset:
`"tags": false` in its entry, or `--no-tags`. It calls the GitHub API through
`gh`, signed in as the repositories' owner, since only an admin may change
a ruleset. It asks before it changes anything: `--yes` goes ahead where nobody can
answer, and `--dry-run` only shows what it would change. `--check` changes nothing: it prints how each repository
differs, a setting GitHub adds with its own default aside, and fails when
one does. When GitHub rejects a ruleset, it prints GitHub's reasons.

The repositories come from one of:

- a repos file, with `--repos FILE` ([The repos file](#the-repos-file)): the
  repositories it marks to protect, each with the checks its own `pubrules.json`
  says;
- `--require CHECK`, repeated, and the `REPO` arguments, with no file:
  `pubrules protect --require "ci / passed" example-org/newrepo`.
- the repository's own `pubrules.json`, which says how it is protected:
  `"protect": {"checks": ["ci / passed"], "tags": false, "queue": false, "release_app": 12345}`
  (`tags` and `queue` default to true). A `REPO` is read from the `pubrules.json`
  on its default branch, and `pubrules protect` with no list and no `REPO`,
  run inside a repository, reads `./pubrules.json` for the repository
  `origin` points at. The block takes only `checks`, distinct non-empty
  names, `tags`, `queue` and `auto_merge`, true or false, and `release_app`, a positive integer;
  anything else, or a pubrules.json that is not JSON, is refused before GitHub is asked, and `pubrules
  sync --check` refuses it too.

`pubrules sync` also holds `checks` to what the repository's workflows report
where the ruleset waits for them: on the merge queue's commit (`merge_group`),
or, with `"queue": false`, on the pull request's. A required check nothing
reports there is never passed, so the queue waits for it forever, and sync
fails, naming it. A check counts as reported when a job of a workflow that runs
on that event has it as its name (or id), or, for a check `PREFIX / job`, when
such a job named `PREFIX` calls a reusable workflow (whose own job names sync
does not read). `SonarCloud Code Analysis`, which SonarQube Cloud's app posts,
counts only when such a workflow scans on every run: no workflow sync writes
scans in the merge queue, which SonarQube Cloud refuses, so a repository with
a merge queue drops it from `checks`. `ci / sonar`
still fails `ci / passed` on the quality gate, on the pull request.

It also turns on secret scanning and push protection on each public repository, unless
its block says `"secret_scanning": false`. It never turns them off, and leaves a private
repository alone, since they need GitHub Advanced Security there. Reading them needs
Administration read, and a token without it changes nothing and fails nothing.
Each repository's dependency graph and Dependabot alerts are turned on too, a private
one's included, since they are free on every plan: the review job's dependency review
fails without them, and GitHub leaves them off on a new repository. An archived
repository is left alone, since GitHub refuses to change one. `protect --check` reports
them off.

`auto_merge` is the repository's "Allow auto-merge" setting, which lets a
pull request be set to merge by itself once the ruleset's required checks
pass (`gh pr merge --auto`). It loosens nothing: the ruleset still decides
what may merge, and without the merge queue the branch must still be up to
date with main. `true` turns it on, `false` off, and without it protect
leaves the setting as it is; `--check` reports a setting that differs.

It also reports the repository's GitHub environments and release labels, and with
`--environments` puts them back. GitHub makes an environment with no rules when a job
names one that is not there, so one deleted or opened by hand would hold nothing back.
Most follow from blocks `pubrules.json` has:

| Block | Environment | Takes | Approved by | Label |
|---|---|---|---|---|
| `"crates": {"crates_io": true}` | `crates-io` | branch `main`, tags `v*` | nobody | |
| `"wheel": {"pypi": true}` | `pypi` | branch `main`, tags `v*` | nobody | |
| `"ci": {"release": {"label": true}}` | `release-PACKAGE`, for each package of release.json | branch `main` | the team `package-release-squad` | `release-PACKAGE` |
| `deploy`, where its `workflow` calls pubdeploy's k8s-deploy.yml | `server`, or the call's `environment` | branch `main` | nobody | |

The deploy workflow is read on the default branch. One that can't be read, or whose environment
only its run knows, is said and fails the report, and nothing is derived from it.
GitHub then refuses a deploy started by hand from another branch, without saying that this rule
is why; start it from `main`, or give `server` an entry of its own in the protect block.

The protect block declares any other, and an entry there takes the place of the derived one:

```json
"environments": {"release-wave": {"branches": ["main"], "reviewers": ["package-release-squad"]}}
```

`branches` are exact names; `tags` are patterns that begin with `v`, the tags the ruleset keeps
to the release app. An environment names at least one of either, and one named `release-*` its
`reviewers`: teams, by slug, with access to the repository. `admins_bypass` says whether an
administrator may skip the reviewers. Without it, no administrator may skip them in an environment
named `release-*`, derived or declared, and any other environment keeps the setting it has. A branch or tag an
environment takes and should not is removed, and named in the report. No environment or label is
ever deleted, and no secret is touched. An environment nobody declares is left as it is: the
report names it and says what it takes and who may approve, where the repository declares another
or has a deploy block. Capitals make no difference in an environment's name. Reading
environments needs Actions read, changing them Administration write, and making a label Issues
write. Environments that can't be read fail a run with `--environments`, as nobody would be keeping
them, and are only said without it; a label that can't be read or made is a warning. An older
pubrules refuses the `environments` key, so add it once everything that reads the block has this one.

Here, `make protect` (or `make protect-check`, or `make protect
REPOS=example-org/example-site`) runs it, making the venv first if there is none.

### Pull requests: ready, or draft

A pull request opens **ready for review** by default: the required checks
above gate the merge, and `ci / passed` fails when any CI job does,
SonarQube Cloud's quality gate included (below), so draft adds no safety.
It is **draft** only when something else must happen first -- another
pull request merged, a release published, a pin moved, someone's decision
-- and its description says what it waits on. The managed `AGENTS.md`
carries this rule into every repository, where coding agents read it.

### Branches: up to date with main

Before each push, a branch takes in `origin/main`: rebased onto it if it
was never pushed, `origin/main` merged into it if it was pushed or has a
pull request, so no force push moves a reviewer's view. A conflict is
resolved only when the resolution is clear; otherwise the push waits and
says what conflicts. A folder that only follows main fast-forwards. It
runs when the branch gets new code, never on a timer, so a pull request
arrives as up to date as the ruleset requires. The one exception is the
fleet's nightly (pubfleet): once it has moved main's versions, it merges main
into each open pull request's branch, so whoever works on one fetches it
before a push. The managed `AGENTS.md` carries this rule too.

### Branches: tidy before the push

A branch's commits land on main as they are, so it is tidied before its first
push: `git rebase -i --autosquash origin/main` folds the fixes into the
commits they fix, and each commit left builds and says why. A large file or a
secret added and later removed is taken out here, since a merge keeps both
commits. Once pushed, a branch gains commits and is not rewritten. If nobody
has reviewed it yet, it may be tidied once more and pushed with
`--force-with-lease`. An audit names a commit of its branch, so after any
rewrite it is judged again or rescoped (`pubrules audit-prepare --rescope`).
The managed `AGENTS.md` carries this rule too.

## The release board

The board that grades every repository A to E, and the commands a control
plane runs across many repositories (state files, their GitHub variables,
freshness, and the nightly's loop), are
[pubfleet](https://github.com/Sustenaut/pubfleet)'s. It grades protection
against this pubrules' rulesets, as `pubrules protect --check` does.

## The library surface: `pubrules.api`

A package that uses pubrules as a library imports only from `pubrules.api`.
Each name there lives in its own module, which can move or be renamed freely
as long as `pubrules.api` still points at it; `pubrules.api.__all__` lists
them all. `tests/features/api.feature` holds the surface to
`tests/fixtures/api.txt`: every name with its signature, its pattern or its
value. Any change to it fails the suite until the fixture is updated (the
failure prints the lines to write) and the change is recorded with
`pubrel add`: `removed` or `changed` for a name dropped or reshaped, `added`
for a new one. Nothing inside pubrules imports `pubrules.api`.

## The repos file

Which repositories `pubrules protect` acts on can come from outside it, in one file:

```json
{ "repositories": [
    { "repo": "example-org/some-tool", "protect": true, "govern": true, "project": "tools" },
    { "repo": "example-org/some-site", "protect": true, "govern": false }
] }
```

`protect` says it should carry pubrules' rulesets, and `govern` that a nightly
keeps it current; each is false when left out. `queue`, optional, says the nightly
may put its pull requests in the merge queue though merging one deploys, and
`project`, optional, labels it on the board. How a repository is protected stays
in its own `pubrules.json`'s protect block. `pubrules protect [--check] --repos
FILE` reads it; pubfleet reads the same file, and makes it from an owner's state
file.

A repository's `pubrules.json` may name the GitHub variables it reads, never an org's
values, the default each takes when nothing sets it, and the workflow that takes them in:

```json
"variables": { "version": 2,
               "names": ["INGEST_SWEEP_SECONDS", "SOME_MAP"],
               "defaults": { "INGEST_SWEEP_SECONDS": "120" },
               "deploy": "deploy.yml" }
```

A default is the code's own constant, what the repository does with the variable
unset, never an org's value: the values are in the owner's state file, which pubfleet
keeps GitHub to, and they only override a default. It is any JSON value, as a state
file's variables are: a string, `null` (unset is a state of its own, such as off), or
JSON, and it is compared canonically (`pubrules.variables.canonical`). Every name in
`defaults` is one of `names`.

A deploy renders a variable nothing sets as `""`, so the code that reads a defaulted
variable takes `""` as unset, as it takes a variable that isn't there: never
`os.environ.get(NAME, default)` or Node's `??`, which give `""` back. Each repository
keeps a scenario that holds its `pubrules.json` default to the code's constant, and
`""` to giving it.

Version 1, a block with no `version`, is `names` and `deploy` alone. Every reader takes
a block through `pubrules.variables.upgrade`, whose step from version 1 adds
`"version": 2` and `"defaults": {}`. `pubrules sync --check` takes either version, and
refuses a block of the wrong shape.

## The nightly

`pubrules nightly --pubrel V --body FILE [--result FILE]`, run in one repository's checkout,
moves it and its dependencies on to this pubrules, in up to six commits on the
current branch, and writes the pull request's body. pubfleet's `nightly.yml`
runs it in each repository a control plane governs, and keeps one pull
request per repository on its `pubrules-nightly` branch. The commits:

1. every outdated pub* pin (`pubrules pins`): the latest pubrules in any of its
   `*-ci.yml` workflows, pubrel's release workflow and `pubrel-version`,
   each tool `ci.tools` pins by tag, to the latest release of
   its git repository whose tag has the same prefix (a repository that
   releases several packages tags each with its own), every other repository's reusable workflow or
   action a hand-written workflow pins at a release
   (`OWNER/REPO/.github/workflows/...@`, `OWNER/REPO/actions/...@`) and
   every other repository's Terraform module a `.tf` file sources at a
   release (`source = "github.com/OWNER/REPO//PATH?ref=..."`), and the
   `version=X.Y.Z` line of a script that runs that version from one
   repository's releases (`.../OWNER/REPO/releases/download/v$version/...`,
   and no sha256), to that
   repository's latest release, except a `deploy.providers` package's,
   which its own bump hook moves, and the crates `nightly.pins.crates`
   names in `Cargo.lock`. Another repository's workflow or action pinned to
   a branch's commit (`@<commit> # main`) moves to that repository's latest
   release once it has one, and is left, without a warning, while it has
   none; `sync --check` says such a pin is there, as a warning only. Where the pin
   of the integrations scan (`OWNER/integrations/.github/workflows/scan.yml`) moves
   to another release and the repository has an integrations.json, that release's own
   `integrations migrate` runs in the same commit, from a checkout of the tag at the
   pinned commit and with none of the nightly's tokens: it chains the file's steps to
   the shape the scan reads, and, until 2026-12-31, excepts the programs the
   repository still runs outside `Caller.run` (`--except-until`). A release with no
   `migrate` is noted on stderr, and one that fails is warned of; the file then stays
   as it was. A pin moves to the commit of the new release's
   tag, with its version in a comment (for a module source, after the
   closing quote: `?ref=<commit>" # vX.Y.Z`), and one still pinned by tag
   moves to its commit. A pin of a pubrules action, workflow or module this
   pubrules does not ship stays where it is, and `sync --check` fails on it
   until it is taken from the repository it moved to;
2. every third-party GitHub Action (`pubrules actions`) a hand-written
   workflow or one of the repository's own composite actions (`action.yml`,
   outside `node_modules` and `target`) pins by commit with its version in
   a comment, as `uses: actions/checkout@<commit> # v5.1.0`, moved forward
   to its repository's latest release, by the commit of its tag. This
   replaces Dependabot's version updates, whose pull requests can add no
   pubrel row and get no SonarQube Cloud token, so they failed `pubrel
   check` and the sonar job. Major releases come too, gated on CI like
   everything else here. A pin by tag, to a branch (`# main`) or of a
   pre-release stays, as does one whose latest release or tag cannot be
   read, with a warning. The workflows `pubrules sync` writes move with
   pubrules;
3. where `update.images` is on, the tools Dockerfiles pin and the images the
   repository does not build (`pubrules images`, see
   [Pinned tools and images](#pinned-tools-and-images));
4. the other crates' updates (`pubrules crates`) that `cargo vet` covers
   with an audit, adding no exemption, and that `cargo deny` passes. The
   body lists each update skipped with what `cargo vet suggest` says it
   needs;
5. the npm packages, each to the newest version its range in
   `package.json` allows (`npm update --package-lock-only
   --ignore-scripts`). Where npm fails, the body says so with npm's own
   words, unless the version it could not find is one that waits;
6. `tests/requirements.lock`, re-resolved from `requirements.txt` (`pubrules
   lock`).

Each commit regenerates each crate's `SUPPLY-CHAIN.md` where there is one, whether
the crate is published or not, and records an
`internal` pubrel row for each package it changes. An open pull request is
updated, never a second one opened, by pubfleet's loop.

Where no set of versions meets every requirement, the lock stays as it was, with a
warning, and the run goes on. `--result FILE` gets that as data:
`{"version": 1, "no_versions": ["tests/requirements.txt"]}` names each such file, or
none. An index that fails or refuses is not counted as one.

pubrules reads a registry or a download again when the connection drops or the server
answers 5xx, after 2 seconds and after 10 more. Any other answer stands.

### Between two tiers of a release wave

`pubrules wave-pins --versions FILE --body FILE` moves a repository's pins to
what a release wave has just released, and nothing else, in one commit. FILE
names those versions by repository, such as `{"owner/name": "1.2.3"}`. It moves
the pins `pubrules pins` moves, but only those of these repositories and only
to these versions, however new the latest release is. Every other version a
lock has stays, unless a new version of ours needs another one, which must be
old enough as below. It prints what moved, which packages of others moved
with it and which rules a new pubrules had waived, as JSON.

It exits 1 and commits nothing where that can't be done: no set of versions fits,
another of our packages would move, GitHub doesn't say what a release carries, or this isn't the pubrules the repository
runs (or moves to). It leaves `deploy.providers`, which pubdeploy's own bump
moves, and npm packages `package.json` names by a git tag.

### Pinned tools and images

`pubrules images` moves, in the repository's Dockerfiles and manifests:

- **A tool a Dockerfile downloads,** pinned as `ARG GH=2.103.3 GH_SHA256=<hash>`, with
  `${GH}` in its address in the same file. New versions come from the GitHub releases
  the address is of, or, for kubectl, rustup and gcloud, from their publisher's channel.
- **An image at a full version,** `image: quay.io/o/app:v1.2.3`, in `FROM` and
  `COPY --from=` too, from ghcr.io, quay.io or Docker Hub. It comes out with its digest.
  A Docker Hub image built again under the same version, on a patched base, is taken too.

Each stays within its major version, and kubectl, Python and Terraform within their minor
one. A newer one beyond that is said on stderr, for a person to take. gcloud alone has no
such limit, since its first number counts its releases, one every week or two. The
3 days count from when Docker Hub or quay.io says the tag was pushed. ghcr.io doesn't say,
so there they count from the GitHub release. What it leaves alone: our own images, an image at a moving
tag (`python:3.14-slim`), and one pinned by a variable or by a digest alone, so write
`app:v1.2.3@sha256:...` rather than `app@sha256:...`. It is off until `pubrules.json`
sets `"update": { "images": true }` (`"update": true` leaves it off), because where merging deploys, it restarts the service.

### A new release waits

A malicious release is usually found and removed within hours, so nothing here
takes a third-party version until it is 3 days old: `pubrules lock` (yours too,
not only the nightly's), the `uv pip compile` locks, npm packages, crates,
GitHub Actions, the tools `ci.tools` pins and the tools and images `pubrules
images` moves, each with the packages it brings along. The newest version old enough is taken, so a package that releases every
day still moves, and none ever moves back. The pull request lists what waits
and until when, and `pubrules lock` says it on stderr.

- **Ours don't wait:** the packages `OWN` in `src/pubrules/age.py` lists by
  name, whatever comes from our GitHub owner's repositories, and the crates
  `nightly.pins.crates` names. What they depend on waits.
- **A security fix waits 6 hours:** the lowest version an advisory floor's
  advisories give as fixed above the one locked. Newer versions, and what the
  fix brings along, wait as any other. A floor whose fix still waits is left
  out of the repository's `floors.json` until it can be raised.
- **To take one now:** `pubrules lock --take NAME`. The nightly then keeps it.
- **What can't be read waits:** a version whose age the registry doesn't give.

It does not reach what CI fetches without a lock, such as `npx NAME`.

### Update and security settings

A repository chooses what its nightly does in `pubrules.json`, per language
(`rust`, `node`, `python`; each applies where the repository has that
ecosystem's lock), and for the third-party GitHub Actions (`actions`):

```json
{
  "kind": "utility",
  "update": { "rust": true, "node": true, "python": false },
  "nightly": { "pins": { "crates": ["some-crate"] } },
  "security": {
    "fuzz": { "rust": true },
    "dependabot": { "schedule": "weekly", "ecosystems": ["github-actions"] },
    "sonar": { "args": "-Dsonar.exclusions=vendor/**" }
  }
}
```

| Setting | Default | Off means |
|---|---|---|
| `update.<language>` | `true` | the nightly pull request leaves that language's dependencies alone; `"update": false` turns every language off, and the actions, leaving the pub* pins alone |
| `update.actions` | `true` | the nightly leaves the third-party GitHub Actions alone, and the managed `dependabot.yml` keeps Dependabot's version updates of them |
| `update.images` | `false` | the nightly leaves the tools Dockerfiles pin and the images built elsewhere alone ([Pinned tools and images](#pinned-tools-and-images)); it needs `true` to move them |
| `nightly.pins.crates` | three crates, with a warning | the crates the nightly moves with the pins rather than one at a time, each with the publisher record `cargo vet` fetches; one whose new version `cargo vet` does not cover stays, and the pull request says why; `[]` is none. `pubrules sync --check` refuses any other key in `nightly` or `nightly.pins` |
| `security.fuzz.<language>` | `true` | a scheduled run fuzzes as briefly as any other: `rust-ci.yml` runs cargo-fuzz for `fuzz-seconds` instead of `fuzz-seconds-scheduled`, and `python-ci.yml` and `node-ci.yml` give each property test `fuzz-runs` inputs instead of `fuzz-runs-scheduled` (see [Property tests](#property-tests)) |
| `security.dependabot` | weekly, `github-actions` | `pubrules sync` writes `.github/dependabot.yml` from `schedule` (`daily`, `weekly` or `monthly`), `ecosystems` (names, at the root, or Dependabot's own `{"package-ecosystem", "directory"}`) and `options` (any other Dependabot setting, on every entry). `false` leaves the file to the repository. The languages are the nightly's to update, so the default leaves them out. Every `github-actions` entry ignores the owner's `pubrules/*` and `pubrel/*` workflows and actions, whose pins move with `pubrules bump` alone; ignores in `options` are kept. While the nightly moves the actions (`update.actions`), every `github-actions` entry also sets `open-pull-requests-limit` to 0: Dependabot opens no version updates of them, and its security updates still come |
| `security.sonar` | none | `args` adds SonarQube Cloud properties to every sonar job's scan, after the `sonar-args` input; `organization` is the SonarQube Cloud organization key, by default the GitHub owner in lower case |

A setting pubrules does not know stops the nightly with a message, rather
than being ignored.

Advisory checks have no setting. Every run of `rust-ci.yml`, `node-ci.yml`
and `python-ci.yml`, the nightly included, checks the advisories and fails
on a finding: OSV-Scanner reads every lockfile in the repository against
the OSV database (RustSec, GitHub, PyPI and npm advisories), and each
language adds its own check: cargo deny, `npm audit` of `package-lock.json`,
or pip-audit of the hash-locked requirements. On a public repository's
pull request, GitHub's dependency review also fails a change that brings
in a vulnerable version. Its license check leaves out the owner's own
reusable workflows and actions, for which GitHub reads no license: `pubrules
sync` lists those the repository's workflows call in
`.github/dependency-review-licenses.txt`, and the review takes only the
owner's from it. The pub* pins also always come,
so a governed repository keeps up with the standard. A repository's own CI
runs on a schedule when its `ci.yml` has a `schedule:` trigger; the
settings say what that run does.

### Property tests

Python and Node fuzz with property tests: a test states what holds for
every input, and the library generates inputs to break it, shrinking any
failure to a small example. Python's is [Hypothesis](https://hypothesis.readthedocs.io),
which `tests/requirements-pubrules.txt` pins for every package; Node's is
[fast-check](https://fast-check.dev), which a package adds to its own
`devDependencies`.

Each property tries `PUBRULES_FUZZ_RUNS` inputs, which `python-ci.yml` and
`node-ci.yml` set: `fuzz-runs` (100) on every push and pull request, and
`fuzz-runs-scheduled` (10000) on a scheduled run unless
`security.fuzz.<language>` is `false`. pubrules' pytest plugin reads it for
Hypothesis, with no deadline. fast-check reads no variable of its own, so a
setup file the test command loads (`node --test --import ./tests/setup.mjs`,
or Vitest's `setupFiles`) does:

```js
import fc from "fast-check";
fc.configureGlobal({ numRuns: Number(process.env.PUBRULES_FUZZ_RUNS) || 100 });
```

A failing property prints the input that broke it; Hypothesis also prints a
`@reproduce_failure` blob that replays it exactly.

## Generated files

A repository's generated files are the cublets record (`src/PKG/cublets.json`), where its
pyproject.toml has a `[tool.pubdep]` table, and each file pubrules.json's `derived` block
names: `"derived": {"files": [{"path": "src/pubrules/standard.json", "write": ["python", "-m",
"pubrules.standard"]}]}`, with an optional `"check"` command that holds a file to rules of its
own (pubdep's `cublets --check` does for the cublets record).

- `pubrules derived --write` makes every one; `--check` makes them, then fails where a
  committed one changed, a check failed, or a built one is missing, and leaves each committed one
  as it was, an edit of yours too; `--list` prints them as
  JSON. The functional job runs `--check`.
- They are committed unless the block says `"built": true`. Then CI and the package build
  make them from the commit and git ignores them, so they never conflict on a merge: sync
  writes the `.gitignore` lines and stops tracking them (`sync --check` fails while the
  commit carries one), `make venv` makes them (`derived --write --built`), and wheel.yml
  makes them in the locked environment before it builds the wheel.
- A release records the SHA-256 of each built file, as no commit holds them. sync adds the
  security fact `built files` to release.json: `pubrules derived --sums`, which makes them in
  the folder it runs in and prints one line. pubrel keeps that line in the release's signed
  security claim and in its CHANGELOG.md, and its `check`, after 0.11.5, holds that file to the claim.
  On a release pull request, job-tested.yml makes the files again and compares
  (`derived --recorded`). wheel.yml compares the copies inside the wheel (`derived --wheel FILE`)
  before it attaches one. By hand, for a version released before this, it says that there is
  nothing to compare. A file's write command must write in the folder it runs in, since a
  release is cut in a worktree of its own.

### The generated sections of SECURITY.md and READMEs

What a SECURITY.md says of CI and releases, and what a README says of installing and versions, is made from the files that decide it, by the same
rules for every package, so no page claims a check that doesn't run. Each section stands
between two comments that a reader doesn't see:

```markdown
## What is checked

<!-- pubrules:begin checks -->
<!-- pubrules:end checks -->
```

SECURITY.md has these:

| Section | What it says | Made from |
|---|---|---|
| `report` | where to report a vulnerability privately | the repository's address in its manifest |
| `versions` | which versions get a fix | release.json |
| `checks` | what CI checks, and on which events; when each other workflow runs | the plan in ci.yml, the other workflows |
| `releases` | who signs a release, what is checked as it is cut, how it is published | release.json, pubrules.json, ci.yml |
| `code` | unsafe code, overflow checks, fuzz targets (Rust only) | Cargo.toml, `fuzz/` |

A README has any of these, beside the root's manifests or a released package's:

| Section | What it says | Made from |
|---|---|---|
| `install` | how to install it from PyPI, crates.io or a release's tag, and how to check a built program | the manifests, pubrules.json |
| `minimum` | which manifest says the oldest Python, Rust or Node it runs on | the manifests, the plan in ci.yml |
| `versioning` | what a version says, and where the changes are | release.json |
| `security` | where to report a vulnerability | SECURITY.md, the repository's address |
| `licence` | its licence | the manifests, LICENSE |
| `commands` | every command, option, variable and exit code | what the package's installed programs answer to `--describe` |

- `pubrules sync` makes the sections and `sync --check` fails where one differs, so CI holds
  them in every language. `pubrules pages --write` and `--check` do that part alone.
- `pubrules pages --start` writes a SECURITY.md where there is none. The part that says what
  the package protects against is a person's to write, and the new page says that nobody has.
- Headings, and all that stands outside the comments, are a person's, and are never changed.
- A page with none of these comments is left alone. With one, SECURITY.md must have every
  section that applies, once: `sync` names the two lines each missing one needs, and writes
  nothing until the page has them. A README has only those a person put in it, so a long one
  can take them one at a time.
- `commands` needs the programs, so `pubrules derived --write` makes it and CI's `derived
  --check` holds it, while `sync` leaves it as it is. It writes `interface.json` beside the
  README too: the same without the help texts and the version, one command a line. A release's
  tag then holds its interface, which a later version can be compared with. Only Python
  programs are asked so far.
- In a code block or between backticks, the comments are only shown, as above.
- A workflow or a job of ci.yml with no `name`, or an event or filter the rules have no words for, stops the
  page and is named. So does a README's section that nothing in the repository can answer. A page has no version and no count, so a release doesn't change it.

## Jobs

A job is one of a repository's own workflows that a person can start: publishing a release
again, deploying again, running an ingest. The package that does the work declares it once,
and the repository's settings decide whether it has it. `pubrules jobs` prints a checkout's
as JSON, and `pubrules.api.repository_jobs` answers for any repository from its pubrules.json
and the text of its workflows, so a console can offer the jobs of many.

- pubrules declares `publish-wheel` and `publish-crates` where it writes wheel.yml and
  crates.yml, and `publish-records` where it writes make-public.yml.
- pubdeploy declares a service's deploys. Any package declares its own through the entry-point group `sustenaut.jobs`: a function
  of the repository's pubrules.json and of its workflows' texts by path.
- A repository declares its own in the `jobs` block:

  ```json
  "jobs": {"ingest": {"workflow": ".github/workflows/run-ingest.yml", "title": "Run the ingest",
                      "help": "Fetches what is new and builds the tables from it.", "care": "changes",
                      "inputs": {"from": {"values": "options", "label": "First stage", "words": {"": "Every stage"}}}}}
  ```

  `care` is `reads` for a job that changes nothing, else `changes`. An input's `values` is
  `options`, the ones the workflow lists (true and false for a boolean), or `releases`, the
  versions released already; nobody types one. `sync --check` fails on a block that is wrong,
  or whose workflow nobody can start with those inputs.

A package's job may take two more kinds: `ran`, a commit this part of the repository ran
before, by its deployment records, and `yes`, which is sent as true and never asked. With
`"beside": true` it may start while its workflow has a run going, where the workflow itself
decides which of the two stands. Going back to an earlier version needs all three.

A job is offered only while its workflow is there, starts on `workflow_dispatch`, and requires
no input that the job does not name. src/pubrules/jobs.py gives a job's whole shape.

## Locking

`pubrules lock` resolves with pip's own resolver (`pip install --dry-run
--report`) and needs nothing else. The lock pins the pubrules wheel by URL and
sha256: a release carries the wheel as an asset, and `pip install
--require-hashes` verifies it.

### A wheel mirror, for when GitHub's release downloads fail

A wheel pinned by a GitHub release URL fails to install whenever GitHub's
release downloads do, and pip retries no 504. `tests/install-lock`, which
every managed install of a lock goes through (pubrules.mk's `venv`, the
reusable workflows' `sync --check` steps), tries the install three times,
15 s apart. With a wheel mirror in pubrules.json, a fourth try takes each
wheel the lock pins by a GitHub release URL from the mirror instead:

```json
"mirror": {"wheels": "https://storage.sustenaut.eu/wheels"}
```

The mirror serves each file at `<base>/f/<sha256>/<file>.whl`, so a lock
line alone gives its address, and the hashes stay as they are: pip checks
every file, and the mirror only has to be there, never trusted.
pip-audit's last try reads the locks rewritten the same way
(`tests/install-lock --rewrite LOCK`), and `./pubrules` fetches its own wheel
(by the sha256 tests/requirements.lock pins for `pubrules==X`) and
deploy.providers' wheels from the mirror when GitHub fails to give them.
Without the setting, the installs only retry, and `./pubrules` takes
`pubrules==X` from PyPI.

With a PyPI mirror too, the fourth try takes every other package from its
simple repository index (PEP 503) instead of PyPI, again checked against
the lock's hashes:

```json
"mirror": {"wheels": "https://storage.sustenaut.eu/wheels", "pypi": "https://storage.sustenaut.eu/pypi"}
```

The nightly asks PyPI for a package's newest release, and the mirror only when
PyPI cannot be read: a mirror that holds what the locks pin never has a release
no lock has moved to yet.

Filling the mirror is the mirror's own job. For storage.sustenaut.eu, an
hourly workflow in Sustenaut/storage copies every wheel attached to a
release of Sustenaut's public repositories, and the PyPI files and
Terraform providers the repositories' locks pin.

## CI

```yaml
jobs:
  ci:
    uses: Sustenaut/pubrules/.github/workflows/rust-ci.yml@<commit> # v0.1.0   (or python-ci.yml, node-ci.yml)
    secrets: { SONAR_TOKEN: '${{ secrets.SONAR_TOKEN }}' }          # by name, not inherit
  release:
    needs: ci
    uses: Sustenaut/pubrel/.github/workflows/release.yml@<commit> # v0.1.0
    with: { pubrel-version: v0.1.0 }
    permissions: { contents: write }
```

Pin each one to the full commit its release's tag names, with the version in a comment, as above, rather than to the tag (`@v0.1.0`), which can be moved: SonarQube Cloud flags a tag pin (S7637). `pubrules bump` and the nightly write pubrules' pins this way, and every reader still takes a pin by tag.

- **`rust-ci.yml`:** runs every check the standard requires. A `plan` job builds the hash-locked venv, runs `make sync-check`, and asks `pubrules required` which make targets each job runs. Then:
  - `gates` runs the required gate targets, then any the `gates` input adds;
  - `test` runs `cargo test` on Linux, macOS and Windows (`test-args` adds arguments);
  - `functional` runs the required functional targets, then any the `functional` input adds, optionally with extra apt packages and a released `pub`;
  - `msrv` runs `make msrv MSRV=<the lowest rust-version stated>` on that toolchain;
  - `fuzz` runs `make fuzz-smoke` on nightly: the inputs that once found a bug, then each target for `fuzz-seconds` (5 s, so the merge queue waits about a minute, as for the other jobs), and for `fuzz-seconds-scheduled` (900 s) on a schedule unless `pubrules.json` sets `"security": { "fuzz": { "rust": false } }`;
  - `cross` runs `cargo test` under qemu on `cross-targets`: i686 and s390x by default, or aarch64 `-unknown-linux-gnu`, with `cross-test-args`;
  - `audit` runs `make deny` and `make vet`, with `cargo-deny-version` and `cargo-vet-version`;
  - when the caller also runs on a `schedule`, those runs test on the latest stable and beta Rust (`scheduled-toolchains`).

  On a pull request that touches no Rust code (`*.rs`), Cargo files (`Cargo.toml`, `Cargo.lock`, the toolchain pin), `fuzz/` or workflow files (`.github/workflows/`), the plan skips `fuzz` and `cross`, the slow emulated jobs: a documentation or `pubrules.json` change does not wait for them. A release pull request (a `release/` branch), a push to main and the nightly run everything. `pubrules required --event E --head-ref B --changed-files F` decides, and says why on stderr.

  The `gates` and `functional` inputs can only add targets. The `msrv` and `fuzz` inputs are ignored: those jobs run because the standard requires them. Every job reports through `passed`, the one check a ruleset needs. The `sonar` job of `node-ci.yml`, `python-ci.yml`, `rust-ci.yml` and `service-ci.yml` waits for SonarQube Cloud's quality gate (`sonar.qualitygate.wait`, for at most 300 seconds), so a failing gate fails the job and `passed` with it, rather than showing only on the SonarCloud app's own check. The one in `job-sonar.yml`, which a `ci` block generates, gets the same result in two steps, so it can tell a failed gate from SonarQube Cloud being down: the scan only uploads, and a `gate` step asks SonarQube Cloud for the result. A gate that is ERROR or NONE, or any refusal (401, 403, 404), fails the job, whatever the pull request carries. When SonarQube Cloud gives no answer (it cannot be reached, answers 5xx, or has not finished the analysis in five minutes, each tried three times), the job fails too, unless the pull request carries the label `sonar-down`: then it passes with a warning and a note in the job's summary that the commit was not analysed. The label is read from GitHub's API when the outage is met (the pull request's own, or for a push to main the pull request merged into it; the sonar job has `pull-requests: read`), never from the event, because "Re-run failed jobs" replays the event as it was: a label added during the outage, followed by a re-run, lets the job through, main's run and the release after it included. A label that cannot be read counts as none. The scan's `.scannerwork` folder is removed before it, and the gate step follows the scanner's report only when it names https://sonarcloud.io, so a report a pull request committed cannot send SONAR_TOKEN elsewhere. The label is read only on an outage, so it cannot hide a finding; the next normal run on main analyses the code. On a push to main the job only reports (`report-only`): a failed gate, a refusal or an outage is an error on the run and a note in its summary, and the job passes, so it holds no release. The pull request was held to the gate before it merged. The scan also gives SonarQube Cloud the version of the manifest release.json names (else of pyproject.toml, package.json or Cargo.toml) as `sonar.projectVersion`, so new code means since the last release; a repository of several packages gives none, and `security.sonar.args` can set its own. Without a `SONAR_TOKEN` it still passes with a notice.
- **`python-ci.yml`:** takes its commands as inputs (`setup`, `test`, `browser-test`), so a repository with its own entry point keeps it. A non-empty `browser-test` adds a job that installs Playwright's Chromium. The coverage it writes to `browser-coverage-report` (by default `coverage/`) reaches SonarQube Cloud with the functional job's, and the sonar job waits for it. The `audit` job checks `audit-requirements` (by default `tests/requirements.lock`) with pip-audit on every run.
- **`node-ci.yml`:** for a Node package. It installs from `package-lock.json` with `npm ci --ignore-scripts`, so no dependency runs code by being installed, checks pubrules' managed files from `tests/requirements.lock`, and runs `npm test`. The `audit` job runs `npm audit --package-lock-only` on every run and fails on any advisory, development dependencies included. A non-empty `browser-test` adds a job that installs Playwright's Chromium with `npx --no-install`, which runs only what the lock installed. The coverage it writes to `browser-coverage-report` (by default `coverage/`, LCOV) reaches SonarQube Cloud with the test job's, and the sonar job waits for it. The commands are inputs (`setup`, `test`, `browser-test`, `browser-setup`). A repository with a `ci` block in pubrules.json gets the same jobs generated instead (below).

### Generated CI: only the jobs a repository runs

A repository of any kind gets its CI from a `ci` block in `pubrules.json`. `pubrules sync` writes one workflow, `.github/workflows/ci.yml` (named `ci`), whose one job, `ci`, calls this pubrules' entry workflow for the repository's kind: `node-ci.yml`, `python-ci.yml`, `rust-ci.yml`, `service-ci.yml` or `content-ci.yml`. It hands the entry a `plan`, JSON that sync works out from the ci block: for each GitHub event, the jobs that run and how (`run`; `untested`, only when no earlier run passed on the commit's tree; `scan`, the scan on main, below), Rust's required make targets, and the runners. The entry calls each job as its own reusable workflow (`job-node-test.yml`, `job-rust-gates.yml`, `job-sonar.yml` and so on) by `./`, which GitHub resolves to the entry's own commit, so the Actions pins live in pubrules and a repository pins pubrules once. A job the plan does not run on an event shows as skipped. `pubrules init` writes `"ci": {}`, and `pubrules new` `"ci": {"release": {"pubrel": "X.Y.Z"}}`, at the release above. The entries are written by `python -m pubrules.ci` from the job table in `src/pubrules/ci.py`; a test holds them to it.

Sync pins the entry, and pubrel's release workflow, to the full commit of the release's tag, with the version in a comment, so SonarQube Cloud's S7637 (a reusable workflow pinned to a tag, which can move) needs no exception:

```yaml
    uses: Sustenaut/pubrules/.github/workflows/rust-ci.yml@0f3574a72707a46bae149d3ed7a4644b4837795a # v0.15.2
```

pubrules 0.51.0 and before wrote one workflow per event (`pr.yml`, `queue.yml`, `main.yml`, `nightly.yml`). Sync removes those, by the header it wrote, and only those, and moves the repository's own workflows that ran after `main.yml` (a `workflow_run` on the workflow named `main`, such as a deploy or a wheel upload) to run after `ci`, in the same change. A pull request's new commit cancels its run in progress; a run on any other event is never cancelled, nor replaced while it waits.

Usually neither needs the network. pubrules' commit is in its wheel: the release CI writes the tag's commit into the package (`release-commit`) before it builds the wheel. A source checkout of pubrules has none, and pins by tag. pubrel's commit is the one the repository's workflows already pin at that version; failing that, sync reads it once from pubrel's tags with `git ls-remote`, and when it cannot, pins by tag with a warning. Workflows written before, pinned by tag, still read and check as before.

Whose pubrules and pubrel these are is set in one place, `OWNER` in `src/pubrules/refs.py`: `Sustenaut`, since both moved there from `schryer`. Every repository moves to it on its next `pubrules sync`, and the nightly moves its hand-written `*-ci.yml` and pubrel pins with `pubrules pins` (`pubrules bump` too). A repository can name another owner first with `"workflows_owner": "sustenaut"` in pubrules.json; it also names the repository `git ls-remote` reads pubrel's tags from. `conform`, the nightly and the audit read a pin under any owner, so one still under the old owner keeps working.

```json
"ci": {
  "events": ["pr", "queue", "main", "nightly"],
  "cron": "17 3 * * *",
  "with": {"browser-test": "npm run test:browser", "coverage-report": "coverage/",
           "sonar-args": "-Dsonar.tests=test"},
  "jobs": {"review": false, "sonar": {"events": ["pr", "main"]}},
  "release": {"pubrel": "0.5.4"},
  "tools": [{"crate": "some-cli", "git": "https://github.com/example-org/some-cli", "tag": "v1.2.3"}]
}
```

- **`events`:** the events ci.yml runs on. `pr` is pull requests, `queue` the merge queue's runs of them (`merge_group`), `main` pushes to main, and `nightly` `cron`, or by hand (`workflow_dispatch`). The default is pr, queue and main, and all four for Rust. The queue runs every job a pull request runs, and the heavy ones besides (Rust's `msrv`, `fuzz` and `cross`), so each push to a pull request gets its answer sooner while nothing merges before the heavy jobs pass. Where the queue would run nothing a pull request does not (Node, Python and service repositories, by default), the merge queue runs the pull request's jobs. A repository without a merge queue (a user's, or a private one) leaves `queue` out, so its pull requests run the heavy jobs themselves.
- **`with`:** the jobs' inputs, which ci.yml gives the entry. Each input goes to every job that takes it, and one that no job takes stops sync.
- **`jobs`:** narrows the events a job runs on, or drops it with `false` (a private repository drops `review`, since GitHub's dependency graph serves only public ones). By default every job runs on every event, except `review`, which runs on pull requests only, and Rust's `msrv`, `fuzz` and `cross`, which run everywhere but on pull requests. `browser` runs only when `with` gives a `browser-test`.
- **`tools`:** Rust's: what the functional suite drives. Each `crate` is installed from its `git` repository at its `tag` with `cargo install --locked`, and the nightly moves the tag to that repository's latest release.
- **`runs-on`:** the runners, for a repository with self-hosted ones. A label (`"runs-on": "my-runners"`) runs every job there; an object of labels by job name, with `default` for the rest (`{"default": "my-runners", "review": "ubuntu-latest"}`), places them one by one. Sync writes it into the plan (`runs-on`, by job), and the entry gives each job its runner, `ubuntu-latest` where the plan names none (every job workflow takes a `runs-on` input); ci.yml's `site` takes it directly. Rust's `test` runs on its `os-matrix` instead. pubrel's release workflow takes it (`release` places it on its own) from pubrel 0.7.0, which installs Rust on a runner without it. An older pubrel's runs on GitHub's runners. Without it nothing is written, and every job runs on `ubuntu-latest`. The jobs on `default` (every job, for a single label) follow the GitHub variable `CI_RUNS_ON`, an organization's or the repository's, when the run starts: where it holds `ubuntu-latest` or a label `runs-on` names, they run there; any other value, or none, leaves them on the default, so a mistyped variable moves nothing. The plan lists them and the labels allowed (`switch`); a job `runs-on` names itself stays where it is named. ci.yml's `site`, service-needs, make-public, wheel.yml's wheel job and pubrel's release take the same expression. An organization switches its repositories between its own runners and GitHub's by setting that one variable (an organization variable visible to private repositories only leaves public ones alone), with no sync. A workflow of the repository's own whose `runs-on` names a runner other than GitHub's (`ubuntu-`, `windows-`, `macos-` labels) literally fails `sync --check`, with or without a ci block, and the check prints the expression to write instead; ending the line with `# pinned` keeps it on that label on purpose. Where `runs-on` has a default, `sync --check` also fails on a job of such a workflow on GitHub's Ubuntu runner, and on a call of another repository's reusable workflow that gives it no `runs-on`, since `CI_RUNS_ON` moves neither; `# pinned` on the `runs-on` line, or on the calling job's first line, keeps it there. The runner must have what `ubuntu-latest` gives these jobs (git, curl, jq, python3 with venv, gh, shellcheck, unzip, a C toolchain, Docker).
- **`language`:** a utility's, `node` or `python`. Without it, a `package.json` with no `pyproject.toml` beside it means Node. A rust, service or content repository's CI is its kind's.
- **`release`:** adds pubrel's release workflow to ci.yml, as the job `release`, after `ci` passed, on pull requests, in the merge queue and on main (never on the nightly). It uses the pubrel `pubrel` names, or where it names none the one the workflows sync wrote already pin, or else pubrel's latest release (below), and `with` adds inputs (Rust's always checks semver, `semver-checks-version: 0.51.0`). `false` leaves it out. A service deploys rather than releases, so it has none, and a content repository, which pubrules neither releases nor deploys, has none either. `{"uses": "local"}` calls the repository's own `.github/workflows/release.yml` in place of pubrel's published one, as pubrel does, so a change to its release workflow is tested before it ships; only `with` goes with it. The nightly moves `release.pubrel` in pubrules.json, writing it there where it named none, then runs `pubrules sync`.

Neither the merge queue nor main tests again what an earlier run already tested. A pull request up to date with main merges as the very files its own run tested, and merging moves main to the very commit the queue tested. So on main, and in the queue where it runs the pull request's jobs, the plan starts with `tested` (`job-tested.yml`, `ci / tested / tested`). It looks for a successful run of ci.yml, on a pull request or in the queue, whose commit has this commit's tree. A run that skipped its own tests names, in a notice, the run it took them from, and that run counts, so long as its artifacts have not expired. When there is one, every job that run ran is skipped (a job only main runs still runs), and `passed` and the release follow. On main, `sonar` still runs (`scan` in the plan), reading the coverage that run uploaded, because SonarQube Cloud measures main from a push to it. The merge queue never scans: SonarQube Cloud analyses pull requests and main, and refuses the queue's `gh-readonly-queue` branch. The pull request's run scanned the change, and main's push scans the merge, so the plan never runs `sonar` on `merge_group`, and `passed` takes that skip. So a ruleset with a merge queue must not require SonarQube Cloud's own check, `SonarCloud Code Analysis` (sync refuses it), or the queue waits for that check forever; the `sonar` job still fails `ci / passed` on a pull request's quality gate. `ci / passed` already takes the skip. When there is none (a pull request's own run, main moved on in between, several pull requests merged together, a repository without the queue, or a commit that reached main some other way) every job runs as it would without `tested`. A Rust crate's queue runs jobs its pull requests do not, so its queue tests everything. The nightly always runs everything.

A pull request that changes only files no test reads (the plan's `nocode`: audit reports, docs, the changelog and its fragments) takes the tests of its merge base's run, when none of its other files names them. So does one that changes only the advisory floors (`floors.json` and `tests/constraints.txt`), since no lock moved: `tested` then runs `pubrules floors check` itself, and every other job but the scan, a service's `checks` and the release is skipped. `osv` is skipped as well, not passed: the locks it reads did not move, and an advisory published since main's run is found by the next run that asks for one, not by this pull request. One that moves a lock too runs everything. A release pull request, as `pubrel prepare` writes it, does the same (the plan's `release`): besides those files it may change the release records under `corpus/` and the version lines of `pyproject.toml`, any `Cargo.toml` (`Cargo.toml` and `**/Cargo.toml`), `Cargo.lock`, `package.json` and `package-lock.json`. Every changed line of those manifests must be a `version` line, and no file outside the non-code files, the records, the manifests and `*.md` files may name a version they move to, so no test reads the new version. Its `release` job still checks what pubrel wrote, and the scan and gates run as always.

A Rust repository runs the jobs the Rust crate standard asks for here, worked out at sync time from the rules and `pubrules.json`'s exceptions: `gates`, `test`, `functional`, `msrv`, `fuzz`, `cross` and `audit` as required, beside `osv`, `review` and `sonar`, and `toolchains` (the latest stable and beta Rust) on the nightly. Sync writes each job's required make targets into the plan (`required`), so an exception added or expired shows as a change there, and `make sync-check` in `gates` fails until `pubrules sync` writes it. An empty `cross-targets` (`"[]"`) drops `cross`. `msrv`, `fuzz` and `cross` run in the merge queue rather than on each push to a pull request (unless `events` leaves out `queue`). On a pull request that touches no Rust code, Cargo files, `fuzz/` or workflow files, `fuzz` and `cross` pass at once with a notice (from `pubrules required`, which says `slow=false`) rather than being skipped; release pull requests, pushes and the nightly run them in full.

Uploading a coverage report and restoring or saving a cache only help a run: none of them fails a job. GitHub's artifact and cache services can refuse a run (when the account's Actions billing is blocked they answer with an HTML page, on self-hosted runners too), so every `upload-artifact` of a report and every `actions/cache` step in pubrules' workflows, and every restore and save in `actions/cache`, runs with `continue-on-error`, and the workflow steps stop trying after five minutes. A test that fails still fails its job; a refused upload only leaves the scan without that coverage.

A service runs `checks` (the sync check and shellcheck) and `sonar`, and `terraform` and `tests` when `with` gives a `terraform-dir` and a `test`. Its tests hand `sonar` the coverage they write to `coverage-report` (by default `coverage/`, Cobertura XML or LCOV `lcov.info`). `with`'s `apt-packages` names Ubuntu packages its tests job installs first, through pubactions' `actions/apt-install`, from the Actions cache when an earlier run installed them (`"apt-packages": "tippecanoe"`); a content repository's tests take it too. `with`'s `fetch-depth` is how many commits the tests job's checkout fetches: `1`, the default, is the commit alone, and `0` the whole history, for tests that read earlier commits with git (`"fetch-depth": 0`); a service's and a content repository's tests take it. A Python package or a service also runs `lint` when `with` gives a `lint` command ("The Python standard" above). A private service drops the scan with `"jobs": {"sonar": false}`. A content repository runs `checks` (shellcheck on `**/*.sh` unless `with` gives `shellcheck`) and, when `with` gives a `test`, `tests`, and has no `sonar`.

pubtest's cassettes ([GRAMMAR.md](https://github.com/Sustenaut/pubtest/blob/main/GRAMMAR.md), "Record and replay") live in the private data repository `<owner>/<repo>-data` when `pubrules.json` says `"pubtest": {"cassettes": true}`. Then every job that runs the suite (Node's `test` and `browser`, Python's `functional` and `browser`, Rust's `functional`, a service's or content repository's `tests`) is given `data-repo: true` and the data reader app's `DATA_APP_CLIENT_ID` and `DATA_APP_KEY`, by name. The app is "Sustenaut data reader", installed on the whole organization with contents and metadata read and nothing else; its values are in Bitwarden as `github-data-reader-app-*`. Each job mints the app's token for that one repository, which can only read its contents (`permission-contents: read`), with `actions/create-github-app-token`'s `client-id` (the deprecated `app-id` is not used). It checks the repository out without keeping credentials, into the workspace, since `actions/checkout` refuses a path outside it, and moves it beside the checkout. That is where pubtest looks, as on a developer's machine. `DATA_APP_CLIENT_ID` starts `Iv`, and may be a secret or the repository's variable, which is how `./with-secrets ./pubsec app-secrets` sends an app's `client_id`; `DATA_APP_KEY` is a secret. Send them as organization secrets selected for the repositories that opt in (on GitHub Free, an organization's secrets reach only its public repositories), or per repository with `./with-secrets ./pubsec app-secrets`, from a `github_app` block whose `client_id` goes to `DATA_APP_CLIENT_ID` and `key` to `DATA_APP_KEY`. A missing client id or key, or a client id that does not start `Iv`, fails the job, naming what to set, and so does a data repository the app cannot read. A pull request from a fork, or Dependabot's, gets no secrets from GitHub, so the job fails, saying so, rather than pass a suite it could not run. A maintainer runs the suite by pushing the branch to the repository and opening the pull request from there. `"cassettes": "DIR"` keeps the cassettes in the repository itself. Its checkout brings them, so that form changes no workflow, and neither does a repository without the block.

A repository that deploys a static site with pubhost's `deploy-static` also gets a `site` job in ci.yml (`ci / site`, on pull requests and in the merge queue), which `ci` waits for and hands to `passed` (`before`), so it is part of `ci / passed`, so a site that would fail to deploy fails the pull request instead of the deploy after merge. It checks the repository out, builds the site, and runs the `deploy-static` the repository's own deploy workflow pins, as it pins it, with `check-only: 'true'`, which runs its site check and deploys nothing, so it needs no secret. The job comes when any workflow of the repository's own uses `deploy-static`, or pubrules.json has a `site` block, which then needs such a workflow to take the pin from:

```json
"site": {"check_dir": "public", "pr_build": "npm run build:sample", "build": "npm run build",
         "url": "https://example.eu/"}
```

- **`check_dir`:** the directory to check, inside the repository. Without it, the `dir` the deploy workflow gives `deploy-static`.
- **`pr_build`:** the command that builds the site for the check, such as a build from a small sample of its data where the full build is slow. Without it, `build`; without either, the directory is checked as it is in the repository.
- **`url`:** the site's https:// address, so the check finds its og:image files.

Each is one line of text, and sync refuses any other key.

The checks keep the names a ruleset requires: the job calling the entry is `ci`, so the entry's jobs read `ci / test / test`, `ci / sonar / sonar` and so on, and the entry ends in `ci / passed`, which runs whatever came before (`if: always()`) and passes only when every job succeeded, or was skipped because the plan does not run it on that event, or, where an earlier run passed on the tree, because it ran there. pubrel's release job is `release`, so its check reads `release / release`. ci.yml reads contents alone; its `ci` job reads actions, contents and pull requests, and `release` alone writes contents. ci.yml is a managed file, so `pubrules sync --check` fails when it is edited; a hand-written `ci.yml` beside a ci block stops sync, which would write over it. A repository without a ci block keeps its own `ci.yml`.

### The crates workflow

A Rust repository with a crates block gets `.github/workflows/crates.yml` from `pubrules sync`.
On a published release (or by hand, with the version of a release made already) it checks the
tag's commit is on the default branch, packages each published crate from the tag with
`cargo package --locked` (pubrules.json's `published`, or every package without
`publish = false`, dependencies first) and attaches the `.crate` files to the release. With
`"crates_io": true` a second job, in the `crates-io` environment, uploads each version crates.io does
not hold yet by trusted publishing (`rust-lang/crates-io-auth-action`): the short-lived
token exists only for `cargo publish --no-verify`, so no build script runs beside it, and each
upload's checksum on crates.io must be the attached file's sha256. A private repository's crates
are refused.

With `"binaries"`, a list of Rust target triples, another job builds each published crate's
binaries from the tag for each target (`cargo build --locked --release`; musl targets get
`musl-tools`). It attaches `BIN-VERSION-TARGET.tar.gz` and its `.sha256` to the release, with a
build provenance attestation (`actions/attest-build-provenance`). CI can then download a tool at
a pinned sha256 instead of compiling it.

```json
"crates": {"crates_io": true, "binaries": ["x86_64-unknown-linux-musl"]}
```

Once per crate, a crate owner sets its trusted publisher on crates.io (owner and repository,
workflow `crates.yml`, environment `crates-io`); a crate's first version is published by hand,
as trusted publishing cannot create a crate. With no block there is no crates.yml.

### The wheel workflow

A Python package that pubrel releases gets `.github/workflows/wheel.yml` from `pubrules sync`,
by pubrules.json's wheel block. It builds the wheel of each release from the release's tag,
attaches it to the release, and with `"pypi": true` uploads that same file to PyPI by trusted
publishing (the publisher names the repository, `wheel.yml` and the `pypi` environment), checked
against the sha256 GitHub records for the asset. It starts when a release is published, or by hand
with the version of a release made already. Nothing a pull request does, a fork's included,
reaches its job that can write, and that job checks out the release's tag and nothing else.

```json
"wheel": {"pypi": true, "release_commit": "src/pubrules/release-commit"}
```

`release_commit` writes the tag's commit into that file of the wheel, and checks it is there.
`"wheel": false` leaves `wheel.yml` the repository's own. With no block, the package gets one
that attaches the wheel; where it has a `wheel.yml` of its own, `sync` writes the block that
does what that one did (`sync --check` says so first), and the managed one in its place.

It builds only from a tag whose commit is on the default branch (GitHub's compare of the
two is `identical` or `behind`), and only where the release tags are protected (the protect
block's `tags`, true by default), so a wheel is only ever built from what was merged.

A release the workflow's own token makes starts no workflow, so pubrel's release workflow must
make it as the release app: the ci block's release needs pubrel 0.6.1 or later, which ci.yml
gives the app's client id and key, and the repository needs both secrets (`RELEASE_APP_CLIENT_ID`,
`RELEASE_APP_KEY`, the organisation's or its own), or from 0.13.0 an engine that gives the app's token. `sync` checks the first; GitHub alone knows the
second, so a release whose author is github-actions[bot] and not the app has no wheel.

### SonarQube Cloud

Public code integrates with SonarQube Cloud, whatever its kind: `rust-ci.yml`, `python-ci.yml`, `node-ci.yml` and `service-ci.yml` each run a `sonar` job, part of `passed`, and so does the CI `pubrules sync` writes for every kind but content, which holds no code. Only a private repository, which SonarQube Cloud does not analyse for free, leaves it out (`"jobs": {"sonar": false}`). Given a `SONAR_TOKEN` secret, passed by name (`secrets: { SONAR_TOKEN: '${{ secrets.SONAR_TOKEN }}' }`, since `secrets: inherit` reaches only a workflow of the caller's own owner and GitHub drops it without a word for pubrules' once the owners differ), it sends the code to SonarQube Cloud as the project `OWNER_REPO` (the owner as GitHub spells it) in the organization whose key is the owner in lower case, or `security.sonar.organization` in pubrules.json, with the full history so it can tell new code from old; `sonar-args` adds properties. Without a token, as in a private repository or a pull request from a fork, it passes with a notice. To turn it on for a public repository:

1. In SonarQube Cloud, analyse the repository as a new project in the organization whose key is its GitHub owner in lower case (or the one `security.sonar.organization` names), keeping the key `OWNER_REPO`.
2. Under the project's Administration, Analysis Method, turn Automatic Analysis off: the two cannot run together.
3. Add the token as the repository's `SONAR_TOKEN` Actions secret.

The default quality gate asks for 80% coverage on new code, and a scan without a coverage report counts it as 0%, so each workflow hands the sonar job one:

| Workflow | Report | Written by |
|---|---|---|
| `rust-ci.yml` | `coverage/lcov.info` | `make coverage`, which the functional job runs in place of `make functional` when there is a token: the Rust tests and the Gherkin suite on a build cargo-llvm-cov instruments (`cargo-llvm-cov-version`) |
| `rust-ci.yml` | `coverage/*.xml` (Cobertura) | any of the `functional` targets, for a repository's Python, such as coverage.py's `coverage xml -o coverage/scripts.xml` (run it after `make coverage`, which empties `coverage/`) |
| `python-ci.yml` | `coverage-report`, by default `coverage/coverage.xml` (Cobertura) | the `test` command, such as coverage.py with `patch = ["subprocess"]`, which also measures the programs the suite starts (pubrules' own `make functional` does this) |
| `node-ci.yml` | `coverage-report`, by default `coverage/lcov.info` | the `test` command, such as `node --test --experimental-test-coverage --test-reporter=lcov --test-reporter-destination=coverage/lcov.info` |
| `service-ci.yml` | `coverage-report`, by default `coverage/`: Cobertura `*.xml` or LCOV `lcov.info` | the `test` command, as for Python or Node |

A test command that writes no report leaves the scan as it was.

In the CI `pubrules sync` writes, the scan also learns which code is tests, so SonarQube Cloud does not warn that files "look like test code" while `sonar.tests` is unset. Sync gives the sonar job a `layout` from the directories the repository has:

| Language | `sonar.sources` | `sonar.tests` |
|---|---|---|
| Python | `src` | `tests` |
| Rust | `src`, `crates` (a workspace) | `tests`, `fuzz`, `benches` |

Each lists only the directories that exist, since the scan fails on one that does not. Without any test directory, and for Node and services, sync gives no layout and SonarQube Cloud keeps its defaults. With tests but no code directory, the code is the whole repository less its tests (`sonar.exclusions`), so no file is read as both. `sonar-args` and `security.sonar.args` come after the layout, and the scanner takes the last value a property is given, so a repository's own `sonar.sources` or `sonar.tests` wins. Set both if you set one, or a file can end up in both.

A Python library (kind `utility`) with a `tests/requirements.lock` also gets SonarQube Cloud's S8565 ("Python dependency lock file should be committed") set aside for `pyproject.toml`, through `sonar.issue.ignore.multicriteria`. A library declares ranges in `pyproject.toml` on purpose, for the projects that install it, and its suite installs from the hash-locked `tests/requirements.lock`, which the rule does not look for. Services keep the rule. A repository that sets `sonar.issue.ignore.multicriteria` in its own `sonar-args` replaces this one, so list `lockfile` among its keys to keep it.

Every action these workflows use, pubrel's release workflow included, is pinned to a commit, with its version in a comment, and a test fails on one that is not.

## Developing

```sh
make venv     # hash-locked environment, this checkout installed editable
make check    # standard.json current, then the Gherkin suite
make models   # search the Quint model in models/ (needs Node and Java)
```

The suite drives the plugin through pytest's `pytester`. Each scenario
builds a throwaway suite, runs it in a subprocess, and judges what pytest
reports. It drives the command in a scratch repository. pubrules is its own
first consumer: its CI runs through `python-ci.yml` from this checkout, and
it is released with [pubrel](https://github.com/Sustenaut/pubrel). Its
package publet, `pkg.pubrules`, lives in `corpus/`.

## Commands

<!-- pubrules:begin commands -->

| Command | What it does | What it changes |
| --- | --- | --- |
| `pubrules audit` | Check a release's quality audit (RS-REL-01). Give --check or --standard; audit-prepare writes one. | nothing |
| `pubrules audit-draft` | Have Claude draft the rules left for review in an audit report. It sends the package's diff to the Claude API, which costs money. | something beyond this computer, once you say yes |
| `pubrules audit-prepare` | Write a release's audit report with every rule a machine can decide. It runs cargo and the repository's make targets, and takes some minutes. | files on this computer |
| `pubrules bump` | Move this repository to this pubrules: managed files, lock, workflow pins. | files on this computer |
| `pubrules conform` | Check the standard's required files and settings, and the exceptions. | nothing |
| `pubrules decisions check` | Fail on a malformed statement, a broken link or a stale TIMELINE.md. | nothing |
| `pubrules decisions require-new BASE` | Fail unless the commits since BASE add a Y-statement, or only move versions and a standing statement covers that. | nothing |
| `pubrules decisions tests NNNN` | List the scenarios tagged @adr-NNNN. | nothing |
| `pubrules decisions timeline` | Write TIMELINE.md from the log. | files on this computer |
| `pubrules derived` | The generated files: make them, check them, or list them. It runs the commands pubrules.json names. Give one of --write, --check, --list, --sums, --recorded and --wheel. | files on this computer |
| `pubrules doc-coverage [CRATE...]` | Write each library's TESTING.md, or with --check verify it. | files on this computer |
| `pubrules gherkin` | Check that every test is a Gherkin scenario (TEST-01..03), and list the exceptions. | nothing |
| `pubrules init` | Write the shared files into this repository. | files on this computer |
| `pubrules jobs` | Print the workflows of this repository that a person can start, as JSON: what a package or the jobs block declares. | nothing |
| `pubrules lock` | Pin tests/requirements.txt with hashes, each new third-party version once it is 3 days old. --take skips that wait, which is there because a malicious release is mostly found within days. | files on this computer |
| `pubrules new` | Start a new Rust package that meets the standard, in an empty repository. It makes the package's release key, which is a person's. | files on this computer |
| `pubrules pages` | The generated sections of SECURITY.md and READMEs, which sync makes too. Give one of --start, --write and --check. | files on this computer |
| `pubrules protect [REPO...]` | Put pubrules' rulesets on the default branch and the release tags of each repository. It shows how each differs, then asks. | something beyond this computer, once you say yes |
| `pubrules supply-chain CRATE...` | Write each crate's SUPPLY-CHAIN.md, or with --check verify it. | files on this computer |
| `pubrules sync` | Rewrite the managed files, or with --check verify them. | files on this computer |

Only CI and other programs run `pubrules actions`, `pubrules cache plan`, `pubrules cache prune`, `pubrules cache run NAME [-- COMMAND...]`, `pubrules crates`, `pubrules floors apply FILE`, `pubrules floors check [FILE]`, `pubrules images`, `pubrules label-release ask`, `pubrules label-release bundle`, `pubrules label-release cut`, `pubrules label-release label`, `pubrules label-release plan`, `pubrules label-release tier-look`, `pubrules label-release tier-plan`, `pubrules label-release wave-approve`, `pubrules label-release wave-done`, `pubrules label-release wave-plan`, `pubrules label-release wave-take`, `pubrules label-release whole-approve`, `pubrules label-release whole-list`, `pubrules nightly`, `pubrules pins`, `pubrules record TEXT`, `pubrules required`, `pubrules service-needs`, `pubrules tools check`, `pubrules tools install NAME@VERSION...` and `pubrules wave-pins`.

<details>
<summary>Every option</summary>

`pubrules actions`

| Option | What it does |
| --- | --- |
| `--check` | change nothing; exit 1 if something would change |

`pubrules audit`

| Option | What it does |
| --- | --- |
| `--check PACKAGE VERSION` | pass only if audit/PACKAGE-VERSION.md is current, blocks nothing and has nothing left to review; without them, the release pubrel prepare is cutting ($PUBREL_PACKAGE, $PUBREL_VERSION) |
| `--standard` | print the sha256 of the standard this pubrules ships, for a report's header |

`pubrules audit-draft`

| Option | What it does |
| --- | --- |
| `-n`, `--dry-run` | show what would change, and change nothing |
| `-y`, `--yes` | go ahead without asking |
| `--package NAME` | the package being released (required) |
| `--report FILE` | the report to draft into; by default audit/PACKAGE-VERSION.md |
| `--model ID` | the Claude model; by default $PUBRULES_AUDIT_MODEL, or claude-opus-5-5 |

`pubrules audit-prepare`

| Option | What it does |
| --- | --- |
| `--check` | change nothing; exit 1 if something would change |
| `--package NAME` | the package being released (required) |
| `--version VERSION` | the version being released; by default `pubrel next --package NAME` |
| `--out FILE` | write here, not audit/PACKAGE-VERSION.md |
| `--quick` | skip the docs.rs, MSRV and publish builds and the make targets |
| `--force` | write over an existing report, a person's review in it too |
| `--rescope` | hash the tree again into the existing report, once a person has checked its verdicts hold for what changed after it was made |

`pubrules bump`

| Option | What it does |
| --- | --- |
| `--check` | change nothing; exit 1 if something would change |

`pubrules cache plan`

| Option | What it does |
| --- | --- |
| `--github-output` | also append them to $GITHUB_OUTPUT |
| `--fresh` | restore no fetched entry |
| `--refresh` | restore no entry, fetched or made |

`pubrules cache prune`

| Option | What it does |
| --- | --- |
| `--check` | change nothing; exit 1 if something would change |

`pubrules cache run`

| Option | What it does |
| --- | --- |
| `NAME` | the entry of pubrules.json's cache block |
| `[-- COMMAND...]` | the command and its own words, after -- |
| `--check` | change nothing; exit 1 if something would change |
| `--unit VALUE` | what the entry's {unit} stands for |
| `--output FILE` | a file the command writes; may be given again (repeatable) |

`pubrules crates`

| Option | What it does |
| --- | --- |
| `--check` | change nothing; exit 1 if something would change |
| `--report FILE` | write what was updated and skipped, as JSON |

`pubrules decisions require-new`

| Option | What it does |
| --- | --- |
| `BASE` | the commit the pull request starts from |

`pubrules decisions tests`

| Option | What it does |
| --- | --- |
| `NNNN` | the ADR's number |

`pubrules decisions timeline`

| Option | What it does |
| --- | --- |
| `--check` | change nothing; exit 1 if something would change |

`pubrules derived`

| Option | What it does |
| --- | --- |
| `--check` | change nothing; exit 1 if something would change |
| `--write` | make every generated file |
| `--built` | with --write: only the files builds make |
| `--list` | print them, as JSON |
| `--sums` | make the built files and print each one's SHA-256, on one line: the fact a release records |
| `--recorded` | make the built files, then fail where one is not what CHANGELOG.md's release records |
| `--wheel FILE` | fail where a built file's copy in this wheel is not what CHANGELOG.md's release records |

`pubrules doc-coverage`

| Option | What it does |
| --- | --- |
| `[CRATE...]` | the crates; by default every published library here |
| `--check` | change nothing; exit 1 if something would change |

`pubrules floors apply`

| Option | What it does |
| --- | --- |
| `FILE` | the floors file |
| `--check` | change nothing; exit 1 if something would change |

`pubrules floors check`

| Option | What it does |
| --- | --- |
| `[FILE]` | the floors file (default: floors.json) |

`pubrules images`

| Option | What it does |
| --- | --- |
| `--check` | change nothing; exit 1 if something would change |

`pubrules init`

| Option | What it does |
| --- | --- |
| `--check` | change nothing; exit 1 if something would change |
| `--kind KIND` | rust, utility, service or content (required) |
| `--bin NAME` | the program under test, for \<NAME>\_BIN_DIR |
| `--project NAME` | service: the Bitwarden Secrets Manager project (name or id) with-secrets reads, written to pubrules.json's bitwarden block |

`pubrules label-release ask`

| Option | What it does |
| --- | --- |
| `-n`, `--dry-run` | show what would change, and change nothing |
| `-y`, `--yes` | go ahead without asking |
| `--package NAME` | the package (required) |
| `--plan SHA256` | the approved plan's SHA-256, which the check job printed (required) |
| `--hand-off FILE` | write a cut the engine hands this run here, and stop |
| `--comment FILE` | write the pull request's comment here |
| `--engine URL` | the convergence engine's address (default: https://convergence.sustenaut.eu) |
| `--minutes N` | how long the run waits (default: 60) |

`pubrules label-release bundle`

| Option | What it does |
| --- | --- |
| `-n`, `--dry-run` | show what would change, and change nothing |
| `-y`, `--yes` | go ahead without asking |
| `--package NAME` | the package (required) |
| `--release ID` | the release's id, the ask step's output (required) |
| `--cut FILE` | the file the ask step wrote with --hand-off (required) |
| `--ready FILE` | what `pubrel ready --json` printed (required) |
| `--bundle FILE` | the git bundle of the release commit (required) |
| `--comment FILE` | write the pull request's comment here |
| `--engine URL` | the convergence engine's address (default: https://convergence.sustenaut.eu) |

`pubrules label-release cut`

| Option | What it does |
| --- | --- |
| `-n`, `--dry-run` | show what would change, and change nothing |
| `-y`, `--yes` | go ahead without asking |
| `--package NAME` | a package to cut; repeat for several (required) |
| `--plan SHA256` | the approved plan's SHA-256, which the check job printed (required) |
| `--release ID` | the release's id, the ask step's output (required) |
| `--cut FILE` | the file the ask step wrote with --hand-off (required) |
| `--approval URL` | the approving run's address (required) |
| `--approved-sha COMMIT` | the approved commit (required) |
| `--ready FILE` | write what `pubrel ready --json` prints here (required) |
| `--bundle FILE` | write the git bundle of the release commit here (required) |
| `--comment FILE` | write the pull request's comment here |
| `--engine URL` | the convergence engine's address (default: https://convergence.sustenaut.eu) |

`pubrules label-release label`

| Option | What it does |
| --- | --- |
| `--pulls FILE` | GitHub's pull requests of the commit, as JSON (required) |
| `--sha COMMIT` | the merge commit (default: $GITHUB_SHA) |
| `--release-json FILE` | the packages (default: release.json) |
| `--comment FILE` | write the pull request's comment here |

`pubrules label-release plan`

| Option | What it does |
| --- | --- |
| `--ready FILE` | what `pubrel ready --json` printed (required) |
| `--package NAME` | the package (required) |
| `--pubrel TEXT` | the pubrel that printed it, as `pubrel --version` says |
| `--comment FILE` | write the pull request's comment here |

`pubrules label-release tier-look`

| Option | What it does |
| --- | --- |
| `-n`, `--dry-run` | show what would change, and change nothing |
| `-y`, `--yes` | go ahead without asking |
| `--wave ID` | the whole wave's id, the run's input (required) |
| `--comment FILE` | write the pull request's comment here |
| `--engine URL` | the convergence engine's address (default: https://convergence.sustenaut.eu) |
| `--minutes N` | how long the run waits (default: 30) |

`pubrules label-release tier-plan`

| Option | What it does |
| --- | --- |
| `-n`, `--dry-run` | show what would change, and change nothing |
| `-y`, `--yes` | go ahead without asking |
| `--tier N` | its number, the look job's output (required) |
| `--found FILE` | the tier `pubfleet waves next --wave` wrote (required) |
| `--wave ID` | the whole wave's id, the run's input (required) |
| `--comment FILE` | write the pull request's comment here |
| `--engine URL` | the convergence engine's address (default: https://convergence.sustenaut.eu) |
| `--minutes N` | how long the run waits (default: 30) |

`pubrules label-release wave-approve`

| Option | What it does |
| --- | --- |
| `-n`, `--dry-run` | show what would change, and change nothing |
| `-y`, `--yes` | go ahead without asking |
| `--wave ID` | the wave's id, the plan job's output (required) |
| `--sha256 SHA256` | the wave's SHA-256, the plan job's output (required) |
| `--comment FILE` | write the pull request's comment here |
| `--engine URL` | the convergence engine's address (default: https://convergence.sustenaut.eu) |
| `--minutes N` | how long the run waits (default: 30) |

`pubrules label-release wave-done`

| Option | What it does |
| --- | --- |
| `-n`, `--dry-run` | show what would change, and change nothing |
| `-y`, `--yes` | go ahead without asking |
| `--wave ID` | the wave's id, the plan job's output (required) |
| `--comment FILE` | write the pull request's comment here |
| `--engine URL` | the convergence engine's address (default: https://convergence.sustenaut.eu) |
| `--minutes N` | how long the run waits (default: 30) |

`pubrules label-release wave-plan`

| Option | What it does |
| --- | --- |
| `-n`, `--dry-run` | show what would change, and change nothing |
| `-y`, `--yes` | go ahead without asking |
| `--wave FILE` | the wave `pubfleet waves next` wrote (required) |
| `--comment FILE` | write the pull request's comment here |
| `--engine URL` | the convergence engine's address (default: https://convergence.sustenaut.eu) |
| `--minutes N` | how long the run waits (default: 30) |

`pubrules label-release wave-take`

| Option | What it does |
| --- | --- |
| `-n`, `--dry-run` | show what would change, and change nothing |
| `-y`, `--yes` | go ahead without asking |
| `--release ID` | the release's id, from the approve job's legs (required) |
| `--hand-off FILE` | write the cut here (required) |
| `--comment FILE` | write the pull request's comment here |
| `--engine URL` | the convergence engine's address (default: https://convergence.sustenaut.eu) |
| `--minutes N` | how long the run waits (default: 30) |

`pubrules label-release whole-approve`

| Option | What it does |
| --- | --- |
| `-n`, `--dry-run` | show what would change, and change nothing |
| `-y`, `--yes` | go ahead without asking |
| `--sha256 SHA256` | the list's SHA-256, the run's input (required) |
| `--wave ID` | the whole wave's id, the run's input (required) |
| `--comment FILE` | write the pull request's comment here |
| `--engine URL` | the convergence engine's address (default: https://convergence.sustenaut.eu) |
| `--minutes N` | how long the run waits (default: 30) |

`pubrules label-release whole-list`

| Option | What it does |
| --- | --- |
| `--sha256 SHA256` | the list's SHA-256, the run's input (required) |
| `--wave ID` | the whole wave's id, the run's input (required) |
| `--comment FILE` | write the pull request's comment here |
| `--engine URL` | the convergence engine's address (default: https://convergence.sustenaut.eu) |
| `--minutes N` | how long the run waits (default: 30) |

`pubrules lock`

| Option | What it does |
| --- | --- |
| `--check` | change nothing; exit 1 if something would change |
| `--take NAME` | take this package's newest version now, however new it is; may be given again (repeatable) |

`pubrules new`

| Option | What it does |
| --- | --- |
| `--check` | change nothing; exit 1 if something would change |
| `--name NAME` | the package's name, which is also its binary's (required) |
| `--tag TAG` | its Section 9.1 tag, PKG-XXXXXX-MM-YYYY (required) |
| `--owner OWNER` | the GitHub owner of its repository; by default the owner of the origin remote |
| `--description TEXT` | one sentence on what it is for |
| `--no-key` | do not create the corpus workspace and release key (for tests) |
| `--no-lock` | do not lock the test requirements, which needs the network |

`pubrules nightly`

| Option | What it does |
| --- | --- |
| `--check` | change nothing; exit 1 if something would change |
| `--pubrel VERSION` | pubrel's latest release, for its workflow pins (required) |
| `--body FILE` | where to write the pull request's body (required) |
| `--result FILE` | where to write what the run found, as JSON: the files no set of versions was found for |

`pubrules pages`

| Option | What it does |
| --- | --- |
| `--check` | change nothing; exit 1 if something would change |
| `--start` | write a SECURITY.md where there is none, with every section that applies |
| `--write` | make the generated sections again |
| `--programs` | with --write or --check: a README's commands and its interface.json instead, from the installed programs |

`pubrules pins`

| Option | What it does |
| --- | --- |
| `--check` | change nothing; exit 1 if something would change |
| `--pubrel VERSION` | pubrel's latest release, for its workflow pins |
| `--no-lock` | do not relock (it needs the network) |

`pubrules protect`

| Option | What it does |
| --- | --- |
| `[REPO...]` | OWNER/NAME, read from its own pubrules.json on GitHub; by default those the repos file marks, or this repository from ./pubrules.json |
| `-n`, `--dry-run` | show what would change, and change nothing |
| `-y`, `--yes` | go ahead without asking |
| `--check` | change nothing: print how each differs, and fail when one does |
| `--repos FILE` | the repos file: protect those it marks, each by its own pubrules.json |
| `--environments` | also bring its GitHub environments and release labels to what its pubrules.json says; without this they are only reported |
| `--require CHECK` | a check the named repositories require, instead of their own pubrules.json; repeat it |
| `--release-app ID` | with --require, the GitHub App whose token pushes release tags, which alone may bypass the tag ruleset |
| `--no-tags` | leave out the release tag ruleset, for repositories that release no tags |
| `--no-queue` | merge from a branch up to date with main instead of through the merge queue, for repositories GitHub offers no merge queue (a user's, or a private one) |

`pubrules record`

| Option | What it does |
| --- | --- |
| `TEXT` | what changed |
| `--check` | change nothing; exit 1 if something would change |
| `--category CATEGORY` | the row's pubrel category (default: internal; the security pass's is security) |

`pubrules required`

| Option | What it does |
| --- | --- |
| `--github-output` | also append them to $GITHUB_OUTPUT |
| `--event EVENT` | the GitHub event: on a pull_request, fuzz and cross may be skipped |
| `--head-ref BRANCH` | the pull request's branch; a release/ branch runs everything |
| `--changed-files FILE` | a file listing the paths the pull request changes, one per line |

`pubrules service-needs`

| Option | What it does |
| --- | --- |
| `-n`, `--dry-run` | show what would change, and change nothing |
| `-y`, `--yes` | go ahead without asking |
| `--unit UNIT` | the deploy unit (a fulfil), or what the gate is for (required) |
| `--kind KIND` | check (default), fulfil or gate |
| `--plan TEXT` | a gate's plan, which the approver reads (8 KB at most) |
| `--stage STAGE` | ask: ask, and follow it until its plan is walked (the approval box, and the request's id as the step output `request`); wait: follow --request to its end; both (default) |
| `--request ID` | wait: the request `ask` made |
| `--engine URL` | the convergence engine's address (default: https://convergence.sustenaut.eu) |
| `--minutes N` | how long the run waits (default: 300) |

`pubrules supply-chain`

| Option | What it does |
| --- | --- |
| `CRATE...` | the crates |
| `--check` | change nothing; exit 1 if something would change |

`pubrules sync`

| Option | What it does |
| --- | --- |
| `--check` | change nothing; exit 1 if something would change |

`pubrules tools check`

| Option | What it does |
| --- | --- |
| `--tools FILE` | other pins than the ones pubrules ships |

`pubrules tools install`

| Option | What it does |
| --- | --- |
| `NAME@VERSION...` | the tools |
| `--check` | change nothing; exit 1 if something would change |
| `--dir DIR` | where the binaries go (default: ~/.cargo/bin) |
| `--target TARGET` | the target whose pins apply (default: this machine's) |
| `--tools FILE` | other pins than the ones pubrules ships |

`pubrules wave-pins`

| Option | What it does |
| --- | --- |
| `--check` | change nothing; exit 1 if something would change |
| `--versions FILE` | those versions, as JSON: {"owner/name": "1.2.3"} (required) |
| `--body FILE` | where to write the pull request's body (required) |

Every command

| Option | What it does |
| --- | --- |
| `-h`, `--help` | show this help and exit |
| `-q`, `--quiet` | print errors only |
| `-v`, `--verbose` | say more; -vv adds the calls made through integrations (repeatable) |
| `-d`, `--debug` | print everything, tracebacks too |
| `--no-input` | never prompt; fail where a prompt was needed |
| `--no-color` | no colour |
| `-V`, `--version` | print the version and exit |
| `--describe` | print the program's commands and options as JSON and exit |

</details>

| Variable | What it does |
| --- | --- |
| `PUBRULES_ANY_VERSION` | 1 runs this pubrules where the repository pins another |
| `PUB_VERBOSITY` | quiet, normal, verbose or debug; -q, -v and -d win over it |
| `NO_COLOR` | no colour when set |
| `FORCE_COLOR` | colour even when stdout is not a terminal |
| `ANTHROPIC_API_KEY` | the Claude API key |
| `PUBRULES_AUDIT_MODEL` | the model, when --model is not given |
| `PUBRULES_TODAY` | the date to plan for, YYYY-MM-DD |

It exits with `0` (ok), `1` (no), `2` (usage), `65` (data), `66` (no-input), `69` (unavailable), `70` (bug), `75` (retry), `77` (no-permission), `78` (config) and `130` (interrupted): [what each means](https://github.com/Sustenaut/pubcli/blob/main/RULES.md).

<!-- pubrules:end commands -->

## Versioning

<!-- pubrules:begin versioning -->

pubrel works out each release's version from what changed since the last one. From 1.0, a change that breaks what users rely on raises the major version, an addition the minor version and a fix the patch version. Below 1.0 each moves one place: at `0.y.z`, a break raises `y`, and anything else raises `z`.

What each release changed is in [`CHANGELOG.md`](https://github.com/Sustenaut/pubrules/blob/main/CHANGELOG.md).

<!-- pubrules:end versioning -->

## Minimum Python version

<!-- pubrules:begin minimum -->

The oldest Python version it runs on is `requires-python` in [`pyproject.toml`](https://github.com/Sustenaut/pubrules/blob/main/pyproject.toml).

<!-- pubrules:end minimum -->

## Security

<!-- pubrules:begin security -->

Please report a vulnerability [privately](https://github.com/Sustenaut/pubrules/security/advisories/new), not in a public issue. [`SECURITY.md`](https://github.com/Sustenaut/pubrules/blob/main/SECURITY.md) says what is checked, and what it doesn't protect against.

<!-- pubrules:end security -->

## Licence

<!-- pubrules:begin licence -->

Licensed under Apache-2.0: see [`LICENSE`](https://github.com/Sustenaut/pubrules/blob/main/LICENSE).

<!-- pubrules:end licence -->
