Feature: A package that keeps an items record has it checked
  A Python package whose pyproject.toml has a [tool.pubdep] table keeps an
  items record (items.json): its items, the tier of each, what each uses and
  their ids. pubrules pins pubdep beside the package's other test
  requirements, and the functional job runs `pubdep items --check`, so the
  record cannot drift from the code. A package without the table gets no
  pubdep.

  Scenario: A [tool.pubdep] table brings the pubdep that checks the record
    Given a Python repository that does not lint
    And its pyproject.toml has a [tool.pubdep] table
    When I run pubrules "sync"
    Then it succeeds
    And tests/requirements-pubrules.txt pins the pubdep this pubrules checks records with

  Scenario: Without a [tool.pubdep] table there is no pubdep
    Given a Python repository that does not lint
    When I run pubrules "sync"
    Then it succeeds
    And tests/requirements-pubrules.txt names no pubdep

  Scenario: A lock without the pinned pubdep fails the check until pubrules lock
    Given a Python repository that does not lint
    And its pyproject.toml has a [tool.pubdep] table
    And a lock that pins this pubrules and no pubdep
    When I run pubrules "sync"
    Then it prints "now run `pubrules lock`"
    When I run pubrules "sync" "--check"
    Then it fails
    And stderr mentions "does not pin pubdep"
    Given a lock that pins this pubrules and the pubdep it checks records with
    When I run pubrules "sync" "--check"
    Then stderr does not mention "pubdep"
