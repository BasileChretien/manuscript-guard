"""A person's word on one rule of the target journal's profile: `journal --confirm`, `--no-rule`,
and `--take-out`, which leaves the rule open again.

`confirm` writes the rule's value, its words and who confirmed it, in one replacement of the file.
What is not given is as the profile has it, so that the rule an agent filled is confirmed by its
name alone. It is held first to what G4 would say of it: the words are on a page of the journal's
that is stored here, and the number, or each format of a file, is in them. They are three words at
the least, since "250" stands on a page wherever a number does. That the words are the rule for
this paper is what the person says, and nothing here can tell.

`none` says that the pages have no such rule, and is held to the pages as they are stored. The rule
the profile states goes with it, since nobody can say both. It is said of a whole block too, the
boxes, the graphical abstract or the figures' files (`journal_blocks`), where the profile states no
rule of it, and no longer stands once a rule of the block is given.

Any person who gives a name may say either (Basile, 2027-01-01), and a model's name is refused, as
for every signature (`signatures`). A program that showed the person a rule gives the digest it had
(`agreed`), and nothing is confirmed in its place where the rule has changed since.

A rule that a model proposed (`journal_proposals`) is confirmed by that digest too, or by its name
where the profile states none and one value alone is proposed. Its value and its words then go into
the profile as the person's own.
"""

from __future__ import annotations

import itertools
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from datetime import date
from pathlib import Path
from typing import TYPE_CHECKING

from manuscript_guard import journal_blocks, journal_pages, journal_write, paper_edit
from manuscript_guard.contracts._schema import load_schema, read_structured, validate
from manuscript_guard.contracts.project import Project
from manuscript_guard.gates.journal import profile_path
from manuscript_guard.gates.journal_quotes import (
    Page,
    _formats_unnamed,
    _inside,
    _numbers_of,
    _on_page,
    pages_of,
    says_number,
    stored_text,
)
from manuscript_guard.journal_form import STATEMENTS, headings_of, statement
from manuscript_guard.journal_rules import (
    ASKED,
    CONFIRMED,
    LIMITS,
    NONE,
    OPEN,
    REFERENCES,
    Word,
    _stated,
    looked_in,
    pages_digest,
    read,
    rule_digest,
    stated_by,
)
from manuscript_guard.journal_told import CHANGED, PERSON, PROFILE, REFUSED, RULE, VALUE, WORDS
from manuscript_guard.journal_write import MANUAL
from manuscript_guard.literature.sources import _letters_to_a_word
from manuscript_guard.signatures import names_a_model
from manuscript_guard.text_files import TextFiles

if TYPE_CHECKING:
    from manuscript_guard.journal_proposals import Held

#: The fewest words of the page a rule is confirmed with.
FEWEST = 3
#: A limit as a person types it: digits, a separator of thousands between them or not.
_NUMBER = re.compile(r"[0-9]{1,7}|[0-9]{1,3}(?:[,. '\u00a0\u2009\u202f\u2019][0-9]{3}){1,2}")
#: A word, or a number: "3,500" and "l'abstract" are one.
_RUN = re.compile(r"[^\W_]+(?:[.,'\u2019][^\W_]+)*")
_YES = {"yes": True, "true": True, "no": False, "false": False}
#: How a reference style is said to number, beside its name.
NUMBERED = {"numbered": True, "not-numbered": False}
#: The entry whose words G4 reads for the models on record (`gates/ai_use.py`).
_AI_USE = "use-of-ai"

#: What is wrong with words that `held` refuses.
TOO_FEW, NOT_THERE, NO_NUMBER, NO_FORMAT = "few-words", "not-on-page", "number", "format"

Pages = tuple[tuple[Page, "str | None"], ...]


class NotSaid(journal_pages.Refused):
    """Nothing was written: `code` says what of the rule is wrong (`journal_told`), for a program to
    put the message beside it."""

    def __init__(self, code: str, says: str, why: str | None = None) -> None:
        super().__init__(says)
        self.code = code
        #: Of words that are refused (`held`), what is wrong with them, in one word.
        self.why = why


@dataclass(frozen=True)
class Said:
    """What the profile says of a rule once a command is done, and what it said before."""

    path: Path
    key: str
    #: `confirmed`, `none` or `open`; None for a rule under `manual:`, which has no state.
    state: str | None
    value: object
    quote: str | None
    word: Word | None
    written: bool
    #: The value that is there no longer, or that another took the place of.
    was: object = None


