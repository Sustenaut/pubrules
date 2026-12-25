Feature: Every Python package runs its suite by the same make targets
  A Python package's Makefile includes pubrules-python.mk, which pubrules
  manages: its venv, functional, links, rules, retest, lint, fmt, lock, sync-check, wheel, clean and help.
  The suite runs on every core (pytest-xdist) and its coverage, the
  workers' and the programs' it starts, is combined into
  coverage/coverage.xml. sync --check holds every package to it.

  @rule:repository.python-make
  Rule: Every Python package has the same make targets, and keeps its workers' coverage

  Scenario: sync writes pubrules-python.mk and seeds a Makefile that includes it
    Given a Python package
    When I run pubrules "sync"
    Then it succeeds
    And the repository has "pubrules-python.mk", "Makefile"
    And the Makefile includes pubrules-python.mk
    When I run pubrules "sync" "--check"
    Then it prints "in step with pubrules"

  Scenario: The suite runs on every core, its coverage combined, unless PYTEST_ARGS says otherwise
    Given a Python package
    When I run pubrules "sync"
    Then "make functional" runs pytest with "-n auto" and writes coverage/coverage.xml
    And "make functional PYTEST_ARGS=" runs pytest without "-n"
    And "make functional FUNCTIONAL_ENV=PYTHONPATH=src" runs the suite with "PYTHONPATH=src"
    And "make help" lists "venv, functional, links, rules, retest, lint, fmt, lock, sync-check, wheel, clean, check"

  Scenario: make links traces the suite, and make rules holds the rules against it
    Given a Python package
    When I run pubrules "sync"
    Then "make links" runs pytest with "-n auto -p pubtest.trace" and writes coverage/coverage.xml
    And "make links" ends with "pubtest links"
    And "make rules" ends with "pubdep rules --check"

  Scenario: make retest runs the tests that pubtest names, as the suite runs
    Given a Python package
    When I run pubrules "sync"
    Then "make retest FUNCTIONAL_ENV=PYTHONPATH=src" ends with "python -m pytest -q -n auto @../coverage/tests.args; fi"

  Scenario: make lint runs Ruff's lint and format checks, and make fmt applies them
    Given a Python package
    When I run pubrules "sync"
    Then "make lint" runs "ruff check ." then "ruff format --check ."
    And "make fmt" runs "ruff check --fix ." then "ruff format ."

  Scenario: A Makefile of its own that does not include pubrules-python.mk fails the check
    Given a Python package
    And a file "Makefile" holding "check:"
    When I run pubrules "sync"
    And I run pubrules "sync" "--check"
    Then it fails
    And stderr mentions "the Makefile does not include pubrules-python.mk"

  Scenario Outline: Coverage settings that would lose the workers' coverage fail the check
    Given a Python package
    And its pyproject.toml's [tool.coverage.run] is '<run>'
    When I run pubrules "sync"
    And I run pubrules "sync" "--check"
    Then it fails
    And stderr mentions "[tool.coverage.run] must set patch"

    Examples:
      | run                                      |
      | parallel = true                          |
      | patch = ["subprocess"]                   |
      | patch = ["execv"]\nparallel = true       |

  Scenario: Coverage settings that combine every worker's pass
    Given a Python package
    And its pyproject.toml's [tool.coverage.run] is 'patch = ["subprocess", "execv"]\nparallel = true'
    When I run pubrules "sync"
    And I run pubrules "sync" "--check"
    Then it prints "in step with pubrules"

  Scenario Outline: Only a Python package gets pubrules-python.mk
    Given a <kind> package
    When I run pubrules "sync"
    Then the file "pubrules-python.mk" does not exist

    Examples:
      | kind |
      | Node |
      | Rust |
