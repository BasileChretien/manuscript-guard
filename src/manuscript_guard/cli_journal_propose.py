"""`journal --propose`: a model reads the journal's stored pages for one type of article, and what
it says of each rule is kept for a person to confirm.

It says what would be sent, and to whom, before it asks. The yes is the person's: typed at a
terminal, or `--yes`, with `--agreed` where a front end showed them what `--dry-run --json` gave, so
that nothing else is sent. An agent is never the one to give it (`hooks`).
"""

from __future__ import annotations

import argparse

from manuscript_guard import journal_told
from manuscript_guard.contracts.project import PAPER_FILE, Project
from manuscript_guard.journal_confirm import NotSaid
from manuscript_guard.journal_told import Told
from manuscript_guard.text.shown import printable


def not_together(args: argparse.Namespace) -> str | None:
    """What is wrong with the options of `--propose` as given, or None."""
    given = [name for name, held in (("--model", args.model), ("--article-type", args.article_type),
                                     ("--dry-run", args.dry_run), ("--yes", args.yes))
             if held not in (None, False)]  # fmt: skip
    if not args.propose:
        return f"{given[0]} goes with --propose" if given else None
    if args.model is None:
        return "--propose needs the --model that reads the pages, as provider/model"
    if args.article_type is None:
        return ("--propose needs the --article-type, in the words of the page: a page gives each "
                "type rules of its own")  # fmt: skip
    if args.dry_run and (args.yes or args.agreed is not None):
        return "--dry-run sends nothing, so it takes no --yes and no --agreed"
    if args.agreed is not None and not args.yes:
        return "--agreed says what a yes was given to: give it with --yes"
    for name in ("value", "quote", "as_"):
        if getattr(args, name):
            return f"--{name.rstrip('_')} is for a rule that a person confirms, not for --propose"
    return None


def act(project: Project, args: argparse.Namespace, told: Told) -> int:
    """Say what would be asked, and with a yes ask it. The exit status."""
    from manuscript_guard.panel import journal
    from manuscript_guard.panel.prompt import leads_out

    slug = project.target_journal
    if not slug:
        return told.refused(journal_told.NO_JOURNAL, "the pages are the target journal's: set "
                            "target_journal in paper.yaml")  # fmt: skip
    if (args.json or args.agreed is not None) and leads_out(project, ("build",)) is not None:
        # What is sent is written there before anybody says yes, and a front end's person did not
        # read paper.yaml.
        return told.refused(
            journal_told.REFUSED,
            f"`paths.build` in {PAPER_FILE} is outside the paper's folder, or is reached by a link "
            "that leads out of it. Where a front end asks the person, what would be sent is "
            "written in the paper's own folder only",
        )
    try:
        one = journal.ask(project, str(slug), args.model, args.article_type)
        if args.dry_run:
            return _dry_run(one, args, told)
        return _asked(one, args, told)
    except NotSaid as exc:
        return told.refused(exc.code, printable(str(exc)))


def _say(one) -> None:
    from manuscript_guard.panel.journal import describe

    print("\n".join(printable(line) for line in describe(one)))


def _dry_run(one, args: argparse.Namespace, told: Told) -> int:
    from manuscript_guard.panel.journal import sending, write_dry_run

    if args.json:
        told.says = sending(one)
        return 0
    _say(one)
    _body, text = write_dry_run(one)
    if one.on_file is not None:
        print(f"\nIt would not be sent: {_on_file(one)}")
    for why in one.stops:
        print(f"\nIt would not be sent: {printable(why)}")
    print(f"\nNothing was sent. To read it all, open {_shown(one, text)}.")
    return 0


def _asked(one, args: argparse.Namespace, told: Told) -> int:
    from manuscript_guard.panel import journal_run
    from manuscript_guard.panel.commands import waiting_line

    _say(one)
    print()
    if one.on_file is not None:
        print(f"Nothing was sent: {_on_file(one)}")
        return 0
    if one.stops:
        raise NotSaid(journal_told.NOT_SENT, f"nothing was sent. {' '.join(one.stops)}")
    if args.agreed is not None and args.agreed != one.fingerprint:
        raise NotSaid(
            journal_told.NOT_SENT,
            "nothing was sent. What would be sent is not what was agreed to: a page, the model or "
            f"{PAPER_FILE} has changed since. Ask --dry-run --json again, and show the person what "
            "it says now",
        )
    key = journal_run.key_of(one)
    if not args.yes:
        _ask_the_person(one)
    kept = journal_run.propose(
        one, key=key, waiting=lambda so_far, most: print(
            f"  {one.model.reader}  {waiting_line(so_far, most)}", flush=True))  # fmt: skip
    told.wrote.append(("reading", kept))
    _tell(one, kept)
    return 0


def _ask_the_person(one) -> None:
    """Take nothing but the word yes, typed at a terminal. Raises NotSaid for anything else."""
    from manuscript_guard.panel.commands import interactive

    where = one.model.provider.host
    if not interactive():
        raise NotSaid(journal_told.NOT_SENT, f"nothing was sent. This asks {where}, which needs a "
                      "person's yes: run it in a terminal to be asked, or add --yes")  # fmt: skip
    try:
        typed = input(f"Send this to {where}? Type yes to send: ")
    except (EOFError, KeyboardInterrupt):
        typed = ""
    if typed.strip().lower() != "yes":
        raise NotSaid(journal_told.NOT_SENT, "nothing was sent")


def _shown(one, path) -> str:
    return path.relative_to(one.project.root).as_posix() if path.is_relative_to(
        one.project.root) else path.as_posix()  # fmt: skip


def _on_file(one) -> str:
    return (f"{_shown(one, one.on_file)} holds the answer to this very request. Delete it to ask "
            "again")  # fmt: skip


def _tell(one, kept) -> None:
    """What the model said, as `journal` lists it, and what a person does with it."""
    from manuscript_guard.cli_journal import readings_said
    from manuscript_guard.journal_proposals import readings

    found = [held for held in readings(one.project, one.slug, one.profile.path, one.profile.pages)
             if held.path == kept]  # fmt: skip
    print(f"kept {_shown(one, kept)}")
    for line in readings_said(one.project, found):
        print(printable(line))
    print("Nothing of it is in the journal's profile, and the paper is held to none of it. "
          "`manuscript-guard journal` lists it. A person who has read the page confirms each rule "
          "that is right: `manuscript-guard journal --confirm --as <name>` asks about them one at "
          "a time.")  # fmt: skip


__all__ = ["act", "not_together"]
