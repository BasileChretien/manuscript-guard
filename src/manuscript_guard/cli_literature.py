"""The commands of the literature.

`passages`, `record`, `references`, `cite`, `sync-bib`, `sync-sources`, `lookup` and `search`:
what each does, and the arguments each takes. `cli.build_parser` calls the `add_...` functions
where it added these subcommands itself, so they stand in the order they stood in. Each takes
its command's function from `cli`, by name, as `build_parser` did.

Nothing here imports `cli` when it is loaded, since `cli` imports this module. What these
commands use of `cli`, a function that stayed there or a name `cli` binds when it is first
used, is looked up there when it is called (`_cli`).
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from types import ModuleType

from manuscript_guard.contracts import ContractError, load_project


def _cli() -> ModuleType:
    """`manuscript_guard.cli`, read when a command runs."""
    from manuscript_guard import cli

    return cli


def cmd_passages(args: argparse.Namespace) -> int:
    """List each cited statement with the passages recorded for the works it cites, as G7
    finds them. Writes nothing. Exit 2 where `passages.yaml` cannot be used: every statement
    would be listed as carrying none."""
    import json

    from manuscript_guard.gates.passages import survey_of
    from manuscript_guard.literature.passages import listing, rendered

    project, _ = load_project(args.path)
    found, report = survey_of(project)
    if report.failures:
        for finding in report.failures:
            print(f"manuscript-guard passages: {finding.message}", file=sys.stderr)
        return 2
    from manuscript_guard.literature.away import away

    sources = project.path("literature") / "sources"
    listed = listing(found, project.root, sources, missing=args.missing, away=away(project))
    print(json.dumps(listed, indent=2, ensure_ascii=False) if args.json else rendered(listed))
    return 0


#: What `read` gives, and the options each takes.
_READ = {"text": ("file", "section"), "results": (), "references": (), "code": ("file", "to")}


def cmd_read(args: argparse.Namespace) -> int:
    """Give a part of the paper as an agent is given it. Writes nothing. Exit 2 where what is
    asked for is not there, or is not given."""
    import json

    from manuscript_guard.agent_tools import code, text

    allowed = _READ[args.what]
    for name in ("file", "section", "to"):
        if getattr(args, name) is not None and name not in allowed:
            print(f"manuscript-guard read: {args.what} takes no --{name}", file=sys.stderr)
            return 2
    project, _ = load_project(args.path)
    try:
        if args.what == "code":
            said = code.listing(project, args.to) if args.file is None else \
                code.given(project, args.file, args.to)  # fmt: skip
        elif args.what == "text":
            whole = args.file is None and args.section is None
            said = text.outline(project) if whole else \
                text.passages(project, args.file, args.section)  # fmt: skip
        else:
            said = _usable(project, args.what)
    except (code.NotGiven, text.NotThere) as why:
        print(f"manuscript-guard read: {why}", file=sys.stderr)
        return 2
    print(json.dumps(said, indent=2, ensure_ascii=False) if args.json else _as_words(said))
    return 0


def _usable(project, what: str) -> dict:
    """The results the text can use, or the works it can cite."""
    from manuscript_guard.text.reader import LATEX, reader_for
    from manuscript_guard.usable import refused, usable, works

    latex = reader_for(project).format == LATEX
    if what == "references":
        return {what: works(project, latex)}
    return {what: usable(project, latex=latex)["results"], "left_out": refused(project)}


def _as_words(said: dict) -> str:
    """What `read` gives, for a person at a terminal."""
    if "text" in said:
        return said["text"]
    if "passages" in said:
        return "\n\n".join(one["text"].strip("\n") for one in said["passages"])
    lines = [f"{one['name']}\t{one['shown'] or ''}"
             for one in (*said.get("results", ()), *said.get("references", ()))]  # fmt: skip
    for file in said.get("files", ()):
        lines += [file["file"], *(f"  {'  ' * one['level']}{one['title'] or '(before a heading)'}"
                                  for one in file["sections"])]  # fmt: skip
    lines += said.get("scripts", ())
    left = [one if isinstance(one, str) else f"{one['file']}, {one['why']}"
            for one in said.get("left_out", ())]  # fmt: skip
    lines += [f"left out: {one}" for one in left]
    return "\n".join(lines) or "nothing"


#: What each kind of entry is made of: those it must be given, then those it may be.
_RECORDED = {
    "value": (("key", "value", "quote", "citekey", "locator"),
              ("display", "unit", "row", "column", "abstract_only")),
    "passage": (("sentence", "passage", "citekey", "locator"), ()),
    "search": (("search", "records", "on", "as_"), ("file", "why")),
}  # fmt: skip


def cmd_record(args: argparse.Namespace) -> int:
    """Record a value with its quotation in ledger.yaml, a passage in passages.yaml, or a run of
    a search with its rows, once G7 takes it. Exit 2 where it does not, or the entry is not
    whole, with nothing written."""
    from manuscript_guard.literature.recording import NotRecorded, record_passage, record_value

    needed, allowed = _RECORDED[args.kind]
    every = {name for both in _RECORDED.values() for names in both for name in names}
    given = {name: getattr(args, name) for name in every
             if getattr(args, name) is not None and getattr(args, name) is not False}  # fmt: skip
    lacking = [name for name in needed if name not in given]
    other = sorted(set(given) - {*needed, *allowed})
    if lacking or other:
        print(f"manuscript-guard record {args.kind}: "
              + "; ".join([*(f"--{_typed(name)} is needed" for name in lacking),
                           *(f"--{_typed(name)} is not part of a {args.kind}"
                             for name in other)]),
              file=sys.stderr)  # fmt: skip
        return 2
    project, _ = load_project(args.path)
    entry = {name: given[name] for name in (*needed, *allowed) if name in given}
    if args.kind == "search":
        return _record_search(project, entry)
    record = record_value if args.kind == "value" else record_passage
    try:
        path, copy, said = record(project, entry)
    except NotRecorded as refused:
        print(f"manuscript-guard: nothing was recorded.\n{refused}", file=sys.stderr)
        return 2
    print(f"recorded in {_from_root(project, path)}, from {copy}")
    if args.kind == "value":
        print(f"bind it in the manuscript as {{{{lit.{args.key}}}}}")
    for finding in said:
        print(f"note: {finding.message}" + (f"\n  {finding.hint}" if finding.hint else ""))
    return 0


def _typed(name: str) -> str:
    """An option as it is typed, by the name it is kept under."""
    return name.strip("_").replace("_", "-")


def _from_root(project, path: Path) -> str:
    # `paths.literature` may put the file outside the project.
    inside = path.is_relative_to(project.root)
    return (path.relative_to(project.root) if inside else path).as_posix()


def _record_search(project, entry: dict) -> int:
    from manuscript_guard.literature.recording import NotRecorded
    from manuscript_guard.literature.searches import EXPORTS, record_search

    try:
        path, run = record_search(project, entry)
    except NotRecorded as refused:
        print(f"manuscript-guard: nothing was recorded.\n{refused}", file=sys.stderr)
        return 2
    read = run["records_read"]
    print(f"recorded in {_from_root(project, path)}: {read} record{'' if read == 1 else 's'} read, "
          f"a row each in {path.with_suffix('.csv').name}")  # fmt: skip
    if run["files"]:
        print(f"{_from_root(project, path.parent / EXPORTS)}/ keeps the files as they came, out "
              "of git: they hold the publishers' abstracts")  # fmt: skip
    return 0


def cmd_references(args: argparse.Namespace) -> int:
    """Whether each cited work is still the one to cite: alone, a row per claim in scope;
    `--explain`, one entry; `--mark`, a claim marked; `--reading`, a reading filed and the
    rules run; `--refuse`, a proposed change refused; `--comments`, the proposals as Word
    comments; `--assess`, what a reply to one says; `--search`, the fixed searches for one
    entry run and recorded; `--replay`, the recorded searches run again as recorded. Exit 2
    where it will not do what it is asked, with the reason; `--search` and `--replay` exit 1
    where a source did not answer."""
    import json
    from dataclasses import asdict

    from manuscript_guard.currency import command
    from manuscript_guard.tracked import TrackedError

    project, _ = load_project(args.path)
    try:
        if args.readings and args.explain is None:
            raise command.Refused("--readings goes with --explain")
        if args.search is not None or args.replay is not None or _search_flags(args):
            return _references_search(project, args)
        if args.replaces is not None and args.reading is None:
            raise command.Refused("--replaces goes with --reading")
        if args.not_a_claim and args.novelty is None:
            raise command.Refused("--not-a-claim goes with --novelty")
        if args.novelty is not None:
            from manuscript_guard.currency import novelty_command

            if args.not_a_claim and not args.why:
                raise command.Refused("--not-a-claim needs --why, the reason")
            print(novelty_command.mark(project, args.novelty, args.as_, args.id, args.question,
                                       args.why if args.not_a_claim else None))  # fmt: skip
        elif args.hand_search is not None:
            from manuscript_guard.currency import novelty_search

            entry_id, file = args.hand_search
            print(novelty_search.hand_search(project, entry_id, Path(file), args.as_))
        elif args.mark is not None:
            words, key = args.mark
            print(command.mark(project, words, key, args.as_, args.id, args.question))
        elif args.reading is not None:
            print(command.file_reading(project, args.reading, replaces=args.replaces))
        elif args.refuse is not None:
            if not args.why or not args.as_:
                raise command.Refused("--refuse needs --why and --as, the reason and who "
                                      "refuses")  # fmt: skip
            print(command.refuse(project, args.refuse, args.why, args.as_))
        elif args.comments:
            return _currency_comments(project)
        elif args.assess is not None:
            from manuscript_guard.currency.replies import assess

            if args.reply is None or not args.says or args.quote is None or not args.as_:
                raise command.Refused("--assess needs --reply, --says, --quote and --as: the "
                                      "reply, what it says, its words and who read it")  # fmt: skip
            print(assess(project, args.assess, args.reply, args.says, args.quote, args.as_))
        elif args.explain is not None:
            print(command.explain(project, args.explain, readings=args.readings))
        else:
            rows, unplaced = command.listing(project)
            if args.json:
                print(json.dumps({"claims": [asdict(row) for row in rows],
                                  "unplaced": [entry.id for entry in unplaced]},
                                 indent=2, ensure_ascii=False))  # fmt: skip
            else:
                print(command.rendered(rows, unplaced,
                                       command.unplaced_replies(project, unplaced)))
    except (command.Refused, ContractError, FileExistsError, TrackedError) as exc:
        # TrackedError: the copy `--comments` wrote does not read as the build (`_check`).
        print(f"manuscript-guard references: {exc}", file=sys.stderr)
        return 2
    return 0


def _currency_comments(project) -> int:
    """`references --comments`: each unanswered proposal as a Word comment on its citing
    sentence, in a copy of the document for the authors (`currency.comments`)."""
    from datetime import datetime, timezone

    from manuscript_guard.build.document import relative_to_root
    from manuscript_guard.currency.comments import write_comments

    style = _cli()._journal_style(project, argparse.Namespace(csl=None, offline=True))
    when = datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    outcome = write_comments(project, csl=style, date=when)
    if not outcome.proposals:
        print("references: no proposed change waits for an answer; nothing written.")
        return 0
    for one in outcome.proposals:
        decision = one.entry.decision or {}
        said = f"{one.entry.id} @{one.entry.citekey}" + (f" {one.where}" if one.where else "")
        what = f"{decision.get('action')} {decision.get('candidate')}"
        print(f"  {said}: {what}: " + (f"not commented: {one.dropped}" if one.dropped
                                       else "commented on its sentence"))  # fmt: skip
    if outcome.report is not None and outcome.report.findings:
        print(outcome.report.render(project.root))
    for document in outcome.documents:
        shown = relative_to_root(project, document)
        print(f"\nwrote {shown}. It is for the authors, not for the journal: send it to them. "
              "A proposal is accepted by citing the work it names (add it in Zotero, then "
              "`manuscript-guard sync-bib`); to refuse one, reply to its comment with the "
              f"reason. `manuscript-guard import {shown} --apply` then files each reply under "
              "literature/currency/replies/, for `references --assess` to read.")  # fmt: skip
    if not outcome.documents:
        print("\nreferences: no comment could be placed; nothing written.")
    return 0


def _search_flags(args: argparse.Namespace) -> list[str]:
    """The flags of `references --search` and `--replay` given without either."""
    given = [("--terms", args.terms), ("--against", args.against),
             ("--forward", args.forward), ("--not-searched", args.not_searched),
             ("--dry-run", args.dry_run or None)]  # fmt: skip
    if args.mark is None and args.novelty is None:
        given.append(("--question", args.question))
    return [flag for flag, value in given if value is not None]


def _is_novelty(project, entry_id: str) -> bool:
    """Whether `entry_id` is an entry of kind `novelty`; False where there is no such entry,
    which the search then refuses with the reason."""
    from manuscript_guard.currency import command, records

    try:
        _document, raw = command._entry_of(project, entry_id)
    except command.Refused:
        return False
    return raw.get("kind") == records.NOVELTY


def _references_search(project, args: argparse.Namespace) -> int:
    """`references --search ID` and `--replay ID`: exit 0 where every source answered and
    every work found was fetched, 1 where one did not (it is to be run again), 2 where the
    search cannot be run as asked."""
    from manuscript_guard.currency import command, searching

    misplaced = _search_flags(args)
    if args.search is None and args.replay is None:
        raise command.Refused(f"{', '.join(misplaced)} go with --search or --replay")
    if args.not_a_claim:
        raise command.Refused("--not-a-claim goes with --novelty, not with --search or --replay")
    # Another action's flags were dropped without a word (the review of #531's merge, and
    # round 1 of #534).
    for action, flags in (("--assess", ("reply", "says", "quote")), ("--refuse", ("why",)),
                          ("--mark", ("id",)), ("--reading", ("replaces",))):  # fmt: skip
        given = [f"--{flag}" for flag in flags if getattr(args, flag) is not None]
        if len(given) == 1:
            raise command.Refused(f"{given[0]} goes with {action}, not with --search or --replay")
        if given:
            named = f"{', '.join(given[:-1])} and {given[-1]}"
            raise command.Refused(f"{named} go with {action}, not with --search or --replay")
    from manuscript_guard.currency import novelty_search

    novel = _is_novelty(project, args.replay or args.search)
    if args.replay is not None:
        if (args.terms or args.against or args.question or args.forward
                or args.not_searched):  # fmt: skip
            raise command.Refused("--replay runs the recorded searches as they were: it takes "
                                  "no --terms, --against, --forward, --not-searched or "
                                  "--question")  # fmt: skip
        run = (novelty_search.replay if novel else searching.replay)(
            project, args.replay, dry_run=args.dry_run)  # fmt: skip
    elif novel:
        if args.against is not None:
            raise command.Refused(f"{args.search} is a claim of novelty, whose search for the "
                                  "earlier study is phrased against the claim already: it "
                                  "takes no --against")  # fmt: skip
        run = novelty_search.run(project, args.search, terms_text=args.terms,
                                 forward=args.forward, not_searched=args.not_searched,
                                 by=args.as_, question=args.question,
                                 dry_run=args.dry_run)  # fmt: skip
    else:
        if args.forward is not None or args.not_searched is not None:
            raise command.Refused("--forward and --not-searched go with a claim of novelty "
                                  "(`references --novelty`), not with a cited work's entry")
        run = searching.run_search(project, args.search, terms_text=args.terms, by=args.as_,
                                   against_text=args.against, question=args.question,
                                   dry_run=args.dry_run)  # fmt: skip
    print("\n".join(run.lines))
    return 0 if run.whole else 1


def cmd_sync_bib(args: argparse.Namespace) -> int:
    """Rewrite literature/references.bib from what the manuscript cites."""
    from manuscript_guard.literature.written import Broken
    from manuscript_guard.text.reader import CitationsUnknown
    from manuscript_guard.zotero import ZoteroUnavailable

    project, _ = load_project(args.path)
    try:
        path, count = _cli().sync_bib(project)
    except (ZoteroUnavailable, CitationsUnknown, Broken) as exc:
        print(f"manuscript-guard: {exc}", file=sys.stderr)
        return 2
    if not count:
        print("every cited key is a work's DOI or PMID, whose entry `manuscript-guard lookup` "
              f"writes: Zotero was not asked, and {path} is as it was")  # fmt: skip
        return 0
    print(f"wrote {count} reference{'' if count == 1 else 's'} to {path}")
    return 0


def cmd_cite(args: argparse.Namespace) -> int:
    """How to cite the toolkit in the version that runs: its entry, for Zotero or a `.bib`."""
    import json

    from manuscript_guard import software

    entries = {"bibtex": software.bibtex(),
               "csl-json": json.dumps([software.csl()], indent=2, ensure_ascii=False) + "\n"}
    if args.format:
        print(entries[args.format], end="")
        return 0
    for name, entry in entries.items():
        print(f"{name}:\n\n{entry}")
    if software.released() is None:
        print("This copy records no release day for its version, so the entry gives none.")
    print(f"Add one to Zotero under the citation key {software.KEY}, or the BibTeX to "
          "literature/references.bib. `manuscript-guard cite --format bibtex` prints it alone.")
    return 0


def cmd_sync_sources(args: argparse.Namespace) -> int:
    """Copy each cited work's PDF, saved page or text from Zotero into literature/sources/, or
    each PDF of a folder named by DOI with `--from`, or of a folder of downloads matched by what
    each shows with `--inbox`; then fetch from the web each work none of them gave, unless
    `--no-fetch` or `--dry-run`."""
    from manuscript_guard.literature import copies, downloads, fetching, inbox

    project, _ = load_project(args.path)
    try:
        offered = (downloads.offer(project, args.source) if args.source is not None
                   else inbox.offer(project, args.inbox) if args.inbox is not None
                   else None)  # fmt: skip
        if args.dry_run or args.no_fetch:
            return _synced(project, args, offered, None)
        with fetching.for_project(project) as web:
            return _synced(project, args, offered, web)
    except (copies.NothingToCopy, downloads.FolderUnreadable) as exc:
        print(f"manuscript-guard: {exc}", file=sys.stderr)
        return 2


def _needing_a_copy(project, wanted: list) -> list:
    """The works still wanted that need a copy: not an `@software` or `@dataset` entry."""
    from manuscript_guard.checking.produce import _bib_records
    from manuscript_guard.literature.exceptions import needs_a_copy

    records = _bib_records(project)
    return [one for one in wanted if needs_a_copy(one.key, records.get(one.key))]


def _excepted_reasons(project) -> dict[str, str]:
    """The reason of each work whose exception a person signed, by key. One the file cannot
    give is `check`'s to say."""
    from manuscript_guard.literature.exceptions import read_exceptions

    try:
        works = read_exceptions(project).works
    except ContractError:
        return {}
    return {key: entry.reason for key, entry in works.items() if entry.signed}


