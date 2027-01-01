"""`pubrules tools install NAME@VERSION ...`: the release and CI tools, downloaded prebuilt
where pubrules pins them, else built with cargo install (operating-plane/label-release/prebuilt-tools.md).

tools.json pins, per tool, version and target, an archive's URL, its sha256 and the
binary's path in it; and, where the build is attested, the repository whose build
provenance `gh attestation verify` requires. A pinned download is checked in that order:
the attestation (when the pin names one), then the sha256 pubrules reviewed, never the
`.sha256` published beside the archive, which whoever controls the release could change
with it. Only then is the binary put in place, and it must say its version.

A tool that already answers `--version` with the version asked is left as it is, so a
restored cache costs nothing. A version or target with no pin is built as before:
`cargo install --locked CRATE --version =VERSION`.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import platform
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
from importlib.resources import files
from pathlib import Path
from typing import Any

from .again import again

DEFAULT_TARGET = "x86_64-unknown-linux-musl"
NAME = re.compile(r"[a-z0-9][a-z0-9_-]*")  # a crate's or a binary's name
VERSION = re.compile(r"\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?")
REPOSITORY = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+")
MEMBER = re.compile(r"(?:[A-Za-z0-9_.+-]+/)*[A-Za-z0-9_.+-]+")  # a path in an archive, no .. or /


def table(path: str | None = None) -> dict[str, Any]:
    """tools.json: pubrules' own, or the file given (for tests)."""
    text = Path(path).read_text(encoding="utf-8") if path else files("pubrules").joinpath("tools.json").read_text(
        encoding="utf-8")
    return json.loads(text)["tools"]


def target() -> str:
    """The target this machine runs: only x86_64 Linux has pins today."""
    return DEFAULT_TARGET if (sys.platform, platform.machine()) == ("linux", "x86_64") else ""


def says(binary: Path, name: str, version: str) -> bool:
    """Whether `binary --version`'s first line is exactly `NAME VERSION`, as the release
    workflows' `grep -qx` asked before: `pubrel 0.11.0-dev` never passes as 0.11.0."""
    try:
        out = subprocess.run([str(binary), "--version"], capture_output=True, text=True, timeout=60, check=False)
    except OSError:
        return False
    first = (out.stdout or "").splitlines()[:1]
    return out.returncode == 0 and bool(first) and first[0].strip() == f"{name} {version}"


def problems(tools: dict[str, Any], schemes: tuple[str, ...] = ("https://",)) -> list[str]:
    """What is wrong with a tools table: pubrules' own downloads only over https (a test's table may use file://)."""
    out = []
    for name, tool in sorted(tools.items()):
        for key in ("crate", "bin", "versions"):
            if key not in tool:
                out.append(f"{name} has no {key}")
        for key in ("crate", "bin"):
            if key in tool and not NAME.fullmatch(str(tool[key])):
                out.append(f"{name}: its {key} is no crate or binary name")
        for version, targets in sorted((tool.get("versions") or {}).items()):
            if not VERSION.fullmatch(version):
                out.append(f"{name} {version}: no version")
            for tgt, pin in sorted(targets.items()):
                where = f"{name} {version} {tgt}"
                if "attested_by" in pin and not REPOSITORY.fullmatch(str(pin["attested_by"])):
                    out.append(f"{where}: its attested_by is no OWNER/REPO")
                if pin.get("path") and (not MEMBER.fullmatch(str(pin["path"])) or ".." in str(pin["path"]).split("/")):
                    out.append(f"{where}: its path is no relative path inside the archive")
                if not str(pin.get("url", "")).startswith(schemes):
                    out.append(f"{where}: its url is no https:// URL")
                sha = str(pin.get("sha256", ""))
                if len(sha) != 64 or any(c not in "0123456789abcdef" for c in sha):
                    out.append(f"{where}: its sha256 is not 64 lowercase hex digits")
                if not pin.get("path"):
                    out.append(f"{where}: it names no path for the binary in the archive")
    return out


def fetch(url: str, into: Path) -> None:
    """Download `url` to `into`."""
    def read() -> None:
        with urllib.request.urlopen(url, timeout=300) as answer:
            into.write_bytes(answer.read())  # whole: read in parts, a file that breaks off is no error

    again(read)


