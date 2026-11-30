"""How a paper cites the toolkit: `manuscript-guard cite`, and the entry an offline build adds.

The entry is the running version's: the version, and the day it was released where the release
recorded one (`data/release.json`, which the maintainer's version pull request writes; a copy
from between two releases has no day). CITATION.cff carries no version, on purpose: it is the
repository's, and the version a paper used is the installed copy's to say.

A live build cites through Zotero, so the key has to be in the author's library; an offline
build needs it in `literature/references.bib`, and adds it where it is cited and held by
neither (`added_bibliography`). Nothing is written to a file of the author's.
"""

from __future__ import annotations

import json
import re
from importlib import resources
from pathlib import Path
from typing import Any

from manuscript_guard import __version__
from manuscript_guard.statement import SOFTWARE as KEY

TITLE = "manuscript-guard"
URL = "https://github.com/BasileChretien/manuscript-guard"
AUTHOR = {"family": "Chrétien", "given": "Basile"}
SCHEMA = "manuscript-guard/release/1"
_DAY = re.compile(r"\d{4}-\d{2}-\d{2}")


def released() -> str | None:
    """The day this version was released, `YYYY-MM-DD`, or None where none is recorded: a copy
    from between two releases, or a release that did not record it."""
    record = resources.files("manuscript_guard").joinpath("data", "release.json")
    try:
        held = json.loads(record.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(held, dict) or held.get("version") != __version__:
        return None
    day = held.get("released")
    return day if isinstance(day, str) and _DAY.fullmatch(day) else None


def csl() -> dict[str, Any]:
    """The entry as CSL-JSON."""
    entry: dict[str, Any] = {
        "id": KEY, "type": "software", "title": TITLE, "version": __version__,
        "author": [dict(AUTHOR)], "URL": URL,
    }  # fmt: skip
    day = released()
    if day is not None:
        entry["issued"] = {"date-parts": [[int(part) for part in day.split("-")]]}
    return entry


def bibtex() -> str:
    """The entry as BibTeX, its title kept in its own case."""
    fields = [("author", f"{{{AUTHOR['family']}, {AUTHOR['given']}}}"),
              ("title", f"{{{{{TITLE}}}}}"), ("version", f"{{{__version__}}}")]  # fmt: skip
    day = released()
    if day is not None:
        fields += [("date", f"{{{day}}}"), ("year", f"{{{day[:4]}}}")]
    fields.append(("url", f"{{{URL}}}"))
    written = ",\n".join(f"  {name} = {value}" for name, value in fields)
    return f"@software{{{KEY},\n{written}\n}}\n"


def added_bibliography(held: frozenset[str], cited: tuple[str, ...], folder: Path) -> Path | None:
    """A bibliography holding the toolkit's entry, written under the build's `folder`, where it
    is `cited` and `held` by nothing; None otherwise."""
    if KEY not in cited or KEY in held:
        return None
    path = folder / "manuscript-guard.bib"
    folder.mkdir(parents=True, exist_ok=True)
    path.write_text(bibtex(), encoding="utf-8", newline="\n")
    return path
