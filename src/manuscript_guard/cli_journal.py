"""What `journal` does beside `cli_setup`'s: a profile begun with no rule in it (`--begin`), a
further page of the instructions added (`--add`), and what is known of each rule, said in lines.
"""

from __future__ import annotations

import argparse
from collections.abc import Sequence
from pathlib import Path
from typing import TYPE_CHECKING

from manuscript_guard import (
    cli_journal_confirm,
    cli_journal_propose,
    journal_blocks,
    journal_pages,
    journal_told,
)
from manuscript_guard.contracts.project import Project
from manuscript_guard.findings import cut
from manuscript_guard.gates.journal_quotes import AnotherPageStored, PageRefused
from manuscript_guard.journal_rules import CONFIRMED, NONE, OPEN, PROPOSED, Proposed, Rule, read
from manuscript_guard.journal_told import Told
from manuscript_guard.literature.sources import UnreadableSource
from manuscript_guard.text.shown import printable

if TYPE_CHECKING:
    from manuscript_guard.journal_proposals import Reading

#: What a file raises that cannot be stored as a page.
PAGE_ERRORS = (PageRefused, LookupError, UnreadableSource, OSError, UnicodeDecodeError)
#: The most of a rule's value a line shows.
SHOWN = 60


def not_together(args: argparse.Namespace) -> str | None:
    """What is wrong with the options as given together, or None."""
    chosen = [f"--{name}" for name in ("begin", "add", "reread", "confirm", "no-rule", "take-out")
              if getattr(args, name.replace("-", "_")) is not None]  # fmt: skip
    if args.page and not (args.reread or args.store):
        return ("--page names the page --reread reads again or --store stores; give it with "
                "--reread <file> or --store <file>")  # fmt: skip
    if args.replace and not args.store:
        return "--replace goes with --store <file>"
    if args.reread and args.store:
        return ("--reread reads a page against the stored one and --store stores it; give one at a "
                "time")  # fmt: skip
    if args.propose:
        chosen.append("--propose")
    acts = bool(cli_journal_confirm.asked(args)) or args.propose
    if args.template is not None and (args.begin is not None or args.add or acts):
        chosen.insert(0, "--template")
    if args.store and (args.add or acts):
        chosen.append("--store")
    if len(chosen) > 1:
        return f"{' and '.join(chosen)} each do a thing of their own; give one at a time"
    if args.begin is not None and args.page:
        return "--begin stores the instructions page, so it takes no --page"
    if args.name is not None and args.begin is None:
        return "--name goes with --begin <slug>"
    if args.url is not None and args.begin is None and not args.add:
        return "--url goes with --begin <slug> or --add <file>"
    if args.begin is not None and (args.name is None or args.url is None):
        return "--begin needs the journal's --name and the --url of its page"
    if args.add and args.url is None:
        return "--add needs the --url of the page"
    if args.json and (args.reread or args.template is not None):
        return "--json goes with --begin, --add, --store, --propose or a rule, or alone"
    return cli_journal_propose.not_together(args) or cli_journal_confirm.not_together(args)


def page_refused(project: Project, saved: Path, exc: Exception, told: Told,
                 page: str | None = None) -> int:  # fmt: skip
    """Say why `saved` was not stored as a page. The exit status."""
    from manuscript_guard.cli_setup import _journal_command

    if isinstance(exc, AnotherPageStored):
        named = ("--page", page) if page else ()
        return told.refused(
            journal_told.ANOTHER,
            f"{exc}:\n"
            f"  {_journal_command(project, '--reread', saved, *named)}\n"
            f"  {_journal_command(project, '--store', saved, '--replace', *named)}",
        )
    if isinstance(exc, (OSError, UnicodeDecodeError)):
        return told.refused(
            journal_told.PAGE,
            f"{saved} cannot be read as a web page, a PDF or UTF-8 text: {exc}. Save the page as a "
            "web page (HTML only) or print it to PDF",
        )
    return told.refused(journal_told.PAGE, str(exc))


def begin(project: Project, args: argparse.Namespace, told: Told) -> int:
    """`journal --begin`: a profile with the journal's name, its page and no rule."""
    try:
        begun = journal_pages.begin(project, args.begin, args.name, args.url, args.store,
                                    replace=args.replace)  # fmt: skip
    except journal_pages.AlreadyThere as exc:
        told.slug = args.begin
        return told.refused(journal_told.ALREADY, str(exc))
    except journal_pages.Refused as exc:
        return told.refused(journal_told.REFUSED, str(exc))
    except AnotherPageStored:
        return told.refused(
            journal_told.ANOTHER,
            f"another page is stored for {args.begin} already, and no profile was begun. Give "
            "--replace too, to put this one in its place",
        )
    except PAGE_ERRORS as exc:
        return page_refused(project, args.store, exc, told)
    told.slug = args.begin
    told.wrote.append(("profile", begun.path))
    print(f"created {begun.path.relative_to(project.root).as_posix()}, with no rule in it")
    if begun.page is not None:
        if begun.page.written:
            told.wrote.append(("page", begun.page.path))
        print(f"stored {begun.page.path.relative_to(project.root).as_posix()}: the text of "
              f"{args.store.name}, {begun.page.lines} lines")  # fmt: skip
    if project.target_journal != args.begin:
        print(f"\nThen set `target_journal: {args.begin}` in paper.yaml.")
    return 0


