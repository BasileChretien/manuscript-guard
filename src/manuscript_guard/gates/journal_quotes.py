"""G4 — each rule of a journal profile is on the page it was read from.

A profile is filled from the journal's instructions page, by a person or by an agent, and
the journal-profile skill warns that a guessed limit produces confident failures about a
rule that does not exist. Nothing checked that a rule in the profile was on the page. An
agent could invent one or misread one, and a rule it skipped was lost without a trace.

So the page is stored in the project when the profile is filled, as text
(`profiles/journals/sources/<name>.txt`, or `page_file`), and each rule carries the words it
was read from (`quotes:`, keyed by the rule), as a value in the literature ledger carries its
quote. A rule no gate checks goes under `manual:` with its quote, rather than nowhere.

* `journal-quote-not-on-page` (fails): a quote that is not in the stored page.
* `journal-limit-not-in-quote` (fails): a limit above 1 whose number its quote does not
  state, and so each number above 1 of a box and of a graphical abstract's line, a graphical
  abstract's number that is not whole ("2.5") and its aspect ratio ("16:9"). A limit of 0 or
  1 is held to the page only, since its quote may say "no" or "a". An artwork rule
  (`figures.<name>`) may be quoted, and is then held the same way; one that is not quoted is
  not named, since the block says itself where it was read.
* `journal-format-not-in-quote` (fails): a format of `submission.main_document` its quote
  does not name ("PDF", "Word", "LaTeX").
* `journal-rule-unquoted` (warning): the rules that carry no quote, named together.
* `journal-quote-names-no-rule` (warning): a quote for a rule the profile does not have.
* `journal-page-not-stored` (warning): the page is not there to hold the quotes to.
* `journal-page-changed` (warning): the page is not the text the profile recorded.
* `journal-manual-unsigned` (warning): the rules under `manual:`, which no gate checks, until
  the corresponding author signs them off (`manual_signable`). `submit` puts them in the pack
  as a checklist, `journal-checklist.md` (`journal_checklist`), with their quotes and the
  sign-off, so that a rule no gate holds is still held by a named person.

A journal's instructions may stand on several pages. `journal --add` stores each further one
apart, and the profile lists it under `pages:`: a quote is held to all of them, and has to be
whole on one. A box, the graphical abstract and the sharing policy may name a page of their
own (`page_file`), read apart from the instructions; their quotes are held to it alone
(`pages_of`).

A profile a year old is read against the page again (`reread`, `journal --reread <file>`,
with `--page` for a block's page of its own, each read on its own):
what changed between the stored page and the new one, and which rules' quotes are no longer
on it, which are the rules to read again.

A page the journal's site keeps from a script, behind a bot check, is saved by the author
from their own browser, as a web page or printed to PDF: `journal --store <file>` stores its
text where the profile reads its page (`store_page`, `page_text`), and `--reread` reads the
same files.
"""

from __future__ import annotations

import codecs
import difflib
import hashlib
import os
import re
import stat
import unicodedata
from collections.abc import Iterator
from dataclasses import dataclass, replace
from html.parser import HTMLParser
from pathlib import Path

from manuscript_guard.character_references import shortened
from manuscript_guard.contracts._schema import ContractError, read_structured
from manuscript_guard.contracts.project import Project
from manuscript_guard.findings import FAIL, INFO, WARN, Finding, Report
from manuscript_guard.literature.sources import normalise
from manuscript_guard.other_computers import other_computer
from manuscript_guard.said import in_turn, say
from manuscript_guard.sign_offs import CORRESPONDING, Signable, digest_of, settle

GATE = "G4"
#: Where the page is stored where the profile does not say: beside the project's profiles.
PAGES = Path("profiles") / "journals" / "sources"
#: Numbers a page may write as words: "no more than five figures".
_WORDS = [
    "zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten",
    "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen",
    "nineteen", "twenty",
]  # fmt: skip


def page_path(project: Project, slug: str, document: dict) -> Path:
    """Where the profile's page is stored: `page_file`, from the project's root, or else
    `profiles/journals/sources/<slug>.txt`."""
    named = document.get("page_file")
    return project.root / (named if named else PAGES / f"{slug}.txt")


def page_digest(text: str) -> str:
    """The digest a profile records of its page (`page_sha256`): of its text, line endings
    as LF, so that a checkout changes nothing."""
    return hashlib.sha256(text.replace("\r\n", "\n").encode("utf-8")).hexdigest()


def rules_of(document: dict) -> dict[str, object]:
    """Every rule the profile states, by the key its quote is filed under."""
    rules: dict[str, object] = {}
    for name, value in (document.get("limits") or {}).items():
        rules[f"limits.{name}"] = value
    structure = document.get("structure") or {}
    if structure.get("required_sections"):
        rules["structure.required_sections"] = structure["required_sections"]
    for name in ("abstract_structured", "abstract_headings", "abstract_title"):
        if name in structure:
            rules[f"structure.{name}"] = structure[name]
    for statement in document.get("required_statements") or []:
        rules[f"required_statements.{statement['id']}"] = statement
    if document.get("references"):
        rules["references"] = document["references"]
    for name in ("english_variant", "blinding", "text_recycling"):
        if name in document:
            rules[name] = document[name]
    for name, value in (document.get("abbreviations") or {}).items():
        rules[f"abbreviations.{name}"] = value
    if document.get("reporting_guidelines"):
        rules["reporting_guidelines"] = document["reporting_guidelines"]
    for name, form in (document.get("pointers") or {}).items():
        rules[f"pointers.{name}"] = form
    # How the journal takes a LaTeX source, each part of it a rule of the page.
    for name, value in (document.get("latex") or {}).items():
        rules[f"latex.{name}"] = value
    # A graphical abstract's rules, each its own; a box's, one quote for the box; and what
    # may be shared of each version of the paper. Where a block was read, when, and the page
    # of its own it was stored as are no rules of the page (`PAGE_KEYS`).
    for name, value in (document.get("graphical_abstract") or {}).items():
        if name not in PAGE_KEYS:
            rules[f"graphical_abstract.{name}"] = value
    for box in document.get("boxes") or []:
        if isinstance(box, dict) and box.get("id"):
            rules[f"boxes.{box['id']}"] = box
    for name, value in (document.get("sharing") or {}).items():
        if name not in PAGE_KEYS:
            rules[f"sharing.{name}"] = value
    # The files the journal takes at submission: the main document's format among them.
    for name, value in (document.get("submission") or {}).items():
        rules[f"submission.{name}"] = value
    return rules


#: Of `figures:`, where its rules were read, which is no rule.
ARTWORK_READ = ("source_url", "read_on", "confirmed")


def artwork_of(document: dict) -> dict[str, object]:
    """Each rule of `figures:`, by the key its quote is filed under, where it has one."""
    return {f"figures.{name}": value for name, value in (document.get("figures") or {}).items()
            if name not in ARTWORK_READ}  # fmt: skip


