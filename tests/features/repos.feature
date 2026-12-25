Feature: A repos file says which repositories pubrules protect acts on
  How a repository is protected stays in its own pubrules.json. pubfleet reads
  the same file, and makes it from an owner's state file.

  @rule:repos.sound-file
  Rule: A repos file names the repositories protect acts on, and a wrong one is refused

  Scenario: pubrules protect --check reads the repositories the file marks
    Given the repos file marks "o/one" to protect, and "o/two" not
    And "o/one" has a protect block requiring "ci / passed"
    When I run pubrules "protect" "--check" "--repos" "repos.json"
    Then it prints "o/one: no ruleset on its default branch"
    And it does not print "o/two"
    And it warns of nothing

  Scenario: A repository marked to protect needs a protect block
    Given the repos file marks "o/one" to protect, and "o/two" not
    When I run pubrules "protect" "--check" "--repos" "repos.json"
    Then it does not succeed
    And it prints "o/one: no pubrules.json on its default branch"

  Scenario: --repos takes the place of --require
    Given the repos file marks "o/one" to protect, and "o/two" not
    When I run pubrules "protect" "--repos" "repos.json" "--require" "build"
    Then it does not succeed
    And it warns "--repos takes the place of --require"

  Scenario: An entry may hold every setting at once
    Given the repos file gives "o/one" every setting an entry may hold
    When the repos file is read
    Then its one entry comes back as written

  Scenario Outline: A repos file that is wrong is refused, saying why
    Given an empty repository
    And a file "repos.json" holding "<text>"
    When I run pubrules "protect" "--check" "--repos" "repos.json"
    Then it does not succeed
    And it warns "<message>"

    Examples:
      | text                                                       | message                     |
      | nonsense                                                   | needs a "repositories" list |
      | {"repositories": {}}                                       | is not a list               |
      | {"repositories": [{"protect": true}]}                      | needs a repo, OWNER/NAME    |
      | {"repositories": [{"repo": "nope"}]}                       | needs a repo, OWNER/NAME    |
      | {"repositories": [{"repo": "a/b", "checks": []}]}          | checks is not a setting     |
      | {"repositories": [{"repo": "a/b", "protect": "yes"}]}      | "protect" must be true      |
      | {"repositories": [{"repo": "a/b", "queue": "yes"}]}        | "queue" must be true        |
      | {"repositories": [{"repo": "a/b", "project": 1}]}          | "project" must be a name    |
      | {"repositories": [{"repo": "a/b"}, {"repo": "a/b"}]}       | a/b more than once          |