@dataclass(frozen=True)
class _Profile:
    """The target journal's profile as it was read, to be written where it is still that."""

    path: Path
    files: TextFiles
    held: dict
    pages: Pages

    def value(self, key: str) -> object:
        return _stated(key, stated_by(self.held).get(key))

    def quote(self, key: str) -> str | None:
        return (self.held.get("quotes") or {}).get(key)


def _profile(project: Project, slug: str) -> _Profile:
    path = profile_path(project, slug)
    if path is None:
        raise NotSaid(PROFILE, f"there is no profile of {slug}: begin one with --begin")
    if not _inside(path, project.root):
        raise NotSaid(REFUSED, f"the profile of {slug} is outside the project, where nothing is "
                               "written: copy it into profiles/journals/")  # fmt: skip
    files = TextFiles.at([path], project.root)  # before anything of it is read
    held = read_structured(path)
    wrong = validate(held, "journal", path)
    if not wrong.ok or not isinstance(held, dict):
        raise NotSaid(PROFILE, "; ".join(str(finding.message) for finding in wrong.findings)
                      or "the profile holds no rules")  # fmt: skip
    return _Profile(path, files, held,
                    tuple((page, stored_text(page)) for page in pages_of(project, slug, held)))


# --------------------------------------------------------------------------- the three acts


def confirm(project: Project, slug: str, key: str, person: str, values: Sequence[str] = (),
            quote: str | None = None, agreed: str | None = None) -> Said:  # fmt: skip
    """Write the rule `key` with the value and the words given, or those it has, and that `person`
    confirmed them today. Raises NotSaid where they are not a rule's, or the profile cannot be
    written with every other byte kept; and a ContractError where it was changed meanwhile."""
    _asked(key)
    name, profile = a_person(person), _profile(project, slug)
    was, had = profile.value(key), profile.quote(key)
    offered = None
    if agreed is not None and (was is None or agreed != rule_digest(key, was, had)):
        offered = next((one for one in _offered(project, slug, profile, key)
                        if one.digest == agreed), None)  # fmt: skip
        if offered is None:
            raise NotSaid(CHANGED, f"{key} is not what it was when it was shown; read it again "
                                   "before you confirm it")  # fmt: skip
    elif agreed is None and was is None and not values and quote is None:
        offered = _the_one(key, _offered(project, slug, profile, key))
    as_it_is = (offered.value, offered.quote) if offered is not None else (was, had)
    value = value_of(key, values, stated_by(profile.held).get(key)) if values else as_it_is[0]
    if value is None:
        raise NotSaid(VALUE, f"the profile states no {key}: give what the page says with --value")
    said = _one_line(quote if quote is not None else as_it_is[1] or "")
    if not said:
        raise NotSaid(WORDS, f"{key} has no words of the page: give the sentence that states it "
                             "with --quote")  # fmt: skip
    _held(profile, key, value, said)
    digest = rule_digest(key, value, said)
    before = (profile.held.get("confirmed") or {}).get(key)
    if before and (before["by"], before["sha256"]) == (name, digest):
        return Said(profile.path, key, CONFIRMED, value, said,
                    Word(CONFIRMED, name, before["read_on"], True), False)  # fmt: skip
    day = date.today().isoformat()
    kept = had if " ".join((had or "").split()) == said else said
    _write(profile, project, lambda text: journal_write.with_rule(
        text, key, value=value, quote=kept,
        confirmed={"by": name, "read_on": day, "sha256": digest},
        read_at=_read_at(profile, key, said, day)))  # fmt: skip
    return Said(profile.path, key, CONFIRMED, value, said, Word(CONFIRMED, name, day, True), True,
                was if was != value else None)  # fmt: skip


def _read_at(profile: _Profile, key: str, said: str, day: str) -> dict[str, object] | None:
    """Where the words stand, for the rules of the figures' files, whose block says it of itself."""
    if journal_blocks.block_of(key) != journal_blocks.ARTWORK:
        return None
    page = next(page for page, text in profile.pages
                if page.holds(key) and text is not None and _on_page(text, said))  # fmt: skip
    return {"source_url": page.url or profile.held["source_url"], "read_on": page.read_on or day,
            "confirmed": True}  # fmt: skip


def _offered(project: Project, slug: str, profile: _Profile, key: str) -> list[Held]:
    """What models propose of the rule, as it is shown: nothing of one that a person settled."""
    rules = read(project, slug, profile.held).rules
    return [one.proposal.held for rule in rules if rule.key == key for one in rule.proposals]