def check_quotes(project: Project, slug: str, document: dict, path: Path) -> Report:
    """Each rule of the profile, held to the words it was read from, and those words to the
    stored page."""
    quotes: dict[str, str] = document.get("quotes") or {}
    manual: list[dict] = document.get("manual") or []
    rules = rules_of(document)
    findings: list[Finding] = []

    unquoted = [key for key in rules if key not in quotes]
    if unquoted:
        findings.append(
            _finding(
                "journal-rule-unquoted",
                WARN,
                say(
                    "{count} rule(s) of the profile carry no quote from the journal's page: "
                    "{unquoted}",
                    count=len(unquoted),
                    unquoted=unquoted,
                ),
                path,
                "under `quotes:`, give each the words of the page it was read from, as the "
                "page writes them; a rule that is not on the page is not a rule",
            )
        )
    rules |= artwork_of(document)
    for key in quotes:
        if key not in rules:
            findings.append(
                _finding(
                    "journal-quote-names-no-rule",
                    WARN,
                    say("`quotes:` names {key}, which the profile does not state", key=key),
                    path,
                    "correct the key, or remove the quote with the rule it was for",
                )
            )

    for key, quote in quotes.items():
        # A limit of none or of one is not held to its quote's number: a page writes it in
        # too many ways ("may not include figures", "Figures: none", "a single table") for
        # its words to say it, and each reading of them tried let a wrong limit through or
        # failed a right one. Its quote is still held to the page.
        for named, value in _numbers_of(str(key), rules.get(key)):
            if not says_number(str(key), quote, value):
                findings.append(
                    _finding(
                        "journal-limit-not-in-quote",
                        FAIL,
                        say(
                            '{named} is {value}, and its quote does not say {value}: "{quote}"',
                            named=named,
                            value=value,
                            quote=quote,
                        ),
                        path,
                        "quote the words that state the limit, or correct the limit to what "
                        "the page says",
                    )
                )
    findings += _formats_unnamed(quotes, rules, path)

    said = [(str(key), quote) for key, quote in quotes.items()]
    said += [(f"manual: {entry['rule']}", entry["quote"]) for entry in manual]
    pages = [(page, stored_text(page)) for page in pages_of(project, slug, document)]
    for page, text in pages:
        held = [(key, quote) for key, quote in said if page.holds(key)]
        findings += _of_the_page(project, page, text, bool(held), path, bool(quotes or manual))
        findings += _on_none(page, pages, held, path)
    return Report(tuple(findings))


#: How a page names each format it takes the main document in, searched in the quote with
#: its case off: "PDF", "a Word file", ".docx", "Rich Text Format", "OpenDocument", "LaTeX".
#: It proves a format is named, not that it is the one taken: "a Word version is requested
#: on acceptance" names Word, and passes for `[docx]`.
#: Word, and not the word of a count or a limit ("8,000-word limit", "a word count of 8000"),
#: which let `[docx]` pass for a page that asks for a PDF (round 2 of #724).
#: Named apart from `_WORD` below, the template for numbers written as words (round 3).
_WORD_FORMAT = r"(?<!\d-)\bword\b(?![\s-]+(?:count|limit)s?\b)"
_FORMAT_WORDS = {
    "pdf": r"\bpdfs?\b|\bportable document format\b",
    "docx": _WORD_FORMAT + r"|\bdocx\b",
    "doc": _WORD_FORMAT + r"|\bdoc\b",
    "rtf": r"\brtf\b|\brich[\s-]?text\b",
    "odt": r"\bodt\b|\bodf\b|\bopen[\s-]?document\b|\b(?:open|libre)office\b",
    # LaTeX2e, and the project's own LaTeX2ε, as well: no boundary after "LaTeX" in them
    # (rounds 2 and 3 of #724).
    "tex": r"\b(?:la)?tex(?:\s?2[eε])?\b",
}


def _formats_unnamed(quotes: dict, rules: dict, path: Path) -> list[Finding]:
    """`journal-format-not-in-quote` where the formats the profile says the journal takes the
    main document in are not each named by their quote. Round 1 of #724: `[docx]` quoted as
    "Please submit a PDF as your main document" passed, and silenced the warning that the
    pack's .docx is not what a PDF-only journal takes. This field only: a rule that states
    neither a number nor a format (`english_variant`) is held to the page alone, as before."""
    from manuscript_guard.gates.main_document import NAMES, RULE

    quote = quotes.get(RULE)
    formats = rules.get(RULE)
    if not quote or not isinstance(formats, list):
        return []
    text = normalise(str(quote))
    unnamed = [str(name) for name in formats
               if not re.search(_FORMAT_WORDS.get(str(name), re.escape(str(name))), text,
                                re.IGNORECASE)]  # fmt: skip
    if not unnamed:
        return []
    return [_finding(
        "journal-format-not-in-quote", FAIL,
        say(
            '{rule} names {formats}, and its quote does not: "{quote}"',
            rule=RULE,
            formats=[NAMES.get(name, name) for name in unnamed],
            quote=quote,
        ), path,
        "quote the words that name each format the journal takes the main document in, or "
        "correct the list to what the page says",
    )]  # fmt: skip


#: The numbers of a box, each of which its quote has to state where it is above 1.
BOX_NUMBERS = ("items_min", "items_max", "item_max_chars", "item_max_words", "max_words")
#: What a block read from a page of its own says of that page, which is no rule of it.
PAGE_KEYS = ("page_file", "page_sha256", "source_url", "retrieved_on")


def _numbers_of(key: str, value: object) -> list[tuple[str, int | float | str]]:
    """Each number a rule states that its quote has to state, with what the finding calls
    it: a limit's, a line of the graphical abstract's or of the figures' files', and each number of
    a box's or of a list's. A whole number above 1; a number that is not whole, which a page can
    write only in digits (`max_file_mb: 2.5`); and the graphical abstract's aspect ratio, as its
    text ("16:9")."""

    def held(number: object) -> int | float | None:
        if isinstance(number, bool) or not isinstance(number, (int, float)):
            return None
        if isinstance(number, float) and not number.is_integer():
            return number
        return int(number) if number > 1 else None

    if key == "graphical_abstract.aspect_ratio" and isinstance(value, str):
        return [(key, value)]
    if key.startswith(("limits.", "graphical_abstract.")):
        number = held(value)
        return [] if number is None else [(key, number)]
    if key.startswith("figures."):
        each = ([(f"{key} {name}", one) for name, one in value.items()] if isinstance(value, dict)
                else [(key, one) for one in (value if isinstance(value, list) else [value])])
        return [(named, number) for named, one in each if (number := held(one)) is not None]
    if key.startswith("boxes.") and isinstance(value, dict):
        found = [(f"{key} {name}", held(value.get(name))) for name in BOX_NUMBERS]
        return [(named, number) for named, number in found if number is not None]
    return []


def _owner(key: str) -> str:
    """The block a quote belongs to, where a block may name a page of its own:
    `graphical_abstract`, `sharing` or `boxes.<id>`; "" for every other rule."""
    if key.startswith(("graphical_abstract.", "sharing.")):
        return key.split(".", 1)[0]
    return key if key.startswith("boxes.") else ""


