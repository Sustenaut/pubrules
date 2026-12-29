Feature: A release's audit carries the verdicts nothing has changed under
  `pubrules audit prepare` records, at the end of each report, the hashes of
  what each judged rule's verdict depends on (its scope in standard.json) and
  of the rule's words. The next release's prepare reads the report at the
  last release tag: when that report was accepted, each rule whose words and
  scope are unchanged keeps its verdict, labelled "carried from VERSION", and
  needs nobody. A rule judged per file is marked again only for the files
  that changed. `pubrules audit --check` hashes the tree again, and refuses a
  report whose judged rules' scopes changed after the commit it audited.

  Background:
    Given crates.io has none of the crates the Related rows name

  @rule:audit_scope.carry
  Rule: A verdict is carried to the next release only while nothing it was judged on has changed

  Scenario: A release that only moves dependencies carries every judged rule
    Given the tool "demo-tool" released as "v0.1.0" with its audit accepted
    And since then only versions moved: its own, a workflow pin and a test lock
    When I run pubrules "audit" "prepare" "--package" "demo-tool" "--version" "0.1.1" "--quick"
    Then it succeeds
    And it prints "13 carried from 0.1.0"
    And the report "demo-tool" "0.1.1" carries every rule the "0.1.0" report judged
    And the report "demo-tool" "0.1.1" lists under "Needs review" "None."
    And the report "demo-tool" "0.1.1" carries "§9.8 Related tools" from "0.1.0" with its verdict

  Scenario: A finding a person recorded against a carried rule is carried with it
    Given the tool "demo-tool" released as "v0.1.0" with its audit accepted, and the person's finding "SECURITY.md does not say what fuzzing has found" on "§7.1 SECURITY.md"
    And since then only versions moved: its own, a workflow pin and a test lock
    When I run pubrules "audit" "prepare" "--package" "demo-tool" "--version" "0.1.1" "--quick"
    Then it succeeds
    And the report "demo-tool" "0.1.1" lists under "Worth considering" "**§7.1 SECURITY.md**. SECURITY.md does not say what fuzzing has found (carried from 0.1.0)."
    And the report "demo-tool" "0.1.1" says "SECURITY.md does not say what fuzzing has found" once

  Scenario: A carried verdict keeps its first sentence, and one line on what has not changed
    Given the tool "demo-tool" released as "v0.1.0" with its audit accepted
    And its "0.1.0" report says of rule "9.1" "Verdict: met, with finding 3 (0.0.9's finding 2). Since v0.0.9 one pull request changed the usage."
    And that report already carries rule "9.1"'s line on what has not changed
    And since then only versions moved: its own, a workflow pin and a test lock
    When I run pubrules "audit" "prepare" "--package" "demo-tool" "--version" "0.1.1" "--quick"
    Then it succeeds
    And the report "demo-tool" "0.1.1" says of rule "9.1" only "Verdict: met, with finding 3 (0.0.9's finding 2)." and that nothing changed since "0.1.0"

  Scenario Outline: One changed source file marks only the per-file rules again, for that file
    Given the tool "demo-tool" released as "v0.1.0" with its audit accepted
    And since then "src/words.rs" changed
    When I run pubrules "audit" "prepare" "--package" "demo-tool" "--version" "0.1.1" "--quick"
    Then it succeeds
    And the report "demo-tool" "0.1.1" <does> "<rule>"

    Examples:
      | does                                        | rule                                                   |
      | marks again for "src/words.rs" only         | §9.2 Module docs still matter                          |
      | marks again for "src/words.rs" only         | §10.1 Writing                                          |
      | marks again for "src/words.rs" only         | §4.1 Every function that parses or verifies something |
      | carries from "0.1.0" with its verdict       | §9.1 Its documentation is its README and its `--help` |
      | carries from "0.1.0" with its verdict       | §7.1 `SECURITY.md`                                     |
      | carries from "0.1.0" with its verdict       | §3.3 Oracles                                           |
      | carries from "0.1.0" with its verdict       | §3.1 Test vectors from independent sources             |

  Scenario Outline: A verdict is not carried when what it was judged on has changed: <change>
    Given the tool "demo-tool" released as "v0.1.0" with its audit accepted, and the person's finding "the words fall short" on "<rule>"
    And since then this was released: <change>
    When I run pubrules "audit" "prepare" "--package" "demo-tool" "--version" "0.1.1" "--quick"
    Then it succeeds
    And the report "demo-tool" "0.1.1" has "<rule>" judged again, without its earlier verdict
    And the report "demo-tool" "0.1.1" does not say "the words fall short"
    And the report "demo-tool" "0.1.1" carries from "0.1.0" with its verdict "<kept>"

    Examples:
      | change                                | rule                                                   | kept                       |
      | the README's Commands section changes | §9.1 Its documentation is its README and its `--help` | §3.3 Oracles               |
      | a new test file "tests/oracle.rs"     | §3.3 Oracles                                           | §9.8 Related tools         |
      | a new SECURITY.md                     | §7.1 `SECURITY.md`                                     | §9.8 Related tools         |

  Scenario: A report that still marks rules for review is not carried from
    Given the tool "demo-tool" released as "v0.1.0" with its audit left unreviewed
    And since then only versions moved: its own, a workflow pin and a test lock
    When I run pubrules "audit" "prepare" "--package" "demo-tool" "--version" "0.1.1" "--quick"
    Then it succeeds
    And it prints "13 rule(s) need review; 0 carried from 0.1.0"
    And the report "demo-tool" "0.1.1" lists under "Carried from 0.1.0" "Nothing carried: audit/demo-tool-0.1.0.md at v0.1.0: it still marks rules for review"

  Scenario: A rule whose words in the standard changed is judged again, and only that rule
    Given the tool "demo-tool" released as "v0.1.0" with its audit accepted, though the standard's words for "9.8" have changed since
    And since then only versions moved: its own, a workflow pin and a test lock
    When I run pubrules "audit" "prepare" "--package" "demo-tool" "--version" "0.1.1" "--quick"
    Then it succeeds
    And it prints "1 rule(s) need review; 12 carried from 0.1.0"
    And the report "demo-tool" "0.1.1" marks "§9.8 Related tools" for review, having found "`ripgrep` 14.1.0"

  Scenario Outline: A report whose judged rules' scope changed after it was made is stale
    Given the tool "demo-tool" released as "v0.1.0" with its audit accepted
    And since then "src/words.rs" changed
    And the audit of "demo-tool" "0.1.1" has been prepared and accepted
    When <change>
    And I run pubrules "audit" "--check" "demo-tool" "0.1.1"
    Then it fails
    And stderr mentions "audit/demo-tool-0.1.1.md is stale"
    And stderr mentions "<names>"

    Examples:
      | change                                   | names                                                       |
      | "src/words.rs" changes again             | §9.2 Module docs still matter: src/words.rs changed         |
      | the README's Commands section changes    | §9.1 Its documentation is its README and its `--help`: readme:commands changed |
      | a new source file "src/more.rs" is added | §10.1 Writing: src/more.rs added                            |
      | a new test file "tests/oracle.rs" is added | §3.3 Oracles: tests changed                               |

  Scenario: A file git ignores under tests/ is not part of the tests
    Given the tool "demo-tool" released as "v0.1.0" with its audit accepted
    And since then "src/words.rs" changed
    And the audit of "demo-tool" "0.1.1" has been prepared and accepted
    When the test run leaves "tests/.pytest_cache/v/cache/lastfailed", which git ignores
    And I run pubrules "audit" "--check" "demo-tool" "0.1.1"
    Then it succeeds

  Scenario: Once a person has judged the change, rescoping records the tree as audited
    Given the tool "demo-tool" released as "v0.1.0" with its audit accepted
    And since then "src/words.rs" changed
    And the audit of "demo-tool" "0.1.1" has been prepared and accepted
    And "src/words.rs" changes again
    When I run pubrules "audit" "prepare" "--package" "demo-tool" "--version" "0.1.1" "--rescope"
    Then it succeeds
    And it prints "§9.2 Module docs still matter: src/words.rs changed"
    When I run pubrules "audit" "--check" "demo-tool" "0.1.1"
    Then it succeeds

  Scenario: Unchanged by later edits, an accepted report passes
    Given the tool "demo-tool" released as "v0.1.0" with its audit accepted
    And since then "src/words.rs" changed
    And the audit of "demo-tool" "0.1.1" has been prepared and accepted
    When I run pubrules "audit" "--check" "demo-tool" "0.1.1"
    Then it succeeds

  Scenario: A tool's undocumented private items are counted
    Given the tool "demo-tool" released as "v0.1.0" with its audit accepted
    When I run pubrules "audit" "prepare" "--package" "demo-tool" "--version" "0.1.1" "--quick"
    Then it succeeds
    And the report "demo-tool" "0.1.1" lists under "Checks run" "| `cargo clippy -p demo-tool -- -W clippy::missing_docs_in_private_items` | 1 undocumented private item(s) |"

  Scenario: A change to the standard in rules the report did not judge leaves it current
    Given the tool "demo-tool" released as "v0.1.0" with its audit accepted
    And since then "src/words.rs" changed
    And the audit of "demo-tool" "0.1.1" has been prepared and accepted
    And the standard has changed since the report "demo-tool" "0.1.1", in no rule it judged
    When I run pubrules "audit" "--check" "demo-tool" "0.1.1"
    Then it succeeds

  Scenario: A change to the words of a rule the report judged refuses it
    Given the tool "demo-tool" released as "v0.1.0" with its audit accepted
    And since then "src/words.rs" changed
    And the audit of "demo-tool" "0.1.1" has been prepared and accepted
    And the standard has changed since the report "demo-tool" "0.1.1", in the words of "9.8"
    When I run pubrules "audit" "--check" "demo-tool" "0.1.1"
    Then it fails
    And stderr mentions "judged 1 rule(s) whose words in the standard have changed since: §9.8 Related tools"

  Scenario: A rule the report judged that the standard no longer has refuses it
    Given the tool "demo-tool" released as "v0.1.0" with its audit accepted
    And since then "src/words.rs" changed
    And the audit of "demo-tool" "0.1.1" has been prepared and accepted
    And the report "demo-tool" "0.1.1" judged a rule "99.1" the standard has since dropped
    When I run pubrules "audit" "--check" "demo-tool" "0.1.1"
    Then it fails
    And stderr mentions "judged 1 rule(s) whose words in the standard have changed since: §99.1 (no longer in the standard)"

  Scenario: A scopes block that names a commit not found from HEAD refuses the report, whatever its header says
    Given the tool "demo-tool" released as "v0.1.0" with its audit accepted
    And since then "src/words.rs" changed
    And the audit of "demo-tool" "0.1.1" has been prepared and accepted
    And the scopes block of the report "demo-tool" "0.1.1" names a commit HEAD does not have
    When I run pubrules "audit" "--check" "demo-tool" "0.1.1"
    Then it fails
    And stderr mentions "which is not an ancestor of HEAD"

  Scenario: A report with no scopes block must name the current standard
    Given the tool "demo-tool" released as "v0.1.0" with its audit accepted
    And since then "src/words.rs" changed
    And the audit of "demo-tool" "0.1.1" has been prepared and accepted
    And the report "demo-tool" "0.1.1" has no scopes block
    And the standard has changed since the report "demo-tool" "0.1.1", in no rule it judged
    When I run pubrules "audit" "--check" "demo-tool" "0.1.1"
    Then it fails
    And stderr mentions "audited against another version of the standard"

  @rule:audit_scope.pins
  Rule: An audit stays current when a workflow's version pins move, and goes stale when what CI runs changes

  Scenario: An audit stays current when pubrules moves its pin, its generated release list and a version input
    Given the tool "demo-tool" released as "v0.1.0" with its audit accepted
    And since then "src/words.rs" changed
    And the workflow is the one pubrules generates
    And the audit of "demo-tool" "0.1.1" has been prepared and accepted
    When the nightly moves the workflow's pins, gives its plan a release list and moves its python-version
    And I run pubrules "audit" "--check" "demo-tool" "0.1.1"
    Then it succeeds

  Scenario Outline: An audit goes stale when what CI runs changes
    Given the tool "demo-tool" released as "v0.1.0" with its audit accepted
    And since then "src/words.rs" changed
    And the workflow is the one pubrules generates
    And the audit of "demo-tool" "0.1.1" has been prepared and accepted
    When <change>
    And I run pubrules "audit" "--check" "demo-tool" "0.1.1"
    Then it fails
    And stderr mentions "workflows changed"

    Examples:
      | change                                  |
      | the workflow gains a job that fuzzes    |
      | the workflow loses its cargo deny job   |
      | the workflow stops running on pull_request |

