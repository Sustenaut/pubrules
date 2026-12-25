Feature: Publishing signed records: the publishing block and its make-public workflow
  A repository whose pubrules.json has a publishing block (publet's `pub make-public`)
  gets a make-public workflow: on a pull request that changes the list of published
  records it checks the list and looks its links up in the public tenants; on main it
  copies what the list publishes from the private tenant to the public one. publet
  owns the block and its version; pubrules checks its shape, and that the deploy block
  declares both tenants as storage.tenant needs with the same private flag, so the
  walk compares them with storage's tenants.json.

  Background:
    Given a repository initialised as "utility"
    And a file "integrations.json" holding "{"uses": []}"

  @rule:publishing.one-writer
  Rule: Signed records are made public only by the workflow, from a tenant nothing else writes

  Scenario: sync writes the make-public workflow, its check on pull requests and its copy on main
    Given pubrules.json has a publishing block for the tenants "example" and "example-public"
    And pubrules.json's deploy block declares both tenants, the public one written by the copy workflow alone
    When I run pubrules "sync"
    Then it succeeds
    And the file ".github/workflows/make-public.yml" includes "/pubrules/.github/workflows/job-make-public.yml@"
    And the file ".github/workflows/make-public.yml" includes "with: {"action": "check"}"
    And the file ".github/workflows/make-public.yml" includes "with: {"action": "copy", "private": "example"}"
    And the file ".github/workflows/make-public.yml" includes "paths: ["published.json", "published/objects/**", "pubrules.json"]"
    And the file ".github/workflows/make-public.yml" includes "github.ref == 'refs/heads/main'"
    And the file ".github/workflows/make-public.yml" includes "id-token: write"
    And "integrations.json" lists ".github/workflows/make-public.yml" under "github.actions-oidc"

  Scenario: A deploy block that does not declare a tenant stops sync
    Given pubrules.json has a publishing block for the tenants "example" and "example-public"
    When I run pubrules "sync" "--check"
    Then it fails
    And stderr mentions "the deploy block declares no storage.tenant need named example,"

  Scenario: A tenant the deploy block declares with another private flag stops sync
    Given pubrules.json has a publishing block for the tenants "example" and "example-public"
    And pubrules.json's deploy block declares both tenants, the public one written by the copy workflow alone
    And the deploy block's storage.tenant "example-public" says "private": true
    When I run pubrules "sync" "--check"
    Then it fails
    And stderr mentions "the deploy block's storage.tenant example-public must say "private": false"

  Scenario: A public tenant anything else may write stops sync
    Given pubrules.json has a publishing block for the tenants "example" and "example-public"
    And pubrules.json's deploy block declares both tenants, the public one written by the copy workflow alone
    And the deploy block's storage.tenant "example-public" may also be written by "team:storage-corpus"
    When I run pubrules "sync" "--check"
    Then it fails
    And stderr mentions "must let the copy workflow alone write"

  Scenario: Without a publishing block there is no workflow, and a written one is to be deleted
    Given pubrules.json has a publishing block for the tenants "example" and "example-public"
    And pubrules.json's deploy block declares both tenants, the public one written by the copy workflow alone
    And I run pubrules "sync"
    And pubrules.json has no publishing block
    When I run pubrules "sync" "--check"
    Then stderr mentions "delete .github/workflows/make-public.yml: pubrules.json has no publishing block"

  Scenario Outline: A publishing block that is wrong stops sync, saying why
    Given pubrules.json's publishing block is <block>
    When I run pubrules "sync" "--check"
    Then it fails
    And stderr mentions "<said>"

    Examples:
      | block                                                                     | said                                       |
      | []                                                                        | it must be an object                       |
      | {"version": 2}                                                            | version must be 1, the one publet reads    |
      | {"version": 1, "other": 1}                                                | other is not a setting                     |
      | {"version": 1, "tenants": [{"name": "a", "private": true}]}               | tenants is two storage tenants             |
      | {"version": 1, "publishers": ["reader.david"]}                            | publishers is a list of key objects' identifiers |
      | {"version": 1, "list": "../published.json"}                               | list is a path in the repository           |
      | {"version": 1, "elsewhere": [{"url": "http://x.example", "objects": "o"}]} | elsewhere is a list of                     |

  Scenario: pubrules ships the reusable make-public job
    When I read the workflows and actions pubrules ships
    Then pubrules' job-make-public.yml checks with pub make-public and integrations, its tools pinned by sha256