def _the_one(key: str, offered: Sequence[Held]) -> Held | None:
    if len(offered) > 1:
        raise NotSaid(VALUE, f"{len(offered)} different rules are proposed for {key}: give the one "
                             "that you read on the page, with --value and --quote, or its sha256 "
                             "from --json, with --agreed")  # fmt: skip
    return offered[0] if offered else None


def none(project: Project, slug: str, key: str, person: str, quote: str | None = None) -> Said:
    """Write that `person` found no such rule on the pages of the journal, in the words of the page
    where it says so itself, and take out the rule the profile states. `key` may name a whole block
    (`journal_blocks.KEYS`) of which the profile states no rule. Raises as `confirm` does."""
    _asked(key, whole=True)
    name, profile = a_person(person), _profile(project, slug)
    _states_none(profile, key, "say it of each rule by its name, or take those out first")
    # A box goes with the page of its own that it may name, and the instructions are what is left.
    of_a_box = journal_blocks.block_of(key) == journal_blocks.BOXES
    place = "" if of_a_box else f"{key}." if key in journal_blocks.KEYS else key
    looked = looked_in(profile.pages, place)
    absent = [page for page, text in looked if text is None]
    if absent:
        raise NotSaid(REFUSED, f"{_names(project, absent)} is not stored here, so nobody can say "
                               "what it does not have: store the page with --store")  # fmt: skip
    said = _one_line(quote or "")
    if quote is not None:
        held(tuple(looked), profile.path, place, None, said)
    entry = {"by": name, "read_on": date.today().isoformat(),
             "page_sha256": str(pages_digest(looked, place)),
             **({"quote": said} if said else {})}  # fmt: skip
    was = profile.value(key)
    before = (profile.held.get("no_rule") or {}).get(key)
    word = Word(NONE, name, entry["read_on"], True)
    if was is None and before and {**before, "read_on": entry["read_on"]} == entry:
        word = replace(word, on=before["read_on"])
        return Said(profile.path, key, NONE, None, said or None, word, False)
    _write(profile, project, lambda text: journal_write.with_rule(text, key, no_rule=entry))
    return Said(profile.path, key, NONE, None, said or None, word, True, was)


def take_out(project: Project, slug: str, key: str) -> Said:
    """Take the rule out of the profile, with its words and what anybody said of it; of a whole
    block, what was said of it. Raises as `confirm` does."""
    _asked(key, whole=True)
    profile = _profile(project, slug)
    _states_none(profile, key, "take each out by its name")
    block, absent = journal_blocks.block_of(key), profile.held.get("no_rule") or {}
    if block in absent and key not in absent and profile.value(key) is None:
        raise NotSaid(REFUSED, f"{absent[block]['by']} said of {journal_blocks.NAMED[block]} as a "
                               f"whole that the pages have no rule of it: --take-out {block} "
                               "leaves each of its rules open")  # fmt: skip
    written = _write(profile, project, lambda text: journal_write.with_rule(text, key))
    return Said(profile.path, key, OPEN, None, None, None, written, profile.value(key))


def add_manual(project: Project, slug: str, rule: str, quote: str) -> Said:
    """Write a rule no check reads under `manual:`, in the person's words and with the page's. One
    that is there in the same words has its quote replaced. Raises as `confirm` does."""
    profile, rule, said = _profile(project, slug), _one_line(rule), _one_line(quote)
    if not rule:
        raise NotSaid(VALUE, "a rule under `manual` needs what it asks, in your words, with "
                             "--value")  # fmt: skip
    _held(profile, f"{MANUAL}: {rule}", None, said)
    had = _manual(profile, rule)
    if " ".join((had or "").split()) == said:
        return Said(profile.path, MANUAL, None, rule, said, None, False)
    _write(profile, project, lambda text: journal_write.with_manual(text, rule, said))
    return Said(profile.path, MANUAL, None, rule, said, None, True)


def drop_manual(project: Project, slug: str, rule: str) -> Said:
    """Take a rule out from under `manual:`. Raises as `confirm` does."""
    profile, rule = _profile(project, slug), _one_line(rule)
    if _manual(profile, rule) is None:
        named = [str(entry["rule"]) for entry in profile.held.get(MANUAL) or ()]
        raise NotSaid(VALUE, f"no rule under `manual` is {rule!r}: "
                      + (f"it has {'; '.join(named)}" if named else "it has none"))  # fmt: skip
    _write(profile, project, lambda text: journal_write.with_manual(text, rule, None))
    return Said(profile.path, MANUAL, None, None, None, None, True, rule)


def _manual(profile: _Profile, rule: str) -> str | None:
    return next((str(entry["quote"]) for entry in profile.held.get(MANUAL) or ()
                 if entry["rule"] == rule), None)  # fmt: skip


