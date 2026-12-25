Feature: The audit asks crates.io for the newest release of each Related crate
  `pubrules audit prepare` asks crates.io, through integrations'
  crates-io.publish, for the newest release of each crate a Related crates
  (or Related tools) table names. A release newer than the row's version is
  worth considering, with both versions and the day it was asked. A row
  crates.io has no crate for keeps its version, for a person to judge. When
  crates.io cannot be asked, or refuses, the rule is left for a person and
  not carried, and the run still succeeds. The report's scopes record the
  rows against Cargo.lock, not crates.io's answers, so a new release on
  crates.io makes no accepted report stale.

  @rule:freshness.newest
  Rule: A Related crate's newest release is what crates.io says when asked, or is left for a person

  Scenario: A newer release on crates.io than a row gives is worth considering, dated the day it was asked
    Given the crate "library" released as "v0.1.0" and changed since, with pubrel giving "0.1.1"
    When I run pubrules "audit" "prepare" "--package" "demo" "--quick"
    Then it succeeds
    And the report "demo" "0.1.1" lists under "Worth considering" "**§1.6 Related crates** (`src/lib.rs:25`). crates.io has `itoa` "
    And the report "demo" "0.1.1" lists under "Worth considering" " as of 2026-10-28; the row says 1.0.9: re-check the row at "
    And the report "demo" "0.1.1" lists under "Checks run" "| crates.io: the newest release of each Related crates row | 2 asked: 1 newer |"
    And the "crates-io.publish" integration was asked "GET /api/v1/crates/itoa" 1 times
    And the "crates-io.publish" integration wrote nothing

  Scenario: A row crates.io has no crate for keeps its version, for a person to judge
    Given the cassette of "A newer release on crates.io than a row gives is worth considering, dated the day it was asked"
    And the "crates-io.publish" integration answers "GET /api/v1/crates/itoa" with 404 and:
      """
      {"errors": [{"detail": "crate `itoa` does not exist"}]}
      """
    And the crate "library" released as "v0.1.0" and changed since, with pubrel giving "0.1.1"
    When I run pubrules "audit" "prepare" "--package" "demo" "--quick"
    Then it succeeds
    And the report "demo" "0.1.1" marks "§1.6" for review, having found "`itoa` 1.0.9; Cargo.lock: 1.0.15; not on crates.io, so its version stands as checked"
    And the report "demo" "0.1.1" does not say "crates.io has `itoa`"
    And the report "demo" "0.1.1" lists under "Checks run" "| 2 asked: 0 newer, 1 not on crates.io |"

  Scenario: When crates.io can't be reached, the rule is left for a person with why, and the run succeeds
    Given the "crates-io.publish" integration can't be reached
    And the crate "library" released as "v0.1.0" and changed since, with pubrel giving "0.1.1"
    When I run pubrules "audit" "prepare" "--package" "demo" "--quick"
    Then it succeeds
    And the report "demo" "0.1.1" marks "§1.6" for review, having found "not carried from an earlier report: crates.io could not be asked for the newest releases ("
    And the report "demo" "0.1.1" lists under "Checks not run" "- **crates.io: the newest release of each Related crates row:** crates.io could not be asked ("
    And the report "demo" "0.1.1" does not say "crates.io has `"

  Scenario: When crates.io refuses, the rule is left for a person with its answer
    Given the "crates-io.publish" integration answers "GET /api/v1/crates/itoa" with 403 and:
      """
      {"errors": [{"detail": "We require that all requests include a User-Agent header."}]}
      """
    And the crate "library" released as "v0.1.0" and changed since, with pubrel giving "0.1.1"
    When I run pubrules "audit" "prepare" "--package" "demo" "--quick"
    Then it succeeds
    And the report "demo" "0.1.1" marks "§1.6" for review, having found "crates.io answered 403 for itoa"
    And the report "demo" "0.1.1" lists under "Checks not run" "crates.io answered 403 for itoa"

  Scenario: When crates.io can't be reached, a rule the last release's report judged is judged again
    Given the "crates-io.publish" integration can't be reached
    And the tool "demo-tool" released as "v0.1.0" with its audit accepted
    And since then only versions moved: its own, a workflow pin and a test lock
    When I run pubrules "audit" "prepare" "--package" "demo-tool" "--version" "0.1.1" "--quick"
    Then it succeeds
    And it prints "12 carried from 0.1.0"
    And the report "demo-tool" "0.1.1" marks "§9.8" for review, having found "not carried from an earlier report: crates.io could not be asked"
    And the report "demo-tool" "0.1.1" carries "§7.1 `SECURITY.md`" from "0.1.0" with its verdict

  Scenario: A newer release the last release's report found is asked for again, not carried
    Given crates.io has none of the crates the Related rows name
    And the tool "demo-tool" released as "v0.1.0" with its audit accepted, and the person's finding "crates.io has `ripgrep` 14.1.1 as of 2026-12-01; the row says 14.1.0: re-check the row at 14.1.1" on "§9.8 Related crates"
    And since then only versions moved: its own, a workflow pin and a test lock
    When I run pubrules "audit" "prepare" "--package" "demo-tool" "--version" "0.1.1" "--quick"
    Then it succeeds
    And the report "demo-tool" "0.1.1" carries "§9.8 Related tools" from "0.1.0" with its verdict
    And the report "demo-tool" "0.1.1" does not say "`ripgrep` 14.1.1"
