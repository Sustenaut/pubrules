Feature: The audit reads a tool's interface and its entry points against the last release
  `pubrules audit prepare` compares a command-line tool's usage text (its
  USAGE or HELP string constant, read from source) with the same text at the
  last release tag: the commands and flags added and removed, each looked for
  in the README, and a removal with no breaking change row found. It lists
  each parse-like entry point that takes outside input, with whether a fuzz
  target reaches it, and leaves for a person only the ones new since the last
  release.

  Background:
    Given crates.io has none of the crates the Related rows name
    And the tool "demo-tool" released as "v0.1.0" with the usage "greet [--loud]" and "count FILE"

  @rule:audit_interface.changes
  Rule: What a release adds to or removes from a tool's interface and fuzzed entry points is listed against the last release

  Scenario: A command added and a flag removed are listed against the last release
    Given its usage now reads "greet" and "count FILE" and "wave"
    When I run pubrules "audit" "prepare" "--package" "demo-tool" "--version" "0.2.0" "--quick"
    Then it succeeds
    And the report "demo-tool" "0.2.0" marks "§9.3 Its versioned interface" for review, having found "since v0.1.0: commands added `wave`, removed none; flags added none, removed `--loud`"
    And the report "demo-tool" "0.2.0" lists under "Blocks a release" "`--loud` left the usage text since v0.1.0, and no unreleased change is `removed` or `changed`"
    And the report "demo-tool" "0.2.0" lists under "Falls short of the standard" "the usage text names `wave`, which the README does not"

  Scenario: An entry point every fuzz target reaches leaves nothing to judge
    Given its fuzz targets reach "decode" too
    When I run pubrules "audit" "prepare" "--package" "demo-tool" "--version" "0.1.1" "--quick"
    Then it succeeds
    And the report "demo-tool" "0.1.1" lists under "Sections met" "**§4, fuzzing:** every parse-like entry point is reached by a fuzz target, or was judged at the last release."

  Scenario: A removal recorded as a breaking change blocks nothing
    Given its usage now reads "greet" and "count FILE"
    And an unreleased "removed" change of "demo-tool"
    When I run pubrules "audit" "prepare" "--package" "demo-tool" "--version" "0.2.0" "--quick"
    Then it succeeds
    And the report "demo-tool" "0.2.0" lists under "Blocks a release" "None."

  Scenario: An unchanged usage text says so
    When I run pubrules "audit" "prepare" "--package" "demo-tool" "--version" "0.1.1" "--quick"
    Then it succeeds
    And the report "demo-tool" "0.1.1" marks "§9.3 Its versioned interface" for review, having found "the usage text is the same, byte for byte, as at v0.1.0"
    And the report "demo-tool" "0.1.1" marks "§9.1 Its documentation is its README" for review, having found "the usage text names 2 command(s) and 2 flag(s); the README names each"

  Scenario: A description wrapped onto a line of its own is not a command
    Given its usage wraps the description of "greet" onto "  of everyone at once"
    When I run pubrules "audit" "prepare" "--package" "demo-tool" "--version" "0.1.1" "--quick"
    Then it succeeds
    And the report "demo-tool" "0.1.1" marks "§9.1 Its documentation is its README" for review, having found "the usage text names 2 command(s) and 2 flag(s); the README names each"
    And the report "demo-tool" "0.1.1" marks "§9.3 Its versioned interface" for review, having found "since v0.1.0: commands added none, removed none; flags added none, removed none"

  Scenario: An entry point the last release had, which no fuzz target reaches, is a finding, and judging is not asked for
    When I run pubrules "audit" "prepare" "--package" "demo-tool" "--version" "0.1.1" "--quick"
    Then it succeeds
    And the report "demo-tool" "0.1.1" lists under "Falls short of the standard" "(`src/input.rs:9`). `decode` reads outside input and no fuzz target reaches it, as far as calls can be followed, as at v0.1.0"
    And the file "audit/demo-tool-0.1.1.md" does not include "### §4.1"

  Scenario: A new entry point no fuzz target reaches is left for a person to judge
    Given its source "src/input.rs" gains "pub(crate) fn read_config(text: &str) -> usize { text.len() }"
    When I run pubrules "audit" "prepare" "--package" "demo-tool" "--version" "0.1.1" "--quick"
    Then it succeeds
    And the report "demo-tool" "0.1.1" marks "§4.1 Every function that parses" for review, having found "`read_config` reads outside input, no fuzz target reaches it as far as calls can be followed, and it is new since v0.1.0"
    And the report "demo-tool" "0.1.1" marks "§4.1 Every function that parses" for review, having found "`src/input.rs:4`: `parse_line` is reached by a fuzz target"
