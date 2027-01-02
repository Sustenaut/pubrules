Feature: Generated files, committed or built
  A repository's generated files are the cublets record (cublets.json), where its
  pyproject.toml has a [tool.pubdep] table, and each file pubrules.json's derived
  block names. `pubrules derived` makes them, checks them, or lists them. They are
  committed unless the block says "built": true; then CI and the package build make
  them from the commit, and git ignores them, so they never conflict on a merge.

  Background:
    Given a git repository whose "gen.txt" is made from "source.txt" by "make.py"

  @rule:derived.current
  Rule: A committed generated file is what its command makes now

  Scenario: The cublets record and the block's files are listed, committed by default
    Given its pyproject.toml has a [tool.pubdep] table for the package "demo"
    When I run pubrules "derived" "--list"
    Then it succeeds
    And it lists "src/demo/cublets.json" made by "pubdep cublets --write", checked by "pubdep cublets --check", committed
    And it lists "gen.txt" made by "python3 make.py", committed

  Scenario: A [tool.pubdep] table naming no package that is there gives no cublets record
    Given its pyproject.toml has a [tool.pubdep] table for the package "demo"
    And the package it names has no directory
    When I run pubrules "derived" "--list"
    Then it succeeds
    And it lists only "gen.txt"

  Scenario: Committed files that are current pass the check
    When I run pubrules "derived" "--check"
    Then it succeeds
    And it prints "1 generated file, all current"

  Scenario: A committed file the code moved past fails the check, which leaves it as it was
    Given "source.txt" changes, and nothing makes "gen.txt" again
    When I run pubrules "derived" "--check"
    Then it fails
    And stderr mentions "gen.txt: out of date in the commit; run `pubrules derived --write` and commit it"
    And the file "gen.txt" holds "one"

  Scenario: A check leaves an edit that is not committed as it was
    Given the file "gen.txt" was edited by hand to "mine", not committed
    When I run pubrules "derived" "--check"
    Then it fails
    And the file "gen.txt" holds "mine"

  Scenario: A check whose write command spoils the file and fails leaves it as it was
    Given the derived block's file "gen.txt" is made by a command that spoils it and fails
    When I run pubrules "derived" "--check"
    Then it fails
    And the file "gen.txt" holds "one"

  Scenario: The cublets record is held to pubdep's rules
    Given its pyproject.toml has a [tool.pubdep] table for the package "demo"
    And a pubdep whose check fails
    When I run pubrules "derived" "--check"
    Then it fails
    And stderr mentions "src/demo/cublets.json: its check failed"

  Scenario: A write command that fails is said, and nothing else stops
    Given the derived block's file "gen.txt" is made by a command that fails
    When I run pubrules "derived" "--write"
    Then it fails
    And stderr mentions "gen.txt was not made: its write command failed"

  Scenario: A command that is not there is said
    Given the derived block's file "gen.txt" is made by "no-such-program"
    When I run pubrules "derived" "--check"
    Then it fails
    And stderr mentions "no-such-program"
    And stderr mentions "gen.txt: its write command failed"

  @rule:derived.built
  Rule: A built file is made by builds alone, never tracked

  Scenario: Built files are made by builds alone, and need no commit
    Given the derived block says the files are built
    And "gen.txt" is not committed
    When I run pubrules "derived" "--write" "--built"
    Then it succeeds
    And the file "gen.txt" holds "one"
    Given "source.txt" changes, and nothing makes "gen.txt" again
    When I run pubrules "derived" "--check"
    Then it succeeds
    And the file "gen.txt" holds "two"

  Scenario: --write --built leaves committed files alone
    Given "source.txt" changes, and nothing makes "gen.txt" again
    When I run pubrules "derived" "--write" "--built"
    Then it succeeds
    And the file "gen.txt" holds "one"

  Scenario: A built file its command does not make fails the check
    Given the derived block says the files are built
    And "gen.txt" is not committed
    And the derived block's file "gen.txt" is made by a command that makes nothing
    When I run pubrules "derived" "--check"
    Then it fails
    And stderr mentions "gen.txt: built, but its write command made no file"

  Scenario: --built goes with --write
    When I run pubrules "derived" "--check" "--built"
    Then it fails
    And stderr mentions "derived --built goes with --write"

  @rule:derived.sound-block
  Rule: A derived block that is wrong is refused, and a right one is what git and the wheel hold to

  Scenario Outline: A derived block that is wrong is refused
    Given pubrules.json's derived block is '<block>'
    When I run pubrules "derived" "--list"
    Then it fails
    And stderr mentions "<says>"

    Examples:
      | block                                                       | says                                                 |
      | []                                                          | the derived block is an object                       |
      | {"build": true}                                             | the derived block has no build                       |
      | {"built": "yes"}                                            | the derived block's built is true or false           |
      | {"files": {}}                                               | the derived block's files is a list                  |
      | {"files": ["gen.txt"]}                                      | the derived block's file 1 is an object              |
      | {"files": [{"path": "a", "write": ["x"], "how": 1}]}         | the derived block's file 1 has no how                |
      | {"files": [{"path": "../a", "write": ["x"]}]}                | the derived block's file 1's path is a file of the repository |
      | {"files": [{"path": ".github/workflows/a.yml", "write": ["x"]}]} | the derived block's file 1's path is a file of the repository |
      | {"files": [{"path": "a", "write": "make a"}]}                | the derived block's file 1's write is a command      |
      | {"files": [{"path": "a", "write": ["x"], "check": []}]}      | the derived block's file 1's check is a command      |

  Scenario: sync refuses a derived block that is wrong
    Given pubrules.json's derived block is '{"built": 1}'
    When I run pubrules "sync"
    Then it fails
    And stderr mentions "pubrules.json: the derived block's built is true or false"

  Scenario: sync stops tracking a built file and has git ignore it
    Given the derived block says the files are built
    And a .gitignore whose last line has no line end
    When I run pubrules "sync" "--check"
    Then it fails
    And stderr mentions "does not ignore gen.txt, which builds make"
    And stderr mentions "gen.txt is built (pubrules.json derived), but the commit carries it"
    When I run pubrules "sync"
    Then the file ".gitignore" includes "/gen.txt" once
    And the file ".gitignore" includes "/scratch" once
    And git no longer tracks "gen.txt", which is still there
    When I run pubrules "sync" "--check"
    Then stderr does not mention "gen.txt"

  Scenario: A wheel's built files are made in the locked environment and held to what the release records
    Given its pyproject.toml has a [tool.pubdep] table for the package "demo"
    And the derived block says the files are built
    And pubrules.json's wheel block is '{"pypi": false}'
    When I run pubrules "sync"
    Then wheel.yml makes the built files with ".venv/bin/pubrules derived --write --built" before it builds the wheel
    And wheel.yml holds the wheel to what the release records before it attaches it

  @rule:built_sums.signed
  Rule: A release records the SHA-256 of each built file, and is held to it

  Scenario: The built files' SHA-256s are one line, whatever the commands that make them print
    Given the derived block says the files are built
    And "gen.txt" is not committed
    And the command that makes "gen.txt" prints "made it" too
    When I run pubrules "derived" "--sums"
    Then it succeeds
    And it prints the SHA-256 of "one" as the sum of "gen.txt", and nothing else
    And stderr mentions "made it"

  Scenario: With no built file there is nothing to record
    When I run pubrules "derived" "--sums"
    Then it fails
    And it prints nothing on stdout
    And stderr mentions "no file here is built"

  Scenario: A copy that was there does not stand in for one the command didn't make here
    Given the derived block says the files are built
    And the derived block's file "gen.txt" is made by a command that makes nothing
    When I run pubrules "derived" "--sums"
    Then it fails
    And it prints nothing on stdout
    And stderr mentions "no gen.txt"

  Scenario Outline: sync has the release record the built files
    Given the derived block says the files are built
    And "gen.txt" is not committed
    And its release.json is '<release>'
    When I run pubrules "sync"
    Then release.json's <where> has the security facts "<facts>"
    When I run pubrules "sync" "--check"
    Then stderr does not mention "release.json does not record"

    Examples:
      | release | where | facts |
      | {"name": "demo"} | top | built files |
      | {"name": "demo", "security": {"facts": [{"name": "a", "run": "b"}, {"name": "built files", "run": "old"}]}} | top | a, built files |
      | {"packages": [{"name": "x"}, {"name": "demo", "manifest": {"path": "pyproject.toml"}}]} | top | built files |
      | {"packages": [{"name": "demo", "manifest": {"path": "pyproject.toml"}, "security": {"checks": []}}]} | package | built files |

  Scenario: sync --check says that a release doesn't record the built files
    Given the derived block says the files are built
    And its release.json is '{"name": "demo"}'
    When I run pubrules "sync" "--check"
    Then it fails
    And stderr mentions "release.json does not record the files builds make"

  Scenario: A repository that builds nothing records nothing
    Given its release.json is '{"name": "demo"}'
    When I run pubrules "sync" "--check"
    Then stderr does not mention "release.json does not record"

  Scenario Outline: The built files are compared with the release's one line of them
    Given the derived block says the files are built
    And "gen.txt" is not committed
    And its pyproject.toml is at version "1.2.0"
    And its CHANGELOG.md's release "<version>" has the change "<change>" and the security lines "<lines>"
    When I run pubrules "derived" "--recorded"
    Then it exits <code>
    And what it says includes "<says>"

    Examples:
      | version | change | lines                                | code | says                                         |
      | 1.2.0   | a fix  | gen.txt=one                          | 0    | the built files made here are those          |
      | 1.2.0   | a fix  | gen.txt=two                          | 1    | but the release records sha256:              |
      | 1.2.0   | a fix  | gen.txt=one,more.txt=one             | 1    | more.txt: the release records it, but it is no built file here |
      | 1.2.0   | a fix  | more.txt=one                         | 1    | gen.txt: built, but the release does not record it |
      | 1.2.0   | a fix  | none                                 | 1    | records its built files 0 times              |
      | 1.2.0   | a fix  | gen.txt=one gen.txt=one              | 1    | records its built files 2 times              |
      | 1.2.0   | a fix  | unreadable                           | 1    | records its built files as something else    |
      | 1.1.0   | a fix  | gen.txt=one                          | 1    | CHANGELOG.md has no release 1.2.0            |
      | 1.2.0   | gen.txt=one | none                            | 1    | records its built files 0 times              |

  Scenario Outline: A package whose own program makes its built file has it wherever the file is made again
    Given the derived block says the files are built
    And "gen.txt" is not committed
    And its lock installs pubrules, and "gen.txt" is made by "demo-make", the checkout's own program
    And its pyproject.toml is at version "1.2.0"
    And its CHANGELOG.md's release "1.2.0" has the change "a fix" and the security lines "gen.txt=one"
    When the steps of <workflow> that make the built files run
    Then they succeed, and the file "gen.txt" holds "one"

    Examples:
      | workflow       |
      | wheel.yml      |
      | job-tested.yml |

  Scenario Outline: A wheel is held to what the release records
    Given its pyproject.toml has a [tool.pubdep] table for the package "demo"
    And the derived block says the files are built
    And its pyproject.toml is at version "1.2.0"
    And its CHANGELOG.md's release "1.2.0" has the change "a fix" and the security lines "gen.txt=one,src/demo/cublets.json=one"
    And a wheel "demo.whl" whose "demo/cublets.json" holds "<inside>"
    When I run pubrules "derived" "--wheel" "demo.whl"
    Then it exits <code>
    And what it says includes "<says>"

    Examples:
      | inside  | code | says                                                        |
      | one     | 0    | the built files in demo.whl are those the release records   |
      | two     | 1    | src/demo/cublets.json: demo.whl has sha256:                 |
      | nothing | 1    | src/demo/cublets.json: demo.whl lacks it                    |

  @rule:standard.made-where-run
  Rule: pubrules' own standard.json is made in the checkout its command runs in

  Scenario: standard.json is made in the folder it runs in, not where pubrules is installed from
    Given a folder that holds only the standard's text
    When python -m pubrules.standard runs there
    Then the folder's src/pubrules/standard.json is made, and is pubrules' own
