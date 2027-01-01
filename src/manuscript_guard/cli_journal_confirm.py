"""`journal --confirm`, `--no-rule` and `--take-out`: a person's word on one rule of the target
journal's, or, at a terminal, on each that nobody has confirmed, one at a time: those the profile
states, then those a model proposed.

There is no "all". Each rule is shown with its sentence and the lines around it on the journal's
page, and each yes is written before the next is asked. An agent is never the one to answer: the
hooks put the command to the person (`hooks._approves`), and one that is not at a terminal has to
name its rule.
"""

from __future__ import annotations

import argparse
from collections.abc import Sequence
from dataclasses import dataclass

from manuscript_guard import journal_blocks, journal_confirm, journal_told
from manuscript_guard.contracts.project import Project
from manuscript_guard.findings import cut
from manuscript_guard.journal_confirm import MANUAL, NotSaid, Said
from manuscript_guard.journal_rules import (
    CONFIRMED,
    NONE,
    UNCONFIRMED,
    Place,
    Proposed,
    Read,
    Rule,
    read,
)
from manuscript_guard.journal_told import Told
from manuscript_guard.text.shown import printable

ACTS = ("confirm", "no_rule", "take_out")
#: What `--confirm` with no rule stands for. It is a word, so that an empty value, a variable that
#: holds nothing, is refused as no rule, and a front end can name the one that asks at a terminal.
EACH = "each"
#: The most of a page's line that is shown at a terminal, and the most of the line the words are on
#: that is shown on either side of them. The words and the rule are shown whole: the person says yes
#: to them.
SHOWN, BESIDE = 300, 150
#: Where a line of the page is cut.
CUT = "\N{HORIZONTAL ELLIPSIS}"
YES, STOP = ("y", "yes"), ("q", "quit")


def asked(args: argparse.Namespace) -> str | None:
    """Which of the three the command asks for, where it asks for one."""
    return next((one for one in ACTS if getattr(args, one) is not None), None)


def not_together(args: argparse.Namespace) -> str | None:
    """What is wrong with the options of these three as given, or None."""
    act = asked(args)
    drops = act == "take_out" and args.take_out == MANUAL
    if args.value and act != "confirm" and not drops:
        return "--value goes with --confirm <rule>, or with --take-out manual"
    if args.quote is not None and act not in ("confirm", "no_rule"):
        return "--quote goes with --confirm <rule> or --no-rule <rule>"
    if args.as_ is not None and act not in ("confirm", "no_rule"):
        return "--as goes with --confirm or --no-rule <rule>"
    if args.agreed is not None and act != "confirm" and not args.propose:
        return "--agreed goes with --confirm <rule>, or with --propose --yes"
    if act in ("confirm", "no_rule") and args.as_ is None:
        return "say who read the journal's page, with --as <name>"
    if act == "confirm" and args.confirm == EACH:
        given = [name for name, held in (("--value", args.value), ("--quote", args.quote),
                                         ("--agreed", args.agreed), ("--json", args.json))
                 if held]  # fmt: skip
        if given:
            return f"{given[0]} is for one rule: name it, --confirm <rule>"
    if act == "confirm" and args.confirm == MANUAL:
        if len(args.value) != 1 or args.quote is None:
            return "--confirm manual takes the rule in your words, one --value, and the --quote"
        if args.agreed is not None:
            return "--agreed is for a rule of the list, and not for manual"
    if drops and len(args.value) != 1:
        return "--take-out manual takes the rule's words, one --value, as the profile has them"
    return None


def act(project: Project, args: argparse.Namespace, told: Told) -> int:
    """Do what the command asks. The exit status."""
    slug = project.target_journal
    if not slug:
        return told.refused(
            journal_told.NO_JOURNAL,
            "a rule is the target journal's: set target_journal in paper.yaml",
        )
    try:
        if args.confirm == EACH:
            return _one_at_a_time(project, str(slug), args.as_, told)
        done = _done(project, str(slug), args)
    except NotSaid as exc:
        return told.refused(exc.code, printable(str(exc)))
    if done.written:
        told.wrote.append(("profile", done.path))
    for line in _said(project, done):
        print(printable(line))
    return 0


def _done(project: Project, slug: str, args: argparse.Namespace) -> Said:
    if args.take_out is not None:
        if args.take_out == MANUAL:
            return journal_confirm.drop_manual(project, slug, args.value[0])
        return journal_confirm.take_out(project, slug, args.take_out)
    if args.no_rule is not None:
        return journal_confirm.none(project, slug, args.no_rule, args.as_, args.quote)
    if args.confirm == MANUAL:
        journal_confirm.a_person(args.as_)
        return journal_confirm.add_manual(project, slug, args.value[0], args.quote)
    return journal_confirm.confirm(project, slug, args.confirm, args.as_, args.value, args.quote,
                                   args.agreed)  # fmt: skip


