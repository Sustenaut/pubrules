Feature: A release cut on the approving run's runner
  Where the convergence engine cuts on runners, it hands the approving run the cut's tokens
  once, and the run cuts the release itself (`pubrules label-release cut`, release_cut.py),
  as the engine's cut Job did: the base corpus at the engine's commit, the repository's own
  pubrules, `pubrel prepare --no-pr` with each object signed by the engine, and a git bundle
  of the release commit alone, which `label-release bundle` hands the engine.

  @rule:release_cut.signed-by-approver
  Rule: A cut is of one package, signed with the approver's key, and stops at the first failure

  Scenario: The cut clones the corpus, prepares the release signed by the engine, and bundles its commit
    Given the run holds a hand-off from the engine for the approver "schryer"
    When the run cuts pubrel on this runner
    Then it ends with 0
    And the commands ran in this order:
      | command                                                         |
      | git clone the base corpus Sustenaut/publet-corpus beside the checkout |
      | git checkout the corpus commit                                  |
      | git config user.name schryer                                    |
      | git config user.email schryer@users.noreply.github.com          |
      | make -n venv                                                    |
      | make venv                                                       |
      | pubrel signer --package pubrel schryer                          |
      | pubrel ready --json                                             |
      | pubrel prepare --no-pr --package pubrel                         |
      | git for-each-ref                                                |
      | git rev-parse release/v0.9.7^                                   |
      | git bundle create the bundle of release/v0.9.7 less its parent  |
    And the corpus was cloned with the corpus token, as a header and not in the address
    And pubrel prepare signed through the engine with the release's token, for the approved plan and commit
    And the corpus signs as the approver's key, at the key reference the engine named
    And nothing printed holds a token

  Scenario: The cut clones the base corpus the engine names
    Given the run holds a hand-off from the engine for the approver "schryer", naming the corpus "example-org/base-corpus"
    When the run cuts pubrel on this runner
    Then it ends with 0
    And the commands ran in this order:
      | command                                                         |
      | git clone the base corpus example-org/base-corpus beside the checkout |
      | git checkout the corpus commit                                  |
      | git config user.name schryer                                    |
      | git config user.email schryer@users.noreply.github.com          |
      | make -n venv                                                    |
      | make venv                                                       |
      | pubrel signer --package pubrel schryer                          |
      | pubrel ready --json                                             |
      | pubrel prepare --no-pr --package pubrel                         |
      | git for-each-ref                                                |
      | git rev-parse release/v0.9.7^                                   |
      | git bundle create the bundle of release/v0.9.7 less its parent  |

  Scenario: A repository with no venv target, such as an npm package's, is cut without one
    Given the run holds a hand-off from the engine for the approver "schryer"
    And the repository's Makefile has no venv target
    When the run cuts pubrel on this runner
    Then it ends with 0
    And the commands ran in this order:
      | command                                                         |
      | git clone the base corpus Sustenaut/publet-corpus beside the checkout |
      | git checkout the corpus commit                                  |
      | git config user.name schryer                                    |
      | git config user.email schryer@users.noreply.github.com          |
      | make -n venv                                                    |
      | pubrel signer --package pubrel schryer                          |
      | pubrel ready --json                                             |
      | pubrel prepare --no-pr --package pubrel                         |
      | git for-each-ref                                                |
      | git rev-parse release/v0.9.7^                                   |
      | git bundle create the bundle of release/v0.9.7 less its parent  |

  Scenario: A cut of several packages is refused before anything runs, as pubrel prepare takes one
    Given the run holds a hand-off from the engine for the approver "schryer"
    When the run cuts pubrel and pubsign on this runner
    Then it ends with 1
    And the comment file says "The cut on this runner stopped: a cut on a runner prepares one package; release several with `pubrel prepare` by hand."
    And no command ran

  Scenario: pubrel signer naming no key for the approver stops the cut before anything is signed
    Given the run holds a hand-off from the engine for the approver "schryer"
    And pubrel signer names no key for pubrel
    When the run cuts pubrel on this runner
    Then it ends with 1
    And the comment file says "The cut on this runner stopped: release.json enrols no key of schryer for pubrel."
    And pubrel prepare did not run

  Scenario Outline: A failed step stops the cut, and nothing after it runs
    Given the run holds a hand-off from the engine for the approver "schryer"
    And <failing> fails
    When the run cuts pubrel on this runner
    Then it ends with 1
    And the comment file says "The cut on this runner stopped: <reason>."
    And the cut ran nothing after <failing>

    Examples:
      | failing                | reason                                  |
      | git clone              | cloning the base corpus failed (exit 1) |
      | pubrel signer          | pubrel signer failed (exit 1)           |
      | make venv              | make venv failed (exit 1)               |
      | pubrel prepare         | pubrel prepare failed (exit 1)          |
      | git bundle             | bundling the release commit failed (exit 1) |

  Scenario: pubrel prepare making no release branch stops the cut
    Given the run holds a hand-off from the engine for the approver "schryer"
    And pubrel prepare makes no release branch
    When the run cuts pubrel on this runner
    Then it ends with 1
    And the comment file says "The cut on this runner stopped: pubrel prepare made no release branch."

  Scenario Outline: The engine naming no key stops the cut before anything is signed
    Given the run holds a hand-off from the engine for the approver "schryer"
    And the engine answers the key with <answer>
    When the run cuts pubrel on this runner
    Then it ends with 1
    And the comment file says "The cut on this runner stopped: the engine named no key (<status>)."
    And pubrel prepare did not run

    Examples:
      | answer      | status |
      | 403         | 403    |
      | not JSON    | 200    |
      | no key_ref  | 200    |

  Scenario Outline: A hand-off without what the cut needs is not cut
    Given the run holds <hand-off>
    When the run cuts pubrel on this runner
    Then it ends with 1
    And the comment file says "The cut on this runner stopped: <reason>."
    And no command ran

    Examples:
      | hand-off                                   | reason                                                          |
      | no hand-off                                | this run holds no hand-off                                      |
      | a hand-off without the corpus token        | the hand-off lacks the approver, a token or the corpus commit   |
      | a hand-off without an approver             | the hand-off lacks the approver, a token or the corpus commit   |