def _synced(project, args: argparse.Namespace, offered, web) -> int:
    from manuscript_guard.literature import copies, fetching
    from manuscript_guard.zotero import ZoteroUnavailable

    try:
        outcomes = copies.sync(project, dry_run=args.dry_run, offered=offered, web=web,
                               second=fetching.second_items(project))  # fmt: skip
    except ZoteroUnavailable as exc:
        print(f"manuscript-guard: {exc}", file=sys.stderr)
        return 2
    asked = None
    # The inbox without the web, the command the literature-verify skill gives once the PDFs
    # are saved, lists the works still wanted with their links too: the skill's next step
    # gives them to the user (round 1 of #565: it ended with Zotero's advice). A dry run has
    # filed nothing, so its list would hold the works the inbox shows.
    inbox_only = offered is not None and offered.inbox and not args.dry_run
    if web is not None or inbox_only:
        wanted = fetching.still_wanted(project, copies.wanted_keys(project), web)
        asked = fetching.asked(_needing_a_copy(project, wanted), zotero=offered is None,
                               excepted=_excepted_reasons(project))  # fmt: skip
    for line in copies.report(outcomes, dry_run=args.dry_run, offered=offered, asked=asked):
        print(line)
    # Each page stored now, read for what it hides before an agent reads it.
    if not args.dry_run:
        stored = project.path("literature") / copies.FOLDER
        for one in outcomes:
            if one.name and one.status in (copies.COPIED, copies.UPDATED):
                _cli()._screened_first(stored / one.name)
    if args.dry_run and not args.no_fetch:
        print("Nothing was looked for on the web (--dry-run). Without it, each work with no "
              "full text is: its open copy, then its PDF through this computer's access, "
              "then the PDF at its entry's web address (the page itself where the work is a "
              "web page) or the Wayback Machine's copy of a gone one, else its "
              "abstract.")  # fmt: skip
    return 0


