"""The commands that set a project up and say what to do next.

`init`, `setup`, `next`, `set`, `stages`, `journal`, `style`, `install-skills` and
`report-issue`: what each does, and the arguments each takes. `cli.build_parser` calls the
three `add_...` functions where it added these subcommands itself, so they stand in the order
they stood in. Each takes its command's function from `cli`, by name, as `build_parser`
did: a caller that puts another in its place there, as the tests of a crash do with
`cli.cmd_stages`, is given the one it put.

Nothing here imports `cli` when it is loaded, since `cli` imports this module: what these
commands use of `cli` is looked up when they are called (`_cli`).
"""

from __future__ import annotations

import argparse
import sys
from dataclasses import replace
from datetime import date
from pathlib import Path
from types import ModuleType

from manuscript_guard import __version__, left_out
from manuscript_guard.contracts import ContractError, load_project
from manuscript_guard.paper_edit import KEYS as PAPER_KEYS
from manuscript_guard.policy import DESCRIPTIONS, INTERNAL_REVIEW, STAGES, stage_index
from manuscript_guard.scaffold import (
    _DIRS,
    ENGLISHES,
    UNTITLED,
    git_lines_to_add,
    init_project,
    rules_to_add,
)


def _cli() -> ModuleType:
    """`manuscript_guard.cli`, read when a command runs."""
    from manuscript_guard import cli

    return cli


def _reread(project, new: Path, page: str | None = None) -> int:
    """`journal --reread`: the stored page against the page read again, and the rules whose
    quotes it no longer holds. Writes nothing: adopting the page is the author's."""
    from manuscript_guard.gates.journal_quotes import DIFF_LINES, page_text, reread
    from manuscript_guard.literature.sources import UnreadableSource

    try:
        # A page saved from a browser, as a web page or printed to PDF, is read as `--store`
        # stores it, so that the two compare as one text, and refused as it refuses it.
        if not new.exists():
            print(f"manuscript-guard: {new} does not exist", file=sys.stderr)
            return 2
        text = page_text(new)
    except (OSError, UnicodeDecodeError) as exc:
        print(f"manuscript-guard: {new} cannot be read as UTF-8 text: {exc}", file=sys.stderr)
        return 2
    except UnreadableSource as exc:
        print(f"manuscript-guard: {exc}", file=sys.stderr)
        return 2
    try:
        found = reread(project, text, page)
    except (LookupError, ValueError) as exc:
        print(f"manuscript-guard: {exc}", file=sys.stderr)
        return 2
    if found is None:
        print("manuscript-guard: paper.yaml names no journal with a profile to read the page "
              "for", file=sys.stderr)  # fmt: skip
        return 2
    if not found.diff:
        print("The page read again is the stored page, word for word.")
    else:
        shown = list(found.diff[:DIFF_LINES])
        print("\n".join(shown))
        if len(found.diff) > DIFF_LINES:
            print(f"... and {len(found.diff) - DIFF_LINES} more lines of difference")
    gone = [key for key, on_page in found.rules if not on_page]
    print()
    for key, on_page in found.rules:
        print(f"  {'still on the page' if on_page else 'NOT on the page  '}  {key}")
    print()
    if gone:
        print(f"{len(gone)} rule(s) quote words the page no longer has: read each again, and "
              "correct its value and its quote, or remove it.")  # fmt: skip
    stored = found.stored
    # A box records no date of its own: only the instructions page and the blocks that do.
    dated = "" if found.blocks and all(b.startswith("boxes.") for b in found.blocks) else (
        " and today's retrieved_on")  # fmt: skip
    inside = stored.is_relative_to(project.root)
    where = stored.relative_to(project.root).as_posix() if inside else str(stored)
    print(
        f"Read the difference for rules the page added, too. To adopt the page, store it over "
        f"{where} with `"
        + _journal_command(project, "--store", new, "--replace",
                           *(("--page", where) if found.blocks else ()))
        + f"`, then record page_sha256: {found.digest}{dated} in the "
        + (f"profile's {', '.join(found.blocks)}." if found.blocks else "profile.")
    )
    return 1 if gone else 0


def _journal_command(project, *words: object) -> str:
    """A `journal` command to paste: the project's folder where it is not the one the command
    is run from, and every path in double quotes, a name with a space in it among them."""
    shown = ["manuscript-guard", "journal"]
    try:
        here = Path.cwd().resolve() == project.root.resolve()
    except OSError:
        here = False
    if not here:
        shown.append(f'"{project.root}"')
    shown += [word if str(word).startswith("--") else f'"{word}"' for word in map(str, words)]
    return " ".join(shown)


def _store(project, args: argparse.Namespace, told) -> int:
    """`journal --store`: the text of a page the author saved, where the profile reads its
    page, and the digest to record of it. The journal is `--template`'s where it is given,
    the profile just started, and otherwise paper.yaml's target journal."""
    from manuscript_guard import cli_journal, journal_told
    from manuscript_guard.gates.journal_quotes import store_page

    slug = args.template or project.target_journal
    if not slug:
        return told.refused(
            journal_told.NO_JOURNAL,
            "--store needs the journal whose page it is: give --template <slug> to start its "
            "profile with the page, or set target_journal in paper.yaml",
        )
    try:
        stored = store_page(project, args.store, slug, args.page, replace=args.replace)
    except cli_journal.PAGE_ERRORS as exc:
        return cli_journal.page_refused(project, args.store, exc, told, args.page)
    inside = stored.path.is_relative_to(project.root)
    where = stored.path.relative_to(project.root).as_posix() if inside else str(stored.path)
    whose = f"profile's {', '.join(stored.blocks)}" if stored.blocks else "profile"
    if not stored.written:
        print(f"{where} already holds this page, unchanged; its page_sha256 is "
              f"{stored.digest}")  # fmt: skip
        return 0
    told.wrote.append(("page", stored.path))
    print(f"stored {where}: the text of {args.store.name}, {stored.lines} lines")
    print(
        "\nRead it before filling the profile from it: it is the page every rule's quote is "
        f"held to. Then record in the {whose}:\n"
        f"  page_sha256: {stored.digest}\n"
        f"  retrieved_on: {date.today().isoformat()}\n"
        "  source_url: the address of the page you saved"
    )
    return 0


def cmd_journal(args: argparse.Namespace) -> int:
    """Show the journal profiles available and the rules of the target's, start one, or keep its
    pages."""
    from manuscript_guard import journal_told

    return journal_told.answered(args, _journal)


