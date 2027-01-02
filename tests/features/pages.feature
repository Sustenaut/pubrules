Feature: The generated sections of SECURITY.md
  What a SECURITY.md says of CI, releases and the code is made from the files that decide it,
  by one set of rules for every package. `pubrules sync` makes it and `sync --check` holds it,
  so no page says what the repository doesn't do. The rest of the page is a person's.

  @rule:pages.made
  Rule: A section is what its sources give, and everything outside it stays as it was written

  Scenario: A new page has every section, and says which part a person writes
    Given a Rust package "demo" on GitHub as "example-org/demo"
    When I run pubrules "pages" "--start"
    Then it succeeds
    And the file "SECURITY.md" includes "https://github.com/example-org/demo/security/advisories/new"
    And the file "SECURITY.md" includes "## What demo protects against"
    And the file "SECURITY.md" includes "Nobody has written this part yet"
    And the page has the sections "report, versions, checks, releases, code"
    When I run pubrules "pages" "--check"
    Then it succeeds

  Scenario: The table says on which events each check runs
    Given a Rust package "demo" on GitHub as "example-org/demo"
    And its SECURITY.md is started
    Then the page's table says
      | check                                                                             | pr  | queue | main | nightly |
      | Formatting                                                                        | yes | yes   | yes  | yes     |
      | The Rust tests, on Linux, macOS and Windows                                       | yes | yes   | yes  | yes     |
      | A build on the oldest Rust version the crates support                             | no  | yes   | yes  | yes     |
      | Fuzzing, after a replay of every input that once found a bug                      | no  | yes   | yes  | yes     |
      | The Rust tests, emulated, on `i686-unknown-linux-gnu` and `s390x-unknown-linux-gnu` | no  | yes   | yes  | yes     |
      | GitHub's review of the dependencies a change adds                                 | yes | no    | no   | no      |
      | The Rust tests on the latest stable and beta Rust                                 | no  | no    | no   | yes     |

  Scenario: A job that moves to another event changes the page with the workflow
    Given a Rust package "demo" on GitHub as "example-org/demo"
    And its SECURITY.md is started
    When its ci block becomes '{"jobs": {"fuzz": {"events": ["pr", "queue", "main", "nightly"]}}}'
    And I run pubrules "sync" "--check"
    Then it fails
    And stderr mentions "SECURITY.md's generated sections are out of date"
    When I run pubrules "sync"
    Then it succeeds
    And the page's table says
      | check                                                        | pr  | queue | main | nightly |
      | Fuzzing, after a replay of every input that once found a bug | yes | yes   | yes  | yes     |
    When I run pubrules "pages" "--check"
    Then it succeeds

  Scenario: What a person wrote stays, and what they changed in a section is made again
    Given a Rust package "demo" on GitHub as "example-org/demo"
    And its SECURITY.md is started
    When a person writes "An attacker may control every byte of the input." in the page
    And a person changes "is forbidden" to "is welcome" in the page
    And I run pubrules "pages" "--check"
    Then it fails
    When I run pubrules "sync"
    Then the file "SECURITY.md" includes "An attacker may control every byte of the input."
    And the file "SECURITY.md" includes "`unsafe` code is forbidden"

  Scenario: A page behind a symbolic link is written where it is
    Given a Rust package "demo" on GitHub as "example-org/demo"
    And its SECURITY.md is started
    And the page is a symbolic link to "docs/security.md"
    When a person changes "is forbidden" to "is welcome" in the page
    And I run pubrules "pages" "--write"
    Then it succeeds
    And the page is still a symbolic link
    And the file "docs/security.md" includes "`unsafe` code is forbidden"

  Scenario: A repository's own make target is told by its help
    Given a Rust package "demo" on GitHub as "example-org/demo"
    And its Makefile has "guard-floats: ## No f32 or f64 | anywhere"
    When its ci block becomes '{"with": {"gates": "guard-floats"}}'
    And its SECURITY.md is started
    Then the file "SECURITY.md" includes "| `make guard-floats`: No f32 or f64 \| anywhere | yes | yes | yes | yes |"

  Scenario: A Python package says what it has, and has no section on Rust code
    Given a Python package "demo" on GitHub as "example-org/demo"
    When I run pubrules "pages" "--start"
    Then it succeeds
    And the page has the sections "report, versions, checks, releases"
    And the file "SECURITY.md" includes "The tests pass (`make functional`), and the files pubrules manages are current"
    And the file "SECURITY.md" includes "release.json names no security check to run as the release is cut. CI audits the locked dependencies before that, on every pull request."

  Scenario Outline: Every other workflow has a line that says when it runs
    Given a Rust package "demo" on GitHub as "example-org/demo"
    And its workflow "other.yml" is named "other" and runs on '<on>'
    When I run pubrules "pages" "--start"
    Then it succeeds
    And the file "SECURITY.md" includes "<line>"

    Examples:
      | on                                         | line                                                   |
      | pull_request                               | - `other.yml` runs on a pull request.                  |
      | {"push": {"branches": ["main"]}}           | - `other.yml` runs on a push to `main`.                |
      | {"push": {"tags": ["v*"]}}                 | - `other.yml` runs on a push of tags like `v*`.        |
      | {"push": {"branches": ["main"], "paths": ["src/**"]}} | - `other.yml` runs on a push to `main` that changes certain files. |
      | {"push": {"branches": "main", "tags": ["v*"], "paths": ["src/**"]}} | - `other.yml` runs on a push to `main` that changes certain files and on a push of tags like `v*`. |
      | {"push": {"paths-ignore": ["docs/**"]}}    | - `other.yml` runs on every push that changes certain files. |
      | {"push": {"branches-ignore": ["main"]}}    | - `other.yml` runs on a push to any branch but `main`. |
      | {"pull_request": {"branches": ["main"], "paths": ["src/**"]}} | - `other.yml` runs on a pull request into `main` that changes certain files. |
      | {"pull_request": {"types": ["opened", "labeled"]}} | - `other.yml` runs on a pull request (opened, labeled). |
      | {"release": {"types": ["published"]}}      | - `other.yml` runs when a release is published.        |
      | {"release": {}}                            | - `other.yml` runs on any change to a release.         |
      | {"merge_group": {"types": ["checks_requested"]}} | - `other.yml` runs in the merge queue.           |
      | {"schedule": [{"cron": "5 4 * * *"}]}      | - `other.yml` runs every day.                          |
      | {"schedule": [{"cron": "5 4 * * 1"}]}      | - `other.yml` runs on a schedule.                      |
      | {"workflow_run": {"workflows": ["ci"]}}    | - `other.yml` runs after `ci` has run.                 |
      | ["workflow_dispatch", "merge_group"]       | - `other.yml` runs when a person starts it and in the merge queue. |
      | workflow_call                              | Only other workflows start `other.yml`.                |

  Scenario: The jobs of ci.yml that the table doesn't have are told under it
    Given a Rust package "demo" on GitHub as "example-org/demo"
    And its ci.yml has the release job too
    When I run pubrules "pages" "--start"
    Then it succeeds
    And the file "SECURITY.md" includes "- `release`, on a pull request, runs `pubrel check`, which holds that a change to the code records what it changes and that a release is signed and has the version its changes require."
    And the file "SECURITY.md" includes "On a push to `main` it tags the version that was released, which it has the right to do."
    When its ci.yml has the job "smoke" named "ci / smoke" too
    And I run pubrules "pages" "--write"
    Then the file "SECURITY.md" includes "- `smoke` (ci / smoke) is this repository's own."
    When its ci.yml has the job "probe" named "" too
    And I run pubrules "pages" "--check"
    Then it fails
    And stderr mentions "the job probe of .github/workflows/ci.yml has no name"

  Scenario: Overflow checks are told for each way a crate is built
    Given a Rust package "demo" on GitHub as "example-org/demo"
    And its workspace has the library "demo-core" and the program "demo-cli"
    When I run pubrules "pages" "--start"
    Then it succeeds
    And the file "SECURITY.md" includes "`unsafe` code is not forbidden in `demo-cli` and `demo-core`, and is in every other published crate's own code."
    And the file "SECURITY.md" includes "Programs built in this repository keep integer overflow checks in a release build. `cargo install` builds `demo-cli` without them"
    And the file "SECURITY.md" includes "A program that uses a crate from here as a library sets that itself."

  Scenario: The quality audit finds no claim on a new page that the workflows don't bear out
    Given a Rust package "demo" on GitHub as "example-org/demo"
    And its SECURITY.md is started
    Then the audit's check of SECURITY.md finds nothing

  @rule:pages.whole
  Rule: A page with one generated section has every section that applies, once, or it is refused

  Scenario: A page with no generated section is the repository's own
    Given a Rust package "demo" on GitHub as "example-org/demo"
    And a file "SECURITY.md" holding "# Security"
    When I run pubrules "pages" "--check"
    Then it succeeds
    When I run pubrules "pages" "--write"
    Then the file "SECURITY.md" holds "# Security"

  Scenario: A page that is there is never started again
    Given a Rust package "demo" on GitHub as "example-org/demo"
    And a file "SECURITY.md" holding "# Security"
    When I run pubrules "pages" "--start"
    Then it fails
    And stderr mentions "SECURITY.md is already here"
    And the file "SECURITY.md" holds "# Security"

  Scenario Outline: A page whose sections are not whole is refused, and not written
    Given a Rust package "demo" on GitHub as "example-org/demo"
    And its SECURITY.md is started
    When a person changes "<from>" to "<to>" in the page
    And I run pubrules "pages" "--write"
    Then it fails
    And stderr mentions "<message>"
    And the page is as the person left it

    Examples:
      | from                              | to                             | message                                       |
      | pubrules:begin code               | pubrules:begin cod             | not pairs of a begin and an end               |
      | <!-- pubrules:end code -->        |                                | not pairs of a begin and an end               |
      | pubrules:begin versions -->       | pubrules:begin report -->      | not pairs of a begin and an end               |
      | <!-- pubrules:begin code -->      | <!--  pubrules:begin code -->  | not pairs of a begin and an end               |
      | pubrules:begin code -->           | pubrules:begins code -->       | not pairs of a begin and an end               |

  Scenario Outline: A section the page may not have, or has twice, is named, and so is the one it lacks
    Given a Rust package "demo" on GitHub as "example-org/demo"
    And its SECURITY.md is started
    When a person names the section "versions" "<name>" in the page
    And I run pubrules "sync" "--check"
    Then it fails
    And stderr mentions "<message>"
    And stderr mentions "it has no section versions; put these two lines where it belongs: <!-- pubrules:begin versions --> <!-- pubrules:end versions -->"
    When I run pubrules "pages" "--write"
    Then it fails
    And the page is as the person left it

    Examples:
      | name     | message                                 |
      | report   | it has the section report 2 times       |
      | promises | pubrules makes no section promises here |

  @rule:pages.words
  Rule: What the rules have no words for stops the page, and pubrules' own jobs all have words

  Scenario: Every job, make target and default of pubrules' CI has its words
    Then each CI job pubrules has is described, and no other
    And each job pubrules writes into ci.yml beside the plan's is described, and no other
    And each make target of the Rust standard that CI runs is described, and no other
    And what a job runs where the ci block doesn't say is what its workflow runs
    And each kind of file CI's plan leaves unread is described, and no other

  Scenario Outline: A workflow the rules can't tell about is named
    Given a Rust package "demo" on GitHub as "example-org/demo"
    And its workflow "other.yml" is named "<name>" and runs on '<on>'
    When I run pubrules "pages" "--start"
    Then it fails
    And stderr mentions "<message>"
    And the file "SECURITY.md" does not exist

    Examples:
      | name  | on           | message                                        |
      |       | pull_request | .github/workflows/other.yml has no name        |
      | other | gollum       | no words for the event gollum                  |
      | other | {"push": {"tags-ignore": ["v*"]}} | no words for tags-ignore under push |
      | other | {"push": {"branches": ["!old"]}}  | no words for branches under push    |
      | other | {"workflow_run": {"workflows": ["ci"], "types": ["requested"]}} | no words for types under workflow_run |

  Scenario: A workflow that isn't YAML is named, with the line, since GitHub doesn't run it
    Given a Rust package "demo" on GitHub as "example-org/demo"
    And its workflow "other.yml" has the line "run: pip install --only-binary :all: -r lock"
    When I run pubrules "pages" "--start"
    Then it fails
    And stderr mentions ".github/workflows/other.yml isn't YAML, so GitHub doesn't run it: line 1, mapping values are not allowed here"
    And the file "SECURITY.md" does not exist

  Scenario: A repository whose address nothing names is told
    Given a Rust package "demo" with no address
    When I run pubrules "pages" "--start"
    Then it fails
    And stderr mentions "section report: no manifest names the repository's address on GitHub"

  Scenario: Without an address in the manifest, the page names the repository it was cloned from
    Given a Rust package "demo" with no address
    And the origin remote is "git@github.com:example-org/demo.git"
    When I run pubrules "pages" "--start"
    Then it succeeds
    And the file "SECURITY.md" includes "https://github.com/example-org/demo/security/advisories/new"

  @rule:pages.readme
  Rule: A README has the sections a person put there, each made from the package beside it

  Scenario: A Python package's README says how to install it, and the rest from its manifest
    Given a Python package "demo" on GitHub as "example-org/demo"
    And its pyproject.toml has the command "demo-run" and goes to PyPI
    And its SECURITY.md is started
    And its README has the sections "install, minimum, versioning, security, licence"
    When I run pubrules "sync" "--check"
    Then it fails
    And stderr mentions "README.md's generated sections are out of date"
    When I run pubrules "pages" "--write"
    Then it succeeds
    And the file "README.md" includes "pip install demo"
    And the file "README.md" includes "It installs the command `demo-run`."
    And the file "README.md" includes "The oldest Python version it runs on is `requires-python` in [`pyproject.toml`](https://github.com/example-org/demo/blob/main/pyproject.toml)."
    And the file "README.md" includes "What each release changed is in [`CHANGELOG.md`](https://github.com/example-org/demo/blob/main/CHANGELOG.md)."
    And the file "README.md" includes "[privately](https://github.com/example-org/demo/security/advisories/new)"
    And the file "README.md" includes "Licensed under Apache-2.0: see [`LICENSE`](https://github.com/example-org/demo/blob/main/LICENSE)."
    When I run pubrules "pages" "--check"
    Then it succeeds

  Scenario: Each package of a workspace has its own, with what it inherits
    Given a Rust package "demo" on GitHub as "example-org/demo"
    And its workspace releases the library "demo-core" and the program "demo-cli"
    And the README in "crates/demo-core" has the sections "install, minimum, versioning, licence"
    And the README in "crates/demo-cli" has the sections "install, minimum, versioning, licence"
    When I run pubrules "pages" "--write"
    Then it succeeds
    And the file "crates/demo-core/README.md" includes "cargo add demo-core"
    And the file "crates/demo-core/README.md" includes "`rust-version` in [`Cargo.toml`](https://github.com/example-org/demo/blob/main/Cargo.toml). CI builds it on that version."
    And the file "crates/demo-core/README.md" includes "[`crates/demo-core/CHANGELOG.md`]"
    And the file "crates/demo-core/README.md" includes "Licensed under MIT"
    And the file "crates/demo-cli/README.md" includes "cargo install --locked demo-cli"
    And the file "crates/demo-cli/README.md" includes "gh attestation verify ARCHIVE --repo example-org/demo"

  Scenario: A Node package is installed from a release's tag
    Given a Node package "demo" on GitHub as "example-org/demo"
    And its README has the sections "install, minimum, versioning"
    When I run pubrules "pages" "--write"
    Then it succeeds
    And the file "README.md" includes "npm install --save-exact github:example-org/demo#vX.Y.Z"
    And the file "README.md" includes "`engines.node` in [`package.json`]"

  Scenario: The comments in a code block or between backticks are only shown
    Given a Python package "demo" on GitHub as "example-org/demo"
    And its README only shows the comments
    When I run pubrules "pages" "--write"
    Then it succeeds
    And its README is as it was
    When I run pubrules "pages" "--check"
    Then it prints "neither SECURITY.md nor a README has a generated section"

  Scenario: Three backticks within a line open no code block, so the section after them is made
    Given a Python package "demo" on GitHub as "example-org/demo"
    And its SECURITY.md is started
    And its README has a section between code within a line and a code block
    When I run pubrules "pages" "--check"
    Then it fails
    And stderr mentions "README.md's generated sections are out of date"
    When I run pubrules "pages" "--write"
    Then the file "README.md" includes "Please report a vulnerability"
    When I run pubrules "pages" "--check"
    Then it succeeds
    And it prints "the generated sections of SECURITY.md and README.md are current"

  Scenario: A released package's README has every section something can answer, once it has one
    Given a Python package "demo" on GitHub as "example-org/demo"
    And its pyproject.toml has the command "demo-run" and goes to PyPI
    And its README has the sections "install, minimum, licence"
    When I run pubrules "sync" "--check"
    Then it fails
    And stderr mentions "README.md: it has no section versioning; `pubrules pages --start` puts it there"
    And stderr does not mention "no section security"

  Scenario: pages --start puts the sections in a README a person wrote, and lists what it says twice now
    Given a Python package "demo" on GitHub as "example-org/demo"
    And its pyproject.toml has the command "demo-run" and goes to PyPI
    And a file "README.md" holding:
      """
      # demo

      It paints.

      ## Use

      Run `pip install demo==0.3.1`, then `demo-run`. It needs Python 3.11 or later.

      ## License

      Apache, as the file says.
      """
    When I run pubrules "pages" "--start"
    Then it succeeds
    And it prints "updated  README.md (new: install, versioning, minimum, security and licence)"
    And it prints "look at  README.md: "Run `pip install demo==0.3.1`, then `demo-run`. It needs Python 3.11 or later." (it names a version, which the next release makes old; write X.Y.Z, or take it out)"
    And it prints "look at  README.md: "Apache, as the file says." (it stands under "License", where the section licence is now)"
    And the README has the headings "demo, Installing, Use, License, Versioning, Minimum version, Security"
    And the file "README.md" includes "Apache, as the file says."
    When I run pubrules "pages" "--start"
    Then it succeeds
    And the README is as the first run left it
    And it prints "Run `pip install demo==0.3.1`"

  Scenario Outline: An example that names a version of the package itself is refused
    Given a Python package "demo" on GitHub as "example-org/demo"
    And its README has the sections "versioning" and the line "<line>"
    When I run pubrules "pages" "--write"
    Then it <ends>
    And stderr <says> "names a version of the package"

    Examples:
      | line                                                                 | ends     | says             |
      | pip install demo[extra]==0.3.1                                       | fails    | mentions         |
      | https://cdn.example/gh/example-org/demo@v0.3.1/a.js                  | fails    | mentions         |
      | pip install git+https://github.com/example-org/demo.git@v0.3.1       | fails    | mentions         |
      | cargo install --locked demo --version 0.3.1                          | fails    | mentions         |
      | cargo install --version 0.3.1 demo                                   | fails    | mentions         |
      | cargo install --git https://github.com/example-org/demo --tag v0.3.1 | fails    | mentions         |
      | demo = "0.3"                                                         | fails    | mentions         |
      | demo = "=0.3.1"                                                      | fails    | mentions         |
      | "demo": "^0.3.1"                                                     | fails    | mentions         |
      | demo = { git = "https://example.org/d", tag = "v0.3.1" }             | fails    | mentions         |
      | https://github.com/example-org/demo/releases/download/v0.3.1/a.whl   | fails    | mentions         |
      | pip install demo==X.Y.Z                                              | succeeds | does not mention |
      | cargo install demo --version X.Y.Z                                   | succeeds | does not mention |
      | pip install other-demo==0.3.1                                        | succeeds | does not mention |
      | npm install @other/demo@2.1.0                                        | succeeds | does not mention |
      | https://cdn.example/gh/other/demo@v2.1.0/a.js                        | succeeds | does not mention |
      | cargo install --locked other --version 0.3.1 # for demo              | succeeds | does not mention |

  Scenario: pages --start keeps the sections of a heading the README ends with under it
    Given a Python package "demo" on GitHub as "example-org/demo"
    And a file "README.md" holding:
      """
      # demo

      ## Security
      """
    When I run pubrules "pages" "--start"
    Then it succeeds
    And the README has "security" under "Security" and "versioning" under "Versioning"

  Scenario: The README of a package nothing releases is left alone
    Given a Python package "demo" on GitHub as "example-org/demo"
    And nothing releases it
    And a file "README.md" holding "# demo"
    When I run pubrules "pages" "--start"
    Then it succeeds
    And the file "README.md" holds "# demo"

  Scenario Outline: A section nothing in the repository can answer is named, and nothing is written
    Given a Python package "demo" on GitHub as "example-org/demo"
    And its README has the sections "<section>"
    When I run pubrules "pages" "--write"
    Then it fails
    And stderr mentions "pubrules: README.md: <message>"
    And its README is as it was

    Examples:
      | section    | message                                                  |
      | install    | section install: nothing beside this README is published |
      | minimum    | section minimum: no manifest beside this README          |
      | security   | section security: there is no SECURITY.md to point to    |
      | licence    | section licence: the manifests beside this README name no licence |
      | colours    | pubrules makes no section colours here                   |
      | install, install | it has the section install 2 times                 |

  @rule:pages.commands
  Rule: interface.json is what the installed programs say of themselves, and a README's commands are made from it

  Scenario: The section has every command, option and variable, and interface.json one command a line
    Given a Python package "demo" on GitHub as "example-org/demo"
    And its program "demo" describes itself
    And its README has the sections "commands, versioning"
    When I run pubrules "pages" "--write" "--programs"
    Then it succeeds
    And the file "README.md" includes "| `demo paint [COLOUR...]` | Paint a \*wall\*, `a\|b` at a time. | files on this computer |"
    And the file "README.md" includes "| `demo shared wash` | Wash it. | something beyond this computer, once you say yes |"
    And the file "README.md" includes "Only CI and other programs run `demo tick`."
    And the file "README.md" includes "| `-s`, `--size OLD NEW` | how large (required) |"
    And the file "README.md" includes "| `DEMO_HOME` | where paint is |"
    And interface.json has a line for the program and for each of "paint, shared wash, tick"
    And interface.json has no version

  Scenario: What every program built with pubcli shares is in neither file
    Given a Python package "demo" on GitHub as "example-org/demo"
    And its program "demo" describes itself
    And its README has the sections "commands, versioning"
    When I run pubrules "pages" "--write" "--programs"
    Then the file "README.md" includes "`--check` shows whether a command would change files here"
    And the file "README.md" includes "the exit codes are in [pubcli's rules]"
    Given a newer pubcli words what it gives "demo" differently, and says more
    When I run pubrules "pages" "--check" "--programs"
    Then it succeeds

  Scenario: What counts as shared is what the pinned pubcli gives a program that declares nothing itself
    When a program with one command of each kind is built with pubcli
    Then interface.json would have none of its options but those for what each command changes
    And none of those options would be in the section

  Scenario: sync makes the section from interface.json, with no program installed
    Given a Python package "demo" on GitHub as "example-org/demo"
    And its program "demo" describes itself
    And its README has the sections "commands, versioning"
    When I run pubrules "pages" "--write" "--programs"
    Given the program "demo" is gone
    When a person changes "Wash it." to "Wash nothing." in the README
    And I run pubrules "pages" "--check"
    Then it fails
    And stderr mentions "README.md's generated sections are out of date"
    When I run pubrules "pages" "--write"
    Then it succeeds
    And the file "README.md" includes "| `demo shared wash` | Wash it. |"

  Scenario: A command that changes puts interface.json out of date, and derived makes both again
    Given a Python package "demo" on GitHub as "example-org/demo"
    And its program "demo" describes itself
    And its README has the sections "commands, versioning"
    When I run pubrules "derived" "--write"
    Then it succeeds
    When I run pubrules "derived" "--check"
    Then it succeeds
    Given its program "demo" has the option "--dry" too
    When I run pubrules "pages" "--check" "--programs"
    Then it fails
    And stderr mentions "interface.json is out of date; run `pubrules derived --write`"
    When I run pubrules "derived" "--check"
    Then it fails
    And stderr mentions "interface.json: out of date in the commit; run `pubrules derived --write`"
    When I run pubrules "derived" "--write"
    Then the file "README.md" includes "`--dry`"
    When I run pubrules "pages" "--write"
    And I run pubrules "pages" "--check"
    Then it succeeds

  Scenario Outline: A section with no interface.json it can be made from is refused
    Given a Python package "demo" on GitHub as "example-org/demo"
    And <state>
    And its README has the sections "commands, versioning"
    When I run pubrules "pages" "--check"
    Then it fails
    And stderr mentions "pubrules: README.md: section commands: <message>"
    And its README is as it was

    Examples:
      | state                                       | message                                                          |
      | its manifest installs the program "demo"    | it is made from interface.json, which isn't here                 |
      | its interface.json is of another schema     | interface.json isn't one this pubrules reads                     |
      | it installs no program                      | the manifest beside this README installs no Python program        |

  Scenario Outline: A program that can't say what it does leaves both files as they were
    Given a Python package "demo" on GitHub as "example-org/demo"
    And its program "demo" <does>
    And its README has the sections "commands, versioning"
    When I run pubrules "pages" "--write" "--programs"
    Then it fails
    And stderr mentions "pubrules: interface.json: <message>"
    And its README is as it was

    Examples:
      | does                        | message                                                |
      | isn't installed             | demo isn't installed here                              |
      | doesn't know --describe     | demo --describe does not answer with pubcli.describe/1 |
