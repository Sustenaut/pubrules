Feature: The jobs a person can start for a repository
  A job is one of the repository's workflows, started by hand. The package that does the
  work declares it once, through the entry-point group sustenaut.jobs, and pubrules.json and
  the workflows decide which repository has it. `pubrules jobs` prints a checkout's, and
  pubrules.api.repository_jobs answers for one that is only read, with no checkout.

  Background:
    Given a repository whose jobs are pubrules' own and no other package's

  @rule:jobs.offered
  Rule: A job is offered only while a person can start its workflow with what the job asks

  Scenario Outline: A workflow pubrules writes can be run again
    Given its workflow "<workflow>" is the one pubrules writes
    When I call pubrules with "jobs"
    Then it succeeds
    And the jobs are "<job>"
    And "<job>" asks for "<asks>"

    Examples:
      | workflow        | job             | asks                 |
      | wheel.yml       | publish-wheel   | version of releases  |
      | crates.yml      | publish-crates  | version of releases  |
      | make-public.yml | publish-records |                      |

  Scenario Outline: A wheel workflow that is not pubrules' or can't be started is no job
    Given its workflow "wheel.yml" is the one pubrules writes, but <changed>
    When I call pubrules with "jobs"
    Then it succeeds
    And there are no jobs

    Examples:
      | changed                                  |
      | the repository's own                     |
      | not started by hand                      |
      | without the input "version"              |
      | with another input that must be given    |
      | with its version a number                |
      | not YAML                                 |

  Scenario: The choices are the ones the workflow lists, and it starts where GitHub's form does
    Given its workflow "ingest.yml" takes a stage, and whether to build again
    And its jobs block's "ingest" asks for both, and calls the empty stage "Every stage"
    When I call pubrules with "jobs"
    Then it succeeds
    And "ingest" offers "Every stage, load, merge" for "stage", starting at ""
    And "ingest" offers "true, false" for "again", starting at "false"

  Scenario Outline: However a workflow says it starts by hand, it is read
    Given its workflow "ingest.yml" starts on '<on>'
    And its jobs block's "ingest" asks for nothing
    When I call pubrules with "jobs"
    Then it succeeds
    And the jobs are "ingest"

    Examples:
      | on                                   |
      | workflow_dispatch                    |
      | [push, workflow_dispatch]            |
      | {push: {}, workflow_dispatch: {}}    |
      | {workflow_dispatch: }                |

  @rule:jobs.hooks
  Rule: Each package's hook declares its jobs, and one that fails takes only its own away

  Scenario: Another package's jobs are offered beside pubrules'
    Given its workflow "wheel.yml" is the one pubrules writes
    And its workflow "deploy.yml" starts on 'workflow_dispatch'
    And the package "ships" declares "deploy-again" of "deploy.yml", for "app" and for "worker", naming main's commit
    When I call pubrules with "jobs"
    Then it succeeds
    And the jobs are "deploy-again of app, deploy-again of worker, publish-wheel"
    And "deploy-again of app" asks for "commit of main"

  Scenario Outline: A version that ran before is sent as text, and a yes as a boolean
    Given its workflow "deploy.yml" takes a commit as <commit>, and end_hold as <end>
    And the package "ships" declares "go-back" of "deploy.yml" to a commit that ran, and "go-on" with a yes for end_hold
    When I call pubrules with "jobs"
    Then it succeeds
    And the jobs are "<jobs>"

    Examples:
      | commit | end     | jobs           |
      | string | boolean | go-back, go-on |
      | string | string  | go-back        |
      | number | boolean | go-on          |

  Scenario Outline: A job says whether it may start beside a run of its workflow
    Given its workflow "deploy.yml" takes a commit as string, and end_hold as boolean
    And the package "ships" declares "<job>" of "deploy.yml", <saying>
    When I call pubrules with "jobs"
    Then it succeeds
    And "<job>" may start beside a run: <may>

    Examples:
      | job     | saying                              | may |
      | go-back | that may start beside a running one | yes |
      | go-back | saying nothing of a running one     | no  |

  Scenario: A hook that fails is said by its error's type alone
    Given its workflow "wheel.yml" is the one pubrules writes
    And the secret "canary-51c2"
    And the package "ships" fails with ValueError "canary-51c2"
    When I call pubrules with "jobs"
    Then the exit code is 1
    And the jobs are "publish-wheel"
    And stderr mentions "pubrules: the sustenaut.jobs hook ships failed (ValueError)"
    And no secret appears in what it produced

  Scenario Outline: A job in another shape is left out and said
    Given its workflow "wheel.yml" is the one pubrules writes
    And the package "ships" declares a job <in another shape>
    When I call pubrules with "jobs"
    Then the exit code is 1
    And the jobs are "publish-wheel"
    And stderr mentions "the sustenaut.jobs hook ships gave a job in another shape"

    Examples:
      | in another shape                 |
      | with no question                 |
      | whose question names "{secret}"  |
      | whose beside is a text           |

  Scenario: A job another package has already is left out and said
    Given its workflow "wheel.yml" is the one pubrules writes
    And the package "ships" declares pubrules' "publish-wheel" too
    When I call pubrules with "jobs"
    Then the exit code is 1
    And the jobs are "publish-wheel"
    And stderr mentions "the sustenaut.jobs hook ships gave publish-wheel, which another job has"

  @rule:jobs.block
  Rule: A repository's own jobs are data, and a block that is wrong is refused

  Scenario Outline: A jobs block that is wrong is refused
    Given its jobs block is '<block>'
    When I call pubrules with "jobs"
    Then the exit code is 78
    And stderr mentions "<says>"

    Examples:
      | block | says |
      | [] | the jobs block is an object of jobs by id |
      | {"Run_it": {"workflow": ".github/workflows/a.yml", "title": "a", "help": "b", "care": "reads"}} | an id is small letters, digits and single dashes |
      | {"publish-wheel": {"workflow": ".github/workflows/a.yml", "title": "a", "help": "b", "care": "reads"}} | pubrules declares a job of that id |
      | {"a": "b"} | the jobs block's a is an object |
      | {"a": {"workflow": ".github/workflows/a.yml", "title": "a", "help": "b", "care": "reads", "area": "c"}} | the jobs block's a has no area |
      | {"a": {"workflow": ".github/workflows/a.yml", "title": "a", "care": "reads"}} | the jobs block's a needs a help |
      | {"a": {"workflow": ".github/workflows/a.yml", "title": "a", "help": "b", "care": "danger"}} | the jobs block's a's care is reads or changes |
      | {"a": {"workflow": "../a.yml", "title": "a", "help": "b", "care": "reads"}} | the jobs block's a's workflow is a file in .github/workflows |
      | {"a": {"workflow": ".github/workflows/a.yml", "title": "a", "help": "b", "care": "reads", "words": "c"}} | the jobs block's a's words is a list of texts |
      | {"a": {"workflow": ".github/workflows/a.yml", "title": "a", "help": "b", "care": "reads", "inputs": []}} | the jobs block's a: its inputs is an object |
      | {"a": {"workflow": ".github/workflows/a.yml", "title": "a", "help": "b", "care": "reads", "inputs": {"n": "x"}}} | its input n is an object of help, label, values, words |
      | {"a": {"workflow": ".github/workflows/a.yml", "title": "a", "help": "b", "care": "reads", "inputs": {"n": {"values": "text"}}}} | its input n's values is one of releases, options, main |
      | {"a": {"workflow": ".github/workflows/a.yml", "title": "a", "help": "b", "care": "reads", "inputs": {"n": {"values": "ran", "label": "N"}}}} | its input n's values is one of releases, options, main |
      | {"a": {"workflow": ".github/workflows/a.yml", "title": "a", "help": "b", "care": "reads", "inputs": {"n": {"values": "options"}}}} | its input n has a label |
      | {"a": {"workflow": ".github/workflows/a.yml", "title": "a", "help": "b", "care": "reads", "inputs": {"n": {"values": "options", "label": "N", "words": 1}}}} | its input n's help is a text, and its words name options |

  Scenario: Read from elsewhere, a block that is wrong takes pubrules' own jobs away and is said
    Given its workflow "wheel.yml" is the one pubrules writes
    And its jobs block is '[]'
    When a service asks for its jobs from the texts alone
    Then there are no jobs
    And it is told "the sustenaut.jobs hook pubrules failed (ValueError)"

  Scenario: Sync refuses a job nobody could start
    Given its workflow "ingest.yml" starts on 'push'
    And its jobs block's "ingest" asks for nothing
    When I call pubrules with "sync --check"
    Then the exit code is 78
    And stderr mentions "the jobs block's ingest: .github/workflows/ingest.yml is not there, or a person can't start it with those inputs"
    Given its workflow "ingest.yml" starts on 'workflow_dispatch'
    When I call pubrules with "sync"
    Then it succeeds

  Scenario: Sync refuses a choice the workflow does not list
    Given its workflow "ingest.yml" takes a stage as free text
    And its jobs block's "ingest" asks for the stage
    When I call pubrules with "sync --check"
    Then the exit code is 78
    And stderr mentions "a person can't start it with those inputs"
