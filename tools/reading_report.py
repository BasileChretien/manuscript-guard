"""The Markdown `tools/reading.py score` writes: the totals, then by style, by publisher and
by journal, the causes of what was read wrong, by style, and apart from them the causes of what
is read as the text. A held-out folder gets the totals
alone, so that nothing in it shows a builder where to look."""

from __future__ import annotations

import collections
from collections.abc import Callable, Iterable

from reading_score import Score, of_the_text

#: What the totals give, each `(what, part, whole)`: a count of the scores' `counts`, or of
#: papers where it names a flag of a score.
TOTALS = (
    ("Lists found", "list_found", "papers"),
    ("Lists read whole (90% of their entries or more)", "list_whole", "papers"),
    ("Lists whose entries are told apart", "told", "papers"),
    ("Entries told apart", "told_apart", "entries"),
    ("Entries told apart, numbered as printed", "numbered_right", "numbered"),
    ("DOIs read", "dois_read", "dois"),
    ("DOIs read, with their entry", "dois_with_entry", "dois"),
    ("PMIDs read", "pmids_read", "pmids"),
    ("PMIDs read, with their entry", "pmids_with_entry", "pmids"),
    ("Titles read right, in entries told apart", "titles_right", "titles"),
    ("Titles read wrong, in entries told apart", "titles_wrong", "titles"),
    ("First authors read right, in entries told apart", "surnames_right", "surnames"),
    ("Years read right, in entries told apart", "years_right", "years"),
    ("Volumes in their entry's text", "volumes_in_entry", "volumes"),
    ("First pages in their entry's text", "first_pages_in_entry", "first_pages"),
    ("Section titles found", "headings_found", "headings"),
    ("Section titles found, of those the audit has a name for", "named_found", "named"),
    ("Tables and figures found by their legends", "displays_found", "displays"),
    ("Entries cited by bracketed number, read", "cited_read", "cited"),
    ("Words read as the text that the XML's text does not hold", "prose_apart", "prose_words"),
    ("Words of the Abstract read under the Abstract", "abstract_read", "abstract_words"),
    ("Words read under the Abstract that are not the Abstract's", "abstract_more",
     "abstract_said"),
    ("Words passed over as a maths font read wrongly that the XML's text holds",
     "garbled_held", "garbled_words"),
    ("Words taken out as the publisher's matter that the XML's text holds", "publisher_held",
     "publisher_words"),
    ("Words read as the text that the XML holds only in a table", "tabled_words",
     "prose_words"),
    ("Words of a table read in a display next to another cell's", "cells_joined",
     "cell_pairs"),
)
FLAGS = frozenset({"list_found", "list_whole", "told"})
#: The columns of the tables by style, by publisher and by journal.
COLUMNS = (("Told apart", "told_apart", "entries"), ("DOIs read", "dois_read", "dois"),
           ("DOIs with entry", "dois_with_entry", "dois"),
           ("Titles right", "titles_right", "titles"),
           ("Sections", "headings_found", "headings"),
           ("Displays", "displays_found", "displays"),
           ("Read apart", "prose_apart", "prose_words"),
           ("Abstract", "abstract_read", "abstract_words"))  # fmt: skip
#: The causes listed under each style, the most frequent first, and across all papers.
CAUSES = 6
REACHED = 20
#: A journal with fewer papers than this is counted among the others.
LEAST_PAPERS = 2


def _sums(scores: Iterable[Score]) -> collections.Counter:
    total: collections.Counter = collections.Counter()
    for one in scores:
        total.update(one.counts)
        total["papers"] += 1
        total.update({flag: int(getattr(one, flag)) for flag in FLAGS})
    return total


def _share(part: int, whole: int) -> str:
    return f"{part} / {whole} ({100 * part / whole:.0f}%)" if whole else "-"


def render(scores: list[Score], record: dict, name: str, *, base: list[Score] | None = None,
           held_out: bool = False) -> str:  # fmt: skip
    kept = [one for one in scores if not one.refused]
    refused = collections.Counter(one.refused.split(":")[0] for one in scores if one.refused)
    lines = [f"# What the audit read of {len(kept)} PDFs, run `{name}`", "",
             f"Build {str(record.get('sha', ''))[:9]}; texts by "
             + (", ".join(f"{k} ({v})" for k, v in (record.get("readers") or {}).items())
                or "no reader named") + ".", ""]  # fmt: skip
    if refused:
        lines += ["Not scored: " + "; ".join(f"{why} ({count})"
                                             for why, count in refused.most_common()) + ".", ""]
    total = _sums(kept)
    dropped = [("DOIs", "dropped_dois", "key_dois"), ("PMIDs", "dropped_pmids", "key_pmids"),
               ("titles", "dropped_titles", "key_titles")]
    lines += ["The XML's values the PDF does not print are dropped first: " + ", ".join(
        f"{_share(total[gone], total[whole])} of its {what}"
        for what, gone, whole in dropped) + ".", ""]
    base_total = _sums(one for one in base or [] if not one.refused) if base is not None else None
    lines += ["| What | Read | " + ("Base | " if base_total is not None else ""),
              "|---|---|" + ("---|" if base_total is not None else "")]
    for what, part, whole in TOTALS:
        row = f"| {what} | {_share(total[part], total[whole])} |"
        if base_total is not None:
            row += f" {_share(base_total[part], base_total[whole])} |"
        lines.append(row)
    if held_out:
        return "\n".join(lines) + "\n"
    lines += ["", *_grouped("By style: the number in front of an entry, then the order of "
                            "its parts (A author, Y year, T title, J journal, V volume, P "
                            "first page)", kept, lambda one: f"{one.number_form} | {one.order}")]
    lines += ["", *_grouped("By publisher", kept, lambda one: one.publisher or "not named")]
    journals = collections.Counter(one.journal for one in kept)
    lines += ["", *_grouped("By journal", kept, lambda one: one.journal
                            if journals[one.journal] >= LEAST_PAPERS else "others")]
    lines += ["", *_reach(kept), "", *_causes(kept), "", *_templates(kept), "",
              *_text_reach(kept)]
    return "\n".join(lines) + "\n"


