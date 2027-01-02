Feature: pubrules sync writes a repository's CI from pubrules.json: one ci.yml, one pin of pubrules
  With a ci block, pubrules.json says which jobs run on which events, and
  `pubrules sync` writes one workflow, ci.yml, whose one job calls this
  pubrules' entry workflow for the repository's kind, pinned to the commit
  of this pubrules' tag with the version in a comment, as SonarQube Cloud's
  S7637 asks. sync hands the entry a plan: for each event, the jobs it runs
  and how. The entry calls each job as its own reusable workflow, from its
  own commit, and shows the jobs an event does not run as skipped.

  @rule:ci.tested-once
  Rule: Each event runs only its jobs; main and the merge queue take the tests already passed on the same tree, and the nightly takes none

  Scenario: A Node package's pull requests and pushes each run only their jobs
    Given a Node repository whose ci block is '{}'
    When I run pubrules "sync"
    Then it succeeds
    And ci runs on "pull_request, merge_group, push"
    And on "pull_request" ci runs the jobs "tested, test, audit, osv, review, sonar, passed, release"
    And on "push" ci runs the jobs "tested, test, audit, osv, sonar, passed, release"
    And on "pull_request" ci asks whether only non-code files changed since a tested tree, and skips every job but the scan and the release if so

  Scenario Outline: Main skips the tests the merge queue already passed on its commit
    Given a <language> repository whose ci block is '{}'
    When I run pubrules "sync"
    Then on "push" ci first asks whether an earlier run of ci.yml passed the commit's tree
    And on "push" every job but tested and the scan runs only when no earlier run passed the commit's tree
    And on "push" the scan runs either way, reading the coverage of the run that ran the tests
    And the release runs after ci passed, on pull requests, in the merge queue and on main

    Examples:
      | language |
      | Node     |
      | Python   |
      | Rust     |
      | service  |

  Scenario Outline: The merge queue skips the tests the pull request already passed on the same tree
    Given a <language> repository whose ci block is '{}'
    When I run pubrules "sync"
    Then on "merge_group" ci first asks whether an earlier run of ci.yml passed the commit's tree
    And on "merge_group" every job but tested and the scan runs only when no earlier run passed the commit's tree
    And on "merge_group" ci never scans
    And on "pull_request" ci scans

    Examples:
      | language |
      | Node     |
      | Python   |
      | service  |

  Scenario Outline: job-tested takes the tests of the merge base's run for a commit that changes only non-code files
    Given GitHub holds <runs>
    And the plan names the non-code files
    And the commit "queue" changes <changes> since "base"
    And the commit holds a file that mentions "<mentioned>"
    When job-tested runs on a <event> of commit "queue"
    Then it says tested "<tested>", run "<run>"

    Examples:
      | runs                                                                | changes                       | mentioned     | event        | tested | run |
      | a push run 11 of commit "base" with tree "B"                        | "audit/pubrel-0.9.5.md"       | nothing.txt   | pull_request | true   | 11  |
      | a push run 11 of commit "base" with tree "B"                        | "docs/guide.md", "CHANGELOG.md" | nothing.txt | merge_group  | true   | 11  |
      | a push run 11 of commit "base" with tree "B"                        | "audit/x.md", "src/lib.rs"    | nothing.txt   | pull_request | false  |     |
      | a push run 11 of commit "base" with tree "B"                        | "README.md"                   | nothing.txt   | pull_request | false  |     |
      | a push run 11 of commit "base" with tree "B"                        | "docs/guide.md"               | docs/guide.md | pull_request | false  |     |
      | a push run 11 of commit "base" with tree "B"                        | "docs/guide.md"               | docs/         | pull_request | false  |     |
      | a push run 11 of commit "base" with tree "B", its artifacts expired | "docs/guide.md"               | nothing.txt   | pull_request | false  |     |
      | a push run 11 of commit "other" with tree "O"                       | "docs/guide.md"               | nothing.txt   | pull_request | false  |     |
      | a push run 11 of commit "base" with tree "B", its artifacts gone    | "docs/guide.md"               | nothing.txt   | pull_request | false  |     |

  Scenario Outline: A pull request that changes only the advisory floors takes main's tests, and checks the locks against them
    Given GitHub holds a push run 11 of commit "base" with tree "B"
    And the plan names the non-code files
    And the commit "queue" changes <changes> since "base"
    And the commit's "<file>" mentions "<text>"
    When job-tested runs on a pull_request of commit "queue"
    Then it says tested "<tested>", run "<run>"
    And it checks the floors "<checks>"

    Examples:
      | changes                                | file                     | text            | tested | run | checks |
      | "floors.json", "tests/constraints.txt" | Makefile                 | tests/          | true   | 11  | yes    |
      | "floors.json"                          | README.md                | floors.json     | true   | 11  | yes    |
      | "floors.json"                          | .github/workflows/x.yml  | floors.json     | true   | 11  | yes    |
      | "floors.json"                          | tests/steps/test_x.py    | floors.json     | false  |     | no     |
      | "floors.json", "tests/constraints.txt" | setup.py               | constraints.txt | false  |     | no     |
      | "tests/constraints.txt"                | Makefile                 | tests/          | false  |     | no     |
      | "floors.json", "package-lock.json"     | Makefile                 | tests/          | false  |     | no     |
      | "floors.json", "tests/requirements.lock" | Makefile               | tests/          | false  |     | no     |
      | "docs/guide.md"                        | Makefile                 | tests/          | true   | 11  | no     |

  Scenario Outline: A pull request that adds only audit/X.md takes main's tests
    Given GitHub holds <runs>
    And the plan names the non-code files
    And the plan names a release's files
    And the commit "queue" changes "audit/pubrel-0.9.5.md" since "base"
    And the commit's "<file>" mentions "audit/"
    When job-tested runs on a pull_request of commit "queue"
    Then it says tested "<tested>", run "<run>"

    Examples:
      | runs                                            | file                                    | tested | run |
      | a push run 11 of commit "base" with tree "B"    | .github/workflows/ci.yml                | true   | 11  |
      | a push run 11 of commit "base" with tree "B"    | crates/demo/CHANGELOG.md                | true   | 11  |
      | a push run 11 of commit "base" with tree "B"    | corpus/objects/a.cbor                   | true   | 11  |
      | a nightly run 11 of commit "base" with tree "B" | README.md                               | true   | 11  |
      | a push run 11 of commit "base" with tree "B"    | tests/steps/test_audit.py               | false  |     |

  Scenario Outline: job-tested takes the tests of the merge base's run for a release pull request
    Given GitHub holds a push run 11 of commit "base" with tree "B"
    And the plan names the non-code files
    And the plan names a release's files
    And the commit "queue" changes <changes> since "base"
    And "<manifest>" changes by the lines "<lines>"
    And the commit holds a file that mentions "<mentioned>"
    When job-tested runs on a pull_request of commit "queue"
    Then it says tested "<tested>", run "<run>"

    Examples:
      | changes                                                         | manifest                | lines                                                          | mentioned       | tested | run |
      | "CHANGELOG.md", "corpus/corpus.lock", "corpus/objects/a.cbor"   | pyproject.toml          | -version = "0.12.1" \| +version = "0.13.0"                     | nothing.txt     | true   | 11  |
      | "CHANGELOG.md", "corpus/publets/pkg.demo/unreleased/r.json" | Cargo.lock| -version = "0.10.1" \| +version = "0.10.2" \| \\ No newline at end of file | nothing.txt | true | 11 |
      | "CHANGELOG.md", "corpus/corpus.lock"                            | crates/core/Cargo.toml  | -version = "0.4.0" \| +version = "0.4.1"                        | nothing.txt     | true   | 11  |
      | "CHANGELOG.md", "corpus/corpus.lock"                            | package.json            | -  "version": "1.2.0", \| +  "version": "1.3.0",               | nothing.txt     | true   | 11  |
      | "CHANGELOG.md", "corpus/corpus.lock"                            | Cargo.lock              | -version = "1.0.140" \| +version = "1.0.157" \| -checksum = "aa" \| +checksum = "bb" | nothing.txt | false |  |
      | "CHANGELOG.md", "corpus/corpus.lock"                            | pyproject.toml          | -version = "0.12.1" \| +version = "0.13.0" \| +dependencies = ["x"] | nothing.txt | false  |     |
      | "CHANGELOG.md", "corpus/corpus.lock"                            | pyproject.toml          | -version = "0.12.1" \| +version = "0.13.0"                     | 0.13.0          | false  |     |
      | "CHANGELOG.md", "corpus/corpus.lock", "src/lib.rs"              | pyproject.toml          | -version = "0.12.1" \| +version = "0.13.0"                     | nothing.txt     | false  |     |
      | "corpus/corpus.lock", "corpus/objects/a.cbor"                   | README.md               | -see 0.12.1 \| +see 0.13.0                                     | nothing.txt     | false  |     |

  Scenario: A release's records are told from the change's own names, not from the folders the checkout has
    Given GitHub holds a push run 11 of commit "base" with tree "B"
    And the plan names the non-code files
    And the plan names a release's files
    And the commit "queue" changes "CHANGELOG.md", "corpus/objects/a.cbor" since "base"
    And "pyproject.toml" changes by the lines "-version = "0.12.1" | +version = "0.13.0""
    And the commit's "corpus/objects/b.cbor" mentions "nothing"
    And the commit's "audit/demo-0.1.0.md" mentions "nothing"
    When job-tested runs on a pull_request of commit "queue"
    Then it says tested "true", run "11"

  Scenario Outline: A release pull request's built files are made again where the release records them
    Given a checkout whose release.json is '<release>'
    When job-tested asks there whether the release records built files
    Then it makes the built files again "<again>", on a pull request from release/ alone

    Examples:
      | release                                                          | again |
      | {"security": {"facts": [{"name": "built files", "run": "x"}]}}   | yes   |
      | {"packages": [{"name": "a"}, {"security": {"facts": [{"name": "built files", "run": "x"}]}}]} | yes |
      | {"security": {"checks": [{"name": "built files", "run": "x"}]}}  | no    |
      | {"name": "demo"}                                                 | no    |
      | none                                                             | no    |

  Scenario Outline: job-tested finds the run that tested this commit's tree
    Given GitHub holds <runs>
    When job-tested runs on a <event> of commit "<commit>"
    Then it says tested "<tested>", run "<run>"

    Examples:
      | runs                                                                         | event        | commit | tested | run |
      | a pull request run 11 of commit "pr" with tree "T"                           | pull_request | pr     | false  |     |
      | a pull request run 11 of commit "pr" with tree "T"                           | merge_group  | queue  | true   | 11  |
      | a pull request run 11 of commit "pr" with tree "U"                           | merge_group  | queue  | false  |     |
      | a pull request run 11 of commit "pr" with tree "T", its artifacts expired    | merge_group  | queue  | false  |     |
      | a pull request run 11 of commit "pr" with tree "T", its artifacts gone       | merge_group  | queue  | false  |     |
      | a pull request run 11 of commit "pr" with tree "T", and a queue run 12 of commit "queue" that took its tests from run 11 | push | queue | true | 11 |
      | a queue run 12 of commit "queue" with tree "T" that ran its tests            | push         | queue  | true   | 12  |

  Scenario: Main runs a job the merge queue does not, whatever the queue passed
    Given a Node repository whose ci block is '{"jobs": {"osv": {"events": ["main"]}}}'
    When I run pubrules "sync"
    Then on "pull_request" ci runs the jobs "tested, test, audit, review, sonar, passed, release"
    And on "push" the "osv" job runs whatever an earlier run passed

  Scenario: Without a pull request event there is no queue run, and main tests everything
    Given a Node repository whose ci block is '{"events": ["main"]}'
    When I run pubrules "sync"
    Then ci runs on "push"
    And on "push" ci runs the jobs "test, audit, osv, sonar, passed, release"
    And on "push" every job runs whatever an earlier run passed

  Scenario: The nightly tests everything, whatever the queue passed
    Given a Node repository whose ci block is '{"events": ["pr", "main", "nightly"]}'
    When I run pubrules "sync"
    Then on "schedule" every job runs whatever an earlier run passed
    And on "workflow_dispatch" every job runs whatever an earlier run passed

  Scenario: A Rust crate's pull requests skip the heavy jobs, which the merge queue runs before anything merges
    Given a Rust repository whose ci block is '{}'
    When I run pubrules "sync"
    Then ci runs on "pull_request, merge_group, push, schedule, workflow_dispatch"
    And on "pull_request" ci runs the jobs "tested, gates, test, functional, audit, osv, review, sonar, passed, release"
    And on "merge_group" ci runs the jobs "tested, gates, test, functional, msrv, fuzz, cross, audit, osv, passed, release"
    And on "merge_group" the jobs the pull request ran run only when no earlier run passed the commit's tree
    And on "merge_group" the jobs "msrv, fuzz, cross" run whatever an earlier run passed


  Scenario: Without the queue event, a Rust crate's pull requests run the heavy jobs, in the queue too
    Given a Rust repository whose ci block is '{"events": ["pr", "main", "nightly"]}'
    When I run pubrules "sync"
    Then ci runs on "pull_request, merge_group, push, schedule, workflow_dispatch"
    And on "pull_request" ci runs the jobs "tested, gates, test, functional, msrv, fuzz, cross, audit, osv, review, sonar, passed, release"
    And on "merge_group" ci runs the jobs "tested, gates, test, functional, msrv, fuzz, cross, audit, osv, review, passed, release"
    And on "push" ci first asks whether an earlier run of ci.yml passed the commit's tree

  Scenario: The merge queue checks the site a pull request checks
    Given a Rust repository whose ci block is '{}'
    And the workflow "deploy.yml" deploys "public" with deploy-static
    When I run pubrules "sync"
    Then it succeeds
    And ci checks the site in "public" after running "nothing", deploying nothing, on pull requests and in the merge queue
    And ci's passed takes the site check's result

  @rule:ci.entry-from-checkout
  Rule: pubrules' own CI runs from its checkout, and its jobs get only named tokens

  Scenario: pubrules' own CI runs its entry from its checkout, in the merge queue too, and its wheel follows its releases
    When I read pubrules' own ci.yml
    Then it runs on pull requests, in the merge queue and on pushes to main
    And it calls python-ci.yml from its own checkout, with a plan
    And its wheel is built by the wheel.yml sync writes, when a release is published, and uploaded to PyPI only when attached
    And in the merge queue and on a push to main it skips the tests an earlier run passed on the same tree
    And it scans on pull requests and pushes to main, never in the merge queue

  Scenario Outline: The token reaches pubrules' jobs by name, which works across owners
    Given a <language> repository whose ci block is '{}'
    When I run pubrules "sync"
    Then it succeeds
    And no written workflow passes "secrets: inherit"
    And ci passes the entry "SONAR_TOKEN" as "${{ secrets.SONAR_TOKEN }}"

    Examples:
      | language |
      | Node     |
      | Python   |
      | Rust     |

  @rule:ci.kind-jobs
  Rule: A repository's kind and languages decide its jobs, and what the scan reads

  Scenario: A Python package runs the functional suite in their place
    Given a Python repository whose ci block is '{"release": false}'
    When I run pubrules "sync"
    Then it succeeds
    And on "pull_request" ci runs the jobs "tested, functional, audit, osv, review, sonar, passed"

  Scenario: A browser test adds the browser job, and the scan waits for its coverage
    Given a Node repository whose ci block is '{"with": {"browser-test": "npm run test:browser", "coverage-report": "coverage/"}}'
    When I run pubrules "sync"
    Then on "pull_request" ci runs the jobs "tested, test, browser, audit, osv, review, sonar, passed, release"
    And the entry's "sonar" job needs "tested, test, browser"
    And ci gives the entry "browser-test" "npm run test:browser"
    And ci gives the entry "coverage-report" "coverage/"

  Scenario Outline: The scan is told where each language's coverage reports are
    Given a <language> repository whose ci block is '{}'
    When I run pubrules "sync"
    Then it succeeds
    And the entry gives its "sonar" job "reports" "<reports>"

    Examples:
      | language | reports                                                                                  |
      | Node     | sonar.javascript.lcov.reportPaths=*                                                      |
      | Python   | sonar.python.coverage.reportPaths=*.xml sonar.javascript.lcov.reportPaths=lcov.info     |
      | Rust     | sonar.rust.lcov.reportPaths=lcov.info sonar.python.coverage.reportPaths=*.xml            |

  Scenario Outline: The scan reads the code and the tests from where the repository keeps them
    Given a <language> repository whose ci block is '{}'
    And the repository has the directories "<directories>"
    When I run pubrules "sync"
    Then it succeeds
    And ci gives the entry "layout" "<layout>"

    Examples:
      | language | directories             | layout                                                                  |
      | Python   | src, tests              | -Dsonar.sources=src -Dsonar.tests=tests                                 |
      | Python   | tests                   | -Dsonar.sources=. -Dsonar.tests=tests -Dsonar.exclusions=tests/**       |
      | Rust     | src, tests, fuzz        | -Dsonar.sources=src -Dsonar.tests=tests,fuzz                            |
      | Rust     | crates, tests, benches  | -Dsonar.sources=src,crates -Dsonar.tests=tests,benches                  |

  Scenario: A Python library with a tests lock sets aside S8565, the lock-file rule, for pyproject.toml
    Given a Python repository whose ci block is '{}'
    And the repository has the directories "src, tests"
    And the repository has the file "tests/requirements.lock"
    When I run pubrules "sync"
    Then it succeeds
    And ci gives the entry "layout" "-Dsonar.sources=src -Dsonar.tests=tests -Dsonar.issue.ignore.multicriteria=lockfile -Dsonar.issue.ignore.multicriteria.lockfile.ruleKey=text:S8565 -Dsonar.issue.ignore.multicriteria.lockfile.resourceKey=pyproject.toml"

  Scenario: A service keeps the lock-file rule
    Given a service repository whose ci block is '{}'
    And the repository has the directories "src, tests"
    And the repository has the file "tests/requirements.lock"
    When I run pubrules "sync"
    Then it succeeds
    And ci gives the entry no "layout"

  Scenario Outline: Without tests to name, or for Node, the scan keeps SonarQube Cloud's defaults
    Given a <language> repository whose ci block is '{}'
    And the repository has the directories "<directories>"
    When I run pubrules "sync"
    Then it succeeds
    And ci gives the entry no "layout"

    Examples:
      | language | directories |
      | Python   | src         |
      | Node     | src, tests  |

  Scenario: A repository's own sonar-args still go to the scan, after the layout
    Given a Python repository whose ci block is '{"with": {"sonar-args": "-Dsonar.tests=test"}}'
    And the repository has the directories "src, tests"
    When I run pubrules "sync"
    Then it succeeds
    And ci gives the entry "sonar-args" "-Dsonar.tests=test"
    And ci gives the entry "layout" "-Dsonar.sources=src -Dsonar.tests=tests"

  Scenario: The nightly event runs ci on a schedule and by hand, without the release
    Given a Node repository whose ci block is '{"events": ["pr", "main", "nightly"], "cron": "5 4 * * *"}'
    When I run pubrules "sync"
    Then on "schedule" ci runs the jobs "test, audit, osv, sonar, passed"
    And on "workflow_dispatch" ci runs the jobs "test, audit, osv, sonar, passed"
    And ci runs on the schedule "5 4 * * *"

  Scenario: A Rust crate runs the jobs the standard asks for, with its targets
    Given a Rust repository whose ci block is '{}'
    When I run pubrules "sync"
    Then it succeeds
    And on "pull_request" ci runs the jobs "tested, gates, test, functional, audit, osv, review, sonar, passed, release"
    And on "merge_group" ci runs the jobs "tested, gates, test, functional, msrv, fuzz, cross, audit, osv, passed, release"

    And on "push" ci runs the jobs "tested, gates, test, functional, msrv, fuzz, cross, audit, osv, sonar, passed, release"
    And on "schedule" ci runs the jobs "gates, test, functional, msrv, fuzz, cross, audit, osv, toolchains, sonar, passed"
    And on "pull_request" ci asks whether only non-code files changed since a tested tree, and skips every job but the scan and the release if so
    And on "push" every job but tested and the scan runs only when no earlier run passed the commit's tree
    And the plan gives the "gates" job the targets "fmt-check lint doc doc-coverage-check publish-check"
    And the plan gives the "audit" job the targets "deny vet"
    And the entry's "sonar" job needs "tested, functional"

  Scenario: A Rust crate's release checks semver, at the pubrel the ci block names
    Given a Rust repository whose ci block is '{"release": {"pubrel": "0.5.4"}}'
    When I run pubrules "sync"
    Then ci calls pubrel's release workflow at "0.5.4" with "semver-checks-version" "0.51.0"

  Scenario: An exception from the standard drops the job it would have asked for
    Given a Rust repository whose ci block is '{}'
    And pubrules.json excepts "RS-VER-02"
    When I run pubrules "sync"
    Then on "merge_group" ci runs the jobs "tested, gates, test, functional, fuzz, cross, audit, osv, passed, release"

  Scenario: No cross-targets drops the cross job
    Given a Rust repository whose ci block is '{"with": {"cross-targets": "[]"}}'
    When I run pubrules "sync"
    Then on "merge_group" ci runs the jobs "tested, gates, test, functional, msrv, fuzz, audit, osv, passed, release"

  Scenario: pubrel's own CI calls its release workflow from the checkout
    Given a Rust repository whose ci block is '{"release": {"uses": "local"}}'
    When I run pubrules "sync"
    Then it succeeds
    And ci calls the repository's own release workflow

  @rule:ci.service-jobs
  Rule: A service or a content repository runs its checks, and the tests, scan and lint its ci block names

  Scenario: A service runs its checks and its scan, and Terraform and tests when it names them
    Given a service repository whose ci block is '{"with": {"terraform-dir": ".", "test": "make test"}}'
    When I run pubrules "sync"
    Then it succeeds
    And on "pull_request" ci runs the jobs "tested, checks, terraform, tests, sonar, passed"
    And ci has no release
    And ci gives the entry "terraform-dir" "."

  Scenario Outline: A service's or content repository's tests job is given the apt packages its ci block names
    Given a <kind> repository whose ci block is '{"with": {"test": "make functional", "apt-packages": "tippecanoe"}}'
    When I run pubrules "sync"
    Then it succeeds
    And ci gives the entry "apt-packages" "tippecanoe"
    And the entry gives its "tests" job "apt-packages" "${{ inputs.apt-packages }}"

    Examples:
      | kind    |
      | service |
      | content |

  Scenario Outline: A service's or content repository's tests job checks out as deep as its ci block says
    Given a <kind> repository whose ci block is '{"with": {"test": "make functional", "fetch-depth": 0}}'
    When I run pubrules "sync"
    Then it succeeds
    And ci gives the entry "fetch-depth" the number 0
    And the entry gives its "tests" job "fetch-depth" "${{ inputs.fetch-depth }}"
    And the entry takes "fetch-depth", 1 by default
    And the tests job checks out as deep as its fetch-depth input, 1 by default

    Examples:
      | kind    |
      | service |
      | content |

  Scenario: A service without Terraform or tests runs only its checks and its scan
    Given a service repository whose ci block is '{}'
    When I run pubrules "sync"
    Then on "push" ci runs the jobs "tested, checks, sonar, passed"

  Scenario: A private service drops the scan
    Given a service repository whose ci block is '{"jobs": {"sonar": false}}'
    When I run pubrules "sync"
    Then it succeeds
    And on "pull_request" ci runs the jobs "checks, passed"
    And ci passes the entry no secrets

  Scenario: A service's lint command adds the lint job, beside its checks and tests
    Given a service repository whose ci block is '{"with": {"setup": "make venv", "test": "make functional", "lint": "make lint"}}'
    And a file "pyproject.toml" holding "tool.ruff.extend = 'pubrules-ruff.toml'"
    When I run pubrules "sync"
    Then it succeeds
    And on "pull_request" ci runs the jobs "tested, checks, tests, lint, sonar, passed"
    And ci gives the entry "lint" "make lint"
    And ci gives the entry "setup" "make venv"

  Scenario: A service's lint job sets up with make venv where the ci block gives no setup, and its tests job with none
    When I parse the entry "service-ci.yml"
    Then the entry gives its "lint" job "setup" "${{ inputs.setup || 'make venv' }}"
    And the entry gives its "tests" job "setup" "${{ inputs.setup }}"

  Scenario: A Python package's lint command adds the lint job
    Given a Python repository whose ci block is '{"release": false, "with": {"lint": "make lint"}}'
    And a file "pyproject.toml" holding "tool = {ruff = {extend = 'pubrules-ruff.toml'}, coverage = {run = {patch = ['subprocess'], parallel = true}}}"
    When I run pubrules "sync"
    Then it succeeds
    And on "pull_request" ci runs the jobs "tested, functional, lint, audit, osv, review, sonar, passed"
    And ci gives the entry "lint" "make lint"

  Scenario: Without a lint command there is no lint job
    Given a service repository whose ci block is '{"with": {"test": "make functional"}}'
    When I run pubrules "sync"
    Then on "pull_request" ci runs the jobs "tested, checks, tests, sonar, passed"

  @rule:ci.jobs-block
  Rule: The ci block narrows a job's events, and names the release it is run with

  Scenario: The jobs block narrows a job's events or drops it
    Given a Node repository whose ci block is '{"jobs": {"review": false, "sonar": {"events": ["main"]}}}'
    When I run pubrules "sync"
    Then on "pull_request" ci runs the jobs "tested, test, audit, osv, passed, release"
    And on "push" ci runs the jobs "tested, test, audit, osv, sonar, passed, release"

  Scenario Outline: The release workflow gets the release app's id from pubrel 0.6.1, its client id from 0.9.0
    Given a Node repository whose ci block is '{"release": {"pubrel": "<pubrel>"}}'
    When I run pubrules "sync"
    Then ci's release is given <secrets>

    Examples:
      | pubrel | secrets                     |
      | 0.6.0  | no secrets                  |
      | 0.6.1  | the app's id and key        |
      | 0.8.2  | the app's id and key        |
      | 0.9.0  | the app's client id and key |
      | 1.0.0  | the app's client id and key |

  Scenario: The repository's own release workflow gets the release app's client id and key
    Given a Rust repository whose ci block is '{"release": {"uses": "local"}}'
    And pubrules.json's protect block is {"checks": ["ci / passed"], "release_app": 5925482}
    When I run pubrules "sync"
    Then ci's release is given the app's client id and key
    And ci's release is given no engine

  Scenario Outline: From pubrel 0.13.0 the release job asks the engine for its token, and is passed no key
    Given a Node repository whose ci block is '{"release": {"pubrel": "<pubrel>"<more>}}'
    And pubrules.json's protect block is {"checks": ["ci / passed"]<app>}
    When I run pubrules "sync"
    Then it succeeds
    And ci's release is given <secrets>
    And ci's release is given <engine>
    And ci's release may <rights>

    Examples:
      | pubrel | more                                    | app                      | secrets                     | engine                                                                     | rights                                  |
      | 0.12.0 |                                         | , "release_app": 5925482 | the app's client id and key | no engine                                                                  | write contents                          |
      | 0.12.0 | , "app-environment": "release-app"      | , "release_app": 5925482 | the app's client id and key | no engine                                                                  | write contents                          |
      | 0.13.0 |                                         | , "release_app": 5925482 | no secrets                  | the engine "https://convergence.sustenaut.eu"                              | write contents and ask for an OIDC token |
      | 0.13.0 | , "app-environment": "release-app"      | , "release_app": 5925482 | the app's client id and key | the engine "https://convergence.sustenaut.eu" and the environment "release-app" | write contents and ask for an OIDC token |
      | 0.13.0 | , "engine": "https://engine.example"    | , "tags": false          | no secrets                  | the engine "https://engine.example"                                        | write contents and ask for an OIDC token |
      | 0.13.0 | , "engine": false                       | , "release_app": 5925482 | the app's client id and key | no engine                                                                  | write contents and ask for an OIDC token |
      | 1.0.0  |                                         | , "tags": false          | the app's client id and key | no engine                                                                  | write contents and ask for an OIDC token |

  Scenario: The repository's own release workflow asks the engine release.engine names
    Given a Rust repository whose ci block is '{"release": {"uses": "local", "engine": "https://engine.example", "app-environment": "release-app"}}'
    When I run pubrules "sync"
    Then ci's release is given the app's client id and key
    And ci's release is given the engine "https://engine.example" and the environment "release-app"

  Scenario: The release job's OIDC token is declared on ci.yml
    Given a Node repository whose ci block is '{"release": {"pubrel": "0.13.0"}, "jobs": {"sonar": false}}'
    And a file "integrations.json" holding "{"uses": []}"
    When I run pubrules "sync"
    Then it succeeds
    And the file "integrations.json" includes ""plugin": "github.actions-oidc""

  Scenario: The release workflow comes at the pubrel the ci block names
    Given a Node repository whose ci block is '{"release": {"pubrel": "0.5.4", "with": {"semver-checks-version": "0.51.0"}}}'
    When I run pubrules "sync"
    Then ci calls pubrel's release workflow at "0.5.4" with "semver-checks-version" "0.51.0"

  @rule:ci.one-managed-workflow
  Rule: One generated ci.yml holds the checks a ruleset requires, and sync alone writes it

  Scenario: The checks a ruleset requires keep their names: ci / passed, release / release
    Given a Node repository whose ci block is '{}'
    When I run pubrules "sync"
    Then ci's job calling the entry is "ci", so the entry's passed reads "ci / passed"
    And ci's release job is "release", so pubrel's reads "release / release"

  Scenario: ci.yml runs with only what each job needs, and a pull request's new commit cancels its run in progress
    Given a Node repository whose ci block is '{}'
    When I run pubrules "sync"
    Then ci.yml reads contents alone, and its job calling the entry reads actions, contents and pull requests
    And ci's release alone writes contents
    And on a pull request a new run cancels the one in progress, and on any other event no run is cancelled or replaced

  Scenario: A generated workflow that was edited fails the check, and sync restores it
    Given a Node repository whose ci block is '{}'
    When I run pubrules "sync"
    And the file ".github/workflows/ci.yml" changes to:
      """
      # Written by `pubrules sync` from the ci block of pubrules.json. Do not edit:
      # change pubrules.json and run `pubrules sync`.
      name: ci
      """
    And I run pubrules "sync" "--check"
    Then it fails
    When I run pubrules "sync"
    And I run pubrules "sync" "--check"
    Then it succeeds

  Scenario: A ci.yml of the repository's own beside a ci block stops sync, which would write over it
    Given a Node repository whose ci block is '{}'
    And a file ".github/workflows/ci.yml" holding "name: ci"
    When I run pubrules "sync"
    Then it fails
    And stderr mentions ".github/workflows/ci.yml is the repository's own, and pubrules.json's ci block writes it now"
    And the file ".github/workflows/ci.yml" includes "name: ci"

  Scenario: sync removes the per-event workflows an earlier pubrules wrote, and only those
    Given a Node repository whose ci block is '{"events": ["pr", "queue", "main", "nightly"]}'
    And the per-event workflows "pr.yml, main.yml" an earlier pubrules wrote
    And a file ".github/workflows/queue.yml" holding "name: queue"
    When I run pubrules "sync" "--check"
    Then it fails
    And stderr mentions ".github/workflows/pr.yml is written by an earlier pubrules; ci.yml runs its jobs now"
    When I run pubrules "sync"
    Then it succeeds
    And it prints "removed  .github/workflows/pr.yml"
    And the file ".github/workflows/pr.yml" does not exist
    And the file ".github/workflows/main.yml" does not exist
    And the file ".github/workflows/queue.yml" includes "name: queue"

  Scenario: sync moves the repository's own workflows that ran after main.yml to ci.yml's run
    A deploy or a wheel upload that ran after main.yml (workflow_run on the
    workflow named main) would wait forever once ci.yml, named ci, runs its
    jobs: sync moves its trigger in the same change that writes ci.yml.
    Given a service repository whose ci block is '{}'
    And a file ".github/workflows/deploy.yml" holding "on: { workflow_run: { workflows: [main], types: [completed], branches: [main] } }"
    And a file ".github/workflows/wheel.yml" holding "on: { workflow_run: { workflows: ["main"], branches: [main] } }"
    And a file ".github/workflows/other.yml" holding "on: { workflow_run: { workflows: [mainline] } }"
    And a file ".github/workflows/both.yml" holding "on: { workflow_run: { workflows: [main, other] } }"
    And a file ".github/workflows/block.yml" holding:
      """
      on:
        workflow_run:
          workflows:
            - other
            - 'main'  # CI on main
          types: [completed]
      """
    When I run pubrules "sync" "--check"
    Then it fails
    And stderr mentions ".github/workflows/deploy.yml runs after the workflow named main, main.yml, which ci.yml (named ci) replaces"
    When I run pubrules "sync"
    Then it succeeds
    And the file ".github/workflows/deploy.yml" includes "workflows: [ci], types: [completed], branches: [main]"
    And the file ".github/workflows/wheel.yml" includes "workflows: ["ci"], branches: [main]"
    And the file ".github/workflows/other.yml" includes "workflows: [mainline]"
    And the file ".github/workflows/both.yml" includes "workflows: [ci, other]"
    And the file ".github/workflows/block.yml" includes "- 'ci'  # CI on main"
    And the file ".github/workflows/block.yml" includes "- other"
    When I run pubrules "sync" "--check"
    Then it succeeds

  Scenario: A workflow that runs after main in a form sync cannot rewrite stops sync
    Given a service repository whose ci block is '{}'
    And a file ".github/workflows/deploy.yml" holding "on: { workflow_run: { workflows: [&m main] } }"
    When I run pubrules "sync"
    Then it fails
    And stderr mentions ".github/workflows/deploy.yml runs after the workflow named main (workflow_run), which ci.yml (named ci) replaces, in a form sync cannot rewrite"

  Scenario: Without a ci block, the repository's own ci.yml is left alone
    Given an empty repository
    And a file "pubrules.json" holding "{"kind": "utility"}"
    And a file ".github/workflows/ci.yml" holding "name: ci"
    When I run pubrules "sync"
    Then it succeeds
    And the file ".github/workflows/ci.yml" includes "name: ci"
    And the file ".github/workflows/ci.yml" does not include "Written by `pubrules sync`"

  @rule:ci.tools
  Rule: A repository's tools and apt packages reach the jobs that need them, and a failed install fails the job

  Scenario: The tools a Rust repository lists reach its functional job
    Given a Rust repository whose ci block is '{"tools": [{"crate": "some-cli", "git": "https://github.com/o/some-cli", "tag": "v1.2.3"}]}'
    When I run pubrules "sync"
    Then it succeeds
    And ci gives the entry "tools" "[{"crate": "some-cli", "git": "https://github.com/o/some-cli", "tag": "v1.2.3"}]"
    And the entry gives its "functional" job "tools" "${{ inputs.tools }}"
    And the entry gives its "gates" job no "tools"

  Scenario: Without tools the functional job is given none
    Given a Rust repository whose ci block is '{}'
    When I run pubrules "sync"
    Then ci gives the entry no "tools"

  Scenario: Each workflow that runs the functional suite installs every tool, and fails when one fails
    When the "job-rust-functional.yml" step that installs tools runs on two tools
    Then it installed both with cargo at their tags, into the tools directory
    When the "job-rust-functional.yml" step that installs tools runs with cargo failing
    Then the step fails


  Scenario Outline: A job's apt packages come from the Actions cache, by pubactions' apt-install action
    When I read the workflows and actions pubrules ships
    Then every apt step of "<workflow>" installs its apt-packages input through pubactions' apt-install at one released commit, with the action's default of no recommended packages

    Examples:
      | workflow                  |
      | job-python-functional.yml |
      | job-python-browser.yml    |
      | job-node-test.yml         |
      | job-node-browser.yml      |
      | job-rust-functional.yml   |
      | job-service-tests.yml     |

  Scenario Outline: The cross job's linker and emulator come from the Actions cache, and the target's linker and runner stay set
    When I read the workflows and actions pubrules ships
    Then the cross job of "<workflow>" installs the packages its target step names through pubactions' apt-install at one released commit
    And for "s390x-unknown-linux-gnu" the target step of "<workflow>" names "gcc-s390x-linux-gnu libc6-dev-s390x-cross qemu-user" and sets CARGO_TARGET_S390X_UNKNOWN_LINUX_GNU_LINKER and CARGO_TARGET_S390X_UNKNOWN_LINUX_GNU_RUNNER

    Examples:
      | workflow           |
      | job-rust-cross.yml |

  Scenario: No workflow pubrules ships runs apt-get itself
    When I read the workflows and actions pubrules ships
    Then no step of pubrules' workflows runs apt-get

  @rule:repository.retries
  Rule: An install that fails is tried again, then from the mirror pubrules.json names, against the same hashes

  Scenario Outline: A setup that fails is tried again by pubactions' retry action
    When I read the workflows and actions pubrules ships
    Then every setup step of "<workflow>" runs its setup input through pubactions' retry at one released commit, with the action's tries and pause

    Examples:
      | workflow                  |
      | job-python-functional.yml |
      | job-python-browser.yml    |
      | job-service-tests.yml     |
      | job-node-test.yml         |
      | job-node-browser.yml      |

  Scenario: Every hash-locked install and every pip-audit in the reusable workflows is tried three times, the last pip-audit from the wheel mirror
    When I read the workflows and actions pubrules ships
    Then every step that installs tests/requirements.lock does it through tests/install-lock
    And every pip-audit is tried three times, each try after a failed one

  Scenario: tests/install-lock tries the lock three times, then once more with our release wheels from the mirror
    Given a lock that pins "pubrules" by a GitHub release URL and "pytest" from PyPI
    And pubrules.json's wheel mirror is "https://storage.example/wheels"
    When tests/install-lock runs with a pip that fails every install of a GitHub release URL
    Then pip was run 4 times, and the install passed
    And the last lock pinned "pubrules" at the mirror's address for its sha256, with its hash
    And the last lock left "pytest" as it was

  Scenario: With a PyPI mirror, tests/install-lock's last try takes the other packages from its simple index
    Given a lock that pins "pubrules" by a GitHub release URL and "pytest" from PyPI
    And pubrules.json's wheel mirror is "https://storage.example/wheels"
    And pubrules.json's PyPI mirror is "https://storage.example/pypi"
    When tests/install-lock runs with a pip that fails every install without an index of its own
    Then pip was run 4 times, and the install passed
    And the last install took its packages from "https://storage.example/pypi/simple/"
    And the last lock pinned "pubrules" at the mirror's address for its sha256, with its hash

  Scenario: Without a wheel mirror, tests/install-lock stops after three tries
    Given a lock that pins "pubrules" by a GitHub release URL and "pytest" from PyPI
    When tests/install-lock runs with a pip that fails every install of a GitHub release URL
    Then pip was run 3 times, and the install failed

  Scenario Outline: A wheel mirror that is not one https base stops sync with a message
    Given pubrules.json's mirror setting '<mirror>'
    When sync reads the mirror setting
    Then it is refused, saying "mirror is {"wheels": "https://host/path", "terraform": "https://host/path", "pypi": "https://host/path"}"

    Examples:
      | mirror                                          |
      | {"wheels": "http://storage.example/wheels"}    |
      | {"wheels": "https://storage.example/wheels/"}  |
      | {"wheels": 3}                                   |
      | {"npm": "https://storage.example/npm"}         |
      | {"pypi": "https://storage.example/pypi/"}      |
      | {"terraform": "https://storage.example/tf/"}   |
      | "https://storage.example/wheels"                |

  Scenario: The launcher runs pubrules from PyPI by name
    Given a scratch directory
    When pubrules renders the utility launcher for '{"kind": "utility"}'
    Then the file "pubrules" runs uvx on this pubrules from PyPI
    And the file "pubrules" does not include "fetch()"
    And the file "pubrules" does not include "releases/download"

  Scenario: With a wheel mirror, the launcher takes pubrules' wheel from the mirror when GitHub fails, checked against the lock's sha256
    Given pubrules.json's wheel mirror is "https://storage.example/wheels"
    And a lock that pins this pubrules by name with its hash
    When the launcher fetches pubrules with GitHub failing and the mirror giving "the wheel"
    Then uvx is given the cached wheel
    When the launcher fetches pubrules with GitHub failing and the mirror giving "another file"
    Then the launcher stops with "is not the wheel tests/requirements.lock pins"

  Scenario Outline: A Terraform init that fails is tried again, then once from pubrules.json's provider mirror, by pubactions' terraform-init action
    pubactions' terraform-init reads no pubrules.json: the step before it reads
    mirror.terraform from the caller's, and gives it as the action's mirror input.
    When I read the workflows and actions pubrules ships
    Then the "<workflow>" init step runs pubactions' terraform-init at one released commit in the terraform-dir input, with "-backend=false -input=false", the action's tries and pause, and the mirror the step before it read
    And the "<workflow>" mirror step gives "https://storage.example/terraform" for '{"kind": "service", "mirror": {"terraform": "https://storage.example/terraform"}}'
    And the "<workflow>" mirror step gives "" for '{"kind": "service"}'
    And the "<workflow>" mirror step gives "" for no pubrules.json

    Examples:
      | workflow                  |
      | job-service-terraform.yml |

  @rule:ci.actions-allowed
  Rule: Workflows use released actions at one commit, and the license check allows only the owner's own

  Scenario: pubrules' workflows use pubactions' actions at one released commit, and pubrules' own actions nowhere
    A reusable workflow runs in the caller's repository, where ./actions/ is
    the caller's own, so pubrules' workflows name the actions they use by
    pubactions' release commit, which the nightly moves. None uses an action of
    pubrules' own: a workflow pinned to pubrules at one release, using pubrules'
    actions at another, would tie the two releases together.
    When I read the workflows and actions pubrules ships
    Then every use of pubactions' actions in pubrules' workflows pins one commit, with its version
    And no workflow of pubrules' uses an action of pubrules' own, by its repository or by a local path

  Scenario: Without a list, the review leaves pubrules' and pubrel's workflows and actions out of the license check alone
    When I read the workflows and actions pubrules ships
    Then job-review.yml's license exceptions name every reusable workflow and action pubrules has, and pubrel's release workflow
    And job-review.yml sets no other input, so advisories apply to everything

  Scenario: sync lists the owner's workflows and actions the repository calls, for the review's license check
    Given a Node repository whose ci block is '{}'
    And a deploy workflow that calls integrations' scan, pubrules' cache action, actions/checkout and a local action
    When I run pubrules "sync"
    Then ".github/dependency-review-licenses.txt" lists "pkg:githubactions/Sustenaut/integrations/.github/workflows/scan.yml"
    And ".github/dependency-review-licenses.txt" lists "pkg:githubactions/Sustenaut/pubrules/actions/cache"
    And ".github/dependency-review-licenses.txt" lists "pkg:githubactions/Sustenaut/pubrules/.github/workflows/node-ci.yml"
    And ".github/dependency-review-licenses.txt" names neither actions/checkout nor the local action
    When I run pubrules "sync" "--check"
    Then the exit code is 0

  Scenario: Without the review job there is no list
    Given a Node repository whose ci block is '{"jobs": {"review": false}}'
    When I run pubrules "sync"
    Then the file ".github/dependency-review-licenses.txt" does not exist

  Scenario Outline: The review takes only the owner's purls from the list, and pubrules' and pubrel's without one
    When the "<workflow>" review exceptions step runs on a list holding another owner's purl
    Then it passes the owner's purls alone
    When the "<workflow>" review exceptions step runs without a list
    Then it passes pubrules' and pubrel's

    Examples:
      | workflow        |
      | job-review.yml  |

  @rule:ci.tool-pins
  Rule: A tool moves only to a release that can be trusted

  Scenario: pins moves a tool to the latest release of its git repository
    Given a Rust repository whose ci block is '{"tools": [{"crate": "some-cli", "git": "https://github.com/o/some-cli.git", "tag": "v1.2.3"}]}'
    And the latest release of "o/some-cli" is "v1.3.0"
    When I run pubrules "pins" "--no-lock"
    Then it succeeds
    And it prints "pubrules.json: ci.tools some-cli v1.2.3 -> v1.3.0"
    And the file "pubrules.json" includes "v1.3.0"
    And the file ".github/workflows/ci.yml" includes "v1.3.0"
    And the file ".github/workflows/ci.yml" does not include "v1.2.3"

  Scenario: pins leaves a tool already at its latest release
    Given a Rust repository whose ci block is '{"tools": [{"crate": "some-cli", "git": "https://github.com/o/some-cli", "tag": "v1.3.0"}]}'
    And the latest release of "o/some-cli" is "v1.3.0"
    When I run pubrules "pins" "--no-lock"
    Then it succeeds
    And the file "pubrules.json" includes "v1.3.0"
    And "pins" reported no tool moving

  Scenario Outline: pins leaves a tool whose latest release it cannot trust, and warns
    Given a Rust repository whose ci block is '{"tools": [{"crate": "some-cli", "git": "<git>", "tag": "v1.2.3"}]}'
    And the latest release of "o/some-cli" is "<latest>"
    When I run pubrules "pins" "--no-lock"
    Then it succeeds
    And stderr mentions "so some-cli stays at v1.2.3"
    And the file "pubrules.json" includes "v1.2.3"

    Examples:
      | git                                         | latest      |
      | https://github.com/o/missing      | v1.3.0      |
      | https://github.com/o/some-cli     | v1; rm -rf  |
      | https://git.example.eu/o/some-cli | v1.3.0      |

  Scenario Outline: A tool pubrules cannot install stops sync with a message
    Given a Rust repository whose ci block is '<ci>'
    When I run pubrules "sync"
    Then it fails
    And stderr mentions "<message>"

    Examples:
      | ci | message |
      | {"tools": "publet-cli"} | tools must be a list |
      | {"tools": ["publet-cli"]} | tools must list objects |
      | {"tools": [{"crate": "a", "git": "https://example.eu/a", "tag": "v1", "rev": "b"}]} | tools has no setting rev |
      | {"tools": [{"git": "https://example.eu/a", "tag": "v1"}]} | tools: crate must be a crate's name |
      | {"tools": [{"crate": "a b", "git": "https://example.eu/a", "tag": "v1"}]} | tools: crate must be a crate's name |
      | {"tools": [{"crate": "a", "tag": "v1"}]} | tools: git must be the git repository's https:// address |
      | {"tools": [{"crate": "a", "git": "http://example.eu/a", "tag": "v1"}]} | tools: git must be the git repository's https:// address |
      | {"tools": [{"crate": "a", "git": "https://example.eu/a; rm", "tag": "v1"}]} | tools: git must be the git repository's https:// address |
      | {"tools": [{"crate": "a", "git": "https://example.eu/a"}]} | tools: tag must be a tag of that repository |
      | {"tools": [{"crate": "a", "git": "https://example.eu/a", "tag": "-v1"}]} | tools: tag must be a tag of that repository |
      | {"tools": [{"crate": "a", "git": "https://example.eu/a", "tag": "v1"}, {"crate": "a", "git": "https://example.eu/b", "tag": "v1"}]} | tools lists a crate twice |

  Scenario: tools is for a Rust repository
    Given a Node repository whose ci block is '{"tools": [{"crate": "a", "git": "https://example.eu/a", "tag": "v1"}]}'
    When I run pubrules "sync"
    Then it fails
    And stderr mentions "tools is for a Rust repository's functional job"

  @rule:ci.sound-block
  Rule: A ci setting pubrules cannot use stops sync, and each job gets only the inputs it takes

  Scenario Outline: A ci setting pubrules cannot use stops sync with a message
    Given a Node repository whose ci block is '<ci>'
    When I run pubrules "sync"
    Then it fails
    And stderr mentions "<message>"

    Examples:
      | ci                                         | message                                         |
      | {"with": {"tests": "npm test"}}            | with gives tests, which no node job takes       |
      | {"with": {"lint": "make lint"}}            | with gives lint, which no node job takes        |
      | {"events": ["weekly"]}                     | events must list some of pr, queue, main, nightly |
      | {"events": ["queue", "main"]}              | events lists queue without pr                   |
      | {"jobs": {"lint": false}}                  | jobs names lint, which node has not             |
      | {"jobs": {"sonar": {"when": "always"}}}    | jobs.sonar must be false or                     |
      | {"language": "go"}                         | language must be one of node, python            |
      | {"matrix": {}}                             | block has no setting matrix                     |
      | {"cron": "daily"}                          | cron must be a schedule of five fields          |
      | {"release": {"pubrel": "latest"}}          | release.pubrel must be a version                |
      | {"release": {"pubrel": "0.13.0", "engine": "http://engine.example"}} | release.engine must be an https address, or false |
      | {"release": {"pubrel": "0.13.0", "engine": true}} | release.engine must be an https address, or false |
      | {"release": {"pubrel": "0.13.0", "app-environment": "release-app"}} | beside an engine |
      | {"release": {"pubrel": "0.13.0", "engine": "https://e.example", "app-environment": ""}} | release.app-environment must be an environment's name |
      | {"release": {"uses": "remote"}}            | release.uses can only be "local"                |
      | {"release": {"uses": "local", "pubrel": "0.5.4"}} | and then names no pubrel                 |

  Scenario Outline: A setting another kind's CI cannot use stops sync with a message
    Given a <kind> repository whose ci block is '<ci>'
    When I run pubrules "sync"
    Then it fails
    And stderr mentions "<message>"

    Examples:
      | kind    | ci                          | message                                   |
      | service | {"release": true}           | release is not for a service              |
      | service | {"with": {"browser-test": "x"}} | with gives browser-test, which no service job takes |
      | content | {"release": true}           | release is not for a content repository, which pubrules neither releases nor deploys |
      | content | {"with": {"terraform-dir": "."}} | with gives terraform-dir, which no content job takes |
      | content | {"with": {"lint": "make lint"}} | with gives lint, which no content job takes |
      | content | {"language": "python"}      | language is for a utility                 |
      | Rust    | {"language": "node"}        | language is for a utility                 |

  Scenario Outline: The job table passes each job exactly the inputs its workflow takes
    When I read the job table for "<language>"
    Then every job's inputs are the ones its workflow declares
    And every job's workflow is pinned and well-formed

    Examples:
      | language |
      | node     |
      | python   |
      | rust     |
      | service  |
      | content  |

  @rule:ci.pins
  Rule: A workflow is pinned to the commit of its release's tag where that can be read, with the version beside it, and else by tag

  Scenario: A released pubrules pins every job to its tag's commit, with the version in a comment
    Given a Node repository whose ci block is '{}'
    And pubrules is a release whose tag names "0f3574a72707a46bae149d3ed7a4644b4837795a"
    And pubrel's repository tags "v0.7.0"
    When I run pubrules "sync"
    Then it succeeds
    And ".github/workflows/ci.yml" pins pubrules' workflows to "0f3574a72707a46bae149d3ed7a4644b4837795a"
    And ".github/workflows/ci.yml" pins pubrules once
    And ".github/workflows/ci.yml" pins pubrel's release workflow to the commit of "v0.7.0"
    When I run pubrules "sync" "--check"
    Then it succeeds

  Scenario: A source tree, with no release commit, pins pubrules' entry by tag
    Given a Node repository whose ci block is '{}'
    When I run pubrules "sync"
    Then it succeeds
    And the file ".github/workflows/ci.yml" includes "node-ci.yml@v"

  Scenario: pubrel's release workflow is pinned to the commit its tag names, and checked offline
    Given a Node repository whose ci block is '{"release": {"pubrel": "0.5.4"}}'
    And pubrel's repository tags "v0.5.4"
    When I run pubrules "sync"
    Then it succeeds
    And ".github/workflows/ci.yml" pins pubrel's release workflow to the commit of "v0.5.4"
    When pubrel's repository cannot be reached
    And I run pubrules "sync" "--check"
    Then it succeeds

  Scenario: Without pubrel's tags, its release workflow is pinned by tag, with a warning
    Given a Node repository whose ci block is '{"release": {"pubrel": "0.5.4"}}'
    When I run pubrules "sync"
    Then it succeeds
    And stderr mentions "could not read the commit of v0.5.4"
    And the file ".github/workflows/ci.yml" includes "release.yml@v0.5.4"

  Scenario Outline: Every reader takes a pin by commit, and the older pin by tag, under any owner
    When every pin reader reads "<line>"
    Then <readers> read owner "<owner>", version "<version>" and commit "<commit>"

    Examples:
      | line                                                                                                        | readers                       | owner     | version | commit                                   |
      | uses: example-org/pubrules/.github/workflows/rust-ci.yml@0f3574a72707a46bae149d3ed7a4644b4837795a # v0.15.2       | conform, bump, nightly        | example-org   | 0.15.2  | 0f3574a72707a46bae149d3ed7a4644b4837795a |
      | uses: example-org/pubrules/.github/workflows/rust-ci.yml@v0.15.1                                                  | conform, bump, nightly        | example-org   | 0.15.1  | none                                     |
      | uses: example-org/pubrules/.github/workflows/job-rust-test.yml@0f3574a72707a46bae149d3ed7a4644b4837795a # v0.15.2 | conform                       | example-org   | 0.15.2  | 0f3574a72707a46bae149d3ed7a4644b4837795a |
      | uses: example-org/pubrel/.github/workflows/release.yml@1a49eb98c9647c1b60073d55b9ca0daf3eeee5c0 # v0.5.4        | release                       | example-org   | 0.5.4   | 1a49eb98c9647c1b60073d55b9ca0daf3eeee5c0 |
      | uses: example-org/pubrel/.github/workflows/release.yml@v0.5.4                                                   | release                       | example-org   | 0.5.4   | none                                     |
      | uses: sustenaut/pubrules/.github/workflows/rust-ci.yml@0f3574a72707a46bae149d3ed7a4644b4837795a # v0.16.0     | conform, bump, nightly        | sustenaut | 0.16.0  | 0f3574a72707a46bae149d3ed7a4644b4837795a |
      | uses: Sustenaut/pubrules/.github/workflows/job-rust-test.yml@v0.16.0                                          | conform                       | Sustenaut | 0.16.0  | none                                     |
      | uses: sustenaut/pubrel/.github/workflows/release.yml@1a49eb98c9647c1b60073d55b9ca0daf3eeee5c0 # v0.5.5      | release                       | sustenaut | 0.5.5   | 1a49eb98c9647c1b60073d55b9ca0daf3eeee5c0 |

  @rule:ci.workflows-owner
  Rule: One setting names who owns the shared workflows

  Scenario: workflows_owner moves every pubrules and pubrel workflow to another owner
    Given a Node repository whose ci block is '{}'
    And pubrules is a release whose tag names "0f3574a72707a46bae149d3ed7a4644b4837795a"
    When I run pubrules "sync"
    And pubrules.json names the workflows owner "sustenaut"
    And I run pubrules "sync" "--check"
    Then it fails
    When I run pubrules "sync"
    Then it succeeds
    And every pubrules and pubrel workflow ".github/workflows/ci.yml" calls is "sustenaut"'s
    And the file ".github/workflows/ci.yml" includes "sustenaut/pubrules/.github/workflows/node-ci.yml@0f3574a72707a46bae149d3ed7a4644b4837795a # v"
    When I run pubrules "sync" "--check"
    Then it succeeds

  Scenario: Without workflows_owner, pubrules and pubrel are Sustenaut's, where they moved
    Given a Node repository whose ci block is '{}'
    When I run pubrules "sync"
    Then it succeeds
    And every pubrules and pubrel workflow ".github/workflows/ci.yml" calls is "Sustenaut"'s

  Scenario: sync moves workflows written for the old owner to Sustenaut's
    Given a Node repository whose ci block is '{}'
    And pubrules.json names the workflows owner "example-org"
    When I run pubrules "sync"
    Then every pubrules and pubrel workflow ".github/workflows/ci.yml" calls is "example-org"'s
    When pubrules.json names the workflows owner "Sustenaut"
    And I run pubrules "sync" "--check"
    Then it fails
    When I run pubrules "sync"
    Then every pubrules and pubrel workflow ".github/workflows/ci.yml" calls is "Sustenaut"'s

  Scenario Outline: A workflows_owner that is not a GitHub owner stops sync
    Given a Node repository whose ci block is '{}'
    And pubrules.json names the workflows owner "<owner>"
    When I run pubrules "sync"
    Then it fails
    And stderr mentions "workflows_owner must be a GitHub owner"

    Examples:
      | owner         |
      | example-org/x  |
      | -example-org   |
      | ["example-org"] |

  @rule:ci.stale-pins
  Rule: A pubrules pin of another release or commit fails the check until it is moved

  Scenario Outline: sync --check fails on a pubrules action pinned to another pubrules or commit
    Given a Node repository whose ci block is '{}'
    And pubrules is a release whose tag names "0f3574a72707a46bae149d3ed7a4644b4837795a"
    And the workflow "deploy.yml" uses "<owner>"'s pubrules action "cache" at "<pin>"
    When I run pubrules "sync"
    Then it succeeds
    When I run pubrules "sync" "--check"
    Then it fails
    And stderr mentions "<message>"

    Examples:
      | owner     | pin            | message                                           |
      | Sustenaut | another pubrules | cache@v0.0.1 is not pubrules                        |
      | example-org   | another pubrules | cache@v0.0.1 is not pubrules                        |
      | Sustenaut | another commit | cache@1a49eb98c9647c1b60073d55b9ca0daf3eeee5c0 is not the commit |

  Scenario Outline: sync --check fails on a hand-written call of a pubrules workflow at another pubrules
    Given a service repository whose ci block is '{}'
    And pubrules is a release whose tag names "0f3574a72707a46bae149d3ed7a4644b4837795a"
    When I run pubrules "sync"
    Then it succeeds
    Given the workflow "ci-extra.yml" calls "<owner>"'s pubrules workflow "service-ci.yml" at "<pin>"
    When I run pubrules "sync" "--check"
    Then it fails
    And stderr mentions "<message>"

    Examples:
      | owner     | pin            | message                                                 |
      | Sustenaut | another pubrules | ci-extra.yml: service-ci.yml@v0.0.1 is not pubrules       |
      | example-org   | another pubrules | ci-extra.yml: service-ci.yml@v0.0.1 is not pubrules       |
      | Sustenaut | another commit | service-ci.yml@1a49eb98c9647c1b60073d55b9ca0daf3eeee5c0 is not the commit |

  Scenario: A stale hand-written service-ci.yml pin fails sync --check until it is moved, then passes
    Given a service repository whose ci block is '{}'
    And pubrules is a release whose tag names "0f3574a72707a46bae149d3ed7a4644b4837795a"
    And the workflow "ci-extra.yml" calls "Sustenaut"'s pubrules workflow "service-ci.yml" at "another pubrules"
    When I run pubrules "sync"
    And I run pubrules "sync" "--check"
    Then it fails
    When I run pubrules "pins" "--pubrel" "0.5.3" "--no-lock"
    And I run pubrules "sync" "--check"
    Then it succeeds
    And ".github/workflows/ci-extra.yml" calls "Sustenaut"'s pubrules workflow "service-ci.yml" at "this pubrules' commit"

  Scenario: A stale pubrules action pin fails sync --check until it is moved, then passes
    Given a Node repository whose ci block is '{}'
    And pubrules is a release whose tag names "0f3574a72707a46bae149d3ed7a4644b4837795a"
    And the workflow "deploy.yml" uses "example-org"'s pubrules action "cache" at "another pubrules"
    When I run pubrules "sync"
    Then it succeeds
    When I run pubrules "sync" "--check"
    Then it fails
    When I run pubrules "pins" "--pubrel" "0.5.3" "--no-lock"
    And I run pubrules "sync"
    And I run pubrules "sync" "--check"
    Then it succeeds
    And ".github/workflows/deploy.yml" uses "Sustenaut"'s pubrules action "cache" at "this pubrules' commit"

  Scenario Outline: sync --check takes this pubrules' pin of an action, and reports one with no version
    Given a Node repository whose ci block is '{}'
    And pubrules is a release whose tag names "0f3574a72707a46bae149d3ed7a4644b4837795a"
    And the workflow "deploy.yml" uses "Sustenaut"'s pubrules action "cache" at "<pin>"
    When I run pubrules "sync"
    Then it succeeds
    When I run pubrules "sync" "--check"
    Then it succeeds
    And stderr <reports>

    Examples:
      | pin                  | reports                                                    |
      | this pubrules' commit | does not mention "cache@"                                  |
      | this pubrules' tag    | does not mention "cache@"                                  |
      | main                 | mentions "Sustenaut/pubrules/actions/cache@main names no pubrules version" |

  Scenario: sync --check fails on a pubrules action this pubrules does not ship, and pins leaves it where it is
    Given a Node repository whose ci block is '{}'
    And pubrules is a release whose tag names "0f3574a72707a46bae149d3ed7a4644b4837795a"
    And the workflow "deploy.yml" uses "Sustenaut"'s pubrules action "deploy-ssh" at "another pubrules"
    When I run pubrules "sync"
    And I run pubrules "sync" "--check"
    Then it fails
    And stderr mentions "deploy.yml: pubrules"
    And stderr mentions "has no actions/deploy-ssh; it moved out of pubrules"
    When I run pubrules "pins" "--pubrel" "0.5.3" "--no-lock"
    Then it prints "deploy.yml: actions/deploy-ssh stays at pubrules 0.0.1"
    And ".github/workflows/deploy.yml" uses "Sustenaut"'s pubrules action "deploy-ssh" at "another pubrules"

  Scenario: sync --check fails on a pubrules Terraform module, which pubrules no longer ships
    Given a Node repository whose ci block is '{}'
    And a file "infra/main.tf" holding "module "dns" { source = "github.com/Sustenaut/pubrules//terraform/hosting?ref=v0.24.4" }"
    When I run pubrules "sync"
    And I run pubrules "sync" "--check"
    Then it fails
    And stderr mentions "infra/main.tf: pubrules"
    And stderr mentions "has no terraform/hosting; it moved out of pubrules"

  @rule:ci.site-check
  Rule: A repository that deploys a site has it checked on pull requests, built as its deploy builds it

  Scenario: A repository that deploys with deploy-static has its site checked on pull requests
    Given a Node repository whose ci block is '{}'
    And the workflow "deploy.yml" deploys "public" with deploy-static
    When I run pubrules "sync"
    Then it succeeds
    And ci checks the site in "public" after running "nothing", deploying nothing, on pull requests and in the merge queue

  Scenario Outline: The site block names the pull request's build, the directory and the address
    Given a Node repository whose ci block is '{}'
    And the workflow "deploy.yml" deploys "public" with deploy-static
    And pubrules.json's site block is '<site>'
    When I run pubrules "sync"
    Then it succeeds
    And ci checks the site in "<folder>" after running "<build>", deploying nothing, on pull requests and in the merge queue

    Examples:
      | site                                                                   | folder | build       |
      | {"pr_build": "make sample", "build": "make site", "check_dir": "site"} | site   | make sample |
      | {"build": "make site"}                                                 | public | make site   |
      | {"check_dir": "site"}                                                  | site   | nothing     |

  Scenario: A site block gives the site check its address
    Given a Node repository whose ci block is '{}'
    And the workflow "deploy.yml" deploys "public" with deploy-static
    And pubrules.json's site block is '{"check_dir": "public", "url": "https://example.eu/"}'
    When I run pubrules "sync"
    Then it succeeds
    And ci checks the site in "public" after running "nothing", deploying nothing, on pull requests and in the merge queue
    And ci's site check is given "site-url" "https://example.eu/"

  Scenario: A site block without a deploy workflow stops sync: the check runs the deploy's own deploy-static
    Given a Node repository whose ci block is '{}'
    And pubrules.json's site block is '{"check_dir": "public"}'
    When I run pubrules "sync"
    Then it fails
    And stderr mentions "no workflow of the repository's own uses deploy-static"

  Scenario: A repository that deploys no site has no site job
    Given a Node repository whose ci block is '{}'
    When I run pubrules "sync"
    Then it succeeds
    And ci has no site job

  Scenario Outline: A site setting pubrules cannot use stops sync with a message
    Given a Node repository whose ci block is '{}'
    And pubrules.json's site block is '<site>'
    When I run pubrules "sync"
    Then it fails
    And stderr mentions "<message>"

    Examples:
      | site                                       | message                                         |
      | {"check_dir": "public", "deploy": "x"}     | site block has no setting deploy                |
      | {"check_dir": 3}                           | check_dir must be one line of text              |
      | {"check_dir": "../out"}                    | check_dir must be a directory inside            |
      | {"check_dir": "public", "url": "http://x"} | url must be the site's https:// address         |
      | {"pr_build": "make sample"}                | site block needs check_dir                      |
      | ["public"]                                 | site block must be an object                    |

  Scenario: The nightly moves the pubrel a ci block names, through pubrules.json
    Given a Node repository whose ci block is '{"release": {"pubrel": "0.5.1"}}'
    When I run pubrules "sync"
    And I run pubrules "pins" "--pubrel" "0.5.3" "--no-lock"
    Then it succeeds
    And it prints "pubrules.json: ci.release.pubrel 0.5.1 -> 0.5.3"
    And ci calls pubrel's release workflow at "0.5.3" with "pubrel-version" "v0.5.3"
    When I run pubrules "sync" "--check"
    Then it succeeds

  @rule:ci.declared-tokens
  Rule: The tokens the generated jobs use are declared in integrations.json, and only those

  Scenario: sync declares the sonar job's token where the repository lists its integrations
    Given a Node repository whose ci block is '{}'
    And a file "integrations.json" holding "{"uses": [{"plugin": "github.app-token", "paths": ["a.yml"], "mode": "required"}]}"
    When I run pubrules "sync" "--check"
    Then it fails
    And stderr mentions "integrations.json doesn't declare what the files pubrules writes use"
    When I run pubrules "sync"
    Then the file "integrations.json" includes ""plugin": "sonarcloud.scan""
    And the file "integrations.json" includes "".github/workflows/ci.yml""
    And the file "integrations.json" includes ""plugin": "github.app-token""
    When I run pubrules "sync" "--check"
    Then it succeeds

  Scenario: sync declares the release app's token on ci.yml where the per-event workflows had it
    The scan wants every workflow that passes on an app's secrets under github.app-token:
    ci.yml passes RELEASE_APP_ID and RELEASE_APP_KEY to pubrel's release workflow, as
    main.yml and pr.yml did. A use only the removed workflows had goes with them.
    Given a Node repository whose ci block is '{"release": {"pubrel": "0.9.0"}, "jobs": {"sonar": false}}'
    And the per-event workflows "pr.yml, main.yml" an earlier pubrules wrote
    And a file "integrations.json" holding "{"uses": [{"plugin": "github.app-token", "paths": [".github/workflows/main.yml", ".github/workflows/pr.yml"], "mode": "required"}, {"plugin": "example.gone", "paths": [".github/workflows/pr.yml"], "mode": "required"}]}"
    When I run pubrules "sync"
    Then it succeeds
    And the file "integrations.json" includes ""plugin": "github.app-token""
    And the file "integrations.json" includes "".github/workflows/ci.yml""
    And the file "integrations.json" does not include "main.yml"
    And the file "integrations.json" does not include "example.gone"
    When I run pubrules "sync" "--check"
    Then it succeeds

  Scenario: A token already declared, by name or pattern, leaves integrations.json alone
    Given a Node repository whose ci block is '{}'
    And a file "integrations.json" holding "{"uses": [{"plugin": "sonarcloud.read", "paths": [".github/workflows/*.yml"], "mode": "required"}]}"
    When I run pubrules "sync"
    Then the file "integrations.json" does not include "sonarcloud.scan"

  Scenario: A repository with no integrations.json gets none
    Given a Node repository whose ci block is '{}'
    When I run pubrules "sync"
    Then the file "integrations.json" does not exist

  Scenario: Without the sonar job, nothing is declared
    Given a Node repository whose ci block is '{"jobs": {"sonar": false}}'
    And a file "integrations.json" holding "{"uses": []}"
    When I run pubrules "sync"
    Then the file "integrations.json" does not include "sonarcloud"

  # The checks a ruleset requires are only passed if something reports them
  # on the commit it waits on: the merge queue's, or with no queue the pull
  # request's. sync holds pubrules.json's protect.checks to what the
  # repository's workflows report there. (The second sync writes what the
  # first one's tests/ directory changes.)

  @rule:ci.required-checks
  Rule: A required check is one the merge queue reports, else the queue would wait forever

  Scenario Outline: sync --check takes the checks the generated CI reports in the merge queue
    Given a <language> repository whose ci block is '<ci>'
    And pubrules.json's protect block is {"checks": [<checks>], "release_app": 5925482}
    When I run pubrules "sync"
    And I run pubrules "sync"
    And I run pubrules "sync" "--check"
    Then it prints "in step with pubrules"
    And stderr does not mention "protect.checks"

    Examples:
      | language | ci              | checks                             |
      | Python   | {"release": {}} | "ci / passed", "release / release" |
      | Node     | {}              | "ci / passed"                      |
      | Rust     | {"release": {}} | "ci / passed", "release / release" |
      | service  | {}              | "ci / passed"                      |

  Scenario Outline: sync --check refuses SonarCloud Code Analysis where the merge queue skips the scan
    Given a <language> repository whose ci block is '{}'
    And pubrules.json's protect block is {"checks": ["ci / passed", "SonarCloud Code Analysis"], "release_app": 5925482}
    When I run pubrules "sync"
    And I run pubrules "sync"
    And I run pubrules "sync" "--check"
    Then it fails
    And stderr mentions "protect.checks: SonarCloud Code Analysis: no workflow scans with SonarQube Cloud on every merge_group run"
    And stderr mentions "so drop it from protect.checks"

    Examples:
      | language |
      | Python   |
      | Node     |
      | service  |

  Scenario: sync --check refuses SonarCloud Code Analysis for a crate too, whose queue never scans
    Given a Rust repository whose ci block is '{}'
    And pubrules.json's protect block is {"checks": ["ci / passed", "SonarCloud Code Analysis"], "release_app": 5925482}
    When I run pubrules "sync"
    And I run pubrules "sync"
    And I run pubrules "sync" "--check"
    Then it fails
    And stderr mentions "protect.checks: SonarCloud Code Analysis: no workflow scans with SonarQube Cloud on every merge_group run"

  Scenario Outline: No workflow sync writes scans in the merge queue, which SonarQube Cloud refuses
    Given a <language> repository whose ci block is '{}'
    When I run pubrules "sync"
    Then no workflow that runs in the merge queue scans there

    Examples:
      | language |
      | Node     |
      | Python   |
      | Rust     |
      | service  |

  Scenario: sync --check takes SonarCloud Code Analysis with no merge queue, where the pull request's run scans
    Given a Python repository whose ci block is '{}'
    And pubrules.json's protect block is {"checks": ["ci / passed", "SonarCloud Code Analysis"], "queue": false, "release_app": 5925482}
    When I run pubrules "sync"
    And I run pubrules "sync"
    And I run pubrules "sync" "--check"
    Then it succeeds

  Scenario: sync --check refuses a check no workflow reports
    Given a Python repository whose ci block is '{}'
    And pubrules.json's protect block is {"checks": ["ci / passed", "build"], "release_app": 5925482}
    When I run pubrules "sync"
    Then it fails
    And stderr mentions "protect.checks: build: no workflow that runs on merge_group reports it, so the merge queue would wait for it forever"
    When I run pubrules "sync" "--check"
    Then it fails

  Scenario: sync --check takes a hand-written workflow's check when it runs in the merge queue
    Given a Python repository whose ci block is '{}'
    And pubrules.json's protect block is {"checks": ["ci / passed", "hosting / passed"], "release_app": 5925482}
    And the workflow "hosting.yml" has the job "hosting / passed" on "pull_request, merge_group"
    When I run pubrules "sync"
    And I run pubrules "sync"
    And I run pubrules "sync" "--check"
    Then it succeeds

  Scenario: sync --check refuses a hand-written workflow's check when it does not run in the merge queue
    Given a Python repository whose ci block is '{}'
    And pubrules.json's protect block is {"checks": ["ci / passed", "hosting / passed"], "release_app": 5925482}
    And the workflow "hosting.yml" has the job "hosting / passed" on "pull_request"
    When I run pubrules "sync"
    And I run pubrules "sync"
    And I run pubrules "sync" "--check"
    Then it fails
    And stderr mentions "hosting / passed: no workflow that runs on merge_group reports it"

  Scenario: sync --check takes a check under the prefix of a job that calls a reusable workflow
    Given a Python repository whose ci block is '{}'
    And pubrules.json's protect block is {"checks": ["ci / passed", "integrations / scan"], "release_app": 5925482}
    And the workflow "integrations.yml" calls "example-org/integrations/.github/workflows/scan.yml@v1" as "integrations" on "pull_request, merge_group"
    When I run pubrules "sync"
    And I run pubrules "sync"
    And I run pubrules "sync" "--check"
    Then it succeeds

  @rule:ci.runners
  Rule: The ci block alone decides which runner a job is on

  Scenario: Without runs-on no job is given a runner, and each runs on ubuntu-latest
    Given a Node repository whose ci block is '{}'
    When I run pubrules "sync"
    Then it succeeds
    And the plan gives no job a runner, so each runs on ubuntu-latest

  Scenario Outline: A runs-on label runs every job on those runners
    Given a <language> repository whose ci block is '{"runs-on": "my-runners"}'
    When I run pubrules "sync"
    Then it succeeds
    And the plan runs every job but <exempt> on "my-runners"

    Examples:
      | language | exempt                |
      | Node     | none                  |
      | Python   | none                  |
      | Rust     | test                  |
      | service  | none                  |

  Scenario: The release job takes runs-on only from the pubrel whose release workflow has it
    Given a Node repository whose ci block is '{"runs-on": {"default": "my-runners", "release": "release-runners"}, "release": {"pubrel": "0.6.2"}}'
    When I run pubrules "sync"
    Then it succeeds
    And ci's release is given no runner
    And the plan runs the "test" job on "my-runners"

  Scenario: runs-on by job places each job, the rest on the default
    Given a Node repository whose ci block is '{"runs-on": {"default": "my-runners", "review": "ubuntu-latest", "passed": "other-runners"}}'
    When I run pubrules "sync"
    Then it succeeds
    And the plan runs the "test" job on "my-runners"
    And the plan runs the "tested" job on "my-runners"
    And the plan runs the "review" job on "ubuntu-latest"
    And the plan runs the "passed" job on "other-runners"

  Scenario: runs-on by job without a default leaves the other jobs on ubuntu-latest
    Given a Node repository whose ci block is '{"runs-on": {"test": "my-runners"}}'
    When I run pubrules "sync"
    Then it succeeds
    And the plan runs the "test" job on "my-runners"
    And the plan gives the "audit" job no runner
    And the plan gives the "passed" job no runner

  Scenario Outline: A runs-on that is not runner labels stops sync, saying what it takes
    Given a <language> repository whose ci block is '{"runs-on": <runs-on>}'
    When I run pubrules "sync"
    Then it fails
    And stderr mentions "<says>"

    Examples:
      | language | runs-on                         | says                                      |
      | Node     | ""                              | runs-on.default must be a runner label    |
      | Node     | 3                               | runs-on must be a runner label            |
      | Node     | {}                              | runs-on must be a runner label            |
      | Node     | ["my-runners"]                  | runs-on must be a runner label            |
      | Node     | "my runners"                    | runs-on.default must be a runner label    |
      | Node     | {"test": 3}                     | runs-on.test must be a runner label       |
      | Node     | {"gates": "my-runners"}         | runs-on names gates; it takes default     |
      | Rust     | {"test": "my-runners"}          | whose runners its os-matrix input gives   |

  # CI_RUNS_ON, an organization's or the repository's variable, moves the jobs
  # on runs-on's default when the run starts, among GitHub's runners and the
  # labels runs-on names; a job runs-on names itself stays where it is.

  Scenario: The plan lets CI_RUNS_ON move the jobs on the default, among the labels it allows
    Given a Node repository whose ci block is '{"runs-on": {"default": "my-runners", "test": "my-runners", "review": "big-runners"}}'
    When I run pubrules "sync"
    Then it succeeds
    And the plan lets CI_RUNS_ON move "tested", "audit" and "passed" among "big-runners, my-runners, ubuntu-latest"
    And the plan does not let CI_RUNS_ON move "test" or "review"

  Scenario: Without a default nothing follows CI_RUNS_ON
    Given a Node repository whose ci block is '{"runs-on": {"test": "my-runners"}}'
    When I run pubrules "sync"
    Then it succeeds
    And the plan lets CI_RUNS_ON move no job

  Scenario Outline: CI_RUNS_ON puts a job on the default where its value is not one runs-on allows
    Given a Node repository whose ci block is '{"runs-on": "my-runners"}'
    When I run pubrules "sync"
    And the "audit" job starts with CI_RUNS_ON "<value>"
    Then the job runs on "<runner>"

    Examples:
      | value         | runner        |
      | ubuntu-latest | ubuntu-latest |
      | my-runners    | my-runners    |
      | ubuntu-lastest| my-runners    |
      |               | my-runners    |

  @rule:ci.runner-labels
  Rule: A hand-written workflow names no runner of the owner's literally, unless it is marked pinned

  Scenario: A workflow of the repository's own that names the default label literally fails the check
    Given a Node repository whose ci block is '{"runs-on": "my-runners"}'
    And the repository's own workflow "deploy.yml" runs on "my-runners"
    When I run pubrules "sync"
    And I run pubrules "sync" "--check"
    Then it fails
    And stderr mentions "deploy.yml:4 runs on my-runners literally, so CI_RUNS_ON cannot move it"

  Scenario: A runner of the owner's named literally fails the check without a runs-on too, and GitHub's pass
    Given a Node repository whose ci block is '{}'
    And the repository's own workflow "deploy.yml" runs on "their-runners"
    And the repository's own workflow "docs.yml" runs on "ubuntu-24.04"
    When I run pubrules "sync"
    And I run pubrules "sync" "--check"
    Then it fails
    And stderr mentions "deploy.yml:4 runs on their-runners literally"
    And stderr mentions "contains(fromJSON('["their-runners","ubuntu-latest"]'), vars.CI_RUNS_ON) && vars.CI_RUNS_ON || 'their-runners'"
    And stderr does not mention "docs.yml"

  Scenario Outline: A runner of the owner's fails the check in every form runs-on takes: <form>
    Given a Node repository whose ci block is '{"runs-on": "my-runners"}'
    And the repository's own workflow "deploy.yml" has the job "deploy" whose runs-on is written as:
      """
      <written>
      """
    When I run pubrules "sync"
    And I run pubrules "sync" "--check"
    Then it fails
    And stderr mentions "deploy.yml:<line> runs on <named> literally"

    Examples:
      | form                    | written                                         | named                  | line |
      | a flow list             | runs-on: [my-runners, linux]                    | my-runners, linux      | 4    |
      | a flow group            | runs-on: { group: private }                     | group private          | 4    |
      | a group with labels     | runs-on: { group: private, labels: [my-runners] } | group private, my-runners | 4    |
      | a block list            | runs-on:\n      - my-runners\n      - linux        | my-runners, linux      | 4    |
      | a block group           | runs-on:\n      group: private                   | group private          | 4    |
      | a quoted label          | runs-on: "my-runners"                           | my-runners             | 4    |
      | a reusable call's input | uses: o/r/.github/workflows/x.yml@v1\n    with: { runs-on: my-runners, other: x } | my-runners | 5    |

  Scenario Outline: An expression or GitHub's runners pass the check: <form>
    Given a Node repository whose ci block is '{"runs-on": "my-runners"}'
    And the repository's own workflow "deploy.yml" has the job "deploy" whose runs-on is written as:
      """
      <written>
      """
    When I run pubrules "sync"
    And I run pubrules "sync" "--check"
    Then it succeeds

    Examples:
      | form              | written                                              |
      | an expression     | runs-on: ${{ vars.CI_RUNS_ON \|\| 'my-runners' }}     |
      | a macOS runner    | runs-on: macos-latest                                |
      | a pinned GitHub runner | runs-on: ubuntu-latest # pinned                 |
      | a call given one  | uses: o/r/.github/workflows/x.yml@v1\n    with: { runs-on: "${{ vars.CI_RUNS_ON }}" } |
      | a pinned call     | uses: o/r/.github/workflows/x.yml@v1 # pinned        |
      | a call of its own workflow | uses: ./.github/workflows/x.yml             |
      | a pinned group    | runs-on: { group: private } # pinned                 |
      | a pinned block    | runs-on: # pinned\n      - my-runners                |

  Scenario Outline: With a default, a job CI_RUNS_ON cannot move off GitHub's runners fails the check: <form>
    Given a Node repository whose ci block is '{"runs-on": "my-runners"}'
    And the repository's own workflow "deploy.yml" has the job "deploy" whose runs-on is written as:
      """
      <written>
      """
    When I run pubrules "sync"
    And I run pubrules "sync" "--check"
    Then it fails
    And stderr mentions "<said>, so CI_RUNS_ON cannot move it"
    And stderr mentions "`runs-on: ${{ contains(fromJSON('["my-runners","ubuntu-latest"]'), vars.CI_RUNS_ON) && vars.CI_RUNS_ON || 'my-runners' }}`"

    Examples:
      | form                       | written                                               | said                                                             |
      | GitHub's runner            | runs-on: ubuntu-latest                                | deploy.yml:4 runs on ubuntu-latest literally                     |
      | a list                     | runs-on: [ubuntu-24.04]                               | deploy.yml:4 runs on ubuntu-24.04 literally                      |
      | a call given no runs-on    | uses: o/r/.github/workflows/x.yml@v1\n    with: { other: x } | deploy.yml:3 job deploy calls o/r/.github/workflows/x.yml with no runs-on |
      | a call given nothing       | uses: o/r/.github/workflows/x.yml@v1                  | deploy.yml:3 job deploy calls o/r/.github/workflows/x.yml with no runs-on |

  Scenario: A workflow that is no YAML is passed over by the check for calls
    Given a Node repository whose ci block is '{"runs-on": "my-runners"}'
    And the repository's own workflow "deploy.yml" has the job "deploy" whose runs-on is written as:
      """
      uses: [o/r/.github/workflows/x.yml@v1
      """
    When I look for the runners its workflows name literally
    Then none is found

  Scenario: Without a default, as public repositories have none, GitHub's runners and calls pass
    Given a Node repository whose ci block is '{}'
    And the repository's own workflow "deploy.yml" has the job "deploy" whose runs-on is written as:
      """
      uses: o/r/.github/workflows/x.yml@v1
      """
    When I run pubrules "sync"
    And I run pubrules "sync" "--check"
    Then it succeeds

  Scenario: A literal label marked pinned stays, and passes the check
    Given a Node repository whose ci block is '{"runs-on": "my-runners"}'
    And the repository's own workflow "deploy.yml" runs on "my-runners # pinned"
    When I run pubrules "sync"
    And I run pubrules "sync" "--check"
    Then it succeeds

  Scenario: Every reusable workflow a job calls takes its runner as an input
    When I read the workflows and actions pubrules ships
    Then every job workflow pubrules calls, but Rust's test, takes runs-on, ubuntu-latest by default
    And every entry gives each job but Rust's test the runner the plan names, ubuntu-latest by default

  @rule:environments.deploy-requires
  Rule: A deploy waits only for workflows the repository has

  Scenario Outline: A deploy that waits for a workflow the repository <has> <outcome> the check
    Given a Node repository whose ci block is '{}'
    And the repository's own workflow "deploy.yml" has the job "deploy" whose runs-on is written as:
      """
      uses: o/pubdeploy/.github/workflows/k8s-deploy.yml@v1\n    with: { namespace: x<require> }
      """
    When I run pubrules "sync"
    And I run pubrules "sync" "--check"
    Then it <outcome>

    Examples:
      | has                          | outcome  | require                     |
      | has, by default              | succeeds |                             |
      | has, and one it may lack     | succeeds | , require: "ci ?elsewhere"  |
      | may name only when it runs   | succeeds | , require: "${{ vars.R }}"  |
      | has not                      | fails    | , require: "ci tests"       |

  Scenario: A deploy that names a workflow the repository has not is said, with those it has
    Given a Node repository whose ci block is '{}'
    And the repository's own workflow "deploy.yml" has the job "deploy" whose runs-on is written as:
      """
      uses: o/pubdeploy/.github/workflows/k8s-deploy.yml@v1\n    with: { require: main }
      """
    When I run pubrules "sync" "--check"
    Then it fails
    And stderr mentions "deploy.yml: job deploy deploys once the workflow main has passed, and the repository has no workflow of that name"

  @rule:ci.data-repository
  Rule: The suite reads recorded answers from the data repository with a read-only token, and only where it asks for them

  Scenario: A refused report upload or cache never fails a job, and a failing test still does
    When I read the workflows and actions pubrules ships
    Then every upload-artifact and actions/cache step in pubrules' workflows continues on error, within five minutes
    And every cache restore and save in pubrules' cache action continues on error
    And no step that runs a test command continues on error

  # pubtest's cassettes: "pubtest": {"cassettes": true} keeps them in the
  # private <owner>/<repo>-data, which every job that runs the suite checks
  # out with the data reader app's token; "DIR" keeps them in the repository.

  Scenario Outline: With the cassettes in the data repository, every job that runs the suite checks it out
    Given a <language> repository whose ci block is '<ci>'
    And pubrules.json's pubtest block is '{"cassettes": true}'
    When I run pubrules "sync"
    Then it succeeds
    And ci gives the entry data-repo, and passes it the data reader app's client id and key by name
    And the entry hands data-repo to the jobs "<jobs>" alone

    Examples:
      | language | ci                                                   | jobs             |
      | Node     | {"with": {"browser-test": "npm run test:browser"}}   | test, browser    |
      | Python   | {"with": {"browser-test": "make browser"}}           | functional, browser |
      | Rust     | {}                                                   | functional       |
      | service  | {"with": {"test": "make test"}}                      | tests            |
      | content  | {"with": {"test": "make test"}}                      | tests            |

  Scenario: The data reader app's client id may be the repository's variable, as pubsec app-secrets sends it
    Given a Python repository whose ci block is '{}'
    And pubrules.json's pubtest block is '{"cassettes": true}'
    When I run pubrules "sync"
    Then ci passes the entry "DATA_APP_CLIENT_ID" as "${{ secrets.DATA_APP_CLIENT_ID || vars.DATA_APP_CLIENT_ID }}"
    And ci passes the entry "DATA_APP_KEY" as "${{ secrets.DATA_APP_KEY }}"

  Scenario Outline: The data repository is never read with the release app, whose key can write
    Given a <language> repository whose ci block is '<ci>'
    And pubrules.json's pubtest block is '{"cassettes": true}'
    When I run pubrules "sync"
    Then in ci.yml no job but the release is passed the release app's secrets
    And no written workflow passes "RELEASE_APP_ID || vars"

    Examples:
      | language | ci                                                 |
      | Node     | {"with": {"browser-test": "npm run test:browser"}} |
      | Rust     | {}                                                 |
      | service  | {"with": {"test": "make test"}}                    |

  Scenario: A Rust crate's functional job keeps its SonarQube Cloud token beside the data reader app's
    Given a Rust repository whose ci block is '{}'
    And pubrules.json's pubtest block is '{"cassettes": true}'
    When I run pubrules "sync"
    Then ci passes the entry "SONAR_TOKEN" as "${{ secrets.SONAR_TOKEN }}"
    And the entry passes its "functional" job "SONAR_TOKEN", "DATA_APP_CLIENT_ID" and "DATA_APP_KEY" by name

  Scenario Outline: The data repository is read on every event the suite runs on
    Given a Node repository whose ci block is '{"events": ["pr", "queue", "main", "nightly"]}'
    And pubrules.json's pubtest block is '{"cassettes": true}'
    When I run pubrules "sync"
    Then on "<event>" ci runs the "test" job
    And ci gives the entry data-repo, and passes it the data reader app's client id and key by name

    Examples:
      | event        |
      | pull_request |
      | push         |
      | schedule     |

  Scenario Outline: Without the data repository the workflows are byte for byte what they are without the block
    Given a <language> repository whose ci block is '<ci>'
    And pubrules.json's pubtest block is '<block>'
    When I run pubrules "sync"
    Then it succeeds
    And every workflow sync wrote is byte for byte the one it writes without the pubtest block
    And no written workflow passes "data-repo"

    Examples:
      | language | ci                                                 | block                            |
      | Python   | {"with": {"browser-test": "make browser"}}         | {"cassettes": "tests/cassettes"} |
      | Node     | {}                                                 | {"cassettes": false}             |
      | service  | {"with": {"test": "make test"}}                    | {}                               |
      | Rust     | {}                                                 | {"cassettes": "tests/cassettes"} |

  Scenario Outline: Without a pubtest block no job reads the data repository or gets an app's secrets
    Given a <language> repository whose ci block is '<ci>'
    When I run pubrules "sync"
    Then it succeeds
    And no written workflow passes "data-repo"
    And in ci.yml no job but the release is passed the release app's secrets
    And no written workflow passes "DATA_APP"

    Examples:
      | language | ci                                                 |
      | Node     | {"with": {"browser-test": "npm run test:browser"}} |
      | Python   | {}                                                 |
      | Rust     | {}                                                 |
      | service  | {"with": {"test": "make test"}}                    |
      | content  | {"with": {"test": "make test"}}                    |

  Scenario Outline: A pubtest block pubrules cannot use stops sync with a message
    Given a Python repository whose ci block is '{}'
    And pubrules.json's pubtest block is '<block>'
    When I run pubrules "sync"
    Then it fails
    And stderr mentions "<message>"

    Examples:
      | block                         | message                                                  |
      | "yes"                         | pubtest block must be an object                          |
      | {"cassettes": 1}              | cassettes must be true, false or a directory inside the repository |
      | {"cassettes": "../elsewhere"} | cassettes must be true, false or a directory inside the repository |
      | {"cassettes": "/tmp/c"}       | cassettes must be true, false or a directory inside the repository |
      | {"cassettes": ""}             | cassettes must be true, false or a directory inside the repository |

  Scenario: sync declares the data reader app's token where the suite reads the data repository
    Given a service repository whose ci block is '{"with": {"test": "make test"}, "jobs": {"sonar": false}}'
    And pubrules.json's pubtest block is '{"cassettes": true}'
    And a file "integrations.json" holding "{"uses": []}"
    When I run pubrules "sync"
    Then the file "integrations.json" includes ""plugin": "github.app-token""
    And the file "integrations.json" includes "".github/workflows/ci.yml""
    And the file "integrations.json" does not include "DATA_APP_CLIENT_ID"

  Scenario: sync takes out the data reader's client id that earlier releases declared under other_secrets
    Given a service repository whose ci block is '{"with": {"test": "make test"}, "jobs": {"sonar": false}}'
    And pubrules.json's pubtest block is '{"cassettes": true}'
    And a file "integrations.json" holding "{"uses": [], "other_secrets": [{"name": "DATA_APP_CLIENT_ID", "reason": "The Sustenaut data reader GitHub App's client id, for actions/create-github-app-token's client-id (github.app-token, declared)"}]}"
    When I run pubrules "sync"
    Then the file "integrations.json" does not include "other_secrets"

  Scenario: sync leaves a client id entry it did not write
    Given a service repository whose ci block is '{"with": {"test": "make test"}, "jobs": {"sonar": false}}'
    And pubrules.json's pubtest block is '{"cassettes": true}'
    And a file "integrations.json" holding "{"uses": [], "other_secrets": [{"name": "DATA_APP_CLIENT_ID", "reason": "ours"}]}"
    When I run pubrules "sync"
    Then the file "integrations.json" includes ""reason": "ours""
