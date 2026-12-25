Feature: The decision log
  `pubrules decisions` keeps a repository's decision log whole: one
  Y-statement per choice in docs/decisions/y/, each linked to an ADR,
  TIMELINE.md written from them, and a guard every pull request runs. The
  guard, `require-new BASE`, fails a pull request that adds no statement,
  unless it only moves versions and a standing statement whose `covers` lists
  dependency-bumps is in the log. It judges the diff, not who made it: a
  lockfile, a pin's version or hash, or a file `pubrules sync` writes.

  Background:
    Given a decision log with one statement

  @rule:decisions.sound-log
  Rule: The decision log is whole, and its timeline is current

  Scenario: A whole log passes the check
    When I run pubrules "decisions" "check"
    Then it succeeds
    And it prints "decisions: 1 statements, all valid; TIMELINE.md is current"

  Scenario: A statement that lacks a part fails the check
    Given the statement "2026-12-01-keep-a-log.md" lacks its "accepting" part
    When I run pubrules "decisions" "check"
    Then it fails
    And stderr mentions "the statement lacks “accepting …”"

  Scenario: A stale timeline fails the check
    Given a file "docs/decisions/TIMELINE.md" holding "# Decision timeline"
    When I run pubrules "decisions" "check"
    Then it fails
    And stderr mentions "TIMELINE.md is out of date: run `pubrules decisions timeline`"

  Scenario: A statement may cover only what pubrules knows
    Given a standing statement that covers "everything"
    When I run pubrules "decisions" "check"
    Then it fails
    And stderr mentions "`covers` names everything, which is not one of dependency-bumps"

  Scenario: timeline writes TIMELINE.md, which the check then takes
    Given a file "docs/decisions/TIMELINE.md" holding "# Decision timeline"
    When I run pubrules "decisions" "timeline"
    Then it succeeds
    And the file "docs/decisions/TIMELINE.md" includes "Keep a decision log"

  Scenario: A statement without front matter fails the check
    Given a file "docs/decisions/y/2026-12-03-no-front-matter.md" holding "In the context of nothing"
    When I run pubrules "decisions" "check"
    Then it fails
    And stderr mentions "starts without front matter between --- lines"

  Scenario: A scenario tagged with an ADR is listed under it and in the timeline
    Given a feature "tests/features/log.feature" with a scenario "The log is kept" tagged "@adr-0001"
    When I run pubrules "decisions" "tests" "0001"
    Then it succeeds
    And it prints "log.feature: The log is kept"
    And the file "docs/decisions/TIMELINE.md" includes "*Tested by* [log.feature]"

  Scenario: A scenario tagged with an ADR the log does not hold fails the check
    Given a feature "tests/features/log.feature" with a scenario "The log is kept" tagged "@adr-0009"
    When I run pubrules "decisions" "check"
    Then it fails
    And stderr mentions "“The log is kept” is tagged @adr-0009, which is not in"

  Scenario: The decisions block takes only the keys it knows
    Given a file "pubrules.json" holding:
      """
      {"decisions": {"roots": "docs"}}
      """
    When I run pubrules "decisions" "check"
    Then it fails
    And stderr mentions "decisions block has no roots"

  @rule:decisions.guard
  Rule: A change needs a statement of its own, unless a standing one covers it or a tool wrote it

  Scenario: A base the repository does not hold fails the guard
    Given the log is committed as the base
    When I run pubrules "decisions" "require-new" "no-such-base"
    Then it fails
    And stderr mentions "pubrules: git diff"

  Scenario: A binary file beside the version moves needs its own statement
    Given a standing statement that covers "dependency-bumps"
    And the log is committed as the base
    And the head commit moves the checkout pin from "5.1.0" to "7.0.1" and changes "Cargo.lock"
    And the head commit adds the binary file "corpus/objects/ab.cbor"
    When I run pubrules "decisions" "require-new" "base"
    Then it fails
    And stderr mentions "  corpus/objects/ab.cbor"

  Scenario: A pull request that adds a statement passes the guard
    Given the log is committed as the base
    And the head commit adds a statement
    When I run pubrules "decisions" "require-new" "base"
    Then it succeeds
    And it prints "decisions: new statements: docs/decisions/y/2026-12-02-second-choice.md"

  Scenario: A pull request that adds no statement fails the guard
    Given the log is committed as the base
    And the head commit changes "src/app.py" from "TIMEOUT = 1" to "TIMEOUT = 2"
    When I run pubrules "decisions" "require-new" "base"
    Then it fails
    And stderr mentions "this pull request adds no Y-statement"

  Scenario: Version moves need no statement when a standing one covers them
    Given a standing statement that covers "dependency-bumps"
    And the log is committed as the base
    And the head commit moves the checkout pin from "5.1.0" to "7.0.1" and changes "Cargo.lock"
    When I run pubrules "decisions" "require-new" "base"
    Then it succeeds
    And it prints ".github/workflows/ci.yml: only versions and hashes change"
    And it prints "Cargo.lock: lockfile"

  Scenario: What the advisory floors write needs no statement when a standing one covers version moves
    Given a standing statement that covers "dependency-bumps"
    And a file "package.json" holding "{"name": "site", "overrides": {"left-pad": "1.3.0"}}"
    And the log is committed as the base
    And the head commit applies advisory floors
    When I run pubrules "decisions" "require-new" "base"
    Then it succeeds
    And it prints "floors.json: advisory floors"
    And it prints "tests/constraints.txt: advisory floors"
    And it prints "package.json: only the advisory floors' npm overrides change"

  Scenario: A person's own npm override beside the floors' needs its own statement
    Given a standing statement that covers "dependency-bumps"
    And a file "package.json" holding "{"name": "site", "overrides": {"left-pad": "1.3.0"}}"
    And the log is committed as the base
    And the head commit applies advisory floors
    And the head commit changes "package.json" from ""left-pad": "1.3.0"" to ""left-pad": "1.3.1""
    When I run pubrules "decisions" "require-new" "base"
    Then it fails
    And stderr mentions "  package.json"

  Scenario: A person's range-keyed override for a package no floor names needs its own statement
    Given a standing statement that covers "dependency-bumps"
    And a file "package.json" holding "{"name": "site", "overrides": {"left-pad": "1.3.0"}}"
    And the log is committed as the base
    And the head commit applies advisory floors
    And the head commit changes "package.json" from ""left-pad": "1.3.0"" to ""left-pad@<2.0.0": "1.3.0""
    When I run pubrules "decisions" "require-new" "base"
    Then it fails
    And stderr mentions "  package.json"

  Scenario: Version moves still need a statement when none covers them
    Given the log is committed as the base
    And the head commit moves the checkout pin from "5.1.0" to "7.0.1" and changes "Cargo.lock"
    When I run pubrules "decisions" "require-new" "base"
    Then it fails
    And stderr mentions "needs none once a statement whose `covers` lists dependency-bumps is in the log"

  Scenario Outline: A change beside the version moves needs its own statement
    Given a standing statement that covers "dependency-bumps"
    And the log is committed as the base
    And the head commit moves the checkout pin from "5.1.0" to "7.0.1" and changes "Cargo.lock"
    And the head commit changes "<path>" from "<before>" to "<after>"
    When I run pubrules "decisions" "require-new" "base"
    Then it fails
    And stderr mentions "these files change more than versions"
    And stderr mentions "  <path>"

    Examples:
      | path                     | before                    | after                     |
      | .github/workflows/ci.yml | runs-on: ubuntu-latest    | runs-on: ubuntu-24.04     |
      | src/app.py               | VERSION = "1.5"           | VERSION = "2.5"           |
      | lib/page.js              | const debug = false       | const debug = true        |
      | lib/page.js              | alpinejs@3.17.4 sha384-OLD | alpinejs@3.17.6 sha384-NEW |

  Scenario: A quoted version in a pin file is a version move
    Given a standing statement that covers "dependency-bumps"
    And the log is committed as the base
    And the head commit moves "serde_json" in "Cargo.toml" from "1.0.150" to "1.0.157"
    When I run pubrules "decisions" "require-new" "base"
    Then it succeeds
    And it prints "Cargo.toml: only versions and hashes change"

  Scenario Outline: A change row the version moves add says what they are
    Given a standing statement that covers "dependency-bumps"
    And the log is committed as the base
    And the head commit moves the checkout pin from "5.1.0" to "7.0.1" and changes "Cargo.lock"
    And the head commit adds a "<category>" change row "Move GitHub Actions to their latest releases"
    When I run pubrules "decisions" "require-new" "base"
    Then it <result>

    Examples:
      | category | result   |
      | internal | succeeds |
      | security | succeeds |
      | added    | fails    |

  Scenario: A SUPPLY-CHAIN.md pubrules supply-chain writes needs no statement
    Given a standing statement that covers "dependency-bumps"
    And the log is committed as the base, beside a crate "app" whose SUPPLY-CHAIN.md is out of step
    And the head commit runs pubrules supply-chain for "app"
    When I run pubrules "decisions" "require-new" "base"
    Then it succeeds
    And it prints "SUPPLY-CHAIN.md: written by `pubrules supply-chain`"

  Scenario: A SUPPLY-CHAIN.md edited by hand needs its own statement
    Given a standing statement that covers "dependency-bumps"
    And the log is committed as the base, beside a crate "app" whose SUPPLY-CHAIN.md is out of step
    And the head commit runs pubrules supply-chain for "app"
    And the head commit changes "SUPPLY-CHAIN.md" from "# Supply chain" to "# Our supply chain"
    When I run pubrules "decisions" "require-new" "base"
    Then it fails
    And stderr mentions "  SUPPLY-CHAIN.md"

  Scenario: A file pubrules sync writes needs no statement
    Given a standing statement that covers "dependency-bumps"
    And the repository is a pubrules utility
    And the log is committed as the base, with AGENTS.md out of step
    And the head commit runs pubrules sync
    When I run pubrules "decisions" "require-new" "base"
    Then it succeeds
    And it prints "AGENTS.md: written by `pubrules sync`"