def _write(profile: _Profile, project: Project, edit: Callable[[str], str]) -> bool:
    """Put the profile edited in the place of the one that was read. Whether that changed it."""
    try:
        mark, text = paper_edit.read(profile.path)
        made = edit(text)
    except paper_edit.Refused as exc:
        # `paper_edit` is `set`'s, and says so.
        where = journal_pages._shown(profile.path, project)
        raise NotSaid(REFUSED, f"{where} was not written: "
                      + str(exc).replace("`set`", "`journal`")) from None  # fmt: skip
    if made == text:
        return False
    profile.files.writable([profile.path])
    profile.files.write({profile.path: (mark + made).encode("utf-8")})
    return True


# -------------------------------------------------------------------------- what is given


def _states_none(profile: _Profile, key: str, instead: str) -> None:
    """Refuse a word on a whole block of which the profile states a rule."""
    there = [one for one in stated_by(profile.held) if journal_blocks.block_of(one) == key]
    if there:
        raise NotSaid(RULE, f"the profile states {', '.join(there)}: {instead}")


def _asked(key: str, whole: bool = False) -> None:
    if key in ASKED or (whole and key in journal_blocks.KEYS):
        return
    raise NotSaid(RULE, f"{key!r} is not a rule this command writes, which are "
                        f"{', '.join(ASKED)}, and manual for a rule no check reads. Another rule "
                        "of the profile is written in its file")  # fmt: skip


def a_person(typed: str) -> str:
    """The name as it is kept. Raises NotSaid where it names nobody, or a model."""
    name = _one_line(typed, PERSON)
    if not name:
        raise NotSaid(PERSON, "--as names nobody: give the name of the person who read the page")
    if names_a_model(name):
        raise NotSaid(PERSON, f"{name} is a model's name, and only a person can say that a rule is "
                              "the journal's")  # fmt: skip
    return name


def _one_line(typed: str, code: str = VALUE) -> str:
    """What was typed or copied, on one line: its line breaks and its spaces are one space each."""
    said = " ".join(typed.split())
    if (wrong := paper_edit._NOT_ON_A_LINE.search(said)) is not None:
        raise NotSaid(code, f"what is given holds the character U+{ord(wrong[0]):04X}, which a "
                            "line of text cannot; take it out")  # fmt: skip
    return said


def _held(profile: _Profile, key: str, value: object, said: str) -> None:
    held(profile.pages, profile.path, key, value, said)


def held(pages: Pages, path: Path, key: str, value: object, said: str) -> None:
    """Refuse words that are too few, that are on no page they would be held to, or that do not say
    the number or the format of `value`. `path` is the profile's, which the message of one names."""
    count = _count(said)
    if count < FEWEST:
        raise NotSaid(WORDS, f'"{said}" is {count} word(s), which stand on a page wherever they '
                             f"are used: give the words around them too, {FEWEST} at the "
                             "least", TOO_FEW)  # fmt: skip
    looked = [(page, text) for page, text in pages if page.holds(key)]
    if not any(text is not None and _on_page(text, said) for _page, text in looked):
        absent = sum(text is None for _page, text in looked)
        raise NotSaid(WORDS, f'"{said}" is on none of the stored pages of the journal'
                      + (f", and {absent} of its pages cannot be read here: store it again with "
                         "--store" if absent else ": copy the words as the page writes "
                         "them"), NOT_THERE)  # fmt: skip
    for named, number in _numbers_of(key, value):
        if not says_number(key, said, number):
            raise NotSaid(WORDS, f'{named} is {number}, and "{said}" does not say {number}: give '
                                 "the words that state it, or the number they state",
                          NO_NUMBER)  # fmt: skip
    for finding in _formats_unnamed({key: said}, {key: value}, path):
        raise NotSaid(WORDS, str(finding.message), NO_FORMAT)


def _count(said: str) -> int:
    """How many words a quote has. A number is one. Of a script that puts no space between its words
    (`literature.sources.UNSPACED`) each letter counts, which is more than its words are: a short
    sentence of one is not to be refused for the way it is written."""
    found = 0
    for piece in _RUN.findall(said):
        for unspaced, letters in itertools.groupby(piece, lambda one: _letters_to_a_word(one) > 0):
            found += len(list(letters)) if unspaced else 1
    return found


# ---------------------------------------------------------------------- a value as typed


