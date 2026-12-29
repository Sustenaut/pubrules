Feature: A release cites a current quality audit
  The rust-crate-quality agent writes its report on a release to
  audit/<package>-<version>.md, with a header naming the standard it audited
  against and how many findings block a release. `pubrules audit --check`
  passes only on a report for that release, against the standard pubrules
  ships, with none that block. Declared as a security check in release.json,
  it stops `pubrel prepare` from cutting a release without one.

  Background:
    Given an empty repository

  @rule:audit.release-needs-audit
  Rule: A release needs a current audit of its own commit, with every rule judged and nothing blocking

  Scenario: A current report with nothing blocking passes
    Given an audit report on "demo" "0.2.0" against the current standard with 0 blocking
    When I run pubrules "audit" "--check" "demo" "0.2.0"
    Then it succeeds
    And it prints "audit/demo-0.2.0.md: demo 0.2.0 audited on 2026-10-13 by rust-crate-quality against the current standard"

  Scenario: As a security check, it reads the release pubrel is cutting
    Given an audit report on "demo" "0.2.0" against the current standard with 0 blocking
    And pubrel is cutting "demo" "0.2.0"
    When I run pubrules "audit" "--check"
    Then it succeeds

  Scenario Outline: A report that cannot let the release through fails
    Given <report>
    When I run pubrules "audit" "--check" "demo" "0.2.0"
    Then it fails
    And stderr mentions "<why>"

    Examples:
      | report                                                                              | why                                           |
      | an audit report on "demo" "0.1.0" against the current standard with 0 blocking      | no audit/demo-0.2.0.md                        |
      | an audit report on "demo" "0.2.0" against the current standard with 2 blocking      | lists 2 finding(s) that block a release       |
      | an audit report on "demo" "0.2.0" against an older standard with 0 blocking          | audited against another version of the standard |
      | an audit report on "demo" "0.2.0" with no header                                     | has no header                                 |

  Scenario Outline: A report copied from another release, or another package, fails
    Given an audit report on "<package>" "<version>" against the current standard with 0 blocking
    And that report is renamed as if it were on "demo" "0.2.0"
    When I run pubrules "audit" "--check" "demo" "0.2.0"
    Then it fails
    And stderr mentions "audit/demo-0.2.0.md is a report on <package> <version>, not demo 0.2.0"

    Examples:
      | package | version |
      | demo    | 0.1.0   |
      | other   | 0.2.0   |

  Scenario: Without a package and version, given or set by pubrel, it fails and says what it takes
    When I run pubrules "audit" "--check"
    Then it fails
    And stderr mentions "audit --check takes PACKAGE VERSION"

  Scenario: A package with no version fails and says what it takes
    When I run pubrules "audit" "--check" "demo"
    Then it fails
    And stderr mentions "audit --check takes PACKAGE VERSION"

  Scenario: A missing report names the command that starts one
    When I run pubrules "audit" "--check" "demo" "0.2.0"
    Then it fails
    And stderr mentions "run `pubrules audit prepare --package demo`"

  Scenario Outline: A rule nobody has judged keeps the release back
    Given an audit report on "demo" "0.2.0" against the current standard with 0 blocking, and a rule marked "<mark>"
    When I run pubrules "audit" "--check" "demo" "0.2.0"
    Then it fails
    And stderr mentions "1 rule(s) nobody has judged yet (marked <mark>)"

    Examples:
      | mark                                                   |
      | [needs review]                                         |
      | [machine-drafted by claude-opus-5-5: needs human review] |

  Scenario: The standard's digest is printed for a report's header
    When I run pubrules "audit" "--standard"
    Then it succeeds
    And it prints the sha256 of the standard pubrules ships

  @rule:audit.on-main
  Rule: A release is refused unless the commit its audit judged is found from HEAD

  Scenario: An audit whose pull request landed by a merge commit is current
    Given an audit of "demo" "0.2.0" naming a commit of a branch that main took by a merge commit
    When I run pubrules "audit" "--check" "demo" "0.2.0"
    Then it succeeds

  Scenario: An audit whose pull request was squashed is refused
    Given an audit of "demo" "0.2.0" naming a commit of a branch that main took squashed
    When I run pubrules "audit" "--check" "demo" "0.2.0"
    Then it fails
    And stderr mentions "which is not an ancestor of HEAD"
    And stderr mentions "main takes merge commits only, by the ruleset `pubrules protect` applies"
    And stderr mentions "pubrules audit prepare --rescope"

  Scenario: A shallow clone that cannot show the audited commit says to fetch more history
    Given an audit of "demo" "0.2.0" naming a commit older than a shallow clone holds
    When I run pubrules "audit" "--check" "demo" "0.2.0"
    Then it fails
    And stderr mentions "fetch more history"