@dataclass(frozen=True)
class Page:
    """A page the profile's quotes are held to: where it is stored, the digest the profile
    records of it, by each block that names it, where it was read, whether it is the
    instructions page, and the blocks whose quotes it holds: for a page of a block's own,
    those that name it (`page_file`); for the instructions page and each further one of
    `pages:`, every other, a block the profile does not have among them, as before blocks named
    pages (`elsewhere` are those it does not hold)."""

    path: Path
    recorded: tuple[tuple[str, str | None], ...]
    source: str
    instructions: bool
    blocks: tuple[str, ...] = ()
    elsewhere: tuple[str, ...] = ()
    #: Whether the profile names it on another computer, where it is not looked for.
    away: bool = False
    #: Whether it is one of `pages:`, a further page of the journal's instructions.
    further: bool = False
    #: The address it was read at and the day, as the profile writes them, where it does.
    url: str | None = None
    read_on: str | None = None

    def holds(self, key: str) -> bool:
        """Whether the quote filed under `key` is held to this page: to it alone, or to it and
        the journal's other pages (`general`)."""
        owner = _owner(key)
        if owner and owner in self.blocks:
            return True
        return self.general and owner not in self.elsewhere

    @property
    def general(self) -> bool:
        """Whether it is one of the pages of the journal's instructions, and not a block's own."""
        return self.instructions or self.further

    @property
    def named(self) -> str:
        """What the page is called in a finding."""
        return say("the stored page" if self.instructions else "the page of {blocks}",
                   blocks=list(self.blocks))  # fmt: skip

    @property
    def under(self) -> tuple[str, ...]:
        """Where the profile records its digest: at its top for the instructions page, (), under
        `pages` for a further one, and under each block that names it."""
        if self.instructions:
            return ()
        return ("pages", *self.blocks) if self.further else self.blocks


def further_pages(document: dict) -> list[dict]:
    """The entries of `pages:`, each a further page of the journal's instructions."""
    listed = document.get("pages")
    if not isinstance(listed, list):
        return []
    return [one for one in listed
            if isinstance(one, dict) and isinstance(one.get("page_file"), str)]  # fmt: skip


def pages_of(project: Project, slug: str, document: dict) -> list[Page]:
    """The instructions page, each further one of `pages:`, then each page of its own a block
    names (`page_file`), once each, two blocks naming one page sharing it. A block that names
    none is held to the instructions page and the further ones, and so is one that names the
    instructions page; one that names a further page is held to that page alone."""
    blocks = [(name, document[name]) for name in ("graphical_abstract", "sharing")
              if isinstance(document.get(name), dict)]  # fmt: skip
    blocks += [(f"boxes.{box['id']}", box) for box in document.get("boxes") or ()
               if isinstance(box, dict) and box.get("id")]  # fmt: skip
    instructions = page_path(project, slug, document)
    recorded: list[tuple[str, str | None]] = [("", document.get("page_sha256"))]
    others: dict[Path, Page] = {}
    for entry in further_pages(document):
        where = project.root / entry["page_file"]
        if where == instructions:
            recorded.append(("pages", entry.get("page_sha256")))
            continue
        others[where] = _named_too(others.get(where), where, "pages", entry, project)
    held_there: list[str] = []
    for name, block in blocks:
        where = project.root / str(block["page_file"]) if block.get("page_file") else None
        if where is None or where == instructions:
            held_there.append(name)
            continue
        others[where] = _named_too(others.get(where), where, name, block, project)
    elsewhere = tuple(name for page in others.values() for name in page.blocks)
    url = document.get("source_url")
    first = Page(instructions, tuple(recorded),
                 str(url) if url else say("the instructions page"), True,
                 tuple(held_there), elsewhere,
                 other_computer(str(document.get("page_file") or slug), project.root),
                 url=_text_of(url), read_on=_text_of(document.get("retrieved_on")))  # fmt: skip
    found = sorted(others.values(), key=lambda page: not page.further)
    return [first, *(replace(page, elsewhere=elsewhere) if page.further else page
                     for page in found)]  # fmt: skip


def _named_too(known: Page | None, where: Path, name: str, entry: dict,
               project: Project) -> Page:  # fmt: skip
    """The page stored at `where`, named by `entry`: one of `pages:`, or the block `name`."""
    further = name == "pages"
    digest = (name, entry.get("page_sha256"))
    blocks = () if further else (name,)
    if known is not None:
        return replace(known, recorded=(*known.recorded, digest),
                       blocks=(*known.blocks, *blocks),
                       further=known.further or further)  # fmt: skip
    url = entry.get("source_url")
    return Page(where, (digest,), str(url) if url else say("the page of {name}", name=name), False,
                blocks, away=other_computer(str(entry["page_file"]), project.root),
                further=further, url=_text_of(url),
                read_on=_text_of(entry.get("retrieved_on")))  # fmt: skip


def _text_of(value: object) -> str | None:
    """A value of the profile as text, None for one it does not give."""
    return str(value) if value else None


def stored_text(page: Page) -> str | None:
    """The text of a page as it is stored; None where it is not stored, cannot be read, or is
    named on another computer, where it is not looked for."""
    try:
        return None if page.away else page.path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None


def _on_none(page: Page, pages: list[tuple[Page, str | None]], held: list[tuple[str, str]],
             path: Path) -> list[Finding]:  # fmt: skip
    """Each quote of `held` that is on none of the pages it is held to, said at the first of
    them, `page`. Nothing is said of one held to a page that is not stored, which may be where it
    is: that the page is not there is said apart."""
    findings = []
    for key, quote in held:
        its = [(one, text) for one, text in pages if one.holds(key)]
        if its[0][0] is not page or any(text is None for _one, text in its):
            continue
        if any(_on_page(text, quote) for _one, text in its):
            continue
        findings.append(
            _finding(
                "journal-quote-not-on-page",
                FAIL,
                say(
                    'the quote for {key} is not on {named}: "{quote}"',
                    key=key,
                    named=page.named if len(its) == 1
                    else say("any of the {count} stored pages", count=len(its)),
                    quote=quote,
                ),
                path,
                "copy the words from the page as it writes them, or remove the rule: one "
                "read wrong, or never on the page, fails as surely as it misleads",
            )
        )
    return findings


def _of_the_page(project: Project, page: Page, text: str | None, held_to_it: bool, path: Path,
                 quoted: bool) -> list[Finding]:  # fmt: skip
    """What is wrong with `page` itself, whose text is `text`: that it is not stored, or that it
    is not the text the profile recorded."""
    if text is None:
        # A page of the instructions is said wherever the profile quotes anything, as before; a
        # page of a block's own only where a quote is held to it.
        if not (quoted if page.general else held_to_it):
            return []
        held = say("quote of the profile" if page.general else "quote of {blocks}",
                   blocks=list(page.blocks))  # fmt: skip
        if page.away:
            return [_finding(
                "journal-page-not-stored",
                WARN,
                say(
                    "the profile names the journal's page on another computer ({where}), which is "
                    "not looked for, so no {held} can be held to it",
                    where=_where(page.path, project),
                    held=held,
                ),
                path,
                "on Windows just looking for it signs you in to that computer; copy the page into "
                "profiles/journals/sources/ and name it there in page_file",
            )]  # fmt: skip
        return [_finding(
            "journal-page-not-stored",
            WARN,
            say(
                "the journal's page is not stored at {where}, so no {held} can be held to it",
                where=_where(page.path, project),
                held=held,
            ),
            path,
            say(
                "save {source} there as text, as read on the date the profile records",
                source=page.source,
            ),
        )]  # fmt: skip
    # Each block that names the page with a digest that is not its text, so that two blocks
    # naming one page with two digests have the stale one said (round 1 of #464: the first
    # block's digest was the page's, and the second's was never read).
    stale = [(name, recorded) for name, recorded in page.recorded
             if recorded != page_digest(text)]  # fmt: skip
    if not stale:
        return []
    recorded = next((digest for _name, digest in stale if digest), None)
    return [_finding(
        "journal-page-changed",
        WARN,
        say(
            "{where} is not the text the profile recorded (page_sha256 {recorded}...)"
            if recorded
            else "{where} has no digest in the profile",
            where=_where(page.path, project),
            recorded=str(recorded)[:12],
        ),
        path,
        say(
            "once the profile is read against this text, record page_sha256: {digest}"
            if page.instructions
            else "once the profile is read against this text, record page_sha256: "
            "{digest} under {blocks}",
            digest=page_digest(text),
            blocks=[name for name, _ in stale],
        ),
    )]  # fmt: skip