def _journal(args: argparse.Namespace, told) -> int:
    from manuscript_guard import cli_journal, cli_journal_confirm, cli_journal_propose, journal_told
    from manuscript_guard.gates.journal import available_profiles
    from manuscript_guard.paths import SHIPPED_JOURNALS

    project, contract_report = load_project(args.path)
    if not contract_report.ok:
        print(contract_report.render(project.root))
        said = "; ".join(str(finding.message) for finding in contract_report.failures)
        told.error = (journal_told.NO_PROJECT, said)
        return 2
    told.project, told.slug = project, project.target_journal

    wrong = cli_journal.not_together(args)
    if wrong:
        return told.refused(journal_told.OPTIONS, wrong)
    for saved in (args.store, args.add):
        if saved is not None and not saved.exists():
            return told.refused(journal_told.PAGE, f"{saved} does not exist")
    if args.reread:
        return _reread(project, args.reread, args.page)
    if args.begin is not None:
        return cli_journal.begin(project, args, told)
    if args.add:
        return cli_journal.add(project, args, told)
    if args.propose:
        return cli_journal_propose.act(project, args, told)
    if cli_journal_confirm.asked(args):
        return cli_journal_confirm.act(project, args, told)
    if args.store and not args.template:
        return _store(project, args, told)

    if args.template:
        source = SHIPPED_JOURNALS / "TEMPLATE.yaml"
        target = project.root / "profiles" / "journals" / f"{args.template}.yaml"
        if target.exists():
            print(f"{target} already exists; not overwriting", file=sys.stderr)
            return 2
        # The page first: refused, it leaves no profile behind, and the same command can be
        # run again once the page is saved right.
        if args.store and _store(project, args, told):
            return 2
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(source.read_text(encoding="utf-8"), encoding="utf-8", newline="\n")
        print(f"created {target}")
        print(
            "\nFill it by reading the journal's own instructions page — the comments say what\n"
            "each field means and what to do when the page is silent. The answer to that last\n"
            "question is always to delete the line: an absent limit is not checked, and a\n"
            "guessed one is worse than none.\n"
            f"\nThen set `target_journal: {args.template}` in paper.yaml."
        )
        return 0

    chosen = project.target_journal
    print(f"target_journal: {chosen or '(none chosen)'}")
    found = available_profiles(project)
    print(f"profiles available: {', '.join(found) if found else 'none'}")
    if not found:
        print(
            "\nNone ship with the toolkit, on purpose: author guidelines change without\n"
            "announcement, so a rule compiled in would eventually be wrong and wrong silently.\n"
            "Start one with `manuscript-guard journal --template <slug>`, or with no rule in it\n"
            "with `manuscript-guard journal --begin <slug> --name <name> --url <address>`."
        )
    return cli_journal.show_rules(project, args, told)


def cmd_set(args: argparse.Namespace) -> int:
    """Write one setting of paper.yaml, keeping every comment and every other line."""
    from manuscript_guard.contracts import find_root
    from manuscript_guard.paper_edit import Refused, set_key, written

    try:
        path = find_root(args.path) / "paper.yaml"
    except ContractError as exc:
        print(f"manuscript-guard: {exc}", file=sys.stderr)
        return 2
    try:
        done = set_key(path, args.key, list(args.value))
    except Refused as exc:
        print(f"manuscript-guard: {path} is as it was, since {exc}", file=sys.stderr)
        return 2
    new = done.now
    if done.how == "unchanged":
        print(f"{path}: {args.key} is already {written(new)}; nothing written")
        return 0
    try:
        was = "not set" if done.before is None else written(done.before)
    except (TypeError, AttributeError):  # a value the schema refuses: a number, a mapping
        was = repr(done.before)
    print(f"{path}: {args.key} is now {written(new)} (it was {was})")
    back = args.key == "stage" and done.before in STAGES
    if back and STAGES.index(new) < STAGES.index(done.before):
        print(
            f"The stage moved back: a finding that starts to fail after {new}, up to "
            f"{done.before}, is now listed as not due."
        )
    if args.key == "stage" and stage_index(new) >= stage_index(INTERNAL_REVIEW):
        # The setting is written whatever these meet.
        try:
            _cli()._round_pages(load_project(path.parent)[0])
        except ContractError as exc:
            print(f"manuscript-guard: no co-author's checker page is written: {exc}",
                  file=sys.stderr)  # fmt: skip
    return 0


def cmd_next(args: argparse.Namespace) -> int:
    """What to do now, from one run of every gate; writes nothing but the digests of large
    inputs (`digest_cache`), and exits 0 once it has decided, whatever it found: `check` is
    the command whose exit says pass or fail."""
    from manuscript_guard import guide
    from manuscript_guard.guide.reading import with_programs

    why = left_out.refused(args.leave_out, args.keep_round)
    if why:
        print(f"manuscript-guard next: {why}", file=sys.stderr)
        return 2
    state = with_programs(guide.inspect(args.path, stage=args.stage))
    if state.kind == guide.PROJECT:
        without = left_out.asked(state.root, args.leave_out, args.keep_round)
        state = state if without is None else without.of_state(state)
    actions = guide.decide(state)
    if args.json:
        print(guide.to_json(state, actions))
    else:
        print(guide.render(state, actions, every=args.all))
    return 0


def cmd_setup(args: argparse.Namespace) -> int:
    """`setup questions`: what is still open, writing nothing, exit 0. `setup apply`: the
    project written from the answers, exit 0; 1 where a question is open or an answer cannot
    be written, with the files as they were; 2 where the folder cannot be set up at all."""
    from manuscript_guard import setup as setting_up
    from manuscript_guard.setup.folder import SetupRefused

    try:
        if args.verb == "questions":
            folder = setting_up.read_folder(args.path)
            asked = setting_up.ask(folder, setting_up.load_answers(folder.root))
            print(setting_up.asked_json(asked) if args.json else setting_up.asked_text(asked))
            return 0
        applied = setting_up.apply_answers(args.path, dry_run=args.dry_run)
    except SetupRefused as exc:
        print(f"manuscript-guard setup: {exc}", file=sys.stderr)
        return 2
    root = str(Path(args.path).resolve())
    print(setting_up.applied_json(applied, root) if args.json
          else setting_up.applied_text(applied))  # fmt: skip
    return 0 if applied.ok else 1


def cmd_stages(args: argparse.Namespace) -> int:
    """What each stage means, and what starts to bind at it."""
    from manuscript_guard.policy import BINDS_AT

    for stage in STAGES:
        codes = sorted(code for code, at in BINDS_AT.items() if at == stage)
        print(f"{stage}\n  {DESCRIPTIONS[stage]}")
        if codes:
            print(f"  starts to fail: {', '.join(codes)}")
        print()
    print("Anything not listed fails at every stage: a gate has to opt in to being")
    print("deferred, so adding one cannot accidentally make it optional.")
    return 0