def downloaded(name: str, version: str, pin: dict[str, Any], dest: Path) -> None:
    """Download, verify and put in place one pinned binary, or SystemExit saying why not."""
    with tempfile.TemporaryDirectory() as tmp:
        archive = Path(tmp) / pin["url"].rsplit("/", 1)[-1]
        fetch(pin["url"], archive)
        if repository := pin.get("attested_by"):
            check = subprocess.run(["gh", "attestation", "verify", str(archive), "--repo", repository],
                                   capture_output=True, text=True, check=False)
            if check.returncode != 0:
                raise SystemExit(f"pubrules tools: {name} {version}: {archive.name} has no build provenance from "
                                 f"{repository} that gh accepts, so it is not installed: "
                                 f"{(check.stderr or check.stdout).strip()}")
        digest = hashlib.sha256(archive.read_bytes()).hexdigest()
        if digest != pin["sha256"]:
            raise SystemExit(f"pubrules tools: {name} {version}: {archive.name} is sha256 {digest}, not the "
                             f"{pin['sha256']} pubrules pins, so it is not installed")
        with tarfile.open(archive) as tar:
            member = tar.getmember(pin["path"])
            if not member.isfile():
                raise SystemExit(f"pubrules tools: {name} {version}: {pin['path']} in {archive.name} is no file")
            source = tar.extractfile(member)
            assert source is not None
            staged = Path(tmp) / "staged"
            with staged.open("wb") as out:
                shutil.copyfileobj(source, out)
        staged.chmod(0o755)
        dest.mkdir(parents=True, exist_ok=True)
        if not says(staged, pin["bin"], version):
            raise SystemExit(f"pubrules tools: {name} {version}: the binary in {archive.name} does not say "
                             f"{version}, so it is not installed")
        shutil.move(str(staged), dest / pin["bin"])


def install(specs: list[str], tools: dict[str, Any], dest: Path, tgt: str) -> int:
    """Install each NAME@VERSION into `dest`."""
    for spec in specs:
        name, _, version = spec.partition("@")
        tool = tools.get(name)
        if tool is None or not VERSION.fullmatch(version):
            raise SystemExit(f"pubrules tools: {spec} is no NAME@VERSION of a tool tools.json lists "
                             f"({', '.join(sorted(tools))})")
        binary = dest / tool["bin"]
        if says(binary, tool["bin"], version):
            print(f"{name} {version}: installed already")
            continue
        pin = (tool.get("versions") or {}).get(version, {}).get(tgt)
        if pin:
            downloaded(name, version, {**pin, "bin": tool["bin"]}, dest)
            print(f"{name} {version}: downloaded, {'attested, ' if pin.get('attested_by') else ''}sha256 as pinned")
            continue
        print(f"{name} {version}: no prebuilt pin for {tgt or 'this machine'}, so cargo install builds it")
        root = dest.parent if dest.name == "bin" else dest
        subprocess.run(["cargo", "install", "--locked", tool["crate"], "--version", f"={version}",
                        "--root", str(root)], check=True)
    return 0


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="pubrules tools", description=__doc__.split("\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)
    p = commands.add_parser("install", help="install NAME@VERSION ..., downloaded where pinned, else cargo install")
    p.add_argument("specs", nargs="+", metavar="NAME@VERSION")
    p.add_argument("--dir", default=str(Path.home() / ".cargo" / "bin"), help="where the binaries go (~/.cargo/bin)")
    p.add_argument("--target", default=None, help=f"the target whose pins apply ({DEFAULT_TARGET} on x86_64 Linux)")
    p.add_argument("--tools", help=argparse.SUPPRESS)
    p = commands.add_parser("check", help="check tools.json")
    p.add_argument("--tools", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    tools = table(args.tools)
    if bad := problems(tools, ("https://", "file://") if args.tools else ("https://",)):
        print("pubrules tools: tools.json: " + "; ".join(bad), file=sys.stderr)
        return 1
    if args.command == "check":
        print(f"tools.json: {sum(len(v) for t in tools.values() for v in t['versions'].values())} pin(s), all well formed")
        return 0
    return install(args.specs, tools, Path(args.dir), args.target if args.target is not None else target())