def cmd_lookup(args: argparse.Namespace) -> int:
    """Look up each cited reference's DOI and PMID, and write what came back."""
    from manuscript_guard.lookup import run as lookup

    project, _ = load_project(args.path)
    if sum(map(bool, (args.journals, args.registrations, args.paper, args.resources))) > 1:
        print("manuscript-guard: ask for one of --journals, --registrations, --paper and "
              "--resources", file=sys.stderr)  # fmt: skip
        return 2
    if args.resources:
        return _lookup_resources(project, args)
    if args.paper:
        return _lookup_paper(project, args)
    if args.journals:
        return _lookup_journals(project, args)
    if args.registrations:
        return _lookup_registrations(project, args)
    from manuscript_guard.gates.numbers import _is_latex
    from manuscript_guard.literature.written import Broken
    from manuscript_guard.text.reader import CitationsUnknown

    # A LaTeX manuscript's citations are read as G7 reads them (`text/reader.citation_uses`);
    # `why_no_manuscript` looks for Markdown only, and said a paper's `.tex` was not read.
    empty = None if _is_latex(project) else _cli().why_no_manuscript(project)
    bib = project.path("literature") / lookup.BIB_FILE
    if empty:
        print(f"manuscript-guard: nothing to look up: {empty}", file=sys.stderr)
        return 2
    try:
        # A part the LaTeX reader refuses hides the keys after it: "1 looked up", or "cites
        # nothing", would be said of a paper that cites more. Refused as `sync-bib` refuses.
        planned = lookup.plan(project, again=args.again, whole=True)
    except CitationsUnknown as exc:
        print(f"manuscript-guard: {exc}", file=sys.stderr)
        return 2
    except Broken as exc:
        print(f"manuscript-guard: {exc}, so nothing was looked up: put the two lines back as "
              "`lookup` wrote them, or remove both", file=sys.stderr)  # fmt: skip
        return 2
    # A key that is a work's identifier needs no references.bib: its entry is written.
    if not bib.is_file() and not any(one.written for one in planned):
        print(f"manuscript-guard: nothing to look up: there is no "
              f"{bib.relative_to(project.root).as_posix()}", file=sys.stderr)  # fmt: skip
        return 2
    due = [p for p in planned if not p.skipped]
    for one in planned:
        if one.skipped and one.skipped != "up to date":
            print(f"@{one.citekey}: not looked up: {one.skipped}")
    if not planned:
        print("the manuscript cites nothing, so nothing was looked up")
        return 0
    if args.dry_run:
        for one in due:
            ids = ", ".join(f"{k} {v}" for k, v in (("DOI", one.doi), ("PMID", one.pmid)) if v)
            what = f"look up {ids}" if ids else "search PubMed, Crossref and OpenAlex for its title"
            if one.arxiv:
                what = (f"ask DataCite about arXiv {one.arxiv}, and arXiv where DataCite does "
                        "not know it")  # fmt: skip
            if one.isbn:
                what = f"ask Open Library and Citoid about ISBN {one.isbn}"
            if one.doi and not one.pmid:
                what += ", and ask PubMed for the DOI's PMID"
            if one.written and one.pmid:
                what += ", and Crossref and OpenAlex about the DOI PubMed gives it"
            print(f"@{one.citekey}: would {what} ({one.again})")
        print(f"{len(due)} to look up, {len(planned) - len(due)} not; nothing was sent")
        keys = sum(1 for one in planned if one.written)
        if keys:
            print(f"{keys} key(s) cited by their identifier: their entries would be written "
                  "into literature/references.bib from the records")  # fmt: skip
        by_doi = sum(1 for one in due if one.doi and not one.pmid)
        if by_doi:
            # A search, and a summary where it finds one PMID: one or two requests each.
            print(f"{by_doi} DOI(s) with no PMID would each add one or two requests to "
                  f"PubMed ({by_doi} to {2 * by_doi}), for the PMID and its record")
        return 0
    try:
        written = lookup.run(
            project, planned, credentials=lookup.Credentials.from_environment(project)
        )
    except Broken as exc:
        print(f"manuscript-guard: {exc}; the records are written, and no entry is: put the "
              "two lines back as `lookup` wrote them, or remove both", file=sys.stderr)  # fmt: skip
        return 2
    late = sum(
        1
        for _one, record, _path in written
        if any(s["status"] == "unresolvable" for s in record["sources"].values())
    )
    up_to_date = sum(1 for p in planned if p.skipped == "up to date")
    print(
        f"{len(written)} looked up, {up_to_date} up to date; records in "
        f"{(project.path('literature') / 'lookups').relative_to(project.root).as_posix()}/"
    )
    if late:
        print(
            f"{late} had an answer that did not come; `manuscript-guard lookup` asks again "
            "for those"
        )
        return 1
    return 0