def cmd_report_issue(args: argparse.Namespace) -> int:
    """A report of a failure of the tool's own, or of anything else, for the person to read,
    edit and post (`diagnostics.issue`). It sends nothing: it prints the report, writes it
    beside the records, and gives the address of the issue page with it filled in."""
    from manuscript_guard.diagnostics import crashes, issue
    from manuscript_guard.diagnostics.scrub import scrub

    _refuse_report_flags(args)
    if args.list:
        kept = crashes.records()
        print(issue.listing(kept) if kept else _nothing_recorded())
        return 0
    root = crashes.project_root()
    checked = None
    if args.about is not None:
        report, checked = _report_about(args, root)
    elif args.title is not None:
        report = issue.general(args.title, args.note, installed=__version__)
    else:
        record = _record_to_report(args.fingerprint)
        if record is None:
            return 1
        report = issue.from_record(record, with_message=args.with_message,
                                   installed=__version__, note=args.note)  # fmt: skip
    # Scrubbed whole, then cut: a cut could split an address the scrub would have caught. A
    # report about a gate had each part scrubbed before it was put together (`_report_about`).
    body = report.body if checked is not None else scrub(report.body, root=root)
    report = replace(report, title=issue.cut_title(scrub(report.title, root=root)),
                     body=issue.printable(body))  # fmt: skip
    _say_report(report, crashes.folder(), args.open, checked)
    return 0


def _report_about(args: argparse.Namespace, root: Path | None):
    """`--about`: a report about a gate or a command that got something wrong, and whether
    the snippet alone shows it (`diagnostics.about`). The snippet is scrubbed before anything
    reads it, so that the check, the test and the report all hold the text that is posted."""
    from manuscript_guard.diagnostics import about, issue
    from manuscript_guard.diagnostics.scrub import scrub

    try:
        gate = about.named(args.about, _commands_of_parser())
    except ValueError as exc:
        raise ContractError(f"report-issue: {exc}") from None
    code = args.flagged if args.flagged is not None else args.missed
    if code and not about.is_code(code):
        raise ContractError(f"report-issue: {code!r} is not a finding's code; give the code as "
                            "check prints it, such as unclassified-number, or none")  # fmt: skip
    def scrubbed(text: str | None) -> str | None:
        return None if text is None else issue.printable(scrub(text, root=root))

    # Each part is scrubbed before the report is put together, and the report is not scrubbed
    # again: run over the test's literal, the scrub read `t@x.org` after an escaped tab as an
    # address, and the literal no longer gave the snippet.
    asked = about.Asked(about=gate, flagged=args.flagged is not None, code=code or None,
                        snippet=scrubbed(_snippet(args)), said=scrubbed(args.said),
                        note=scrubbed(args.note))  # fmt: skip
    checked = about.check(asked)
    checked = replace(checked, line=scrubbed(checked.line))
    return about.report(asked, checked, installed=__version__), checked


def _snippet(args: argparse.Namespace) -> str:
    if args.snippet_file is not None:
        try:
            text = args.snippet_file.read_text(encoding="utf-8-sig")
        except (OSError, UnicodeDecodeError) as exc:
            raise ContractError(f"report-issue: {args.snippet_file} cannot be read as UTF-8 "
                                f"text: {exc}") from None  # fmt: skip
    else:
        text = args.snippet
    if not text.strip():
        raise ContractError("report-issue: the snippet is empty: give the smallest text that "
                            "shows what the gate got wrong")  # fmt: skip
    return text


def _commands_of_parser() -> list[str]:
    (commands,) = (action for action in _cli().build_parser()._actions
                   if isinstance(action, argparse._SubParsersAction))  # fmt: skip
    return list(commands.choices)


#: The flags that make `report-issue` a report about a gate, by the name argparse keeps them
#: under.
_ABOUT_FLAGS = (("--flagged", "flagged"), ("--missed", "missed"), ("--snippet", "snippet"),
                ("--snippet-file", "snippet_file"), ("--said", "said"))  # fmt: skip


def _refuse_about_flags(args: argparse.Namespace) -> None:
    """Refuse a report about a gate that is not one thing: one direction, one snippet."""
    given = [flag for flag, key in _ABOUT_FLAGS if getattr(args, key) is not None]
    if args.about is None:
        if given:
            raise ContractError(f"{given[0]} goes with --about, which names the gate or the "
                                "command the report is about")  # fmt: skip
        return
    other = [flag for flag, there in (("a fingerprint", args.fingerprint), ("--last", args.last),
                                      ("--with-message", args.with_message),
                                      ("--title", args.title is not None)) if there]  # fmt: skip
    if other:
        raise ContractError(f"--about writes a report about a gate or a command: give it without "
                            f"{other[0]}")  # fmt: skip
    if (args.flagged is None) == (args.missed is None):
        raise ContractError("--about needs one of --flagged (it reported something that is not "
                            "a defect) and --missed (it let a defect through)")  # fmt: skip
    if (args.snippet is None) == (args.snippet_file is None):
        raise ContractError("--about needs one of --snippet TEXT and --snippet-file FILE: the "
                            "smallest text that shows it")  # fmt: skip


def _refuse_report_flags(args: argparse.Namespace) -> None:
    """Refuse what `report-issue` would otherwise read one way and the person meant another."""
    asked = [flag for flag, given in (("a fingerprint", args.fingerprint), ("--last", args.last),
                                      ("--with-message", args.with_message),
                                      ("--title", args.title is not None),
                                      ("--note", args.note is not None),
                                      ("--open", args.open),
                                      ("--about", args.about is not None),
                                      *((flag, getattr(args, key) is not None)
                                        for flag, key in _ABOUT_FLAGS)) if given]  # fmt: skip
    if args.list and asked:
        raise ContractError(f"--list lists the records and takes nothing else: {asked[0]} "
                            "was given too")  # fmt: skip
    if args.fingerprint and args.last:
        raise ContractError("give a fingerprint or --last, not both")
    if args.title is not None and not args.title.strip():
        raise ContractError("--title is empty: say in a few words what the report is about")
    _refuse_about_flags(args)
    if args.title is not None and (args.fingerprint or args.last or args.with_message):
        raise ContractError("--title writes a report of something else: give it without a "
                            "fingerprint, --last or --with-message")  # fmt: skip


def _nothing_recorded() -> str:
    from manuscript_guard.diagnostics import crashes

    off = (f" (recording is off: {crashes.OFF} is set)" if crashes.folder() is None
           else "")  # fmt: skip
    return (f"No failure of the tool's own is recorded on this machine{off}. "
            '`manuscript-guard report-issue --title "..."` writes a report of something else.')