def _grouped(title: str, scores: list[Score], by: Callable[[Score], str]) -> list[str]:
    groups: dict[str, list[Score]] = collections.defaultdict(list)
    for one in scores:
        groups[by(one)].append(one)
    lines = [f"## {title}", "", "| | Papers | Entries | " + " | ".join(c for c, _p, _w in COLUMNS)
             + " |", "|---|---|---|" + "---|" * len(COLUMNS)]
    for group, members in sorted(groups.items(), key=lambda one: (-len(one[1]), one[0])):
        total = _sums(members)
        cells = [_cell(total[part], total[whole]) for _c, part, whole in COLUMNS]
        lines.append(f"| {group or 'not read'} | {len(members)} | {total['entries']} | "
                     + " | ".join(cells) + " |")
    return lines


def _cell(part: int, whole: int) -> str:
    return f"{100 * part / whole:.0f}% of {whole}" if whole else "-"


def _listed(causes: collections.Counter) -> collections.Counter:
    """The causes of what was read wrong, less those of what is read as the text."""
    return collections.Counter({cause: count for cause, count in causes.items()
                                if not of_the_text(cause)})  # fmt: skip


def _reach(scores: list[Score]) -> list[str]:
    """Every cause, by how many papers it reaches: the order in which mending them would
    reach the most papers. Those of what is read as the text are apart (`_text_reach`)."""
    return _reached(scores, "## What was read wrong, by the papers it reaches",
                    _listed, REACHED)  # fmt: skip


def _text_reach(scores: list[Score]) -> list[str]:
    """Every cause of what is read as the text, by how many papers it reaches."""
    return _reached(scores, "## What is read as the text, by the papers it reaches",
                    lambda causes: collections.Counter({cause: count for cause, count
                                                        in causes.items() if of_the_text(cause)}),
                    None)  # fmt: skip


def _reached(scores: list[Score], title: str,
             kept: Callable[[collections.Counter], collections.Counter],
             most: int | None) -> list[str]:  # fmt: skip
    papers: collections.Counter = collections.Counter()
    counted: collections.Counter = collections.Counter()
    for one in scores:
        causes = kept(one.causes)
        counted.update(causes)
        papers.update(set(causes))
    lines = [title, "", "| Cause | Papers | Times |", "|---|---|---|"]
    lines += [f"| {cause} | {count} | {counted[cause]} |"
              for cause, count in sorted(papers.items(), key=lambda one: (-one[1], one[0]))
              [:most]]  # fmt: skip
    return lines


def _causes(scores: list[Score]) -> list[str]:
    """The causes of what was read wrong, by style: how often each stands, in how many
    papers."""
    groups: dict[str, list[Score]] = collections.defaultdict(list)
    for one in scores:
        groups[f"{one.number_form} | {one.order}"].append(one)
    lines = ["## What was read wrong, by style", "",
             "Each cause with how often it stands and in how many papers."]
    for group, members in sorted(groups.items(), key=lambda one: -len(one[1])):
        counted: collections.Counter = collections.Counter()
        papers: collections.Counter = collections.Counter()
        for one in members:
            counted.update(_listed(one.causes))
            papers.update(set(_listed(one.causes)))
        if not counted:
            continue
        lines += ["", f"**{group}** ({len(members)} papers)", ""]
        lines += [f"- {cause}: {count} in {papers[cause]} paper{'s' * (papers[cause] != 1)}"
                  for cause, count in counted.most_common(CAUSES)]
    return lines


def _templates(scores: list[Score]) -> list[str]:
    counted = collections.Counter(one.template for one in scores if one.template)
    lines = ["## What stands between an entry's parts after its title", "",
             "| After the title | Papers |", "|---|---|"]
    lines += [f"| `{template}` | {count} |" for template, count in counted.most_common(15)]
    return lines
