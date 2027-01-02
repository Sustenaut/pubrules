Feature: Every repository carries pubrules' rulesets, on main and on its release tags
  src/pubrules/ruleset.json is main's ruleset, and tag-ruleset.json the
  release tags', both shipped in the wheel. Which repositories carry it comes from a
  repos file or the command line, and the checks each requires from its own pubrules.json,
  or --require. `pubrules protect` creates or
  updates the rulesets through the GitHub API, and `pubrules protect --check`
  reports how a repository differs, changing nothing.

  @rule:protect.main
  Rule: Main takes only pull requests that passed their checks

  Scenario: The ruleset keeps main to pull requests that passed their checks
    When I build the ruleset requiring "ci / passed, SonarCloud Code Analysis"
    Then it targets the default branch and nobody may bypass it
    And it blocks deleting and force-pushing the branch
    And it takes changes only by pull request, with no approval needed
    And a pull request lands only as a merge commit, never squashed or rebased
    And it requires "ci / passed" from GitHub Actions and "SonarCloud Code Analysis" from SonarCloud
    And it merges through the merge queue, by merge commit, without asking the branch to be up to date

  Scenario: Without the merge queue, the ruleset requires a branch up to date with main
    When I build the ruleset requiring "ci / passed", without the merge queue
    Then it has no merge queue
    And it requires a branch to be up to date with main before it merges

  @rule:protect.release-tags
  Rule: Only the release app makes release tags, and tags are never kept without naming it

  Scenario: The tag ruleset leaves release tags to the release app alone
    When I build the tag ruleset for the release app 5925482
    Then it targets the tags "refs/tags/v*"
    And it blocks creating, moving and deleting them
    And only app 5925482 may bypass it

  Scenario Outline: The tag ruleset is never built without a release app
    When I build the tag ruleset for the release app <app>
    Then it is refused because no "release_app" is named

    Examples:
      | app   |
      | None  |
      | 0     |
      | true  |
      | "1"   |

  Scenario: A repository's protect block names the release app its tags let through
    Given the working directory is a clone of "o/site" whose pubrules.json requires "ci / passed"
    And its pubrules.json's protect block is {"checks": ["ci / passed"], "release_app": 5925482}
    And GitHub has no ruleset in "o/site"
    When I run pubrules "protect" "--yes"
    Then it succeeds
    And GitHub was sent a tag ruleset only app 5925482 may bypass

  Scenario: --release-app names the release app for the repositories --require protects
    Given GitHub has no ruleset in "o/foo"
    When I run pubrules "protect" "--yes" "--require" "ci / passed" "--release-app" "5925482" "o/foo"
    Then it succeeds
    And GitHub was sent a tag ruleset only app 5925482 may bypass

  Scenario: --require keeping release tags without --release-app is refused before GitHub is asked
    When I run pubrules "protect" "--yes" "--require" "ci / passed" "o/foo"
    Then it fails
    And stderr mentions "name the release app with --release-app ID, or leave the tag ruleset out with --no-tags"
    And GitHub was sent nothing

  Scenario: --release-app without --require is refused, since a pubrules.json names its own
    When I run pubrules "protect" "--yes" "--release-app" "5925482" "o/foo"
    Then it fails
    And stderr mentions "--release-app goes with --require"

  Scenario: A repository's block on GitHub keeping tags without a release app is reported, and nothing sent
    Given "o/site"'s pubrules.json on GitHub is "{"protect": {"checks": ["build"]}}"
    When I run pubrules "protect" "--yes" "o/site"
    Then it fails
    And it prints "no "release_app" is named"
    And GitHub was sent nothing

  Scenario Outline: sync --check refuses an unsound protect block
    Given its pubrules.json's protect block is <block>
    When I run pubrules "sync" "--check"
    Then it fails
    And stderr mentions "<reason>"

    Examples:
      | block                                        | reason                                  |
      | {"checks": ["build"], "release_app": "1"}    | "release_app" must be a GitHub App's id |
      | {"checks": ["build"], "bypass": 1}           | bypass is not a protect setting         |
      | {"checks": ["build"]}                        | no "release_app" is named               |
      | {"checks": ["build"], "tags": true}          | no "release_app" is named               |

  @rule:protect.converge
  Rule: protect makes GitHub's rulesets what the block says, and --check only reports

  Scenario: protect creates the ruleset where there is none
    Given "o/foo"'s pubrules.json on GitHub requires "ci / passed, release / release"
    And GitHub has no ruleset in "o/foo"
    When I run pubrules "protect" "--yes" "o/foo"
    Then it succeeds
    And it prints "o/foo: created "main changes by pull request, after CI""
    And it prints "o/foo: created "release tags only from CI""
    And GitHub was sent the ruleset for "o/foo" requiring "ci / passed, release / release"
    And GitHub was sent the tag ruleset for "o/foo"

  Scenario: protect a second time changes nothing, against GitHub's own defaults too
    Given "o/foo"'s pubrules.json on GitHub requires "ci / passed, release / release"
    And GitHub has no ruleset in "o/foo"
    When I run pubrules "protect" "--yes" "o/foo"
    And I run pubrules "protect" "--yes" "o/foo" again
    Then it succeeds
    And it prints "o/foo: "main changes by pull request, after CI" up to date"
    And it prints "o/foo: "release tags only from CI" up to date"
    And it does not print "updated"
    And the second run wrote nothing to "github"

  Scenario: protect --check reports a ruleset that differs, and changes nothing
    Given "o/foo"'s pubrules.json on GitHub requires "ci / passed"
    And GitHub has the ruleset "main" in "o/foo" requiring "test"
    When I run pubrules "protect" "--check" "o/foo"
    Then it fails
    And it prints "does not require ci / passed (app 15368)"
    And it prints "also requires test (app 15368)"
    And it prints "name is "main""
    And GitHub was sent nothing

  Scenario: protect updates the ruleset already on main, and renames it
    Given "o/foo"'s pubrules.json on GitHub requires "ci / passed"
    And GitHub has the ruleset "main" in "o/foo" requiring "test"
    When I run pubrules "protect" "--yes" "o/foo"
    Then it succeeds
    And it prints "o/foo: updated "main""
    And GitHub was sent the ruleset for "o/foo" requiring "ci / passed", replacing "main"
    And it prints "o/foo: "release tags only from CI" up to date"

  Scenario: A ruleset that matches is up to date, whatever GitHub adds to it
    Given "o/foo"'s pubrules.json on GitHub requires "ci / passed"
    And GitHub has pubrules' ruleset in "o/foo" requiring "ci / passed"
    When I run pubrules "protect" "--check" "o/foo"
    Then it succeeds
    And it prints "o/foo: "main changes by pull request, after CI" up to date"
    And it prints "o/foo: "release tags only from CI" up to date"

  Scenario: protect --check reports release tags without pubrules' tag ruleset
    Given "o/foo"'s pubrules.json on GitHub requires "ci / passed"
    And GitHub has only main's ruleset in "o/foo" requiring "ci / passed"
    When I run pubrules "protect" "--check" "o/foo"
    Then it fails
    And it prints "o/foo: no ruleset on its release tags"
    And GitHub was sent nothing

  @rule:protect.whose-block
  Rule: Each repository is protected by its own protect block

  Scenario: The named repositories' own pubrules.json are read
    Given "o/site"'s pubrules.json on GitHub requires "ci / passed, build"
    And GitHub has no ruleset in "o/site"
    When I run pubrules "protect" "--yes" "o/site"
    Then it succeeds
    And GitHub was sent the ruleset for "o/site" requiring "ci / passed, build"
    And GitHub was sent the tag ruleset for "o/site"

  Scenario: Inside a repository, with nothing named, protect reads ./pubrules.json
    Given the working directory is a clone of "o/site" whose pubrules.json requires "ci / passed", without tags
    And GitHub has no ruleset in "o/site"
    When I run pubrules "protect" "--yes"
    Then it succeeds
    And it prints "o/site: created "main changes by pull request, after CI""
    And GitHub was sent no tag ruleset

  Scenario: A pubrules.json without a protect block says what to add
    Given the working directory is a clone of "o/site" whose pubrules.json requires "ci / passed"
    And its pubrules.json has no protect block
    When I run pubrules "protect" "--yes"
    Then it fails
    And stderr mentions "./pubrules.json has no protect block"

  Scenario: protect says who may change a ruleset when GitHub refuses
    Given "o/foo"'s pubrules.json on GitHub requires "ci / passed"
    And GitHub refuses to change rulesets in "o/foo"
    When I run pubrules "protect" "--yes" "o/foo"
    Then it fails
    And it prints "needs a repository admin"

  Scenario: With nothing named and no ./pubrules.json, protect says what to give it
    When I run pubrules "protect" "--yes"
    Then it fails
    And stderr mentions "pass --repos FILE, or name the repositories with --require"

  @rule:protect.queue
  Rule: The merge queue is used unless the block leaves it out or GitHub does not offer it

  Scenario: A repository whose block has "tags": false gets only main's ruleset
    Given "o/site"'s pubrules.json on GitHub requires "ci / passed", without tags
    And GitHub has no ruleset in "o/site"
    When I run pubrules "protect" "--yes" "o/site"
    Then it succeeds
    And it prints "o/site: created "main changes by pull request, after CI""
    And GitHub was sent the ruleset for "o/site" requiring "ci / passed"
    And GitHub was sent no tag ruleset

  Scenario: A repository whose block has "queue": false gets main's ruleset without the merge queue
    Given "o/site"'s pubrules.json on GitHub requires "ci / passed", without the merge queue
    And GitHub has no ruleset in "o/site"
    When I run pubrules "protect" "--yes" "o/site"
    Then it succeeds
    And GitHub was sent the ruleset for "o/site" requiring "ci / passed", without the merge queue

  Scenario: --no-queue leaves out the merge queue
    Given GitHub has no ruleset in "o/baz"
    When I run pubrules "protect" "--yes" "--no-queue" "--require" "ci / passed" "--release-app" "5925482" "o/baz"
    Then it succeeds
    And GitHub was sent the ruleset for "o/baz" requiring "ci / passed", without the merge queue

  Scenario: A private repository off Enterprise Cloud gets main's ruleset without the merge queue
    Given "o/private" is a private repository of an organization on the "team" plan
    And GitHub has no ruleset in "o/private"
    When I run pubrules "protect" "--yes" "--require" "ci / passed" "--release-app" "5925482" "o/private"
    Then it succeeds
    And it prints "o/private: no merge queue: GitHub offers a merge queue to a private repository only on Enterprise Cloud, and o is on team"
    And it prints "main merges only after its required checks pass on a branch up to date with main"
    And GitHub was sent the ruleset for "o/private" requiring "ci / passed", without the merge queue

  Scenario: A private repository on Enterprise Cloud keeps the merge queue
    Given "o/private" is a private repository of an organization on the "enterprise" plan
    And GitHub has no ruleset in "o/private"
    When I run pubrules "protect" "--yes" "--require" "ci / passed" "--release-app" "5925482" "o/private"
    Then it succeeds
    And it prints nothing about a merge queue
    And GitHub was sent the ruleset for "o/private" requiring "ci / passed"

  Scenario: A personal account's repository gets main's ruleset without the merge queue
    Given "o/example-site" is a public repository of a personal account
    And GitHub has no ruleset in "o/example-site"
    When I run pubrules "protect" "--yes" "--require" "ci / passed" "--release-app" "5925482" "o/example-site"
    Then it succeeds
    And it prints "o/example-site: no merge queue: GitHub offers a merge queue only to an organization's repositories"
    And GitHub was sent the ruleset for "o/example-site" requiring "ci / passed", without the merge queue

  Scenario: Where GitHub still refuses the merge queue, protect tries once more without it
    Given GitHub refuses the merge queue in "o/foo"
    And GitHub has no ruleset in "o/foo"
    When I run pubrules "protect" "--yes" "--require" "ci / passed" "--release-app" "5925482" "o/foo"
    Then it succeeds
    And it prints "o/foo: warning: GitHub refused the merge_queue rule, so main goes without the queue"
    And GitHub was sent the ruleset for "o/foo" requiring "ci / passed", without the merge queue

  Scenario: protect --check takes a private repository's ruleset without the merge queue as up to date
    Given "o/private" is a private repository of an organization on the "team" plan
    And GitHub has pubrules' ruleset in "o/private" requiring "ci / passed", without the merge queue
    When I run pubrules "protect" "--require" "ci / passed" "--no-tags" "--check" "o/private"
    Then it succeeds
    And it prints "o/private: "main changes by pull request, after CI" up to date"
    And GitHub was sent nothing

  Scenario: protect --check reports a ruleset without the merge queue
    Given "o/foo"'s pubrules.json on GitHub requires "ci / passed"
    And GitHub has pubrules' ruleset in "o/foo" requiring "ci / passed", without the merge queue
    When I run pubrules "protect" "--check" "o/foo"
    Then it fails
    And it prints "no merge_queue rule"
    And it prints "required_status_checks.strict_required_status_checks_policy is true, not false"
    And GitHub was sent nothing

  Scenario: A repository's own pubrules.json can leave out the merge queue
    Given the working directory is a clone of "o/site" whose pubrules.json requires "ci / passed"
    And its pubrules.json's protect block is {"checks": ["ci / passed"], "queue": false, "release_app": 5925482}
    And GitHub has no ruleset in "o/site"
    When I run pubrules "protect" "--yes"
    Then it succeeds
    And GitHub was sent the ruleset for "o/site" requiring "ci / passed", without the merge queue

  @rule:protect.auto-merge
  Rule: Auto-merge is allowed only where the block says so, and otherwise left alone

  Scenario: A repository whose block has "auto_merge": true gets auto-merge allowed
    Given "o/site"'s pubrules.json on GitHub requires "ci / passed", with auto-merge
    And GitHub has only main's ruleset in "o/site" requiring "ci / passed"
    And "o/site" does not allow auto-merge
    When I run pubrules "protect" "--yes" "o/site"
    Then it succeeds
    And it prints "o/site: auto-merge now allowed"
    And GitHub was asked to allow auto-merge in "o/site"

  Scenario: protect --check reports auto-merge left off, and changes nothing
    Given "o/site"'s pubrules.json on GitHub requires "ci / passed", with auto-merge
    And GitHub has only main's ruleset in "o/site" requiring "ci / passed"
    And "o/site" does not allow auto-merge
    When I run pubrules "protect" "--check" "o/site"
    Then it fails
    And it prints "o/site: auto-merge is not allowed; pubrules wants it allowed"
    And GitHub was sent nothing

  Scenario: Auto-merge already allowed is up to date
    Given "o/site"'s pubrules.json on GitHub requires "ci / passed", with auto-merge
    And GitHub has only main's ruleset in "o/site" requiring "ci / passed"
    And "o/site" allows auto-merge
    When I run pubrules "protect" "--check" "o/site"
    Then it succeeds
    And it prints "o/site: auto-merge allowed, up to date"

  Scenario: Without auto_merge, protect leaves the setting alone
    Given "o/site"'s pubrules.json on GitHub requires "ci / passed", without tags
    And GitHub has only main's ruleset in "o/site" requiring "ci / passed"
    When I run pubrules "protect" "--yes" "o/site"
    Then it succeeds
    And it prints nothing about auto-merge
    And GitHub was sent nothing

  Scenario: A repository's own pubrules.json can allow auto-merge
    Given the working directory is a clone of "o/site" whose pubrules.json requires "ci / passed"
    And its pubrules.json's protect block is {"checks": ["ci / passed"], "tags": false, "auto_merge": true}
    And GitHub has only main's ruleset in "o/site" requiring "ci / passed"
    And "o/site" does not allow auto-merge
    When I run pubrules "protect" "--yes"
    Then it succeeds
    And GitHub was asked to allow auto-merge in "o/site"

  @rule:protect.sound-block
  Rule: A block or argument that is not sound is refused before anything is sent, and GitHub's refusals are shown

  Scenario: --no-tags leaves out the tag ruleset
    Given GitHub has no ruleset in "o/baz"
    When I run pubrules "protect" "--yes" "--no-tags" "--require" "ci / passed" "o/baz"
    Then it succeeds
    And GitHub was sent the ruleset for "o/baz" requiring "ci / passed"
    And GitHub was sent no tag ruleset

  Scenario: When GitHub rejects only the tag ruleset, main's is still reported
    Given GitHub has no ruleset in "o/foo"
    And GitHub rejects the tag ruleset for "o/foo" because "Actor GitHub Actions integration must be part of the ruleset source or owner organization"
    When I run pubrules "protect" "--yes" "--require" "ci / passed" "--release-app" "5925482" "o/foo"
    Then it fails
    And it prints "o/foo: created "main changes by pull request, after CI""
    And it prints "Actor GitHub Actions integration must be part of the ruleset source"

  Scenario: protect shows why GitHub rejected a ruleset
    Given "o/foo"'s pubrules.json on GitHub requires "ci / passed, SonarCloud Code Analysis"
    And GitHub rejects the ruleset for "o/foo" because "Invalid rule 'required_status_checks': integration 12526 is not installed"
    When I run pubrules "protect" "--yes" "o/foo"
    Then it fails
    And it prints "Validation Failed (HTTP 422); Invalid rule 'required_status_checks': integration 12526 is not installed"
    And it prints nothing about a repository admin

  Scenario: --require protects one repository with the checks it names, without a list
    Given GitHub has no ruleset in "o/baz"
    When I run pubrules "protect" "--yes" "--require" "ci / passed" "--require" "build" "--release-app" "5925482" "o/baz"
    Then it succeeds
    And GitHub was sent the ruleset for "o/baz" requiring "ci / passed, build"

  Scenario: --require needs the repositories it applies to
    When I run pubrules "protect" "--yes" "--require" "ci / passed"
    Then it fails
    And stderr mentions "name the repositories too"

  Scenario Outline: A protect block that is not sound is refused before GitHub is asked
    Given the working directory is a clone of "o/site" whose pubrules.json requires "ci / passed"
    And its pubrules.json's protect block is <block>
    When I run pubrules "protect" "--yes"
    Then it fails
    And stderr mentions "<reason>"
    And GitHub was sent nothing

    Examples:
      | block                                     | reason                                    |
      | {"checks": []}                            | "checks" must list at least one check     |
      | {"checks": "ci / passed"}                 | "checks" must list at least one check     |
      | {"checks": ["ci / passed", ""]}           | every check must be a name                |
      | {"checks": [" ci / passed"]}              | without surrounding spaces                |
      | {"checks": ["build", "build"]}            | "checks" lists a check twice              |
      | {"checks": ["build"], "tags": "no"}       | "tags" must be true or false, not "no"    |
      | {"checks": ["build"], "queue": 1}         | "queue" must be true or false, not 1      |
      | {"checks": ["build"], "tag": false}       | tag is not a protect setting              |
      | {"checks": ["build"], "release_app": "1"} | "release_app" must be a GitHub App's id   |
      | {"checks": ["build"], "release_app": true} | "release_app" must be a GitHub App's id  |
      | {"checks": ["build"], "release_app": 0}   | "release_app" must be a GitHub App's id   |
      | {"checks": ["build"], "release_app": 1.5} | "release_app" must be a GitHub App's id   |
      | {"checks": ["build"]}                     | no "release_app" is named                 |
      | ["build"]                                 | it is ["build"], not an object            |

  Scenario: A ./pubrules.json that is not JSON is refused
    Given the working directory is a clone of "o/site" whose pubrules.json requires "ci / passed"
    And its pubrules.json is "{not json"
    When I run pubrules "protect" "--yes"
    Then it fails
    And stderr mentions "./pubrules.json is not JSON"

  Scenario: A repository's pubrules.json on GitHub that is not JSON is reported, and nothing sent
    Given "o/site"'s pubrules.json on GitHub is "{not json"
    When I run pubrules "protect" "--yes" "o/site"
    Then it fails
    And it prints "o/site: its pubrules.json is not JSON"
    And GitHub was sent nothing

  Scenario: A repository's unsound protect block on GitHub is reported, and nothing sent
    Given "o/site"'s pubrules.json on GitHub is "{"protect": {"checks": ["build"], "tags": 0, "release_app": 5925482}}"
    When I run pubrules "protect" "--yes" "o/site"
    Then it fails
    And it prints "its pubrules.json's protect block: "tags" must be true or false, not 0"
    And GitHub was sent nothing

  Scenario: protect refuses a named repository that is not OWNER/NAME
    When I run pubrules "protect" "--yes" "o/foo/../bar"
    Then it fails
    And stderr mentions "o/foo/../bar is not OWNER/NAME"

  @rule:protect.unreadable
  Rule: What a token cannot read is not taken for a difference

  Scenario: A read-only token can't see who may bypass a ruleset, and that's no difference
    Given pubrules' ruleset as a read-only token sees it, with no bypass_actors
    When I compare it with pubrules' ruleset
    Then it finds no difference

  Scenario: A bypass actor that can be read still counts
    Given pubrules' ruleset, with a bypass actor added
    When I compare it with pubrules' ruleset
    Then it reports the bypass actors

  @rule:protect.before-its-file
  Rule: A repository without a pubrules.json yet gets the settings that need none

  Scenario: A new repository gets its dependency graph and secret scanning before its first merge
    Given GitHub has no ruleset in "o/bar"
    And "o/bar" has secret scanning "disabled" and push protection "disabled"
    And "o/bar" has its dependency graph off
    When I run pubrules "protect" "--yes" "o/bar"
    Then it succeeds
    And it prints "o/bar: no pubrules.json on its default branch"
    And it prints "its rulesets and environments wait for one"
    And it prints "o/bar: turned on secret scanning, push protection"
    And it prints "o/bar: turned on the dependency graph and Dependabot alerts"
    And GitHub was sent no ruleset for "o/bar"

  Scenario: protect --check fails on a new repository's settings, and changes nothing
    Given GitHub has no ruleset in "o/bar"
    And "o/bar" has secret scanning "disabled" and push protection "disabled"
    And "o/bar" has its dependency graph off
    When I run pubrules "protect" "--check" "o/bar"
    Then the exit code is 1
    And it prints "its rulesets and environments wait for one"
    And it prints "dependency graph and Dependabot alerts off; pubrules wants them on"
    And GitHub was sent nothing

  Scenario: A repository that lost its pubrules.json is left alone, and fails
    Given GitHub has pubrules' ruleset in "o/bar" requiring "ci / passed"
    When I run pubrules "protect" "--yes" "o/bar"
    Then it fails
    And it prints "and yet it has a ruleset: put the file back"
    And GitHub was sent nothing

  Scenario: A pubrules.json GitHub refuses to give is not taken for a missing one
    Given GitHub refuses to give "o/bar"'s pubrules.json
    When I run pubrules "protect" "--yes" "o/bar"
    Then it fails
    And it prints "o/bar: GitHub refused to give its pubrules.json"
    And GitHub was sent nothing

  @rule:protect.security-settings
  Rule: A public repository has secret scanning on, and every repository its dependency graph, unless its block opts out

  Scenario: A public repository gets secret scanning and push protection turned on
    Given "o/site"'s pubrules.json on GitHub requires "ci / passed"
    And GitHub has no ruleset in "o/site"
    And "o/site" has secret scanning "disabled" and push protection "disabled"
    When I run pubrules "protect" "--yes" "o/site"
    Then it succeeds
    And it prints "o/site: turned on secret scanning, push protection"
    And GitHub was asked to turn on "secret_scanning, secret_scanning_push_protection" in "o/site"

  Scenario: Only what's off is turned on
    Given "o/site"'s pubrules.json on GitHub requires "ci / passed"
    And GitHub has no ruleset in "o/site"
    And "o/site" has secret scanning "enabled" and push protection "disabled"
    When I run pubrules "protect" "--yes" "o/site"
    Then it succeeds
    And GitHub was asked to turn on "secret_scanning_push_protection" in "o/site"

  Scenario: protect --check reports them off, and changes nothing
    Given "o/site"'s pubrules.json on GitHub requires "ci / passed"
    And GitHub has pubrules' ruleset in "o/site" requiring "ci / passed"
    And "o/site" has secret scanning "disabled" and push protection "disabled"
    When I run pubrules "protect" "--check" "--no-tags" "o/site"
    Then the exit code is 1
    And it prints "pubrules wants it on"
    And GitHub was asked to turn on nothing in "o/site"

  Scenario: Already on, nothing is asked
    Given "o/site"'s pubrules.json on GitHub requires "ci / passed"
    And GitHub has no ruleset in "o/site"
    And "o/site" has secret scanning "enabled" and push protection "enabled"
    When I run pubrules "protect" "--yes" "o/site"
    Then it prints "secret scanning and push protection on, up to date"
    And GitHub was asked to turn on nothing in "o/site"

  Scenario: A public repository gets its dependency graph turned on, which dependency review needs
    Given "o/site"'s pubrules.json on GitHub requires "ci / passed"
    And GitHub has no ruleset in "o/site"
    And "o/site" has its dependency graph off
    When I run pubrules "protect" "--yes" "o/site"
    Then it succeeds
    And it prints "o/site: turned on the dependency graph and Dependabot alerts"
    And GitHub was asked to turn on the dependency graph in "o/site"

  Scenario: protect --check reports the dependency graph off, and changes nothing
    Given "o/site"'s pubrules.json on GitHub requires "ci / passed"
    And GitHub has pubrules' ruleset in "o/site" requiring "ci / passed"
    And "o/site" has secret scanning "enabled" and push protection "enabled"
    And "o/site" has its dependency graph off
    When I run pubrules "protect" "--check" "--no-tags" "o/site"
    Then the exit code is 1
    And it prints "dependency graph and Dependabot alerts off; pubrules wants them on"
    And GitHub was not asked to turn on the dependency graph in "o/site"

  Scenario: A private repository gets its dependency graph turned on, and its secret scanning left alone
    Given "o/site"'s pubrules.json on GitHub requires "ci / passed"
    And GitHub has no ruleset in "o/site"
    And "o/site" is a private repository of an organization on the "team" plan
    When I run pubrules "protect" "--yes" "o/site"
    Then it prints "secret scanning left alone"
    And GitHub was asked to turn on nothing in "o/site"
    And it prints "o/site: turned on the dependency graph and Dependabot alerts"
    And GitHub was asked to turn on the dependency graph in "o/site"

  Scenario: A token that can't read them changes nothing, and fails nothing
    Given "o/site"'s pubrules.json on GitHub requires "ci / passed"
    And GitHub has pubrules' ruleset in "o/site" requiring "ci / passed"
    And the token can't read "o/site"'s security settings
    When I run pubrules "protect" "--check" "--no-tags" "o/site"
    Then it succeeds
    And it prints "secret scanning not readable"
    And GitHub was asked to turn on nothing in "o/site"

  Scenario: A block can opt out
    Given "o/site"'s pubrules.json on GitHub says secret_scanning is false, requiring "ci / passed"
    And GitHub has no ruleset in "o/site"
    And "o/site" has secret scanning "disabled" and push protection "disabled"
    When I run pubrules "protect" "--yes" "o/site"
    Then GitHub was asked to turn on nothing in "o/site"