def _record_to_report(wanted: str | None) -> dict | None:
    """The record asked for, or the one met last; None, said, where there is none."""
    from manuscript_guard.diagnostics import crashes, issue

    kept = crashes.records()
    if not kept:
        print(_nothing_recorded(), file=sys.stderr)
        return None
    if wanted is None:
        record = kept[0]
    else:
        record, why = issue.find(kept, wanted)
        if record is None:
            raise ContractError(f"report-issue: {why}")
    if record["version"] != __version__:
        print(f"This was recorded under manuscript-guard {record['version']}, and "
              f"{__version__} is installed: run what failed again before reporting it, since "
              "it may be fixed.", file=sys.stderr)  # fmt: skip
    return record


def _say_report(report, folder: Path | None, open_page: bool, checked=None) -> None:
    """The report printed whole, written beside the records, and the two addresses; for a
    report about a gate, then whether the snippet alone shows the fault."""
    import webbrowser

    from manuscript_guard.diagnostics import issue

    print(f"Title: {report.title}\n")
    print(report.body)
    if checked is not None:
        # Said of a snippet that was read here; one that was not is said to be not checked.
        lead = "The snippet, read again on this machine: " if checked.read else ""
        print(f"{lead}{checked.line}.")
    written = None
    if folder is not None:
        from manuscript_guard.diagnostics.crashes import shown

        written = issue.write(report, folder)
        print(f"Written to {shown(written)}.")
    found = issue.links(report, issue.issues_page())
    if found is None:
        print("This installation does not name the project's issue page: open it from the "
              "README and paste the report.")  # fmt: skip
        return
    if found.search:
        print(f"Already reported? {found.search}")
    paste = "from the file above" if written else "from the report printed above"
    if found.shortened:
        print(f"The report is too long for the address: paste it {paste}.")
    print(f"Read the report above, then post it yourself: {found.new}")
    print("Nothing was sent.")
    if open_page:
        # A browser may cut a long address it is handed, so a long one opens with the title
        # only, and the body is pasted.
        cut = len(found.new) > issue.LONGEST_OPENED
        if cut and not found.shortened:
            print(f"The page opens with the title only: paste the report {paste}.")
        webbrowser.open(found.short if cut else found.new)


def cmd_style(args: argparse.Namespace) -> int:
    """Fetch the target journal's citation style from the CSL style repository, and keep it
    in the project for the offline build."""
    from manuscript_guard import journal_style
    from manuscript_guard.contracts._schema import read_structured
    from manuscript_guard.gates.journal import profile_path
    from manuscript_guard.lookup import styles

    project, _ = load_project(args.path)
    slug = project.target_journal
    path = profile_path(project, slug) if slug else None
    document = read_structured(path) if path is not None else None
    named = journal_style.profile_style(document) if isinstance(document, dict) else ""
    if not named:
        reason = (
            "paper.yaml names no target journal" if not slug
            else f"there is no profile for {slug}" if path is None
            else f"the profile of {slug} names no style (`references: {{csl: ...}}`)"
        )  # fmt: skip
        print(f"manuscript-guard: no style to fetch: {reason}", file=sys.stderr)
        return 2
    name = journal_style.style_name(named)
    if name is None:
        # Round 1 of #322: "vancouver.csl" was asked for as vancouver.csl.csl.
        stem = journal_style.name_of_file(named)
        file_named = f" (without its `.csl`: {stem!r})" if stem else ""
        print(
            f"manuscript-guard: {named!r} is not the name of a style in the CSL style "
            f"repository{file_named}, nor its zotero.org/styles URL; pass a style file to the "
            "build with `--csl FILE` instead",
            file=sys.stderr,
        )
        return 2
    record = journal_style.read_record(project, name)
    if record is not None and not journal_style.changed(project, record) and not args.again:
        print(f"{name}: kept since {record['retrieved_on']}, and unchanged; nothing was sent")
        return 0
    if args.dry_run:
        print(f"would fetch {name} from the CSL style repository; nothing was sent")
        return 0
    try:
        record = styles.store(project, name)
    except styles.NotFetched as exc:
        print(f"manuscript-guard: {exc}; nothing was written", file=sys.stderr)
        return 1
    parent = record.get("parent")
    where = journal_style.folder(project).relative_to(project.root).as_posix()
    print(
        f"stored {name}"
        + (f", and {parent['style']}, the style it depends on," if parent else "")
        + f" in {where}/{name}/; an offline build formats with it"
    )
    licence = record.get("licence") or (parent or {}).get("licence") or "see the files"
    print(
        "The styles are the CSL project's, under the licence each file names "
        f"({licence}): keep the notices in them."
    )
    return 0


def cmd_install_skills(args: argparse.Namespace) -> int:
    """Copy the skills to a folder an agent tool reads."""
    from manuscript_guard import skillcopy
    from manuscript_guard.contracts import find_root

    if args.dir is not None:
        folder = args.dir
    elif args.project:
        # A ContractError where there is no paper.yaml above here, which `main` prints.
        folder = skillcopy.project_folder(find_root(Path.cwd()))
    else:
        folder = skillcopy.user_folder()

    if args.dry_run and not args.remove:
        print("manuscript-guard: --dry-run goes with --remove", file=sys.stderr)
        return 2
    if args.verify or args.remove:
        return _skills_kept(skillcopy, folder, args)
    try:
        done = skillcopy.install(folder)
    except (skillcopy.SkillsMissing, skillcopy.StampUnreadable, OSError) as exc:
        print(f"manuscript-guard: {exc}", file=sys.stderr)
        return 2

    there = len(done.written) + len(done.unchanged)
    already = f" ({len(done.unchanged)} already there)" if done.unchanged else ""
    print(
        f"{there} skill{'' if there == 1 else 's'} of manuscript-guard {__version__} in "
        f"{folder}{already}"
    )
    for name in done.removed:
        print(f"removed {name}, which this release no longer has")
    if args.dir is None:
        print(
            "By their documentation, Codex, Gemini CLI, Mistral Vibe and Kimi Code CLI read "
            "`.agents/skills`. Start a new session of the agent tool to see them."
        )
    shared = args.dir is None and not args.project
    for name, why in done.left:
        print(
            f"manuscript-guard: {folder / name} {why}, so it was left as it is; "
            f"{skillcopy.way_forward(why, shared=shared)}",
            file=sys.stderr,
        )
    return 1 if done.left else 0


