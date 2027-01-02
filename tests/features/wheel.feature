Feature: The wheel workflow of a Python package that releases its wheel
  `pubrules sync` writes .github/workflows/wheel.yml from pubrules.json's wheel block: it
  builds the wheel of each release from the release's tag, attaches it to the release,
  and, with "pypi": true, uploads that same file to PyPI. It starts when a release is
  published, or by hand for a version released already; nothing a pull request does,
  a fork's included, reaches the job that can write.

  @rule:wheel.release-only
  Rule: A wheel is built only from a protected release tag on main, by the one job that may write

  Scenario: A Python package that pubrel releases gets wheel.yml, and its wheel block
    Given a Python package whose ci block is '{"release": {"pubrel": "0.9.1"}}'
    And pubrel's repository tags "v0.9.1"
    When I run pubrules "sync"
    Then it succeeds
    And pubrules.json has no wheel block
    And wheel.yml starts on "release, workflow_dispatch" alone
    And wheel.yml's wheel job checks out "refs/tags/${{ steps.tag.outputs.tag }}"
    And wheel.yml has no pypi job
    When I run pubrules "sync" "--check"
    Then it succeeds

  Scenario: Only its wheel job may write, and it reads no pull request's commit
    Given a Python package whose ci block is '{"release": {"pubrel": "0.9.1"}}'
    And pubrules.json's wheel block is '{"pypi": true}'
    And pubrel's repository tags "v0.9.1"
    When I run pubrules "sync"
    Then it succeeds
    And wheel.yml's permissions are "contents: read", its wheel job's "contents: write"
    And wheel.yml's pypi job's permissions are "contents: read, id-token: write", in the environment "pypi"
    And wheel.yml says nothing of "workflow_run", "head_sha", "pull_request"
    And wheel.yml's checkout keeps no credentials

  Scenario: Its wheel job follows the repository's default runner, and its pypi job stays on GitHub's
    Given a Python package whose ci block is '{"runs-on": "my-runners", "release": {"pubrel": "0.9.1"}}'
    And pubrules.json's wheel block is '{"pypi": true}'
    And pubrel's repository tags "v0.9.1"
    When I run pubrules "sync"
    Then it succeeds
    And wheel.yml's wheel job runs on "${{ contains(fromJSON('["my-runners","ubuntu-latest"]'), vars.CI_RUNS_ON) && vars.CI_RUNS_ON || 'my-runners' }}", its pypi job on "ubuntu-latest"
    When I run pubrules "sync" "--check"
    Then it succeeds

  Scenario Outline: A wheel.yml of the repository's own gives the block what it did, and is replaced
    Given a Python package whose ci block is '{"release": {"pubrel": "0.9.1"}}'
    And pubrel's repository tags "v0.9.1"
    And a wheel.yml of its own that <does>
    When I run pubrules "sync" "--check"
    Then it fails
    And stderr mentions "pubrules.json has no wheel block, and pubrules writes .github/workflows/wheel.yml now"
    When I run pubrules "sync"
    Then it succeeds
    And pubrules.json's wheel block is '<block>'
    And wheel.yml starts on "release, workflow_dispatch" alone
    When I run pubrules "sync" "--check"
    Then it succeeds

    Examples:
      | does                                                         | block                                                               |
      | uploads to PyPI                                              | {"pypi": true}                                                      |
      | attaches it only                                             | {"pypi": false}                                                     |
      | uploads to PyPI, writing its commit to src/demo/release-commit | {"pypi": true, "release_commit": "src/demo/release-commit"}       |

  Scenario: The release's commit goes in the wheel, and is checked there
    Given a Python package whose ci block is '{"release": {"pubrel": "0.9.1"}}'
    And pubrules.json's wheel block is '{"pypi": true, "release_commit": "src/demo/release-commit"}'
    And pubrel's repository tags "v0.9.1"
    When I run pubrules "sync"
    Then it succeeds
    And the file ".github/workflows/wheel.yml" includes "git rev-parse HEAD > src/demo/release-commit"
    And the file ".github/workflows/wheel.yml" includes "unzip -p \"dist/$wheel\" demo/release-commit"

  Scenario: "wheel": false leaves wheel.yml the repository's own
    Given a Python package whose ci block is '{"release": {"pubrel": "0.9.1"}}'
    And pubrules.json's wheel block is 'false'
    And pubrel's repository tags "v0.9.1"
    And a wheel.yml of its own that uploads to PyPI
    When I run pubrules "sync"
    Then it succeeds
    And the file ".github/workflows/wheel.yml" includes "gh-action-pypi-publish@v1"

  Scenario Outline: A wheel block that can't work stops sync: <why>
    Given a Python package whose ci block is '<ci>'
    And pubrules.json's wheel block is '<block>'
    And pubrel's repository tags "v0.9.1"
    When I run pubrules "sync"
    Then it fails
    And stderr mentions "<says>"

    Examples:
      | why                              | ci                                       | block                                    | says                                                    |
      | a release no app makes           | {"release": {"pubrel": "0.5.4"}}         | {"pypi": true}                           | the ci block's release needs pubrel 0.6.1 or later      |
      | no release                       | {"release": false}                       | {"pypi": true}                           | the ci block makes none                                 |
      | a key it has not                 | {"release": {"pubrel": "0.9.1"}}         | {"pypi": true, "name": "x"}              | the wheel block has no name                             |
      | pypi not a boolean               | {"release": {"pubrel": "0.9.1"}}         | {"pypi": "yes"}                          | the wheel block's pypi is true or false                 |
      | a commit file outside the source | {"release": {"pubrel": "0.9.1"}}         | {"release_commit": "../x"}               | the wheel block's release_commit is a file of the package |

  Scenario: Release tags no ruleset protects stop sync, as anyone who can push could tag a wheel
    Given a Python package whose ci block is '{"release": {"pubrel": "0.9.1"}}'
    And pubrules.json's protect block is '{"checks": ["ci / passed"], "tags": false}'
    And pubrel's repository tags "v0.9.1"
    When I run pubrules "sync"
    Then it fails
    And stderr mentions "turn tag protection on (the protect block's tags: true, the default)"

  Scenario: The wheel job builds only a tag whose commit is on the default branch, before it checks out anything
    Given a Python package whose ci block is '{"release": {"pubrel": "0.9.1"}}'
    And pubrel's repository tags "v0.9.1"
    When I run pubrules "sync"
    Then it succeeds
    And wheel.yml's wheel job runs, in order, "The release's tag", "The tag's commit is on the default branch", then its checkout
    And the step "The tag's commit is on the default branch" runs in bash and asks GitHub to compare the default branch with the tag, building only when it is "identical" or "behind"

  Scenario: A package that makes no release gets no wheel.yml, and keeps one of its own
    Given a Python package whose ci block is '{"release": false}'
    When I run pubrules "sync"
    Then it succeeds
    And the file ".github/workflows/wheel.yml" does not exist
    Given a wheel.yml of its own that uploads to PyPI
    When I run pubrules "sync"
    Then it succeeds
    And pubrules.json has no wheel block
    And the file ".github/workflows/wheel.yml" includes "gh-action-pypi-publish@v1"

  Scenario: integrations.json declares what wheel.yml uses, for the scan
    Given a Python package whose ci block is '{"release": {"pubrel": "0.9.1"}}'
    And pubrules.json's wheel block is '{"pypi": true}'
    And pubrel's repository tags "v0.9.1"
    And a file "integrations.json" holding:
      """
      {"version": 2, "uses": []}
      """
    When I run pubrules "sync"
    Then it succeeds
    And integrations.json declares ".github/workflows/wheel.yml" under "github.repo-ops" and "github.actions-oidc"