def _said(project: Project, done: Said) -> list[str]:
    """What was done, a line to a thing."""
    from manuscript_guard.cli_journal import value_said

    word, value = done.word, value_said(done.value)
    where = done.path.relative_to(project.root).as_posix()
    whole = journal_blocks.NAMED.get(done.key)
    named = f"{done.key}, {whole}" if whole else done.key
    if done.key == MANUAL and done.value is None:
        return [f"{where}: took out of `manual`: {done.was}"]
    if done.key == MANUAL:
        lines = [f"{where}: `manual` has: {value}" + ("" if done.written else ", as before")]
        return [*lines, "No name is kept with it: the corresponding author signs off the rules "
                        "under `manual` together."]  # fmt: skip
    if word is None:
        lines = [f"{where}: {named} is open: "
                 + ("nobody has said anything of it" if done.written else "it was already")]
    elif done.state == NONE:
        lines = [f"{where}: {named}: none on the journal's pages, says {word.by}, {word.on}"]
    else:
        lines = [f"{where}: {f'{named} {value}'.rstrip()}, confirmed by {word.by}, {word.on}"]
    if not done.written and word is not None:
        lines[0] += "; nothing written, since it says so already"
    if done.quote:
        lines.append(f'  "{done.quote}"')
    if done.was is not None:
        # A statement is said by its name: its pattern is for a program.
        lines.append(f"  in place of {value_said(done.was) or 'the one it had'}"
                     if done.state == CONFIRMED
                     else f"  taken out: {value_said(done.was) or done.key}")  # fmt: skip
    return lines


# ----------------------------------------------------------------------- one at a time


@dataclass(frozen=True)
class _Asked:
    """A rule that the person is asked about, as the profile states it or as a model proposed it."""

    key: str
    value: object
    quote: str
    digest: str
    places: tuple[Place, ...]
    times: int
    #: Whose it is: the profile's, or each model's with its day.
    whose: str
    says: str
    #: Of a rule that a model proposed, what the profile has of it, which a yes takes the place of.
    was: object = None
    #: What of it these words do not say, and a yes takes out.
    left_out: tuple[str, ...] = ()

    @property
    def name(self) -> tuple[str, str]:
        """The rule it is. Of `manual` there are as many as the page has."""
        return self.key, str(self.value) if self.key == MANUAL else ""


def _stated(found: Read) -> list[_Asked]:
    return [_Asked(one.key, one.value, one.quote or "", one.digest or "", one.places, one.times,
                   "", "The profile: ")
            for one in found.rules if one.state == UNCONFIRMED]  # fmt: skip


def _offered(found: Read) -> list[_Asked]:
    """What models propose of each rule that is still nobody's word, and for `manual`."""
    every: list[tuple[Rule | None, Proposed]] = [
        *((rule, one) for rule in found.rules for one in rule.proposals),
        *((None, one) for one in found.for_manual)]  # fmt: skip
    return [_Asked(rule.key if rule else MANUAL, one.proposal.held.value, one.proposal.held.quote,
                   one.proposal.held.digest, one.places, one.times,
                   ", proposed by " + proposed_by(one), "Proposed: ",
                   rule.value if rule else None, one.proposal.held.left_out)
            for rule, one in every]  # fmt: skip


def proposed_by(one: Proposed) -> str:
    """Each model that proposes it, with its day, the type of article it was asked for, and whether
    the pages were changed since. Another type's limit is the mistake a person is to see."""
    said = [f"{held.reader}, {held.on}, for {held.article_type}"
            + ("; the pages were changed since" if held.old else "")
            for held in one.proposal.readings]  # fmt: skip
    return " and ".join(dict.fromkeys(said))


def _one_at_a_time(project: Project, slug: str, person: str, told: Told) -> int:
    """Ask the person at the terminal about each rule that nobody has confirmed."""
    name = journal_confirm.a_person(person)
    yes, rules = 0, 0
    for part in (_stated, _offered):  # the second is what is left once the first is answered
        asked = part(_known(project, slug))
        rules += len({one.name for one in asked})
        said, goes_on = _ask_each(project, slug, name, asked, told)
        yes += said
        if not goes_on:
            break
    if not rules:
        print(f"every rule of {slug} that a person is asked about is confirmed")
        return 0
    print(f"\n{yes} of {rules} confirmed by {printable(name)}. One that is wrong is put "
          "right with --confirm <rule> --value <value> --quote <words>, or taken out with "
          "--take-out <rule>; one the pages do not have is said with "
          "--no-rule <rule>.")  # fmt: skip
    return 0