def _skills_kept(skillcopy, folder: Path, args: argparse.Namespace) -> int:
    """`install-skills --verify` and `--remove`: what a folder holds of the copied skills,
    and taking them away. Exit 1 where something is not as it was copied, or not there."""
    try:
        if args.verify:
            checked = skillcopy.verify(folder)
        else:
            done = skillcopy.remove(folder, dry_run=args.dry_run)
    except (skillcopy.StampUnreadable, OSError) as exc:
        print(f"manuscript-guard: {exc}", file=sys.stderr)
        return 2
    if args.verify:
        if checked.version is None:
            print(f"no skills of manuscript-guard in {folder}: it has no stamp")
            return 1
        print(
            f"{len(checked.matching)} skill(s) of manuscript-guard {checked.version} in "
            f"{folder} are as they were copied"
        )
        for name, why in checked.edited:
            print(f"{folder / name} {why}")
        for name in checked.missing:
            print(f"{folder / name} {skillcopy.GONE}")
        return 1 if checked.edited or checked.missing else 0
    if done is None:
        print(f"nothing to remove: {folder} has no stamp, so nothing in it is manuscript-guard's")
        return 0
    verb = "would remove" if args.dry_run else "removed"
    for name in done.removed:
        print(f"{verb} {folder / name}")
    for name in done.missing:
        print(f"{folder / name} {skillcopy.GONE}, so there was nothing to remove")
    for name, why in done.left:
        print(
            f"manuscript-guard: {folder / name} {why}, so it was left as it is; delete it "
            "yourself if it should go",
            file=sys.stderr,
        )
    if done.stamp_removed:
        print(f"{verb} {folder / skillcopy.STAMP}")
    elif not args.dry_run:
        print(f"kept {folder / skillcopy.STAMP}, which now records only what was left")
    if args.dry_run:
        print("nothing was changed")
    return 1 if done.left else 0


def _adds_workflow_only(args: argparse.Namespace) -> bool:
    """`init --github-actions` where a `paper.yaml` is: the workflow, and nothing else."""
    return bool(getattr(args, "github_actions", False)) and (
        Path(args.path) / "paper.yaml"
    ).is_file()


def _said_of_workflow(made) -> str:
    """What `init` says of the workflow it wrote, or found there."""
    if not made.written:
        return (f"{made.path} was already there, and was left as it was: it checks the "
                "folder its `path:` names")  # fmt: skip
    pin = f"BasileChretien/manuscript-guard@v{__version__}"
    said = [f"created {made.path}, which runs check and build with {pin}, the version "
            "installed here"]  # fmt: skip
    if made.repository is None:
        said.append(
            "No git repository holds this project yet, and GitHub reads a workflow only at "
            "the root of one: make this folder that root (`git init` here), or move .github/ "
            "to the root and set `path:` in the workflow to this folder from there."
        )
    elif made.folder != ".":
        said.append(
            f"The project is the folder {made.folder} of the repository at "
            f"{made.repository}, so the workflow is at that repository's root, where GitHub "
            "reads it, and checks that folder."
        )
    return "\n".join(said)


def _init_workflow_only(args: argparse.Namespace) -> int:
    """`init --github-actions` in a project set up already: its workflow, and nothing else."""
    from manuscript_guard.github_workflow import write_github_workflow

    given = {
        "--title": args.title is not None,
        "--latex": args.latex,
        "--english": args.english is not None,
        "--from": args.from_docx is not None,
    }
    others = [flag for flag, said in given.items() if said]
    if others:
        print(f"manuscript-guard init: this project is set up already, and --github-actions "
              f"adds only its workflow, so {', '.join(others)} would do nothing; nothing was "
              "made. Give --github-actions alone", file=sys.stderr)  # fmt: skip
        return 2
    print(_said_of_workflow(write_github_workflow(Path(args.path), __version__)))
    return 0


#: Why each line `init` prints for a repository's own git files belongs there.
#: Why each line of `.gitattributes` belongs there: one reason a line, said for those missing.
_ATTRIBUTE_LINES = {
    "* text=auto eol=lf": "it does not check text out with LF line endings everywhere, and "
                          "manuscript-guard's digests, taken over the bytes, then differ "
                          "between machines and read as edits nobody made",
    "*.svg binary": "it does not keep SVG figures byte for byte: svglite on Windows writes "
                    "them with CRLF, and normalised to LF a figure is no longer the file its "
                    "render record and its review hold, so both read as changed in another "
                    "checkout",
}  # fmt: skip


def _say_git_lines(wanted: dict[str, list[str]], root: Path) -> None:
    """What `init` says of an existing .gitignore or .gitattributes that lacks a line the
    project needs: it never writes over them, so it prints the lines, as for AGENTS.md.
    Git reads a later line of `.gitattributes` over an earlier one, attribute by attribute,
    so it says where they go: the eol line above the lines for patterns of their own, which
    a `*` line after them would undo (round 1 of #815), and, where a `*` line of the file's
    sets `text` or `eol` already, that line changed rather than another added, which it would
    override (round 2). What it says is `scaffold.attributes_advice`, the advice
    `scaffold.rewrite_attributes` applies, each line named by its number and quoted as the
    file writes it (rounds 3 and 4). Each reason is true of the file as it is: one that keeps
    its SVGs as bytes is told that only the change it is asked for would undo that (round 4)."""
    from manuscript_guard.scaffold import (
        EOL_LINE,
        SVG_BINARY,
        attributes_advice,
        ignore_lines,
        read_lines,
    )

    for name, lines in wanted.items():
        advice = None
        if name == ".gitattributes":
            attributes = read_lines(Path(root) / name) or []
            advice = attributes_advice(attributes)
        # A reason for each line missing, and for no other: one sentence for both said the
        # file did not leave out `build/` where it did.
        ignored = {line.line: line.why for line in ignore_lines(Path(root))}
        why = ", and ".join(
            ignored[line] if name == ".gitignore"
            else _SVG_KEPT_UNTIL_CHANGED if line == SVG_BINARY and advice and advice.svg_kept
            else _ATTRIBUTE_LINES.get(line) or _BINARY_UNDONE.format(line=line)
            for line in lines)  # fmt: skip
        where = "Add these lines to it"
        if advice is not None:
            if advice.svg_undone and SVG_BINARY in lines:
                why += ("; its own `*.svg` line stands above, and a `*` line below it that "
                        "sets `text` undoes it")
            if advice.change is not None:
                print(f"\n{name} was already there and was left as it was, and {why}. "
                      + _changed_attributes(advice, attributes, EOL_LINE))
                continue
            if advice.own and advice.add_on_top:
                where = (f"Add `{EOL_LINE}` at the top of the file, above its lines for "
                         "patterns of their own, which a `*` line below them undoes"
                         + (", and the others at its end" if len(lines) > 1 else ""))
        print(f"\n{name} was already there and was left as it was, and {why}. "
              f"{where}:\n\n" + "\n".join(lines))


