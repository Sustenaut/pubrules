Feature: A service runs its secret-needing commands through ./with-secrets
  A service is a private repository that deploys rather than releases.
  `pubrules init --kind=service` gives it a managed `with-secrets`, which reads
  a Bitwarden Secrets Manager project with bws and runs one command with the
  secrets in its environment, set up by pubrules.json's bitwarden block.
  That script is one line that runs `./pubsec run`, and ./pubsec, which
  pubrules writes beside it, runs the pubsec release pubrules pins, its wheel
  checked against its sha256: what `pubsec run` does is pubsec's suite's.

  @rule:repository.service
  Rule: A service's commands that need secrets run through managed launchers, its uses declared once

  Scenario: init writes the wrapper, its settings and the CI its ci block gives
    Given an empty repository
    When I run pubrules "init" "--kind=service" "--project=infra"
    Then it succeeds
    And the repository has "with-secrets", ".github/workflows/ci.yml", "tests/requirements-pubrules.txt"
    And the file "with-secrets" can be run
    And the file "with-secrets.json" does not exist
    And the file "pubrules.json" includes ""bitwarden": {"
    And the file "pubrules.json" does not include "terraform"
    And the file "pubrules.json" includes ""project": "infra""
    And the file ".github/workflows/ci.yml" includes "service-ci.yml@v"
  Scenario: A service names the project its secrets are in
    Given an empty repository
    When I run pubrules "init" "--kind=service"
    Then it fails
    And stderr mentions "--project=NAME"
  Scenario: with-secrets is managed, so an edited copy fails the check
    Given a repository initialised as service for the project "infra"
    And a file "with-secrets" holding "edited"
    When I run pubrules "sync" "--check"
    Then it fails
    And stderr mentions "with-secrets differs"
    When I run pubrules "sync"
    Then it succeeds
    And the file "with-secrets" can be run
  Scenario Outline: A kind pubrules no longer has names the one to use
    Given an empty repository
    And a file "pubrules.json" holding "{"kind": "<old>"}"
    When I run pubrules "sync" "--check"
    Then it fails
    And stderr mentions "the kind "<old>" is now "utility""

    Examples:
      | old            |
      | python         |
      | python-utility |
  Scenario Outline: sync moves a Bitwarden use declared on with-secrets or with-secrets.json to pubrules.json
    Given a repository initialised as service for the project "infra"
    And a file "integrations.json" holding "{"uses": [{"plugin": "bitwarden.secrets", "paths": ["<old>", "push-secrets.sh"], "mode": "required"}]}"
    When I run pubrules "sync" "--check"
    Then it fails
    And stderr mentions "or pubrules.json's bitwarden block for Bitwarden"
    When I run pubrules "sync"
    Then the file "integrations.json" includes ""push-secrets.sh""
    And the file "integrations.json" includes ""pubrules.json""
    And the file "integrations.json" does not include ""<old>""
    When I run pubrules "sync" "--check"
    Then it succeeds

    Examples:
      | old               |
      | with-secrets      |
      | with-secrets.json |

  Scenario: sync moves another use declared on a with-secrets.json that is gone to pubrules.json
    Given a repository initialised as service for the project "infra"
    And a file "integrations.json" holding "{"uses": [{"plugin": "bitwarden.secrets", "paths": ["pubrules.json"], "mode": "required"}, {"plugin": "terraform.hetzner", "paths": ["with-secrets.json", "infra/main.tf"], "mode": "required"}]}"
    When I run pubrules "sync"
    Then the file "integrations.json" includes ""infra/main.tf""
    And the file "integrations.json" includes ""pubrules.json""
    And the file "integrations.json" does not include "with-secrets.json"
    When I run pubrules "sync" "--check"
    Then it succeeds

  Scenario: sync declares the bitwarden block as a Bitwarden use where none is declared
    Given a repository initialised as service for the project "infra"
    And a file "integrations.json" holding "{"uses": []}"
    When I run pubrules "sync"
    Then the file "integrations.json" includes ""plugin": "bitwarden.secrets""
    And the file "integrations.json" includes ""pubrules.json""

  Scenario: A repository with no bitwarden block keeps its declaration
    Given a repository initialised as "utility"
    And a file "integrations.json" holding "{"uses": [{"plugin": "bitwarden.secrets", "paths": ["with-secrets"], "mode": "required"}]}"
    When I run pubrules "sync"
    Then the file "integrations.json" does not include "pubrules.json"

  Scenario: deploy.providers' wheels join the tests' requirements, where sync --check reads their need types
    Given a repository initialised as "utility"
    And pubrules.json has a deploy block
    When I run pubrules "sync"
    Then it succeeds
    And "tests/requirements-pubrules.txt" lists the pubsec and pubdeploy of deploy.providers by their wheels

  Scenario: Without a deploy block the tests' requirements name no provider
    Given an empty repository
    When I run pubrules "init" "--kind=utility"
    Then it succeeds
    And the file "tests/requirements-pubrules.txt" does not include "pubsec"

  Scenario: init writes ./pubsec beside ./with-secrets, which runs it
    Given an empty repository
    When I run pubrules "init" "--kind=service" "--project=infra"
    Then it succeeds
    And the file "pubsec" can be run
    And the file "with-secrets" includes "/pubsec" run --cwd "$PWD" -- "$@""
    And "pubsec" runs the pubsec the release state lists

  Scenario: ./with-secrets runs ./pubsec run in the directory it is called from, from the checked wheel
    Given a repository initialised as service for the project "infra"
    And deploy.providers lists a pubsec wheel in the cache, at "9.9.9"
    And uvx records how it was run
    When I run ./with-secrets "terraform" "plan" in the directory "infra"
    Then it succeeds
    And uvx ran pubsec from the cached wheel with "run --cwd {repo}/infra -- terraform plan"

  Scenario: ./pubsec refuses a wheel that is not the one pinned
    Given a repository initialised as service for the project "infra"
    And deploy.providers lists a pubsec wheel in the cache, at "9.9.9"
    And the cached wheel has changed
    And uvx records how it was run
    When I run ./with-secrets "terraform" "plan" in the directory "infra"
    Then it fails
    And stderr mentions "is not the wheel deploy.providers pins"
    And uvx was not run

  Scenario: Any repository whose bitwarden block names a project gets ./pubsec and ./with-secrets
    Given a repository initialised as "utility"
    And a file "pubrules.json" holding "{"kind": "utility", "ci": {}, "bitwarden": {"version": 1, "project": "infra"}}"
    When I run pubrules "sync" "--check"
    Then it fails
    And stderr mentions "pubsec differs"
    When I run pubrules "sync"
    Then the file "pubsec" can be run
    And the file "with-secrets" can be run
