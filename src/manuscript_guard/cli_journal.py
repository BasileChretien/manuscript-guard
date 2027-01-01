"""What `journal` does beside `cli_setup`'s: a profile begun with no rule in it (`--begin`), a
further page of the instructions added (`--add`), and what is known of each rule, said in lines.
"""

from __future__ import annotations

import argparse
from pathlib import Path

from manuscript_guard import cli_journal_confirm, journal_pages, journal_told
from manuscript_guard.contracts.project import Project
from manuscript_guard.findings import cut
from manuscript_guard.gates.journal_quotes import AnotherPageStored, PageRefused
from manuscript_guard.journal_rules import CONFIRMED, OPEN, Rule, read
from manuscript_guard.journal_told import Told
from manuscript_guard.literature.sources import UnreadableSource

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
    acts = bool(cli_journal_confirm.asked(args))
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
        return "--json goes with --begin, --add, --store or a rule, or alone"
    return cli_journal_confirm.not_together(args)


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
    rules = read(project, profile.slug, profile.held).rules
    asked = [rule for rule in rules if rule.asked and rule.state != OPEN]
    stated = [rule for rule in rules if rule.value is not None]
    confirmed = sum(rule.state == CONFIRMED for rule in asked)
    print(f"\n{profile.slug} states {len(stated)} rule(s), {confirmed} of them confirmed by a "
          "person")  # fmt: skip
    for rule in asked:
        print("  ".join(("", f"{rule.state:<11}", rule.key, *_detail(rule))).rstrip())
    beside = [rule.key for rule in rules if not rule.asked]
    if beside:
        print(f"  not asked about: {', '.join(beside)}")
    still = [rule.key for rule in rules if rule.asked and rule.state == OPEN]
    if still:
        print(f"  nobody has said anything of: {', '.join(still)}")
    return 0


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
        said = ", ".join(str(one) for one in (value.get("style_name"), numbered) if one)
    elif value is not None:
        said = str(value)
    return said