#: Why a line keeping a pattern's files as bytes is asked again: a `*` line below undoes it.
_BINARY_UNDONE = ("a `*` line below its `{line}` sets `text` and undoes it, so git "
                  "normalises the files it keeps as bytes")  # fmt: skip


#: Why `*.svg binary` is asked of a file that keeps its SVGs as bytes now, through a `*` line
#: the change asked of it rewrites (round 4 of #815).
_SVG_KEPT_UNTIL_CHANGED = ("its SVG figures are kept as bytes now only by a `*` line that the "
                           "change below rewrites: `*.svg binary` keeps them byte for byte "
                           "once the line above is changed")  # fmt: skip


def _changed_attributes(advice, attributes: list[str], eol_line: str) -> str:
    """What `init` asks of a `.gitattributes` whose `*` lines set `text` or `eol` otherwise:
    the first changed to the eol line with its other attributes, moved to the top where a
    line for a pattern of its own stands above it, `text` and `eol` taken off the others,
    which would override it, and the lines still wanted on the file that leaves added at its
    end (rounds 2 to 4 of #815). Each line is named by its number and quoted as the file
    writes it, so two lines alike are not mistaken for each other."""
    first = attributes[advice.change]
    changed_to = advice.changed_to or eol_line
    said = []
    if first != changed_to or advice.move_to_top:
        change = f"Change its line {advice.change + 1} (`{first}`) to `{changed_to}`"
        if advice.move_to_top:
            change += (", and move it to the top of the file, above its lines for patterns of "
                       "their own, which a `*` line below them undoes")
        said.append(change)
    if advice.take_off:
        named = ", ".join(f"line {at + 1} (`{attributes[at]}`)" for at in advice.take_off)
        said.append(f"{'take' if said else 'Take'} `text` and `eol` off {named}, which "
                    f"would override it")  # fmt: skip
    rest = list(advice.add_at_end)
    tail = " Add these lines at its end:\n\n" + "\n".join(rest) if rest else ""
    return "; ".join(said) + "." + tail


def cmd_init(args: argparse.Namespace) -> int:
    from manuscript_guard.contracts.results import HOW_TO_EMIT
    from manuscript_guard.from_word import init_from_word, what_was_done

    if _adds_workflow_only(args):
        return _init_workflow_only(args)
    word = args.from_docx
    if word is not None and args.latex:
        print("manuscript-guard init: --from writes a Word paper as a Markdown manuscript, "
              "and --latex starts a LaTeX one; nothing was made", file=sys.stderr)  # fmt: skip
        return 2
    converted = None
    paper = (Path(args.path) / "paper.yaml").resolve()
    # A paper.yaml found is a project under way, past the advice for its first day.
    under_way = paper.is_file()
    # init makes these too, and lists them nowhere: a clone lacks `build/`, which git ignores.
    root = Path(args.path)
    missing = [root / name for name in (*_DIRS, "results/.gitkeep") if not (root / name).exists()]
    try:
        if word is None:
            title = UNTITLED if args.title is None else args.title
            created = init_project(args.path, title=title, latex=args.latex,
                                   english=args.english)  # fmt: skip
        else:
            created, converted = init_from_word(args.path, word, title=args.title,
                                                english=args.english)  # fmt: skip
    except ContractError as exc:
        # A title read from the Word document that init does not take.
        read = word is not None and args.title is None and str(exc).startswith("the title")
        hint = "; give one with --title" if read else ""
        print(f"manuscript-guard init: {exc}{hint}", file=sys.stderr)
        return 2
    for path in created:
        print(f"created {path}")
    if args.github_actions:
        from manuscript_guard.github_workflow import write_github_workflow

        print(_said_of_workflow(write_github_workflow(root, __version__)))
    if args.english and paper not in {path.resolve() for path in created}:
        print(
            f"\npaper.yaml was already there and was left as it was, so english_variant: "
            f"{args.english} was not written into it: set it there"
        )
    if converted is not None:
        print("\n" + what_was_done(word, converted))
    rules = rules_to_add(args.path, latex=args.latex)
    if rules:
        print(
            "\nAGENTS.md was already there and says nothing of manuscript-guard, so it was "
            "left as it was. An agent tool reads its rules from that file. Add these to it:\n\n"
            + rules
        )
    _say_git_lines(git_lines_to_add(args.path), Path(args.path))
    if under_way:
        made = [path for path in missing if path.exists()]
        for path in made:
            print(f"made {path}")
        added = "added only what is named above" if created or made else "added nothing"
        print(f"\nThis project was set up already (its paper.yaml was there): init {added} "
              "and left every file it found as it was. For what to do now, run "
              "`manuscript-guard next`.")  # fmt: skip
        return 0
    # The plan first, and named by its file: G12 reads it, and a line that began with the
    # authors and the analysis left a new user to guess where the plan lives (Drug_Japan D1).
    from manuscript_guard.gates.design import PLAN

    print(
        f"\nnext: write the analysis plan in {PLAN.as_posix()}, before the analysis; "
        "`manuscript-guard next` walks you through it. Then describe your authors in "
        f"authors.yaml, and write an analysis that publishes its results with {HOW_TO_EMIT}"
    )
    return 0


