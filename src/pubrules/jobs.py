"""The jobs a person can start for a repository, declared once by the package that does the work.

A job runs one of the repository's own workflows by hand (`workflow_dispatch`). Packages
declare them through the entry-point group `sustenaut.jobs`:

    jobs(config, workflows) -> list of jobs

`config` is the repository's pubrules.json, `workflows` the text of each file in
.github/workflows by its path. A hook answers from these two alone, with no checkout and no
network, so a service can ask it of many repositories, each as its main branch has it. A job is
data:

    {"id": "publish-wheel", "title": "...", "help": "...", "words": ["pypi"],
     "area": "releases", "permission": "releases-publish", "care": "changes",
     "workflow": ".github/workflows/wheel.yml", "about": "",
     "inputs": {"version": {"values": "releases", "label": "Version"}},
     "question": {"title": "...", "lines": ["..."], "note": "", "confirm": "Publish it"}}

- `id`: the same job of two repositories has the same id, title and question.
- `about`: which part of the repository it is of, where there are several (a service's unit).
- `care`: `reads` where it changes nothing, else `changes`.
- `inputs`: what the person chooses. `values` is `releases` (the versions released already),
  `options` (the ones the workflow lists, or true and false for a boolean), or `main` (the
  commit main is at, shown and never sent). `words` may name an option: {"": "Every stage"}.
  Nothing is free text. A package's job may also take `ran` (a commit this part of the
  repository ran before, by its deployment records) and `yes` (sent as true, never asked).
- `beside`: true where the job may start while its workflow has a run going, since the
  workflow itself sorts out which of the two stands. Left out, it is false.
- `question`: its texts may name {repository}, {about} and the job's own inputs, such as
  {version}, and nothing else in braces.

pubrules' own are here: publishing a release again (wheel.yml, crates.yml), copying the public
records (make-public.yml), and the ones a repository declares in pubrules.json's `jobs` block:

    "jobs": {"ingest": {"workflow": ".github/workflows/run-ingest.yml", "title": "Run the ingest",
                        "help": "...", "care": "changes", "inputs": {"from": {"values": "options", "label": "From"}}}}

`offered` asks every hook, and keeps a job only where its workflow is there and a person can
start it with the inputs the job names; of two jobs with the same id and part, the first stands,
and the other is said. `pubrules jobs` prints a checkout's.
"""

from __future__ import annotations

import json
import re
from importlib.metadata import EntryPoint
from pathlib import Path
from typing import Any

from . import crates, publishing, wheel
from .stopped import Settings

BLOCK = "jobs"
WORKFLOWS = ".github/workflows"
WORKFLOW = re.compile(r"\.github/workflows/[A-Za-z0-9_.-]+\.ya?ml")
ID = re.compile(r"[a-z][a-z0-9]*(?:-[a-z0-9]+)*")
CARES = ("reads", "changes")
VALUES = ("releases", "options", "main")
SENT = {"releases": "string", "ran": "string", "yes": "boolean"}  # the type of the input each is sent as
PACKAGES = (*VALUES, "ran", "yes")  # what a package's job may take
TEXTS = ("id", "title", "help", "area", "permission", "care", "workflow", "about")
KEYS = {*TEXTS, "words", "inputs", "question"}
OWN = {"title", "help", "words", "care", "workflow", "inputs", "confirm"}  # an entry of the jobs block
NEEDED = ("title", "help", "care", "workflow")
OPTIONAL = {"beside"}
INPUT = {"values", "label", "help", "words"}
QUESTION = {"title", "lines", "note", "confirm"}

VERSION = {"version": {"values": "releases", "label": "Version", "help": "A version that is released already."}}


def _publish(job_id: str, title: str, workflow: str, words: list[str], says: str) -> dict[str, Any]:
    return {"id": job_id, "title": title, "help": says, "words": ["publish", "upload", "release", *words],
            "area": "releases", "permission": "releases-publish", "care": "changes", "workflow": workflow,
            "about": "", "inputs": VERSION,
            "question": {"title": "Publish {version} of {repository} again?", "confirm": "Publish it",
                         "lines": [says], "note": "What is there already stays as it is."}}


WHEEL = _publish("publish-wheel", "Publish a Python release again", wheel.PATH, ["pypi", "wheel", "python"],
                 "Builds the wheel from the release's tag, attaches it to the release, and uploads it to PyPI where "
                 "the package is published there.")
CRATES = _publish("publish-crates", "Publish a Rust release again", crates.PATH, ["crates.io", "crate", "rust"],
                  "Packages the crates from the release's tag, attaches them to the release, and uploads the ones "
                  "crates.io lacks.")
