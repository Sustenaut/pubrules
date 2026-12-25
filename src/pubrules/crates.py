"""The crates workflow, .github/workflows/crates.yml, which `pubrules sync` writes from
pubrules.json's crates block for a Rust repository whose releases go to crates.io.

It packages each published crate of a release from the release's tag, attaches the
.crate files to the release and uploads each version crates.io does not hold yet, in
dependency order, by trusted publishing: crates.io's publisher for each crate names the
repository, crates.yml and the crates-io environment, so no registry token is kept
anywhere. It starts when a release is published, or by hand for a version released
already: nothing a pull request does, a fork's included, reaches a job that can write.
A release made with the workflow's own token starts no workflow, so pubrel's release
workflow must make it as the release app.

The crates are pubrules.json's `published` list, or else every package that does not set
`publish = false`, as RS-PKG reads them. The package job verifies each crate's build
(`cargo package --locked`) where no token exists; the publish job holds the short-lived
crates.io token for `cargo publish --no-verify` alone, so no build script runs beside it,
and then checks that crates.io's checksum of each upload is the attached .crate's sha256.

The block: `{"crates_io": true}` to upload; `{"crates_io": false}` attaches the .crate
files only. `"binaries": ["x86_64-unknown-linux-musl", ...]` also builds each published
crate's binaries for each target from the tag, and attaches `BIN-VERSION-TARGET.tar.gz` with
its `.sha256` and a build provenance attestation, so CI can download a pinned tool rather
than compile it. No block, no crates.yml: a crate's first version is published by hand (trusted
publishing cannot create a crate), and its publisher is set on crates.io before the block
turns on.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from .ci import CRATES_HEADER as HEADER

PATH = ".github/workflows/crates.yml"
KEYS = {"crates_io", "binaries"}
CHECKOUT = "actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1"
ATTEST = "actions/attest-build-provenance@4d101475d8b20a2381f78447822ac1eab6504dd8 # v4.2.2"
CRATES_IO_AUTH = "rust-lang/crates-io-auth-action@3268eb413133e2960fa4ae0e963ca76380c54cd9 # v1.0.6"
ENVIRONMENT = "crates-io"
NAME = "crates"
# A Rust target triple: arch-vendor-os, with an optional environment.
TARGET = re.compile(r"[a-z0-9_]+-[a-z0-9_]+-[a-z0-9_]+(?:-[a-z0-9_]+)?")


def block(config: dict[str, Any]) -> dict[str, Any] | None:
    """The crates block sync goes by: None for none (crates.yml is then the repository's own)."""
    given = config.get("crates")
    return None if given in (None, False) else given


def problems(given: Any, config: dict[str, Any], root: Path) -> list[str]:
    """What is wrong with a crates block, or with the releases it needs."""
    if not isinstance(given, dict):
        return ["the crates block is an object, such as {\"crates_io\": true}, or false"]
    out = [f"the crates block has no {k}" for k in sorted(set(given) - KEYS)]
    if "crates_io" in given and not isinstance(given["crates_io"], bool):
        out.append("the crates block's crates_io is true or false")
    targets = given.get("binaries", [])
    if not (isinstance(targets, list) and all(isinstance(t, str) and TARGET.fullmatch(t) for t in targets)):
        out.append("the crates block's binaries is a list of Rust target triples, such as [\"x86_64-unknown-linux-musl\"]")
    if config.get("kind") != "rust":
        out.append("crates.yml publishes Rust crates, and pubrules.json's kind is not rust")
    protect = config.get("protect")
    if isinstance(protect, dict) and protect.get("tags") is False:
        out.append("crates.yml packages whatever a release's tag names, so only the release app may make one: "
                   "turn tag protection on (the protect block's tags: true, the default)")
    from .ci import settings
    ci = settings(config, root) if config.get("ci") is not None else None
    if not (ci or {}).get("release"):
        out.append("crates.yml packages the crates of a release, and the ci block makes none")
    return out


# The crates to publish, dependencies first, as `name version` lines: those of the
# workspace that `published` names, or that do not set publish = false.
ORDER = r"""import json, os, subprocess, sys
meta = json.loads(subprocess.run(["cargo", "metadata", "--no-deps", "--locked", "--format-version", "1"],
                                 check=True, capture_output=True, text=True).stdout)
named = json.loads(os.environ["PUBLISHED"])
chosen = {p["name"]: p for p in meta["packages"]
          if (p["name"] in named if named is not None else p.get("publish") != [])}
if named is not None and set(named) - set(chosen):
    sys.exit(f"pubrules.json's published names no package of the workspace: {sorted(set(named) - set(chosen))}")
done = []
def visit(name, seen=()):
    if name in done:
        return
    if name in seen:
        sys.exit(f"the published crates depend on each other in a cycle through {name}")
    for d in chosen[name]["dependencies"]:
        if d["name"] in chosen and d.get("kind") != "dev":
            visit(d["name"], (*seen, name))
    done.append(name)
for name in sorted(chosen):
    visit(name)
for name in done:
    print(name, chosen[name]["version"])
"""

# The binaries of the crates to publish, as `crate binary version` lines: each bin target
# of each crate crates.txt lists, with that crate's version.
BINS = r"""import json, subprocess
meta = json.loads(subprocess.run(["cargo", "metadata", "--no-deps", "--locked", "--format-version", "1"],
                                 check=True, capture_output=True, text=True).stdout)
listed = {line.split()[0] for line in open(0) if line.strip()}
for p in meta["packages"]:
    if p["name"] in listed:
        for t in p["targets"]:
            if "bin" in t["kind"]:
                print(p["name"], t["name"], p["version"])
"""

# Whether crates.io holds NAME VERSION, and its record (with the checksum of the .crate it
# holds): crates.io's API, which needs no token but asks for a User-Agent naming the caller.
HELD = r"""entry() {
            curl -sSf -A "pubrules crates.yml (https://github.com/$GITHUB_REPOSITORY)" \
              "https://crates.io/api/v1/crates/$1/$2" 2>/dev/null | jq -ce '.version'
          }
          held() { entry "$1" "$2" > /dev/null; }"""


def _indent(text: str, spaces: int) -> str:
    return "".join(f"{' ' * spaces}{line}\n" if line else "\n" for line in text.splitlines())


def render(given: dict[str, Any], published: list[str] | None) -> str:
    upload = bool(given.get("crates_io"))
    names = json.dumps(json.dumps(published))
    about = ["Packages each published crate of a release from the release's tag and attaches",
             "the .crate files to the release" + (";" if upload else "."),
             *(["then uploads each version crates.io lacks, dependencies first, by trusted",
                "publishing, and checks crates.io's checksum is the attached file's."] if upload else []),
             "It starts when a release is published (pubrel's release workflow makes it as the",
             "release app; a release the workflow's own token makes starts nothing), or by hand",
             "for a version released already" + (", to attach what the release lacks or offer" if upload else "."),
             *(["crates.io what it does not hold yet."] if upload else []),
             "Nothing a pull request does, a fork's included, reaches a job that can write."]
    out = [HEADER, "#\n" + "".join(f"# {line}\n" for line in about) + f"""name: {NAME}

on:
  release:
    types: [published]
  workflow_dispatch:
    inputs:
      version: {{ description: "The version released already, X.Y.Z", required: true, type: string }}

permissions:
  contents: read

jobs:
  package:
    runs-on: ubuntu-latest
    permissions:
      contents: write
    outputs:
      tag: ${{{{ steps.tag.outputs.tag }}}}
      toolchain: ${{{{ steps.toolchain.outputs.version }}}}
      upload: ${{{{ steps.attach.outputs.upload }}}}
    steps:
      - name: The release's tag
        id: tag
        env:
          TAG: ${{{{ github.event.release.tag_name || format('v{{0}}', inputs.version) }}}}
        shell: bash
        run: |
          [[ "$TAG" =~ ^v[0-9]+\\.[0-9]+\\.[0-9]+$ ]] || {{ echo "$TAG is no release's tag, vX.Y.Z"; exit 1; }}
          echo "tag=$TAG" >> "$GITHUB_OUTPUT"
      # Only what was merged is packaged: the tag's commit is on the default branch.
      - name: The tag's commit is on the default branch
        shell: bash
        env:
          GH_TOKEN: ${{{{ github.token }}}}
          TAG: ${{{{ steps.tag.outputs.tag }}}}
        run: |
          branch=$(gh api "repos/$GITHUB_REPOSITORY" --jq .default_branch)
          status=$(gh api "repos/$GITHUB_REPOSITORY/compare/$branch...$TAG" --jq .status)
          case "$status" in
            identical|behind) ;;
            *) echo "$TAG's commit is not on $branch (it is $status of it): nothing is packaged from it"; exit 1 ;;
          esac
""" + ("""          # A private repository's crates are never offered to crates.io.
          visibility=$(gh api "repos/$GITHUB_REPOSITORY" --jq .visibility)
          [ "$visibility" = public ] || { echo "this repository is $visibility: its crates go to no public registry"; exit 1; }
""" if upload else "") + f"""      - uses: {CHECKOUT}
        with:
          persist-credentials: false
          ref: refs/tags/${{{{ steps.tag.outputs.tag }}}}
      # The publish job installs this same version, so cargo packages the same bytes there.
      - name: The stable toolchain
        id: toolchain
        shell: bash
        run: |
          rustup update stable --no-self-update && rustup default stable
          echo "version=$(rustc --version | cut -d' ' -f2)" >> "$GITHUB_OUTPUT"
      - name: The crates to publish, dependencies first
        shell: bash
        env:
          PUBLISHED: {names}
        run: |
          python3 - > "$RUNNER_TEMP/crates.txt" <<'PY'
{_indent(ORDER, 10).rstrip()}
          PY
          cat "$RUNNER_TEMP/crates.txt"
      # Each crate's build is verified here, where no registry token exists.
      - name: Package each crate, and attach those the release lacks
        id: attach
        shell: bash
        env:
          GH_TOKEN: ${{{{ github.token }}}}
          TAG: ${{{{ steps.tag.outputs.tag }}}}
        run: |
          {HELD}
          # Every crate packaged at once: a crate depending on another of them that
          # crates.io lacks yet is verified against the packaged one (cargo's overlay).
          args=()
          while read -r name version; do args+=(-p "$name"); done < "$RUNNER_TEMP/crates.txt"
          cargo package --locked "${{args[@]}}"
          attached="$(gh release view "$TAG" --json assets --jq '.assets[].name')"
          upload=false
          while read -r name version; do
            file="$name-$version.crate"
            grep -qxF "$file" <<<"$attached" || gh release upload "$TAG" "target/package/$file"
            held "$name" "$version" || upload=true
          done < "$RUNNER_TEMP/crates.txt"
          echo "upload=$upload" >> "$GITHUB_OUTPUT"
"""]
    targets = given.get("binaries") or []
    if targets:
        out.append(f"""
  # Each published crate's binaries, built from the tag for each target, attached with their
  # sha256 and a build provenance attestation: CI downloads a pinned binary rather than
  # compiling it. Archives the release holds already are kept, so a rerun is a no-op.
  binaries:
    needs: package
    runs-on: ubuntu-latest
    permissions:
      contents: write
      id-token: write
      attestations: write
    strategy:
      fail-fast: false
      matrix:
        target: {json.dumps(targets)}
    steps:
      - uses: {CHECKOUT}
        with:
          persist-credentials: false
          ref: refs/tags/${{{{ needs.package.outputs.tag }}}}
      - name: The toolchain the package job used, for the target
        shell: bash
        env:
          TOOLCHAIN: ${{{{ needs.package.outputs.toolchain }}}}
          TARGET: ${{{{ matrix.target }}}}
        run: |
          rustup toolchain install "$TOOLCHAIN" --profile minimal --no-self-update --target "$TARGET"
          rustup default "$TOOLCHAIN"
          case "$TARGET" in *-linux-musl) sudo apt-get update -qq && sudo apt-get install -y -qq musl-tools ;; esac
      - name: The binaries of the crates to publish
        shell: bash
        run: |
          python3 - > "$RUNNER_TEMP/crates.txt" <<'PY'
{_indent(ORDER, 10).rstrip()}
          PY
          cat > "$RUNNER_TEMP/bins.py" <<'PY'
{_indent(BINS, 10).rstrip()}
          PY
          python3 "$RUNNER_TEMP/bins.py" < "$RUNNER_TEMP/crates.txt" > "$RUNNER_TEMP/bins.txt"
          cat "$RUNNER_TEMP/bins.txt"
          [ -s "$RUNNER_TEMP/bins.txt" ] || {{ echo "the published crates have no binary to build"; exit 1; }}
        env:
          PUBLISHED: {names}
      - name: Build and pack each binary
        id: pack
        shell: bash
        env:
          TAG: ${{{{ needs.package.outputs.tag }}}}
          TARGET: ${{{{ matrix.target }}}}
        run: |
          crates=()
          while read -r crate bin version; do crates+=(-p "$crate"); done < "$RUNNER_TEMP/bins.txt"
          cargo build --locked --release --target "$TARGET" "${{crates[@]}}"
          mkdir -p "$RUNNER_TEMP/out"
          while read -r crate bin version; do
            built="target/$TARGET/release/$bin"
            # The binary says the version it is named by, and a musl build links nothing at run time.
            "$built" --version | grep -qwF "$version" || {{ echo "$bin --version does not say $version"; exit 1; }}
            case "$TARGET" in *-linux-musl)
              file "$built" | grep -qE 'statically linked|static-pie linked' || {{ echo "$bin is not static: $(file "$built")"; exit 1; }} ;;
            esac
            archive="$bin-$version-$TARGET.tar.gz"
            tar -czf "$RUNNER_TEMP/out/$archive" -C "target/$TARGET/release" "$bin"
            (cd "$RUNNER_TEMP/out" && sha256sum "$archive" > "$archive.sha256")
          done < "$RUNNER_TEMP/bins.txt"
          ls -l "$RUNNER_TEMP/out"
      - uses: {ATTEST}
        with:
          subject-path: ${{{{ runner.temp }}}}/out/*.tar.gz
      - name: Attach what the release lacks
        shell: bash
        env:
          GH_TOKEN: ${{{{ github.token }}}}
          TAG: ${{{{ needs.package.outputs.tag }}}}
        run: |
          attached="$(gh release view "$TAG" --json assets --jq '.assets[].name')"
          for file in "$RUNNER_TEMP"/out/*; do
            grep -qxF "$(basename "$file")" <<<"$attached" || gh release upload "$TAG" "$file"
          done
""")
    if upload:
        out.append(f"""
  # The crates.io token lives only in this job, for cargo publish --no-verify alone: no
  # build script runs beside it. Then crates.io's checksum of each upload must be the
  # sha256 GitHub records for the release's .crate. Versions crates.io holds are skipped,
  # so a rerun is a no-op.
  crates-io:
    needs: package
    if: needs.package.outputs.upload == 'true'
    runs-on: ubuntu-latest
    environment: {ENVIRONMENT}
    permissions:
      contents: read
      id-token: write
    steps:
      - uses: {CHECKOUT}
        with:
          persist-credentials: false
          ref: refs/tags/${{{{ needs.package.outputs.tag }}}}
      - name: The toolchain the package job used
        shell: bash
        env:
          TOOLCHAIN: ${{{{ needs.package.outputs.toolchain }}}}
        run: rustup toolchain install "$TOOLCHAIN" --profile minimal --no-self-update && rustup default "$TOOLCHAIN"
      - name: The crates to publish, dependencies first
        shell: bash
        env:
          PUBLISHED: {names}
        run: |
          python3 - > "$RUNNER_TEMP/crates.txt" <<'PY'
{_indent(ORDER, 10).rstrip()}
          PY
      - uses: {CRATES_IO_AUTH}
        id: auth
      - name: Publish each version crates.io lacks, and check its checksum
        shell: bash
        env:
          CARGO_REGISTRY_TOKEN: ${{{{ steps.auth.outputs.token }}}}
          GH_TOKEN: ${{{{ github.token }}}}
          TAG: ${{{{ needs.package.outputs.tag }}}}
        run: |
          {HELD}
          while read -r name version; do
            if held "$name" "$version"; then echo "$name $version is on crates.io already"; continue; fi
            cargo publish --locked --no-verify -p "$name"
            digest=$(gh api "repos/$GITHUB_REPOSITORY/releases/tags/$TAG" \\
              --jq ".assets[] | select(.name == \\"$name-$version.crate\\") | .digest // empty")
            # The next crate may depend on this one: wait until crates.io holds it.
            for _ in 1 2 3 4 5 6 7 8 9 10; do held "$name" "$version" && break; sleep 15; done
            sum=$(entry "$name" "$version" | jq -r .checksum)
            [ "sha256:$sum" = "$digest" ] || {{ echo "crates.io's $name $version is $sum, the release's .crate $digest"; exit 1; }}
          done < "$RUNNER_TEMP/crates.txt"
""")
    return "".join(out)