def add_guide(sub: argparse._SubParsersAction) -> None:
    """Add `journal`, `set`, `next`, `setup`, `stages` and `report-issue`."""
    journal = sub.add_parser(
        "journal",
        help="list journal profiles and what is known of each rule of the target's, start one, "
        "or store or read again the journal's pages",
        description="No journal profile ships with the toolkit, deliberately: author "
        "guidelines change without announcement, so a rule compiled in would eventually be "
        "wrong and would be wrong silently. Every profile is read from the journal's own "
        "page and stamped with the date it was read.",
    )
    journal.add_argument("path", nargs="?", type=Path, default=Path.cwd())
    journal.add_argument(
        "--template",
        metavar="SLUG",
        help="copy the annotated template to profiles/journals/<SLUG>.yaml",
    )
    journal.add_argument(
        "--begin",
        metavar="SLUG",
        help="write profiles/journals/<SLUG>.yaml with the journal's --name, the --url of its page "
        "and today's date, and no rule; with --store, the page is stored with it",
    )
    journal.add_argument("--name", metavar="NAME", help="with --begin: the journal's name")
    journal.add_argument(
        "--url",
        metavar="ADDRESS",
        help="with --begin or --add: the address of the page, as your browser shows it",
    )
    journal.add_argument(
        "--add",
        metavar="FILE",
        type=Path,
        help="a further page of the journal's instructions, as --store takes one: store its text "
        "beside the first and list it in the target journal's profile with its --url; every quote "
        "is then held to all of the pages",
    )
    journal.add_argument(
        "--reread",
        metavar="FILE",
        type=Path,
        help="the journal's page read again, as text: show what changed from the stored page "
        "and which rules quote words it no longer has; writes nothing",
    )
    journal.add_argument(
        "--store",
        metavar="FILE",
        type=Path,
        help="the journal's page as you saved it from your browser, a web page (.html, HTML "
        "only) or printed to PDF, or its text: store its text where the profile reads its "
        "page, and print the page_sha256 to record; for a page behind a bot check. The "
        "journal is --template's, given with it, or else paper.yaml's target_journal",
    )
    journal.add_argument(
        "--replace",
        action="store_true",
        help="with --store: replace another page stored there, once --reread has shown you "
        "the difference",
    )
    journal.add_argument(
        "--page",
        metavar="FILE",
        help="with --reread or --store: the page of its own a block of the profile names (its "
        "page_file, as the profile writes it), or a further page of `pages:`, that FILE is read "
        "again in place of, or stored as; without it, the instructions page",
    )
    journal.add_argument(
        "--confirm",
        metavar="RULE",
        nargs="?",
        const="each",  # `cli_journal_confirm.EACH`
        help="write in the target journal's profile that a rule is the journal's for this paper, "
        "with --as, who says so; as the profile has it, or with the --value and the --quote given. "
        "RULE is one that `journal` lists, such as limits.abstract_words, or manual for one no "
        "check reads. Without RULE, at a terminal, it asks about each that nobody has confirmed. "
        "A person's own act: an agent never confirms a rule",
    )
    journal.add_argument(
        "--no-rule",
        metavar="RULE",
        help="write that the journal's pages have no such rule, with --as, who looked, and with "
        "--quote where a page says so itself; the rule the profile states is taken out. RULE may "
        "be a whole block it states no rule of: boxes, graphical_abstract or figures",
    )
    journal.add_argument(
        "--take-out",
        metavar="RULE",
        help="take a rule out of the profile, with its words and what anybody said of it, or "
        "what was said of a whole block; with manual, the one --value names",
    )
    journal.add_argument(
        "--value",
        metavar="VALUE",
        action="append",
        default=[],
        help="with --confirm: what the page says, once for each entry of a list: a number, yes or "
        "no, a name; the heading a statement is asked for under; for references the style's name, "
        "and numbered or not-numbered; for a box and for figures.min_dpi a field and its value, "
        "such as items_max=5, where a field not given stays; for manual, the rule in your words",
    )
    journal.add_argument(
        "--quote",
        metavar="WORDS",
        help="with --confirm or --no-rule: the words of the page that say so, copied from it",
    )
    journal.add_argument(
        "--as", dest="as_", metavar="NAME",
        help="with --confirm or --no-rule: the person who read the page, an author or not",
    )  # fmt: skip
    journal.add_argument(
        "--agreed",
        metavar="DIGEST",
        help="with --confirm: the sha256 that --json gave of the rule, or of what a model proposes "
        "for it; nothing is written where it is no longer that. With --propose --yes: the "
        "fingerprint that --dry-run --json gave; nothing is sent where it would be something else",
    )
    journal.add_argument(
        "--propose",
        action="store_true",
        help="have a model read the journal's stored pages and propose its rules for one "
        "--article-type, each with the words of the page, for a person to confirm. Nothing of the "
        "paper is sent, and nothing at all without a yes, typed or given as --yes",
    )
    journal.add_argument(
        "--model",
        metavar="PROVIDER/MODEL",
        help="with --propose: the model that reads the pages, this once; `review --providers` "
        "lists the providers",
    )
    journal.add_argument(
        "--article-type",
        metavar="WORDS",
        help="with --propose: the type of article, in the words of the page",
    )
    journal.add_argument(
        "--dry-run",
        action="store_true",
        help="with --propose: say what would be sent, to whom and on what terms, write it in the "
        "build folder to be read, and send nothing",
    )
    journal.add_argument(
        "--yes",
        action="store_true",
        help="with --propose: send without asking. A person's own yes: an agent never gives it",
    )
    journal.add_argument(
        "--json",
        action="store_true",
        help="print the target journal, its pages, and each rule with who confirmed it, its value, "
        "its words and where they stand on the page, for a program to read; with --begin, --add, "
        "--store, --confirm, --no-rule, --take-out or --propose, once that is done; with "
        "--propose --dry-run, what would be sent",
    )
    journal.set_defaults(func=_cli().cmd_journal)

    set_ = sub.add_parser(
        "set",
        help="write one setting of paper.yaml (stage, target journal, English, reporting "
        "guidelines, study type, code links, the panel's models, a deposit's licence, shared "
        "inputs, request and DOI), keeping its comments",
        description="Writes one key of paper.yaml and leaves every comment and every other "
        "line as it was: it replaces the value, or makes the commented example `# key: ...` "
        "the setting, or adds the key at the end. review.models is written under review, and "
        "sends nothing; the settings of a deposit are written under package: its licence, by "
        "SPDX identifier, the inputs it may hold, how to obtain the rest, and the DOI the "
        "repository gave it. The file is read back before it is "
        "written, and refused, unchanged, where it would hold anything else.",
    )
    set_.add_argument("key", choices=PAPER_KEYS)
    set_.add_argument(
        "value",
        nargs="*",
        help="the value; for reporting_guideline each guideline, for review.models each "
        "model as provider/model, and for package.share each input as its analysis names it, "
        "or none for an empty list; for package.licence each licence; for package.request one "
        "sentence or more, between quotation marks",
    )
    set_.add_argument(
        "--path", type=Path, default=Path.cwd(), help="the project (default: the one you are in)"
    )
    set_.set_defaults(func=_cli().cmd_set)

    next_ = sub.add_parser(
        "next",
        help="say what to do now: the first thing to put right, or the choice that is due, "
        "with the skill and the exact command; changes nothing of the project",
        description="Runs every gate once, as check does, and decides in a fixed order: what "
        "stops a gate, stale results, the plan, the choices due (journal, English, reporting "
        "guideline, study design), the numbers' sources, the other failures, the co-authors' "
        "checks, the warnings, the next stage, then the steps an author may take once nothing "
        "fails. Exits 0 whenever it has decided; check is the command whose exit says pass "
        "or fail.",
    )
    next_.add_argument("path", nargs="?", type=Path, default=Path.cwd())
    next_.add_argument("--json", action="store_true",
                       help="the decision as JSON (schema manuscript-guard/next/2)")
    next_.add_argument("--all", action="store_true",
                       help="show every action in full, not the first three")
    next_.add_argument("--stage", choices=STAGES,
                       help="decide as at this stage; overrides `stage` in paper.yaml")
    left_out.add_to(next_)
    next_.set_defaults(func=_cli().cmd_next)

    setup = sub.add_parser(
        "setup",
        help="start a project in conversation: list the decisions still open (questions), "
        "then write the project from the answers (apply), filling only what is blank",
        description="The decisions a project needs at its start (how the manuscript is "
        "written, the title, the English, the design, the reporting guideline, the journal, "
        "the authors, the analysis language, where the data are, the registration, the "
        "repository) are answered in design/setup.yaml, each at the place its question "
        "names. `questions` says which are still open, each with its options and why it "
        "matters, and writes nothing. `apply`, once none is open, runs init where there is "
        "no project and writes each setting into paper.yaml, authors.yaml, the journal's "
        "profile and .gitignore, each only where it is blank: it replaces no value, which is "
        "set's to change. It then says what this machine lacks for the analysis language, "
        "and what comes next (docs/setup.md).",
    )
    setup.add_argument("verb", choices=["questions", "apply"])
    setup.add_argument("path", nargs="?", type=Path, default=Path.cwd())
    setup.add_argument("--json", action="store_true",
                       help="as JSON (schemas manuscript-guard/setup-questions/1 and "
                       "manuscript-guard/setup-applied/1)")  # fmt: skip
    setup.add_argument("--dry-run", action="store_true",
                       help="apply: say what would be written, and write nothing")
    setup.set_defaults(func=_cli().cmd_setup)

    stages = sub.add_parser("stages", help="what each stage means and what binds at it")
    stages.set_defaults(func=_cli().cmd_stages)

    reporting = sub.add_parser(
        "report-issue",
        help="write a report of a failure of the tool's own, or of anything else, for you to "
        "read and post; it sends nothing",
    )
    reporting.add_argument("fingerprint", nargs="?",
                           help="the record to report, by its fingerprint or its first "
                           "characters (`--list` shows them); the one met last by "
                           "default")  # fmt: skip
    reporting.add_argument("--last", action="store_true",
                           help="the failure met last (the default)")  # fmt: skip
    reporting.add_argument("--list", action="store_true",
                           help="list the failures recorded on this machine")  # fmt: skip
    reporting.add_argument("--title",
                           help="a report of something else, with this summary")  # fmt: skip
    reporting.add_argument("--note", help="what you ran and what you expected; with --about, "
                           "what it should have said and why")  # fmt: skip
    reporting.add_argument("--with-message", action="store_true",
                           help="add the error's message, which can quote your files")  # fmt: skip
    reporting.add_argument("--open", action="store_true",
                           help="open the filled-in issue page in your browser; posting it is "
                           "your click")  # fmt: skip
    reporting.add_argument("--about", metavar="GATE_OR_COMMAND",
                           help="a report about a gate (G0 to G16) or a command that got "
                           "something wrong, with --flagged or --missed and the text that "
                           "shows it")  # fmt: skip
    reporting.add_argument("--flagged", nargs="?", const="", metavar="CODE",
                           help="it reported something that is not a defect; CODE is the "
                           "finding's code, such as unclassified-number")  # fmt: skip
    reporting.add_argument("--missed", nargs="?", const="", metavar="CODE",
                           help="it let a defect through; CODE is the code it should have "
                           "given")  # fmt: skip
    reporting.add_argument("--snippet", metavar="TEXT",
                           help="the smallest text that shows it, made up rather than taken "
                           "from your manuscript")  # fmt: skip
    reporting.add_argument("--snippet-file", type=Path, metavar="FILE",
                           help="the same, read from a UTF-8 file")  # fmt: skip
    reporting.add_argument("--said", metavar="TEXT", help="what manuscript-guard printed")
    reporting.set_defaults(func=_cli().cmd_report_issue)