def _known(project: Project, slug: str) -> Read:
    profile = journal_told.profile_of(project, slug)
    if profile is None or profile.held is None:
        why = f": {profile.why}" if profile is not None else ""
        raise NotSaid(journal_told.PROFILE, f"the rules of {slug} cannot be read{why}")
    return read(project, slug, profile.held)


def _ask_each(project: Project, slug: str, name: str, asked: Sequence[_Asked],
              told: Told) -> tuple[int, bool]:  # fmt: skip
    """Ask about each in turn. How many were confirmed, and whether the person goes on."""
    from manuscript_guard.deposit.remote.command import ask_at_terminal

    settled: set[tuple[str, str]] = set()
    for at, one in enumerate(asked, 1):
        if one.name in settled:
            continue
        print("\n" + "\n".join(printable(line) for line in _shown(one, at, len(asked))))
        if not one.times:
            print("  Not asked: its words are on no page of the journal's that is stored here. "
                  "Give it the page's, with --quote.")  # fmt: skip
            continue
        answer = ask_at_terminal("Is this the journal's rule for this paper? [y/N, q to stop] ")
        if answer is None:
            raise NotSaid(journal_told.OPTIONS, "nobody is at a terminal to be asked; name the "
                                                "rule, --confirm <rule>")  # fmt: skip
        if answer.strip().casefold() in STOP:
            return len(settled), False
        if answer.strip().casefold() not in YES:
            continue
        try:
            if one.key == MANUAL:
                done = journal_confirm.add_manual(project, slug, str(one.value), one.quote)
            else:
                done = journal_confirm.confirm(project, slug, one.key, name, agreed=one.digest)
        except NotSaid as exc:
            print(f"  not confirmed: {printable(str(exc))}")
            continue
        settled.add(one.name)
        if done.written and not told.wrote:
            told.wrote.append(("profile", done.path))
    return len(settled), True


def _shown(one: _Asked, at: int, of: int) -> list[str]:
    """The rule, what it would take the place of, and the first place its words stand, with the
    page's lines around them."""
    lines = [f"{at} of {of}: {one.key}{one.whose}", *_valued(one.says, one.value)]
    if one.was is not None and one.was != one.value:
        lines += _valued("In place of: ", one.was)
    if one.left_out:
        lines.append(f"  A yes takes out {', '.join(one.left_out)}, which these words do not say")
    if not one.quote:
        return [*lines, "  It has no words"]
    lines.append('  Its words: "' + cut(" ".join(one.quote.split())) + '"')
    if not one.places:
        return lines
    place = one.places[0]
    lines.append(f"  The page, {place.page.path.name}, line {place.line}:")
    lines += [f"    {mark} " + line for mark, line in _lines(place) if line.strip()]
    if one.times > 1:
        lines.append(f"  The same words stand {one.times} times on the journal's pages.")
    return lines


def _valued(what: str, value: object) -> list[str]:
    """A rule's value, whole."""
    from manuscript_guard.cli_journal import value_said

    said, pattern = value_said(value), None
    if isinstance(value, dict):
        # What is asked of a statement is in its `why`.
        said = "; ".join(filter(None, (said, str(value.get("why") or ""))))
        pattern = value.get("pattern") or value.get("heading")
    lines = ["  " + what + cut(said)]
    return [*lines, "  The paper is searched for: " + cut(str(pattern))] if pattern else lines


def _lines(place: Place) -> list[tuple[str, str]]:
    """The page's lines around the words, those the words are on marked and cut beside them."""
    before, after = place.before.split("\n"), place.after.split("\n")
    held = (before[-1] + place.words + after[0]).split("\n")
    opens, closes = [0] * len(held), [len(line) for line in held]
    opens[0], closes[-1] = len(before[-1]), closes[-1] - len(after[0])
    return [*((" ", _window(line, 0, SHOWN)) for line in before[:-1]),
            *((">", _window(line, max(0, first - BESIDE), last + BESIDE))
              for line, first, last in zip(held, opens, closes, strict=True)),
            *((" ", _window(line, 0, SHOWN)) for line in after[1:])]  # fmt: skip


def _window(line: str, first: int, last: int) -> str:
    """The line from `first` to `last`, with a mark at each end where it goes on."""
    return (CUT if first else "") + cut(line, last, first) + (CUT if last < len(line) else "")


__all__ = ["act", "asked", "not_together", "proposed_by"]
