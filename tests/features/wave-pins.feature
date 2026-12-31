Feature: Between two tiers of a release wave, a repository moves to what the wave has just released, and to nothing else
  One approval covers a whole wave, and with it the version updates the wave makes
  between its tiers. So `pubrules wave-pins` moves only the packages it is
  given, to exactly the versions it is given. Every other version a lock has
  stays, unless a new version of ours needs another one. Where that can't be
  done it exits 3, commits nothing, and the repository goes on as it is.
  The time in these scenarios is noon of 2026-12-27.

  Background:
    Given an empty repository
    And it is noon on 2026-12-27

  @rule:wave_pins.only-what-was-released
  Rule: Only the packages the wave released move, and only to those versions

  Scenario: The package the wave released moves to that version, though a newer one is out, and no other moves
    Given PyPI has "pubtestrules" 0.9.1 of "2026-11-01", 0.9.2 of "2026-12-27" and 0.9.3 of "2026-12-27"
    And PyPI has "pubint" 0.30.0 of "2026-11-01" and 0.31.0 of "2026-12-27"
    And PyPI has "demo" 1.0 of "2026-11-01" and 1.1 of "2026-11-02"
    And the requirements "pubtestrules==0.9.1, pubint==0.30.0, demo", locked as "pubtestrules==0.9.1, pubint==0.30.0, demo==1.0"
    When the wave released "o/pubtest" 0.9.2, whose wheel is "pubtestrules", and the pins move
    Then it succeeds
    And it moved "tests/requirements.txt: pubtestrules 0.9.1 -> 0.9.2" and nothing outside
    And the lock pins "pubtestrules==0.9.2, pubint==0.30.0, demo==1.0"
    And one commit "Move to the versions this release wave released" holds it
    And the pull request's body lists "pubtestrules 0.9.1 -> 0.9.2"

  Scenario: A pin with extras moves, and so does a package only the lock has
    Given PyPI has "pubint" 0.30.0 of "2026-11-01" and 0.31.0 of "2026-12-27"
    And PyPI has "pubbase" 0.3.0 of "2026-11-01"
    And PyPI also has "pubbase" 0.3.1 of "2026-12-27", which needs "pubint"
    And PyPI has "demo" 1.0 of "2026-11-01", which needs "pubbase"
    And the requirements "pubint[testing]==0.30.0, demo", locked as "pubint==0.30.0, pubbase==0.3.0, demo==1.0"
    When the wave released "o/integrations" 0.31.0 as "pubint" and "o/pubbase" 0.3.1 as "pubbase", and the pins move
    Then it succeeds
    And the lock pins "pubint==0.31.0, pubbase==0.3.1, demo==1.0"
    And the pull request's body lists "pubint[testing] 0.30.0 -> 0.31.0"
    And the pull request's body lists "pubbase 0.3.0 -> 0.3.1"

  Scenario: What pubrules' own requirements pin is left to pubrules
    Given PyPI has "pubdep" 0.4.1 of "2026-11-01" and 0.5.0 of "2026-12-27"
    And the requirements "pubdep", locked as "pubdep==0.4.1"
    And a file "tests/requirements-pubrules.txt" holding "pubdep==0.4.1"
    When the wave released "o/pubdep" 0.5.0, whose wheel is "pubdep", and the pins move
    Then it succeeds
    And it moved nothing, and nothing outside

  Scenario: A workflow of a repository the wave released moves to that version, and another's stays
    Given a workflow that uses "o/somelib" and "o/other" at v0.1.0
    When the wave released "o/somelib" 0.2.0, whose wheel is "somelib", and the pins move
    Then it succeeds
    And the workflow uses "o/somelib" at v0.2.0 and "o/other" at v0.1.0

  Scenario: A workflow of pubrules stays when the wave did not release pubrules
    Given a workflow that uses "Sustenaut/pubrules" and "o/other" at v0.0.1
    When the wave released "o/somelib" 0.2.0, whose wheel is "somelib", and the pins move
    Then it succeeds
    And it moved nothing, and nothing outside

  Scenario Outline: A crate moves to the version the wave released, and another crate stays: <slug>
    Given a Cargo.lock with "my-core" 1.0.0, a crate pubrules.json pins
    And cargo stands in, moving a crate to the version it is told
    When the wave released "<slug>" 1.0.1, which has no wheel, and the pins move
    Then it succeeds
    And the Cargo.lock has "my-core" <version>

    Examples:
      | slug      | version |
      | o/my-core | 1.0.1   |
      | o/other   | 1.0.0   |

  Scenario: A repository that pins none of them is left as it is
    Given PyPI has "demo" 1.0 of "2026-11-01" and 1.1 of "2026-11-02"
    And the requirements "demo", locked as "demo==1.0"
    When the wave released "o/pubtest" 0.9.2, whose wheel is "pubtestrules", and the pins move
    Then it succeeds
    And it moved nothing, and nothing outside
    And nothing was committed

  @rule:wave_pins.others-only-when-needed
  Rule: A package of others moves only where the new version needs it, to one old enough

  Scenario: What the new version needs moves, and is named; the rest stays
    Given PyPI has "helper" 1.0 of "2026-11-01", 2.0 of "2026-12-01" and 2.1 of "2026-12-27"
    And PyPI has "demo" 1.0 of "2026-11-01" and 1.1 of "2026-11-02"
    And PyPI has "pubtestrules" 0.9.1 of "2026-11-01"
    And PyPI also has "pubtestrules" 0.9.2 of "2026-12-27", which needs "helper>=2"
    And the requirements "pubtestrules==0.9.1, helper, demo", locked as "pubtestrules==0.9.1, helper==1.0, demo==1.0"
    When the wave released "o/pubtest" 0.9.2, whose wheel is "pubtestrules", and the pins move
    Then it succeeds
    And it moved "tests/requirements.txt: pubtestrules 0.9.1 -> 0.9.2" and outside "helper 1.0 -> 2.0"
    And the lock pins "pubtestrules==0.9.2, helper==2.0, demo==1.0"
    And the pull request's body lists "helper 1.0 -> 2.0"

  Scenario: A new version that needs one too young can't be taken in this wave
    Given PyPI has "helper" 1.0 of "2026-11-01" and 2.0 of "2026-12-27"
    And PyPI has "pubtestrules" 0.9.1 of "2026-11-01"
    And PyPI also has "pubtestrules" 0.9.2 of "2026-12-27", which needs "helper>=2"
    And the requirements "pubtestrules==0.9.1, helper", locked as "pubtestrules==0.9.1, helper==1.0"
    When the wave released "o/pubtest" 0.9.2, whose wheel is "pubtestrules", and the pins move
    Then the exit code is 3
    And stderr mentions "no set of versions was found"
    And nothing was committed

  Scenario: A version the package index lists only after a while is waited for
    Given PyPI has "pubtestrules" 0.9.1 of "2026-11-01" and 0.9.2 of "2026-12-27"
    And the requirements "pubtestrules==0.9.1", locked as "pubtestrules==0.9.1"
    And the package index lists "pubtestrules" 0.9.2 only after 2 pauses
    When the wave released "o/pubtest" 0.9.2, whose wheel is "pubtestrules", and the pins move
    Then it succeeds
    And it moved "tests/requirements.txt: pubtestrules 0.9.1 -> 0.9.2" and nothing outside
    And it paused 2 times

  Scenario: Several packages share one wait
    Given PyPI has "pubtestrules" 0.9.1 of "2026-11-01" and 0.9.2 of "2026-12-27"
    And PyPI has "pubint" 0.30.0 of "2026-11-01"
    And the requirements "pubtestrules==0.9.1, pubint==0.30.0", locked as "pubtestrules==0.9.1, pubint==0.30.0"
    And the package index lists "pubtestrules" 0.9.2 only after 3 pauses
    When the wave released "o/pubtest" 0.9.2 as "pubtestrules" and "o/integrations" 0.31.0 as "pubint", and the pins move
    Then the exit code is 3
    And stderr mentions "pip did not find pubint 0.31.0 within 8 minutes"
    And it paused 4 times

  Scenario: A version the package index doesn't list in time can't be taken in this wave
    Given PyPI has "pubtestrules" 0.9.1 of "2026-11-01" and 0.9.2 of "2026-12-27"
    And the requirements "pubtestrules==0.9.1", locked as "pubtestrules==0.9.1"
    And the package index lists "pubtestrules" 0.9.2 only after 100 pauses
    When the wave released "o/pubtest" 0.9.2, whose wheel is "pubtestrules", and the pins move
    Then the exit code is 3
    And stderr mentions "pip did not find pubtestrules 0.9.2 within 8 minutes: No matching distribution found for pubtestrules==0.9.2"
    And nothing was committed

  Scenario: A package new to the lock is the newest old enough, not the one released today
    Given PyPI has "newlib" 1.0 of "2026-11-01" and 1.1 of "2026-12-27"
    And PyPI has "pubtestrules" 0.9.1 of "2026-11-01"
    And PyPI also has "pubtestrules" 0.9.2 of "2026-12-27", which needs "newlib"
    And the requirements "pubtestrules==0.9.1", locked as "pubtestrules==0.9.1"
    When the wave released "o/pubtest" 0.9.2, whose wheel is "pubtestrules", and the pins move
    Then it succeeds
    And it moved "tests/requirements.txt: pubtestrules 0.9.1 -> 0.9.2" and outside "newlib none -> 1.0"

  Scenario: A package that only a held version of another needs is held too
    Given PyPI has "deep" 1.0 of "2026-11-01" and 2.0 of "2026-11-02"
    And PyPI has "demo" 1.0 of "2026-11-01", which needs "deep"
    And PyPI also has "demo" 1.1 of "2026-11-02", which needs "tiny"
    And PyPI has "tiny" 1.0 of "2026-11-01"
    And PyPI has "helper" 1.0 of "2026-11-01" and 2.0 of "2026-12-01"
    And PyPI has "pubtestrules" 0.9.1 of "2026-11-01"
    And PyPI also has "pubtestrules" 0.9.2 of "2026-12-27", which needs "helper>=2"
    And the requirements "pubtestrules==0.9.1, helper, demo", locked as "pubtestrules==0.9.1, helper==1.0, demo==1.0, deep==1.0"
    When the wave released "o/pubtest" 0.9.2, whose wheel is "pubtestrules", and the pins move
    Then it succeeds
    And it moved "tests/requirements.txt: pubtestrules 0.9.1 -> 0.9.2" and outside "helper 1.0 -> 2.0"
    And the lock pins "pubtestrules==0.9.2, helper==2.0, demo==1.0, deep==1.0"

  @rule:wave_pins.goes-on-as-it-is
  Rule: What would reach past the wave is not done

  Scenario: A new version that needs another package of ours, which the wave did not release
    Given PyPI has "pubbase" 0.2.0 of "2026-11-01" and 0.3.0 of "2026-12-27"
    And PyPI has "pubtestrules" 0.9.1 of "2026-11-01"
    And PyPI also has "pubtestrules" 0.9.2 of "2026-12-27", which needs "pubbase>=0.3"
    And the requirements "pubtestrules==0.9.1, pubbase", locked as "pubtestrules==0.9.1, pubbase==0.2.0"
    When the wave released "o/pubtest" 0.9.2, whose wheel is "pubtestrules", and the pins move
    Then the exit code is 3
    And stderr mentions "pubbase would move from 0.2.0 to 0.3.0, and this wave did not release it"
    And nothing was committed

  Scenario Outline: Another package of ours a lock takes from an address: <package>
    Given PyPI has "pubtestrules" 0.9.1 of "2026-11-01" and 0.9.2 of "2026-12-27"
    And the requirements "pubtestrules==0.9.1", locked as "pubtestrules==0.9.1"
    And "other.lock" takes "<package>" 0.29.3 from "<repository>", and the pins' move takes it to 0.30.0
    When the wave released "o/pubtest" 0.9.2, whose wheel is "pubtestrules", and the pins move
    Then the exit code is 3
    And stderr mentions "<package> would move from 0.29.3 to 0.30.0, and this wave did not release it"

    Examples:
      | package       | repository      |
      | pubint        | o/integrations  |
      | observability | o/observability |

  Scenario: A package of others a lock takes from an address is named, as any other
    Given PyPI has "pubtestrules" 0.9.1 of "2026-11-01" and 0.9.2 of "2026-12-27"
    And the requirements "pubtestrules==0.9.1", locked as "pubtestrules==0.9.1"
    And "other.lock" takes "tool" 0.29.3 from "elsewhere/tool", and the pins' move takes it to 0.30.0
    When the wave released "o/pubtest" 0.9.2, whose wheel is "pubtestrules", and the pins move
    Then it succeeds
    And it moved "tests/requirements.txt: pubtestrules 0.9.1 -> 0.9.2" and outside "tool 0.29.3 -> 0.30.0"

  Scenario: A tool whose tag has a prefix of its own is another package's, and stays
    Given pubrules.json pins the tool "pub-store" of "o/publet" at "pub-store-v0.4.0", and GitHub has "pub-store-v0.5.0"
    When the wave released "o/publet" 1.2.3, which has no wheel, and the pins move
    Then it succeeds
    And it moved nothing, and nothing outside
    And stderr mentions "release o/publet 1.2.3 carries no wheel"

  Scenario: A lock uv can't compile again would be half moved
    Given PyPI has "pubtestrules" 0.9.1 of "2026-11-01" and 0.9.2 of "2026-12-27"
    And the requirements "pubtestrules==0.9.1", locked by a "uv pip compile", and no uv installed
    When the wave released "o/pubtest" 0.9.2, whose wheel is "pubtestrules", and the pins move
    Then the exit code is 3
    And stderr mentions "can't be compiled again: no uv installed"
    And nothing was committed

  Scenario: A wheel with no sha256 would leave its pin behind
    Given a requirement of "somelib" 0.1.0 from the release of "o/somelib"
    When the wave released "o/somelib" 0.2.0, whose wheel is "somelib", without a sha256, and the pins move
    Then the exit code is 3
    And stderr mentions "no sha256 to be had of somelib-0.2.0-py3-none-any.whl"

  Scenario: Two locks that move one package to different versions are both seen
    When "a.lock" moves "pubbase" from 0.2.0 to 0.3.0, and "b.lock" from 0.2.0 to 0.2.1
    Then both moves of "pubbase" are seen, to 0.3.0 and to 0.2.1

  Scenario: A workflow already at a newer version is not moved back
    Given a workflow that uses "o/somelib" and "o/other" at v0.3.0
    When the wave released "o/somelib" 0.2.0, whose wheel is "somelib", and the pins move
    Then the exit code is 3
    And stderr mentions "0.3.0 -> 0.2.0 would go backwards"
    And nothing was committed

  Scenario: A release GitHub says nothing of could be left behind unseen, so nothing moves
    Given a workflow that uses "o/somelib" and "o/other" at v0.1.0
    When the wave released "o/somelib" 0.2.0, which GitHub can't read, and the pins move
    Then the exit code is 3
    And stderr mentions "GitHub does not say what release v0.2.0 of o/somelib carries"

  Scenario Outline: Another pubrules than this one would write its own files: <case>
    Given a lock that pins pubrules <runs>
    When the wave released "<slug>" <version>, whose wheel is "<wheel>", and the pins move
    Then the exit code is 3
    And stderr mentions "<why>"

    Examples:
      | case                      | runs   | slug       | version | wheel        | why                         |
      | the repository runs older | 0.0.1  | o/pubtest  | 0.9.2   | pubtestrules | the repository runs 0.0.1   |
      | the wave released another | 0.0.1  | o/pubrules | 0.0.2   | pubrules     | the repository moves to 0.0.2 |

  Scenario Outline: Versions that can't be read move nothing: <text>
    When the pins move to the versions '<text>'
    Then the exit code is 3
    And stderr mentions "<why>"

    Examples:
      | text                    | why                          |
      | no JSON                 | can't be read as JSON        |
      | {}                      | must name versions           |
      | {"o/pubtest": "latest"} | must name versions           |
      | {"pubtest": "0.9.2"}    | must name versions           |