def _search_filters(args: argparse.Namespace):
    """The filters as asked, or the reason they cannot be used."""
    from manuscript_guard.lookup.search import LANGUAGES, TYPES, Filters

    types = tuple(dict.fromkeys(t.strip() for given in args.type or [] for t in given.split(",")
                                if t.strip()))  # fmt: skip
    unknown = [t for t in types if t not in TYPES]
    if unknown:
        return f"no type {', '.join(map(repr, unknown))}; the types are {', '.join(TYPES)}"
    language = args.language.strip().lower() if args.language else None
    if language and language not in LANGUAGES:
        return (f"no language {args.language!r}; give it in two letters, one of "
                f"{', '.join(sorted(LANGUAGES))}")  # fmt: skip
    return Filters(since=args.since, types=types, language=language, limit=args.limit)


def cmd_search(args: argparse.Namespace) -> int:
    """Ask open registries for works a claim could cite. It proposes; it writes nothing."""
    import json

    from manuscript_guard.contracts.project import find_root
    from manuscript_guard.lookup import proposals
    from manuscript_guard.lookup.run import Credentials
    from manuscript_guard.lookup.search import folded_query

    query, problem = folded_query(args.query)
    if problem:
        print(f"manuscript-guard: {problem}", file=sys.stderr)
        return 2
    filters = _search_filters(args)
    if isinstance(filters, str):
        print(f"manuscript-guard: {filters}", file=sys.stderr)
        return 2
    project = None
    try:
        find_root(args.root or Path.cwd())
    except ContractError:
        if args.root is not None:
            raise
    else:
        project, _ = load_project(args.root or Path.cwd())
    credentials = Credentials.from_environment(project)
    if args.dry_run:
        for name, request in proposals.planned(query, filters, credentials, proposals.Services()):
            print(f"{proposals.NAMES[name]}: would ask {request.shown}")
        print("then PubMed for what each PMID it finds is, OpenAlex about the works it did not "
              "return, and Crossref about each preprint; nothing was sent")  # fmt: skip
        return 0
    result = proposals.run(query, filters, sort=args.sort, credentials=credentials)
    said = (json.dumps(proposals.as_json(result), indent=2, ensure_ascii=False)
            if args.json else proposals.render(result))  # fmt: skip
    if any(secret in said for secret in credentials.secrets):
        raise RuntimeError("the search's answer would have printed a key or the contact address")
    print(said)
    return 0 if proposals.answered(result) else 1


