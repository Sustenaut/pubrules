Feature: The crates workflow of a Rust repository whose releases go to crates.io
  `pubrules sync` writes .github/workflows/crates.yml from pubrules.json's crates block: it
  packages each published crate of a release from the release's tag, attaches the .crate
  files to the release, and, with "crates_io": true, uploads each version crates.io lacks,
  dependencies first, by trusted publishing. It starts when a release is published, or by
  hand for a version released already; nothing a pull request does, a fork's included,
  reaches a job that can write.

  @rule:crates.safe-publish
  Rule: Crates are published only from a release, all verified before any goes out, by a job that runs no build script

  Scenario: A Rust repository with a crates block gets crates.yml, starting only on a release or by hand
    Given a Rust repository whose ci block is '{"release": {"pubrel": "0.9.1"}}'
    And pubrules.json's crates block is '{"crates_io": true}'
    And pubrel's repository tags "v0.9.1"
    When I run pubrules "sync"
    Then it succeeds
    And crates.yml starts on "release, workflow_dispatch" alone
    And crates.yml's package job checks out "refs/tags/${{ steps.tag.outputs.tag }}"
    When I run pubrules "sync"
    Then it succeeds
    And the file ".github/workflows/crates.yml" includes "crates-io-auth-action@"

  Scenario: Only the crates-io job holds an OIDC token, in its environment, and it runs no build script
    Given a Rust repository whose ci block is '{"release": {"pubrel": "0.9.1"}}'
    And pubrules.json's crates block is '{"crates_io": true}'
    And pubrel's repository tags "v0.9.1"
    When I run pubrules "sync"
    Then it succeeds
    And crates.yml's permissions are "contents: read", its package job's "contents: write"
    And crates.yml's crates-io job's permissions are "contents: read, id-token: write", in the environment "crates-io"
    And crates.yml's package job runs "cargo package --locked" and its crates-io job "cargo publish --locked --no-verify"
    And crates.yml says nothing of "workflow_run", "head_sha", "pull_request", "CARGO_REGISTRY_TOKEN: ${{ secrets"
    And crates.yml's checkouts keep no credentials

  Scenario: Every crate is packaged in one cargo package, so a crate is verified against another crates.io lacks yet, and both jobs use one toolchain
    Given a Rust repository whose ci block is '{"release": {"pubrel": "0.9.1"}}'
    And pubrules.json's crates block is '{"crates_io": true}'
    And pubrel's repository tags "v0.9.1"
    When I run pubrules "sync"
    Then it succeeds
    And crates.yml's package job runs cargo package once, with every listed crate, before attaching any
    And crates.yml's crates-io job installs the toolchain the package job used

  Scenario: A private repository's crates are refused by the package job before anything goes to crates.io
    Given a Rust repository whose ci block is '{"release": {"pubrel": "0.9.1"}}'
    And pubrules.json's crates block is '{"crates_io": true}'
    And pubrel's repository tags "v0.9.1"
    When I run pubrules "sync"
    Then it succeeds
    And crates.yml's package job stops unless GitHub says the repository is public

  Scenario: "crates_io": false attaches the .crate files only
    Given a Rust repository whose ci block is '{"release": {"pubrel": "0.9.1"}}'
    And pubrules.json's crates block is '{"crates_io": false}'
    And pubrel's repository tags "v0.9.1"
    When I run pubrules "sync"
    Then it succeeds
    And crates.yml has no crates-io job

  Scenario: "binaries" builds each target's binaries from the tag, and attaches each with its sha256 and an attestation
    Given a Rust repository whose ci block is '{"release": {"pubrel": "0.9.1"}}'
    And pubrules.json's crates block is '{"crates_io": false, "binaries": ["x86_64-unknown-linux-musl"]}'
    And pubrel's repository tags "v0.9.1"
    When I run pubrules "sync"
    Then it succeeds
    And crates.yml's binaries job builds for "x86_64-unknown-linux-musl" from "refs/tags/${{ needs.package.outputs.tag }}"
    And crates.yml's binaries job's permissions are "contents: write, id-token: write, attestations: write"
    And crates.yml's binaries job packs "$bin-$version-$TARGET.tar.gz" with its ".sha256", attests the archives and attaches what the release lacks
    And crates.yml's binaries job refuses a binary whose --version is not its crate's, or a musl one that is not static
    And crates.yml's checkouts keep no credentials

  Scenario: Without "binaries", crates.yml builds no binary
    Given a Rust repository whose ci block is '{"release": {"pubrel": "0.9.1"}}'
    And pubrules.json's crates block is '{"crates_io": false}'
    And pubrel's repository tags "v0.9.1"
    When I run pubrules "sync"
    Then it succeeds
    And crates.yml has no binaries job

  @rule:crates.sound-block
  Rule: There is a crates workflow only where a crates block that can work asks for it

  Scenario: No crates block, no crates.yml
    Given a Rust repository whose ci block is '{"release": {"pubrel": "0.9.1"}}'
    And pubrel's repository tags "v0.9.1"
    When I run pubrules "sync"
    Then it succeeds
    And the file ".github/workflows/crates.yml" does not exist

  Scenario Outline: A crates block that can't work stops sync: <why>
    Given a Rust repository whose ci block is '<ci>'
    And pubrules.json's crates block is '<block>'
    And pubrel's repository tags "v0.9.1"
    When I run pubrules "sync"
    Then it fails
    And stderr mentions "<says>"

    Examples:
      | why                      | ci                               | block                         | says                                              |
      | no release               | {"release": false}               | {"crates_io": true}           | the ci block makes none                           |
      | a key it has not         | {"release": {"pubrel": "0.9.1"}} | {"crates_io": true, "x": 1}   | the crates block has no x                         |
      | crates_io not a boolean  | {"release": {"pubrel": "0.9.1"}} | {"crates_io": "yes"}          | the crates block's crates_io is true or false     |
      | not an object            | {"release": {"pubrel": "0.9.1"}} | true                          | the crates block is an object                     |
      | a binaries target that is no triple | {"release": {"pubrel": "0.9.1"}} | {"crates_io": false, "binaries": ["linux"]} | binaries is a list of Rust target triples |

  Scenario: A crates block on a repository that is not Rust stops sync
    Given a Python package whose ci block is '{"release": {"pubrel": "0.9.1"}}'
    And pubrules.json's crates block is '{"crates_io": true}'
    And pubrel's repository tags "v0.9.1"
    When I run pubrules "sync"
    Then it fails
    And stderr mentions "pubrules.json's kind is not rust"

  @rule:crates.order
  Rule: Crates are published dependencies first, and only those named

  Scenario: The crates to publish come dependencies first, only those published names
    Given a workspace of crates "app" depending on "core", "core", and "tools" with publish = false
    When crates.yml's ordering runs there with published '["app", "core"]'
    Then it lists "core 0.2.0", then "app 0.3.0"
    When crates.yml's ordering runs there with no published list
    Then it lists "core 0.2.0", then "app 0.3.0"
    When crates.yml's ordering runs there with published '["app", "nope"]'
    Then it stops, saying "pubrules.json's published names no package of the workspace"

  Scenario: integrations.json declares what crates.yml uses, for the scan
    Given a Rust repository whose ci block is '{"release": {"pubrel": "0.9.1"}}'
    And pubrules.json's crates block is '{"crates_io": true}'
    And pubrel's repository tags "v0.9.1"
    And a file "integrations.json" holding:
      """
      {"version": 2, "uses": []}
      """
    When I run pubrules "sync"
    Then it succeeds
    And integrations.json declares ".github/workflows/crates.yml" under "github.repo-ops" and "github.actions-oidc"
    And integrations.json declares ".github/workflows/crates.yml" under "crates-io.publish"

  Scenario: A crates.yml that only attaches the .crate files declares no upload
    Given a Rust repository whose ci block is '{"release": {"pubrel": "0.9.1"}}'
    And pubrules.json's crates block is '{"crates_io": false}'
    And pubrel's repository tags "v0.9.1"
    And a file "integrations.json" holding:
      """
      {"version": 2, "uses": []}
      """
    When I run pubrules "sync"
    Then it succeeds
    And integrations.json declares nothing under "crates-io.publish"

  Scenario: The binaries to build are the bin targets of the crates to publish
    Given a workspace of crates "app" depending on "core", "core", and "tools" with publish = false
    And the crate "app" has a binary "app"
    When crates.yml's ordering runs there with no published list
    And crates.yml's binary listing reads what it lists
    Then the binary listing names "app app 0.3.0" alone
