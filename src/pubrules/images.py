"""The tools a Dockerfile pins and the images a repository does not build, moved forward.

`pubrules images` moves two kinds of pin, each by the hash of what it names:

- a tool a Dockerfile downloads, pinned by a pair of arguments, `NAME=1.2.3
  NAME_SHA256=<hash>`, whose address in the same file has `${NAME}` in it. Its newer
  versions come from the GitHub releases the address is of, or from the channel its
  publisher keeps (CHANNELS);
- an image in a `FROM`, a `COPY --from=` or a manifest's `image:`, pinned at a full
  version, `quay.io/o/app:v1.2.3`, with or without its digest. It comes out with one.
  Its newer versions are those of the GitHub repository of the same name for ghcr.io
  and quay.io, and Docker Hub's own tags for an image there.

Each waits as any other third-party release does (age.py), by when GitHub or Docker Hub
says it was published, or by the date of the file a channel names. It stays within its major
version, and kubectl within its minor one, since it has to suit the cluster; a newer
major is for a person to take, and is said on stderr. Nothing moves back.

What is left alone: our own images, which the deploy pins; an image at a moving tag
(`python:3.14-slim`), which comes new with each build; one named by a variable, or by a
digest alone, which doesn't say what version it is; and images of any other registry.
"""

from __future__ import annotations

import functools
import hashlib
import json
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from email.utils import parsedate_to_datetime
from pathlib import Path

from . import age, releases
from .again import again
from .refs import OWNER

NUMBERS = r"v?[0-9]+(?:\.[0-9]+)+"
TOOL = re.compile(rf"\b(?P<name>[A-Z][A-Z0-9_]*)=(?P<version>{NUMBERS})(?P<gap>[ \t]+(?P=name)_SHA256=)"
                  r"(?P<sha256>[0-9a-f]{64})\b")
ADDRESS = re.compile(r"https://[^\s\"'\\]+")
RELEASED = re.compile(r"https://github\.com/(?P<repo>[\w-]+/[\w.-]+)/releases/download/(?P<tag>[^/]+)/(?P<file>[^/]+)")
# An image at a full version: three numbers, and what its tag has after them (`-slim`).
IMAGE = re.compile(r"(?P<lead>^[ \t]*(?:FROM[ \t]+(?:--platform=\S+[ \t]+)?|COPY[ \t]+--from=|(?:-[ \t]+)?image:[ \t]*['\"]?))"
                   r"(?P<image>[a-z0-9][\w./-]*):(?P<version>v?[0-9]+\.[0-9]+\.[0-9]+)(?P<rest>-[\w.-]+)?"
                   r"(?:@(?P<digest>sha256:[0-9a-f]{64}))?(?=[\s'\"]|$)", re.M)
# Where a tool that is no GitHub release says its newest version: by how its address starts, the
# page, and the version in it. {minor} is the one pinned.
CHANNELS = {
    "https://dl.k8s.io/release/": ("https://dl.k8s.io/release/stable-{minor}.txt", r"^(v[0-9.]+)\s*$"),
    "https://static.rust-lang.org/rustup/": ("https://static.rust-lang.org/rustup/release-stable.toml",
                                             r"^version\s*=\s*['\"]([0-9.]+)['\"]"),
    "https://dl.google.com/dl/cloudsdk/": ("https://dl.google.com/dl/cloudsdk/channels/rapid/components-2.json",
                                           r'"version":\s*"([0-9.]+)"'),
}
HUB = "https://hub.docker.com/v2/repositories"
INDEXES = ", ".join(("application/vnd.oci.image.index.v1+json", "application/vnd.docker.distribution.manifest.list.v2+json",
                     "application/vnd.oci.image.manifest.v1+json", "application/vnd.docker.distribution.manifest.v2+json"))
# Folders whose files run nothing of the repository's own.
ASIDE = (*releases.NOT_OWN, "tests", "test", "corpus")


def fetch(url: str, method: str = "GET", **headers: str) -> tuple[dict[str, str], bytes]:
    """An answer's headers, their names in lower case, and its body."""
    request = urllib.request.Request(url, method=method, headers={"User-Agent": "pubrules", **headers})  # noqa: S310

    def answer() -> tuple[dict[str, str], bytes]:
        with urllib.request.urlopen(request, timeout=120) as response:  # noqa: S310 - https alone: ADDRESS, or ours above
            return {k.lower(): v for k, v in response.headers.items()}, response.read()

    return again(answer)


