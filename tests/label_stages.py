"""A label-release step run in this process, by the words a workflow gives it: pubrules' own command
line reads them, and the step's calls go where the scenario says."""

from __future__ import annotations

from pubrules import cli, label_release


def run(argv: list[str], **seams) -> int:
    """`pubrules label-release ARGV`, its `env`, `http` and the rest as given."""
    args = cli.program.parser.parse_args(["label-release", *argv])
    return label_release.run_stage(args._path.split()[1], args, **seams)