def value_of(key: str, typed: Sequence[str], was: object = None) -> object:
    """What `--value` gives the rule, once for each entry of a list. `was` is the rule as the
    profile states it: a statement keeps its own fields, and a style whether it numbers."""
    given = [one for one in map(_one_line, typed) if one]
    if not given:
        raise NotSaid(VALUE, f"{key} is given no value")
    if journal_blocks.block_of(key) is not None:
        try:
            return journal_blocks.value_of(key, given, was)
        except journal_blocks.Wrong as exc:
            raise NotSaid(VALUE, str(exc)) from None
    block, _dot, name = key.partition(".")
    if key == REFERENCES:
        return _style(given, _stated(key, was))
    if block == "submission" or key in ("reporting_guidelines", "structure.required_sections",
                                        "structure.abstract_headings"):  # fmt: skip
        return _list(key, given)
    if len(given) > 1:
        raise NotSaid(VALUE, f"{key} takes one --value, and {len(given)} were given")
    (one,) = given
    if block == "limits" and name in LIMITS:
        return _limit(key, name, one)
    if key == "structure.abstract_structured":
        if one.casefold() not in _YES:
            raise NotSaid(VALUE, f"{key} is yes or no, and not {one!r}")
        return _YES[one.casefold()]
    if block == "required_statements":
        return _statement(name, one, was)
    if key in ("english_variant", "blinding"):
        return _one_of(key, one, load_schema("journal")["properties"][key]["enum"])
    return one


def _limit(key: str, name: str, typed: str) -> int:
    least = load_schema("journal")["properties"]["limits"]["properties"][name]["minimum"]
    number = int(re.sub(r"[^0-9]", "", typed)) if _NUMBER.fullmatch(typed) else -1
    if number < least:
        raise NotSaid(VALUE, f"{key} is a whole number from {least}, and {typed!r} is not")
    return number


def _one_of(key: str, typed: str, takes: Sequence[str]) -> str:
    found = next((one for one in takes if one.casefold() == typed.casefold()), None)
    if found is None:
        raise NotSaid(VALUE, f"{key} is one of {', '.join(takes)}, and {typed!r} is not")
    return found


def _list(key: str, typed: Sequence[str]) -> list[str]:
    if key == "submission.main_document":
        kinds = load_schema("journal")["properties"]["submission"]["properties"]["main_document"]
        typed = [_one_of(key, one.lstrip("."), kinds["items"]["enum"]) for one in typed]
    names = [one.casefold() for one in typed]
    twice = next((one for one in typed if names.count(one.casefold()) > 1), None)
    if twice is not None:
        raise NotSaid(VALUE, f"{key} is given {twice!r} twice")
    return list(typed)


def _style(typed: Sequence[str], was: object) -> dict[str, object]:
    """The style's name, whether it numbers, or both. The one that is not typed is as the profile
    has it (`was`), but that another style numbers is nothing of this one's."""
    said = [one for one in typed if one.casefold() in NUMBERED]
    names = [one for one in typed if one.casefold() not in NUMBERED]
    if len(said) > 1 or len(names) > 1:
        raise NotSaid(VALUE, "references takes the style's name, once, and whether it numbers, "
                             f"{' or '.join(NUMBERED)}")  # fmt: skip
    style: dict[str, object] = {**({"style_name": names[0]} if names else {}),
                                **({"numbered": NUMBERED[said[0].casefold()]} if said else {})}
    return style_over(style, was)  # fmt: skip


def style_over(said: dict[str, object], was: object) -> dict[str, object]:
    """What is said of the style, with what the profile has of the same style beside it."""
    had = dict(was) if isinstance(was, dict) else {}
    name = said.get("style_name")
    if name and str(had.get("style_name") or name).casefold() != str(name).casefold():
        had = {}
    return {**had, **said}


def _statement(name: str, typed: str, was: object) -> dict[str, str]:
    """The statement asked for under the heading typed, or one of several joined by " or "."""
    headings = headings_of(typed)
    if name not in STATEMENTS or not headings:  # pragma: no cover - `_asked` and `_value` hold it
        raise NotSaid(VALUE, f"{typed!r} is no heading")
    kept = was if isinstance(was, dict) else {"kind": "ai_use"} if name == _AI_USE else {}
    return {**kept, **statement(name, headings)}


def _names(project: Project, pages: Sequence[Page]) -> str:
    return " and ".join(journal_pages._shown(page.path, project) for page in pages)


__all__ = ["FEWEST", "MANUAL", "NUMBERED", "NotSaid", "Said", "a_person", "add_manual",
           "confirm", "drop_manual", "none", "style_over", "take_out"]  # fmt: skip
