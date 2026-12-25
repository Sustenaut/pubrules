Feature: The release and CI tools, downloaded prebuilt where pubrules pins them
  `pubrules tools install NAME@VERSION` puts each tool in a directory, for example
  ~/.cargo/bin. Where tools.json pins that version for this target, it downloads the
  archive. It checks the attestation, when the pin names one, and then the sha256 that
  pubrules reviewed. It never trusts the .sha256 published beside the archive. The binary
  must say its version. Otherwise cargo install builds it, as before. A tool that already
  says the version asked for is left as it is.

  Background:
    Given a prebuilt "demo" 1.2.3 archive whose binary says "demo 1.2.3"

  @rule:tools.verified
  Rule: A prebuilt tool is installed only when its hash, its provenance and its version are the pinned ones

  Scenario: A pinned version is downloaded, checked against its pin, and put in place
    Given tools.json pins "demo" 1.2.3 to that archive's sha256
    When I run pubrules tools "install demo@1.2.3"
    Then it succeeds
    And "demo" in the directory says "demo 1.2.3"
    And stdout mentions "demo 1.2.3: downloaded, sha256 as pinned"

  Scenario: An archive whose sha256 is not the pin is refused, whatever the .sha256 beside it says
    Given tools.json pins "demo" 1.2.3 to another sha256
    And the archive's own .sha256 file matches the archive
    When I run pubrules tools "install demo@1.2.3"
    Then it fails
    And stderr mentions "not the"
    And stderr mentions "pubrules pins, so it is not installed"
    And the directory has no "demo"

  Scenario: An attested pin is refused when gh does not verify its build provenance
    Given tools.json pins "demo" 1.2.3 to that archive's sha256, attested by "Sustenaut/pubtools"
    And gh attestation verify fails
    When I run pubrules tools "install demo@1.2.3"
    Then it fails
    And stderr mentions "has no build provenance from Sustenaut/pubtools that gh accepts"
    And the directory has no "demo"

  Scenario: An attested pin is installed once gh verifies it, against that repository
    Given tools.json pins "demo" 1.2.3 to that archive's sha256, attested by "Sustenaut/pubtools"
    And gh attestation verify succeeds
    When I run pubrules tools "install demo@1.2.3"
    Then it succeeds
    And gh was asked to verify the archive with "--repo Sustenaut/pubtools"
    And stdout mentions "demo 1.2.3: downloaded, attested, sha256 as pinned"

  Scenario: A binary that does not say its version is refused
    Given a prebuilt "demo" 1.2.3 archive whose binary says "demo 9.9.9"
    And tools.json pins "demo" 1.2.3 to that archive's sha256
    When I run pubrules tools "install demo@1.2.3"
    Then it fails
    And stderr mentions "does not say 1.2.3"
    And the directory has no "demo"

  Scenario: A version with no pin is built by cargo install, as before
    Given tools.json pins "demo" 1.2.3 to that archive's sha256
    When I run pubrules tools "install demo@2.0.0"
    Then it succeeds
    And cargo was asked to "install --locked demo-crate --version =2.0.0"

  Scenario: A tool that already says the version asked is left as it is
    Given tools.json pins "demo" 1.2.3 to another sha256
    And the directory holds a "demo" that says "demo 1.2.3"
    When I run pubrules tools "install demo@1.2.3"
    Then it succeeds
    And stdout mentions "demo 1.2.3: installed already"

  Scenario: pubrules' own tools.json is well formed, and every pin is an https URL with a sha256
    When I run pubrules tools "check" on pubrules' own tools.json
    Then it succeeds
    And stdout mentions "all well formed"

  Scenario: A pin naming something other than a repository for its attestation is refused before any download
    Given tools.json pins "demo" 1.2.3 to that archive's sha256, attested by "--help"
    When I run pubrules tools "install demo@1.2.3"
    Then it fails
    And stderr mentions "its attested_by is no OWNER/REPO"
    And the directory has no "demo"

  Scenario: A version that is no version is refused
    Given tools.json pins "demo" 1.2.3 to that archive's sha256
    When I run pubrules tools "install demo@--root=/"
    Then it fails
    And stderr mentions "is no NAME@VERSION"
