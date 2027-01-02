Feature: The nightly moves the tools a Dockerfile pins and the images a repository does not build
  Each moves by the hash of what it names, once it is 3 days old, and within its
  major version. The time in these scenarios is noon of 2026-12-27.

  Background:
    Given an empty repository
    And it is noon on 2026-12-27

  @rule:nightly.images
  Rule: A pinned tool or image moves forward by its hash, within its major version, once it is old enough

  Scenario: A tool from a GitHub release moves with its hash
    Given GitHub's releases of "cli/cli" are "v2.103.3" of "2026-11-10", "v2.105.0" of "2026-12-20" and "v2.105.1" of "2026-12-26"
    And "https://github.com/cli/cli/releases/download/v2.105.0/gh_2.105.0.tar.gz" serves "the new gh"
    And a Dockerfile pins "GH" at "2.103.3" from "https://github.com/cli/cli/releases/download/v${GH}/gh_${GH}.tar.gz"
    When the images are moved
    Then it says only "Dockerfile: gh 2.103.3 -> 2.105.0"
    And the Dockerfile pins "GH" at "2.105.0" with the hash of "the new gh"

  Scenario: A tool whose repository releases several packages moves to its own
    Given GitHub's releases of "o/sdk" are "bws-v2.1.0" of "2026-11-10", "bws-v2.2.0" of "2026-12-01" and "rust-v3.0.0" of "2026-12-02"
    And "https://github.com/o/sdk/releases/download/bws-v2.2.0/bws-2.2.0.zip" serves "the new bws"
    And a Dockerfile pins "BWS" at "2.1.0" from "https://github.com/o/sdk/releases/download/bws-v${BWS}/bws-${BWS}.zip"
    When the images are moved
    Then the Dockerfile pins "BWS" at "2.2.0" with the hash of "the new bws"

  Scenario: kubectl stays within its minor version, which suits the cluster
    Given "https://dl.k8s.io/release/stable-1.37.txt" serves "v1.37.4"
    And "https://dl.k8s.io/release/v1.37.4/bin/kubectl" of "2026-12-10" serves "the new kubectl"
    And a Dockerfile pins "KUBECTL" at "v1.37.2" from "https://dl.k8s.io/release/${KUBECTL}/bin/kubectl"
    When the images are moved
    Then the Dockerfile pins "KUBECTL" at "v1.37.4" with the hash of "the new kubectl"

  Scenario: rustup stays within its major version
    Given "https://static.rust-lang.org/rustup/release-stable.toml" serves "version = '2.0.0'"
    And a Dockerfile pins "RUSTUP" at "1.29.3" from "https://static.rust-lang.org/rustup/archive/${RUSTUP}/rustup-init"
    When the images are moved
    Then nothing moves
    And stderr says "rustup 2.0.0 is a new major version"

  Scenario: gcloud moves whatever its first number, which counts its releases
    Given Google's channel gives gcloud "598.0.0"
    And "https://dl.google.com/dl/cloudsdk/cli-598.0.0.tar.gz" of "2026-12-10" serves "the new gcloud"
    And a Dockerfile pins "GCLOUD" at "593.0.0" from "https://dl.google.com/dl/cloudsdk/cli-${GCLOUD}.tar.gz"
    When the images are moved
    Then the Dockerfile pins "GCLOUD" at "598.0.0" with the hash of "the new gcloud"

  Scenario: A download that is cut off leaves that pin, and the others move
    Given "https://dl.k8s.io/release/stable-1.37.txt" is cut off
    And a Dockerfile pins "KUBECTL" at "v1.37.2" from "https://dl.k8s.io/release/${KUBECTL}/bin/kubectl"
    And GitHub's releases of "o/proxy" are "v7.15.5" of "2026-10-10"
    And "ghcr.io" has "o/proxy:v7.15.5" at the digest of "the proxy"
    And a manifest runs "ghcr.io/o/proxy:v7.15.5"
    When the images are moved
    Then it says only "k8s/app.yaml: ghcr.io/o/proxy v7.15.5, pinned by digest"
    And stderr says "Dockerfile: KUBECTL stays at v1.37.2"

  Scenario: An image whose registry cuts off its answer stays
    Given GitHub's releases of "o/proxy" are "v7.15.5" of "2026-10-10"
    And "https://ghcr.io/token?service=ghcr.io&scope=repository:o/proxy:pull" is cut off
    And a manifest runs "ghcr.io/o/proxy:v7.15.5"
    When the images are moved
    Then nothing moves
    And stderr says "ghcr.io/o/proxy stays at v7.15.5"

  Scenario: A channel's version whose file is a day old waits
    Given "https://dl.k8s.io/release/stable-1.37.txt" serves "v1.37.4"
    And "https://dl.k8s.io/release/v1.37.4/bin/kubectl" of "2026-12-26" serves "the new kubectl"
    And a Dockerfile pins "KUBECTL" at "v1.37.2" from "https://dl.k8s.io/release/${KUBECTL}/bin/kubectl"
    When the images are moved
    Then nothing moves
    And what waits includes "kubectl v1.37.4, until 2026-12-29"

  Scenario Outline: A tool stays where its newer versions can't be told: <why>
    Given a Dockerfile pins "TOOL" at "1.0.0" from "<url>"
    When the images are moved
    Then nothing moves
    And stderr says "Dockerfile: TOOL stays at 1.0.0"

    Examples:
      | why                         | url                                                            |
      | no source we know           | https://example.com/tool-${TOOL}.tgz                           |
      | GitHub lists no release     | https://github.com/o/r/releases/download/v${TOOL}/tool         |
      | its release has another tag | https://github.com/o/r/releases/download/latest/tool-${TOOL}   |
      | the file names no address   | none                                                           |
      | its channel can't be read   | https://dl.k8s.io/release/${TOOL}/bin/kubectl                  |

  Scenario: An image at a version's tag moves to the newest release, by digest
    Given GitHub's releases of "o/proxy" are "v7.15.5" of "2026-10-10", "v7.16.0" of "2026-12-10" and "v8.0.0" of "2026-12-11"
    And "quay.io" has "o/proxy:v7.16.0" at the digest of "the new proxy"
    And a manifest runs "quay.io/o/proxy:v7.15.5"
    When the images are moved
    Then it says only "k8s/app.yaml: quay.io/o/proxy v7.15.5 -> v7.16.0"
    And the manifest runs "quay.io/o/proxy:v7.16.0" at the digest of "the new proxy"
    And stderr says "quay.io/o/proxy v8.0.0 is a new major version"

  Scenario: An image at its newest version gets its digest
    Given GitHub's releases of "o/proxy" are "v7.15.5" of "2026-10-10"
    And "ghcr.io" has "o/proxy:v7.15.5" at the digest of "the proxy"
    And a manifest runs "ghcr.io/o/proxy:v7.15.5"
    When the images are moved
    Then it says only "k8s/app.yaml: ghcr.io/o/proxy v7.15.5, pinned by digest"
    And the manifest runs "ghcr.io/o/proxy:v7.15.5" at the digest of "the proxy"

  Scenario: A release's image pushed again under its version is not taken
    Given GitHub's releases of "o/proxy" are "v7.15.5" of "2026-10-10"
    And "ghcr.io" has "o/proxy:v7.15.5" at the digest of "something else"
    And a manifest runs "ghcr.io/o/proxy:v7.15.5" at the digest of "the proxy"
    When the images are moved
    Then nothing moves

  Scenario: A Docker Hub image moves within its major version and its variant
    Given Docker Hub has "library/node" with "-slim" as:
      | tag           | pushed     | image    |
      | 24.1.0-slim   | 2026-12-01 | node 24  |
      | 22.24.1-slim  | 2026-12-26 | too new  |
      | 22.24.0-slim  | 2026-12-19 | node 22  |
      | 22.22.1-slim  | 2026-03-17 | old node |
    And a Dockerfile builds from "node:22.22.1-slim" at the digest of "old node"
    When the images are moved
    Then it says only "Dockerfile: node 22.22.1 -> 22.24.0"
    And the Dockerfile builds from "node:22.24.0-slim" at the digest of "node 22"
    And what waits includes "node 22.24.1-slim, until 2026-12-29"

  Scenario Outline: An image whose minor versions break things stays within its minor: <image>
    Given Docker Hub has "<name>" with "-slim" as:
      | tag         | pushed     | image  |
      | 3.15.0-slim | 2026-12-01 | beyond |
      | 3.14.3-slim | 2026-12-01 | next   |
    And a Dockerfile builds from "<image>:3.14.2-slim"
    When the images are moved
    Then the Dockerfile builds from "<image>:3.14.3-slim" at the digest of "next"
    And stderr says "<image> 3.15.0 is a new minor version"

    Examples:
      | image               | name                |
      | python              | library/python      |
      | hashicorp/terraform | hashicorp/terraform |

  Scenario: An image quay.io says was pushed yesterday waits, however old its release
    Given GitHub's releases of "o/proxy" are "v7.16.0" of "2026-12-10"
    And "quay.io" has "o/proxy:v7.16.0" at the digest of "pushed again", pushed on "2026-12-26"
    And a manifest runs "quay.io/o/proxy:v7.15.5"
    When the images are moved
    Then nothing moves
    And what waits includes "o/proxy v7.16.0, until 2026-12-29"

  Scenario: A Docker Hub image built again on a new base is taken, since that patches it
    Given Docker Hub has "library/node" with "-slim" as:
      | tag           | pushed     | image   |
      | 22.24.0-slim  | 2026-12-19 | patched |
    And a Dockerfile builds from "node:22.24.0-slim" at the digest of "as it was"
    When the images are moved
    Then it says only "Dockerfile: node 22.24.0, built again"
    And the Dockerfile builds from "node:22.24.0-slim" at the digest of "patched"

  Scenario Outline: An image that is not ours to move here is left without a question: <why>
    Given a manifest runs "<image>"
    When the images are moved
    Then nothing moves
    And nothing was asked

    Examples:
      | why                           | image                             |
      | our own, which a deploy pins  | ghcr.io/sustenaut/console:v1.2.3  |
      | a moving tag                  | python:3.14-slim                  |
      | a variable                    | quay.io/o/app:${VERSION}          |
      | a registry not read           | registry.example.com/o/app:v1.2.3 |

  Scenario: Files that run nothing are left alone
    Given a file "tests/fixtures/app.yaml" holding "image: quay.io/o/proxy:v7.15.5"
    And a file ".github/app.yaml" holding "image: quay.io/o/proxy:v7.15.5"
    When the images are moved
    Then nothing moves
    And nothing was asked

  Scenario Outline: An image stays where its registry fails: <why>
    Given GitHub's releases of "o/proxy" are "v7.15.5" of "2026-10-10" and "v7.16.0" of "2026-12-10"
    And "<registry>" answers "o/proxy:v7.16.0" without a digest
    And a manifest runs "<registry>/o/proxy:v7.15.5"
    When the images are moved
    Then nothing moves
    And stderr says "<registry>/o/proxy stays at v7.15.5"

    Examples:
      | why               | registry |
      | GitHub's registry | ghcr.io  |
      | Quay              | quay.io  |

  Scenario: The nightly moves them in a commit of their own once the repository asks
    Given a git repository whose Dockerfile pins a tool that has a newer release
    And its pubrules.json turns the images on
    When the nightly runs on it
    Then its commits are "images" and the body lists "Dockerfile: gh 2.103.3 -> 2.105.0"

  Scenario Outline: The nightly leaves them alone until the repository asks by name
    Given a git repository whose Dockerfile pins a tool that has a newer release
    And its pubrules.json is '<config>'
    When the nightly runs on it
    Then it made no commit for them

    Examples:
      | config                              |
      | {"kind": "utility"}                 |
      | {"kind": "utility", "update": true} |
