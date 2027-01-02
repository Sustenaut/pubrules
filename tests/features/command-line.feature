Feature: pubrules' command line
  People, language models, the nightly and every repository's CI type these
  commands, so they behave alike (pubcli's rules) and keep the words others use.

  Rule: pubrules follows the rules every pub program's commands follow

  Scenario: pubcli finds nothing to change
    When pubcli checks the installed pubrules
    Then it succeeds
    And stderr mentions "pubrules follows the rules"

  Scenario: Only the command line needs pubcli, so what imports pubrules does not
    When I look for the modules that import pubcli
    Then they are "cli.py"

  Scenario: The suite's pins have each package pubrules requires
    When I compare the suite's pins with what pubrules requires
    Then no requirement is left out

  @rule:cli.asks-first
  Rule: A command that changes something shared, or costs money, asks first

  Scenario Outline: With nobody to answer, it changes nothing and says how to go ahead
    Given a repository initialised as "utility"
    When I run pubrules <command>
    Then the exit code is 77
    And stderr mentions "pass --yes to go ahead"

    Examples:
      | command                                                                                   |
      | "service-needs" "--unit" "storage" "--stage" "ask" "--engine" "http://127.0.0.1:9"        |
      | "label-release" "ask" "--package" "demo" "--plan" "abc" "--engine" "http://127.0.0.1:9"   |

  Scenario: The workflows, makefiles and launchers use words pubrules has
    When I read the pubrules commands in the workflows and templates
    Then pubrules takes each of them
    And each one that asks first has "--yes"

  @rule:cli.pinned
  Rule: The audit's own commands run only as the pubrules the repository pins

  Scenario Outline: Another pubrules than the pinned one is refused
    Given a repository initialised as "utility"
    And a file "tests/requirements.lock" holding "pubrules @ https://example.org/download/v0.0.0/pubrules-0.0.0-py3-none-any.whl"
    When I run pubrules <command>
    Then the exit code is 78
    And stderr mentions "this repository pins pubrules 0.0.0"

    Examples:
      | command                             |
      | "audit-prepare" "--package" "demo"  |
      | "audit-draft" "--package" "demo"    |

  @rule:cli.old-words
  Rule: The audit's old words name the new command

  Scenario Outline: The old words fail and say what to type
    When I run pubrules <old>
    Then the exit code is 2
    And stderr mentions "<new>"

    Examples:
      | old                                     | new                                                      |
      | "audit" "prepare" "--package" "demo"    | audit prepare is now audit-prepare, with the same options |
      | "audit" "draft" "--package" "demo"      | audit draft is now audit-draft, with the same options     |
      | "--no-input" "audit" "prepare"          | audit prepare is now audit-prepare, with the same options |
      | "audit"                                 | --check                                                  |

  @rule:cli.exit-codes
  Rule: The exit code says what kind of failure it was

  Scenario Outline: What the library stops with has its own code
    Given pubrules' library stops as <kind>, saying "no such thing"
    When I call pubrules with "gherkin"
    Then the exit code is <code>
    And stderr mentions "pubrules: no such thing"

    Examples:
      | kind       | code |
      | Stopped    | 1    |
      | Usage      | 2    |
      | Bad        | 65   |
      | Missing    | 66   |
      | NoAnswer   | 69   |
      | NotAllowed | 77   |
      | Settings   | 78   |

  Scenario: Every kind the library has is given a code
    When I list the kinds pubrules' library stops with
    Then each has its own code

  Scenario: The last line on stderr is why record failed, for the nightly to show
    Given a repository initialised as "utility"
    And pubrules' record stops, saying "release.json has no packages"
    When I call pubrules with "record 'Raise lxml'"
    Then it fails
    And the last line on stderr is "pubrules: release.json has no packages"

  Scenario Outline: A program that isn't installed is no bug in pubrules
    Given a repository initialised as "utility"
    And "<program>" is not installed
    When I call pubrules with "<command>"
    Then the exit code is 78
    And the last line on stderr is "pubrules: needs <program>, which isn't installed"

    Examples:
      | program | command                                |
      | pubrel  | record 'Raise lxml'                    |
      | cargo   | audit-prepare --package demo           |

  Scenario Outline: After an unexpected error too, the last line is the reason, for the nightly to show
    Given a repository initialised as "utility"
    And pubrules' <library> breaks, saying "no such key"
    When I call pubrules with "<command>"
    Then the exit code is 70
    And stderr mentions "this is a bug in pubrules"
    And the last line on stderr is "pubrules: unexpected error: RuntimeError: no such key"

    Examples:
      | library   | command                                  |
      | record    | record 'Raise lxml'                      |
      | wave pins | wave-pins --versions v.json --body b.md  |

  Scenario: A missing file that pubrules itself opens is still a bug
    Given a repository initialised as "utility"
    And pubrules' record opens a file that isn't there
    When I call pubrules with "record 'Raise lxml'"
    Then the exit code is 70
    And the last line on stderr mentions "FileNotFoundError"

  Scenario: A command that can't tell beforehand what it would change refuses --check
    Given a repository initialised as "utility"
    When I run pubrules "pins" "--check"
    Then the exit code is 2
    And stderr mentions "takes no --check"