def warn(text: str) -> None:
    print(f"pubrules: warning: {text}", file=sys.stderr)


def newest(name: str, found: list[str], version: str) -> str:
    """The newest of `found` in `version`'s major, or `version` itself; a newer major is said."""
    newer = [v for v in found if age.key(v) > age.key(version)]
    major = age.key(version)[0][:1]
    beyond = [v for v in newer if age.key(v)[0][:1] != major]
    if beyond:
        print(f"pubrules: {name} {max(beyond, key=age.key)} is a new major version, which a person takes: "
              f"it stays within {version}'s", file=sys.stderr)
    return max((v for v in newer if v not in beyond), key=age.key, default=version)


# --- Tools ---------------------------------------------------------------------------


def channel(url: str, name: str, version: str) -> tuple[str, str] | None:
    """The version the channel of the tool at `url` names, with its file's sha256, when it is newer and old enough."""
    page, pattern = next(found for start, found in CHANNELS.items() if url.startswith(start))
    _, text = fetch(page.format(minor=".".join(version.lstrip("v").split(".")[:2])))
    said = re.search(pattern, text.decode(), re.M)
    if not said:
        raise ValueError(f"{page} names no version")
    if age.key(said[1]) <= age.key(version):
        return None
    at = url.replace("${" + name + "}", said[1])
    headers, _ = fetch(at, "HEAD")
    published = parsedate_to_datetime(headers["last-modified"]) if "last-modified" in headers else None
    if not age.old_enough(published):
        age.remember("tool", name.lower(), said[1], published)
        return None
    return said[1], hashlib.sha256(fetch(at)[1]).hexdigest()


def released(url: str, name: str, version: str) -> tuple[str, str] | None:
    """The newest release of the tool at `url`, with its file's sha256, when it is newer."""
    m = RELEASED.fullmatch(url)
    if not m:
        raise ValueError(f"{url} is neither a GitHub release's nor a known channel's")
    variable = "${" + name + "}"
    tag = urllib.parse.unquote(m["tag"])
    if variable not in tag:
        raise ValueError(f"the release in {url} does not go by {variable}")
    shape = re.compile(f"({NUMBERS})".join(map(re.escape, tag.split(variable, 1))))
    latest = newest(name.lower(), [f[1] for t in releases.release_tags(m["repo"]) if (f := shape.fullmatch(t))], version)
    if latest == version:
        return None
    file = m["file"].replace(variable, latest)
    digest = (releases.release_assets(m["repo"], urllib.parse.quote(tag.replace(variable, latest), safe="")) or {}).get(file)
    return latest, digest or hashlib.sha256(fetch(url.replace(variable, latest))[1]).hexdigest()


def tools(text: str, rel: str, changes: list[str]) -> str:
    """`text`, a Dockerfile, with each tool it pins (TOOL) moved; the moves said in `changes`."""
    def move(m: re.Match[str]) -> str:
        name, version = m["name"], m["version"]
        urls = {u for u in ADDRESS.findall(text) if "${" + name + "}" in u}
        try:
            if len(urls) != 1:
                raise ValueError(f"{len(urls)} addresses in the file have ${{{name}}} in them")
            url = urls.pop()
            found = (channel if url.startswith(tuple(CHANNELS)) else released)(url, name, version)
        except (OSError, ValueError) as e:
            warn(f"{rel}: {name} stays at {version}: {e}")
            return m[0]
        if found is None:
            return m[0]
        changes.append(f"{rel}: {name.lower()} {version} -> {found[0]}")
        return f"{name}={found[0]}{m['gap']}{found[1]}"
    return TOOL.sub(move, text)


# --- Images --------------------------------------------------------------------------


def split(image: str) -> tuple[str, str]:
    """The registry and repository of an image's name."""
    first, _, rest = image.partition("/")
    if rest and ("." in first or ":" in first):
        registry, name = first, rest
    else:
        registry, name = "docker.io", image
    return registry, f"library/{name}" if registry == "docker.io" and "/" not in name else name


