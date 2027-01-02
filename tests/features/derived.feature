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

  Scenario: A committed file the code moved past fails the check, which makes it again
    Given "source.txt" changes, and nothing makes "gen.txt" again
    When I run pubrules "derived" "--check"
    Then it fails
    And stderr mentions "gen.txt: out of date in the commit; run `pubrules derived --write` and commit it"
    And the file "gen.txt" holds "two"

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

  Scenario: A wheel's built files are made in the locked environment and checked to be in it
    Given its pyproject.toml has a [tool.pubdep] table for the package "demo"
    And the derived block says the files are built
    And pubrules.json's wheel block is '{"pypi": false}'
    When I run pubrules "sync"
    Then wheel.yml makes the built files with ".venv/bin/pubrules derived --write --built" before it builds the wheel
    And it installs the checkout itself first where the lock has no pubrules, as in pubrules' own repository
    And wheel.yml fails a wheel that lacks "demo/cublets.json"
    And wheel.yml does not look for "gen.txt" in the wheel, which is outside src/