RECORDS = {"id": "publish-records", "title": "Copy the public records again",
           "help": "Copies each signed record on the repository's public list to the public store.",
           "words": ["publish", "publet", "records", "storage"], "area": "releases",
           "permission": "releases-publish", "care": "changes", "workflow": publishing.CALLER, "about": "",
           "inputs": {},
           "question": {"title": "Copy the public records of {repository} again?", "confirm": "Copy them",
                        "lines": ["Copies what the list on main names. A record that is not on it stays private."],
                        "note": ""}}


def jobs(config: dict[str, Any], workflows: dict[str, str]) -> list[dict[str, Any]]:
    """pubrules' hook: the workflows it writes, by their headers, and the repository's jobs block."""
    out = [job for job, header in ((WHEEL, wheel.HEADER), (CRATES, crates.HEADER), (RECORDS, publishing.HEADER))
           if workflows.get(job["workflow"], "").startswith(header)]
    given = config.get(BLOCK, {})
    if problems(given):
        raise ValueError("the jobs block is wrong")
    return out + [{"id": name, "title": entry["title"], "help": entry["help"], "words": entry.get("words", []),
                   "area": "repositories", "permission": "repositories-run", "care": entry["care"],
                   "workflow": entry["workflow"], "about": "", "inputs": entry.get("inputs", {}),
                   "question": {"title": entry["title"] + "?", "lines": [entry["help"]], "note": "",
                                "confirm": entry.get("confirm", "Run it")}}
                  for name, entry in given.items()]


def _texts(given: Any) -> bool:
    return isinstance(given, list) and all(isinstance(t, str) for t in given)


def _input_problems(given: Any, kinds: tuple[str, ...] = VALUES) -> list[str]:
    if not isinstance(given, dict):
        return ['its inputs is an object, such as {"version": {"values": "releases", "label": "Version"}}']
    out = []
    for name, asked in given.items():
        if not isinstance(asked, dict) or set(asked) - INPUT:
            out.append(f"its input {name} is an object of {', '.join(sorted(INPUT))}")
            continue
        if asked.get("values") not in kinds:
            out.append(f"its input {name}'s values is one of {', '.join(kinds)}")
        if not (isinstance(asked.get("label"), str) and asked["label"]):
            out.append(f"its input {name} has a label")
        words = asked.get("words", {})
        if not isinstance(asked.get("help", ""), str) or not (
                isinstance(words, dict) and all(isinstance(w, str) for w in words.values())):
            out.append(f"its input {name}'s help is a text, and its words name options")
    return out


def problems(given: Any) -> list[str]:
    """What is wrong with a jobs block."""
    if not isinstance(given, dict):
        return ["the jobs block is an object of jobs by id"]
    out = []
    for name, entry in given.items():
        where = f"the jobs block's {name}"
        if not ID.fullmatch(name):
            out.append(f"{where}: an id is small letters, digits and single dashes")
        elif name in {WHEEL["id"], CRATES["id"], RECORDS["id"]}:
            out.append(f"{where}: pubrules declares a job of that id")
        if not isinstance(entry, dict):
            out.append(f"{where} is an object")
            continue
        out += [f"{where} has no {key}" for key in sorted(set(entry) - OWN)]
        out += [f"{where} needs a {key}" for key in NEEDED if not (isinstance(entry.get(key), str) and entry[key])]
        if entry.get("care") not in (None, *CARES):
            out.append(f"{where}'s care is reads or changes")
        if isinstance(entry.get("workflow"), str) and not WORKFLOW.fullmatch(entry["workflow"]):
            out.append(f"{where}'s workflow is a file in {WORKFLOWS}")
        if not _texts(entry.get("words", [])) or not isinstance(entry.get("confirm", ""), str):
            out.append(f"{where}'s words is a list of texts, and its confirm a text")
        out += [f"{where}: {said}" for said in _input_problems(entry.get("inputs", {}))]
    return out


def _named(question: dict[str, Any]) -> set[str]:
    """What a question's texts name in braces."""
    return set(re.findall(r"\{([^{}]*)\}", " ".join([question["title"], question["note"], *question["lines"]])))


def _is_job(job: Any) -> bool:
    """Whether a hook's answer has the shape of a job."""
    question = job.get("question") if isinstance(job, dict) else None
    return (isinstance(question, dict) and set(job) - OPTIONAL == KEYS and isinstance(job.get("beside", False), bool)
            and all(isinstance(job[k], str) for k in TEXTS)
            and ID.fullmatch(job["id"]) is not None and job["care"] in CARES
            and WORKFLOW.fullmatch(job["workflow"]) is not None and _texts(job["words"])
            and not _input_problems(job["inputs"], PACKAGES) and set(question) == QUESTION and _texts(question["lines"])
            and all(isinstance(question[k], str) for k in QUESTION - {"lines"})
            and _named(question) <= {"repository", "about", *job["inputs"]})


