"""The wheel workflow, .github/workflows/wheel.yml, which `pubrules sync` writes from
pubrules.json's wheel block for a Python package whose releases carry its wheel.

It builds the wheel of each release from the release's tag, attaches it to the release
and, with `"pypi": true`, uploads that same file to PyPI by trusted publishing (PyPI's
publisher names the repository, wheel.yml and the pypi environment). It starts when a
release is published, or by hand for a version released already: nothing a pull request
does, a fork's included, reaches its job that can write. A release made with the
workflow's own token starts no workflow, so pubrel's release workflow must make it as the
release app, which ci.yml gives it from pubrel 0.6.1.

The block: `{"pypi": true}` to upload to PyPI too; `"release_commit": "src/PKG/release-commit"`
to write the tag's commit into that file of the wheel. `"wheel": false` leaves wheel.yml the
repository's own. With no block, a Python package that pubrel releases gets one that attaches
the wheel; where it has a wheel.yml of its own, sync writes the block that does what that one
did, and the managed wheel.yml in its place.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from .ci import WHEEL_HEADER as HEADER

PATH = ".github/workflows/wheel.yml"
KEYS = {"pypi", "release_commit"}
# Where a release's commit may be written: a file of the package, under src/.
RELEASE_COMMIT = re.compile(r"src/(?:[A-Za-z0-9_.-]+/)+[A-Za-z0-9_.-]+")
CHECKOUT = "actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1"
SETUP_PYTHON = "actions/setup-python@6d4fd22b20465ccc0f7354476588e8df7c9ca0e0 # v7.1.0"
PYPI_PUBLISH = "pypa/gh-action-pypi-publish@7245906fb61fa33a13554f9d5fb856fe61758086 # v1.14.3"
# The first pubrel whose release workflow can make the release as the release app.
APP_FROM = (0, 6, 1)


def own(text: str | None) -> dict[str, Any]:
    """The block a wheel.yml of the repository's own asks for: what it did."""
    found = re.search(r"> *(src/[A-Za-z0-9_./-]+/release-commit)\b", text or "")
    return {"pypi": "pypa/gh-action-pypi-publish" in (text or ""),
            **({"release_commit": found.group(1)} if found else {})}


def block(config: dict[str, Any], root: Path, python: bool) -> tuple[dict[str, Any] | None, bool]:
    """The wheel block sync goes by, and whether pubrules.json lacks it (sync writes
    it there): None for none."""
    given = config.get("wheel")
    if given is False:
        return None, False
    if given is not None:
        return given, False
    from .ci import settings  # noqa: PLC0415
    ci = (settings(config, root) if config.get("ci") is not None else None) or {}
    if not (python and ci.get("release")):
        return None, False  # a wheel.yml of its own, if any, stays its own
    path = root / PATH
    text = path.read_text(encoding="utf-8") if path.is_file() else None
    if text is None:
        return {"pypi": False}, False
    if text.startswith(HEADER):
        return None, False  # the block was taken away: wheel.yml is left as it is
    return own(text), True


def problems(given: Any, config: dict[str, Any], root: Path) -> list[str]:
    """What is wrong with a wheel block, or with releasing as the app it needs."""
    if not isinstance(given, dict):
        return ["the wheel block is an object, such as {\"pypi\": true}, or false"]
    out = [f"the wheel block has no {k}" for k in sorted(set(given) - KEYS)]
    if "pypi" in given and not isinstance(given["pypi"], bool):
        out.append("the wheel block's pypi is true or false")
    commit = given.get("release_commit")
    if commit is not None and not (isinstance(commit, str) and RELEASE_COMMIT.fullmatch(commit)
                                   and ".." not in commit.split("/")):
        out.append("the wheel block's release_commit is a file of the package, under src/")
    protect = config.get("protect")
    if isinstance(protect, dict) and protect.get("tags") is False:
        out.append("wheel.yml builds the wheel of whatever a release's tag names, so only the release app may "
                   "make one: turn tag protection on (the protect block's tags: true, the default)")
    from .ci import settings  # noqa: PLC0415
    ci = settings(config, root) if config.get("ci") is not None else None
    release = (ci or {}).get("release")
    if ci is not None and not release:
        out.append("wheel.yml builds the wheel of a release, and the ci block makes none (release is false)")
    if isinstance(release, dict) and not release.get("local"):
        pubrel = str(release.get("pubrel", ""))
        parts = [int(p) for p in pubrel.split("-", 1)[0].split(".")[:3] if p.isdigit()]
        if len(parts) < 3 or tuple(parts) < APP_FROM:
            out.append(f"wheel.yml starts when a release is published, which a release the workflow's own token "
                       f"makes never does: the ci block's release needs pubrel {'.'.join(map(str, APP_FROM))} or "
                       f"later, which makes it as the release app")
    return out


