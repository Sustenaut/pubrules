Feature: The reusable workflows parse as GitHub reads them
  pubrules' own CI runs only python-ci.yml, so a malformed rust-ci.yml would
  first fail in someone else's repository. Every workflow it ships is parsed
  here instead. The entry workflows (python-ci.yml, node-ci.yml, rust-ci.yml,
  service-ci.yml, content-ci.yml) only dispatch: the jobs they call hold the
  steps.

  Scenario Outline: A reusable workflow declares well-formed inputs
    When I parse the workflow "<workflow>"
    Then it is called with workflow_call
    And every input has only a type, a default, a description or required
    And every job the workflow runs uses only its declared inputs

    Examples:
      | workflow                  |
      | rust-ci.yml               |
      | python-ci.yml             |
      | service-ci.yml            |
      | node-ci.yml               |
      | content-ci.yml            |
      | job-node-test.yml         |
      | job-node-browser.yml      |
      | job-node-audit.yml        |
      | job-python-functional.yml |
      | job-python-browser.yml    |
      | job-python-audit.yml      |
      | job-python-lint.yml       |
      | job-sonar.yml             |
      | job-rust-gates.yml        |
      | job-rust-test.yml         |
      | job-rust-functional.yml   |
      | job-rust-fuzz.yml         |
      | job-rust-cross.yml        |
      | job-rust-audit.yml        |
      | job-rust-toolchains.yml   |
      | job-service-checks.yml    |
      | job-service-terraform.yml |
      | job-doc-links.yml         |
      | job-service-tests.yml     |

  Scenario Outline: An entry workflow ends in the one check a ruleset requires
    When I parse the workflow "<workflow>"
    Then its "passed" job always runs and needs every other job
    And its passed job takes a job the plan does not run on the event as skipped, and fails on any other skip

    Examples:
      | workflow       |
      | rust-ci.yml    |
      | python-ci.yml  |
      | service-ci.yml |
      | node-ci.yml    |
      | content-ci.yml |

  Scenario Outline: An entry workflow runs each job only where its plan says, from its own commit
    When I parse the workflow "<workflow>"
    Then it takes the plan, required, and before, optional
    And every job but passed runs only where the plan names it for the event
    And every job but passed calls a job workflow of pubrules' by ./, so the entry's own commit
    And every job workflow it calls is given only inputs that job workflow declares
    And it is the entry python -m pubrules.ci writes from the job table

    Examples:
      | workflow       |
      | rust-ci.yml    |
      | python-ci.yml  |
      | service-ci.yml |
      | node-ci.yml    |
      | content-ci.yml |

  Scenario: rust-ci gives each job the make targets the plan names for it
    When I parse the workflow "rust-ci.yml"
    Then every job pubrules required plans for reads its targets from the plan

  Scenario: The sonar job's layout comes before sonar-args, so a repository's own properties win
    When I parse the workflow "job-sonar.yml"
    Then the scan's layout comes before sonar-args and pubrules.json's sonar args

  Scenario: The sonar job keeps the coverage reports out of the code it analyses
    When I parse the workflow "job-sonar.yml"
    Then the coverage reports are downloaded outside the checkout, and the scan finds them there

  Scenario Outline: An entry workflow passes SonarQube Cloud's token to its sonar job by name
    When I parse the workflow "<workflow>"
    Then it takes an optional SONAR_TOKEN secret
    And its "sonar" job is passed SONAR_TOKEN by name
    And on main its "sonar" job reads the coverage of the run tested names, when the plan scans

    Examples:
      | workflow       |
      | rust-ci.yml    |
      | python-ci.yml  |
      | node-ci.yml    |
      | service-ci.yml |

  Scenario: The sonar job sends its code to SonarQube Cloud when given a token, and its gate step decides on the result
    When I parse the workflow "job-sonar.yml"
    Then it takes an optional SONAR_TOKEN secret
    And its "sonar" job runs the pinned SonarQube scan only when the token is set
    And the scan names the project OWNER_REPO in the organization owner, lower-cased unless pubrules.json names it
    And without a token it warns, unless the pull request comes from a fork
    And the gate step fails the job on a failed quality gate

  Scenario Outline: A package's entry workflow gives SonarQube Cloud the tests' coverage
    When I parse the workflow "<workflow>"
    Then the "<job>" job hands its coverage report to the sonar scan as "<property>"

    Examples:
      | workflow      | job        | property                          |
      | python-ci.yml | functional | sonar.python.coverage.reportPaths |
      | rust-ci.yml   | functional | sonar.rust.lcov.reportPaths       |
      | rust-ci.yml   | functional | sonar.python.coverage.reportPaths |
      | node-ci.yml   | test       | sonar.javascript.lcov.reportPaths |
      | python-ci.yml | browser    | sonar.python.coverage.reportPaths |
      | node-ci.yml   | browser    | sonar.javascript.lcov.reportPaths |

  Scenario Outline: A package's entry workflow scans only once the browser tests' coverage is in
    When I parse the workflow "<workflow>"
    Then the sonar job waits for the browser job, and runs when it was skipped

    Examples:
      | workflow      |
      | python-ci.yml |
      | node-ci.yml   |

  Scenario: Rust's functional job measures coverage with the functional targets only when there is a scan to send it to
    When I parse the workflow "job-rust-functional.yml"
    Then the functional job runs make coverage in place of make functional when given a SONAR_TOKEN
    And the token itself never reaches the step that runs the targets

  Scenario Outline: Every action a workflow uses is pinned to a commit
    When I parse the workflow "<workflow>"
    Then every action it uses is pinned to a full commit hash, with its version in a comment

    Examples:
      | workflow       |
      | ci.yml         |
      | rust-ci.yml    |
      | python-ci.yml  |
      | service-ci.yml |
      | node-ci.yml    |
      | content-ci.yml |
      | job-node-test.yml         |
      | job-node-browser.yml      |
      | job-node-audit.yml        |
      | job-python-functional.yml |
      | job-python-browser.yml    |
      | job-python-audit.yml      |
      | job-python-lint.yml       |
      | job-osv.yml               |
      | job-review.yml            |
      | job-sonar.yml             |
      | job-rust-gates.yml        |
      | job-rust-test.yml         |
      | job-rust-functional.yml   |
      | job-rust-msrv.yml         |
      | job-rust-fuzz.yml         |
      | job-rust-cross.yml        |
      | job-rust-audit.yml        |
      | job-rust-toolchains.yml   |
      | job-service-checks.yml    |
      | job-service-terraform.yml |
      | job-service-tests.yml     |

  Scenario: node-ci installs dependencies without running their scripts
    When I parse the workflow "node-ci.yml"
    Then its setup input runs npm ci with --ignore-scripts
    And its browser-setup input runs npx with --no-install

  Scenario Outline: A package's audit job checks advisories on every run, with no switch
    When I parse the workflow "<workflow>"
    Then its "audit" job runs "<check>" on every event
    And no input turns the audit job off

    Examples:
      | workflow              | check                         |
      | job-node-audit.yml    | npm audit --package-lock-only |
      | job-python-audit.yml  | pypa/gh-action-pip-audit      |

  Scenario: Rust's fuzz job fuzzes long on a schedule unless pubrules.json turns the long run off
    When I parse the workflow "job-rust-fuzz.yml"
    Then its fuzz job reads security.fuzz.rust from pubrules.json on a scheduled run

  Scenario Outline: A package's test job tries more property-test inputs on a schedule unless pubrules.json says not to
    When I parse the workflow "<workflow>"
    Then its "<job>" job sets PUBRULES_FUZZ_RUNS before its tests, from security.fuzz.<language> on a scheduled run

    Examples:
      | workflow                  | job        | language |
      | job-python-functional.yml | functional | python   |
      | job-node-test.yml         | test       | node     |

  Scenario: The osv job scans every lockfile with OSV-Scanner on every event
    When I parse the workflow "job-osv.yml"
    Then its "osv" job runs "google/osv-scanner-action" on every event

  Scenario: The review job reviews new dependencies, where the plan runs it: on pull requests
    When I parse the workflow "job-review.yml"
    Then its "review" job runs dependency review

  Scenario Outline: A package's entry workflow scans lockfiles and reviews new dependencies, and passed lets the review be skipped
    When I parse the workflow "<workflow>"
    Then its passed job needs "osv, review"
    And its passed job lets the review job be skipped

    Examples:
      | workflow      |
      | rust-ci.yml   |
      | node-ci.yml   |
      | python-ci.yml |

  # pubrules.json's "pubtest": {"cassettes": true} gives every job that runs
  # the suite data-repo: it reads the private <owner>/<repo>-data with a
  # read-only token of the data reader app, and puts it where pubtest looks.

  Scenario Outline: A job that runs the suite reads the data repository with a read-only token of the data reader app
    When I parse the workflow "<workflow>"
    Then it takes data-repo, off by default, and the data reader app's DATA_APP_CLIENT_ID and DATA_APP_KEY, optional
    And its "<job>" job, given data-repo, mints the data reader app's token, by its client id, for the owner's data repository alone, to read its contents
    And its "<job>" job checks the data repository out with that token, keeping no credentials, into the workspace
    And its "<job>" job moves the data repository beside the checkout before it runs the suite

    Examples:
      | workflow                  | job        |
      | job-node-test.yml         | test       |
      | job-node-browser.yml      | browser    |
      | job-python-functional.yml | functional |
      | job-python-browser.yml    | browser    |
      | job-rust-functional.yml   | functional |
      | job-service-tests.yml     | tests      |

  Scenario Outline: An entry workflow hands data-repo and the data reader app's secrets to the jobs that run the suite
    When I parse the workflow "<workflow>"
    Then it takes data-repo, off by default, and the data reader app's DATA_APP_CLIENT_ID and DATA_APP_KEY, optional
    And its jobs "<jobs>" are given data-repo and the data reader app's DATA_APP_CLIENT_ID and DATA_APP_KEY by name

    Examples:
      | workflow       | jobs             |
      | node-ci.yml    | test, browser    |
      | python-ci.yml  | functional, browser |
      | rust-ci.yml    | functional       |
      | service-ci.yml | tests            |
      | content-ci.yml | tests            |

  Scenario: With the data reader app's client id and key, the data step names the data repository and passes
    When the data step runs with the data reader app's client id and key, on a pull request from "Sustenaut/demo" to "Sustenaut/demo"
    Then the step passes, naming the data repository "demo-data"

  Scenario Outline: Without the data reader app's client id or key, the data step fails saying what to set
    When the data step runs with <given>, on a pull request from "Sustenaut/demo" to "Sustenaut/demo"
    Then the step fails, with an error that names "<missing>"
    And the error says how to set them: "./with-secrets ./pubsec app-secrets"
    And the error names the data repository "Sustenaut/demo-data"

    Examples:
      | given                     | missing                         |
      | the data reader app's key        | DATA_APP_CLIENT_ID              |
      | the data reader app's client id  | DATA_APP_KEY                    |
      | neither                          | DATA_APP_CLIENT_ID DATA_APP_KEY |

  Scenario Outline: A client id that does not start Iv fails the data step, before any token is minted
    When the data step runs with the client id "<value>" and the data reader app's key, on a pull request from "Sustenaut/demo" to "Sustenaut/demo"
    Then the step fails, with an error that names "DATA_APP_CLIENT_ID must be the data reader app's client id, which starts Iv"
    And the error does not say "<value>"

    Examples:
      | value     |
      | 5529889   |
      | Iv1       |
      | lv23abcd  |

  Scenario: A client id the app has passes the data step
    When the data step runs with the client id "Iv23liR3RvIw58sFy12M" and the data reader app's key, on a pull request from "Sustenaut/demo" to "Sustenaut/demo"
    Then the step passes, naming the data repository "demo-data"

  Scenario Outline: A pull request GitHub gives no secrets fails the data step, saying why, rather than pass untested
    When the data step runs with neither, on a pull request from "<head>" to "Sustenaut/demo"<by>
    Then the step fails, with an error that names "<from>"
    And the error says "The job fails rather than pass untested"
    And the error does not say "./with-secrets"

    Examples:
      | head            | by                     | from                     |
      | someone/demo    |                        | the fork someone/demo    |
      | Sustenaut/demo  | , by "dependabot[bot]" | Dependabot               |

  Scenario: The data repository goes beside the checkout, where pubtest finds its cassettes
    When the step that moves the data repository runs after a checkout of it
    Then the data repository is beside the checkout, named as the checkout with -data
    And pubtest finds its cassettes in it, under integrations/cassettes

  Scenario: A data repository the data reader app could not read fails the job, saying what to do
    When the step that moves the data repository runs after the token step failed
    Then the step fails, with an error that names "there is no such repository, or the app is not installed on it"
    And the error says how to make one: "pubtest record --all --create-data-repo"

  Scenario: The nightly link check joins the tailnet first, then goes out through the node once it is running
    When I parse the workflow "job-doc-links.yml"
    Then its join step brings tailscale up without an exit node
    And it sets the exit node only after the tailnet says Running, and checks a request leaves through it

  Scenario: The nightly link check writes no facts, and fails nothing, when its links command wrote none
    When the step that writes the facts to storage runs with no facts file
    Then the step succeeds, warning "the links command wrote no facts"
    And no step's condition reads a file under runner.temp with hashFiles

  Scenario: A refused write of the link facts fails the nightly's job, and the tailnet is still left
    When I parse the workflow "job-doc-links.yml"
    Then the step that writes the facts to storage may fail its job, and the step that leaves the tailnet runs always

  Scenario: The links go out through the node only when the join step proved it
    When I parse the workflow "job-doc-links.yml"
    Then its links step is given the attached node only when the join step succeeded, and an empty one otherwise
    And a join that did not succeed is said as a warning before the links run