def dispatched(text: str) -> dict[str, dict[str, Any]] | None:
    """The inputs a workflow takes when a person starts it, or None where nobody can."""
    import yaml  # noqa: PLC0415
    try:
        read = yaml.safe_load(text)
    except yaml.YAMLError:
        return None
    # YAML 1.1 reads the key `on` as true.
    on = (read.get(True) or read.get("on")) if isinstance(read, dict) else None
    if isinstance(on, str):
        on = [on]
    if not isinstance(on, (dict, list)) or "workflow_dispatch" not in on:
        return None
    start = on["workflow_dispatch"] if isinstance(on, dict) else None
    inputs = (start or {}).get("inputs") or {}
    return {str(name): given or {} for name, given in inputs.items()}


def _options(given: dict[str, Any]) -> list[str]:
    if given.get("type") == "boolean":
        return ["true", "false"]
    return [str(option) for option in given.get("options") or []] if given.get("type") == "choice" else []


def _start(given: dict[str, Any], options: list[str]) -> str:
    """What GitHub's own form starts at."""
    default = given.get("default")
    said = str(default).lower() if isinstance(default, bool) else str(default or "")
    return said if said in options else ""


def _asked(job: dict[str, Any], workflow: str | None) -> list[dict[str, Any]] | None:
    """The job's inputs as the workflow takes them, or None where it can't be started with them."""
    taken = dispatched(workflow) if workflow is not None else None
    if taken is None:
        return None
    sent = {name for name, asked in job["inputs"].items() if asked["values"] != "main"}
    if sent - set(taken) or any(given.get("required") and "default" not in given and name not in sent
                                for name, given in taken.items()):
        return None
    out = []
    for name, asked in job["inputs"].items():
        options = _options(taken[name]) if asked["values"] == "options" else []
        if asked["values"] == "options" and not options:
            return None
        if asked["values"] in SENT and taken[name].get("type", "string") != SENT[asked["values"]]:
            return None
        words = asked.get("words", {})
        out.append({"name": name, "label": asked["label"], "help": asked.get("help", ""), "values": asked["values"],
                    "options": [{"value": o, "label": words.get(o, o) or "None"} for o in options],
                    "start": _start(taken[name], options) if options else ""})
    return out


def offered(config: dict[str, Any], workflows: dict[str, str],
            points: list[EntryPoint] | None = None) -> tuple[list[dict[str, Any]], list[str]]:
    """The jobs a person can start for this repository, by id and part, each with its inputs as
    its workflow takes them, and a line for each hook that failed."""
    from .hooks import JOBS, found  # noqa: PLC0415
    out: dict[tuple[str, str], dict[str, Any]] = {}
    said = []
    for point in found(JOBS, points):
        try:
            given = list(point.load()(config, workflows))
        except Exception as e:  # noqa: BLE001 - a hook's failure is said, by its type alone
            said.append(f"the {JOBS} hook {point.name} failed ({type(e).__name__})")
            continue
        for job in given:
            if not _is_job(job):
                said.append(f"the {JOBS} hook {point.name} gave a job in another shape")
                continue
            key = (job["id"], job["about"])
            if key in out:
                said.append(f"the {JOBS} hook {point.name} gave {job['id']}, which another job has")
                continue
            if (asked := _asked(job, workflows.get(job["workflow"]))) is not None:
                out[key] = {**job, "beside": job.get("beside", False), "inputs": asked}
    return [out[key] for key in sorted(out)], said


def texts(root: Path) -> dict[str, str]:
    """A checkout's workflows, by path."""
    return {path.relative_to(root).as_posix(): path.read_text(encoding="utf-8")
            for path in sorted((root / WORKFLOWS).glob("*.y*ml"))}


def stopped(config: dict[str, Any], root: Path) -> list[str]:
    """The jobs block's jobs that nobody could start: what sync says of them."""
    workflows = texts(root)
    return [f"the jobs block's {job['id']}: {job['workflow']} is not there, or a person can't start it with those "
            f"inputs" for job in jobs(config, workflows)
            if job["id"] in config.get(BLOCK, {}) and _asked(job, workflows.get(job["workflow"])) is None]


def run(root: Path, config: dict[str, Any]) -> int:
    """`pubrules jobs`: the checkout's jobs, as JSON."""
    import sys  # noqa: PLC0415
    if bad := problems(config.get(BLOCK, {})):
        raise Settings(f"pubrules: pubrules.json: {'; '.join(bad)}")
    found, said = offered(config, texts(root))
    print(json.dumps(found, indent=2))
    for line in said:
        print(f"pubrules: {line}", file=sys.stderr)
    return 1 if said else 0
