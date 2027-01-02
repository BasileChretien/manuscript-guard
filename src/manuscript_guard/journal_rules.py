"""What is known of each rule of a journal's profile, and who said so.

A rule can be in the profile with its words on the page and still be wrong: the limit of another
type of article, say. G4 holds what a program can, that the words are on the page and the number in
them. Whether they are the rule for this paper is a person's to say, and the profile keeps who did,
under `confirmed:`, beside `quotes:`. It keeps as well who looked for a rule and found that the
pages have none, under `no_rule:`.

There is a closed list of the rules a person is asked about (`ASKED`). Each is in one state:

* `confirmed`: it is in the profile, and a named person confirmed this value with these words;
* `unconfirmed`: it is in the profile, and nobody did, or it was changed since;
* `proposed`: it is not in the profile, and a model proposed it from the pages;
* `none`: a named person says that the pages have no such rule;
* `open`: nobody has said anything of it, or the pages were changed since.

So what is confirmed is held to a digest of the value and the words (`rule_digest`), and what is
said not to be there to one of the pages (`pages_digest`). A rule the profile states beside the
list, a statement or a box of another name, has no state here. That the pages have no rule may be
said of a whole block too, the boxes, the graphical abstract or the figures' files
(`journal_blocks`), and is then said of each of its rules that the profile does not state.

What a model proposed is in no profile (`journal_proposals`). It is given beside a rule that no
person has settled, which is one that is open or unconfirmed.

Nothing here writes: `journal --json` shows it (`journal_told`), `journal --confirm` writes a
person's word (`journal_confirm`), and G4 names the rules nobody confirmed
(`gates/journal_confirmed.py`).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

from manuscript_guard import journal_blocks
from manuscript_guard.contracts.project import Project
from manuscript_guard.findings import cut
from manuscript_guard.gates.journal_quotes import (
    Page,
    artwork_of,
    page_digest,
    pages_of,
    rules_of,
    standing,
    stored_text,
)
from manuscript_guard.journal_form import STATEMENTS
from manuscript_guard.literature.sources import _EQUIVALENT, _WIDE
from manuscript_guard.sign_offs import digest_of

if TYPE_CHECKING:
    from manuscript_guard.journal_proposals import Proposal, Reading

CONFIRMED, UNCONFIRMED, NONE, OPEN = "confirmed", "unconfirmed", "none", "open"
PROPOSED = "proposed"
STATES = (CONFIRMED, UNCONFIRMED, PROPOSED, NONE, OPEN)

#: The rules a person is asked about, by the key each is filed under, in the order a page of
#: instructions usually gives them.
LIMITS = ("abstract_words", "main_text_words", "total_words", "title_characters", "references",
          "figures", "tables", "display_items", "keywords", "authors")  # fmt: skip
REFERENCES = "references"
ASKED: tuple[str, ...] = (
    *(f"limits.{name}" for name in LIMITS),
    "structure.required_sections",
    "structure.abstract_structured",
    "structure.abstract_headings",
    "structure.abstract_title",
    *(f"required_statements.{name}" for name in STATEMENTS),
    REFERENCES,
    "submission.main_document",
    "english_variant",
    "blinding",
    "reporting_guidelines",
    *(key for keys in journal_blocks.KEYS.values() for key in keys),
)
#: Of `references:`, what a journal's page says of its style: its name, and whether it numbers. The
#: file of the style and the heading of the list are chosen for the build.
STYLE = ("style_name", "numbered")

#: Of `data_availability:`, which `quotes:` has no key for, where it was read, which is no rule.
_SHARING_READ = ("source", "retrieved_on")

#: What `normalise` reads each character as, where that is not itself.
_FOLD = {**{chr(wide): chr(plain) for wide, plain in _WIDE.items()}, **_EQUIVALENT}
#: The most lines given before the words and after them, and the most characters.
AROUND_LINES = 6
AROUND_CHARS = 600
#: The most places given of one rule's words; how many there are is counted beside them.
PLACES = 5


@dataclass(frozen=True)
class Place:
    """Where some words stand on a page: the lines they begin and end on, from 1; the words as the
    page writes them; and the page's own text on either side, from the start of a line and to the
    end of one unless it was cut at `AROUND_CHARS`, a key in it withheld (`findings.cut`). A cell
    of a table is a line of its own in a stored page, so that "250 characters" says nothing without
    what is before it."""

    page: Page
    line: int
    last_line: int
    before: str
    words: str
    after: str


@dataclass(frozen=True)
class Word:
    """What a named person said of a rule, `confirmed` or `none`, and whether it still holds."""

    says: str
    by: str
    on: str
    stands: bool
    #: The block it was said of as a whole (`journal_blocks.KEYS`), None for the rule alone.
    of: str | None = None


@dataclass(frozen=True)
class Proposed:
    """What a model proposed of a rule, and where its words stand on the page."""

    proposal: Proposal
    places: tuple[Place, ...]
    times: int


@dataclass(frozen=True)
class Rule:
    """A rule, as `journal --json` gives it."""

    key: str
    #: Whether a person is asked about it (`ASKED`); one that is not has no state.
    asked: bool
    state: str | None
    #: As the profile writes it, None where the profile does not state it.
    value: object
    #: Its words; where a person says there is no such rule, the pages' sentence that says so.
    quote: str | None
    places: tuple[Place, ...]
    times: int
    word: Word | None
    #: The digest of its value and its words, which is what a person confirms; None where the
    #: profile does not state it.
    digest: str | None = None
    #: What models propose of it, where no person has settled it: none that the profile states.
    proposals: tuple[Proposed, ...] = ()


@dataclass(frozen=True)
class Read:
    """A profile's pages, each with its stored text or None, its rules, those under `manual:` as
    rules with no state, the models' readings of the pages, and what these propose for
    `manual:`."""

    pages: tuple[tuple[Page, str | None], ...]
    rules: tuple[Rule, ...]
    manual: tuple[Rule, ...]
    readings: tuple[Reading, ...] = ()
    for_manual: tuple[Proposed, ...] = ()


def read(project: Project, slug: str, document: dict) -> Read:
    """What is known of each rule of the profile, one that its schema takes."""
    from manuscript_guard.gates.journal import profile_path
    from manuscript_guard.journal_proposals import proposals, readings
    from manuscript_guard.journal_write import MANUAL

    pages = tuple((page, stored_text(page)) for page in pages_of(project, slug, document))
    folded = [(page, _Folded(text)) for page, text in pages if text is not None]
    stated = {key: said for key, value in {**stated_by(document), **_unquoted(document)}.items()
              if (said := _stated(key, value)) is not None}  # fmt: skip
    keys = [*ASKED, *(key for key in stated if key not in ASKED)]
    path = profile_path(project, slug)
    kept = readings(project, slug, path, pages) if path is not None else []
    by = {key: [Proposed(one, *_places(folded, key, one.held.quote)) for one in found]
          for key, found in proposals(kept, stated).items()}  # fmt: skip
    rules = tuple(_with(_rule(key, stated.get(key), document, folded, pages), by.get(key, ()))
                  for key in keys)  # fmt: skip
    manual = tuple(
        Rule(str(entry["rule"]), False, None, None, str(entry["quote"]),
             *_places(folded, f"manual: {entry['rule']}", str(entry["quote"])), None)
        for entry in document.get("manual") or ()
    )  # fmt: skip
    there = {" ".join((one.quote or "").split()) for one in manual}
    return Read(pages, rules, manual, tuple(kept),
                tuple(one for one in by.get(MANUAL, ())
                      if one.proposal.held.quote not in there))  # fmt: skip


def _with(rule: Rule, proposed: Iterable[Proposed]) -> Rule:
    """The rule with what was proposed of it, unless a person has settled it."""
    if rule.state not in (UNCONFIRMED, OPEN):
        return rule
    other = tuple(one for one in proposed if one.proposal.held.digest != rule.digest)
    state = PROPOSED if rule.state == OPEN and other else rule.state
    return replace(rule, state=state, proposals=other)


def unconfirmed(document: dict) -> list[str]:
    """The rules of the profile that a person is asked about and nobody has confirmed as they are,
    in the order of `ASKED`. It reads no page."""
    held, rules = document.get("confirmed") or {}, stated_by(document)
    found = [(key, said) for key in ASKED if (said := _stated(key, rules.get(key))) is not None]
    return [key for key, value in found
            if key not in held or held[key]["sha256"] != rule_digest(
                key, value, (document.get("quotes") or {}).get(key))]  # fmt: skip


def stated_by(document: dict) -> dict[str, object]:
    """Each rule of the profile that may have a quote, by its key, as the profile writes it."""
    return {**rules_of(document), **artwork_of(document)}


def _unquoted(document: Mapping) -> dict[str, object]:
    return {f"data_availability.{name}": value
            for name, value in (document.get("data_availability") or {}).items()
            if name not in _SHARING_READ}  # fmt: skip


def _stated(key: str, value: object) -> object:
    """What the profile says of the rule; None where it says nothing. Of `references:`, the style
    alone (`STYLE`): one that names only the style's file says nothing of what the page asks. Of a
    box, what the page says of it."""
    if key != REFERENCES or not isinstance(value, Mapping):
        return journal_blocks.of_the_page(key, value)
    return {name: value[name] for name in STYLE if name in value} or None


def _rule(key: str, value: object, document: dict, folded: list, pages: Sequence) -> Rule:
    asked = key in ASKED
    quote = (document.get("quotes") or {}).get(key) if value is not None else None
    yes = (document.get("confirmed") or {}).get(key)
    absent = document.get("no_rule") or {}
    no, of = absent.get(key), None
    if no is None and value is None:
        of = journal_blocks.block_of(key)
        no = absent.get(of)
    word = None
    digest = rule_digest(key, value, quote) if value is not None else None
    if yes and (value is not None or not no):
        same = value is not None and yes["sha256"] == digest
        word = Word(CONFIRMED, yes["by"], yes["read_on"], same)
    elif no:
        now = pages_digest(pages, key) if value is None else None
        same = now is not None and no["page_sha256"] == now
        word = Word(NONE, no["by"], no["read_on"], same, of)
        quote = quote if value is not None else no.get("quote")
    if value is not None:
        state = CONFIRMED if word and word.stands else UNCONFIRMED
    else:
        state = NONE if word and word.stands else OPEN
    return Rule(key, asked, state if asked else None, value, quote,
                *_places(folded, key, quote), word, digest)  # fmt: skip


def rule_digest(key: str, value: object, quote: str | None) -> str:
    """The digest of what a person confirms: which rule, its value, and its words, whose white
    space is one, since YAML folds a long quote in more ways than one."""
    return digest_of(key, _stated(key, value), " ".join((quote or "").split()))


def looked_in(pages: Iterable[tuple[Page, str | None]], key: str | None = None
              ) -> list[tuple[Page, str | None]]:  # fmt: skip
    """The pages that somebody looks in for the rule `key`: those of the instructions, or the one
    that its block names for itself."""
    return [(page, text) for page, text in pages
            if (page.general if key is None else page.holds(key))]  # fmt: skip


def pages_digest(pages: Iterable[tuple[Page, str | None]], key: str | None = None) -> str | None:
    """The digest of the pages of the instructions, which somebody who says that they have no such
    rule looked in (`looked_in`): the page's own where there is one. A page that is not stored here,
    as in a copy of the project that leaves the journal's text out, is taken as the profile records
    it; None where it records none, since nobody can say then that the pages are the same."""
    return digest_of_those(looked_in(pages, key))


def digest_of_those(pages: Iterable[tuple[Page, str | None]]) -> str | None:
    """The same of these pages, whichever they are."""
    digests = [page_digest(text) if text is not None else page.recorded[0][1]
               for page, text in pages]  # fmt: skip
    if None in digests:
        return None
    return digests[0] if len(digests) == 1 else digest_of(*sorted(digests))


class _Folded:
    """A page's text folded as G4 folds it to look for a quote (`normalise`, in small letters), with
    where each character of it stands in the text as it is."""

    def __init__(self, text: str) -> None:
        self.text = text
        letters: list[str] = []
        self.at: list[int] = []
        spaced = True
        for index, letter in enumerate(_small(text)):
            one = _FOLD.get(letter, letter)
            if one.isspace():
                if not spaced:
                    letters.append(" ")
                    self.at.append(index)
                spaced = True
                continue
            letters.append(one)
            self.at.extend([index] * len(one))
            spaced = False
        self.letters = "".join(letters).rstrip()

    def places(self, page: Page, quote: str) -> list[Place]:
        """Each place the words of `quote` stand on the page."""
        words = _Folded(quote).letters
        return [self._place(page, self.at[start], self.at[start + len(words) - 1] + 1)
                for start in standing(self.letters, words)]  # fmt: skip

    def _place(self, page: Page, start: int, end: int) -> Place:
        text = self.text
        opens = start
        for _line in range(AROUND_LINES + 1):
            opens = text.rfind("\n", 0, opens) if opens > 0 else -1
        closes = end - 1
        for _line in range(AROUND_LINES + 1):
            found = text.find("\n", closes + 1)
            closes = found if found >= 0 else len(text)
        before = cut(text, start, max(opens + 1, start - AROUND_CHARS))
        after = cut(text, min(closes, end + AROUND_CHARS), end)
        first = text.count("\n", 0, start) + 1
        return Place(page, first, first + text.count("\n", start, end), before, text[start:end],
                     after)  # fmt: skip


#: The one letter whose small form is two characters, and what those are.
_DOTTED = "\N{LATIN CAPITAL LETTER I WITH DOT ABOVE}"


def _small(text: str) -> Iterable[str]:
    """The text's characters in small letters, one for each, `_DOTTED`'s two in its one place. The
    text is made small whole, since the last sigma of a Greek word has a small form of its own."""
    small = text.replace(_DOTTED, "I").lower()
    if _DOTTED not in text:
        return small
    return (_DOTTED.lower() if was == _DOTTED else one
            for was, one in zip(text, small, strict=True))  # fmt: skip


def _places(folded: list, key: str, quote: str | None) -> tuple[tuple[Place, ...], int]:
    """The first places the words stand, on the pages their rule is held to, and how many there
    are."""
    if not quote:
        return (), 0
    found = [place for page, text in folded if page.holds(key)
             for place in text.places(page, str(quote))]  # fmt: skip
    return tuple(found[:PLACES]), len(found)


__all__ = ["ASKED", "CONFIRMED", "NONE", "OPEN", "PROPOSED", "STATES", "UNCONFIRMED", "Place",
           "Proposed", "Read", "Rule", "Word", "looked_in", "pages_digest", "read", "rule_digest",
           "stated_by", "unconfirmed"]  # fmt: skip
