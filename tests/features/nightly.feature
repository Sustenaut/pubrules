Feature: The nightly keeps every pub* repository current, through a pull request
  `pubrules pins` moves every outdated pub* pin, `pubrules crates` keeps only
  the crate updates cargo vet audits and cargo deny passes, and `pubrules
  nightly` commits each, writing the pull request's body, in one
  repository's checkout. pubfleet's nightly.yml runs it in each repository it
  governs, and keeps one pull request per repository.

  Background:
    Given an empty repository

  @rule:nightly.pubrules-pins
  Rule: The nightly moves pubrules' own pins together, each version with its commit, except the release workflows, which stay by tag

  Scenario: pins moves every workflow pin to the latest releases
    Given a file ".github/workflows/ci.yml" holding "uses: example-org/pubrel/.github/workflows/release.yml@v0.5.1 with: { pubrel-version: v0.5.1 }"
    When I run pubrules "pins" "--pubrel" "0.5.3" "--no-lock"
    Then it succeeds
    And it prints "ci.yml: pubrel release workflow 0.5.1 -> 0.5.3"
    And the file ".github/workflows/ci.yml" includes "release.yml@v0.5.3 with: { pubrel-version: v0.5.3 }"

  Scenario: pins moves pubrules' pin in every one of its reusable workflows
    Given a file ".github/workflows/ci.yml" holding "uses: example-org/pubrules/.github/workflows/node-ci.yml@v0.0.1"
    When I run pubrules "pins" "--pubrel" "0.5.3" "--no-lock"
    Then it succeeds
    And the file ".github/workflows/ci.yml" does not include "node-ci.yml@v0.0.1"

  Scenario: pins moves pubrel's commit together with its version
    Given pubrel's repository tags "v0.5.3"
    And a file ".github/workflows/ci.yml" holding "    uses: example-org/pubrel/.github/workflows/release.yml@1a49eb98c9647c1b60073d55b9ca0daf3eeee5c0 # v0.5.1"
    When I run pubrules "pins" "--pubrel" "0.5.3" "--no-lock"
    Then it succeeds
    And it prints "ci.yml: pubrel release workflow 0.5.1 -> 0.5.3"
    And ".github/workflows/ci.yml" pins pubrel's release workflow to the commit of "v0.5.3"

  Scenario: pins moves pubrules' commit together with its version
    Given pubrules is a release whose tag names "0f3574a72707a46bae149d3ed7a4644b4837795a"
    And a file ".github/workflows/ci.yml" holding "    uses: example-org/pubrules/.github/workflows/node-ci.yml@1a49eb98c9647c1b60073d55b9ca0daf3eeee5c0 # v0.0.1"
    When I run pubrules "pins" "--pubrel" "0.5.3" "--no-lock"
    Then it succeeds
    And ".github/workflows/ci.yml" pins pubrules' workflows to "0f3574a72707a46bae149d3ed7a4644b4837795a"

  Scenario Outline: pins moves pubrules' <workflow> by its tag, never its commit: the engine takes its tokens only at a tag
    Given pubrules is a release whose tag names "0f3574a72707a46bae149d3ed7a4644b4837795a"
    And a file ".github/workflows/<caller>" holding "    uses: example-org/pubrules/.github/workflows/<workflow>@1a49eb98c9647c1b60073d55b9ca0daf3eeee5c0 # v0.0.1"
    When I run pubrules "pins" "--pubrel" "0.5.3" "--no-lock"
    Then it succeeds
    And the file ".github/workflows/<caller>" includes "pubrules/.github/workflows/<workflow>@v"
    And the file ".github/workflows/<caller>" does not include "0f3574a72707a46bae149d3ed7a4644b4837795a"

    Examples:
      | workflow         | caller           |
      | release.yml      | ci.yml           |
      | release-wave.yml | release-wave.yml |
      | whole-wave.yml   | whole-wave.yml   |

  Scenario: pins moves a current pin by tag to the tag's commit
    Given pubrel's repository tags "v0.5.3"
    And a file ".github/workflows/ci.yml" holding "    uses: example-org/pubrel/.github/workflows/release.yml@v0.5.3"
    When I run pubrules "pins" "--pubrel" "0.5.3" "--no-lock"
    Then it succeeds
    And it prints "ci.yml: pubrel release workflow 0.5.3 pinned to"
    And ".github/workflows/ci.yml" pins pubrel's release workflow to the commit of "v0.5.3"

  Scenario: pins moves a workflow pinned under the old owner to workflows_owner's
    Given pubrules.json names the workflows owner "sustenaut"
    And a file ".github/workflows/ci.yml" holding "    uses: example-org/pubrules/.github/workflows/node-ci.yml@v0.0.1"
    When I run pubrules "pins" "--pubrel" "0.5.3" "--no-lock"
    Then it succeeds
    And the file ".github/workflows/ci.yml" includes "uses: sustenaut/pubrules/.github/workflows/node-ci.yml@v"
    And the file ".github/workflows/ci.yml" does not include "example-org"

  Scenario Outline: pins moves a pubrules action to this pubrules' commit, under the current owner
    Given pubrules is a release whose tag names "0f3574a72707a46bae149d3ed7a4644b4837795a"
    And the workflow "deploy.yml" uses "<owner>"'s pubrules action "cache" at "<pin>"
    When I run pubrules "pins" "--pubrel" "0.5.3" "--no-lock"
    Then it succeeds
    And ".github/workflows/deploy.yml" uses "Sustenaut"'s pubrules action "cache" at "this pubrules' commit"

    Examples:
      | owner     | pin               |
      | Sustenaut | another pubrules    |
      | example-org   | another pubrules    |
      | Sustenaut | this pubrules' tag |
      | Sustenaut | another commit    |

  Scenario Outline: pins moves a hand-written call of any pubrules workflow to this pubrules' commit
    Given pubrules is a release whose tag names "0f3574a72707a46bae149d3ed7a4644b4837795a"
    And the workflow "ci.yml" calls "<owner>"'s pubrules workflow "<workflow>" at "another pubrules"
    When I run pubrules "pins" "--pubrel" "0.5.3" "--no-lock"
    Then it succeeds
    And ".github/workflows/ci.yml" calls "Sustenaut"'s pubrules workflow "<workflow>" at "this pubrules' commit"

    Examples:
      | owner     | workflow       |
      | Sustenaut | service-ci.yml |
      | example-org   | service-ci.yml |
      | Sustenaut | job-sonar.yml  |

  Scenario: pins leaves a pubrules action that names no version
    Given pubrules is a release whose tag names "0f3574a72707a46bae149d3ed7a4644b4837795a"
    And the workflow "deploy.yml" uses "Sustenaut"'s pubrules action "cache" at "main"
    When I run pubrules "pins" "--pubrel" "0.5.3" "--no-lock"
    Then it succeeds
    And ".github/workflows/deploy.yml" uses "Sustenaut"'s pubrules action "cache" at "main"

  @rule:nightly.other-pins
  Rule: The nightly moves another repository's pin to its latest release, and leaves one it cannot read

  Scenario: pins moves another repository's workflow to its latest release, by its tag's commit
    Given "o/somefleet" releases "v0.2.0"
    And a file ".github/workflows/nightly.yml" holding "    uses: o/somefleet/.github/workflows/nightly.yml@1a49eb98c9647c1b60073d55b9ca0daf3eeee5c0 # v0.1.0"
    And a file ".github/workflows/wave-update.yml" holding "    uses: o/somefleet/.github/workflows/wave-update.yml@v0.1.0"
    When I run pubrules "pins" "--no-lock"
    Then it succeeds
    And it prints "nightly.yml: o/somefleet 0.1.0 -> 0.2.0"
    And ".github/workflows/nightly.yml" pins "o/somefleet" to the commit of "v0.2.0"
    But the file ".github/workflows/wave-update.yml" includes "wave-update.yml@v0.2.0"

  Scenario: pins moves another repository's current pin by tag to the tag's commit
    Given "o/somefleet" releases "v0.2.0"
    And a file ".github/workflows/board.yml" holding "    uses: o/somefleet/.github/workflows/board.yml@v0.2.0"
    When I run pubrules "pins" "--no-lock"
    Then it succeeds
    And it prints "board.yml: o/somefleet 0.2.0 pinned to"
    And ".github/workflows/board.yml" pins "o/somefleet" to the commit of "v0.2.0"

  Scenario: pins leaves another repository's workflow whose latest release it cannot read, and warns
    Given "o/somefleet" releases "main"
    And a file ".github/workflows/nightly.yml" holding "    uses: o/somefleet/.github/workflows/nightly.yml@v0.1.0"
    When I run pubrules "pins" "--no-lock"
    Then it succeeds
    And stderr mentions "no latest release of o/somefleet to read"
    And the file ".github/workflows/nightly.yml" includes "nightly.yml@v0.1.0"

  Scenario: pins moves another repository's workflow pinned to a branch to its latest release, once it has one
    Given "o/somescan" releases "v0.17.0"
    And a file ".github/workflows/integrations.yml" holding "    uses: o/somescan/.github/workflows/scan.yml@535f06d2ca3dc14b386245c03c0af0a30cf82128 # main"
    When I run pubrules "pins" "--no-lock"
    Then it succeeds
    And it prints "integrations.yml: o/somescan main -> 0.17.0"
    And ".github/workflows/integrations.yml" pins "o/somescan" to the commit of "v0.17.0"

  Scenario: pins leaves a branch pin of a repository that has no release yet, without a warning
    Given "o/somescan" releases "main"
    And a file ".github/workflows/integrations.yml" holding "    uses: o/somescan/.github/workflows/scan.yml@535f06d2ca3dc14b386245c03c0af0a30cf82128 # main"
    When I run pubrules "pins" "--no-lock"
    Then it succeeds
    And stderr does not mention "o/somescan"
    And the file ".github/workflows/integrations.yml" includes "scan.yml@535f06d2ca3dc14b386245c03c0af0a30cf82128 # main"

  Scenario: sync --check says a branch pin is one the nightly moves once its repository releases, as a warning
    Given a file "pubrules.json" holding "{"kind": "utility"}"
    And a file ".github/workflows/integrations.yml" holding "    uses: o/somescan/.github/workflows/scan.yml@535f06d2ca3dc14b386245c03c0af0a30cf82128 # main"
    When I run pubrules "sync" "--check"
    Then stderr mentions "warning: .github/workflows/integrations.yml: o/somescan/.github/workflows/scan.yml is pinned to a commit of main; once o/somescan releases, the nightly moves it to its latest release"

  Scenario: The nightly moves the version a copied script runs to that repository's latest release
    Given the latest release of "o/sometool" is "v0.5.2"
    And the committed script "backups/sometool" runs "o/sometool" at "version=0.4.3"
    When the nightly moves the pins alone
    Then it says "backups/sometool: o/sometool 0.4.3 -> 0.5.2"
    And the file "backups/sometool" includes "version=0.5.2"

  Scenario: The nightly moves a copied script's version where the tool is a deploy provider too
    Given the latest release of "o/sometool" is "v0.5.2"
    And the committed script "backups/sometool" runs "o/sometool" at "version=0.4.3"
    And pubrules.json's deploy.providers has the wheel of "o/sometool" 0.4.3
    When the nightly moves the pins alone
    Then it says "backups/sometool: o/sometool 0.4.3 -> 0.5.2"

  Scenario Outline: The nightly leaves a copied script's version where it <why>
    Given the latest release of "o/sometool" is "v0.5.2"
    And the committed script "backups/sometool" runs "o/sometool" at "<line>"
    When the nightly moves the pins alone
    Then the file "backups/sometool" includes "<line>"

    Examples:
      | why                         | line                         |
      | is newer                    | version=0.6.0                |
      | has a sha256 beside it      | version=0.4.3 # sha256 abc   |
      | is no line of its own       | echo version=0.4.3           |

  @rule:nightly.integrations-shape
  Rule: integrations.json follows the integrations release the scan moves to, and is otherwise left as it was

  Scenario: pins brings integrations.json to the shape of the integrations release it moves the scan to
    Given "o/integrations" releases "v0.20.0", whose migrate command writes version 2
    And a file ".github/workflows/integrations.yml" holding "    uses: o/integrations/.github/workflows/scan.yml@1a49eb98c9647c1b60073d55b9ca0daf3eeee5c0 # v0.19.0"
    And a file "integrations.json" holding "{"uses": []}"
    And the day is "2026-12-31"
    When I run pubrules "pins" "--no-lock"
    Then it succeeds
    And it prints "integrations.yml: o/integrations 0.19.0 -> 0.20.0"
    And it prints "integrations.json: migrated by integrations 0.20.0, with exceptions until 2026-12-31 for programs run outside Caller.run"
    And the JSON in "integrations.json" has "version" equal to "2"
    And the JSON in "integrations.json" has "outside_caller.0.until" equal to "2026-12-31"
    And the migrate command was given no token

  Scenario: pins brings integrations.json along when the scan leaves a branch's commit for a release
    Given "o/integrations" releases "v0.20.0", whose migrate command writes version 2
    And a file ".github/workflows/integrations.yml" holding "    uses: o/integrations/.github/workflows/scan.yml@535f06d2ca3dc14b386245c03c0af0a30cf82128 # main"
    And a file "integrations.json" holding "{"uses": []}"
    And the day is "2026-12-01"
    When I run pubrules "pins" "--no-lock"
    Then it succeeds
    And the JSON in "integrations.json" has "version" equal to "2"

  Scenario: pins excepts nothing once the last day for exceptions is past
    Given "o/integrations" releases "v0.20.0", whose migrate command writes version 2
    And a file ".github/workflows/integrations.yml" holding "    uses: o/integrations/.github/workflows/scan.yml@1a49eb98c9647c1b60073d55b9ca0daf3eeee5c0 # v0.19.0"
    And a file "integrations.json" holding "{"uses": []}"
    And the day is "2027-01-01"
    When I run pubrules "pins" "--no-lock"
    Then it succeeds
    And it prints "integrations.json: migrated by integrations 0.20.0"
    And it does not print "with exceptions"
    And the JSON in "integrations.json" is:
      """
      {"version": 2, "uses": []}
      """

  Scenario: pins leaves integrations.json to a release with no migrate command, and notes it
    Given "o/integrations" releases "v0.19.1", with no migrate command
    And a file ".github/workflows/integrations.yml" holding "    uses: o/integrations/.github/workflows/scan.yml@1a49eb98c9647c1b60073d55b9ca0daf3eeee5c0 # v0.19.0"
    And a file "integrations.json" holding "{"uses": []}"
    When I run pubrules "pins" "--no-lock"
    Then it succeeds
    And it prints "integrations.yml: o/integrations 0.19.0 -> 0.19.1"
    And stderr mentions "pubrules: note: integrations.json stays as it is: integrations 0.19.1 has no migrate command"
    And the file "integrations.json" holds "{"uses": []}"

  Scenario: pins leaves integrations.json as it was when migrate fails, and warns
    Given "o/integrations" releases "v0.20.0", whose migrate command fails after writing
    And a file ".github/workflows/integrations.yml" holding "    uses: o/integrations/.github/workflows/scan.yml@1a49eb98c9647c1b60073d55b9ca0daf3eeee5c0 # v0.19.0"
    And a file "integrations.json" holding "{"uses": []}"
    When I run pubrules "pins" "--no-lock"
    Then it succeeds
    And stderr mentions "warning: integrations.json stays as it is: integrations 0.20.0 could not migrate it: it is not to be migrated"
    And the file "integrations.json" holds "{"uses": []}"

  Scenario: pins leaves an integrations.json that is at the release's shape
    Given "o/integrations" releases "v0.20.0", whose migrate command changes nothing
    And a file ".github/workflows/integrations.yml" holding "    uses: o/integrations/.github/workflows/scan.yml@1a49eb98c9647c1b60073d55b9ca0daf3eeee5c0 # v0.19.0"
    And a file "integrations.json" holding "{"version": 2, "uses": []}"
    When I run pubrules "pins" "--no-lock"
    Then it succeeds
    And it does not print "integrations.json:"
    And the file "integrations.json" holds "{"version": 2, "uses": []}"

  Scenario: A repository with no integrations.json has nothing to migrate
    Given "o/integrations" releases "v0.20.0", whose migrate command writes version 2
    And a file ".github/workflows/integrations.yml" holding "    uses: o/integrations/.github/workflows/scan.yml@1a49eb98c9647c1b60073d55b9ca0daf3eeee5c0 # v0.19.0"
    When I run pubrules "pins" "--no-lock"
    Then it succeeds
    And the file "integrations.json" does not exist
    And stderr does not mention "integrations.json"

  Scenario: A scan whose pin does not move migrates nothing
    Given "o/integrations" releases "v0.20.0", whose migrate command writes version 2
    And ".github/workflows/integrations.yml" calls its scan at that release
    And a file "integrations.json" holding "{"uses": []}"
    When I run pubrules "pins" "--no-lock"
    Then it succeeds
    And the file "integrations.json" holds "{"uses": []}"

  Scenario Outline: A release that cannot be read migrates nothing: <why>
    Given "o/integrations" releases "v0.20.0", whose migrate command writes version 2
    And a file "integrations.json" holding "{"uses": []}"
    When integrations.json follows "o/integrations" to "<version>" at "<commit>"
    Then the file "integrations.json" holds "{"uses": []}"
    And what it said mentions "<says>"

    Examples:
      | why             | version | commit                                   | says                                    |
      | no such tag     | 0.21.0  | 1a49eb98c9647c1b60073d55b9ca0daf3eeee5c0 | o/integrations v0.21.0 could not be read |
      | another commit  | 0.20.0  | 1a49eb98c9647c1b60073d55b9ca0daf3eeee5c0 | not the commit pinned, 1a49eb98c9647c1b60073d55b9ca0daf3eeee5c0 |

  @rule:nightly.actions
  Rule: The nightly moves an action to its latest release, by its tag's commit, and leaves the workflows sync writes

  Scenario: pins moves another repository's action to its latest release, by its tag's commit
    Given "o/somehost" releases "v0.2.0"
    And a file ".github/workflows/deploy.yml" holding "      - uses: o/somehost/actions/docker-build@1a49eb98c9647c1b60073d55b9ca0daf3eeee5c0 # v0.1.0"
    When I run pubrules "pins" "--no-lock"
    Then it succeeds
    And it prints "deploy.yml: o/somehost 0.1.0 -> 0.2.0"
    And the file ".github/workflows/deploy.yml" includes "o/somehost/actions/docker-build@"
    And ".github/workflows/deploy.yml" pins "o/somehost" to the commit of "v0.2.0"

  Scenario: pins moves a pubactions action to pubactions' latest release, as any other repository's
    Given "o/pubactions" releases "v0.2.0"
    And a file ".github/workflows/ci.yml" holding "      - uses: o/pubactions/actions/retry@1a49eb98c9647c1b60073d55b9ca0daf3eeee5c0 # v0.1.0"
    When I run pubrules "pins" "--no-lock"
    Then it succeeds
    And it prints "ci.yml: o/pubactions 0.1.0 -> 0.2.0"
    And the file ".github/workflows/ci.yml" includes "o/pubactions/actions/retry@"
    And ".github/workflows/ci.yml" pins "o/pubactions" to the commit of "v0.2.0"

  Scenario: actions moves a third-party action to its latest release, by its tag's commit
    Given "o/setup-thing" releases "v2.1.0"
    And the workflow "ci.yml" uses "o/setup-thing" and "o/setup-thing/restore" at "1a49eb98c9647c1b60073d55b9ca0daf3eeee5c0 # v1.4.0"
    When I run pubrules "actions"
    Then it succeeds
    And it prints ".github/workflows/ci.yml: o/setup-thing 1.4.0 -> 2.1.0" once
    And ".github/workflows/ci.yml" uses "o/setup-thing" at the commit of "v2.1.0"
    And ".github/workflows/ci.yml" uses "o/setup-thing/restore" at the commit of "v2.1.0"

  Scenario: actions moves the pins in the repository's own composite actions
    Given "o/setup-thing" releases "v2.1.0"
    And a file "actions/build/action.yml" holding "    - uses: 'o/setup-thing@1a49eb98c9647c1b60073d55b9ca0daf3eeee5c0 # v1.4.0'"
    And a file "node_modules/dep/action.yml" holding "    - uses: o/setup-thing@1a49eb98c9647c1b60073d55b9ca0daf3eeee5c0 # v1.4.0"
    When I run pubrules "actions"
    Then it succeeds
    And it prints "actions/build/action.yml: o/setup-thing 1.4.0 -> 2.1.0"
    And "actions/build/action.yml" uses "o/setup-thing" at the commit of "v2.1.0"
    And the file "node_modules/dep/action.yml" includes "# v1.4.0"

  Scenario Outline: actions leaves an action it does not move
    Given "o/setup-thing" releases "<latest>"
    And a file ".github/workflows/ci.yml" holding "      - uses: <pin>"
    When I run pubrules "actions"
    Then it succeeds
    And the file ".github/workflows/ci.yml" includes "<pin>"

    Examples:
      | latest | pin                                                                            |
      | v1.4.0 | o/setup-thing@1a49eb98c9647c1b60073d55b9ca0daf3eeee5c0 # v1.4.0      |
      | v1.3.0 | o/setup-thing@1a49eb98c9647c1b60073d55b9ca0daf3eeee5c0 # v1.4.0      |
      | main   | o/setup-thing@1a49eb98c9647c1b60073d55b9ca0daf3eeee5c0 # v1.4.0      |
      | v2.1.0 | o/setup-thing@v1.4.0                                                 |
      | v2.1.0 | o/setup-thing@1a49eb98c9647c1b60073d55b9ca0daf3eeee5c0 # main        |
      | v2.1.0 | o/setup-thing@1a49eb98c9647c1b60073d55b9ca0daf3eeee5c0 # v1.4.0-rc.1 |
      | v2.1.0 | example-org/pubrules@1a49eb98c9647c1b60073d55b9ca0daf3eeee5c0 # v1.4.0           |

  Scenario: actions leaves the workflows pubrules sync writes
    Given "o/setup-thing" releases "v2.1.0"
    And the generated workflow "ci.yml" uses "o/setup-thing@1a49eb98c9647c1b60073d55b9ca0daf3eeee5c0 # v1.4.0"
    When I run pubrules "actions"
    Then it succeeds
    And the file ".github/workflows/ci.yml" includes "# v1.4.0"

  @rule:nightly.modules-and-wheels
  Rule: The nightly moves modules and wheels to a release, never back, and never the pins another tool owns

  Scenario: pins moves another repository's Terraform module from its tag to its latest release's commit
    Given "o/somehost" releases "v0.2.0"
    And a file "infra/dns.tf" holding "  source = "github.com/o/somehost//terraform/hosting?ref=v0.1.0""
    When I run pubrules "pins" "--no-lock"
    Then it succeeds
    And it prints "infra/dns.tf: o/somehost 0.1.0 -> 0.2.0"
    And "infra/dns.tf" sources "o/somehost//terraform/hosting" at the commit of "v0.2.0"

  Scenario: pins moves a Terraform module pinned by commit, by the version in its comment
    Given "o/somehost" releases "v0.2.0"
    And a file "infra/dns.tf" holding "  source = "github.com/o/somehost//terraform/hosting?ref=1a49eb98c9647c1b60073d55b9ca0daf3eeee5c0" # v0.1.0"
    When I run pubrules "pins" "--no-lock"
    Then it succeeds
    And "infra/dns.tf" sources "o/somehost//terraform/hosting" at the commit of "v0.2.0"

  Scenario: pins leaves pubrules' own Terraform modules and those outside .tf files
    Given "o/somehost" releases "v0.2.0"
    And a file "infra/dns.tf" holding "  source = "github.com/Sustenaut/pubrules//terraform/hosting?ref=v0.24.4""
    And a file "infra/notes.md" holding "  source = "github.com/o/somehost//terraform/hosting?ref=v0.1.0""
    And a file "infra/.terraform/modules/x/main.tf" holding "  source = "github.com/o/somehost//terraform/hosting?ref=v0.1.0""
    When I run pubrules "pins" "--no-lock"
    Then it succeeds
    And the file "infra/dns.tf" includes "pubrules//terraform/hosting?ref=v0.24.4"
    And the file "infra/notes.md" includes "?ref=v0.1.0"
    And the file "infra/.terraform/modules/x/main.tf" includes "?ref=v0.1.0"

  Scenario: pins leaves a deploy.providers package's workflow to the package's own bump
    Given "o/somedeploy" releases "v0.2.0"
    And pubrules.json lists "https://github.com/o/somedeploy/releases/download/v0.1.0/somedeploy-0.1.0-py3-none-any.whl" in deploy.providers
    And a file ".github/workflows/deploy.yml" holding "    uses: o/somedeploy/.github/workflows/deploy.yml@v0.1.0"
    When I run pubrules "pins" "--no-lock"
    Then the file ".github/workflows/deploy.yml" includes "deploy.yml@v0.1.0"

  Scenario: pins moves another repository's release wheel in a requirements file and pyproject.toml
    Given "o/somelib" releases "v0.3.0"
    And a file "requirements.in" holding "somelib[extra] @ https://github.com/o/somelib/releases/download/v0.2.1/somelib-0.2.1-py3-none-any.whl"
    And a file "pyproject.toml" holding "dependencies = ["somelib @ https://github.com/o/somelib/releases/download/v0.2.1/somelib-0.2.1-py3-none-any.whl"]"
    When I run pubrules "pins" "--no-lock"
    Then it succeeds
    And it prints "requirements.in: o/somelib 0.2.1 -> 0.3.0"
    And the file "requirements.in" includes "somelib[extra] @ https://github.com/o/somelib/releases/download/v0.3.0/somelib-0.3.0-py3-none-any.whl#sha256=cd31b2a8814189b5b5ab4372f960b925257992015911516bf5da0a7ec65f29e2"
    And the file "pyproject.toml" includes "/releases/download/v0.3.0/somelib-0.3.0-py3-none-any.whl#sha256=cd31b2a8814189b5b5ab4372f960b925257992015911516bf5da0a7ec65f29e2"

  Scenario Outline: pins moves a repository's own pin of pubrules by name to this pubrules, never back
    Given a file "requirements.in" holding "pubrules==<pinned>"
    When I run pubrules "pins" "--no-lock"
    Then it succeeds
    And the file "requirements.in" pins <then>

    Examples:
      | pinned  | then            |
      | 0.1.0   | this pubrules   |
      | 999.0.0 | pubrules 999.0.0 |

  Scenario: A content repository is governed like any other: pins moves its pubrules and its release wheels
    Given a repository initialised as "content"
    And "o/somelib" releases "v0.3.0"
    And a file "tests/requirements.lock" holding "pubrules @ https://github.com/Sustenaut/pubrules/releases/download/v0.0.1/pubrules-0.0.1-py3-none-any.whl"
    And a file "tests/requirements.txt" holding "somelib @ https://github.com/o/somelib/releases/download/v0.2.1/somelib-0.2.1-py3-none-any.whl"
    When I run pubrules "pins" "--no-lock"
    Then it succeeds
    And it prints "pubrules 0.0.1 ->"
    And it prints "tests/requirements.txt: o/somelib 0.2.1 -> 0.3.0"
    And the file "tests/requirements.txt" includes "/releases/download/v0.3.0/somelib-0.3.0-py3-none-any.whl"
    And the file "with-secrets" does not exist
    And the file "pubsec" does not exist

  Scenario: pins never moves a release wheel back, and leaves files that are not requirements
    Given "o/somelib" releases "v0.2.0"
    And a file "tests/requirements.txt" holding "somelib @ https://github.com/o/somelib/releases/download/v0.2.1/somelib-0.2.1-py3-none-any.whl#sha256=1111111111111111111111111111111111111111111111111111111111111111"
    And a file "README.md" holding "somelib @ https://github.com/o/somelib/releases/download/v0.1.0/somelib-0.1.0-py3-none-any.whl"
    When I run pubrules "pins" "--no-lock"
    Then it succeeds
    And the file "tests/requirements.txt" includes "v0.2.1/somelib-0.2.1"
    And the file "README.md" includes "v0.1.0/somelib-0.1.0"

  Scenario: pins writes ci.yml again once the deploy-static its deploy workflow pins has moved
    Given "o/somehost" releases "v0.4.0"
    And pubrules.json is a Node repository's, and its lock pins this pubrules
    And a file ".github/workflows/deploy.yml" holding:
      """
      jobs:
        deploy:
          steps:
            - uses: o/somehost/actions/deploy-static@1a49eb98c9647c1b60073d55b9ca0daf3eeee5c0 # v0.1.0
              with: { dir: public }
      """
    When I run pubrules "sync"
    And I run pubrules "pins" "--no-lock"
    Then it succeeds
    And it prints "deploy.yml: o/somehost 0.1.0 -> 0.4.0"
    And ".github/workflows/deploy.yml" pins "o/somehost" to the commit of "v0.4.0"
    And ".github/workflows/ci.yml" pins "o/somehost" to the commit of "v0.4.0"

  @rule:nightly.no-needless-change
  Rule: The nightly changes nothing that is current, or that a newer pubrules wrote

  Scenario: pins run by an older pubrules than the repository's leaves pubrules' files alone
    Given a file "tests/requirements.lock" holding "pubrules @ https://github.com/Sustenaut/pubrules/releases/download/v99.0.0/pubrules-99.0.0-py3-none-any.whl"
    When I run pubrules "pins" "--no-lock"
    Then it succeeds
    And the file "tests/requirements.lock" includes "v99.0.0/pubrules-99.0.0"
    And it does not print "pubrules 99.0.0 ->"

  Scenario: pins on a repository already current changes nothing
    Given a file ".github/workflows/ci.yml" holding "uses: example-org/pubrel/.github/workflows/release.yml@v0.5.3"
    When I run pubrules "pins" "--pubrel" "0.5.3" "--no-lock"
    Then it succeeds
    And it prints nothing

  @rule:nightly.unaudited-crates
  Rule: A crate cargo vet does not cover is skipped, and the pull request says why

  Scenario: The crates cargo vet finds unaudited are the ones skipped
    When cargo vet reports "  zeroize:1.9.1 missing ["safe-to-deploy"]" and "  syn:3.0.9 missing ["safe-to-run"]"
    Then the crates skipped are "syn, zeroize"

  Scenario: The upgrades tried are cargo's, without its downgrades
    When cargo update --dry-run says "Updating syn v3.0.5 -> v3.0.9", "Downgrading icu_provider v2.3.1 -> v2.1.1 (available: v2.3.1)" and "Updating publet-core v0.1.2 -> v0.1.3"
    Then the upgrades tried are "syn 3.0.5 -> 3.0.9, publet-core 0.1.2 -> 0.1.3"

  Scenario: A skipped crate's reason is the audits cargo vet recommends
    When a failing cargo vet ends with "recommended audits for safe-to-deploy:" and "cargo vet diff zeroize 1.9.0 1.9.1"
    Then the reason starts at "recommended audits" and names "cargo vet diff zeroize 1.9.0 1.9.1"

  Scenario: The body lists every skipped crate with what cargo vet suggest says
    When the nightly writes a body with "zeroize" skipped because "cargo vet diff zeroize 1.8.2 1.9.1"
    Then the body says nothing merges it
    And the body shows "zeroize 1.9.0 -> 1.9.1" with "cargo vet diff zeroize 1.8.2 1.9.1"

  @rule:nightly.settings
  Rule: A repository takes every update unless its nightly block says otherwise

  Scenario: A repository takes every language's updates and fuzzing unless it says otherwise
    Then the settings are update "rust, node, python, actions" and fuzz "rust, node, python"
    When the repository's pubrules.json reads '{"kind": "utility", "update": {"node": false}, "security": {"fuzz": {"rust": false}}}'
    Then the settings are update "rust, python, actions" and fuzz "node, python"
    When the repository's pubrules.json reads '{"update": {"actions": false}}'
    Then the settings are update "rust, node, python" and fuzz "rust, node, python"
    When the repository's pubrules.json reads '{"update": false, "security": {"fuzz": false}}'
    Then the settings are update "none" and fuzz "none"

  Scenario: A setting pubrules does not know stops the nightly
    When the repository's pubrules.json reads '{"update": {"go": true}}'
    Then reading the nightly settings stops with "update has no language go"
    When the repository's pubrules.json reads '{"update": {"node": "no"}}'
    Then reading the nightly settings stops with "update.node must be true or false"
    When the repository's pubrules.json reads '{"update": 1}'
    Then reading the nightly settings stops with "update must be an object"
    When the repository's pubrules.json reads '{"security": {"advisories": false}}'
    Then reading the nightly settings stops with "the advisory checks always run"
    When the repository's pubrules.json reads '{"security": []}'
    Then reading the nightly settings stops with "security must be an object"
    When the repository's pubrules.json reads '{"security": {"fuzz": {"go": true}}}'
    Then reading the nightly settings stops with "security.fuzz has no language go"

  Scenario: A repository with no npm or Python lock gets no npm or Python updates
    Given an empty repository
    When the nightly reads the npm and Python updates and locks
    Then the result is:
      """
      {"npm": [], "npm locked": {}, "python": [], "python locked": {}}
      """

  @rule:nightly.body
  Rule: The pull request lists what moved, each kind in a commit of its own

  Scenario: The npm updates listed are the direct dependencies that moved
    Given a package-lock.json where "marked" is 18.1.0 and "entities" is 4.5.0
    When the nightly reads the npm packages locked
    Then the result is:
      """
      {"marked": "18.1.0"}
      """

  Scenario: The packages listed as moved are those whose version changed
    When the nightly compares the packages "marked@18.1.0, yaml@2.9.1" with "marked@18.2.0, yaml@2.9.1"
    Then the result is:
      """
      ["marked 18.1.0 -> 18.2.0"]
      """

  Scenario: The body of a repository that takes no updates says so
    When the nightly writes a body for a repository that takes no updates
    Then the body says "takes no third-party updates" and lists no "marked"

  Scenario: The body lists the npm updates under their own heading
    When the nightly writes a body with npm updates
    Then the body has the section "## 2. npm packages" with "marked 18.1.0 -> 18.2.0" and no "Python packages"

  Scenario: The body says that npm failed, and what it said
    Given a git repository with a package-lock.json and a Python lock
    When the nightly runs with npm failing with "npm error code ERESOLVE"
    Then its body has the section "## Failed" with "npm packages: npm failed: npm error code ERESOLVE"

  Scenario: A version npm could not find, as it waits, is no failure to report
    Given a git repository with a package-lock.json and a Python lock
    When the nightly runs with npm failing with "npm error code ETARGET"
    Then its body has no section "## Failed"

  Scenario: The nightly commits the npm and Python updates, each on its own
    Given a git repository with a package-lock.json and a Python lock
    When the nightly runs with npm moving "marked" to 18.2.0 and the lock moving "pytest" to 9.1.0
    Then it made the commits "npm python"
    And the body lists "marked 18.1.0 -> 18.2.0" and "pytest 9.0.0 -> 9.1.0"

  Scenario: The nightly commits the GitHub Actions it moves on their own, before the crates
    Given a git repository with a package-lock.json and a Python lock
    And a committed workflow pins "o/setup-thing" at v1.4.0, whose latest release is v2.1.0
    When the nightly runs with npm moving "marked" to 18.2.0 and the lock moving "pytest" to 9.1.0
    Then it made the commits "actions npm python"
    And the body lists ".github/workflows/ci.yml: o/setup-thing 1.4.0 -> 2.1.0" and "marked 18.1.0 -> 18.2.0"

  Scenario: A repository that turns updates off gets no dependency commits
    Given a git repository with a package-lock.json and a Python lock
    And its pubrules.json turns every language's updates off
    When the nightly runs with npm moving "marked" to 18.2.0 and the lock moving "pytest" to 9.1.0
    Then it made no commits
    And its body says "takes no third-party updates" and lists no "marked"

  @rule:nightly.pinned-crates
  Rule: The nightly moves the crates pubrules.json names, once cargo vet covers them

  Scenario: pins moves the crates pubrules.json names, and no others
    Given a file "pubrules.json" holding "{"nightly": {"pins": {"crates": ["my-core"]}}}"
    And Cargo.lock locks "my-core, publet-core"
    And cargo stands in, recording what it is asked
    When I run pubrules "pins" "--no-lock"
    Then it succeeds
    And cargo was asked to update "my-core" alone
    And stderr does not mention "nightly.pins.crates"

  Scenario: pins keeps the publisher record cargo vet fetches for a crate it moves
    Given a file "pubrules.json" holding "{"nightly": {"pins": {"crates": ["my-core"]}}}"
    And Cargo.lock locks "my-core"
    And cargo stands in, moving "my-core" to 1.0.1, which cargo vet covers by its publisher
    When I run pubrules "pins" "--no-lock"
    Then it succeeds
    And it prints "my-core 1.0.0 -> 1.0.1"
    And Cargo.lock has "my-core" at "1.0.1", and imports.lock its publisher at "1.0.1"

  Scenario: pins leaves a crate whose new version cargo vet does not cover, and says why
    Given a file "pubrules.json" holding "{"nightly": {"pins": {"crates": ["my-core"]}}}"
    And Cargo.lock locks "my-core"
    And cargo stands in, moving "my-core" to 1.0.1, which cargo vet does not cover
    When I run pubrules "pins" "--no-lock"
    Then it succeeds
    And stderr mentions "my-core stays at 1.0.0: 1.0.1 is not covered by an audit"
    And Cargo.lock has "my-core" at "1.0.0", and imports.lock its publisher at "1.0.0"

  Scenario: pins moves a crate where cargo vet fails for another reason, and warns
    Given a file "pubrules.json" holding "{"nightly": {"pins": {"crates": ["my-core"]}}}"
    And Cargo.lock locks "my-core, serde"
    And cargo stands in, moving "my-core" to 1.0.1, while cargo vet misses "serde"
    When I run pubrules "pins" "--no-lock"
    Then it succeeds
    And it prints "my-core 1.0.0 -> 1.0.1"
    And stderr mentions "cargo vet fails, though not for want of an audit of my-core's move"

  Scenario: The body says which pinned crate stays, even where the repository takes no other updates
    When the nightly writes a body with the pinned crate "my-core" kept back because "cargo vet diff my-core 1.9.0 1.9.1"
    Then the body shows "my-core 1.9.0 -> 1.9.1" with "cargo vet diff my-core 1.9.0 1.9.1"
    And the body says "Kept back" and lists no "Nothing outdated"

  Scenario: pins moves no crates when pubrules.json names none
    Given a file "pubrules.json" holding "{"nightly": {"pins": {"crates": []}}}"
    And Cargo.lock locks "publet-core"
    And cargo stands in, recording what it is asked
    When I run pubrules "pins" "--no-lock"
    Then it succeeds
    And cargo was asked to update nothing

  Scenario: Without nightly.pins.crates, pins moves no crates
    Given Cargo.lock locks "publet-core, serde"
    And cargo stands in, recording what it is asked
    When I run pubrules "pins" "--no-lock"
    Then it succeeds
    And cargo was asked to update nothing
  Scenario: The upgrades tried leave out the crates pubrules.json pins, and only those
    Given a file "pubrules.json" holding "{"nightly": {"pins": {"crates": ["my-core"]}}}"
    When cargo update --dry-run here says "Updating my-core v1.0.0 -> v1.0.1" and "Updating publet-core v1.0.0 -> v1.0.1"
    Then the upgrades tried are "publet-core 1.0.0 -> 1.0.1"

  @rule:nightly_settings.sound-block
  Rule: A nightly block pubrules cannot use is refused, naming the key

  Scenario Outline: sync --check refuses a nightly block pubrules cannot use, naming the key
    Given a file "pubrules.json" holding "{"kind": "utility", "nightly": <block>}"
    When I run pubrules "sync" "--check"
    Then it fails
    And stderr mentions "<message>"

    Examples:
      | block                                | message                                |
      | {"pin": {}}                          | nightly has no setting pin             |
      | {"pins": {"crate": ["a"]}}           | nightly.pins has no setting crate      |
      | {"pins": {"crates": "a"}}            | nightly.pins.crates must list crate names |
      | {"pins": {"crates": ["a b"]}}        | nightly.pins.crates must list crate names |
      | {"pins": []}                         | nightly.pins must be an object         |
      | []                                   | nightly must be an object              |

  @rule:new.conforming
  Rule: A new package conforms from the start, with the owner and signing key it was given

  Scenario: pubrules new names the owner it is given, and the protect block the repository needs
    When I start the package "pubfoo" owned by "example-org"
    Then the file "Cargo.toml" includes "https://github.com/example-org/pubfoo"
    And the file "SECURITY.md" includes "https://github.com/example-org/pubfoo/security"
    And what it printed says "add a protect block" and "switch the repository on in the release app"
    And what it printed does not say "protected.json" or "governed.json"

  Scenario: pubrules new takes the owner from the origin remote
    Given the origin remote is "git@github.com:example-org/pubfoo.git"
    When I start the package "pubfoo" without a key
    Then the file "Cargo.toml" includes "https://github.com/example-org/pubfoo"

  Scenario: pubrules new without an owner or a GitHub origin stops, asking for one
    When I run pubrules "new" "--name=pubfoo" "--tag=PKG-PUBFOO-10-2026" "--no-key" "--no-lock"
    Then it fails
    And stderr mentions "--owner=OWNER"
    And the file "Cargo.toml" does not exist

  Scenario: pubrules new uses no key whose identifier pub prints wrongly
    Given pub stands in, printing the key "--root=elsewhere"
    When I start the package "pubfoo" with a key, owned by "example-org"
    Then it stops, saying "is not an object's identifier"
    And pub was not asked to set the policy

  Scenario: The identifier pubrules new takes is the one pubrules makes
    When pubrules makes the identifier of "an object"
    And pubrules new reads it as a key
    Then the result is "true"

  Scenario: pubrules new takes the sha2-384 identifier pub 0.6 names an ML-DSA-87 key by
    When pubrules makes the sha2-384 identifier of "an object"
    And pubrules new reads it as a key
    Then the result is "true"

  Scenario: A sha2-384 identifier is sha-384 in base32, as pub 0.6 prints it
    When pubrules makes the sha2-384 identifier of "an object"
    Then the result is "pub:sha2-384:kqb27vr3swfi4jol27qi6soslgcoloqc7dgzmnvrt2vkr3xlbnb5ffjvyhymq4eknlheybfuss4pq"

  Scenario: pubrules new refuses an owner GitHub could not have
    When I run pubrules "new" "--name=pubfoo" "--tag=PKG-PUBFOO-10-2026" "--owner=a/b" "--no-key" "--no-lock"
    Then it fails
    And stderr mentions "--owner must be a GitHub owner"

  Scenario: The pub pubrules new asks for comes from the one place that says where
    When the tools are checked with no pub installed
    Then the install line names "https://github.com/Sustenaut/publet"

  Scenario: pubrules new writes a package that conforms but for its release key
    Given the origin remote is "https://github.com/example-org/pubfoo"
    When I start the package "pubfoo" without a key
    Then the repository has "Cargo.toml", "src/lib.rs", "release.json", "SECURITY.md", "TESTING.md", "SUPPLY-CHAIN.md", "fuzz/fuzz_targets/greet.rs", ".gitignore"
    And it conforms to the standard but for "RS-SUP-05"

  @rule:nightly.reports
  Rule: Every crate's supply-chain report follows Cargo.lock, published or not

  Scenario: The report of a crate pubrules.json does not publish is made again too
    Given a workspace whose crates "core" and "tool" have a stale SUPPLY-CHAIN.md, and which publishes only "core"
    When the nightly makes the supply-chain reports again
    Then the reports of "core" and "tool" are both current

  @rule:nightly.uv-locks
  Rule: A uv lock is compiled again when what it is made from moves

  Scenario: A uv lock made from a moved file is compiled again
    Given a scratch directory
    And a file "requirements.in" holding "x"
    And a file "requirements.lock" holding:
      """
      # This file was autogenerated by uv via the following command:
      #    uv pip compile --generate-hashes requirements.in -o requirements.lock
      """
    And a file "other.lock" holding "#    uv pip compile other.in -o other.lock"
    And a stand-in "uv"
    When the nightly compiles again the locks made from "requirements.in"
    Then the result is:
      """
      ["requirements.lock: compiled again"]
      """
    And "uv" was run with "pip compile --generate-hashes requirements.in -o requirements.lock --only-binary :all:"
    And "uv" was run 1 times

  Scenario: A uv lock that fails to compile is said and left
    Given a scratch directory
    And a file "requirements.in" holding "x"
    And a file "requirements.lock" holding "#    uv pip compile requirements.in -o requirements.lock"
    And a stand-in "uv" that fails, saying "no such wheel"
    When the nightly compiles again the locks made from "requirements.in"
    Then the result is "[]"
    And stderr mentions "requirements.lock could not be compiled again: no such wheel"

  Scenario: A uv lock is said and left when uv is not installed
    Given a scratch directory
    And a file "requirements.in" holding "x"
    And a file "requirements.lock" holding "#    uv pip compile requirements.in -o requirements.lock"
    And "uv" is not installed
    When the nightly compiles again the locks made from "requirements.in"
    Then the result is "[]"
    And stderr mentions "requirements.lock could not be compiled again: no uv installed"

  Scenario Outline: The lock's pubrules pin is read by its version alone, as pubfleet's board reads it
    When I find the pubrules pins in a lock pinning "<wheel>"
    Then the result is:
      """
      <found>
      """

    Examples:
      | wheel                                                                                    | found      |
      | https://github.com/Sustenaut/pubrules/releases/download/v0.45.0/pubrules-0.45.0-py3-none-any.whl | ["0.45.0"] |
      | https://github.com/Sustenaut/pubkit/releases/download/v0.41.1/pubkit-0.41.1-py3-none-any.whl     | []         |

  @rule:nightly.change-rows
  Rule: A raised run-time requirement is recorded as a change to users, and a test one is not

  Scenario: A nightly commit that raises a run-time requirement is recorded as changed
    Given a git repository whose pyproject.toml requires "pubint==0.27.4"
    And a pubrel that asks for a row for the package "demo", outside it
    When its pyproject.toml comes to require "pubint==0.27.5" and the nightly commits it
    Then pubrel add was run with the category "changed"

  Scenario: A nightly commit that moves only test requirements is recorded as internal
    Given a git repository whose pyproject.toml requires "pubint==0.27.4"
    And a pubrel that asks for a row for the package "demo", outside it
    When its pyproject.toml comes to want "pytest==9.1.0" for its tests and the nightly commits it
    Then pubrel add was run with the category "internal"

  Scenario: A nightly commit that raises a Cargo workspace requirement is recorded as changed
    Given a git repository whose Cargo.toml has the workspace requirement serde_json "1.0.150"
    And a pubrel that asks for a row for the package "demo", outside it
    When its Cargo.toml comes to have the workspace requirement serde_json "1.0.157" and the nightly commits it
    Then pubrel add was run with the category "changed"
