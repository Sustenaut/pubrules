Feature: The ready jobs add what pubdep says of a repository's code to its report
  The ready jobs of release-wave.yml and release-tier.yml run src/pubrules/wave_facts.py as it
  is, after `pubrel ready`. It names the tag the planned packages were last released at, runs
  `pubdep facts` against it, and writes the report back with `since` and `facts`, or with
  `facts_error` saying why there are none. `pubfleet waves` orders the wave by those facts, and
  a repository by its pins where there are none.

  Background:
    Given a repository whose release.json names "base"

  @rule:wave_facts.since
  Rule: The facts compare with the oldest last tag of the planned packages, or with a missing one

    Scenario: One package compares with the tag it was last released at
      Given it was released as "v0.1.0"
      And its report plans "base" from 0.1.0 to 0.2.0 at the tag "v0.2.0"
      When the facts are added to its report
      Then it ends with 0
      And the report's since is "v0.1.0"
      And pubdep was asked for the facts since "v0.1.0"
      And the report holds the facts pubdep printed

    Scenario: Run as the ready job runs it, it reads stdin, writes stdout and runs the pubdep beside its Python
      Given it was released as "v0.1.0"
      And its report plans "base" from 0.1.0 to 0.2.0 at the tag "v0.2.0"
      When the ready job adds the facts to its report
      Then it ends with 0
      And the report holds the facts pubdep printed

    Scenario: Packages released apart compare with the oldest of their tags
      Given it was released as "core-v0.1.0"
      And it was released as "cli-v0.4.0"
      And its report plans "core" from 0.1.0 to 0.2.0 at the tag "core-v0.2.0"
      And its report plans "cli" from 0.4.0 to 0.5.0 at the tag "cli-v0.5.0"
      When the facts are added to its report
      Then the report's since is "core-v0.1.0"

    Scenario: A first release compares with a tag that isn't there, so pubdep finds no base
      Given its report plans "base" from 0.1.0 to 0.2.0 at the tag "v0.2.0"
      When the facts are added to its report
      Then the report's since is "v0.1.0"
      And pubdep was asked for the facts since "v0.1.0"

    Scenario Outline: A report that plans nothing or names no tag gets no facts
      Given its report plans <what>
      When the facts are added to its report
      Then it ends with 0
      And the report has no facts, since "<why>"
      And pubdep was not asked

      Examples:
        | what                                      | why                                                           |
        | nothing                                   | `pubrel ready` plans no package                               |
        | "base" from 0.1.0 to 0.2.0 with no tag    | `pubrel ready` names no tag and versions for a package it plans |

  @rule:wave_facts.never-costs-the-report
  Rule: Whatever pubdep does, the report is written, without facts and with why

    Scenario Outline: pubdep failing leaves the report without facts
      Given it was released as "v0.1.0"
      And its report plans "base" from 0.1.0 to 0.2.0 at the tag "v0.2.0"
      And pubdep <does>
      When the facts are added to its report
      Then it ends with 0
      And the report has no facts, since "<why>"
      And the report still holds what `pubrel ready` said

      Examples:
        | does                              | why                                                              |
        | fails saying "no package 'base'"  | `pubdep facts v0.1.0` failed: no package 'base'                  |
        | prints "not json"                 | `pubdep facts v0.1.0` printed no JSON                            |
        | prints facts of format 2          | `pubdep facts v0.1.0` printed facts of another format than 1     |
        | takes too long                    | `pubdep facts v0.1.0` took more than 1 s                         |
        | is not there                      | `pubdep facts` can't be run: No such file or directory           |

    Scenario Outline: A report that can't be read fails, and nothing is written
      Given its report is "<text>"
      When the ready job adds the facts to its report
      Then it ends with 1
      And it says "<said>"
      And nothing was written

      Examples:
        | text     | said                             |
        | not json | the report can't be read         |
        | [1, 2]   | the report is no JSON object     |
