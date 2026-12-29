Feature: A package that keeps an items record has it checked
  A Python package whose pyproject.toml has a [tool.pubdep] table keeps an
  items record (items.json): its items, the tier of each, what each uses and
  their ids. pubrules pins pubdep beside the package's other test
  requirements, and the functional job runs `pubdep items --check`, so the
  record cannot drift from the code. A package without the table gets no
  pubdep.

  @rule:repository.items-check
  Rule: A package with an items record pins the pubdep that checks it, unless it is pubdep, whose source tree does

  Scenario: A [tool.pubdep] table brings the pubdep that checks the record
    Given a Python repository that does not lint
    And its pyproject.toml has a [tool.pubdep] table
    When I run pubrules "sync"
    Then it succeeds
    And tests/requirements-pubrules.txt pins the pubdep this pubrules checks records with

  Scenario: Without a [tool.pubdep] table there is no pubdep
    Given a Python repository that does not lint
    When I run pubrules "sync"
    Then it succeeds
    And tests/requirements-pubrules.txt names no pubdep

  Scenario: pubdep's own repository pins no released pubdep, since its source tree checks the record
    Given a Python repository that does not lint
    And its pyproject.toml has a [tool.pubdep] table
    And the package is pubdep itself, whose source records "demo" as "seen by the source tree"
    And a lock that pins this pubrules and no pubdep
    When I run pubrules "sync"
    Then it succeeds
    And tests/requirements-pubrules.txt names no pubdep
    When I run pubrules "sync" "--check"
    Then stderr does not mention "does not pin pubdep"

  Scenario: A lock without the pinned pubdep fails the check until pubrules lock
    Given a Python repository that does not lint
    And its pyproject.toml has a [tool.pubdep] table
    And a lock that pins this pubrules and no pubdep
    When I run pubrules "sync"
    Then it prints "now run `pubrules lock`"
    When I run pubrules "sync" "--check"
    Then it fails
    And stderr mentions "does not pin pubdep"
    Given a lock that pins this pubrules and the pubdep it checks records with
    When I run pubrules "sync" "--check"
    Then stderr does not mention "pubdep"

  @rule:repository.pubdep-pin
  Rule: A Rust workspace that pubdep reads gets its version from pubrules, and pins none of its own

  Scenario: A [workspace.metadata.pubdep] table brings the pubdep that `make rules` runs
    Given a Rust workspace that pubdep reads
    When I run pubrules "sync"
    Then tests/requirements-pubrules.txt pins the pubdep this pubrules checks records with
    And the file "tests/requirements-pubrules.txt" includes "[workspace.metadata.pubdep] table"

  Scenario: Without the table there is no pubdep, and the repository's own pin stays
    Given a Rust workspace
    And a file "tests/requirements.txt" holding:
      """
      pubtestrules==0.8.13
      pubdep==0.2.1
      -r requirements-pubrules.txt
      """
    When I run pubrules "sync"
    Then tests/requirements-pubrules.txt names no pubdep
    And the file "tests/requirements.txt" includes "pubdep==0.2.1"

  Scenario: Its own pin is taken out, with the comment that is about it
    Given a Rust workspace that pubdep reads
    And a file "tests/requirements.txt" holding:
      """
      # The steps the suite runs with.
      pubtestrules==0.8.13
      # `pubdep rules --check`: each rule is run by its scenarios.
      pubdep==0.2.1
      -r requirements-pubrules.txt
      # Coverage.
      coverage==7.16.2
      """
    When I run pubrules "sync"
    Then it prints "updated  tests/requirements.txt (pubdep: requirements-pubrules.txt pins it)"
    And the file "tests/requirements.txt" holds:
      """
      # The steps the suite runs with.
      pubtestrules==0.8.13
      -r requirements-pubrules.txt
      # Coverage.
      coverage==7.16.2
      """

  Scenario: A comment about something else above it stays
    Given a Rust workspace that pubdep reads
    And a file "tests/requirements.txt" holding:
      """
      # What the suite needs:
      pubdep==0.2.1
      pubtestrules==0.8.13
      -r requirements-pubrules.txt
      """
    When I run pubrules "sync"
    Then the file "tests/requirements.txt" holds:
      """
      # What the suite needs:
      pubtestrules==0.8.13
      -r requirements-pubrules.txt
      """

  Scenario: The file's own header right above the pin's comment stays
    Given a Rust workspace that pubdep reads
    And a file "tests/requirements.txt" holding:
      """
      # What the suite needs:
      # `pubdep rules --check`:
      # each rule is run by its scenarios.
      pubdep==0.2.1
      pubtestrules==0.8.13
      -r requirements-pubrules.txt
      """
    When I run pubrules "sync"
    Then the file "tests/requirements.txt" holds:
      """
      # What the suite needs:
      pubtestrules==0.8.13
      -r requirements-pubrules.txt
      """

  Scenario: A lock without the pubdep is said to need locking, whatever pubdep does there
    Given a Rust workspace that pubdep reads
    And a lock that pins this pubrules and no pubdep
    When I run pubrules "sync"
    Then it prints ", which requirements-pubrules.txt pins"

  Scenario: Its own pin fails the check
    Given a Rust workspace that pubdep reads
    And a file "tests/requirements.txt" holding:
      """
      pubtestrules==0.8.13
      pubdep==0.2.1
      -r requirements-pubrules.txt
      """
    When I run pubrules "sync" "--check"
    Then it fails
    And stderr mentions "tests/requirements.txt pins pubdep, which requirements-pubrules.txt pins now"

  Scenario: A pin in requirements that do not include the managed ones is the only one, so it stays
    Given a Rust workspace that pubdep reads
    And a file "tests/requirements.txt" holding:
      """
      pubtestrules==0.8.13
      pubdep==0.2.1
      """
    When I run pubrules "sync"
    Then the file "tests/requirements.txt" includes "pubdep==0.2.1"

  @rule:locking.items-record
  Rule: A lock writes the items record again, from the versions it pins

  Scenario: lock writes the items record again, from the lock it made
    An item's implementation id hashes the installed versions of what it
    imports, so a relock (the nightly's too) changes the record, and the
    same commit carries the new one.
    Given a Python repository that does not lint
    And its pyproject.toml has a [tool.pubdep] table
    And an index holding "demo" 1.0 and a pubdep that records the "demo" it finds installed
    And a file "tests/requirements.txt" holding:
      """
      demo==1.0
      pubdep
      """
    When I run pubrules "lock"
    Then it succeeds
    And it prints "wrote the record again"
    And pubdep wrote the record, with "demo" 1.0 installed beside it

  Scenario: lock writes the cublets record with a pubdep from 0.2, which renamed the item to a cublet
    pubdep 0.2 has `cublets` and cublets.json and no `items`; pubrules asks the
    pubdep the lock installed which names it uses.
    Given a Python repository that does not lint
    And its pyproject.toml has a [tool.pubdep] table
    And an index holding "demo" 1.0 and a pubdep 0.2 that records the "demo" it finds installed
    And a file "tests/requirements.txt" holding:
      """
      demo==1.0
      pubdep
      """
    When I run pubrules "lock"
    Then it succeeds
    And it prints "wrote the record again"
    And pubdep 0.2 wrote its cublets record, with "demo" 1.0 installed beside it

  Scenario: In pubdep's own repository lock writes the record with the source tree's pubdep
    Given a Python repository that does not lint
    And its pyproject.toml has a [tool.pubdep] table
    And the package is pubdep itself, whose source records "demo" as "seen by the source tree"
    And an index holding "demo" 1.0 and a pubdep that records the "demo" it finds installed
    And a file "tests/requirements.txt" holding:
      """
      demo==1.0
      """
    When I run pubrules "lock"
    Then it succeeds
    And the source tree's pubdep wrote the record, with "demo" as "seen by the source tree"

  Scenario: Without a [tool.pubdep] table lock writes no items record
    Given a Python repository that does not lint
    And an index holding "demo" 1.0 and a pubdep that records the "demo" it finds installed
    And a file "tests/requirements.txt" holding:
      """
      demo==1.0
      pubdep
      """
    When I run pubrules "lock"
    Then it succeeds
    And the file "items.json" does not exist

  Scenario: A lock with no pubdep is made, and says the record was not written
    Given a Python repository that does not lint
    And its pyproject.toml has a [tool.pubdep] table
    And an index holding "demo" 1.0 and a pubdep that records the "demo" it finds installed
    And a file "tests/requirements.txt" holding "demo==1.0"
    When I run pubrules "lock"
    Then it succeeds
    And stderr mentions "pins no pubdep"
    And the file "items.json" does not exist
