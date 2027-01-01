Feature: Every repository reports what a third-party update can newly do
  pubfleet's third-party.yml reports it on each pull request and blocks nothing. sync
  writes the workflow that calls it, and the nightly moves that workflow's pin.

  @rule:updates_report.caller
  Rule: sync owns the report's caller but for its pin, which stays when it is pubfleet's at a release's commit

  Scenario Outline: init gives a <kind> repository the report, apart from its CI
    Given an empty repository
    When I run pubrules "init" "--kind=<kind>" "--project=Example"
    Then it succeeds
    And it prints "managed  .github/workflows/third-party.yml"
    And the file ".github/workflows/third-party.yml" includes "name: third-party"
    And the file ".github/workflows/third-party.yml" includes "on: pull_request"
    And the file ".github/workflows/third-party.yml" includes "uses: Sustenaut/pubfleet/.github/workflows/third-party.yml@"

    Examples:
      | kind    |
      | utility |
      | rust    |
      | service |
      | content |

  Scenario: A repository without the report fails the check
    Given a repository initialised as "utility"
    And the report on third-party updates is taken away
    When I run pubrules "sync" "--check"
    Then it fails
    And stderr mentions ".github/workflows/third-party.yml differs"

  Scenario: sync writes the report where it is missing
    Given a repository initialised as "utility"
    And the report on third-party updates is taken away
    When I run pubrules "sync"
    Then it succeeds
    And it prints "updated  .github/workflows/third-party.yml"
    And the report is as pubrules writes it, with its own pin

  Scenario Outline: A pin the nightly moved is in step, and sync keeps it
    Given a repository initialised as "utility"
    And the report's pin has moved to "0123456789abcdef0123456789abcdef01234567 # v9.10.11"
    When I run pubrules <command>
    Then it succeeds
    And it prints "<said>"
    And the file ".github/workflows/third-party.yml" includes "third-party.yml@0123456789abcdef0123456789abcdef01234567 # v9.10.11"

    Examples:
      | command          | said                  |
      | "sync"           | already in step       |
      | "sync" "--check" | in step with pubrules |

  Scenario Outline: A report with <change> fails the check
    Given a repository initialised as "utility"
    And the report has "<new>" for "<old>"
    When I run pubrules "sync" "--check"
    Then it fails
    And stderr mentions ".github/workflows/third-party.yml differs"

    Examples:
      | change                        | old                      | new                                     |
      | another name                  | name: third-party        | name: packages                          |
      | another repository's workflow | uses: Sustenaut/pubfleet | uses: Example/pubfleet                  |
      | another trigger               | on: pull_request         | on: pull_request_target                 |
      | another job                   | report:                  | something:                              |
      | a pin by tag                  | @f66e0f722eef3692cf88c868fa8f31b0fd5af73c # v0.19.2 | @v0.19.2     |
      | a pin without a version       | # v0.19.2                | # main                                  |

  Scenario: sync puts a changed report back and keeps its pin
    Given a repository initialised as "utility"
    And the report's pin has moved to "0123456789abcdef0123456789abcdef01234567 # v9.10.11"
    And the report has "name: packages" for "name: third-party"
    When I run pubrules "sync"
    Then it succeeds
    And the file ".github/workflows/third-party.yml" includes "name: third-party"
    And the file ".github/workflows/third-party.yml" includes "third-party.yml@0123456789abcdef0123456789abcdef01234567 # v9.10.11"

  Scenario: The report comes from the owner the repository names for its workflows
    Given a repository initialised as "utility"
    And pubrules.json names the workflows owner "Example"
    When I run pubrules "sync"
    Then it succeeds
    And the file ".github/workflows/third-party.yml" includes "uses: Example/pubfleet/.github/workflows/third-party.yml@"

  Scenario: pins moves the pin that sync writes
    Given a repository initialised as "utility"
    And the release state says the latest "Sustenaut/pubfleet" is "9.9.9" at "0123456789abcdef0123456789abcdef01234567"
    When I run pubrules "pins" "--no-lock"
    Then it succeeds
    And it prints "third-party.yml: Sustenaut/pubfleet 0.19.2 -> 9.9.9"
    And the file ".github/workflows/third-party.yml" includes "third-party.yml@0123456789abcdef0123456789abcdef01234567 # v9.9.9"

  Scenario Outline: A latest release the release state gives without <what> is refused
    Given a repository initialised as "utility"
    And the release state says the latest "Sustenaut/pubfleet" is "<version>" at "<commit>"
    When I run pubrules "pins" "--no-lock"
    Then it fails
    And stderr mentions "latest.Sustenaut/pubfleet must be"

    Examples:
      | what           | version | commit                                   |
      | a version      | newest  | 0123456789abcdef0123456789abcdef01234567 |
      | a whole commit | 9.9.9   | 0123456                                  |

  Scenario: In pubfleet the reusable workflow stays, and its caller has another name
    Given a repository initialised as "utility"
    And the repository is pubfleet, with the reusable workflow in place of its caller
    When I run pubrules "sync"
    Then it prints "updated  .github/workflows/outside-packages.yml"
    And the file ".github/workflows/third-party.yml" includes "workflow_call"
    And the file ".github/workflows/outside-packages.yml" includes "name: third-party"