def with_block(text: str, given: dict[str, Any]) -> str:
    """pubrules.json's text with the wheel block added at its end, the rest as it was."""
    at = text.rstrip().rfind("}")
    head = text[:at].rstrip()
    return f"{head},\n  \"wheel\": {json.dumps(given)}\n}}\n"


def render(given: dict[str, Any], built: list[str] | None = None, runs_on: str | None = None) -> str:
    """wheel.yml, for the block; `built` names the files the build makes (pubrules derived),
    made in the locked environment before the wheel; each is then held to what the release records.
    The wheel job runs on `runs_on`, the ci block's default (ci.default_switch), or on
    GitHub's runner; the pypi job always on GitHub's, which PyPI's trusted publishing needs."""
    pypi, commit = bool(given.get("pypi")), given.get("release_commit")
    stamp = verify = ""
    if built:
        stamp = ("          # The files builds make (pubrules derived), in the locked environment, so the\n"
                 "          # wheel carries what the tag's code and pins give.\n"
                 "          python -m venv .venv\n"
                 "          tests/install-lock .venv/bin/pip\n"
                 "          [ -x .venv/bin/pubrules ] || .venv/bin/pip install --quiet --no-deps -e .  # pubrules' own lock has no pubrules\n"
                 "          .venv/bin/pubrules derived --write --built\n")
        verify = ("          # What ships is what was signed: each built file's copy in the wheel has the SHA-256\n"
                  "          # the release records (CHANGELOG.md, which pubrel holds to the signed claim).\n"
                  "          if jq -e '[.security, (.packages // [] | .[].security)] | any(.[].facts[]?; .name == \"built files\")' \\\n"
                  "              release.json >/dev/null; then\n"
                  "            .venv/bin/pubrules derived --wheel \"dist/$wheel\"\n"
                  "          elif [ \"$GITHUB_EVENT_NAME\" = workflow_dispatch ]; then\n"
                  "            echo \"::notice::$TAG was released before releases recorded their built files: nothing to compare\"\n"
                  "          else\n"
                  "            echo \"$TAG's release.json does not record its built files: run pubrules sync\"; exit 1\n"
                  "          fi\n")
    if commit:
        inside = commit.removeprefix("src/")
        stamp += (f"          # The tag's commit, in the wheel ({commit}).\n"
                  f"          git rev-parse HEAD > {commit}\n")
        verify += f"          unzip -p \"dist/$wheel\" {inside} | grep -qx \"$(git rev-parse HEAD)\"\n"
    about = ["Builds the wheel of each release from the release's tag and attaches it to the",
             "release as NAME-X.Y.Z-py3-none-any.whl, the name consumers pin by URL and hash"
             + (";" if pypi else "."),
             *(["then uploads that same file to PyPI."] if pypi else []),
             "It starts when a release is published (pubrel's release workflow makes it as the",
             "release app; a release the workflow's own token makes starts nothing), or by hand",
             "for a version released already, to build a wheel the release lacks"
             + (" or offer PyPI" if pypi else "."),
             *(["the release's wheel again."] if pypi else []),
             "Nothing a pull request does, a fork's included, reaches the job that can write."]
    out = [HEADER, "#\n" + "".join(f"# {line}\n" for line in about) + f"""name: wheel

on:
  release:
    types: [published]
  workflow_dispatch:
    inputs:
      version: {{ description: "The version released already, X.Y.Z", required: true, type: string }}

permissions:
  contents: read

jobs:
  wheel:
    runs-on: {runs_on or "ubuntu-latest"}
    permissions:
      contents: write
    outputs:
      upload: ${{{{ steps.attach.outputs.upload }}}}
      version: ${{{{ steps.attach.outputs.version }}}}
      wheel: ${{{{ steps.attach.outputs.wheel }}}}
    steps:
      - name: The release's tag
        id: tag
        env:
          TAG: ${{{{ github.event.release.tag_name || format('v{{0}}', inputs.version) }}}}
        shell: bash
        run: |
          [[ "$TAG" =~ ^v[0-9]+\\.[0-9]+\\.[0-9]+$ ]] || {{ echo "$TAG is no release's tag, vX.Y.Z"; exit 1; }}
          echo "tag=$TAG" >> "$GITHUB_OUTPUT"
      # Only what was merged is built: the tag's commit is on the default branch.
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
            *) echo "$TAG's commit is not on $branch (it is $status of it): no wheel is built from it"; exit 1 ;;
          esac
      - uses: {CHECKOUT}
        with:
          persist-credentials: false
          ref: refs/tags/${{{{ steps.tag.outputs.tag }}}}
      - uses: {SETUP_PYTHON}
        with: {{ python-version: '3.14' }}
      - name: Attach the wheel to the release, if it has none
        id: attach
        env:
          GH_TOKEN: ${{{{ github.token }}}}
          TAG: ${{{{ steps.tag.outputs.tag }}}}
        run: |
          version="${{TAG#v}}"
          held=$(python -c 'import tomllib; print(tomllib.load(open("pyproject.toml", "rb"))["project"]["version"])')
          [ "$held" = "$version" ] || {{ echo "$TAG's pyproject.toml holds $held"; exit 1; }}
          # Named by the distribution the tag's pyproject.toml names.
          wheel="$(python -c 'import re, tomllib
          print(re.sub(r"[-_.]+", "_", tomllib.load(open("pyproject.toml", "rb"))["project"]["name"]).lower())')-$version-py3-none-any.whl"
          {{ echo "version=$version"; echo "wheel=$wheel"; }} >> "$GITHUB_OUTPUT"
          if grep -qxF "$wheel" <<<"$(gh release view "$TAG" --json assets --jq '.assets[].name')"; then
            echo "$wheel already attached"
""" + ("""            # By hand, PyPI is offered the release's wheel again.
            [ "$GITHUB_EVENT_NAME" = workflow_dispatch ] && echo "upload=true" >> "$GITHUB_OUTPUT"
""" if pypi else "") + """            exit 0
          fi
""" + stamp + """          python -m pip wheel --quiet --no-deps . -w dist
""" + verify + """          gh release upload "$TAG" "dist/$wheel"
          echo "upload=true" >> "$GITHUB_OUTPUT"
"""]
    if pypi:
        out.append(f"""
  # PyPI's file is the release's, byte for byte: taken from the release and checked
  # against the sha256 GitHub records for it. skip-existing makes a rerun a no-op.
  pypi:
    needs: wheel
    if: needs.wheel.outputs.upload == 'true'
    runs-on: ubuntu-latest
    environment: pypi
    permissions:
      contents: read
      id-token: write
    steps:
      - name: Take the release's wheel, as GitHub recorded it
        env:
          GH_TOKEN: ${{{{ github.token }}}}
          VERSION: ${{{{ needs.wheel.outputs.version }}}}
          WHEEL: ${{{{ needs.wheel.outputs.wheel }}}}
        run: |
          gh release download "v$VERSION" --repo "$GITHUB_REPOSITORY" --pattern "$WHEEL" --dir dist
          digest=$(gh api "repos/$GITHUB_REPOSITORY/releases/tags/v$VERSION" \\
            --jq ".assets[] | select(.name == \\"$WHEEL\\") | .digest // empty")
          case "$digest" in
            sha256:*) ;;
            *) echo "GitHub records no sha256 for $WHEEL"; exit 1 ;;
          esac
          echo "${{digest#sha256:}}  dist/$WHEEL" | sha256sum --check --strict
      - uses: {PYPI_PUBLISH}
        with:
          skip-existing: true
""")
    return "".join(out)