def _lookup_paper(project, args: argparse.Namespace) -> int:
    """`lookup --paper`: the paper's own DOI asked of Crossref, the answer kept for
    `communicate check`."""
    from manuscript_guard.communicate import Refused, require_enabled
    from manuscript_guard.lookup import paper_doi
    from manuscript_guard.lookup.run import Credentials

    try:
        require_enabled(project)
    except Refused as exc:
        print(f"manuscript-guard: {exc}", file=sys.stderr)
        return 2
    doi = paper_doi.doi_of(project)
    if doi is None:
        print("manuscript-guard: nothing to look up: paper.yaml gives no publication.doi",
              file=sys.stderr)  # fmt: skip
        return 2
    wrong = paper_doi.malformed(doi)
    if wrong:
        print(f"manuscript-guard: nothing was sent: paper.yaml's publication.doi, {doi}, is not "
              f"a DOI: {wrong}", file=sys.stderr)  # fmt: skip
        return 2
    why = paper_doi.why_asked(project, again=args.again)
    if not why:
        print(f"DOI {doi}: up to date; `--again` asks again")
        return 0
    if args.dry_run:
        print(f"DOI {doi}: would ask Crossref ({why}); nothing was sent")
        return 0
    record, _path = paper_doi.run(project, credentials=Credentials.from_environment(project))
    print("record in communication/lookups/")
    return 1 if record["crossref"]["status"] == "unresolvable" else 0


def _lookup_journals(project, args: argparse.Namespace) -> int:
    """`lookup --journals`: each ISSN of the shortlist asked of the NLM Catalog and DOAJ."""
    from manuscript_guard.contracts._schema import read_structured, validate
    from manuscript_guard.lookup import journals
    from manuscript_guard.lookup.run import Credentials
    from manuscript_guard.shortlist import issns, shortlist_path

    path = shortlist_path(project)
    document = read_structured(path)
    where = path.relative_to(project.root).as_posix()
    if document is None:
        print(f"manuscript-guard: nothing to look up: there is no {where}", file=sys.stderr)
        return 2
    checked = validate(document, "shortlist", path)
    if not checked.ok:
        print(checked.render(project.root), file=sys.stderr)
        print(f"manuscript-guard: {where} is not valid; nothing was looked up", file=sys.stderr)
        return 2
    wanted = issns(document)
    if not wanted:
        print(f"{where} gives no ISSN, so nothing was looked up")
        return 0
    due = journals.due(project, wanted, again=args.again)
    if args.dry_run:
        for issn in due:
            print(f"ISSN {issn}: would ask the NLM Catalog and DOAJ")
        print(f"{len(due)} to look up, {len(wanted) - len(due)} not; nothing was sent")
        return 0
    written = journals.run(project, due, credentials=Credentials.from_environment(project))
    late = sum(
        1
        for record, _path in written
        if any(s["status"] == "unresolvable" for s in record["sources"].values())
    )
    up_to_date = len(wanted) - len(due)
    print(f"{len(written)} looked up, {up_to_date} up to date; records in journals/lookups/")
    if late:
        print(f"{late} had an answer that did not come; `lookup --journals` asks again for those")
        return 1
    return 0


