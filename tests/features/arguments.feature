Feature: A command-line argument cannot reach outside the repository
  A file pubrules writes or reads because an argument named it lies in the
  working directory or a temporary directory, and an argument pubrules passes
  on to another program can never be taken for one of that program's
  options.

  Background:
    Given an empty repository

  @rule:paths.confined
  Rule: A path given on the command line stays in the repository or a temporary directory, and no value is taken for an option

  Scenario Outline: A file outside the repository and the temporary directories is refused
    When I run pubrules <args>
    Then it fails
    And stderr mentions "must be in the working directory or a temporary directory"

    Examples:
      | args                                                                        |
      | "nightly" "--pubrel" "0.5.3" "--body" "/etc/pubrules-body.md" |
      | "crates" "--report" "../../../../../../../etc/pubrules-crates.json"           |

  Scenario: A row's text that pubrel would take for an option is refused
    When I run pubrules "record" "--" "--package=other"
    Then it fails
    And stderr mentions "which pubrel would take for an option"

  Scenario: A crate name that cargo would take for an option is refused
    When the supply chain of the crate "--manifest-path=/elsewhere/Cargo.toml" is resolved
    Then it stops with "is not a crate in this workspace"

  Scenario: A file in the Actions runner's temporary directory is allowed
    Given RUNNER_TEMP names the directory "runner-temp"
    When pubrules confines the file "runner-temp/changed-files"
    Then it is allowed

  @rule:nightly.pubrel-arguments
  Rule: What pubrel is given is a category it knows, a version read whole, or a row's text unchanged

  Scenario: A row in a category pubrel does not know is refused
    When pubrules records "Tidied" as a row in the category "tidied"
    Then it stops with "pubrel has no category 'tidied'"

  Scenario: record's --category names a pubrel category or is refused
    When I run pubrules "record" "--category" "tidied" "Tidied"
    Then it fails
    And stderr mentions "pubrel has no category 'tidied'"

  Scenario: A tool's version is the first x.y.z it prints
    When pubrules reads the version of "python3"
    Then it is three numbers

  Scenario: A tool that prints no version has none
    When pubrules reads the version of "true"
    Then it has no version

  Scenario: A row's text goes to pubrel add as it was given
    Given a pubrel that asks for a row for the package "demo"
    When pubrules records "Tidied the nightly" as a row in the category "internal" with it
    Then pubrel add was run with "--package demo internal Tidied the nightly"