def manual_signable(slug: str, document: dict, path: Path) -> Signable | None:
    """The profile's `manual:` rules, which no gate checks, as one finding the corresponding
    author signs off, bound to the rules, their quotes and the page they were read from: a
    rule added, a quote changed or the page read again wants it signed again."""
    manual = [entry for entry in document.get("manual") or () if isinstance(entry, dict)]
    if not manual:
        return None
    key = f"{GATE}/journal-manual/{slug}"
    rules = [str(entry.get("rule")) for entry in manual]
    raised = _finding(
        "journal-manual-unsigned", WARN,
        say(
            "{count} rule(s) of the {slug} profile are checked by no gate: {rules}",
            count=len(rules),
            slug=slug,
            rules=in_turn(rules),
        ), path,
        "each is in the submission pack's journal-checklist.md (`manuscript-guard submit`); "
        "the corresponding author checks them against the paper and signs them off",
    )  # fmt: skip
    rules_and_quotes = [[entry.get("rule"), entry.get("quote")] for entry in manual]
    # The further pages after the first, so that a profile of one page keeps its sign-off.
    pages = [entry.get("page_sha256") for entry in further_pages(document)]
    digest = digest_of(key, rules_and_quotes, document.get("page_sha256"), *pages)
    quotes = tuple((str(entry.get("rule") or ""), str(entry.get("quote") or ""))
                   for entry in manual)  # fmt: skip
    return Signable(CORRESPONDING, key, digest, (raised,), quotes=quotes)


def _target_profile(project: Project) -> tuple[str, dict, Path] | None:
    """The target journal's profile, read, or None where there is none to read: the gate
    says why."""
    from manuscript_guard.gates.journal import profile_path

    slug = project.target_journal
    path = profile_path(project, slug) if slug else None
    if path is None:
        return None
    try:
        document = read_structured(path)
    except ContractError:
        return None
    return (slug, document, path) if isinstance(document, dict) else None


def manual_signables(project: Project) -> list[Signable]:
    """What `manuscript-guard sign` may sign of the journal's rules."""
    found = _target_profile(project)
    signable = manual_signable(*found) if found else None
    return [signable] if signable else []


def journal_checklist(project: Project, main_document: str | None = None) -> str | None:
    """The pack's checklist of the journal's rules no gate checks, each with the words of
    the page it was read from, and who signed them off; and `main_document`, where the pack
    says the journal does not take its main document, as an item to tick. None where there
    is neither."""
    found = _target_profile(project)
    signable = manual_signable(*found) if found else None
    if found is None or (signable is None and main_document is None):
        return None
    slug, document, _path = found
    source = document.get("source_url") or "the journal's instructions page"
    read_on = document.get("retrieved_on")
    # The page's title is what is checked by hand before sending, and each part has its own
    # heading: under "The journal's rules that no check holds", the main document, which G4
    # checks, was said to be held by none (round 1 of #724).
    lines = [
        "# The journal's rules to check before sending",
        "",
        f"From the {slug} profile, read from {source}"
        + (f" on {read_on}" if read_on else "")
        + "".join(f" and from {entry.get('source_url')} on {entry.get('retrieved_on')}"
                  for entry in further_pages(document))
        + ". Each is checked by hand against the paper before it is submitted.",
    ]
    if signable is not None:
        lines += ["", "## The rules no check holds", "",
                  *_manual_rows(project, document, signable)]  # fmt: skip
    # Said here as well as by `submit`: the checklist is what the corresponding author reads
    # before sending, and the pack's output scrolls away (Royal Society Open Science takes a
    # PDF, and the pack held a .docx). G4 warns of it too (`main-document-format`).
    if main_document is not None:
        lines += ["", "## The main document", "",
                  f"- [ ] {main_document[:1].upper()}{main_document[1:]}"]  # fmt: skip
    return "\n".join(lines) + "\n"


def _manual_rows(project: Project, document: dict, signable: Signable) -> list[str]:
    """The `manual:` rules as rows to tick, and who signed them off."""
    lines = [
        "| Checked | Rule | The journal's words |",
        "|---|---|---|",
    ]
    for entry in document.get("manual") or ():
        if isinstance(entry, dict):
            cells = [str(entry.get("rule", "")), str(entry.get("quote", ""))]
            lines.append("| [ ] | " + " | ".join(_cell(cell) for cell in cells) + " |")
    # The last of what `settle` says: a sign-off it cannot read comes with a finding of its
    # own first (round 1 of #318: unpacked as one, it raised while the pack was assembled).
    said = settle(project, signable)[-1]
    # Who signed is after the rules, which may themselves hold "; " (round 1 of #318).
    _rules, _marker, signed = said.message.rpartition("; signed off by ")
    lines += [
        "",
        f"Signed off by {signed}." if said.severity == INFO and _marker
        else "Not signed off yet by the corresponding author.",
    ]  # fmt: skip
    return lines


#: How many lines of the difference `journal --reread` prints at the most.
DIFF_LINES = 200


@dataclass(frozen=True)
class Reread:
    """The stored page against the page read again."""

    stored: Path
    #: The difference, line by line, unified.
    diff: tuple[str, ...]
    #: Each rule, `manual:` ones as "manual: <rule>", and whether its quote is on the new page.
    rules: tuple[tuple[str, bool], ...]
    digest: str
    #: Where the profile records its digest (`Page.under`): () for the instructions page.
    blocks: tuple[str, ...] = ()


def reread(project: Project, new_text: str, page: str | None = None) -> Reread | None:
    """The target journal's stored page against `new_text`, the page read again; None where
    the project has no profile to read it for. `page` is a page of its own that a block names
    (`page_file`, as the profile writes it), or a further page of `pages:`, read again in its
    place; without it, the instructions page. Only the quotes held to that page are read against
    it, so that the text of a policy kept on its own page is not taken for text gone from the
    instructions page, and of the journal's several pages only those that no other holds. A rule
    whose quote is not on the new page is one the page may have changed, and is read again; the
    rest of the difference is for the author to read, a rule the page added among it. Raises
    LookupError where `page` is no page of the profile's, the instructions page among them, and
    ValueError, with what the schema says, where `pages:` or a block that may name a page of its
    own is not valid, and where the page is on another computer."""
    found = _target_profile(project)
    if found is None:
        return None
    slug, document, path = found
    wrong = _blocks_invalid(document)
    if wrong:
        raise ValueError(f"{_where(path, project)}: " + "; ".join(wrong))
    pages = pages_of(project, slug, document)
    chosen = pages[0] if page is None else next(
        (one for one in pages if _named_by(one, page, project)), None)  # fmt: skip
    if chosen is None:
        named = [_where(one.path, project) for one in pages]
        raise LookupError(f"{page} is no page of the profile; its pages: "
                          f"{', '.join(named)}")  # fmt: skip
    if chosen.away:
        raise ValueError(
            f"{_where(chosen.path, project)} is on another computer, and is not looked for: on "
            "Windows that alone signs you in there. Copy the page into profiles/journals/sources/ "
            "and name it there in page_file"
        )
    try:
        old = chosen.path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        old = ""
    diff = tuple(difflib.unified_diff(
        old.splitlines(), new_text.splitlines(), "stored page", "page read again", n=1,
        lineterm="",
    ))  # fmt: skip
    said = [(str(key), str(quote)) for key, quote in (document.get("quotes") or {}).items()]
    said += [(f"manual: {entry.get('rule')}", str(entry.get("quote", "")))
             for entry in document.get("manual") or () if isinstance(entry, dict)]  # fmt: skip
    others = [(one, stored_text(one) or "") for one in pages if one is not chosen]
    rules = tuple(
        (key, _on_page(new_text, quote)) for key, quote in said
        if chosen.holds(key)
        and not any(one.holds(key) and _on_page(text, quote) for one, text in others)
    )  # fmt: skip
    return Reread(chosen.path, diff, rules, page_digest(new_text), chosen.under)