def _lookup_registrations(project, args: argparse.Namespace) -> int:
    """`lookup --registrations`: each registration paper.yaml lists asked of its registry."""
    from manuscript_guard.lookup import registrations

    planned = registrations.plan(project, again=args.again)
    if not planned:
        print("paper.yaml lists no registration, so nothing was looked up")
        return 0
    due = [p for p in planned if not p.skipped]
    for one in planned:
        if one.skipped and one.skipped != "up to date":
            print(f"{one.id or one.written}: not looked up: {one.skipped}")
    if args.dry_run:
        for one in due:
            print(f"{one.id}: would ask {registrations.NAMES[one.registry]} ({one.why})")
        print(f"{len(due)} to look up, {len(planned) - len(due)} not; nothing was sent")
        return 0
    written = registrations.run(project, planned)
    late = sum(1 for _one, record, _path in written if record["status"] == "unresolvable")
    up_to_date = sum(1 for p in planned if p.skipped == "up to date")
    print(f"{len(written)} looked up, {up_to_date} up to date; records in design/registrations/")
    if late:
        print(f"{late} had an answer that did not come; `lookup --registrations` asks again "
              "for those")  # fmt: skip
        return 1
    return 0


def _lookup_resources(project, args: argparse.Namespace) -> int:
    """`lookup --resources`: each RRID the manuscript types asked of the RRID resolver, and a
    cell line of Cellosaurus too; an answer that did not come is not recorded."""
    from manuscript_guard.contracts._schema import Unreadable
    from manuscript_guard.gates.numbers import _is_latex
    from manuscript_guard.lookup import resources
    from manuscript_guard.rrids import is_cell_line, unread_parts

    empty = None if _is_latex(project) else _cli().why_no_manuscript(project)
    if empty:
        print(f"manuscript-guard: nothing to look up: {empty}", file=sys.stderr)
        return 2
    try:
        planned = resources.plan(project, again=args.again)
    except Unreadable as exc:
        print(f"manuscript-guard: {exc}", file=sys.stderr)
        return 2
    for path, line, why in unread_parts(project):
        try:
            shown = path.relative_to(project.root).as_posix()
        except ValueError:  # `paths:` can put the manuscript outside the project
            shown = str(path)
        print(f"{shown}: not read past line {line} ({why}), so an RRID after it is not looked "
              "up")  # fmt: skip
    if not planned:
        print("the manuscript types no RRID, so nothing was looked up")
        return 0
    for one in planned:
        if one.skipped and one.skipped != "up to date":
            print(f"{one.rrid}: not looked up: {one.skipped}")
    due = [one for one in planned if not one.skipped]
    if args.dry_run:
        for one in due:
            also = ", and Cellosaurus" if is_cell_line(one.rrid) else ""
            print(f"{one.rrid}: would ask the RRID resolver{also} ({one.why})")
        print(f"{len(due)} to look up, {len(planned) - len(due)} not; nothing was sent")
        return 0
    written, late = resources.run(project, planned)
    up_to_date = sum(1 for one in planned if one.skipped == "up to date")
    print(f"{len(written)} looked up, {up_to_date} up to date; records in literature/rrids/")
    if late:
        print(f"{len(late)} were not recorded (no answer, or an answer of another shape); "
              "`lookup --resources` asks again for those")  # fmt: skip
        return 1
    return 0


