"""A reviewer's report: drafted from a sealed round, and the works it cites checked.

`review --report FILE.md` writes the start of a report from a review round's readings
(`skeleton`): the major and minor findings by remit, each with its quote and its reader, and
how the review was prepared, from the records and a saved `audit --json`. The prose that brings
the findings together is the writer's.

`review --report-check FILE.md` holds the report's own citations to its numbered References,
each cited work to the registries under `--lookup` (`references`), and each sentence that cites
a work to the passage of the work it rests on (`passages`). It is not a gate of `check`: the
report is not the manuscript (Basile, 2026-12-15).

DESIGN.md, "A reviewer's report is drafted from its round, and the works it cites are checked".
"""

#: The label the report check's findings carry where a gate's would stand.
GATE = "report"