#: What `pages_of` reads: the further pages, and the blocks that may each name a page of their
#: own.
PAGED_BLOCKS = ("pages", "boxes", "graphical_abstract", "sharing")


def _blocks_invalid(document: dict) -> list[str]:
    """What the schema says is wrong with the blocks `pages_of` reads, and nothing else of
    the profile: a reread reads the page again for a profile the schema refuses elsewhere,
    as it did before blocks named pages (round 2 of #464), and is kept from a block it
    cannot read (`boxes: 3`, round 1)."""
    from jsonschema import Draft202012Validator

    from manuscript_guard.contracts._schema import load_schema

    validator = Draft202012Validator(load_schema("journal"))
    return [f"{'/'.join(str(p) for p in error.absolute_path)}: {error.message}"
            for error in validator.iter_errors(document)
            if error.absolute_path and error.absolute_path[0] in PAGED_BLOCKS]  # fmt: skip


#: What a browser lays out as a block of its own: each starts a line of the stored text, so
#: that a page saved with no line breaks in it is not stored as one line. Every other element
#: is inline and joins the words around it, as the browser shows them, but for the links of a
#: navigation bar (`_Shown`).
_BLOCKS = frozenset({
    "address", "article", "aside", "blockquote", "body", "caption", "center", "dd", "details",
    "dialog", "div", "dl", "dt", "fieldset", "figcaption", "figure", "footer", "form", "h1",
    "h2", "h3", "h4", "h5", "h6", "header", "html", "legend", "li", "main", "menu", "nav", "ol",
    "optgroup", "option", "p", "pre", "section", "summary", "table", "tbody", "td", "tfoot",
    "th", "thead", "tr", "ul",
})  # fmt: skip
#: What a browser does not show as the page, with all it holds: what it runs and styles with,
#: what it keeps for a script to use, the tab's title, and what it shows only where scripts do
#: not run, which is where a bot check's page keeps its words.
_UNSHOWN = frozenset({"script", "style", "template", "title", "noscript"})
#: The character set a page declares: in `<meta charset>`, in `<meta http-equiv>`'s content,
#: or in XHTML's XML declaration.
_CHARSET = re.compile(
    rb"""<meta[^>]+?charset\s*=\s*["']?\s*([A-Za-z0-9_.:-]+)"""
    rb"""|<\?xml[^>]+?encoding\s*=\s*["']([A-Za-z0-9_.:-]+)""",
    re.IGNORECASE,
)
#: What WHATWG's encoding standard reads each of these as: windows-1252.
_AS_1252 = frozenset({"iso-8859-1", "iso8859-1", "latin1", "latin-1", "l1", "us-ascii", "ascii"})


class PageRefused(Exception):
    """A file `store_page` does not store, or a place it does not store one."""


class AnotherPageStored(PageRefused):
    """A different page is stored where this one would go: replaced only when asked."""


class _Shown(HTMLParser):
    """The text of a page, as a browser shows it opened out: each block on a line of its own,
    `<br>` and `</br>` breaking one, inline elements joining their words, entities read as the
    characters they are (`convert_charrefs`), and nothing of a comment or of `_UNSHOWN`. Two
    links of a navigation bar set side by side with nothing typed between them are kept apart
    by a space, which its style puts between them; a link inside a sentence gets none. The
    words of a section folded away are kept, `hidden`, `hidden="until-found"` or `display:
    none`: a guidelines page folds its sections in accordions and tabs, and the author opens
    one and copies a quote from it (DESIGN.md, Known gaps)."""

    def __init__(self, unshown: frozenset[str] = _UNSHOWN, *, edged: frozenset[str] = frozenset(),
                 edge: str = "", seam: str = "") -> None:  # fmt: skip
        super().__init__(convert_charrefs=True)
        #: What is not read, with all it holds: `_UNSHOWN` for a journal's page.
        self.unshown = unshown
        #: The inline elements whose start and end are marked by `edge` in `parts`, and what
        #: marks the start and end of every other element and a comment, for the caller to
        #: read: neither for a journal's page.
        self.edged = edged
        self.edge = edge
        self.seam = seam
        self.parts: list[str] = []
        self._skipping: str | None = None
        self._depth = 0
        self._navigation = 0
        #: A link of a navigation bar ended, and nothing has come after it yet.
        self._after_link = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if self._skipping is not None:
            if tag == self._skipping:
                self._depth += 1
            return
        if tag in self.unshown:
            self._skipping, self._depth = tag, 1
            return
        self._navigation += tag == "nav"
        if tag in _BLOCKS or tag in ("br", "hr"):
            self.parts.append("\n")
            self._after_link = False
        elif tag == "a" and self._after_link:
            self.parts.append(" ")
            self._after_link = False
        self.parts.append(self.edge if tag in self.edged else self.seam)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.handle_starttag(tag, attrs)
        if tag not in ("br", "hr"):
            self.handle_endtag(tag)

    def handle_endtag(self, tag: str) -> None:
        if self._skipping is not None:
            if tag == self._skipping:
                self._depth -= 1
                if not self._depth:
                    self._skipping = None
            return
        if tag == "nav" and self._navigation:
            self._navigation -= 1
        if tag in _BLOCKS or tag == "br":
            self.parts.append("\n")
            self._after_link = False
        elif tag == "a" and self._navigation:
            self._after_link = True
        self.parts.append(self.edge if tag in self.edged else self.seam)

    def handle_comment(self, data: str) -> None:
        if self._skipping is None:
            self.parts.append(self.seam)

    def handle_data(self, data: str) -> None:
        if self._skipping is None:
            self.parts.append(data)
            self._after_link = self._after_link and not data


def _decoded(raw: bytes) -> str:
    """A web page's text. A byte-order mark says what the bytes are. Then bytes that are
    valid UTF-8 are read as UTF-8, before any declaration: a declaration left stale by a page
    converted since is common, and text in a legacy character set that is also valid UTF-8 is
    rare (where it is, its letters outside ASCII are read wrong, which a browser obeying the
    declaration would not do). Otherwise the character set the page declares, in a `<meta>` or
    in an XML declaration, either read in any web page whatever its suffix (`_CHARSET`, in
    its first 4096 bytes): UTF-16 read as UTF-8, since bytes it is declared in are not UTF-16
    (WHATWG's encoding standard), and Latin-1's names as windows-1252; with no declaration, or
    a name Python does not know, windows-1252. A byte not in it is read as U+FFFD."""
    if raw.startswith(codecs.BOM_UTF8):
        return raw[3:].decode("utf-8", errors="replace")
    if raw[:2] in (codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE):
        return raw.decode("utf-16", errors="replace")
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        pass
    declared = _CHARSET.search(raw[:4096])
    name = (declared.group(1) or declared.group(2)).decode("ascii").lower() if declared else ""
    if name.startswith("utf-16"):
        name = "utf-8"
    elif name in _AS_1252 or not name:
        name = "cp1252"
    try:
        return raw.decode(name, errors="replace")
    except LookupError:
        return raw.decode("cp1252", errors="replace")


