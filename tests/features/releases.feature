Feature: Other packages' releases are each repository's own pins
  pubrules holds no version of pubrel, pubtest, pubsec or pubdeploy. A
  repository pins each: pubrel in ci.release.pubrel or the release workflow
  sync wrote, pubtest in tests/requirements.txt by its PyPI name,
  pubtestrules (PyPI's pubtest is another project), pubsec and pubdeploy in
  deploy.providers or the launcher sync wrote. Where it has no pin yet, as
  when `pubrules new` starts it, the pin is the release the release state
  (PUBRULES_RELEASES) lists, or else the package's latest GitHub release; the
  nightly then moves each pin as it moves any other. Every scenario's release
  state lists pubrel 0.7.0, pubtest 0.2.2, pubsec 0.3.0 and pubdeploy 0.5.0.

  Background:
    Given an empty repository

  @rule:releases.new-package
  Rule: A new package pins the releases the release state lists, or stops

  Scenario: A new package pins pubrel and pubtest at the releases the release state lists
    Given the release state lists "pubrel" at "0.8.0"
    And the release state lists "pubtest" at "0.4.3"
    When I start the package "pubfoo"
    Then it succeeds
    And the JSON in "pubrules.json" has "ci.release.pubrel" equal to "0.8.0"
    And the file ".github/workflows/ci.yml" includes "pubrel/.github/workflows/release.yml@v0.8.0"
    And the file "tests/requirements.txt" includes "pubtestrules==0.4.3"
    And the file "tests/requirements.txt" does not include "pubtest @"
    And the file "tests/requirements-pubrules.txt" includes "pubtestrules>=0.4.0"
    And the file "tests/requirements-pubrules.txt" does not include "pubtest>="

  Scenario: Where the release state lists none, a new package pins pubrel's latest GitHub release
    Given the release state lists no "pubrel"
    And GitHub's latest release of "Sustenaut/pubrel" is "v0.8.1"
    When I start the package "pubfoo"
    Then it succeeds
    And the JSON in "pubrules.json" has "ci.release.pubrel" equal to "0.8.1"

  Scenario: With neither, a new package stops, saying where it looked
    Given the release state lists no "pubrel"
    And GitHub has no release of "Sustenaut/pubrel"
    When I start the package "pubfoo"
    Then it is refused, saying "no release of pubrel to pin: neither PUBRULES_RELEASES's releases block nor Sustenaut/pubrel's latest GitHub release names one"

  Scenario: A release state entry that is not a version stops pubrules
    Given the release state lists "pubrel" at "latest"
    When I start the package "pubfoo"
    Then it is refused, saying "releases.pubrel must be a version"

  @rule:releases.own-pins
  Rule: A repository's own pins say which releases it uses, moved only forward and with their sha256

  Scenario: Sync keeps the pubrel the workflows pin where ci.release names none
    Given a repository initialised as "utility"
    And the release state lists "pubrel" at "0.9.0"
    When I run pubrules "sync"
    Then it succeeds
    And the file ".github/workflows/ci.yml" includes "pubrel/.github/workflows/release.yml@v0.7.0"
    And the file ".github/workflows/ci.yml" does not include "v0.9.0"

  Scenario: The nightly writes the pubrel the release job calls into ci.release, and moves it
    Given a repository initialised as "utility"
    When I run pubrules "pins" "--pubrel" "0.8.0" "--no-lock"
    Then it succeeds
    And it prints "pubrules.json: ci.release.pubrel 0.7.0 -> 0.8.0"
    And the JSON in "pubrules.json" has "ci.release.pubrel" equal to "0.8.0"
    And the file ".github/workflows/ci.yml" includes "pubrel/.github/workflows/release.yml@v0.8.0"

  Scenario: Sync check fails where tests/requirements.txt pins no pubtest, and sync pins the lock's
    Given a repository initialised as "utility"
    And a file "tests/requirements.txt" holding "-r requirements-pubrules.txt"
    And a file "tests/requirements.lock" holding:
      """
      pubtestrules==0.4.2 \
          --hash=sha256:aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa
      """
    When I run pubrules "sync" "--check"
    Then it fails
    And stderr mentions "tests/requirements.txt does not pin pubtest (`pubtestrules==X`)"
    When I run pubrules "sync"
    Then it succeeds
    And it prints "updated  tests/requirements.txt (pubtest: 0.4.2)"
    And the file "tests/requirements.txt" holds:
      """
      # The steps and plugin the suite runs with; the nightly moves the pin.
      pubtestrules==0.4.2
      -r requirements-pubrules.txt
      """
    And the pubtest tests/requirements.txt pins is one tests/requirements-pubrules.txt takes

  Scenario: Sync pins by name the release a wheel pin of an older pubrules names
    Given a repository initialised as "utility"
    And a file "tests/requirements.txt" holding:
      """
      # The steps and plugin the suite runs with; the nightly moves the pin.
      pubtestrules @ https://github.com/Sustenaut/pubtest/releases/download/v0.4.1/pubtestrules-0.4.1-py3-none-any.whl
      -r requirements-pubrules.txt
      """
    When I run pubrules "sync" "--check"
    Then it fails
    And stderr mentions "tests/requirements.txt pins pubtest by its release wheel"
    When I run pubrules "sync"
    Then it succeeds
    And the file "tests/requirements.txt" holds:
      """
      # The steps and plugin the suite runs with; the nightly moves the pin.
      pubtestrules==0.4.1
      -r requirements-pubrules.txt
      """

  Scenario: A pin of an older pubrules below the floor, which PyPI does not have, is pinned at the floor
    A wheel pin of pubtest 0.3.0 and before names a release PyPI never had.
    Given a repository initialised as "utility"
    And a file "tests/requirements.txt" holding:
      """
      -r requirements-pubrules.txt
      pubtest @ https://github.com/Sustenaut/pubtest/releases/download/v0.3.0/pubtest-0.3.0-py3-none-any.whl
      """
    When I run pubrules "sync"
    Then it succeeds
    And it prints "updated  tests/requirements.txt (pubtest: 0.4.0)"
    And the file "tests/requirements.txt" holds:
      """
      # The steps and plugin the suite runs with; the nightly moves the pin.
      pubtestrules==0.4.0
      -r requirements-pubrules.txt
      """

  Scenario Outline: With no pin and no lock, the release state's pubtest is pinned, raised to the floor where it is below
    Given a repository initialised as "utility"
    And a file "tests/requirements.txt" holding "-r requirements-pubrules.txt"
    And there is no "tests/requirements.lock"
    And the release state lists "pubtest" at "<stated>"
    When I run pubrules "sync"
    Then it succeeds
    And it prints "updated  tests/requirements.txt (pubtest: <pinned>)"
    And the file "tests/requirements.txt" includes "pubtestrules==<pinned>"
    And the pubtest tests/requirements.txt pins is one tests/requirements-pubrules.txt takes

    Examples:
      | stated | pinned |
      | 0.2.2  | 0.4.0  |
      | 0.4.3  | 0.4.3  |

  Scenario: A prerelease in the lock is passed over for the release state's, never read as the release it precedes
    Given a repository initialised as "utility"
    And a file "tests/requirements.txt" holding "-r requirements-pubrules.txt"
    And the release state lists "pubtest" at "0.4.3"
    And a file "tests/requirements.lock" holding:
      """
      pubtestrules==0.5.0rc1 \
          --hash=sha256:aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa
      """
    When I run pubrules "sync"
    Then it succeeds
    And it prints "updated  tests/requirements.txt (pubtest: 0.4.3)"
    And the file "tests/requirements.txt" does not include "0.5.0"

  Scenario Outline: The pubtest floor is read from its one line in the template, and a template without it stops pubrules
    When pubrules reads the pubtest floor from a template holding <lines>
    Then <outcome>

    Examples:
      | lines                                                         | outcome                                                                      |
      | "pubtestrules>=0.2.2,<0.3" and "# pubtest floor: 0.4.0"       | the floor is "0.4.0"                                                         |
      | "#  pubtest floor:  0.4.1  "                                  | the floor is "0.4.1"                                                         |
      | "pubtestrules>=0.2.2,<0.3"                                    | it stops, saying "must name the pubtest floor on one line `# pubtest floor: X.Y.Z`, and names no such line" |
      | "# pubtest floor: 0.4.0" and "# pubtest floor: 0.4.1"         | it stops, saying "and names 2 such lines"                                    |
      | "# pubtest floor: 0.4"                                        | it stops, saying "and names no such line"                                    |

  Scenario: The pubtest floor of the template this pubrules ships is read
    When pubrules reads the pubtest floor of the template it ships
    Then the floor is the version on its "# pubtest floor:" line

  Scenario: The nightly moves the pubtest tests/requirements.txt pins to its newest release on PyPI
    Given a repository initialised as "utility"
    And PyPI's newest release of "pubtestrules" is "0.4.5"
    When the nightly moves the repository's pins
    Then the moves include "tests/requirements.txt: pubtestrules 0.4.0 -> 0.4.5"
    And the file "tests/requirements.txt" includes "pubtestrules==0.4.5"

  Scenario: The nightly takes the newest release from PyPI, though pubrules.json's mirror has not copied it yet
    Given a repository initialised as "utility"
    And pubrules.json's PyPI mirror lists "pubtestrules-0.4.0-py3-none-any.whl" and "pubtestrules-0.4.1-py3-none-any.whl"
    And PyPI's newest release of "pubtestrules" is "0.4.5"
    When the nightly moves the repository's pins
    Then the moves include "tests/requirements.txt: pubtestrules 0.4.0 -> 0.4.5"

  Scenario: The nightly takes the newest release from the PyPI mirror when PyPI cannot be read
    Given a repository initialised as "utility"
    And pubrules.json's PyPI mirror lists "pubtestrules-0.4.6-py3-none-any.whl" and "pubtestrules-0.4.10-py3-none-any.whl"
    When the nightly moves the repository's pins
    Then the moves include "tests/requirements.txt: pubtestrules 0.4.0 -> 0.4.10"

  Scenario: The nightly leaves a pin PyPI says nothing newer of
    Given a repository initialised as "utility"
    When the nightly moves the repository's pins
    Then the file "tests/requirements.txt" includes "pubtestrules==0.4.0"

  Scenario: The nightly moves the pubsec a service's launcher runs, and its sha256
    Given a service repository
    And GitHub's latest release of "Sustenaut/pubsec" is "v0.4.0"
    And each wheel fetched hashes to "4444444444444444444444444444444444444444444444444444444444444444"
    When the nightly moves the repository's pins
    Then the moves include "pubsec: Sustenaut/pubsec 0.3.0 -> 0.4.0"
    And the file "pubsec" includes "fetch https://github.com/Sustenaut/pubsec/releases/download/v0.4.0/pubsec-0.4.0-py3-none-any.whl 4444444444444444444444444444444444444444444444444444444444444444 providers deploy.providers"

  Scenario: The nightly follows a release whose wheel is named by another distribution
    Given a repository initialised as "utility"
    And each wheel fetched hashes to "4444444444444444444444444444444444444444444444444444444444444444"
    And a file "tests/requirements.txt" holding "pubfoo @ https://github.com/Sustenaut/pubfoo/releases/download/v0.1.0/pubfoo-0.1.0-py3-none-any.whl"
    And GitHub's latest release of "Sustenaut/pubfoo" is "v0.2.0"
    And release "v0.2.0" of "Sustenaut/pubfoo" carries "pubfoorules-0.2.0-py3-none-any.whl"
    When the nightly moves the repository's pins
    Then the moves include "tests/requirements.txt: Sustenaut/pubfoo 0.1.0 -> 0.2.0"
    And the file "tests/requirements.txt" includes "pubfoorules @ https://github.com/Sustenaut/pubfoo/releases/download/v0.2.0/pubfoorules-0.2.0-py3-none-any.whl"
    And the file "tests/requirements.txt" does not include "pubfoo @"

  Scenario: A release that names no wheel keeps the name the pin had
    Given a repository initialised as "utility"
    And each wheel fetched hashes to "4444444444444444444444444444444444444444444444444444444444444444"
    And a file "tests/requirements.txt" holding "pubfoo @ https://github.com/Sustenaut/pubfoo/releases/download/v0.1.0/pubfoo-0.1.0-py3-none-any.whl"
    And GitHub's latest release of "Sustenaut/pubfoo" is "v0.2.0"
    And release "v0.2.0" of "Sustenaut/pubfoo" carries "pubfoo-0.2.0.tar.gz"
    When the nightly moves the repository's pins
    Then the file "tests/requirements.txt" includes "pubfoo @ https://github.com/Sustenaut/pubfoo/releases/download/v0.2.0/pubfoo-0.2.0-py3-none-any.whl"

  Scenario: Sync check fails on a pubtest older than pubrules' steps need, and sync pins a newer one
    Given a repository initialised as "utility"
    And a file "tests/requirements.txt" holding:
      """
      # The steps and plugin the suite runs with; the nightly moves the pin.
      pubtestrules==0.3.9
      """
    When I run pubrules "sync" "--check"
    Then it fails
    And stderr mentions "tests/requirements.txt pins a pubtest older than the 0.4.0 pubrules' steps need"
    When I run pubrules "sync"
    Then it succeeds
    And the file "tests/requirements.txt" holds:
      """
      # The steps and plugin the suite runs with; the nightly moves the pin.
      pubtestrules==0.4.0
      """

  Scenario: pubtest's own repository pins no pubtest: its suite runs on its checkout
    Given a repository initialised as "utility"
    And a file "pyproject.toml" holding:
      """
      [project]
      name = "pubtestrules"
      version = "0.3.1"

      [project.entry-points.pytest11]
      pubtest = "pubtest.plugin"
      """
    And a file "tests/requirements.txt" holding "-r requirements-pubrules.txt"
    When I run pubrules "sync" "--check"
    Then stderr does not mention "pin pubtest"
    When I run pubrules "sync"
    Then the file "tests/requirements.txt" does not include "pubtest"

  Scenario: The nightly gives a wheel pin it moves the new release's sha256, in place of the old one's
    Given GitHub's latest release of "o/somelib" is "v0.3.0"
    And release "v0.3.0" of "o/somelib" has the asset "somelib-0.3.0-py3-none-any.whl" with the sha256 "3333333333333333333333333333333333333333333333333333333333333333"
    And a file "requirements.txt" holding "somelib @ https://github.com/o/somelib/releases/download/v0.2.1/somelib-0.2.1-py3-none-any.whl#sha256=2222222222222222222222222222222222222222222222222222222222222222  # why"
    When the nightly moves the repository's pins
    Then the moves include "requirements.txt: o/somelib 0.2.1 -> 0.3.0"
    And the file "requirements.txt" includes "somelib-0.3.0-py3-none-any.whl#sha256=3333333333333333333333333333333333333333333333333333333333333333  # why"
    And the file "requirements.txt" does not include "2222222222222222222222222222222222222222222222222222222222222222"

  Scenario: The nightly gives a pin that stays and has no sha256 its wheel's, and leaves a comment
    Given GitHub's latest release of "o/somelib" is "v0.2.1"
    And release "v0.2.1" of "o/somelib" has the asset "somelib-0.2.1-py3-none-any.whl" with no sha256
    And each wheel fetched hashes to "4444444444444444444444444444444444444444444444444444444444444444"
    And a file "requirements.txt" holding:
      """
      # somelib @ https://github.com/o/somelib/releases/download/v0.1.0/somelib-0.1.0-py3-none-any.whl
      somelib @ https://github.com/o/somelib/releases/download/v0.2.1/somelib-0.2.1-py3-none-any.whl
      """
    When the nightly moves the repository's pins
    Then the moves include "requirements.txt: o/somelib 0.2.1 pinned by sha256"
    And the file "requirements.txt" includes "somelib-0.2.1-py3-none-any.whl#sha256=4444444444444444444444444444444444444444444444444444444444444444"
    And the file "requirements.txt" does not include "somelib-0.1.0-py3-none-any.whl#"

  Scenario Outline: The nightly keeps a tool to its own package's releases, where a repository releases several
    GitHub calls the release that came last the latest, whichever package's it is.
    Given GitHub's latest release of "o/several" is "store-v0.7.0"
    And "o/several" has the releases "store-v0.7.0", "v0.9.0", "v0.10.0", "v0.8.0", "lint-v0.6.2"
    And a repository initialised as "rust"
    And its ci tools pin the crate "some-cli" of "o/several" at "<pinned>"
    When the nightly moves the repository's pins
    Then the tool "some-cli" is pinned at "<then>"

    Examples:
      | pinned       | then         |
      | v0.8.0       | v0.10.0      |
      | store-v0.6.2 | store-v0.7.0 |
      | lint-v0.6.2  | lint-v0.6.2  |
      | gone-v0.1.0  | gone-v0.1.0  |

  Scenario: Sync check refuses a wheel pin without its sha256
    Given a repository initialised as "utility"
    And a file "requirements.txt" holding "somelib @ https://github.com/o/somelib/releases/download/v0.2.1/somelib-0.2.1-py3-none-any.whl"
    When I run pubrules "sync" "--check"
    Then it fails
    And stderr mentions "requirements.txt: https://github.com/o/somelib/releases/download/v0.2.1/somelib-0.2.1-py3-none-any.whl has no #sha256="

