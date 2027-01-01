Feature: A third-party release waits before a repository takes it
  A malicious release is usually found and removed within hours. So a version
  that is new to a lock, whichever package brings it, waits until it is 3 days
  old; our own packages do not wait, and the fix an advisory names waits 6
  hours. The time in these scenarios is noon of 2026-12-27.

  Background:
    Given an empty repository
    And it is noon on 2026-12-27

  @rule:locking.waits
  Rule: A Python lock takes the newest version old enough, and never moves back

  Scenario: A version published yesterday waits, and the one before it is taken
    Given PyPI has "demo" 1.0 of "2026-11-01", 1.1 of "2026-12-20" and 1.2 of "2026-12-26"
    And a file "tests/requirements.txt" holding "demo"
    When I run pubrules "lock"
    Then it succeeds
    And "tests/requirements.lock" pins "demo==1.1"
    And stderr mentions "waits: demo 1.2, until 2026-12-29 12:00 UTC"

  Scenario: What a package brings along waits too
    Given PyPI has "demo" 1.0 of "2026-11-01", which needs "helper"
    And PyPI has "helper" 2.0 of "2026-11-01" and 2.1 of "2026-12-27"
    And a file "tests/requirements.txt" holding "demo"
    When I run pubrules "lock"
    Then it succeeds
    And "tests/requirements.lock" pins "helper==2.0"

  Scenario: The nightly says as data which file no set of versions meets
    Given a git repository
    And PyPI has "demo" 1.0 of "2026-11-01", which needs "helper>=3"
    And PyPI has "helper" 2.0 of "2026-11-01"
    And a file "tests/requirements.txt" holding "demo"
    And a file "tests/requirements.lock" holding "demo==1.0"
    When the nightly runs with "--result result.json"
    Then the nightly succeeds
    And the file "result.json" includes "{"version": 1, "no_versions": ["tests/requirements.txt"]}"

  Scenario: The nightly names no file where every requirement is met
    Given a git repository
    And PyPI has "demo" 1.0 of "2026-11-01"
    And a file "tests/requirements.txt" holding "demo"
    And a file "tests/requirements.lock" holding "demo==1.0"
    When the nightly runs with "--result result.json"
    Then the nightly succeeds
    And the file "result.json" includes ""no_versions": []"

  Scenario: An index that can't be reached is not a file without versions
    Given a git repository
    And PyPI can't be reached
    And a file "tests/requirements.txt" holding "demo"
    And a file "tests/requirements.lock" holding "demo==1.0"
    When the nightly runs with "--result result.json"
    Then the nightly succeeds
    And the file "result.json" includes ""no_versions": []"

  Scenario Outline: An index that answers <status> is not a file without versions
    Given a git repository
    And PyPI answers <status> to every request
    And a file "tests/requirements.txt" holding "demo>=3"
    And a file "tests/requirements.lock" holding "demo==1.0"
    When the nightly runs with "--result result.json"
    Then the nightly succeeds
    And the file "result.json" includes ""no_versions": []"

    Examples:
      | status |
      | 503    |
      | 403    |

  Scenario Outline: A file without versions is one <however>
    Given a git repository
    And PyPI has only "demo" 1.0, and <however>
    And a file "tests/requirements.txt" holding "<asks>"
    And a file "tests/requirements.lock" holding "demo==1.0"
    When the nightly runs with "--result result.json"
    Then the nightly succeeds
    And the file "result.json" includes ""no_versions": ["tests/requirements.txt"]"

    Examples:
      | however                      | asks    |
      | drops one connection first   | demo>=3 |
      | has no page for the package  | other   |

  Scenario Outline: A lock uv can't compile is a file without versions <when>
    Given uv can't compile a moved lock, and says "<words>"
    When the nightly compiles the moved lock again
    Then the files without versions are "<files>"

    Examples:
      | when                     | words                                                                                                                      | files             |
      | where no set fits        | No solution found when resolving dependencies: demo>=3                                                                     | requirements.lock |
      | not where it was refused | No solution found when resolving dependencies: demo hint: An index (https://pypi.org/simple) returned a 403 Forbidden error |                   |

  Scenario: A source release that waits runs none of its own code
    Given PyPI has "demo" 1.0 of "2026-11-01"
    And PyPI has a source release of "demo", 1.1 of "2026-12-27", that leaves a mark when built
    And a file "tests/requirements.txt" holding "demo"
    When I run pubrules "lock"
    Then it succeeds
    And "tests/requirements.lock" pins "demo==1.0"
    And nothing of the source release ran

  Scenario: A version the lock already has stays, however new it is
    Given PyPI has "demo" 1.0 of "2026-11-01", 1.1 of "2026-12-26" and 1.2 of "2026-12-27"
    And a file "tests/requirements.txt" holding "demo"
    And a file "tests/requirements.lock" holding "demo==1.1"
    When I run pubrules "lock"
    Then it succeeds
    And "tests/requirements.lock" pins "demo==1.1"

  Scenario: Our own package is taken at once, and a stranger's with a name like ours is not
    Given PyPI has "pubint" 1.0 of "2026-11-01" and 1.1 of "2026-12-27"
    And PyPI has "pubintx" 1.0 of "2026-11-01" and 1.1 of "2026-12-27"
    And a file "tests/requirements.txt" holding:
      """
      pubint
      pubintx
      """
    When I run pubrules "lock"
    Then it succeeds
    And "tests/requirements.lock" pins "pubint==1.1"
    And "tests/requirements.lock" pins "pubintx==1.0"

  Scenario: A version whose age cannot be read waits
    Given PyPI has "demo" 1.0 of "2026-11-01" and 1.1 of "no time"
    And a file "tests/requirements.txt" holding "demo"
    When I run pubrules "lock"
    Then it succeeds
    And "tests/requirements.lock" pins "demo==1.0"
    And stderr mentions "waits: demo 1.1, since when it was published could not be read"

  Scenario: A package whose ages cannot be read at all stays where it is
    Given PyPI has "demo" 1.0 of "2026-11-01" and 1.1 of "2026-12-01"
    And PyPI does not answer when the versions of "demo" came
    And a file "tests/requirements.txt" holding "demo"
    And a file "tests/requirements.lock" holding "demo==1.0"
    When I run pubrules "lock"
    Then it succeeds
    And "tests/requirements.lock" pins "demo==1.0"

  Scenario: A version is as new as the newest of its files
    Given PyPI has "demo" 1.0 of "2026-11-01" and 1.1 of "2026-12-01"
    And a file of "demo" 1.1 came on "2026-12-27"
    And a file "tests/requirements.txt" holding "demo"
    When I run pubrules "lock"
    Then "tests/requirements.lock" pins "demo==1.0"

  Scenario: A package a person names is taken now
    Given PyPI has "demo" 1.0 of "2026-11-01" and 1.1 of "2026-12-27"
    And a file "tests/requirements.txt" holding "demo"
    When I run pubrules "lock" "--take" "Demo"
    Then it succeeds
    And "tests/requirements.lock" pins "demo==1.1"

  Scenario: A requirement only a new version meets leaves the lock as it was, and says what waits
    Given PyPI has "demo" 1.0 of "2026-11-01" and 1.1 of "2026-12-27"
    And a file "tests/requirements.txt" holding "demo>=1.1"
    And a file "tests/requirements.lock" holding "demo==1.0"
    When I run pubrules "lock"
    Then it fails
    And stderr mentions "`pubrules lock --take NAME` takes one now"
    And stderr mentions "waits: demo 1.1, until 2026-12-30 12:00 UTC"
    And "tests/requirements.lock" pins "demo==1.0"

  Scenario Outline: The fix an advisory names waits 6 hours, and a version after it 3 days: <why>
    Given PyPI has "demo" 1.0 of "2026-11-01", 1.1 of "<fix>" and 1.2 of "2026-12-26"
    And a floors.json whose advisory gives "demo" 1.1 as fixed
    And a file "tests/requirements.txt" holding "demo"
    And a file "tests/requirements.lock" holding "demo==1.0"
    When I run pubrules "lock"
    Then it succeeds
    And "tests/requirements.lock" pins "demo==<taken>"

    Examples:
      | why              | fix                 | taken |
      | 7 hours old      | 2026-12-27T05:00:00 | 1.1   |
      | 5 hours old      | 2026-12-27T07:00:00 | 1.0   |

  @rule:nightly.uv-waits
  Rule: A uv lock takes no version that waits

  Scenario: uv is asked again for what is old enough, our own packages aside
    Given a file "requirements.in" holding "demo"
    And a file "requirements.lock" holding:
      """
      #    uv pip compile requirements.in -o requirements.lock
      demo==1.0
      """
    And the registry lists the "pypi" package "demo" with 1.0 of "2026-11-01" and 1.1 of "2026-12-27"
    And a uv that locks "demo" at 1.1, or 1.0 when asked for what is older
    When the nightly compiles again the locks made from "requirements.in"
    Then the file "requirements.lock" includes "demo==1.0"
    And uv was asked for what was published before "2026-12-24T12:00:00Z", but "pubint" now
    And what waits is "demo 1.1, until 2026-12-30 12:00 UTC"

  Scenario: A uv that takes a version that waits all the same leaves the lock as it was
    Given a file "requirements.in" holding "demo"
    And a file "requirements.lock" holding:
      """
      #    uv pip compile requirements.in -o requirements.lock
      demo==1.0
      """
    And the registry lists the "pypi" package "demo" with 1.0 of "2026-11-01" and 1.1 of "2026-12-27"
    And a uv that locks "demo" at 1.1, or 1.1 when asked for what is older
    When the nightly compiles again the locks made from "requirements.in"
    Then the file "requirements.lock" includes "demo==1.0"
    And stderr mentions "requirements.lock could not be compiled again: uv took demo 1.1, which waits"

  @rule:nightly.npm-waits
  Rule: npm chooses among the versions old enough, and never moves back

  Scenario: npm takes the newest version old enough, for what a package brings along too
    Given an npm registry with "demo" 1.0.0 of "2026-11-01", 1.1.0 of "2026-12-20" and 1.2.0 of "2026-12-26"
    And every version of "demo" there needs "helper"
    And an npm registry with "helper" 2.0.0 of "2026-11-01" and 2.1.0 of "2026-12-27"
    And an npm lock with "demo" at 1.0.0
    When the nightly updates the npm packages
    Then the npm lock has "demo" at 1.1.0 and "helper" at 2.0.0
    And the npm lock's addresses are the registry's
    And what waits is "demo 1.2.0, until 2026-12-29 12:00 UTC"

  Scenario: npm keeps a version the lock has, however new it is
    Given an npm registry with "demo" 1.0.0 of "2026-11-01" and 1.1.0 of "2026-12-26"
    And an npm lock with "demo" at 1.1.0
    When the nightly updates the npm packages
    Then the npm lock has "demo" at 1.1.0

  Scenario: npm's packages under our name are no exception, since anyone may take a name there
    Given an npm registry with "@sustenaut/theme" 1.0.0 of "2026-11-01" and 1.1.0 of "2026-12-27"
    And an npm lock with "@sustenaut/theme" at 1.0.0
    When the nightly updates the npm packages
    Then the npm lock has "@sustenaut/theme" at 1.0.0

  Scenario: A package from our own git repositories is not npm's to judge
    Given an npm lock with "theme" at 1.0.0 from "git+ssh://git@github.com/Sustenaut/theme.git#9b5539a"
    When the versions in the npm lock are read
    Then the result is "{}"

  Scenario: An update that would lose a platform's build is put back
    Given an npm registry with "demo" 1.0.0 of "2026-11-01" and 1.1.0 of "2026-12-27T01:00:00"
    And an npm registry with "helper" 1.0.0 of "2026-11-01" and 1.1.0 of "2026-12-27T01:00:00"
    And each version of "demo" there has the optional "helper" of the same version
    And a floors.json whose advisory gives the npm package "demo" 1.1.0 as fixed
    And an npm lock with "demo" and its "helper" at 1.0.0
    When the nightly updates the npm packages
    Then the npm lock has "demo" at 1.0.0 and "helper" at 1.0.0
    And stderr mentions "package-lock.json stays as it was: npm left out helper (of demo 1.1.0), which waits"

  Scenario: An npm that fails is said, and the nightly goes on
    Given an npm registry with "demo" 1.0.0 of "2026-11-01" and 1.1.0 of "2026-12-27T01:00:00"
    And an npm registry with "helper" 1.0.0 of "2026-11-01" and 1.1.0 of "2026-12-27T01:00:00"
    And each version of "demo" there needs the "helper" of the same version
    And a floors.json whose advisory gives the npm package "demo" 1.1.0 as fixed
    And an npm lock with "demo" and its "helper" at 1.0.0
    When the nightly updates the npm packages
    Then the npm lock has "demo" at 1.0.0 and "helper" at 1.0.0
    And stderr mentions "package-lock.json stays as it was: npm failed: npm error code ETARGET"

  Scenario: npm takes the fix an advisory names after 6 hours, and nothing newer
    Given an npm registry with "demo" 1.0.0 of "2026-11-01", 1.1.0 of "2026-12-27T01:00:00" and 1.2.0 of "2026-12-27T02:00:00"
    And a floors.json whose advisory gives the npm package "demo" 1.1.0 as fixed
    And an npm lock with "demo" at 1.0.0
    When the nightly updates the npm packages
    Then the npm lock has "demo" at 1.1.0

  Scenario: A lock npm made with a version that waits is put back
    Given the registry lists the "npm" package "demo" with 1.0.0 of "2026-11-01" and 1.1.0 of "2026-12-27"
    And an npm lock with "demo" at 1.0.0
    And an npm that takes "demo" 1.1.0 whatever it is offered
    When the nightly updates the npm packages
    Then the npm lock has "demo" at 1.0.0
    And stderr mentions "package-lock.json stays as it was: npm took demo 1.1.0, which waits"

  @rule:nightly.crates-wait
  Rule: A crate moves to the newest version old enough, and so does what it brings along

  Scenario: An upgrade that waits is taken at the newest version before it
    Given the registry lists the "crates" package "demo" with 1.0.0 of "2026-11-01", 1.0.1 of "2026-12-20" and 1.0.2 of "2026-12-27"
    And Cargo.lock has "demo" at 1.0.0
    And a cargo that would upgrade "demo" to 1.0.2
    When the nightly tries the crate upgrades
    Then the crates updated are "demo 1.0.0 -> 1.0.1"
    And what waits is "demo 1.0.2, until 2026-12-30 12:00 UTC"

  Scenario: An upgrade with nothing old enough is left for another night, not listed as skipped
    Given the registry lists the "crates" package "demo" with 1.0.0 of "2026-11-01" and 1.0.2 of "2026-12-27"
    And Cargo.lock has "demo" at 1.0.0
    And a cargo that would upgrade "demo" to 1.0.2
    When the nightly tries the crate upgrades
    Then the crates updated are "none"

  Scenario Outline: A crate an upgrade brings along moves to a version old enough, or holds the upgrade: <why>
    Given the registry lists the "crates" package "helper" with <helper>
    And Cargo.lock has "demo" at 1.0.0
    And a cargo that would upgrade "demo" to 1.0.2, bringing "helper" at 2.0.1
    When the nightly tries the crate upgrades
    Then the crates updated are "<updated>"
    And Cargo.lock now has "<locked>"

    Examples:
      | why           | helper                                      | updated               | locked       |
      | an older one  | 2.0.0 of "2026-11-01" and 2.0.1 of "2026-12-27" | demo 1.0.0 -> 1.0.2 | helper 2.0.0 |
      | no older one  | 2.0.1 of "2026-12-27"                       | none                  | demo 1.0.0   |

  Scenario: A pinned crate of ours moves at once, and stays while what it needs waits
    Given the registry lists the "crates" package "helper" with 2.0.1 of "2026-12-27"
    And Cargo.lock has "demo" at 1.0.0
    And a cargo that would upgrade "demo" to 1.0.2, bringing "helper" at 2.0.1
    When the nightly moves the pinned crate "demo"
    Then it stays, because "it needs helper 2.0.1, which waits until it is 3 days old"
    And Cargo.lock now has "demo 1.0.0"

  @rule:releases.waits
  Rule: Another owner's action or tool is pinned at its newest release old enough

  Scenario Outline: The latest release of <owner> is <taken>
    Given GitHub's releases of "<owner>/thing" are "v1.0.0" of "2026-11-01", "v1.1.0" of "2026-12-20" and "v1.2.0" of "2026-12-26"
    When the latest release of "<owner>/thing" is read
    Then the result is "<taken>"

    Examples:
      | owner     | taken  |
      | someone   | v1.1.0 |
      | Sustenaut | v1.2.0 |

  @rule:floors.waits
  Rule: A floor comes once a fix for it can be taken

  Scenario Outline: A floor whose fix is <age> old is <then>
    Given a floors file whose advisory gives the "<ecosystem>" package "demo" 1.1.0 as fixed
    And the registry lists the "<ecosystem>" package "demo" with 1.0.0 of "2026-11-01" and 1.1.0 of "<fix>"
    And the "<ecosystem>" lock has "demo" at 1.0.0
    When the floors the night can raise are read
    Then the floors file copied in names "<named>"

    Examples:
      | age     | then             | ecosystem | fix                 | named |
      | 5 hours | left for later   | crates    | 2026-12-27T07:00:00 |       |
      | 5 hours | left for later   | npm       | 2026-12-27T07:00:00 |       |
      | 5 hours | left for later   | pypi      | 2026-12-27T07:00:00 |       |
      | 7 hours | copied in        | crates    | 2026-12-27T05:00:00 | demo  |

  Scenario Outline: npm raises a locked copy that sorts <order> the package that needs any version of it, within its major
    Given an npm registry with "<needs>" 1.0.0 of "2026-11-01"
    And every version of "<needs>" there needs "demo"
    And an npm registry with "demo" 1.0.0 of "2026-11-01", 1.1.0 of "2026-11-02" and 2.0.0 of "2026-11-03"
    And an npm lock of "<needs>" 1.0.0, "demo" 1.0.0
    And a floors file whose advisory gives the "npm" package "demo" 1.1.0 as fixed
    When the floors are applied
    Then the npm lock has "demo" at 1.1.0 and "<needs>" at 1.0.0

    Examples:
      | order  | needs |
      | after  | app   |
      | before | zeta  |

  Scenario: A newer version of the package that brings a copy brings the fix in a newer major
    Given an npm registry with "app" 1.0.0 of "2026-11-01", 1.1.0 of "2026-11-02", 1.2.0 of "2026-12-27T09:00:00" and 2.0.0 of "2026-11-03"
    And "app" 1.0.0 there asks for "demo" ^1.0.0
    And "app" 1.1.0 there asks for "demo" ^2.0.0
    And an npm registry with "demo" 1.0.0 of "2026-11-01" and 2.0.1 of "2026-11-02"
    And an npm lock of "app" 1.0.0, "demo" 1.0.0
    And a floors file whose advisory gives the "npm" package "demo" 2.0.1 as fixed
    When the packages that bring "demo" are read
    Then raising "app" to 1.1.0 brings the fix
    When package.json asks for them, and "demo" may come in a newer major
    Then the npm lock has "app" at 1.1.0 and "demo" at 2.0.1

  Scenario Outline: Whether a newer version of a package brings the fix, where it asks for "<asked>"
    Given an npm registry with "app" 1.0.0 of "2026-11-01" and 1.1.0 of "2026-11-02"
    And "app" 1.0.0 there asks for "demo" ^1.0.0
    And "app" 1.1.0 there asks for "demo" <asked>
    And an npm registry with "demo" 1.0.0 of "2026-11-01" and 2.3.1 of "2026-11-02"
    And an npm lock of "app" 1.0.0, "demo" 1.0.0
    And a floors file whose advisory gives the "npm" package "demo" 2.3.1 as fixed
    When the packages that bring "demo" are read
    Then raising <them> brings the fix

    Examples:
      | asked    | them           |
      | ^1.5.0   | none           |
      | ^2.0.0   | "app" to 1.1.0 |
      | 2        | "app" to 1.1.0 |
      | ^3       | "app" to 1.1.0 |
      | ~2.3.0   | "app" to 1.1.0 |
      | ~2.2.0   | none           |
      | 2.2.x    | none           |
      | 2.3.1    | "app" to 1.1.0 |
      | 2.3.0    | none           |
      | >1 <2    | none           |

  Scenario: A newer version that needs the package no more is a fix too
    Given an npm registry with "app" 1.0.0 of "2026-11-01" and 1.1.0 of "2026-11-02"
    And "app" 1.0.0 there asks for "demo" ^1.0.0
    And an npm registry with "demo" 1.0.0 of "2026-11-01" and 2.0.1 of "2026-11-02"
    And an npm lock of "app" 1.0.0, "demo" 1.0.0
    And a floors file whose advisory gives the "npm" package "demo" 2.0.1 as fixed
    When the packages that bring "demo" are read
    Then raising "app" to 1.1.0 brings the fix

  Scenario: A copy that a package brings which package.json does not name is left for a person
    Given an npm registry with "app" 1.0.0 of "2026-11-01"
    And "app" 1.0.0 there asks for "helper" ^1.0.0
    And an npm registry with "helper" 1.0.0 of "2026-11-01" and 1.1.0 of "2026-11-02"
    And "helper" 1.0.0 there asks for "demo" ^1.0.0
    And "helper" 1.1.0 there asks for "demo" ^2.0.0
    And an npm registry with "demo" 1.0.0 of "2026-11-01" and 2.0.1 of "2026-11-02"
    And an npm lock of "app" 1.0.0, "helper" 1.0.0 and "demo" 1.0.0
    And a floors file whose advisory gives the "npm" package "demo" 2.0.1 as fixed
    When the packages that bring "demo" are read
    Then raising none brings the fix

  Scenario: A fix npm can't install without a version that waits is left for a person
    Given an npm registry with "app" 1.0.0 of "2026-11-01"
    And every version of "app" there needs "demo"
    And an npm registry with "demo" 1.0.0 of "2026-11-01" and 1.1.0 of "2026-12-27T01:00:00"
    And an npm registry with "helper" 1.0.0 of "2026-11-01" and 1.1.0 of "2026-12-27T01:00:00"
    And each version of "demo" there needs the "helper" of the same version
    And an npm lock of "app" 1.0.0, "demo" 1.0.0 and "helper" 1.0.0
    And a floors file whose advisory gives the "npm" package "demo" 1.1.0 as fixed
    When the floors are applied
    Then package.json is as it was
    And the npm lock has "demo" at 1.0.0 and "helper" at 1.0.0
    And what is left says "ETARGET" and "take it by hand, or wait"

  Scenario: A raised floor that waits leaves the one in force where it is
    Given the "npm" lock has "demo" at 1.1.0
    And a floors.json whose advisory gives the npm package "demo" 1.1.0 as fixed
    And package.json holds "demo" up to the floors.json
    And the registry lists the "npm" package "demo" with 1.1.0 of "2026-11-01" and 1.2.0 of "2026-12-27T11:00:00"
    And a floors file whose advisory gives the "npm" package "demo" 1.2.0 as fixed
    When the floors the night can raise are read
    Then package.json is as it was
    And the floor of "demo" copied in is 1.1.0

  Scenario: One copy's fix that waits does not hold back another's
    Given a Cargo.lock with two copies of "demo", 1.0.0 and 2.0.0
    And the registry lists the "crates" package "demo" with 1.0.1 of "2026-11-01" and 2.0.1 of "2026-12-27T11:00:00"
    And a floors file whose advisory gives the crate "demo" 1.0.1 and 2.0.1 as fixed
    And a cargo that moves a crate where it is told
    When the floors are applied
    Then the copies of "demo" are now 1.0.1 and 2.0.0

  Scenario: Of several fixes only the lowest above the locked version is exempt
    When the fixes of "demo" 5.5.0 are read, where one branch is fixed in 5.7.3 and another in 7.8.6
    Then the result is "["5.7.3"]"

  Scenario: A control plane is told which of an advisory's fixes are too new to take
    Given the registry lists the "npm" package "demo" with 5.7.3 of "2026-12-27T09:00:00" and 7.8.6 of "2026-12-27T01:00:00"
    When the fixes that wait are read for "demo" 5.5.0 and 7.0.0, fixed in 5.7.3 and 7.8.6
    Then the result is "["demo 5.7.3, until 2026-12-27 15:00 UTC"]"

  @rule:nightly.says-what-waits
  Rule: The pull request lists what waits, and until when

  Scenario: The body lists a version that waits
    When the nightly writes a body while "demo 1.2, until 2026-12-29 12:00 UTC" waits
    Then the body has "## Waiting" and "- demo 1.2, until 2026-12-29 12:00 UTC"
