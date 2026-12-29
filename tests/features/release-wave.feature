Feature: The stages of the release-wave workflow
  pubrules' release-wave workflow, called from release-controlplane, releases the night's
  packages in waves, one approval per wave. Its plan job posts the wave `pubfleet waves
  --next` found; its approve job, approved in the environment release-wave, posts the wave's
  SHA-256 and gets the releases to cut; each cut leg takes its release's cut once; the done
  job waits for each release's tag and registry and posts what it found.

  # --- wave-plan ---------------------------------------------------------------------------

  @rule:release_wave.approved
  Rule: A wave is posted with its plan, and only what the engine approves is cut

  Scenario: The plan job posts the wave and shows what is to be approved
    Given the wave of pubrel 0.10.3 and pubfleet 0.14.0 in a file
    And the engine answers the wave "w-1" with its SHA-256
    When the workflow runs "wave-plan"
    Then the stage ends with 0
    And the engine was posted the wave's two packages at "/waves"
    And the step outputs "wave" as "w-1" and "sha256" as the wave's SHA-256
    And the summary includes "| pubrel | 0.10.3 | Sustenaut/pubrel |"
    And the summary includes "approves the environment `release-wave`"

  Scenario: An empty wave is posted nowhere
    Given an empty wave in a file
    When the workflow runs "wave-plan"
    Then the stage ends with 0
    And the engine was asked nothing
    And the summary includes "No repository is due"

  Scenario: A file that holds no wave fails
    Given a file that holds no wave
    When the workflow runs "wave-plan"
    Then the stage ends with 1
    And the summary includes "`pubfleet waves --next` wrote no wave"

  Scenario: The engine refusing the wave fails the plan
    Given the wave of pubrel 0.10.3 and pubfleet 0.14.0 in a file
    And the engine refuses with 403 "not-the-controlplane"
    When the workflow runs "wave-plan"
    Then the stage ends with 1
    And the summary includes "The engine refused the release (403, not-the-controlplane)"

  Scenario: An answer that is no wave fails the plan
    Given the wave of pubrel 0.10.3 and pubfleet 0.14.0 in a file
    And the engine answers a wave with no id
    When the workflow runs "wave-plan"
    Then the stage ends with 1
    And the summary includes "The engine did not answer with a wave"

  # --- wave-approve ------------------------------------------------------------------------

  Scenario: The approve job's wave gives one cut leg per release, and says why the rest are not
    Given the engine approves the wave, releasing pubrel and dropping pubfleet as "moved"
    When the workflow runs "wave-approve" for the wave "w-1"
    Then the stage ends with 0
    And the engine was posted the wave's SHA-256 at "/waves/w-1/approve"
    And the step outputs the legs of pubrel alone, and "cuts" as "true"
    And the summary includes "approved by @schryer"
    And the summary includes "- pubfleet: dropped (moved)"

  Scenario: A wave that releases nothing has no legs
    Given the engine approves the wave, dropping both as "not-enrolled"
    When the workflow runs "wave-approve" for the wave "w-1"
    Then the stage ends with 0
    And the step outputs "cuts" as "false"

  Scenario Outline: The approval is refused, unanswered, or for no wave
    Given <engine>
    When the workflow runs "wave-approve" for the wave "<wave>"
    Then the stage ends with 1
    And the summary includes "<says>"

    Examples:
      | engine                                              | wave | says                                                |
      | the engine refuses with 403 "not-the-planned-wave"  | w-1  | The engine refused the release (403, not-the-planned-wave) |
      | the engine does not answer                          | w-1  | The engine did not answer                           |
      | the engine does not answer                          | w/1  | This run planned no wave                            |

  # --- wave-take ---------------------------------------------------------------------------

  @rule:release_wave.cut-leg
  Rule: Each leg takes one release's cut, and fails without it

  Scenario: A cut leg takes its release's cut and the commit to check out
    Given the engine hands the cut of release "r-1" for "Sustenaut/pubrel" at the approved commit
    When the workflow runs "wave-take" for the release "r-1"
    Then the stage ends with 0
    And the step outputs "repository" as "Sustenaut/pubrel" and "approved_sha" as the approved commit
    And the hand-off file holds the cut, readable by this user alone
    And the release token is masked in the log

  Scenario Outline: A leg with no cut to take fails
    Given <engine>
    When the workflow runs "wave-take" for the release "<release>"
    Then the stage ends with 1
    And the summary includes "<says>"
    And there is no hand-off file

    Examples:
      | engine                                                         | release | says                                     |
      | the engine answers release "r-1" as "cutting", with no cut     | r-1     | handed this leg no cut (the release is cutting |
      | the engine hands a cut of release "r-1" naming no repository   | r-1     | The hand-off names no repository and commit |
      | the engine refuses with 403 "not-a-leg"                        | r-1     | The engine refused the release (403, not-a-leg) |
      | the engine does not answer                                     | r 1     | This leg names no release                |

  # --- wave-done ---------------------------------------------------------------------------

  @rule:release_wave.published
  Rule: A release is done when every place its configuration at the tag publishes it to has it, or it is posted as not found

  Scenario Outline: A release is looked for where its configuration publishes it, and nowhere else
    Given the engine's wave "w-1" released <package> <version> alone
    And <package>'s configuration at v<version> is <config>
    And <package> v<version> is out on <out>
    When the workflow runs "wave-done" for the wave "w-1", waiting 10 minutes
    Then the stage ends with 0
    And the summary includes "Sustenaut/<package> v<version>: <says>"

    Examples:
      | package       | version | config                                 | out                          | says                           |
      | theme         | 0.1.1   | npm                                    | tag                          | on tag                         |
      | pubtest       | 0.8.10  | Python, published to PyPI as pubtestrules | tag, github-release, pypi | on tag, github-release, pypi   |
      | pubtest       | 0.8.10  | Python, published to PyPI as pubtestrules | tag, github-release      | not confirmed in time          |
      | observability | 0.11.0  | Python, on the GitHub release only     | tag, github-release          | on tag, github-release         |
      | observability | 0.11.0  | Python, on the GitHub release only     | tag                          | not confirmed in time          |
      | pubrel        | 0.10.3  | Rust, published to crates.io           | tag, github-release, crates  | on tag, github-release, crates |
      | pubrel        | 0.10.3  | Rust, with no crates block             | tag                          | on tag                         |
      | pubrel        | 0.10.3  | Rust, with the .crate on the GitHub release only | tag, github-release | on tag, github-release         |
      | pg-backup     | 0.4.3   | Python, with no block but a managed wheel.yml | tag, github-release   | on tag, github-release         |
      | pubtest       | 0.8.10  | Python, with no block but a wheel.yml that uploads to PyPI | tag, github-release, pypi | on tag, github-release, pypi |
      | pubtest       | 0.8.10  | Python, with no wheel block and no wheel.yml | tag                    | on tag                         |
      | pubtest       | 0.8.10  | Python, with its wheel switched off    | tag                          | on tag                         |
      | pubtest       | 0.8.10  | unreadable                             | tag                          | on tag                         |
      | pubtest       | 0.8.10  | Python, with an unreadable manifest    | tag                          | on tag                         |

  Scenario: The done job posts where each release was found
    Given the engine's wave "w-1" released pubrel 0.10.3 and pubfleet 0.14.0
    And pubrel's configuration at v0.10.3 is Rust, published to crates.io
    And pubrel v0.10.3 is out on tag, github-release, crates
    And pubfleet's configuration at v0.14.0 is Python, published to PyPI as pubfleet
    And pubfleet v0.14.0 is out on tag, github-release, pypi
    When the workflow runs "wave-done" for the wave "w-1", waiting 30 minutes
    Then the stage ends with 0
    And the engine was posted at "/waves/w-1/done" that pubrel is found on "tag, github-release, crates" and pubfleet on "tag, github-release, pypi"
    And the stage waited about 0 minutes

  Scenario: A release not out by the deadline is posted as not found
    Given the engine's wave "w-1" released pubrel 0.10.3 and pubfleet 0.14.0
    And pubrel's configuration at v0.10.3 is Rust, published to crates.io
    And pubrel v0.10.3 is out on tag, github-release, crates
    And pubfleet's configuration at v0.14.0 is Python, published to PyPI as pubfleet
    And pubfleet v0.14.0 is out on tag, github-release
    When the workflow runs "wave-done" for the wave "w-1", waiting 10 minutes
    Then the stage ends with 0
    And the engine was posted at "/waves/w-1/done" that pubfleet is not found on "tag, github-release, pypi"
    And the summary includes "Sustenaut/pubfleet v0.14.0: not confirmed in time"
    And the stage waited about 10 minutes

  Scenario: A release whose tag is late is looked for again until it is out
    Given the engine's wave "w-1" released pubrel 0.10.3 alone
    And pubrel's configuration at v0.10.3 is Rust, with no crates block
    And pubrel v0.10.3 is out on tag from the second look
    When the workflow runs "wave-done" for the wave "w-1", waiting 30 minutes
    Then the stage ends with 0
    And the engine was posted at "/waves/w-1/done" that pubrel is found on "tag"

  Scenario: A release that failed is waited for no longer
    Given the engine's wave "w-1" released pubrel 0.10.3 alone
    And the engine says from the second look that pubrel's release failed
    When the workflow runs "wave-done" for the wave "w-1", waiting 30 minutes
    Then the stage ends with 0
    And the summary includes "Sustenaut/pubrel v0.10.3: failed"
    And the stage waited less than a minute

  Scenario: While the engine doesn't answer, the releases are waited for all the same
    Given the engine's wave "w-1" released pubrel 0.10.3 alone
    And pubrel's configuration at v0.10.3 is Rust, with no crates block
    And pubrel v0.10.3 is out on tag from the second look
    And the engine answers the wave's second question with 503
    When the workflow runs "wave-done" for the wave "w-1", waiting 30 minutes
    Then the stage ends with 0
    And the engine was posted at "/waves/w-1/done" that pubrel is found on "tag"

  Scenario: A wave that released nothing ends with nothing
    Given the engine's wave "w-1" released nothing
    When the workflow runs "wave-done" for the wave "w-1", waiting 30 minutes
    Then the stage ends with 0
    And the summary includes "nothing was released"

  Scenario Outline: The done job's wave is refused, or names none
    Given <engine>
    When the workflow runs "wave-done" for the wave "<wave>", waiting 30 minutes
    Then the stage ends with 1
    And the summary includes "<says>"

    Examples:
      | engine                                                  | wave | says                     |
      | the engine refuses with 403 "not-your-wave"             | w-1  | not ended                |
      | the engine refuses the done post with 409 "not-approved" | w-1  | The engine refused the release (409, not-approved) |
      | the engine does not answer                              | w/1  | no wave to end           |

  Scenario Outline: The plan job asks pubfleet for every package that is due, or for one
    When the plan job's step "the next wave" runs for the package "<package>"
    Then the step ends with 0
    And pubfleet was asked for a wave <of>

    Examples:
      | package | of                      |
      |         | of all that is due      |
      | pubdep  | with "--only" "pubdep"  |
      | a; ls b | with "--only" "a; ls b" |

  Scenario: One package that can't be released fails the plan job, which says why
    Given pubfleet says "pubfleet waves: no wave: pubrel waits for example-org/pubdep" and ends with 1
    When the plan job's step "the next wave" runs for the package "pubrel"
    Then the step ends with 1
    And the step prints "::error::no wave: pubrel waits for example-org/pubdep"
