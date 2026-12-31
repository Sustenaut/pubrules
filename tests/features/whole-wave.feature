Feature: The stages of the whole-wave workflow and its tiers
  Everything that is due is released tier after tier on one approval. The run shows the list it was
  started for, posts the approval of it once, and then each tier asks the engine what is left, posts
  what `pubfleet waves --next --wave` found, and cuts what the engine releases.

  Background:
    Given the engine's whole wave "w-1" lists pubrel, a breaking change, and pubfleet, a fix

  @rule:whole_wave.listed
  Rule: What is shown for approval is the list the run was started for, or the job fails

  Scenario: The list is shown with each package's tier, version and changes
    When the run shows the list
    Then the stage ends with 0
    And the summary includes "| 1 | pubrel | 0.10.2 | breaking | Sustenaut/pubrel | `5f3c5f3c5f3c` |"
    And the summary includes "| 2 | pubfleet | 0.13.0 | fix | Sustenaut/pubfleet | `5f3c5f3c5f3c` |"
    And the summary includes "approves the environment `release-wave` on this run, once"

  Scenario: The processes whose merges the wave takes are shown too, with what each may touch
    Given the wave takes version updates too
    When the run shows the list
    Then the stage ends with 0
    And the summary includes "That covers this list and what is said below and nothing else"
    And the summary includes "The approval covers version updates between the tiers too: a process that moves pins, once the checks pass."
    And the summary includes "`o/r/.github/workflows/w.yml` does it with `o/s/.github/workflows/w.yml`, sustenaut-nightly[bot] merges it"
    And the summary includes "- locks: `**/*.lock`"

  Scenario Outline: Processes the run wasn't started with, or that can't be read, are not shown for approval
    Given the wave takes version updates too, but <what>
    When the run shows the list
    Then the stage ends with 1
    And the summary includes "<says>"

    Examples:
      | what                          | says                                                      |
      | they may touch one file more  | The engine's list is not the one this run was started for |
      | nobody says which App merges  | The engine's answer names processes that can't be read    |
      | nobody says what it calls     | The engine's answer names processes that can't be read    |
      | it says more than is shown    | The engine's answer names processes that can't be read    |

  Scenario Outline: A list that isn't the run's, or can't be read, is not shown
    Given <engine>
    When the run shows the list
    Then the stage ends with 1
    And the summary includes "<says>"
    And the summary does not include "| pubrel |"

    Examples:
      | engine                                       | says                                                       |
      | the engine lists another commit of pubrel    | The engine's list is not the one this run was started for  |
      | the engine lists nothing                     | The engine's answer holds no list                          |
      | the engine refuses with 403 "not-the-controlplane" | The engine refused the release (403, not-the-controlplane) |
      | the engine does not answer                   | The engine did not answer                                  |

  Scenario: A run the engine doesn't know yet asks again until it does
    Given the engine refuses the first 2 questions with 403 "not-your-wave"
    When the run shows the list
    Then the stage ends with 0
    And the engine was asked 3 times

  @rule:whole_wave.approved-once
  Rule: One approval is posted for the whole list, and no tier begins without it

  Scenario: The approve job posts the list's SHA-256
    Given the engine takes the approval as "approved" by "schryer"
    When the run posts the approval
    Then the stage ends with 0
    And the engine was last asked "POST" "/whole-waves/w-1/approve" with the list's SHA-256
    And the summary includes "approved by @schryer"

  Scenario: A wave the engine doesn't approve fails the job, so no tier follows
    Given the engine takes the approval as "refused" because "not-in-the-squad"
    When the run posts the approval
    Then the stage ends with 1
    And the summary includes "Not-in-the-squad"

  Scenario: Only the approve job waits in an environment
    When I read the whole-wave workflow and its tier's
    Then the only job in an environment is "approve", in "release-wave"
    And each of the 8 tiers needs the approval and the tier before it
    And a tier follows unless the one before it was skipped or said there is no more

  Scenario: A failed job skips no job after it, in a tier or in a wave of one tier
    When I read the whole-wave workflow and its tier's
    Then every job of the tier's file goes on after a failed one, unless the run was cancelled
    And so does every job of "release-wave.yml" that needs another
    And a report that is made again takes the place of the older one

  Scenario Outline: A run started for no wave asks the engine nothing
    Given the run was started for the wave "../w"
    When <stage>
    Then the stage ends with 1
    And the engine was asked 0 times

    Examples:
      | stage                      |
      | the run shows the list     |
      | the run posts the approval |
      | a tier begins              |
      | the tier is posted         |

  Scenario: An approval the engine refuses fails the job
    Given the engine refuses with 403 "not-the-planned-wave"
    When the run posts the approval
    Then the stage ends with 1
    And the summary includes "(403, not-the-planned-wave)"

  @rule:whole_wave.tier
  Rule: Each tier holds what is left of the list and can go now

  Scenario: A tier begins with the packages that still wait
    Given pubrel is "released"
    When a tier begins
    Then the stage ends with 0
    And the step outputs "go" as "yes" and "tier" as "2"
    And the step outputs "repos" as '["Sustenaut/pubfleet"]'
    And the packages it outputs are pubrel "released" and pubfleet "waiting"

  Scenario: A tier waits while its packages move to the versions just released, and takes them as they are then
    Given pubrel is "released"
    And an update of pubfleet is under way for 3 questions, and moves it
    When a tier begins
    Then the stage ends with 0
    And the engine was asked 4 times
    And the packages it outputs have pubfleet at the commit the update made

  Scenario: An update that never ends stops the tier
    Given pubrel is "released"
    And an update of pubfleet is under way for 1000 questions, and moves it
    When a tier begins
    Then the stage ends with 1
    And the step outputs no "go"
    And the tier waited between 90 and 95 minutes
    And the summary includes "Its packages were still moving to the versions just released after 95 minutes, or the engine stopped answering"

  Scenario: With nothing left the wave is ended
    Given pubrel is "released"
    And pubfleet is "failed"
    When a tier begins
    Then the stage ends with 0
    And the step outputs "go" as "no"
    And the engine was last asked "POST" "/whole-waves/w-1/tiers" with an empty tier 2
    And the summary includes "- pubfleet: failed"

  Scenario: A wave that is over opens no other tier
    Given the wave is over because "it was stopped"
    When a tier begins
    Then the stage ends with 0
    And the step outputs "go" as "no"
    And the engine was asked 1 times
    And the summary includes "over (it was stopped)"

  Scenario: An engine that doesn't answer leaves it open whether there is more
    Given the engine does not answer
    When a tier begins
    Then the stage ends with 1
    And the step outputs no "go"

  Scenario: An answer without the tier's number begins none
    Given the engine doesn't say which tier is next
    When a tier begins
    Then the stage ends with 1
    And the summary includes "The engine's answer names no tier"

  Scenario: A long reason is posted cut short
    Given pubfleet found pubfleet to wait for 5000 letters of reasons
    When the tier is posted
    Then the stage ends with 0
    And the engine was posted a reason of 300 letters

  Scenario: The tier pubfleet found is opened, and its releases are cut
    Given pubfleet found pubrel 0.11.0 to release, while pubfleet waits
    And the engine opens it as "t-1", releasing pubrel
    When the tier is posted
    Then the stage ends with 0
    And the engine was last asked "POST" "/whole-waves/w-1/tiers" with what pubfleet found, as tier 1
    And the step outputs "wave" as "t-1" and "more" as "yes"
    And the step outputs the leg of pubrel, and "cuts" as "true"
    And the summary includes "- pubfleet: waits (needs pubrel)"

  Scenario: A tier that holds nothing is the last
    Given pubfleet found nothing to release
    And the engine opens nothing, and the wave is "done"
    When the tier is posted
    Then the stage ends with 0
    And the step outputs "more" as "no" and "cuts" as "false"

  Scenario Outline: A tier that can't be opened cuts nothing
    Given <what>
    When the tier is posted
    Then the stage ends with 1
    And the step outputs no "cuts"
    And the summary includes "<says>"

    Examples:
      | what                                              | says                                                |
      | pubfleet wrote no tier                            | `pubfleet waves --next --wave` wrote no tier        |
      | the engine refuses the tier with 403 "not-the-approved-commit" | (403, not-the-approved-commit)         |
      | the engine opens a tier with no id                | The engine did not answer with a tier               |

  Scenario Outline: The plan job posts nothing when pubfleet could not read what it needs
    Given a stand-in pubfleet that says "<said>" and ends with <code>
    When the tier's step "the next tier" runs
    Then the step ends with <code>
    And pubfleet was given the list and the repositories in it
    And the step prints "<prints>"

    Examples:
      | said                              | code | prints                    |
      | pubfleet waves: pubrel: HTTP 502  | 1    | ::error::pubrel: HTTP 502 |
      | out of this wave: nothing         | 0    |                           |