#: What a browser, a word processor or a screenshot saves that is not a page this reads: a
#: page saved as a single file, a document, an archive, an image.
NOT_PAGES = frozenset({
    ".mhtml", ".mht", ".webarchive", ".rtf", ".doc", ".docx", ".odt", ".pages", ".epub",
    ".zip", ".png", ".jpg", ".jpeg", ".gif", ".webp",
})  # fmt: skip


def page_text(path: Path) -> str:
    """The text of a journal's page as the profile stores it, from the file the author has:
    a page saved from a browser as a web page (.html, .htm, .xhtml) or printed to PDF
    (.pdf), or its text: a file named as text (.txt, .md, .rst, .csv, .json, .xml, .bib,
    .nbib, .ris), or one whose name has no suffix this knows, a dot inside the name ("J. Clin.
    Oncol") or a date ("bmj-open-2026.11.26") among them, read as having none. A page saved
    as a single file, a document, an archive or an image (`NOT_PAGES`) is refused.

    A web page is read in the character set a browser reads it in (`_decoded`), and keeps
    its words as a browser shows it opened out (`_Shown`): no script, style, comment, title,
    `<template>` or `<noscript>`, and each section folded away kept; each block on a line of
    its own, and inline markup joining its words, so that "Follow the <a>ICMJE
    recommendations</a>." is the sentence the author copies; a block's end is a line's, and
    the page has no empty line. A PDF is read in reading order
    (`literature.sources._read_pdf`), one column after the other, a run of empty lines between
    its paragraphs read as one. Each line of either has its white space folded to one space.
    Text is kept as it is written, with LF line endings.

    Raises UnreadableSource for a file of `NOT_PAGES`, and for a PDF nothing here reads;
    UnicodeDecodeError for text that is not UTF-8."""
    from manuscript_guard.literature.sources import (
        HTML_SUFFIXES,
        PDF_SUFFIXES,
        UnreadableSource,
        _read_pdf,
    )

    suffix = path.suffix.lower()
    if suffix in HTML_SUFFIXES:
        shown = _Shown()
        shown.feed(shortened(_decoded(path.read_bytes())))
        shown.close()
        folded = (" ".join(line.split()) for line in "".join(shown.parts).splitlines())
        kept = [line for line in folded if line]
        return "\n".join(kept) + "\n" if kept else ""
    if suffix in NOT_PAGES:
        raise UnreadableSource(
            f"{path.name}: a {suffix} file is not a page this reads; save the page from your "
            "browser as \"Webpage, HTML only\", or print it to PDF"
        )
    if suffix not in PDF_SUFFIXES:
        # A text file, or one whose name has no suffix known here.
        return path.read_text(encoding="utf-8").replace("\r\n", "\n")
    text = _read_pdf(path, layout=False)
    lines: list[str] = []
    for line in (" ".join(line.split()) for line in text.splitlines()):
        if line or (lines and lines[-1]):
            lines.append(line)
    while lines and not lines[-1]:
        lines.pop()
    return "\n".join(lines) + "\n" if lines else ""


@dataclass(frozen=True)
class Stored:
    """A page `store_page` stored, or found stored already."""

    path: Path
    digest: str
    lines: int
    #: Where the profile records its digest (`Page.under`): () for the instructions page.
    blocks: tuple[str, ...]
    #: False where the same text was stored already, and nothing was written.
    written: bool


def _a_link(path: Path) -> bool:
    """Whether `path` is itself a link, a symbolic one or a junction, live or dangling."""
    try:
        status = os.lstat(path)
    except OSError:
        return False
    reparse = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
    return stat.S_ISLNK(status.st_mode) or bool(
        getattr(status, "st_file_attributes", 0) & reparse)  # fmt: skip


def _inside(path: Path, root: Path) -> bool:
    """Whether `path` is under `root` as it is written, its `..` taken off as text and no link
    followed: a `page_file` or a journal's name leading out of the project is refused, and a
    sources folder the author has linked to a shared one is not."""
    written = os.path.normcase(os.path.abspath(path))
    base = os.path.normcase(os.path.abspath(root))
    try:
        return os.path.commonpath([written, base]) == base
    except ValueError:  # on another drive
        return False


def read_page(saved: Path) -> str:
    """The text of a page to be stored (`page_text`). Raises PageRefused where it holds none, and
    what `page_text` raises."""
    text = page_text(saved)
    if not any(character.isalpha() for character in text):
        raise PageRefused(
            f"{saved.name} holds no text: it is not the journal's page. A page saved while a "
            "bot check stood in its place is the check's page; open the page in a browser, "
            "wait until it shows the instructions, and save it then. A PDF of scanned pages "
            "has no text to read."
        )
    return text


def store_page(project: Project, saved: Path, slug: str, page: str | None = None, *,
               replace: bool = False) -> Stored:  # fmt: skip
    """Write the text of `saved` (`page_text`) where the profile of `slug` reads its page:
    its `page_file`, or else `profiles/journals/sources/<slug>.txt`; with `page`, the page
    of its own a block names, as `reread` takes it. A page already stored is replaced only
    with `replace`, the same text being no change.

    For a page the journal's site keeps from a script behind a bot check: the author saves
    it from their own browser, and this stores it. Only ever under the project's root, as the
    path is written (`_inside`): a `page_file` or a journal's name that leads out of it
    (`../`, a path of its own) is refused, since a page was only read from there before it
    was written there; and never through a link at the page's own file (`_a_link`), live or
    dangling. A folder on the way that is a link, a sources folder linked to a shared one, is
    written through as the author linked it.

    Raises PageRefused where the profile cannot be read, the place is outside the project,
    the file holds no text or the page cannot be written; AnotherPageStored where another
    page is stored and `replace` is not given; LookupError where `page` is no page of the
    profile's; and what `page_text` raises, OSError among it."""
    from manuscript_guard.gates.journal import profile_path

    named = profile_path(project, slug)
    try:
        document = read_structured(named) if named else {}
    except ContractError as exc:
        raise PageRefused(f"{_where(named, project)} cannot be read, so where it stores its "
                          f"page is not known: {exc}") from None  # fmt: skip
    if not isinstance(document, dict):
        raise PageRefused(f"{_where(named, project)} is not a profile, so where it stores its "
                          "page is not known")  # fmt: skip
    pages = pages_of(project, slug, document)
    chosen = pages[0] if page is None else next(
        (one for one in pages if _named_by(one, page, project)), None)  # fmt: skip
    if chosen is None:
        raise LookupError(f"{page} is no page of the profile; its pages: "
                          f"{', '.join(_where(one.path, project) for one in pages)}")  # fmt: skip
    if chosen.away:
        raise PageRefused(
            f"{_where(chosen.path, project)} is on another computer, and a journal's page is "
            "stored only in the project: name a page_file under the project's folder, or a "
            "journal by its slug"
        )
    if _a_link(chosen.path):
        raise PageRefused(
            f"{_where(chosen.path, project)} is a link, and a page is never written through "
            "one, which would write where it points: remove the link, or name the file it "
            "points to as the page_file"
        )
    if not _inside(chosen.path, project.root):
        raise PageRefused(
            f"{chosen.path} is outside the project, and a journal's page is stored only in it: "
            "name a page_file under the project's folder, or a journal by its slug"
        )
    text = read_page(saved)
    blocks = chosen.under
    digest = page_digest(text)
    try:
        old = chosen.path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        old = None
    if old is not None and page_digest(old) == digest:
        return Stored(chosen.path, digest, text.count("\n"), blocks, False)
    if chosen.path.exists() and not replace:
        raise AnotherPageStored(
            f"another page is stored at {_where(chosen.path, project)}, and every quote of the "
            "profile is held to it. Read the two against each other first, then store this one "
            "with --replace"
        )
    try:
        chosen.path.parent.mkdir(parents=True, exist_ok=True)
        chosen.path.write_bytes(text.encode("utf-8"))
    except OSError as exc:
        raise PageRefused(f"{_where(chosen.path, project)} could not be written: "
                          f"{exc.strerror or exc}") from None  # fmt: skip
    return Stored(chosen.path, digest, text.count("\n"), blocks, True)


