Feature: A content repository is one pubrules neither releases nor deploys
  A content repository holds authored information, documents or data, and is
  private. pubrules keeps its common files in step and writes its CI, but it has
  no release, no release tags and no secrets wrapper: whatever builds, checks
  or versions what it holds is its own tooling's, run as the ci tests job.

  @rule:repository.content
  Rule: A content repository has the common files and checks, and is neither released, deployed nor scanned

  Scenario: init writes the common files only, and needs no project
    Given an empty repository
    When I run pubrules "init" "--kind=content"
    Then it succeeds
    And the repository has "pubrules", "AGENTS.md", "tests/requirements-pubrules.txt", "tests/install-lock", "tests/requirements.txt", ".github/workflows/ci.yml"
    And the file "with-secrets" does not exist
    And the file "with-secrets.json" does not exist
    And the file "pubsec" does not exist
    And the file "pubdeploy" does not exist
    And the file "pubrules.mk" does not exist
    And the file "pubrules-python.mk" does not exist
    And the file "rust-toolchain.toml" does not exist
    And the file "Makefile" does not exist
    And pubrules.json reads {"kind": "content", "ci": {}}

  Scenario: A repository just initialised as content is in step
    Given a repository initialised as "content"
    When I run pubrules "sync" "--check"
    Then it succeeds
    And it prints "in step with pubrules"

  Scenario: Without a test command, CI runs only the checks, and shellcheck on its shell scripts
    Given a content repository whose ci block is '{}'
    When I run pubrules "sync"
    Then it succeeds
    And ci calls the entry "content-ci.yml"
    And on "pull_request" ci runs the jobs "checks, passed"
    And on "push" ci runs the jobs "tested, checks, passed"
    And the entry gives its "checks" job "shellcheck" "${{ inputs.shellcheck }}"
    And the entry takes "shellcheck", "**/*.sh" by default
    And ci has no release
    And no workflow pubrules writes scans with SonarQube Cloud

  Scenario: With a test command, CI runs its tooling's checks as the tests job
    Given a content repository whose ci block is '{"with": {"setup": "make venv", "test": "make check", "shellcheck": "bin/*"}}'
    When I run pubrules "sync"
    Then it succeeds
    And on "pull_request" ci runs the jobs "checks, tests, passed"
    And ci gives the entry "test" "make check"
    And ci gives the entry "setup" "make venv"
    And ci gives the entry "shellcheck" "bin/*"
    And the entry's "tests" job calls "job-service-tests.yml"
    And the entry's "checks" job calls "job-service-checks.yml"
    And ci has no release

  Scenario: A links command runs on the nightly only, out through the node the repository attached
    Given a content repository whose ci block is '{"events": ["pr", "queue", "main", "nightly"], "with": {"test": "make check", "links": "./pubdoc review --automatic --only links"}}'
    When I run pubrules "sync"
    Then it succeeds
    And on "pull_request" ci runs the jobs "checks, tests, passed"
    And on "schedule" ci runs the "links" job
    And on "workflow_dispatch" ci runs the "links" job
    And ci gives the entry "links" "./pubdoc review --automatic --only links"
    And ci gives the entry "egress-node" "${{ vars.EGRESS_NODE }}"
    And ci passes the entry "TS_EGRESS_OAUTH_SECRET" as "${{ secrets.TS_EGRESS_OAUTH_SECRET }}"
    And the entry's "links" job calls "job-doc-links.yml"
    And the entry gives its "links" job "egress-node" "${{ inputs.egress-node }}"
    And the entry passes its "links" job "TS_EGRESS_OAUTH_SECRET" by name
    And ci grants the entry the permissions "actions: read, contents: read, id-token: write, pull-requests: read"
    And the entry grants its "links" job the permissions "contents: read, id-token: write"
    And the entry grants its "tests" job the permissions "contents: read"

  Scenario: Without a links command there is no link check, nor its node or secret
    Given a content repository whose ci block is '{"events": ["pr", "queue", "main", "nightly"], "with": {"test": "make check"}}'
    When I run pubrules "sync"
    Then it succeeds
    And ci gives the entry no "egress-node"
    And ci gives the entry no "links"
    And ci grants the entry the permissions "actions: read, contents: read, pull-requests: read"

  Scenario: A links command without the nightly is refused
    Given a content repository whose ci block is '{"with": {"links": "./pubdoc review --automatic --only links"}}'
    When I run pubrules "sync"
    Then it fails
    And stderr mentions "with.links runs on the nightly: add"
    And stderr mentions "nightly"


  Scenario: A content repository has no scan to turn on
    Given a content repository whose ci block is '{"jobs": {"sonar": {"events": ["pr"]}}}'
    When I run pubrules "sync"
    Then it fails
    And stderr mentions "jobs names sonar, which content has not"

  Scenario: Its runners are the ci block's, as for any kind
    Given a content repository whose ci block is '{"runs-on": "my-runners", "with": {"test": "make check"}}'
    When I run pubrules "sync"
    Then it succeeds
    And the plan runs the "tests" job on "my-runners"
    And the plan runs the "checks" job on "my-runners"

  Scenario Outline: A content repository's protect block keeps no release tags
    Given a content repository whose protect block is <block>
    When I read its protect entry
    Then its entry has tags <tags> and no release app

    Examples:
      | block                                            | tags  |
      | {"checks": ["ci / passed"]}                      | false |
      | {"checks": ["ci / passed"], "tags": false}       | false |

  Scenario Outline: A content repository's protect block refuses release tags and a release app
    Given a content repository whose protect block is <block>
    When I run pubrules "sync" "--check"
    Then it fails
    And stderr mentions "<message>"

    Examples:
      | block                                               | message                                                    |
      | {"checks": ["ci / passed"], "tags": true}           | "tags" is not for a content repository                     |
      | {"checks": ["ci / passed"], "release_app": 12345}   | "release_app" is not for a content repository              |

  Scenario: Another kind's protect block still defaults to release tags, let through by its release app
    Given a service repository whose protect block is {"checks": ["ci / passed"], "release_app": 5925482}
    When I read its protect entry
    Then its entry has tags true and release app 5925482