def add_style(sub: argparse._SubParsersAction) -> None:
    """Add `style`."""
    style = sub.add_parser(
        "style",
        help="fetch the journal's citation style from the CSL style repository, for the "
        "offline build",
    )
    style.add_argument("path", nargs="?", type=Path, default=Path.cwd())
    style.add_argument(
        "--again", action="store_true", help="fetch it again, though it is kept and unchanged"
    )
    style.add_argument(
        "--dry-run", action="store_true", help="say what would be fetched, and send nothing"
    )
    style.set_defaults(func=_cli().cmd_style)


def add_init(sub: argparse._SubParsersAction) -> None:
    """Add `init` and `install-skills`."""
    init = sub.add_parser("init", help="scaffold a new manuscript project")
    init.add_argument("path", nargs="?", type=Path, default=Path.cwd())
    init.add_argument(
        "--title", help=f"the paper's title; {UNTITLED!r} where none is given or read"
    )
    init.add_argument(
        "--latex",
        action="store_true",
        help="start the manuscript in LaTeX: manuscript/main.tex, with its values file",
    )
    init.add_argument(
        "--english",
        help=f"the English paper.yaml declares, whose spelling G14 holds the manuscript to: "
        f"{' or '.join(ENGLISHES)}. Without it none is declared, and G14 holds the paper to "
        "the one its spellings show",
    )
    init.add_argument(
        "--from",
        dest="from_docx",
        type=Path,
        metavar="PAPER.docx",
        help="bring a paper written in Word into the project: its text as manuscript/main.md, "
        "each table a pipe table where it can be one, its pictures in manuscript/media/, and "
        "its title page set aside in a comment",
    )
    init.add_argument(
        "--github-actions",
        action="store_true",
        help="also write .github/workflows/manuscript-guard.yml at the root of the git "
        "repository, which runs check and build on each push and pull request; in a project "
        "set up already, write that alone",
    )
    init.set_defaults(func=_cli().cmd_init)

    skills = sub.add_parser(
        "install-skills",
        help="copy the skills to a folder an agent tool reads (for one with no plugin)",
    )
    where = skills.add_mutually_exclusive_group()
    where.add_argument(
        "--project",
        action="store_true",
        help="into .agents/skills of the project you are in, not of your home",
    )
    where.add_argument("--dir", type=Path, default=None, help="into this folder")
    kept = skills.add_mutually_exclusive_group()
    kept.add_argument(
        "--verify",
        action="store_true",
        help="say which copied skills are as they were copied, and change nothing",
    )
    kept.add_argument(
        "--remove",
        action="store_true",
        help="take away the copied skills that are as they were copied, then the stamp",
    )
    skills.add_argument("--dry-run", action="store_true", help="with --remove: change nothing")
    skills.set_defaults(func=_cli().cmd_install_skills)
