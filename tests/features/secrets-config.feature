Feature: pubrules reads what pubrules.json says about secrets, and never a value
  Everything a repository says about Bitwarden is in pubrules.json's
  bitwarden block, which pubsec owns and reads: the project ./with-secrets
  reads, github_app and to_github, the values a repository needs and where
  they go on GitHub, and signing_keys, each signing key and where it is
  backed up. `pubrules sync --check` refuses a block it can't use, and `sync`
  moves what earlier releases kept elsewhere into it. The commands that send,
  write or back up those values are pubsec's, and the ones that were
  pubrules' say so.

  @rule:secrets_config.no-values
  Rule: A secrets setting is checked for its shape, and a value is never shown

  Scenario Outline: A wrong to_github list is refused by sync
    Given an empty repository
    And a file "pubrules.json" holding "{"kind": "utility", "bitwarden": {"version": 1, "to_github": <list>}}"
    When I run pubrules "sync" "--check"
    Then the exit code is 1
    And stderr mentions "<message>"

    Examples:
      | list                                                    | message                   |
      | {}                                                      | it must be a list         |
      | [1]                                                     | needs "from"              |
      | [{"from": "a", "to": "A"}]                              | needs "from"              |
      | [{"from": "a b", "to": "A", "kind": "secret"}]          | A's "from" is not         |
      | [{"from": "a", "to": "low", "kind": "secret"}]          | low's "to" must be        |
      | [{"from": "a", "to": "A", "kind": "plain"}]             | A's "kind" must be        |
      | [{"from": "a", "to": "A", "kind": 1}]                   | A's "kind" must be        |
      | [{"from": "a", "to": "A", "kind": "secret", "environment": "a b"}] | A's "environment" is not |
      | [{"from": "a", "to": "A", "kind": "secret", "environment": 1}] | A's "environment" is not |
      | [{"from": "a", "to": "A", "kind": "secret", "extra": 1}] | needs "from"              |
      | [{"from": "a", "to": "A", "kind": "secret", "environment": "e"}, {"from": "b", "to": "A", "kind": "secret", "environment": "e"}] | two of them have the same |
      | [{"from": 1, "to": 2, "kind": "secret"}]                | 2's "from" is not         |
      | [{"from": "a", "to": "A", "kind": "secret"}, {"from": "b", "to": "A", "kind": "secret"}] | two of them have the same |

  Scenario Outline: pubrules sync refuses a bad github_app
    Given an empty repository
    And a file "pubrules.json" holding "{"kind": "utility", "bitwarden": {"version": 1, "github_app": <block>}}"
    When I run pubrules "sync" "--check"
    Then the exit code is 1
    And stderr mentions "<message>"

    Examples:
      | block                                                                                                                      | message                       |
      | 1                                                                                                                          | it must be an object          |
      | {}                                                                                                                         | id needs "from"               |
      | {"id": {"from": "a", "to": "A"}}                                                                                           | installation_id needs "from"  |
      | {"id": {"from": "a", "to": "A"}, "installation_id": {"from": "b", "to": "B"}, "key": {"from": "c", "to": "C"}, "extra": 1} | extra is not a setting        |
      | {"id": {"from": "a b", "to": "A"}, "installation_id": {"from": "b", "to": "B"}, "key": {"from": "c", "to": "C"}}           | id's "from" is not            |
      | {"id": {"from": "a", "to": "lower"}, "installation_id": {"from": "b", "to": "B"}, "key": {"from": "c", "to": "C"}}         | id's "to" must be             |
      | {"id": {"from": "a", "to": "GITHUB_X"}, "installation_id": {"from": "b", "to": "B"}, "key": {"from": "c", "to": "C"}}      | id's "to" must be             |
      | {"id": {"from": "a", "to": "A"}, "installation_id": {"from": "b", "to": "A"}, "key": {"from": "c", "to": "C"}}             | two of them have the same     |
      | {"id": {"from": 1, "to": 2}, "installation_id": {"from": "b", "to": "B"}, "key": {"from": "c", "to": "C"}}                 | id's "from" is not            |
      | {"id": {"from": "a", "to": "A"}, "installation_id": {"from": "b", "to": "B"}, "key": {"from": "c", "to": "C"}, "client_id": "d"} | client_id needs "from"   |
      | {"id": {"from": "a", "to": "A"}, "installation_id": {"from": "b", "to": "B"}, "key": {"from": "c", "to": "C"}, "client_id": {"from": "d", "to": "d"}} | client_id's "to" must be |
      | {"id": {"from": "a", "to": "A"}, "installation_id": {"from": "b", "to": "B"}, "key": {"from": "c", "to": "C"}, "client_id": {"from": "d", "to": "A"}} | two of them have the same |

  Scenario Outline: pubrules sync takes a sound block, with or without the app's client id
    Given a repository initialised as "utility"
    And its pubrules.json's bitwarden block has a sound github_app <with>
    When I run pubrules "sync"
    And I run pubrules "sync" "--check"
    Then it prints "in step"
    And the file "pubsec" can be run

    Examples:
      | with                |
      | without a client id |
      | with a client id    |

  Scenario Outline: A client id is checked for its shape, never shown
    When pubrules checks "<value>" as a client_id
    Then its verdict is <verdict>

    Examples:
      | value                | verdict                  |
      | Iv23liR3RvIw58sFy12M | nothing                  |
      | Iv1.0123456789abcdef | nothing                  |
      | 5529889              | "is not a client id"     |
      | iv23liR3RvIw58sFy12M | "is not a client id"     |
      |                      | "is empty"               |

  @rule:bitwarden_block.sound-block
  Rule: Everything about Bitwarden is in one sound bitwarden block

  Scenario Outline: sync --check refuses signing_keys it can't use
    Given a repository initialised as "utility"
    And its bitwarden block's signing_keys is <block>
    When I run pubrules "sync" "--check"
    Then it fails
    And stderr mentions "<problem>"

    Examples:
      | block                                                                      | problem                                |
      | [{"path": "k"}]                                                            | needs project                          |
      | {"path": "k"}                                                              | must be a list                         |
      | [{"path": "/abs/k", "project": "p", "name": "n"}]                          | path is from the repository's root     |
      | [{"path": "../k", "project": "p", "name": "n"}]                            | path leaves the repository             |
      | [{"path": "k", "project": "p", "name": "-n"}]                              | name must be a letter                  |
      | [{"path": "k", "project": "p", "name": "n", "extra": 1}]                   | extra is not a setting                 |
      | [{"path": "k", "bitwarden": {"project": "p", "name": "n"}}]                | bitwarden is not a setting             |
      | [{"path": "k", "project": {"id": "nope"}, "name": "n"}]                    | must be the project's id, a UUID       |
      | [{"path": "k", "project": {"id": "11111111-2222-3333-4444-555555555555", "colour": 1}, "name": "n"}] | project.colour is not a setting |

  Scenario Outline: sync --check refuses a bitwarden block it can't use
    Given a repository initialised as "utility"
    And its pubrules.json's bitwarden block is <block>
    When I run pubrules "sync" "--check"
    Then it fails
    And stderr mentions "<problem>"

    Examples:
      | block                                                                          | problem                                  |
      | "Sustenaut"                                                                    | it must be an object                     |
      | {"project": "Sustenaut"}                                                       | version must be 1                        |
      | {"version": 2, "project": "Sustenaut"}                                         | version must be 1                        |
      | {"version": 1, "projects": "Sustenaut"}                                        | projects is not a setting                |
      | {"version": 1, "project": ""}                                                  | project must be the Bitwarden project    |
      | {"version": 1, "also": {"project": "Pub"}}                                     | also is {                                |
      | {"version": 1, "terraform": {"secrets": "maps"}}                               | terraform.secrets is "declared" or "map" |
      | {"version": 1, "terraform": {"secrets": "map"}}                                | needs terraform.names_from               |
      | {"version": 1, "aliases": "infra/aliases.json"}                                | aliases is a list of files               |
      | {"version": 1, "ci_values": {"environment": "terraform"}}                      | ci_values is {                           |
      | {"version": 1, "org_secrets": "all"}                                           | org_secrets is one organization          |
      | {"version": 1, "project": "0.11111111-2222-3333-4444-555555555555.abcdef"}     | bitwarden.project looks like a secret    |
      | {"version": 1, "to_github": [{"from": "Ab1Cd2Ef3Gh4Ij5Kl6Mn7Op8Qr9St0UvWx", "to": "A", "kind": "secret"}]} | bitwarden.to_github[0].from looks like a secret |

  Scenario: A sound block with every part is in step
    Given a repository initialised as "utility"
    And a file "secrets.tf" holding "locals {}"
    And its pubrules.json's bitwarden block is {"version": 1, "project": "Sustenaut", "also": {"project": "Pub", "names": ["some-key"]}, "terraform": {"dir": ".", "secrets": "map", "names_from": "secrets.tf"}, "aliases": ["aliases.json"], "ci_values": {"environment": "terraform", "names": ["some-token"]}, "signing_keys": [{"path": "corpus/.publet/signing.key", "project": {"id": "11111111-2222-3333-4444-555555555555", "name": "Pub"}, "name": "pub-signing-key-x"}], "to_github": [{"from": "some-token", "to": "SOME_TOKEN", "kind": "secret"}], "org_secrets": {"org": "o", "repositories": ["r"], "app": {}}}
    When I run pubrules "sync"
    And I run pubrules "sync" "--check"
    Then it prints "in step"
    And the file "with-secrets" can be run
    And the file "pubsec" can be run

  Scenario: sync moves with-secrets.json and the top-level blocks into the bitwarden block
    Given a repository initialised as "utility"
    And a file "with-secrets.json" holding "{"comment": "old", "project": "Sustenaut", "terraform": {"dir": "infra", "secrets": "declared"}}"
    And its pubrules.json's top-level signing_keys is [{"path": "corpus/.publet/signing.key", "bitwarden": {"project": "Pub", "name": "pub-signing-key-x"}}]
    And its pubrules.json's top-level secrets is [{"from": "some-token", "to": "SOME_TOKEN", "kind": "secret"}]
    And its pubrules.json's top-level github_app is {"id": {"from": "a", "to": "A"}, "installation_id": {"from": "b", "to": "B"}, "key": {"from": "c", "to": "C"}}
    And its pubrules.json's top-level org_secrets is {"org": "o", "repositories": ["r"], "app": {}}
    When I run pubrules "sync" "--check"
    Then it fails
    And stderr mentions "with-secrets.json, signing_keys, github_app, secrets, org_secrets: pubsec reads these from pubrules.json's bitwarden block now; run `pubrules sync`"
    When I run pubrules "sync"
    Then it prints "deleted  with-secrets.json"
    And the file "with-secrets.json" does not exist
    And pubrules.json's bitwarden block is {"version": 1, "project": "Sustenaut", "terraform": {"dir": "infra", "secrets": "declared"}, "signing_keys": [{"path": "corpus/.publet/signing.key", "project": "Pub", "name": "pub-signing-key-x"}], "github_app": {"id": {"from": "a", "to": "A"}, "installation_id": {"from": "b", "to": "B"}, "key": {"from": "c", "to": "C"}}, "to_github": [{"from": "some-token", "to": "SOME_TOKEN", "kind": "secret"}], "org_secrets": {"org": "o", "repositories": ["r"], "app": {}}}
    And pubrules.json has no "signing_keys", "github_app", "secrets" or "org_secrets"
    And the file "with-secrets" can be run
    When I run pubrules "sync" "--check"
    Then it prints "in step"

  Scenario: A value kept both in the block and outside it stops sync
    Given a repository initialised as "utility"
    And its pubrules.json's bitwarden block is {"version": 1, "project": "Sustenaut"}
    And a file "with-secrets.json" holding "{"project": "Pub"}"
    When I run pubrules "sync"
    Then it fails
    And stderr mentions "already has project, and another one is kept outside it"
    And the file "with-secrets.json" exists

  Scenario: Signing keys alone get ./pubsec, and no ./with-secrets
    Given a repository initialised as "utility"
    And its bitwarden block's signing_keys is [{"path": "corpus/.publet/signing.key", "project": "Pub", "name": "pub-signing-key-x"}]
    When I run pubrules "sync"
    Then the file "pubsec" can be run
    And the file "with-secrets" does not exist

  Scenario: Recording cassettes needs a Bitwarden project to read the recorder app from
    Given a repository initialised as "utility"
    And its pubrules.json's top-level pubtest is {"cassettes": true}
    When I run pubrules "sync" "--check"
    Then it fails
    And stderr mentions "pubtest block records cassettes"
    And stderr mentions "name the Bitwarden project in pubrules.json's bitwarden block"

  @rule:cli.moved-commands
  Rule: A command that moved to pubsec says where, and fails

  Scenario Outline: A command that moved to pubsec says where, and fails
    Given a repository initialised as "utility"
    When I run pubrules <command>
    Then the exit code is 2
    And stderr mentions "pubrules: this is now ./pubsec <then>; run pubrules sync to get the launcher"

    Examples:
      | command                                              | then                                     |
      | "secrets" "run" "--" "terraform" "plan"              | run -- terraform plan                    |
      | "app-secrets" "--check"                              | app-secrets --check                      |
      | "github-app" "create" "app.json"                     | github-app create app.json               |
      | "service-account-key" "create" "--account" "a@b"     | service-account-key create --account a@b |
      | "signing-key" "backup" "--dry-run"                   | signing-key backup --dry-run             |
