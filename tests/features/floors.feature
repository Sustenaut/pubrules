Feature: Advisory floors
  A floors file lists the lowest safe version of a package, each floor with the
  advisories that set it and the ranges they affect. `pubrules floors check`
  fails on a locked copy inside an affected range; `pubrules floors apply`
  raises such copies in the repository's own locks (crates by cargo update,
  npm by an override scoped to the affected copies, Python by a constraints
  file the lock resolves within) and copies the file in as floors.json, which
  `sync --check` then reads. The floors below: npm minimatch from 11.0.10
  (10.0.0 up to 11.0.10 affected), crates serde_json from 1.0.157 (all before
  it) and pypi urllib3 from 2.6.0 (2.0.0 up to 2.6.0).

  Background:
    Given an empty repository
    And the floors file "floors-in.json" with the three floors

  # --- The file --------------------------------------------------------------------

  @rule:floors.judged
  Rule: A locked copy in an advisory's affected range fails the check, each copy judged on its own

  Scenario: A sound floors file with nothing locked passes the check
    When I run pubrules "floors" "check" "floors-in.json"
    Then it succeeds

  Scenario Outline: A floors file of the wrong shape: <fault>
    Given the floors file holds '<block>'
    When pubrules reads the floors file
    Then one floors problem is "<problem>"

    Examples:
      | fault               | block | problem |
      | not an object       | []    | it must be an object |
      | another version     | {"version": 2, "floors": []} | its version must be 1, not 2 |
      | no floors list      | {"version": 1} | "floors" must be a list |
      | an unknown setting  | {"version": 1, "floors": [], "x": 1} | x is not a setting; it takes version and floors |
      | another ecosystem   | {"version": 1, "floors": [{"ecosystem": "go", "package": "x", "min": "1.0.0", "added": "2026-12-15", "advisories": [{"id": "A", "affected": [{"fixed": "1.0.0"}]}]}]} | floor 1: ecosystem must be one of crates, npm, pypi, not "go" |
      | no advisory         | {"version": 1, "floors": [{"ecosystem": "npm", "package": "x", "min": "1.0.0", "added": "2026-12-15", "advisories": []}]} | floor 1: advisories must list at least one advisory |
      | min below a fix     | {"version": 1, "floors": [{"ecosystem": "npm", "package": "x", "min": "1.0.0", "added": "2026-12-15", "advisories": [{"id": "A", "affected": [{"fixed": "1.2.0"}]}]}]} | floor 1: min 1.0.0 is below a fixed version its advisories name |
      | a bad range         | {"version": 1, "floors": [{"ecosystem": "npm", "package": "x", "min": "1.0.0", "added": "2026-12-15", "advisories": [{"id": "A", "affected": [{"from": "0"}]}]}]} | floor 1: A: a range is {"introduced": VERSION or "0", "fixed" or "last_affected": VERSION} |
      | no date             | {"version": 1, "floors": [{"ecosystem": "npm", "package": "x", "min": "1.0.0", "advisories": [{"id": "A", "affected": [{"fixed": "1.0.0"}]}]}]} | floor 1: added must be a date, YYYY-MM-DD |

  Scenario: Two floors for one package, however PyPI spells it, are refused
    Given the floors file has a second pypi floor for "URLLIB3"
    When pubrules reads the floors file
    Then one floors problem is "floor 4: pypi URLLIB3 has a floor already"

  # --- The check -------------------------------------------------------------------

  Scenario: A locked copy inside an affected range fails the check
    Given the Python lock pins "urllib3" at "2.5.0"
    When I run pubrules "floors" "check" "floors-in.json"
    Then it fails
    And stderr mentions "urllib3 2.5.0 in tests/requirements.lock is below the floor 2.6.0 (GHSA-urllib3)"

  Scenario: A copy at the fix, or before an affected range, passes
    Given the Python lock pins "urllib3" at "2.6.0"
    And the npm lock has "minimatch" "3.1.2" at "node_modules/glob/node_modules/minimatch"
    When I run pubrules "floors" "check" "floors-in.json"
    Then it succeeds

  Scenario: Each npm copy is judged on its own
    Given the npm lock has "minimatch" "11.0.3" at "node_modules/minimatch"
    And the npm lock has "minimatch" "3.1.2" at "node_modules/glob/node_modules/minimatch"
    When I run pubrules "floors" "check" "floors-in.json"
    Then it fails
    And stderr mentions "minimatch 11.0.3 in package-lock.json at node_modules/minimatch is below the floor 11.0.10"
    And stderr does not mention "3.1.2"

  Scenario: An advisory that ends at last_affected includes that version
    Given the urllib3 advisory ends at last_affected "2.5.9"
    And the Python lock pins "urllib3" at "2.5.9"
    When I run pubrules "floors" "check" "floors-in.json"
    Then it fails
    And stderr mentions "urllib3 2.5.9 in tests/requirements.lock is below the floor 2.6.0 (GHSA-urllib3)"

  Scenario: The workspace's own crates are not judged, its dependencies are
    Given Cargo.lock has the dependency "serde_json" "1.0.140" and the workspace crate "my-core"
    When I run pubrules "floors" "check" "floors-in.json"
    Then it fails
    And stderr mentions "serde_json 1.0.140 in Cargo.lock is below the floor 1.0.157"

  Scenario: sync --check reads the floors.json the nightly copied in
    Given the floors file is copied in as "floors.json"
    And the Python lock pins "urllib3" at "2.5.0"
    When pubrules lists what sync --check finds about the floors
    Then the floors problems are "urllib3 2.5.0 in tests/requirements.lock is below the floor 2.6.0 (GHSA-urllib3)"

  Scenario: Without a floors.json sync --check finds nothing about floors
    Given the Python lock pins "urllib3" at "2.5.0"
    When pubrules lists what sync --check finds about the floors
    Then there are no floors problems

  # --- Raising them ----------------------------------------------------------------

  @rule:floors.raised
  Rule: A copy in an affected range is raised to the fix, within its own major and touching nothing else

  Scenario: npm copies in the affected range get an override scoped to them
    Given a package.json with the override "left-pad": "1.3.0"
    And the npm lock has "minimatch" "11.0.3" at "node_modules/minimatch"
    And npm stands in, moving "node_modules/minimatch" to "11.0.12"
    When pubrules applies the floors
    Then package.json overrides "minimatch@>=11.0.0 <11.0.10" with ">=11.0.10 <12.0.0"
    And package.json overrides "left-pad" with "1.3.0"
    And npm was run as "npm install --package-lock-only --ignore-scripts --no-audit --no-fund"
    And the floors moved "minimatch 11.0.3 -> 11.0.12 at node_modules/minimatch (GHSA-minimatch)"

  Scenario: A person's exact override holding a copy below the floor stays, and the copy is left
    Given a package.json with the override "minimatch": "11.0.3"
    And the npm lock has "minimatch" "11.0.3" at "node_modules/minimatch"
    And npm stands in, moving "node_modules/minimatch" to "11.0.3"
    When pubrules applies the floors
    Then package.json overrides "minimatch" with "11.0.3"
    And the floors left "minimatch" for the cause "still-below"

  Scenario: A person's override at another version than the copy below the floor is left alone
    Given a package.json with the override "minimatch": "10.2.0"
    And the npm lock has "minimatch" "11.0.3" at "node_modules/minimatch"
    And npm's registry has "minimatch" 11.0.3, 11.0.10 and 11.0.12 of long ago, 12.0.0 of long ago and 11.0.13 of today
    And npm stands in, moving "node_modules/minimatch" to "11.0.12"
    When pubrules applies the floors
    Then package.json overrides "minimatch" with "10.2.0"
    And package.json overrides "minimatch@>=11.0.0 <11.0.10" with ">=11.0.10 <12.0.0"

  Scenario: A copy npm takes to another major is put back, and the others are raised all the same
    Given the npm lock has "minimatch" "11.0.3" at "node_modules/minimatch"
    And the npm lock has "brace" "11.0.1" at "node_modules/brace"
    And the floors file has a second npm floor for "brace"
    And npm stands in, moving what is overridden to its fix, but "brace" to "12.0.0"
    When pubrules applies the floors
    Then the floors moved "minimatch 11.0.3 -> 11.0.12 at node_modules/minimatch (GHSA-minimatch)"
    And package.json's only override is "minimatch@>=11.0.0 <11.0.10" with ">=11.0.10 <12.0.0"
    And the floors left "brace" for the cause "npm-failed"
    And the floors left "brace 11.0.1 at node_modules/brace: its override was put back (brace 12.0.0 is of a major the lock had no copy of)"

  Scenario: A raised copy may bring something else in a newer major
    Given the npm lock has "minimatch" "11.0.3" at "node_modules/minimatch"
    And the npm lock has "brace" "1.0.0" at "node_modules/brace"
    And npm stands in, moving "node_modules/minimatch" to "11.0.12" and "node_modules/brace" to "2.0.0"
    When pubrules applies the floors
    Then the floors moved "minimatch 11.0.3 -> 11.0.12 at node_modules/minimatch (GHSA-minimatch)"

  Scenario: A raise that would give a package that stays another major is put back
    Given the npm lock has "minimatch" "11.0.3" at "node_modules/minimatch"
    And the npm lock has "glob" "7.2.3" at "node_modules/glob", which needs "brace"
    And the npm lock has "brace" "1.0.0" at "node_modules/brace"
    And npm stands in, moving "node_modules/minimatch" to "11.0.12" and "node_modules/brace" to "2.0.0"
    When pubrules applies the floors
    Then the floors left "minimatch 11.0.3 at node_modules/minimatch: its override was put back (glob would get brace 2.0.0, another major than 1.0.0)"

  Scenario: A copy something else holds below the floor is left as still below
    Given a package.json with the override "minimatch@^11": "11.0.3"
    And the npm lock has "minimatch" "11.0.3" at "node_modules/minimatch"
    And npm stands in, moving "node_modules/minimatch" to "11.0.3"
    When pubrules applies the floors
    Then the floors left "minimatch 11.0.3 in package-lock.json: still below 11.0.10 after the update"
    And the floors left "minimatch" for the cause "still-below"

  Scenario Outline: A copy npm could not raise is left as <cause> when npm says <code>
    Given a package.json with the override "glob": "14.0.6"
    And the npm lock has "minimatch" "11.0.3" at "node_modules/minimatch"
    And npm stands in, refusing with "npm error code <code>"
    When pubrules applies the floors
    Then the floors left "minimatch" for the cause "<cause>"

    Examples:
      | code      | cause      |
      | EOVERRIDE | npm-failed |
      | ETARGET   | too-new    |

  Scenario: A copy of an older major than the fix's is never overridden across the major
    Given the npm lock has "minimatch" "10.2.0" at "node_modules/glob/node_modules/minimatch"
    And npm stands in, moving "node_modules/glob/node_modules/minimatch" to "11.0.12"
    When pubrules applies the floors
    Then package.json has no overrides
    And npm was not run
    And the floors left "minimatch 10.2.0 at node_modules/glob/node_modules/minimatch: needs a requirement change (its fix is only in 11.0.0 and later, a newer major; the package that depends on it must move, since no override crosses a major)"
    And the floors left "minimatch" for the cause "newer-major"

  Scenario: Beside a copy of an older major, the floor's own major is still raised
    Given the npm lock has "minimatch" "11.0.3" at "node_modules/minimatch"
    And the npm lock has "minimatch" "10.2.0" at "node_modules/glob/node_modules/minimatch"
    And npm stands in, moving "node_modules/minimatch" to "11.0.12"
    When pubrules applies the floors
    Then package.json overrides "minimatch@>=11.0.0 <11.0.10" with ">=11.0.10 <12.0.0"
    And the floors moved "minimatch 11.0.3 -> 11.0.12 at node_modules/minimatch (GHSA-minimatch)"
    And the floors left "minimatch 10.2.0 at node_modules/glob/node_modules/minimatch: needs a requirement change (its fix is only in 11.0.0 and later, a newer major; the package that depends on it must move, since no override crosses a major)"
    And the floors left "minimatch" for the cause "newer-major"

  Scenario: An npm package in a subdirectory gets its own scoped override
    Given the npm package "clients/js" locks "minimatch" "11.0.3" at "node_modules/minimatch"
    And npm stands in for "clients/js", moving "node_modules/minimatch" to "11.0.12"
    When pubrules applies the floors
    Then "clients/js/package.json" overrides "minimatch@>=11.0.0 <11.0.10" with ">=11.0.10 <12.0.0"
    And npm ran in "clients/js"
    And the floors moved "minimatch 11.0.3 -> 11.0.12 at clients/js/node_modules/minimatch (GHSA-minimatch)"

  Scenario: A subdirectory's npm copy below a floor fails the check
    Given the npm package "clients/js" locks "minimatch" "11.0.3" at "node_modules/minimatch"
    When pubrules checks the floors
    Then one floors problem is "minimatch 11.0.3 in clients/js/package-lock.json at node_modules/minimatch is below the floor 11.0.10 (GHSA-minimatch)"

  Scenario: A lock inside node_modules is not a package of the repository's
    Given the npm package "node_modules/dep" locks "minimatch" "11.0.3" at "node_modules/minimatch"
    When pubrules checks the floors
    Then there are no floors problems

  Scenario: A lock with no package.json beside it is a fixture, not a package
    Given a lock alone at "tests/fixtures" has "minimatch" "11.0.3" at "node_modules/minimatch"
    When pubrules checks the floors
    Then there are no floors problems

  Scenario: An override of pubrules' own for a floor no copy needs any more goes
    Given a package.json with the override "minimatch@>=10.0.0 <11.0.5": ">=11.0.5 <12.0.0"
    And the npm lock has "minimatch" "11.0.12" at "node_modules/minimatch"
    When pubrules applies the floors
    Then package.json has no overrides

  Scenario: An override of pubrules' own for a floor still in force stays when it holds every copy up
    Given a package.json with the override "minimatch@>=11.0.0 <11.0.10": ">=11.0.10 <12.0.0"
    And the npm lock has "minimatch" "11.0.12" at "node_modules/minimatch"
    When pubrules applies the floors
    Then package.json overrides "minimatch@>=11.0.0 <11.0.10" with ">=11.0.10 <12.0.0"
    And npm was not run

  Scenario: A person's range-keyed override for a package no floor names stays
    Given a package.json with the override "other@<2.0.0": "1.5.0"
    And the npm lock has "minimatch" "11.0.12" at "node_modules/minimatch"
    When pubrules applies the floors
    Then package.json overrides "other@<2.0.0" with "1.5.0"

  Scenario: Python floors become constraints the lock resolves within
    Given the Python lock pins "urllib3" at "2.5.0"
    And the lock stands in, moving "urllib3" to "2.6.2"
    When pubrules applies the floors
    Then the file "tests/constraints.txt" includes "urllib3>=2.6.0"
    And the floors moved "urllib3 2.5.0 -> 2.6.2 in tests/requirements.lock (GHSA-urllib3)"

  Scenario: A crate is updated by cargo to the floor, by the locked copy it names
    Given Cargo.lock has the dependency "serde_json" "1.0.140" and the workspace crate "my-core"
    And cargo stands in, moving "serde_json" to "1.0.157"
    When pubrules applies the floors
    Then cargo was run as "cargo update -p serde_json@1.0.140 --precise 1.0.157"
    And the floors moved "serde_json 1.0.140 -> 1.0.157 in Cargo.lock (RUSTSEC-serde_json)"

  Scenario: A crate locked twice, once at the fix already, is still raised
    Given Cargo.lock has the dependency "serde_json" "1.0.140" and the workspace crate "my-core"
    And Cargo.lock has "serde_json" "1.0.157" too
    And cargo stands in, moving nothing
    When pubrules applies the floors
    Then the floors left "serde_json 1.0.140 in Cargo.lock: needs a requirement change (Cargo.toml allows no version at or above 1.0.157)"
    And the floors moved nothing

  Scenario: A crate whose requirement excludes the floor takes the lowest fix for its own version
    Given the crates floor for "serde_json" is "2.0.3", fixed in "1.0.157" for 1 and "2.0.3" for 2
    And Cargo.lock has the dependency "serde_json" "1.0.140" and the workspace crate "my-core"
    And cargo stands in, moving "serde_json" to "1.0.157" alone
    When pubrules applies the floors
    Then the floors moved "serde_json 1.0.140 -> 1.0.157 in Cargo.lock (RUSTSEC-serde_json)"

  Scenario: A cargo update that fails part-way leaves the lock as it was
    Given Cargo.lock has the dependency "serde_json" "1.0.140" and the workspace crate "my-core"
    And cargo stands in, moving "serde_json" to "1.0.150" and then failing
    When pubrules applies the floors
    Then the floors left "serde_json 1.0.140 in Cargo.lock: needs a requirement change (Cargo.toml allows no version at or above 1.0.157)"
    And the floors left "serde_json" for the cause "requirement"
    And Cargo.lock is as it was

  Scenario: A crate Cargo.toml holds below the fix is left, saying so
    Given Cargo.lock has the dependency "serde_json" "1.0.140" and the workspace crate "my-core"
    And cargo stands in, moving nothing
    When pubrules applies the floors
    Then the floors left "serde_json 1.0.140 in Cargo.lock: needs a requirement change (Cargo.toml allows no version at or above 1.0.157)"
    And the floors left "serde_json" for the cause "requirement"

  Scenario: A raised crate cargo vet does not cover is said to need an audit, and none is written
    Given Cargo.lock has the dependency "serde_json" "1.0.140" and the workspace crate "my-core"
    And the repository has supply-chain audits
    And cargo stands in, moving "serde_json" to "1.0.157", with cargo vet missing "serde_json:1.0.157"
    When pubrules applies the floors
    Then the floors left "serde_json 1.0.157: needs a cargo vet audit (`cargo vet diff` or `cargo vet certify`; the nightly writes none)"
    And the floors left "serde_json" for the cause "audit"
    And the supply-chain audits are as they were

  @rule:floors.applied
  Rule: The floors the check reads are the ones apply copied in

  Scenario: apply copies the floors in, which the check then reads
    When pubrules applies the floors
    Then "floors.json" lists the same floors as "floors-in.json"

  Scenario: A repository pinning a pubrules before floors is left alone
    Given the repository pins pubrules "0.59.1"
    When I run pubrules "floors" "apply" "floors-in.json"
    Then it succeeds
    And it prints "left: this repository pins pubrules 0.59.1, whose sync --check reads no floors.json"
    And the file "floors.json" does not exist

  Scenario: A tool's own change of package.json stays when it lowers nothing
    Given a package.json with the override "minimatch": "11.0.3"
    And the npm lock has "minimatch" "11.0.3" at "node_modules/minimatch"
    And npm's registry has "minimatch" 11.0.3, 11.0.10 and 11.0.12 of long ago, 12.0.0 of long ago and 11.0.13 of today
    And npm stands in, moving "node_modules/minimatch" to "11.0.12"
    When package.json's override of "minimatch" is changed to "11.0.12"
    Then the change stays
    And package.json's only override is "minimatch" with "11.0.12"

  Scenario Outline: A tool's own change of package.json is put back when npm <does>
    Given a package.json with the override "minimatch": "11.0.3"
    And the npm lock has "minimatch" "11.0.3" at "node_modules/minimatch"
    And the npm lock has "minimatch" "11.0.1" at "node_modules/glob/node_modules/minimatch"
    And npm's registry has "minimatch" 11.0.0, 11.0.1, 11.0.3 and 11.0.12 of long ago, 12.0.0 of long ago and 11.0.13 of today
    And npm stands in, moving "node_modules/minimatch" to "<version>"
    When package.json's override of "minimatch" is changed to "<version>"
    Then the change is put back: "<why>"

    Examples:
      | does                        | version | why                                                               |
      | takes a lower version       | 11.0.0  | minimatch 11.0.0 is lower than it was                             |
      | takes another copy's older  | 11.0.1  | minimatch 11.0.3 went down to 11.0.1 at node_modules/minimatch    |
      | crosses a major             | 12.0.0  | minimatch 12.0.0 is of a major the lock had no copy of            |
      | takes a version that waits  | 11.0.13 | npm took minimatch 11.0.13, which waits                           |

  Scenario: A tool's own change is put back when a package gets another major the lock had for someone else
    Given a package.json with the override "minimatch@^3": "9.0.9"
    And the npm lock has "minimatch" "9.0.9" at "node_modules/minimatch"
    And the npm lock has "glob" "7.2.3" at "node_modules/glob", which needs "minimatch"
    And the npm lock has "minimatch" "3.1.5" at "node_modules/glob/node_modules/minimatch"
    And npm stands in, dropping "node_modules/glob/node_modules/minimatch"
    When package.json's override of "minimatch@^3" is changed to "9.0.9"
    Then the change is put back: "glob would get minimatch 9.0.9, another major than 3.1.5"

  Scenario: A newer version of the package that needs it may bring a new major, where the tool says so
    Given the npm lock has "glob" "7.2.3" at "node_modules/glob", which needs "minimatch"
    And the npm lock has "minimatch" "10.2.0" at "node_modules/minimatch"
    And npm stands in, moving "node_modules/glob" to "7.3.0" and "node_modules/minimatch" to "11.0.12"
    When package.json's "glob" is raised to "^7.3.0", which may bring a new major of "minimatch"
    Then the change stays

  Scenario Outline: A new major the tool allows is still put back when <case>
    Given the npm lock has "glob" "7.2.3" at "node_modules/glob", which needs "minimatch"
    And the npm lock has "minimatch" "10.2.0" at "node_modules/minimatch"
    And npm stands in, moving "node_modules/glob" to "<glob>" and "node_modules/minimatch" to "<minimatch>"
    When package.json's "glob" is raised to "^7.3.0", which may bring a new major of "<allowed>"
    Then the change is put back: "<why>"

    Examples:
      | case                             | glob  | minimatch | allowed   | why                                                          |
      | what needs it stays as it was    | 7.2.3 | 11.0.12   | minimatch | glob would get minimatch 11.0.12, another major than 10.2.0  |
      | it is an older major             | 7.3.0 | 9.0.9     | minimatch | minimatch 9.0.9 is of a major the lock had no copy of        |
      | it was allowed for another       | 7.3.0 | 11.0.12   | glob      | minimatch 11.0.12 is of a major the lock had no copy of      |

  Scenario: apply needs the floors file
    When I run pubrules "floors" "apply"
    Then it fails
    And stderr mentions "the following arguments are required: FILE"