def add_passages(sub: argparse._SubParsersAction) -> None:
    """Add `passages`, `record` and `references`."""
    passages = sub.add_parser(
        "passages",
        help="list each cited statement with the passage of the cited work that supports it",
        description="Lists each sentence of the manuscript that cites a work, with the "
        "stored copy of each work it cites and the passages literature/passages.yaml records "
        "for it, as G7 finds them: in the stored copy, not in it, or not checked. Passages "
        "whose sentence the manuscript no longer has are listed as stale. Writes nothing.",
    )
    passages.add_argument("path", nargs="?", type=Path, default=Path.cwd())
    passages.add_argument(
        "--missing",
        action="store_true",
        help="only the statements that carry no passage of any work they cite",
    )
    passages.add_argument("--json", action="store_true", help="the listing as JSON")
    passages.set_defaults(func=_cli().cmd_passages)

    read = sub.add_parser(
        "read",
        help="give a part of the paper as an agent is given it: the text by section, the "
        "results, the references, or a script of the analysis or a figure without its keys",
        description="Gives one part of the paper, as the tools of `mcp` give it to an agent. "
        "`text` lists the files of the text and their sections, or gives the section or the "
        "file it is asked for, as saved. `results` lists what the text can bind, and "
        "`references` the works it can cite. `code` lists the scripts of the analysis and the "
        "figures folders paper.yaml names, or gives the one it is asked for: never a data file, a "
        "database query, an output or a log; of a notebook, its code and its notes and nothing it "
        "printed; and with each key and password the tool recognises taken out. It gives no code "
        "where paper.yaml says "
        "that the data custodian restricts sending, unless they signed for the provider that "
        "--to names. Writes nothing.",
    )
    read.add_argument("what", choices=list(_READ), help="what to give")
    read.add_argument("path", nargs="?", type=Path, default=Path.cwd())
    read.add_argument(
        "--file", metavar="NAME",
        help="text, code: one file, by the name the list gives it",
    )  # fmt: skip
    read.add_argument("--section", metavar="TITLE", help="text: the section of that title, whole")
    read.add_argument(
        "--to", metavar="PROVIDER/MODEL",
        help="code: the model it goes to, where the data custodian restricts sending: it is given "
        "if they signed for that provider (`sign --finding G11/custodian/send-code-to/PROVIDER`)",
    )  # fmt: skip
    read.add_argument("--json", action="store_true", help="the same as JSON")
    read.set_defaults(func=_cli().cmd_read)

    record = sub.add_parser(
        "record",
        help="record a value from a stored source with its quotation, the passage that "
        "supports a citing sentence, or a search a person ran, once G7 takes it",
        description="Adds one entry to literature/ledger.yaml (`value`) or "
        "literature/passages.yaml (`passage`), and writes nothing where G7 would fail it or "
        "could not check it: the quotation or the passage has to be in the stored copy of the "
        "work, the value in the quotation, and the sentence in the manuscript, citing the work. "
        "Whether a passage supports its sentence is a person's judgement, and is never "
        "recorded here. `search` files one run of a search of literature/searches.yaml under "
        "literature/searches/, with a row for each record of the files the source gave (RIS, "
        "PubMed's format or CSV), and refuses it where they hold another number of records than "
        "the source showed, until --why says what makes the two differ.",
    )
    record.add_argument("kind", choices=list(_RECORDED), help="what to record")
    record.add_argument("path", nargs="?", type=Path, default=Path.cwd())
    record.add_argument("--citekey", help="value, passage: the work's citation key")
    record.add_argument(
        "--locator", help="value, passage: where in the work, such as 'Table 2, p. 415'"
    )
    record.add_argument("--key", help="value: its name, bound as {{lit.KEY}}")
    record.add_argument("--value", help="value: the number, such as 12.4, or the words")
    record.add_argument(
        "--display", help="value: how it is printed, such as '41 200' for 41200; as --value has "
        "it otherwise"
    )  # fmt: skip
    record.add_argument("--unit", help="value: its unit")
    record.add_argument("--quote", help="value: the words of the source that state it, copied")
    record.add_argument("--row", help="value: the row's label, where the quotation is a table row")
    record.add_argument("--column", help="value: the heading of its column, for a table row")
    record.add_argument(
        "--abstract-only", action="store_true",
        help="value: the stored copy is the work's abstract alone; one stored as "
        "<key>.abstract.txt is known for one",
    )  # fmt: skip
    record.add_argument(
        "--sentence", help="passage: the citing sentence, as `passages --json` gives it"
    )  # fmt: skip
    record.add_argument(
        "--passage", help="passage: the words of the work that support it, copied; [...] marks "
        "words left out"
    )  # fmt: skip
    record.add_argument("--search", metavar="ID", help="search: its id in literature/searches.yaml")
    record.add_argument(
        "--file", type=Path, action="append",
        help="search: a file the source gave; once for each where it gave several",
    )  # fmt: skip
    record.add_argument(
        "--records",
        type=_cli().Whole(0),
        metavar="N",
        help="search: how many records the source showed",
    )
    record.add_argument("--on", metavar="DAY", help="search: the day it was run, YYYY-MM-DD")
    record.add_argument("--as", dest="as_", metavar="PERSON", help="search: the person who ran it")
    record.add_argument(
        "--why", help="search: why the files hold another number of records than the source showed"
    )
    record.set_defaults(func=_cli().cmd_record)

    references = sub.add_parser(
        "references",
        help="whether each cited work is still the one to cite: claims, readings, decisions",
        description="Lists each claim in the scope of reference currency (a sentence and a "
        "work it cites that literature/currency.yaml marks, or whose lookup record says a "
        "later version came since) with how far its entry got. --mark adds a claim; "
        "--reading files a reading, sealed, and writes the rules' decision from two; "
        "--refuse records a person's refusal of a proposed change; --comments writes the "
        "proposals as Word comments in a copy for the authors, and --assess records what a "
        "reply to one says. --search runs the fixed "
        "searches for one entry and records each, and --replay runs the recorded ones again; "
        "they send the terms and the identifiers of the cited work and of the works found, "
        "never the question or a sentence of the manuscript. It also lists each claim of "
        "novelty or absence (\"no study has examined\") with how far its search got: --novelty "
        "marks one, --search runs its search for the earlier study (--terms, N1) and the look "
        "forward from the nearest work found (--forward, N2), and --hand-search files a "
        "search a person ran by hand. It calls no model.",
    )
    references.add_argument("path", nargs="?", type=Path, default=Path.cwd())
    action = references.add_mutually_exclusive_group()
    action.add_argument("--explain", metavar="ID",
                        help="one entry: its searches, how many readings are filed and what the "
                        "rules give")  # fmt: skip
    references.add_argument("--readings", action="store_true",
                            help="--explain: print each filed reading's fields and quotes too; "
                            "a reader still to read the entry leaves it off, since each reading "
                            "is made without seeing the others")  # fmt: skip
    action.add_argument("--mark", nargs=2, metavar=("WORDS", "@KEY"),
                        help="mark the sentence citing KEY that holds WORDS as a claim to check")
    action.add_argument("--novelty", metavar="WORDS",
                        help="mark the claim of novelty or absence that holds WORDS (\"no study "
                        "has examined\"), to be held to a recorded search for the earlier "
                        "study")  # fmt: skip
    references.add_argument("--not-a-claim", action="store_true",
                            help="--novelty: a person's word, with --why and --as, that the "
                            "sentence makes no claim about the literature")  # fmt: skip
    action.add_argument("--hand-search", nargs=2, metavar=("ID", "FILE"),
                        help="file a search a person ran by hand in a database the tool cannot "
                        "reach, for a claim of novelty (with --as, the person); it adds to the "
                        "record and never counts as N1 or N2")  # fmt: skip
    action.add_argument("--reading", type=Path, metavar="FILE",
                        help="file a reading, once and sealed, and run the rules for its entry")
    action.add_argument("--refuse", metavar="ID",
                        help="refuse an entry's proposed change (with --why and --as)")
    action.add_argument("--comments", action="store_true",
                        help="write each unanswered proposal as a Word comment on its sentence, "
                        "in build/currency/suggestions.docx, for the authors")  # fmt: skip
    action.add_argument("--assess", metavar="ID",
                        help="record what a reply in Word to ID's comment says (with --reply, "
                        "--says, --quote and --as); a refusal by an author answers the "
                        "proposal")  # fmt: skip
    references.add_argument("--reply", type=_cli().Whole(1), metavar="N",
                            help="--assess: the reply's number")
    references.add_argument("--says", choices=("refuses", "agrees", "other"),
                            help="--assess: what the reply says of the proposal")
    references.add_argument("--quote", help="--assess: the reply's words that say it, verbatim")
    references.add_argument("--why", help="--refuse, --not-a-claim: the reason")
    references.add_argument("--replaces", type=_cli().Whole(1), metavar="N",
                            help="--reading: the reading corrects its reader's reading N of "
                            "the entry, which the gate and the rules then read no longer; "
                            "without it, a further reading counts as one more")  # fmt: skip
    action.add_argument("--search", metavar="ID",
                        help="run the fixed searches for an entry (with --terms and --as) and "
                        "record each one")  # fmt: skip
    action.add_argument("--replay", metavar="ID",
                        help="run an entry's recorded searches again, as they were recorded")
    references.add_argument(
        "--as", dest="as_", metavar="PERSON",
        help="--refuse: who refuses; --mark, --novelty: who marks the claim; --assess: who read "
        "the reply; --search: who wrote the terms, a person or the model that wrote them; "
        "--hand-search, --not-a-claim: the person",
    )  # fmt: skip
    references.add_argument("--id", metavar="ID",
                            help="--mark: put this entry on the sentence again, where no "
                            "sentence reads as it does; KEY may be the work it proposes. "
                            "--novelty: put the claim into this entry, taking out its "
                            "sentences no claim reads as now")  # fmt: skip
    references.add_argument("--terms", metavar="TERMS",
                            help="--search: the terms, sent as written (300 characters at most)")
    references.add_argument("--against", metavar="TERMS",
                            help="--search: terms of the reader's own for evidence against the "
                            "sentence, run as steps S2 and S3 (S8)")  # fmt: skip
    references.add_argument("--forward", metavar="WORK",
                            help="--search, for a claim of novelty: in place of --terms, ask "
                            "OpenAlex for the works citing WORK (a DOI, a PMID or @key), the "
                            "nearest work found, newest first (N2)")  # fmt: skip
    references.add_argument("--not-searched", metavar="TEXT",
                            help="--search, for a claim of novelty: the databases and kinds of "
                            "work the search did not reach, in your words (required, never "
                            "\"none\")")  # fmt: skip
    references.add_argument("--question", metavar="QUESTION",
                            help="--search, --mark, --novelty: the claim written as a question "
                            "(F1), kept in the entry and never sent")  # fmt: skip
    references.add_argument("--dry-run", action="store_true",
                            help="--search, --replay: print the requests and send nothing")
    references.add_argument("--json", action="store_true", help="the listing as JSON")
    references.set_defaults(func=_cli().cmd_references)


