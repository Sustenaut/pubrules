"""`pubrules pages --start` in a README that is already there: the sections it lacks, and what
a person wrote that may now be said twice.

A missing section goes under the heading that is there for it, such as `## License`. Without
one it gets its own: installing before the first heading below the title, and the others at the
end. Nothing a person wrote is changed or taken out. What may repeat a section is listed, with
the text itself and not its line, so that the list is the same after other lines have moved.
"""

from __future__ import annotations

import re
from collections.abc import Callable

from .page_facts import Unsaid
from .readmes import SECTIONS, Package

ORDER = ("install", "versioning", "minimum", "security", "licence")
TITLES = {"install": "Installing", "versioning": "Versioning", "minimum": "Minimum version",
          "security": "Security", "licence": "Licence"}
# A heading a person may have given the same part.
THEIRS = {"install": r"install(?:ing|ation)?", "versioning": r"versioning", "security": r"security",
          "minimum": r"(?:minimum|supported) (?:supported )?(?:(?:python|rust|node(?:\.js)?) )?versions?", "licence": r"licen[cs]e"}
HEADING = re.compile(r"^(#{1,6})[ \t]+(\S.*)$", re.M)


def words(heading: re.Match[str]) -> str:
    """A heading's text, without the `#` it may close with."""
    return heading[2].rstrip(" \t#")


def lacks(package: Package, held: set[str]) -> list[str]:
    """The sections the README hasn't, of those something in the repository can answer."""
    out = []
    for name in ORDER:
        if name not in held:
            try:
                SECTIONS[name](package)
            except Unsaid:
                continue
            out.append(name)
    return out


def opened(text: str, plain: str, names: list[str], marks: Callable[[str], tuple[str, str]]) -> str:
    """The README with the two comments of each of `names`. `plain` is it with blanks for its code."""
    heads = list(HEADING.finditer(plain))
    below = [m for m in heads if len(m[1]) > 1]
    level = min((len(m[1]) for m in below), default=2) * "#"
    puts: list[tuple[int, int, str]] = []  # where, and at one place a heading's own section first
    for name in names:
        pair = "\n".join(marks(name))
        theirs = next((m for m in below if re.fullmatch(THEIRS[name], words(m), re.I)), None)
        if theirs:
            puts.append((theirs.end(), 0, f"\n\n{pair}"))
        elif name == "install" and below:
            puts.append((below[0].start(), 1, f"{level} {TITLES[name]}\n\n{pair}\n\n"))
        else:
            puts.append((len(text.rstrip("\n")), 1, f"\n\n{level} {TITLES[name]}\n\n{pair}"))
    for at, _, put in reversed(sorted(puts, key=lambda p: p[:2])):
        text = text[:at] + put + text[at:]
    return text.rstrip("\n") + "\n"


def own_names(package: Package) -> str:
    """The names an example may call it by, as a pattern. After a `/` only the whole of a scoped
    name counts, or the repository with its owner: `@other/demo` is another package."""
    slug = package.repo.slug
    names = {n for n in (package.python.get("name"), package.cargo.get("package", {}).get("name"),
                         package.node.get("name"), slug.rsplit("/", 1)[-1]) if n}
    bare = "|".join(re.escape(n) for n in sorted(names, key=len, reverse=True))
    return rf"(?:(?<![\w/<-])(?:{bare})|(?<![\w-]){re.escape(slug)})(?![\w-])"


def versions(package: Package, text: str, made: re.Pattern[str]) -> list[str]:
    """Each line outside the sections that gives a version of the package itself, which the next
    release makes old, in one of the ways people copy. README.md names them."""
    own, number = own_names(package), r"[\^~=]?v?\d+\.\d+"
    option, options = rf"--(?:version|tag)[ =]+[\"']?{number}\S*", r"(?:-\S+[ \t]+)*"
    named = re.compile("|".join((
        rf"{own}(?:\[[^\]]*\])?(?:\.git)?(?:@|==|#){number}",
        rf"\b(?:install|add)[ \t]+{options}(?:https?://\S*?)?{own}(?:\.git)?[ \t](?:[^&|;#]*[ \t])?{option}",
        rf"\b(?:install|add)[ \t]+{options}{option}[ \t]+{options}{own}",
        rf"^[\"']?{own}[\"']?[ \t]*[:=][ \t]*(?:[\"']|\{{.*\b(?:version|tag)[ \t]*=[ \t]*[\"'])[\^~=]?v?\d",
        rf"{re.escape(package.repo.slug)}/releases/(?:download|tag)/[^/\s]*?\d+\.\d+",
    )), re.I)
    return [line for line in dict.fromkeys(s.strip() for s in made.sub("", text).splitlines()) if named.search(line)]


def repeats(package: Package, text: str, made: re.Pattern[str]) -> list[tuple[str, str]]:
    """Each line outside the sections that may say what one of them says, with the reason."""
    own = own_names(package)
    kinds: list[tuple[str, str]] = [
        (rf"(?:pip3? install|uv add|uv tool install|pipx install|cargo install|cargo add|npm install|npm i)\b.*{own}",
         "the section on installing says how"),
        (r"\blicen[cs]ed under\b", "the section on the licence says it"),
        (r"\b(?:report\w*)\b.*\bvulnerabilit(?:y|ies)\b", "the section on security says how"),
        (r"\b(?:Python|Rust|Node(?:\.js)?) \d+(?:\.\d+)*(?:\+| or (?:later|newer|above))|\b(?:needs|requires|runs on|builds on) (?:Python|Rust|Node(?:\.js)?) \d", "the section on the minimum version points to the manifest"),
    ]
    out = [(line, "it names a version, which the next release makes old; write X.Y.Z, or take it out")
           for line in versions(package, text, made)]
    for line in made.sub("", text).splitlines():
        said = line.strip()
        why = next((reason for pattern, reason in kinds if re.search(pattern, said, re.I)), None)
        if why and said not in dict(out):
            out.append((said, why))
    return out


def under(plain: str, text: str, names: list[str]) -> list[tuple[str, str]]:
    """The first line a person wrote under each heading that one of `names` now stands under."""
    out = []
    for name in names:
        theirs = next((m for m in HEADING.finditer(plain) if len(m[1]) > 1 and re.fullmatch(THEIRS[name], words(m), re.I)), None)
        if theirs:
            first = text[theirs.end():].lstrip().split("\n", 1)[0].strip()
            if first and not re.match(r"#{1,6}\s", first):
                out.append((first, f"it stands under \"{words(theirs)}\", where the section {name} is now"))
    return out


def told(name: str, found: list[tuple[str, str]]) -> list[str]:
    """Each place a person should look at, once."""
    return [f"look at  {name}: \"{said}\" ({why})" for said, why in reversed(dict(reversed(found)).items())]