def _named_by(page: Page, given: str, project: Project) -> bool:
    """Whether the `--page` typed is this page of the profile's: by the name alone where either
    is on another computer, which resolving would look for."""
    if page.away or other_computer(given, project.root):
        return page.path == project.root / given
    return _same(page.path, project.root / given)


def _same(one: Path, other: Path) -> bool:
    """Whether two paths name one file, written as they may be: `a/../b` and `b`."""
    try:
        return one.resolve() == other.resolve()
    except OSError:
        return one == other


def _cell(text: str) -> str:
    return " ".join(text.split()).replace("|", "\\|")


def _where(page: Path, project: Project) -> str:
    """The page's path as said: from the project's root where it is in the project."""
    try:
        return page.relative_to(project.root).as_posix()
    except ValueError:
        return page.as_posix()


def _on_page(page: str, quote: str) -> bool:
    """Whether a quote is on the page as the words it is, folded as G7 folds a quote
    (`contains`): not the end of a longer number or word, nor the start of one. "50 words" is
    in "250 words" as characters, and is not what the page says."""
    return next(standing(normalise(page).lower(), normalise(quote).lower()), None) is not None


def standing(page: str, words: str) -> Iterator[int]:
    """Where `words` begin on `page`, both folded, each time they stand there as the words they
    are: neither end inside a longer number or word."""
    at = page.find(words) if words else -1
    while at >= 0:
        before = page[at - 1] if at else ""
        after = page[at + len(words) : at + len(words) + 1]
        if not (words[0].isalnum() and before.isalnum()) and not (
            words[-1].isalnum() and after.isalnum()
        ):
            yield at
        at = page.find(words, at + 1)


#: A number's digits, not inside a longer number: 13500, 3500.5 and 3,5000 do not state 3500.
_DIGITS = r"(?<![0-9.,]){}(?![.,]?[0-9])"
#: A group of one or two digits and a space, before a group of three: "3 500" and "12 500"
#: are thousands, and do not state 500. "3500 250" and "900 150", a limits table saved as
#: text, state 250 and 150: no journal's limit runs to 100,000.
_GROUP_BEFORE = re.compile(r"(?:\A|[^0-9.,])[0-9]{1,2} \Z")
#: A space and a group of three digits, after a group of one or two: the group before is
#: the number's thousands, and is no number of its own. "3 500 words" does not state 3 (F12
#: of the Known-gaps triage; Basile, 2026-12-10). The space is one, as `normalise` leaves
#: an ordinary, a thin or a no-break one; `_APART` keeps any other white space from it.
_GROUP_AFTER = re.compile(r" [0-9]{3}(?![0-9])")
#: White space between two numbers that sets no thousands off: a tab, a line break or
#: several spaces, as a table of limits copied from a page has between its cells ("6\t150").
#: `normalise` would make it the one space `_GROUP_AFTER` reads (round 1 of #1013).
_APART = re.compile(
    r"(?<=[0-9])(?![ \u00a0\u2009\u202f][0-9])"
    r"\s+(?=[0-9])"
)
#: A number's word, not inside a longer word: "fourteen" and "fourfold" do not state 4.
_WORD = r"\b{}\b"


def _forms(value: int) -> set[str]:
    """The ways a page writes a number in digits: with or without a separator of thousands."""
    return {str(value), f"{value:,}", f"{value:,}".replace(",", " ")}


#: A number that is not whole, as its digits: "2.5" or "2.50", or with a comma, "2,5" or
#: "2,50"; not inside a longer number, and not a comma before three digits, a separator of
#: thousands ("2,500").
_DECIMAL = r"(?<![0-9.,]){}(0*)(?![0-9]|[.,][0-9])"
#: The marks a page writes a decimal with: a point, or a comma (round 2 of #464).
_DECIMAL_MARKS = (".", ",")
#: Between the two parts of a ratio: a colon, a multiplication sign, an x or a slash, with
#: spaces or none, or "by" between spaces ("16:9", "16 : 9", "16 x 9", "16/9", "16 by 9").
_RATIO_SIGN = r"(?:[ \t]*[:x/" + chr(0xD7) + r"][ \t]*|[ \t]+by[ \t]+)"
#: Every sign of `_RATIO_SIGN` but the slash, which a date writes too.
_RATIO_MARK = r"(?:[ \t]*[:x" + chr(0xD7) + r"][ \t]*|[ \t]+by[ \t]+)"
#: An aspect ratio's two parts, in their order, neither inside a longer number nor a longer
#: ratio or date: "1:16:9", "16:9:4", "16/9/2026" and "2026/16/9" do not state 16:9. A
#: label's colon ("ratio:16:9") and a slash between two ratios ("4:3/16:9") do not hide it:
#: only a slash ratio is refused beside another slash (fix-only round of #464).
_RATIO = (r"(?:(?<![0-9.,])(?<![0-9]:){0}" + _RATIO_MARK.replace("{", "{{")
          + r"{1}(?![0-9]|[.,:][0-9])"
          r"|(?<![0-9.,])(?<![0-9][:/]){0}[ \t]*/[ \t]*{1}(?![0-9]|[.,:/][0-9]))")  # fmt: skip


def _decimal(value: float) -> str:
    """A number that is not whole as a page writes it in digits: 2.5, not 2.500000."""
    return f"{value:.10f}".rstrip("0")


def _states_ratio(quote: str, ratio: str) -> bool:
    """Whether a quote states an aspect ratio as the profile writes it ("16:9"): both its
    parts, in their order, with a colon, a multiplication sign, an x, a slash or "by" between
    them, neither inside a longer number or ratio. "5:2", "16:10" and "1:16:9" do not state
    16:9."""
    first, _colon, second = ratio.partition(":")
    pattern = _RATIO.format(re.escape(first), re.escape(second))
    return re.search(pattern, normalise(quote).lower()) is not None


