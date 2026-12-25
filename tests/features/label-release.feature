Feature: Label-triggered releases
  A pull request labelled release-<package> merges into main. pubrules' release workflow then
  finds the label, checks the release with `pubrel ready`, and comments the plan on the pull
  request. Once a member of package-release-squad approves the environment release-<package>,
  it asks the convergence engine to cut the release and comments how it ended. The generated
  ci.yml calls the workflow by pubrules' tag, the only pin the engine takes.

  # --- sync: the caller ---------------------------------------------------------------

  @rule:ci.label-release
  Rule: Only release.label brings the label-release job, pinned by its tag

  Scenario: release.label adds the label-release job, pinned by tag, after ci and release on main
    Given a repository initialised as "utility"
    And pubrules.json's ci block releases with {"label": true}
    When I run pubrules "sync"
    Then it succeeds
    And the file ".github/workflows/ci.yml" includes "  label-release:"
    And the file ".github/workflows/ci.yml" includes "needs: [ci, release]"
    And the file ".github/workflows/ci.yml" includes "github.event_name == 'push' && github.ref == 'refs/heads/main'"
    And ci.yml calls pubrules' release workflow at this pubrules' tag, not a commit
    And the file ".github/workflows/ci.yml" includes "id-token: write"
    When I run pubrules "sync" "--check"
    Then it succeeds

  Scenario: Without release.label there is no label-release job
    Given a repository initialised as "utility"
    When I run pubrules "sync"
    Then it succeeds
    And the file ".github/workflows/ci.yml" does not include "label-release"

  Scenario: release.label must be true or false
    Given a repository initialised as "utility"
    And pubrules.json's ci block releases with {"label": "yes"}
    When I run pubrules "sync" "--check"
    Then it fails
    And stderr mentions "release.label must be true or false"

  Scenario Outline: A bump or the nightly moves the label-release and release-wave callers to the new release's tag, never its commit
    When a workflow pinning pubrules' <workflow> at <pin> and job-osv at a commit is repinned as a bump does
    Then <workflow> moves to the new release's tag, and job-osv to the release's commit

    Examples:
      | workflow         | pin      |
      | release.yml      | a tag    |
      | release.yml      | a commit |
      | release-wave.yml | a tag    |
      | release-wave.yml | a commit |

  # --- label: the merged pull request's release label -----------------------------------

  @rule:label_release.one-package
  Rule: A release label releases the one package it names, from the pull request that merged it

  Scenario: A pull request without a release label releases nothing, and says nothing
    When the label stage reads a merged pull request 7 labelled "bug"
    Then the result is:
      """
      {"code": 0, "outputs": {"pr": "7", "package": ""}, "comment": ""}
      """

  Scenario: One release label naming a package of release.json is the package to release
    When the label stage reads a merged pull request 7 labelled "release-pubrel, bug"
    Then the result is:
      """
      {"code": 0, "outputs": {"pr": "7", "package": "pubrel"}, "comment": ""}
      """

  Scenario: The pull request whose merge commit it is, when GitHub lists several
    When the label stage reads merged pull requests 6 labelled "release-other" and 7 labelled "release-pubrel", merged as the commit
    Then the result is:
      """
      {"code": 0, "outputs": {"pr": "7", "package": "pubrel"}, "comment": ""}
      """

  Scenario: Two release labels are refused, with a comment
    When the label stage reads a merged pull request 7 labelled "release-pubrel, release-pubsign"
    Then the result is:
      """
      {"code": 1, "outputs": {"pr": "7", "package": ""},
       "comment": "### Release: not released\n\nThis pull request has 2 release labels (`release-pubrel`, `release-pubsign`). A merge releases one package: keep one label and release the others from pull requests of their own.\n"}
      """

  Scenario: A label naming no package of release.json is refused, with a comment
    When the label stage reads a merged pull request 7 labelled "release-pubsign"
    Then the result is:
      """
      {"code": 1, "outputs": {"pr": "7", "package": ""},
       "comment": "### Release: not released\n\n`release-pubsign` names no package of release.json (it lists `pubrel`).\n"}
      """

  Scenario: A commit no pull request merged releases nothing
    When the label stage reads no pull requests
    Then the result is:
      """
      {"code": 0, "outputs": {"pr": "", "package": ""}, "comment": ""}
      """

  # --- plan: what pubrel ready said ------------------------------------------------------

  @rule:label_release.ready
  Rule: A release is asked for only with a ready report and the digest of its plan

  Scenario: A ready release gives its plan's SHA-256, and the comment names who approves it
    When the plan stage reads a ready report for pubrel 0.9.6 -> 0.9.7
    Then the plan stage succeeds with the plan's SHA-256
    And the comment includes "### Release of pubrel 0.9.6 → 0.9.7: waiting for approval"
    And the comment includes "- fixed: a fix"
    And the comment includes "A member of @Sustenaut/package-release-squad approves the environment `release-pubrel`"
    And the comment includes ", from pubrel 0.9.6"
    And the comment includes "is still prepared on a laptop"

  Scenario: A release not ready is refused, each reason in the comment, with no email
    When the plan stage reads a report not ready because "quality audit current" failed, saying "ask someone@example.com"
    Then the plan stage fails with no plan
    And the comment includes "- not ready: quality audit current"
    And the comment includes "ask [someone]"
    And the comment does not include "@example.com"

  Scenario: A ready report without the labelled package has nothing of it to release
    When the plan stage reads a ready report for pubsign 0.1.1 -> 0.1.2
    Then the plan stage fails with no plan
    And the comment includes "nothing of pubrel to release"

  Scenario: A ready report with no plan SHA-256 is not ready
    When the plan stage reads a ready report with no plan SHA-256
    Then the plan stage fails with no plan
    And the comment includes "`pubrel ready` printed no plan SHA-256"

  Scenario: No report at all is not ready
    When the plan stage reads no report
    Then the plan stage fails with no plan
    And the comment includes "`pubrel ready` printed no report"

  # --- ask: the engine cuts the approved release -----------------------------------------

  @rule:label_release.engine-decides
  Rule: The run ends as the engine's release does, and says why when it fails

  Scenario: A release the engine cuts and merges is released, approver and pull request named
    Given the engine answers the release with "cutting", then "merging", then "released"
    When the run asks the engine to cut pubrel
    Then the run ends with 0
    And the engine was asked to cut "pubrel" with the plan's SHA-256, with the run's token
    And the run printed "the engine is cutting the release", "the release pull request is open, waiting for its checks to merge it", "released"
    And the comment includes "### Release of pubrel: released, approved by @schryer in https://github.com/Sustenaut/pubrel/pull/160."

  Scenario: An engine that cuts nothing yet ends verified, and the run succeeds saying so
    Given the engine answers the release with "verified"
    When the run asks the engine to cut pubrel
    Then the run ends with 0
    And the comment includes "verified, approved by @schryer, not cut"

  Scenario Outline: A release refused or failed fails the run with the engine's reason
    Given the engine answers the release with "<state>" saying "<reason>"
    When the run asks the engine to cut pubrel
    Then the run ends with 1
    And the comment includes "### Release of pubrel: <state>"
    And the comment includes "The engine's reason: <said>."

    Examples:
      | state   | reason                                  | said                                   |
      | refused | not-squad                               | not-squad                              |
      | failed  | checks failed: tests; mail a@b.example  | checks failed: tests; mail [someone]   |

  Scenario: The engine refusing the run fails it, and says why
    Given the engine refuses the release with 403 "not-this-environment"
    When the run asks the engine to cut pubrel
    Then the run ends with 1
    And the comment includes "The engine refused the release (403, not-this-environment)."

  Scenario: An engine that does not answer at first is asked again
    Given the engine answers the release with no answer, then "released"
    When the run asks the engine to cut pubrel
    Then the run ends with 0
    And the comment includes "released"

  Scenario: A 503 and an answer that is no release are asked again
    Given the engine answers the release with 503, then garbage, then "released"
    When the run asks the engine to cut pubrel
    Then the run ends with 0
    And the comment includes "released"

  Scenario: An engine that never answers fails the run, saying so
    Given the engine answers the release with no answer every time
    When the run asks the engine to cut pubrel, waiting 1 minute
    Then the run ends with 1
    And the comment includes "The engine did not answer."

  Scenario: The engine refusing the poll ends the run, saying so
    Given the engine answers the release with "cutting", then 403
    When the run asks the engine to cut pubrel
    Then the run ends with 1
    And the comment includes "The engine stopped answering this run: the engine refused the release (403, not-your-release)."

  Scenario: Out of time while the release is still merging, the run ends green: the engine goes on
    Given the engine answers the release with "merging" every time
    When the run asks the engine to cut pubrel, waiting 1 minute
    Then the run ends with 0
    And the comment includes "still the release pull request is open"
    And the comment includes "the engine goes on with release"

  # --- a cut on the run's own runner ----------------------------------------------------

  @rule:label_release.hand-off
  Rule: A cut the engine hands the run is masked, used by that job alone and answered for

  Scenario: An engine that cuts on runners hands the run its cut: written for the job alone, masked, and the step ends
    Given the engine answers the release with "cutting" handing the cut
    When the workflow runs pubrules "label-release" "ask" for pubrel, with a hand-off file
    Then the command ends with 0
    And the step outputs are "release=20261218T130000Z-ab12, cut=true"
    And the hand-off file holds the cut and the approver "schryer", readable by its owner alone
    And the tokens were masked, and printed nowhere else
    And there is no comment file

  Scenario: A run that takes no hand-off follows the release past a cut it is handed
    Given the engine answers the release with "cutting" handing the cut, then "released"
    When the run asks the engine to cut pubrel
    Then the run ends with 0
    And the comment includes "released"

  Scenario: The bundle step hands the engine the plan and the cut, with the release's own token
    Given the run holds its cut, pubrel ready's plan and a bundle
    And the engine takes the cut, opening pull request 160
    When the workflow runs pubrules "label-release" "bundle" for pubrel
    Then the command ends with 0
    And the engine was handed the plan and the bundle at "/releases/20261218T130000Z-ab12/bundle", with the release's token
    And it printed "label-release: the engine took the cut: pull request 160"

  Scenario Outline: A cut the engine refuses, or cannot be handed, fails the step, saying why
    Given the run holds its cut, pubrel ready's plan and a bundle
    And <trouble>
    When the workflow runs pubrules "label-release" "bundle" for pubrel
    Then the command ends with 1
    And the comment file and the summary both start "### Release of pubrel: not cut"
    And the comment file says "<said>"

    Examples:
      | trouble                                                      | said                                                   |
      | the engine refuses the cut with 403 "not-the-approved-plan"  | The engine refused the cut (403, not-the-approved-plan). |
      | the engine refuses the cut with 409 and no reason            | The engine refused the cut (409).                      |
      | the engine does not answer the cut                           | The engine did not answer (ConnectionRefusedError).    |
      | the run has no bundle                                        | This run had no cut, plan or bundle to hand the engine. |

  Scenario Outline: A cut the engine takes with an answer it does not explain still succeeds
    Given the run holds its cut, pubrel ready's plan and a bundle
    And the engine takes the cut, answering <answer>
    When the workflow runs pubrules "label-release" "bundle" for pubrel
    Then the command ends with 0
    And it printed "label-release: the engine took the cut"

    Examples:
      | answer      |
      | nothing     |
      | not JSON    |
      | a list      |

  # --- the command, as the workflow's steps run it ---------------------------------------

  @rule:label_release.steps
  Rule: Each step hands the next only its outputs, in files it may write

  Scenario: The label step writes its outputs and the comment file, and the summary
    Given GitHub lists a merged pull request 7 labelled "release-pubrel, release-pubsign" in a file
    When the workflow runs pubrules "label-release" "label" with that file
    Then the command ends with 1
    And the step outputs are "pr=7, package="
    And the comment file and the summary both start "### Release: not released"

  Scenario: The label step without release.json stops, saying so
    Given GitHub lists a merged pull request 7 labelled "release-pubrel" in a file
    And there is no release.json
    When the workflow runs pubrules "label-release" "label" with that file
    Then the command ends with 1
    And it printed "label-release: no release.json to read the packages from"

  Scenario: The plan step writes the plan's SHA-256 as its output
    Given pubrel ready's report for pubrel 0.9.6 -> 0.9.7 in a file
    When the workflow runs pubrules "label-release" "plan" with that file
    Then the command ends with 0
    And the step outputs are "plan_sha256=abababababababababababababababababababababababababababababababab"

  Scenario: The ask step writes the release's id as its output, and the comment file
    Given the engine answers the release with "released"
    When the workflow runs pubrules "label-release" "ask" for pubrel
    Then the command ends with 0
    And the step outputs are "release=20261218T130000Z-ab12"
    And the comment file and the summary both start "### Release of pubrel: released"

  Scenario: A file outside the working and temporary directories is refused
    When the workflow runs pubrules "label-release" "label" with the file "/etc/hostname"
    Then it stops, naming "the --pulls file"