def add_cite(sub: argparse._SubParsersAction) -> None:
    """Add `cite`, `sync-bib`, `sync-sources` and `lookup`."""
    cite = sub.add_parser(
        "cite", help="print how to cite manuscript-guard in the version that runs, as BibTeX and "
        "CSL-JSON; writes nothing",
    )  # fmt: skip
    cite.add_argument(
        "--format", choices=["bibtex", "csl-json"], help="print that one entry and nothing else"
    )
    cite.set_defaults(func=_cli().cmd_cite)

    syncbib = sub.add_parser("sync-bib", help="rewrite references.bib from Zotero")
    syncbib.add_argument("path", nargs="?", type=Path, default=Path.cwd())
    syncbib.set_defaults(func=_cli().cmd_sync_bib)

    syncsources = sub.add_parser(
        "sync-sources",
        help="copy each cited work's PDF or saved page from Zotero, or from a folder of PDFs, "
        "and fetch from the web each work with none: its open copy, its PDF through this "
        "computer's access, the PDF at its entry's web address (the page itself for a web "
        "page), else its abstract",
    )
    syncsources.add_argument("path", nargs="?", type=Path, default=Path.cwd())
    syncsources.add_argument(
        "--dry-run", action="store_true", help="say what would be copied, and copy nothing"
    )
    taken = syncsources.add_mutually_exclusive_group()
    taken.add_argument(
        "--from",
        dest="source",
        type=Path,
        metavar="FOLDER",
        help="take each PDF of a folder named by DOI, as auto-paper-harvester saves them, "
        "instead of asking Zotero",
    )
    taken.add_argument(
        "--inbox",
        type=Path,
        metavar="FOLDER",
        help="take each PDF directly in a folder, such as the browser's Downloads, that shows "
        "a cited work's DOI or title on its first pages, instead of asking Zotero",
    )
    syncsources.add_argument(
        "--no-fetch",
        action="store_true",
        help="look nothing up on the web: by default each work with no full text is fetched, "
        "its open copy, else its PDF through this computer's access, else the PDF at its "
        "entry's web address (the page itself for a web page) or the Wayback Machine's copy of "
        "a gone one, else its abstract",
    )
    syncsources.set_defaults(func=_cli().cmd_sync_sources)

    lookup = sub.add_parser(
        "lookup",
        help="look up each cited DOI and PMID, search by its title for a reference with "
        "neither, and keep what the registries said",
    )
    lookup.add_argument("path", nargs="?", type=Path, default=Path.cwd())
    lookup.add_argument(
        "--again", action="store_true", help="look up every cited reference, recorded or not"
    )
    lookup.add_argument(
        "--dry-run", action="store_true", help="say what would be looked up, and send nothing"
    )
    lookup.add_argument(
        "--journals",
        action="store_true",
        help="ask the NLM Catalog and DOAJ about each journal of journals/shortlist.yaml instead",
    )
    lookup.add_argument(
        "--registrations",
        action="store_true",
        help="ask ClinicalTrials.gov, the EU PAS register, OSF or ISRCTN about each registration "
        "paper.yaml lists instead, and keep the answers in design/registrations/",
    )
    lookup.add_argument(
        "--paper",
        action="store_true",
        help="ask Crossref about the paper's own DOI, paper.yaml's publication.doi, instead, "
        "and keep the answer in communication/lookups/ for `communicate check`",
    )
    lookup.add_argument(
        "--resources",
        action="store_true",
        help="ask the RRID resolver about each RRID the manuscript types, and Cellosaurus "
        "about each cell line among them, instead, and keep the answers in literature/rrids/",
    )
    lookup.set_defaults(func=_cli().cmd_lookup)


def add_search(sub: argparse._SubParsersAction) -> None:
    """Add `search`."""
    search = sub.add_parser(
        "search",
        help="ask PubMed, Europe PMC and OpenAlex for works a claim could cite; it proposes, "
        "and writes nothing",
    )
    search.add_argument("query", help="the topic, in a few words; it is sent as written")
    search.add_argument(
        "--since",
        type=_cli().Whole(1000, 9999),
        metavar="YEAR",
        help="works published from YEAR",
    )
    search.add_argument(
        "--type",
        action="append",
        metavar="TYPE",
        help="review, systematic-review, meta-analysis, guideline, rct, cohort or preprint; "
        "several are joined by OR (repeat, or separate with commas)",
    )
    search.add_argument("--language", metavar="CODE", help="in two letters, e.g. en")
    # The most is `lookup.search`'s MAX_LIMIT, which `tests/test_number_limits.py` holds it to:
    # the parser does not load the registries' client.
    search.add_argument(
        "--limit", type=_cli().Whole(1, 50), default=10, help="how many to show (default 10)"
    )
    search.add_argument(
        "--sort",
        choices=("relevance", "newest", "cited"),
        default="relevance",
        help="the order: the registries' relevance (default), year, or citation count",
    )
    search.add_argument("--json", action="store_true", help="the candidates as JSON")
    search.add_argument(
        "--dry-run", action="store_true", help="say what would be asked, and send nothing"
    )
    search.add_argument(
        "--root",
        type=Path,
        help="the paper project whose `lookup.contact` is sent; by default the one this "
        "folder is in, if any",
    )
    search.set_defaults(func=_cli().cmd_search)
