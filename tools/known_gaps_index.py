"""List the open known gaps by title, from docs/design/known-gaps.md.

    python tools/known_gaps_index.py      # writes docs/design/known-gaps-index.md

The page of the open gaps is some fifteen thousand lines, and nobody reads it whole. Each
entry opens with its title in bold, and this writes the titles alone, under the group each
entry stands in, so that a reader can run an eye over what is recorded and then search the
page for the title. The file is committed, and `tests/test_docs.py` fails while it differs
from what this writes.

Run it after adding an entry, closing one or changing a title, and commit what it writes.
It reads nothing but the page.
"""

from __future__ import annotations

import re
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SOURCE = REPO / "docs" / "design" / "known-gaps.md"
PAGE = REPO / "docs" / "design" / "known-gaps-index.md"

TITLE = "# Known gaps, by title"
#: An entry of the page below this line is closed, and is not listed.
CLOSED_SINCE = "Closed since, and why each mattered (an open gap goes above this line):"
#: The entries before the first paragraph that names a group: the list the design began with.
FIRST_GROUP = "From the start"
#: An entry's title: what stands in bold at its start, on as many lines as it takes.
LEAD = re.compile(r"- \*\*(.+?)\*\*")


def _heading(paragraph: list[str]) -> str:
    """A group's name: the first sentence of the paragraph that opens it, without the colon
    or the full stop it ends in and without its emphasis."""
    text = " ".join(" ".join(paragraph).split()).replace("**", "")
    first = re.split(r"(?<=[.:])\s", text, maxsplit=1)[0]
    return first.rstrip(".:")


def groups(text: str) -> list[tuple[str, list[str]]]:
    """Each group of open entries, in the page's order: its name and its entries' titles.

    A group runs from one paragraph between the lists to the next. An entry is a line that
    begins `- ` at the margin, and its title is what it opens with in bold; one that opens
    otherwise has no title to list, and is refused rather than left out."""
    lines = text.split("\n")
    if CLOSED_SINCE not in lines:
        raise ValueError(f"no line reads {CLOSED_SINCE!r}")
    found: list[tuple[str, list[str]]] = []
    paragraph: list[str] = []
    entry: list[str] | None = None
    seen_entry = False

    def close() -> None:
        nonlocal entry
        if entry is None:
            return
        lead = LEAD.match(" ".join(line.strip() for line in entry))
        if lead is None:
            raise ValueError(f"an entry opens with no title in bold: {entry[0]!r}")
        found[-1][1].append(lead.group(1))
        entry = None

    for line in lines[: lines.index(CLOSED_SINCE)]:
        if line.startswith("- "):
            close()
            if paragraph or not found:
                found.append((_heading(paragraph) if seen_entry else FIRST_GROUP, []))
                paragraph = []
            entry, seen_entry = [line], True
        elif entry is not None and line.startswith(" "):
            entry.append(line)
        elif line.strip() and not line.startswith(" "):
            close()
            paragraph.append(line)
    close()
    return found


def render(text: str) -> str:
    """The page of titles for the page of gaps `text`."""
    out = [
        TITLE,
        "",
        "The open entries of [Known gaps](known-gaps.md), by the title each opens with, under",
        "the group it stands in and in the page's order. To read one, search that page for the",
        "first words of its title. Written by `python tools/known_gaps_index.py`, never by",
        "hand: run it after adding an entry, closing one or changing a title.",
    ]
    # No count is written: two pull requests that each add an entry would both change it.
    for name, titles in groups(text):
        out += ["", f"## {name}", ""]
        out += [f"- {title}" for title in titles]
    return "\n".join(out) + "\n"


def main() -> None:
    written = render(SOURCE.read_text(encoding="utf-8"))
    with PAGE.open("w", encoding="utf-8", newline="\n") as page:
        page.write(written)
    print(f"wrote {PAGE.relative_to(REPO).as_posix()}")


if __name__ == "__main__":
    main()