@functools.cache
def hub_tags(name: str, rest: str) -> dict[str, str]:
    """Each version of a Docker Hub image with `rest` after it that is old enough, with its digest.
    A tag is as young as its last push, since an official image is pushed again on a new base."""
    found = {}
    url: str | None = f"{HUB}/{name}/tags?page_size=100&ordering=last_updated" + (f"&name={rest}" if rest else "")
    for _ in range(5):  # the newest 500 tags: a version not among them has not moved for long
        page = json.loads(fetch(url)[1])
        for tag in page["results"]:
            m = re.fullmatch(r"(v?[0-9]+\.[0-9]+\.[0-9]+)" + re.escape(rest), tag["name"])
            if not m or not tag.get("digest"):
                continue
            pushed = age.moment(tag.get("tag_last_pushed"))
            if age.old_enough(pushed):
                found[m[1]] = tag["digest"]
            else:
                age.remember("image", name.removeprefix("library/"), tag["name"], pushed)
        url = page.get("next")
        if not url:
            break
        if not url.startswith(f"{HUB}/"):
            raise ValueError(f"Docker Hub's next page is elsewhere: {url}")
    return found


@functools.cache
def digest_of(registry: str, name: str, tag: str) -> str:
    """The digest a registry gives for a tag, of every platform together where the image has several."""
    token = json.loads(fetch(f"https://{registry}/{'token' if registry == 'ghcr.io' else 'v2/auth'}"
                             f"?service={registry}&scope=repository:{name}:pull")[1])["token"]
    headers, _ = fetch(f"https://{registry}/v2/{name}/manifests/{tag}", "HEAD", Authorization=f"Bearer {token}", Accept=INDEXES)
    digest = headers.get("docker-content-digest", "")
    if not re.fullmatch(r"sha256:[0-9a-f]{64}", digest):
        raise ValueError(f"{registry} gives no digest for {name}:{tag}")
    return digest


def moved(registry: str, name: str, m: re.Match[str]) -> tuple[str, str | None]:
    """The version and digest the image of `m` moves to, which may be those it has."""
    version, rest = m["version"], m["rest"] or ""
    if registry == "docker.io":
        tags = hub_tags(name, rest)
        latest = newest(m["image"], [v for v in tags if v.startswith("v") == version.startswith("v")], version)
        return latest, tags.get(latest, m["digest"])
    tags = [t for t in releases.release_tags(name) if re.fullmatch(r"v?[0-9]+\.[0-9]+\.[0-9]+", t)
            and t.startswith("v") == version.startswith("v")]
    latest = newest(m["image"], tags, version)
    # A release's image is pushed once: another digest under the same version is not taken.
    return latest, m["digest"] if latest == version and m["digest"] else digest_of(registry, name, latest + rest)


def images(text: str, rel: str, changes: list[str]) -> str:
    """`text` with each image it pins at a version (IMAGE) moved; the moves said in `changes`."""
    def move(m: re.Match[str]) -> str:
        registry, name = split(m["image"])
        if name.split("/")[0].lower() == OWNER.lower() or registry not in ("docker.io", "ghcr.io", "quay.io"):
            return m[0]
        try:
            version, digest = moved(registry, name, m)
        except (OSError, ValueError, KeyError, TypeError) as e:
            warn(f"{rel}: {m['image']} stays at {m['version']}: {e}")
            return m[0]
        if (version, digest) == (m["version"], m["digest"]):
            return m[0]
        line = f"{rel}: {m['image']} " + (f"{m['version']} -> {version}" if version != m["version"] else
                                          f"{version}, " + ("built again" if m["digest"] else "pinned by digest"))
        if line not in changes:
            changes.append(line)
        return f"{m['lead']}{m['image']}:{version}{m['rest'] or ''}" + (f"@{digest}" if digest else "")
    return IMAGE.sub(move, text)


def run(root: Path) -> list[str]:
    """Each tool and image the repository pins moved; one line for each file and pin moved."""
    changes: list[str] = []
    for path in sorted(root.rglob("*")):
        parts = path.relative_to(root).parts
        docker = path.name == "Dockerfile" or path.name.startswith("Dockerfile.") or path.suffix == ".Dockerfile"
        if not (docker or path.suffix in (".yaml", ".yml")) or any(p.startswith(".") or p in ASIDE for p in parts) \
                or path.is_symlink() or not path.is_file():
            continue
        text, rel = path.read_text(encoding="utf-8"), "/".join(parts)
        new = images(tools(text, rel, changes) if docker else text, rel, changes)
        if new != text:
            path.write_text(new, encoding="utf-8")
    return changes
