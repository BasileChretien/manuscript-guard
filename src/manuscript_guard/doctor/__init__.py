"""`manuscript-guard doctor`: which programs outside Python this machine has, what each
unlocks, and the fewest steps to the ones the project needs.

`pieces` lists them, `probe` looks for each, `planning` says what the project needs and the one
command that installs what is missing, `install` carries that out after a typed yes, and
`say` prints it. Nothing here is a gate: `check` reads it for `--next` alone, and a missing
program is said by the feature that needs it, as before.
"""

from __future__ import annotations

from manuscript_guard.doctor.pieces import PIECES, markdown_table
from manuscript_guard.doctor.planning import Project, in_project, need, plan, read_project
from manuscript_guard.doctor.probe import Machine, Seen, here, look

__all__ = ["PIECES", "Machine", "Project", "Seen", "here", "in_project", "look",
           "markdown_table", "need", "plan", "read_project"]
