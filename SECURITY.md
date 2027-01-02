# Security

## Reporting a vulnerability

<!-- pubrules:begin report -->

Report it privately through GitHub: [report a vulnerability](https://github.com/Sustenaut/pubrules/security/advisories/new) (the repository's Security tab, "Report a vulnerability"). Please don't open a public issue for it.

Say which version is affected, how to reproduce it, and what an attacker could do.

<!-- pubrules:end report -->

## Supported versions

<!-- pubrules:begin versions -->

Releases are cut only from `main`, with pubrel. A fix is released as the next version of `pubrules`. Earlier versions get no separate fixes.

<!-- pubrules:end versions -->

## What pubrules protects against

pubrules writes a repository's CI workflows and shared files, and pins what they use
by commit or hash. The release workflow is the exception, and is pinned by its tag.
`pubrules sync --check` fails when a file it manages was changed by hand. CI
installs pubrules from a lock file with hashes.

The launcher `./pubrules` runs a pinned version, not a pinned hash, and doesn't pin
that version's dependencies. Someone who can merge to your main branch can change
the pins and the rules. A pin keeps a release from changing after you chose it, and
doesn't say that the release was good.

## What is checked

<!-- pubrules:begin checks -->

| CI checks | Pull request | Merge queue | Push to `main` |
|---|---|---|---|
| The tests pass (`make check`) | yes | yes | yes |
| The Python advisories for the locked dependencies | yes | yes | yes |
| OSV-Scanner: known vulnerabilities in the locked dependencies | yes | yes | yes |
| GitHub's review of the dependencies a change adds | yes | no | no |
| SonarQube Cloud's scan, which on `main` only reports | yes | no | yes |

CI may skip a check that already passed on the same files. CI may also skip checks for a change to only `audit/`, `docs/`, the changelog, change notes and a release's records and version lines, where no code names what changed.

`ci.yml` has these jobs too:

- `cache-action` (The actions' scripts pass shellcheck and the cache action's test) is this repository's own.
- `release`, on a pull request, runs `pubrel check`, which holds that a change to the code records what it changes and that a release is signed and has the version its changes require. On a push to `main` it tags the version that was released, which it has the right to do.
- `label-release`, on a push to `main`, starts the release that a merged pull request's label asks for.

The other workflows:

- `integrations.yml` runs on a pull request, in the merge queue and on a push to `main`.
- `models.yml` runs on a pull request that changes certain files, on a push to `main` that changes certain files and when a person starts it.
- `third-party.yml` runs on a pull request.
- `wheel.yml` runs when a release is published and when a person starts it.

Only other workflows start `content-ci.yml`, `job-doc-links.yml`, `job-make-public.yml`, `job-node-audit.yml`, `job-node-browser.yml`, `job-node-test.yml`, `job-osv.yml`, `job-python-audit.yml`, `job-python-browser.yml`, `job-python-functional.yml`, `job-python-lint.yml`, `job-review.yml`, `job-rust-audit.yml`, `job-rust-cross.yml`, `job-rust-functional.yml`, `job-rust-fuzz.yml`, `job-rust-gates.yml`, `job-rust-msrv.yml`, `job-rust-test.yml`, `job-rust-toolchains.yml`, `job-service-checks.yml`, `job-service-terraform.yml`, `job-service-tests.yml`, `job-sonar.yml`, `job-tested.yml`, `node-ci.yml`, `python-ci.yml`, `release-tier.yml`, `release-wave.yml`, `release.yml`, `rust-ci.yml`, `service-ci.yml`, `service-needs.yml` and `whole-wave.yml`.

<!-- pubrules:end checks -->

## How a release is made

<!-- pubrules:begin releases -->

`pubrel prepare` makes a release's signed record and a pull request that carries it. The release is tagged once that is merged into `main`. A merged pull request labelled `release-` and the package's name starts the same, once a member of `package-release-squad` approves it.

The release's record is signed with a key release.json lists for `schryer`. release.json names no security check to run as the release is cut. CI audits the locked dependencies before that, on every pull request. The record states: built files.

`wheel.yml` builds the wheel from the release's tag and attaches it to the release on GitHub. It uploads the same file to PyPI by trusted publishing, so no PyPI token is stored.

What each release's record holds is in [CHANGELOG.md](https://github.com/Sustenaut/pubrules/blob/main/CHANGELOG.md).

<!-- pubrules:end releases -->