def add(project: Project, args: argparse.Namespace, told: Told) -> int:
    """`journal --add`: a further page of the target journal's instructions."""
    slug = project.target_journal
    if not slug:
        return told.refused(
            journal_told.NO_JOURNAL,
            "--add needs the journal whose page it is: set target_journal in paper.yaml",
        )
    try:
        added = journal_pages.add(project, slug, args.add, args.url)
    except journal_pages.AlreadyThere as exc:
        return told.refused(journal_told.ALREADY, str(exc))
    except journal_pages.Refused as exc:
        return told.refused(journal_told.REFUSED, str(exc))
    except PAGE_ERRORS as exc:
        return page_refused(project, args.add, exc, told)
    told.wrote += [("page", added.page), ("profile", added.profile)]
    print(f"stored {added.page.relative_to(project.root).as_posix()}: the text of {args.add.name}, "
          f"{added.lines} lines")  # fmt: skip
    print(f"listed it under `pages:` in {added.profile.relative_to(project.root).as_posix()}: a "
          "quote of the profile may now stand on any of its pages")  # fmt: skip
    return 0


def show_rules(project: Project, args: argparse.Namespace, told: Told) -> int:
    """What is known of each rule of the target journal, a line to a rule. The exit status: 0, but
    where the profile cannot be read and a program asked for its rules."""
    profile = journal_told.profile_of(project, project.target_journal)
    if profile is None:
        return 0
    if profile.held is None:
        said = f"the rules of {profile.slug} cannot be read: {profile.why}"
        if args.json:
            return told.refused(journal_told.PROFILE, said)
        print(f"\n{said}")
        return 0
    found = read(project, profile.slug, profile.held)
    rules = found.rules
    asked = [rule for rule in rules if rule.asked and rule.state != OPEN]
    stated = [rule for rule in rules if rule.value is not None]
    confirmed = sum(rule.state == CONFIRMED for rule in asked)
    print(f"\n{profile.slug} states {len(stated)} rule(s), {confirmed} of them confirmed by a "
          "person")  # fmt: skip
    of_blocks = {rule.word.of: rule.word for rule in asked
                 if rule.word is not None and rule.state == NONE and rule.word.of}  # fmt: skip
    for rule in asked:
        if rule.word is not None and rule.word in of_blocks.values():
            continue
        if rule.state != PROPOSED:
            print("  ".join(("", f"{rule.state:<11}", rule.key, *_detail(rule))).rstrip())
        for one in rule.proposals:
            print(_proposed_line(rule.key, one))
    for block, word in of_blocks.items():
        print(printable(f"  {NONE:<11}  {block}, {journal_blocks.NAMED[block]}  "
                        f"({word.by}, {word.on})"))  # fmt: skip
    for one in found.for_manual:
        print(_proposed_line(cli_journal_confirm.MANUAL, one))
    beside = [rule.key for rule in rules if not rule.asked]
    if beside:
        print(f"  not asked about: {', '.join(beside)}")
    for line in _still_open([rule.key for rule in rules if rule.asked and rule.state == OPEN]):
        print(line)
    if found.readings:
        print("  models read the pages, and what they propose holds the paper to nothing until a "
              "person confirms it:")  # fmt: skip
        for line in readings_said(project, found.readings):
            print(printable(line))
    return 0


def _still_open(keys: Sequence[str]) -> list[str]:
    """The rules nobody has said anything of: those of the paper's own text on a line, and those of
    each block on one of its own, by what follows the block's name."""
    own = [key for key in keys if journal_blocks.block_of(key) is None]
    lines = [f"  nobody has said anything of: {', '.join(own)}"] if own else []
    for block, named in journal_blocks.NAMED.items():
        of_it = [key.partition(".")[2] for key in keys if journal_blocks.block_of(key) == block]
        if of_it:
            opens = "nor of" if lines else "nobody has said anything of"
            lines.append(f"  {opens} {named}, {block}: {', '.join(of_it)}")
    return lines


def _proposed_line(key: str, one: Proposed) -> str:
    said = value_said(one.proposal.held.value)
    line = f"  {PROPOSED:<11}  {key}  " + (cut(said, SHOWN) + "  " if said else "")
    return printable(line + f"({cli_journal_confirm.proposed_by(one)})")


def readings_said(project: Project, readings: Sequence[Reading]) -> list[str]:
    """Each reading of the pages on a line: whose, of what, and how many of its entries are a
    proposal, with why the others are none."""
    from manuscript_guard.journal_proposals import REASONS

    lines = []
    for one in readings:
        if one.why is not None:
            lines.append(f"    {one.path.relative_to(project.root).as_posix()} cannot be read: "
                         f"{one.why}")  # fmt: skip
            continue
        old = "; the pages were changed since" if one.old else ""
        lines.append(f"    {one.reader}, {one.on}, for {one.article_type}{old}: "
                     f"{len(one.holds)} proposed")  # fmt: skip
        gone = sum(times for _why, times in one.refused)
        if gone:
            whys = "; ".join(f"{times} {REASONS[why]}" for why, times in one.refused)
            lines.append(f"      {gone} of its entries not taken: {whys}")
    return lines


def _detail(rule: Rule) -> list[str]:
    """The rule's value in a few words, and the person whose word it has."""
    said = value_said(rule.value)
    word = rule.word
    by = f"({word.by}, {word.on})" if word is not None and word.stands else ""
    return [one for one in (cut(said, SHOWN) if said else "", by) if one]


def value_said(value: object) -> str:
    """A rule's value as a line says it."""
    said = ""
    if isinstance(value, bool):
        said = "yes" if value else "no"
    elif isinstance(value, list):
        said = ", ".join(map(str, value))
    elif isinstance(value, dict):
        # A statement's pattern is for a program; of the style, its name and whether it numbers.
        numbered = {True: "numbered", False: "not numbered"}.get(value.get("numbered"))
        said = journal_blocks.said(value) or ", ".join(
            str(one) for one in (value.get("style_name"), numbered) if one)  # fmt: skip
    elif value is not None:
        said = str(value)
    return said