def _states(quote: str, value: int | float) -> bool:
    """Whether a quote states a number: a whole one as digits, with or without a separator
    of thousands ("3500", "3,500", "3 500"), or as a word up to twenty; one that is not
    whole as its digits, with a point or a comma ("2.5", "2.50", "2,5")."""
    text = normalise(quote).lower()
    if isinstance(value, float) and not value.is_integer():
        point = _decimal(value)
        whole, _point, tenths = point.partition(".")
        for form in (f"{whole}{mark}{tenths}" for mark in _DECIMAL_MARKS):
            for found in re.finditer(_DECIMAL.format(re.escape(form)), text):
                after = len(tenths) + len(found.group(1))
                if "," not in form or after != 3:
                    return True
        return False
    value = int(value)
    # The same text with a bar where white space sets no thousands off: each number stands
    # in both, in the same order.
    apart = normalise(_APART.sub(" | ", quote)).lower()
    for form in _forms(value):
        digits = _DIGITS.format(re.escape(form))
        # A group of one or two digits holds no space, so it stands in both texts alike;
        # a form with a space in it ("3 500") stands in the first alone where a bar parts
        # it, and is read there as it was.
        leads = len(form) <= 2 and form.isdigit()
        there = re.finditer(digits, apart) if leads else None
        for found in re.finditer(digits, text):
            three = len(form) == 3 and form.isdigit()
            if three and _GROUP_BEFORE.search(text[: found.start()]):
                continue
            if there is not None and _GROUP_AFTER.match(apart, next(there).end()):
                continue
            return True
    if not 0 <= value < len(_WORDS):
        return False
    return re.search(_WORD.format(_WORDS[value]), text) is not None


#: The unit a rule's number is in, which ends its name: `figures.widths_mm`, `figures.min_dpi`.
_UNIT_OF = re.compile(r"_(mm|mb|pt|px|dpi)\Z")
#: Each unit as a page writes it after a number.
_WRITTEN = {
    "mm": r"mm\b|millimet(?:re|er)s?\b",
    "cm": r"cm\b|centimet(?:re|er)s?\b",
    "inch": r"inch(?:es)?\b|(?:(?<=[0-9])|(?<=[0-9]-))in\b|in\.|in\b(?= ?(?:[,;:()]|$)"
            r"| (?:wide|high|tall|deep|long|or|and|to|x|by)\b)",
    "pica": r"picas?\b",
    "pt": r"(?:points?|pts?)\b",
    "px": r"(?:pixels?|px)\b(?! ?(?:/|per\b))",
    "dpi": r"[dp]\.?p\.?i\b|(?:dots|pixels) ?(?:/|per) ?in(?:ch)?\b",
    "dots per cm": r"(?:dots|pixels) ?(?:/|per) ?(?:cm|centimet(?:re|er))\b",
    "kb": r"kb\b|kilobytes?\b",
    "mb": r"mb\b|megabytes?\b",
    "gb": r"gb\b|gigabytes?\b",
    "%": r"%|per ?cent\b",
}  # fmt: skip
#: How many of a rule's unit one of another is, and how near the two have to be. An inch is given to
#: a tenth, and a profile to a millimetre. A unit that is not here has no way into the rule's:
#: "1,050 pixels wide" states no width in millimetres.
_IN: dict[str, dict[str, tuple[tuple[float, ...], float]]] = {
    "mm": {"cm": ((10.0,), 1e-6), "inch": ((25.4,), 0.5), "pica": ((25.4 / 6,), 0.5),
           "pt": ((25.4 / 72,), 0.5)},
    "pt": {"mm": ((72 / 25.4,), 0.05), "cm": ((720 / 25.4,), 0.05), "inch": ((72.0,), 0.05)},
    "dpi": {"dots per cm": ((2.54,), 0.5)},
    "mb": {"kb": ((1 / 1000, 1 / 1024), 1e-3), "gb": ((1000.0, 1024.0), 1e-6)},
}  # fmt: skip
#: An "in" that may be inches, "3.5 in single columns", or a word, "supply 7 in TIFF format": the
#: number before it is read both ways.
_MAYBE_INCHES = r"in\b(?! (?:the|an?|each|total|all|any|this|your|order|which|number)\b)"
#: A whole number with its thousands set off, or any other. A comma before three digits sets off
#: thousands, as `_states` has it. Two groups at the most: with no end to them, a long row of
#: numbers takes seconds to read.
_SET_OFF = re.compile(r"[1-9][0-9]{0,2}(?:[, ][0-9]{3}){1,2}")
_PLAIN_NUMBER = (rf"(?<![0-9.,])(?:{_SET_OFF.pattern}(?![0-9])"
                 r"|[0-9]{1,5}(?:[.,][0-9]{1,3})?)")  # fmt: skip
#: Several numbers before one unit: "8.3 or 17.6 cm", "3.5-7 inches", "18 \u00d7 23 cm".
_BETWEEN = r" ?(?:, (?:and|or)|,|and|or|to|-|x|\u00d7|by) ?"
_NUMBERS = rf"(?P<numbers>(?:{_PLAIN_NUMBER}{_BETWEEN}){{0,4}}{_PLAIN_NUMBER})"
#: A part of an inch as a page writes one: "3 1/2", "3\u00bd", "3-1/2".
_PART = re.compile(r"(?<![0-9/.,])(?:([0-9]{1,3})[ \u00a0\u2009\u202f-]?)?"
                   r"(?:([\u00bc-\u00be\u2153-\u215e])"
                   r"|(?<![0-9])([1-9][0-9]?)/(2|3|4|8|16))(?![0-9/])")  # fmt: skip


def says_number(key: str, quote: str, value: int | float | str) -> bool:
    """Whether the quote of the rule `key` states a number of it, or its aspect ratio. A length and
    a file's size may be stated in another unit than the rule's: "8.9 cm" and "3.5 inches" state
    89 mm, and neither states 8.9 nor 3.5 of them."""
    if isinstance(value, str):
        return _states_ratio(quote, value)
    unit = _UNIT_OF.search(key)
    if unit is None:
        return _states(quote, value)
    own, found = unit[1], False
    rest = _PART.sub(_with_its_part, quote)
    for name, written in _WRITTEN.items():
        if name != own:
            rest, here = _without(written, _IN.get(own, {}).get(name, ((), 0)), rest, value)
            found = found or here
    maybe = own == "mm" and _without(_MAYBE_INCHES, _IN["mm"]["inch"], rest, value)[1]
    return found or maybe or _states(rest, value)


def _with_its_part(found: re.Match[str]) -> str:
    """A number with a part of one, as a decimal: "3 1/2" is "3.5"."""
    part = unicodedata.numeric(found[2]) if found[2] else int(found[3]) / int(found[4])
    return f"{int(found[1] or 0) + part:.3f}".rstrip("0").rstrip(".")


def _without(written: str, each: tuple[tuple[float, ...], float], text: str,
             value: float) -> tuple[str, bool]:  # fmt: skip
    """The text without its numbers in the unit `written`, and whether one of them is `value`, which
    `each` has the way to."""
    found = False
    ways, near = each

    def taken(run: re.Match[str]) -> str:
        nonlocal found
        for one in re.findall(_PLAIN_NUMBER, run["numbers"]):
            number = float(re.sub("[, ]", "", one) if _SET_OFF.fullmatch(one)
                           else one.replace(",", "."))  # fmt: skip
            found = found or any(abs(number * of - value) <= near for of in ways)
        return " | "

    plain = normalise(_APART.sub(" | ", text)).lower()
    after = re.sub(rf"{_NUMBERS} ?-?(?:{written})", taken, plain)
    # The unit first, as the head of a table has it: "Width (cm): 8.9". "In:" is a word there, and
    # "pixels per inch: 300" gives no inches.
    alone = rf"(?<![a-z0-9/])(?<!per )(?:{written})(?<!\bin) ?[:=]"
    first = rf"(?:\((?:{written})\) ?[:=]?|{alone}) ?{_NUMBERS}"
    return re.sub(first, taken, after), found


def _finding(code: str, severity: str, message: str, path: Path, hint: str) -> Finding:
    return Finding(gate=GATE, code=code, severity=severity, message=message, path=path,
                   hint=hint)  # fmt: skip
