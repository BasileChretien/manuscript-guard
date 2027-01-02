"""The commands that build, release and communicate.

`render`, `build`, `submit`, `package`, `deposit`, `proof` and `communicate`: what each does,
and the arguments each takes. `cli.build_parser` calls the `add_...` functions where it added
these subcommands itself, so they stand in the order they stood in. Each takes its command's
function from `cli`, by name, as `build_parser` did.

Nothing here imports `cli` when it is loaded, since `cli` imports this module. What these
commands use of `cli`, the functions that stayed there or a name `cli` binds when it is
first used, is looked up there when it is called (`_cli`): a caller that puts another in its
place in `cli`, as the tests do, is given the one it put. The run of the gates is not
`cli`'s: `build` and `submit` call `running.run_all`, and a test replaces it in `running`.
"""

from __future__ import annotations

import argparse
import contextlib
import sys
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from types import ModuleType
from typing import TYPE_CHECKING, Any

from manuscript_guard import build_told, package_told, running, submit_told
from manuscript_guard.contracts import ContractError, load_namespace, load_project, read_text
from manuscript_guard.findings import WARN, Finding, Report, merge_all
from manuscript_guard.policy import STAGES, apply_stage, resolve_stage
from manuscript_guard.said import say
from manuscript_guard.text.placeholders import substitute
from manuscript_guard.text.reader import LATEX, manuscript_format

if TYPE_CHECKING:
    from manuscript_guard.build.document import BuildError

# What these commands take of `build.document`, its errors and the names of its modes, each
# imports where it runs. The module imports the build, which is most of what starting the
# command line would import, and `cli.build_parser` imports this one to add these commands.


#: How a line says that a file is not in the pack, which `submit --json` tells apart from what
#: is to be known of one that is.
_NOT_MARKED_UP = "the supplement is not marked up"
_NO_RECAP = "no coauthor-verification.md is packed"


def _cli() -> ModuleType:
    """`manuscript_guard.cli`, read when a command runs."""
    from manuscript_guard import cli

    return cli


def cmd_package(args: argparse.Namespace) -> int:
    """Write the package an author deposits: the code, the results and what they ran with,
    and never the data a custodian keeps. It refuses while G1 fails, since a package of
    results the analysis no longer writes is the wrong package, and it uploads nothing. With
    `--json` what it lists or wrote is printed as one object (`package_told`)."""
    return package_told.answered(args, _package)


def _package(args: argparse.Namespace, told: package_told.Told) -> int:
    from manuscript_guard.deposit import PackageError, deposit_steps, plan_package, write_package

    project, contract_report = load_project(args.path)
    told.project = project
    _namespace, results, _literature, load_report = load_namespace(project)
    stage = resolve_stage(project, None, False)
    checks, _deferred = apply_stage(
        merge_all([contract_report, load_report, _cli().check_freshness(project, results),
                   _cli().check_restricted_inputs(project, results),
                   _cli().check_vault_results(project, results, stage)]), stage)  # fmt: skip
    told.held_to(stage, checks)
    try:
        plan = plan_package(project, results, with_manuscript=args.with_manuscript,
                            citation=args.citation or args.root_citation,
                            ro_crate=args.ro_crate, companion=args.companion)  # fmt: skip
    except PackageError as exc:
        print(f"manuscript-guard: {exc}", file=sys.stderr)
        return told.stopped(2, exc.word, str(exc))
    told.planned(plan)
    if args.dry_run:
        print(_package_listing(project, plan))
        if args.root_citation:
            told.root = _root_citation(project, plan, dry_run=True)
            print("\n".join(told.root))
        if not checks.ok:
            print(f"\n{checks.render(project.root)}\n\nIt would not be written while these fail.")
        return 0 if plan.report.ok and checks.ok else 1
    if not checks.ok and not args.skip_checks:
        print(checks.render(project.root))
        why = (f"{len(checks.failures)} failing. A package is what others will run again, so "
               "it is not written while the results are not what the analysis writes.")
        # The way round is one only where nothing else stops the package.
        ways = [package_told.TO_SEE_IT] if plan.report.ok else []
        print("\n" + "\n".join([why, *(way.says for way in ways)]))
        return told.stopped(1, package_told.CHECKS, why, *ways)
    if not plan.report.ok:
        why = "The package is not written."
        print(f"{plan.report.render(project.root)}\n\n{why}")
        return told.stopped(1, package_told.REFUSED, why)
    if plan.report.findings:
        print(plan.report.render(project.root))
    try:
        written = write_package(project, plan, checked=checks.ok)
    except PackageError as exc:
        print(f"manuscript-guard: {exc}", file=sys.stderr)
        return told.stopped(2, exc.word, str(exc))
    told.written = True
    print(f"{len(plan.entries) + 2} files, {sum(not i.included for i in plan.inputs)} input(s) "
          f"withheld.\n{deposit_steps(project, written)}")  # fmt: skip
    if args.root_citation:
        told.root = _root_citation(project, plan, dry_run=False)
        print("\n" + "\n".join(told.root))
    return 0


def cmd_deposit(args: argparse.Namespace) -> int:
    """Stage a bundle for a target in build/deposit/, once the data custodian's checks pass;
    nothing is sent anywhere (`deposit/command.py`)."""
    from manuscript_guard.deposit.command import run

    return run(args)


def _root_citation(project, plan, *, dry_run: bool) -> list[str]:
    """What `--root-citation` did, or would do, at the project's root: each file written
    where none was, and each kept, with the fields where it differs from the package's."""
    from manuscript_guard.deposit.metadata import root_citation

    return [f"root: {line}" for line in root_citation(project, plan.entries, dry_run=dry_run)]


def _package_listing(project, plan) -> str:
    """What `package --dry-run` says: each file that would go and why, each file left out
    and why, and what stops the package."""
    lines = [f"manuscript-guard package --dry-run — {project.root}",
             f"would write build/package/{plan.name}/ and {plan.name}.zip", ""]  # fmt: skip
    width = max((len(entry.path) for entry in plan.entries), default=0)
    lines += [f"  in   {entry.path.ljust(width)}  {entry.why}" for entry in plan.entries]
    lines += ["  in   MANIFEST.yaml, SHA256SUMS", ""]
    lines += [f"  out  {held.path}  {held.why}" for held in plan.withheld]
    if plan.report.findings:
        lines += ["", plan.report.render(project.root)]
    return "\n".join(lines)


def cmd_communicate(args: argparse.Namespace) -> int:
    """The `communicate` group: `brief`, `graphical-abstract`, `check`, `build`, `status`,
    `approve`, `publish` and `orcid`.
    Each refuses, and exits 2, while paper.yaml leaves it off (`communication.enabled`)."""
    from manuscript_guard.communicate import Refused, checking, commands

    for flag, verbs in (("force", ("brief", "build")), ("template", ("graphical-abstract",)),
                        ("json", ("check",)), ("only", ("check",)), ("channels", ("build",)),
                        ("prepare", ("status",)), ("as_author", ("approve", "publish")),
                        ("post", ("publish",)), ("resume", ("publish",)),
                        ("done", ("publish",)), ("was_posted", ("publish",)),
                        ("not_posted", ("publish",)), ("abandon", ("publish",))):  # fmt: skip
        if getattr(args, flag) and args.verb not in verbs:
            named = flag.replace("as_author", "as").replace("_", "-")
            print(f"manuscript-guard: --{named} belongs to "
                  f"`communicate {' or '.join(verbs)}`", file=sys.stderr)  # fmt: skip
            return 2
    channel, args.path, wrong = _communicate_words(args)
    if wrong:
        print(f"manuscript-guard: {wrong}", file=sys.stderr)
        return 2
    project, _ = load_project(args.path)
    try:
        if args.verb in ("approve", "publish", "orcid"):
            return _communicate_publish(project, args, channel)
        if args.verb in ("build", "status"):
            return _communicate_build(project, args)
        if args.verb == "brief":
            path = commands.write_brief(project, force=args.force)
            print(f"wrote {path}: mark the paper's primary finding `primary: true` in it")
            return 0
        if args.verb == "graphical-abstract":
            drawn = commands.draw(project, args.template)
            for path in drawn.written:
                print(f"wrote {path}")
            print(f"template {drawn.template} ({drawn.why}); {drawn.size.width} by "
                  f"{drawn.size.height} pixels, {drawn.size.why}")  # fmt: skip
            if drawn.size.default:
                print("note: the journal's profile gives no size for a graphical abstract, "
                      "so the default was drawn")  # fmt: skip
            return 0
        report = checking.check(project, only=args.only)
    except Refused as exc:
        print(f"manuscript-guard: {exc}", file=sys.stderr)
        return 2
    if args.json:
        print(checking.as_json(report, project.root))
    else:
        print(checking.render(report, project.root), end="")
    return 0 if report.ok else 1


def _communicate_words(args: argparse.Namespace) -> tuple[str | None, Path, str | None]:
    """The channel and the project's folder the words after the verb name, and what is wrong
    with them: `approve` and `publish` take the channel, then the folder; the rest the folder."""
    words = list(args.words)
    takes_channel = args.verb in ("approve", "publish")
    channel = words.pop(0) if takes_channel and words else None
    if takes_channel and channel is None:
        return None, Path.cwd(), f"`communicate {args.verb}` takes the channel: bluesky-thread"
    if len(words) > 1:
        return channel, Path.cwd(), f"`communicate {args.verb}` takes one folder, not {words}"
    if args.verb == "approve" and not args.as_author:
        return channel, Path.cwd(), ("`communicate approve` takes --as: the author whose "
                                     "account posts the text")  # fmt: skip
    return channel, Path(words[0]) if words else Path.cwd(), None


def _communicate_publish(project, args: argparse.Namespace, channel: str | None) -> int:
    """`communicate approve`, `publish` and `orcid`."""
    from manuscript_guard.communicate import approval, publish

    if args.verb == "approve":
        path = approval.approve(project, channel, args.as_author)
        print(f"wrote {path}: the text as it stands is approved; an edit of it, of a value it "
              "binds or of a file it attaches makes the approval stale")  # fmt: skip
        return 0
    if args.verb == "orcid":
        return publish.orcid(project)
    return publish.publish(project, channel, post=args.post, resume=args.resume, done=args.done,
                           by=args.as_author, was_posted=args.was_posted,
                           not_posted=args.not_posted, abandon=args.abandon)  # fmt: skip


def _communicate_build(project, args: argparse.Namespace) -> int:
    """`communicate build` and `communicate status [--prepare]`."""
    from manuscript_guard.communicate import build, lifecycle, require_enabled

    require_enabled(project)
    if args.verb == "status":
        held = lifecycle.standing(project)
        print(lifecycle.render(held), end="")
        if not args.prepare:
            return 0
        due = [one for one in lifecycle.to_prepare(held) if build.known(one)]
        if not due:
            print("nothing is due that is not written")
            return 0
        named = due
    else:
        named = [one.strip() for given in args.channels or [] for one in given.split(",")
                 if one.strip()]  # fmt: skip
    built = build.build(project, named or None, force=args.force,
                        asked=args.verb == "build" and bool(named))  # fmt: skip
    for path in built.written:
        print(f"wrote {path}")
    for channel in built.kept:
        print(f"{channel}: kept as it is, since it may hold what was written into it; "
              "--force writes it again")  # fmt: skip
    for channel, why in built.refused:
        print(f"{channel}: not written: {why}")
    for channel, note in built.noted:
        print(f"{channel}: note: {note}")
    for channel, why in built.not_due:
        print(f"{channel}: not due, so not written: {why}; `--channels {channel}` asks for it")
    for channel in built.passed:
        print(f"{channel}: the build writes no text for it; write it by hand, and "
              "`communicate check` holds it")  # fmt: skip
    held = lifecycle.standing(project)
    if held.embargo:
        print(f"note: the embargo holds until {held.embargo}; `communicate check` fails each "
              "text until it lifts")  # fmt: skip
    return 1 if built.refused else 0


def cmd_proof(args: argparse.Namespace) -> int:
    """Compare the publisher's proof with the document sent, and list the corrections.

    Exit 1 where the proof needs a correction, 0 where it needs none, and 2 where there is
    nothing to compare: no proof that can be read, no document sent, or a proof that reads
    as too little of it; and where `--out` cannot be written. Nothing is sent, and nothing is
    written but `--out`. With `--json` one object is printed, which says why where there is no
    report."""
    from manuscript_guard.contracts import ContractError
    from manuscript_guard.proof import NotSent, NotThisProof, UnreadableProof, check_proof
    from manuscript_guard.proof import report as told

    def refused(code: str, says: object) -> int:
        print(f"manuscript-guard proof: {says}", file=sys.stderr)
        if args.json:
            print(told.refused(code, str(says)))
        return 2

    if not args.proof.is_file():
        return refused(told.NO_PROOF, f"{args.proof} does not exist")
    try:
        project, _ = load_project(args.path)
    except ContractError as exc:
        if args.json:
            print(told.refused(told.NO_PROJECT, str(exc)))
        raise  # `cli.main` says it, and ends with 2
    try:
        report = check_proof(project, args.proof, against=args.against,
                             supplementary=args.supplementary)  # fmt: skip
    except NotSent as exc:
        return refused(told.NOT_SENT, exc)
    except UnreadableProof as exc:
        return refused(told.UNREADABLE, exc)
    except NotThisProof as exc:
        return refused(told.ANOTHER_DOCUMENT, exc)
    if not args.json:
        print(told.render(report, project.root))
    if args.out is not None:
        try:
            args.out.write_text(told.markdown(report), encoding="utf-8", newline="\n")
        except OSError as exc:
            return refused(told.NOT_WRITTEN,
                           f"{args.out} cannot be written: {exc.strerror or exc}")  # fmt: skip
        if not args.json:
            print(f"\nThe corrections are written to {args.out}, to paste into your reply.")
    if args.json:
        print(told.as_json(report, args.out))
    return 1 if report.corrections else 0


def cmd_render(args: argparse.Namespace) -> int:
    """Substitute bindings into build/, without producing a document yet."""
    project, _ = load_project(args.path)
    namespace, _results, _literature, load_report = load_namespace(project)
    if not load_report.ok:
        print(load_report.render(project.root))
        return 2

    from manuscript_guard.gates.pointers import display_numbers

    # A ref prints the number its table or figure has, as the build prints it.
    rendered = {ref: value.display for ref, value in namespace.items()}
    rendered |= display_numbers(project).bindings()
    out_dir = project.path("build") / "rendered"
    out_dir.mkdir(parents=True, exist_ok=True)
    manuscript_dir = project.path("manuscript")
    count = 0
    for path in _cli().source_files(manuscript_dir):
        target = out_dir / path.relative_to(manuscript_dir)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(
            substitute(read_text(path), rendered),
            encoding="utf-8",
            newline="\n",
        )
        count += 1
    print(f"rendered {count} file{'' if count == 1 else 's'} to {out_dir}")
    return 0


#: Why the annotated copy is no document to send: what its name and its legend say of it.
FOR_ITS_AUTHORS = ("The annotated copy is for its authors to check the numbers by eye: a build "
                   "without --annotated writes the document to send.")  # fmt: skip


def _build_annotated(project, namespace, results, assembled, args) -> int:
    """The copy a human checks by eye: every number coloured by what backs it.

    Built from the same assembly the real document uses, then re-run through the annotator,
    so the two cannot describe different text. Written under a name that says what it is,
    for the same reason an unchecked build is called UNCHECKED: this file must never be the
    one that reaches a journal.
    """
    from manuscript_guard.annotate import (
        annotate_assembled,
        appendix,
        figure_sheet,
        finish,
        legend,
        styled_reference,
    )
    from manuscript_guard.build.document import ANNOTATED, LIVE, OFFLINE, pandoc
    from manuscript_guard.build.kept import written

    marked, marks = annotate_assembled(project, assembled, namespace, results, pandoc())

    build_dir = project.path("build")
    reference = styled_reference(pandoc(), build_dir / ".cache" / "annotated-reference.docx")
    result = _cli().build_document(
        project,
        marked,
        mode=OFFLINE if args.offline else LIVE,
        csl=_cli()._journal_style(project, args),
        output=build_dir / ANNOTATED,
        reference_doc=reference,
        stamp=False,
        prologue=legend() + "\n\n",
        epilogue=appendix(marks) + figure_sheet(project, results),
        # Marked up for the author to read, not the document sent, which the plain build
        # checks from the same sources. The marks are checked where they are made:
        # `annotate` has pandoc read each file with them and without, and takes out every
        # mark of a paragraph that reads otherwise.
        verify_reading=False,
    )
    added = finish(result.output, marks)
    written(project, result.output)
    build_told.made(result.output, build_told.ANNOTATED)
    build_told.not_to_send(build_told.FOR_ITS_AUTHORS, FOR_ITS_AUTHORS)
    build_told.found(result.report)
    print(result.report.render(project.root))
    tiers: dict[str, int] = {}
    for mark in marks:
        tiers[mark.tier] = tiers.get(mark.tier, 0) + 1
    print(f"wrote {result.output}")
    print("  " + "  ".join(f"{tier}: {count}" for tier, count in sorted(tiers.items())))
    print(f"  {added} number(s) carry a hover showing where they came from")
    unmarked = sum(1 for mark in marks if mark.unmarked)
    if unmarked:
        print(
            f"  {unmarked} number(s) are not marked in the text, where a mark would change how "
            "it reads; the appendix lists each with the reason"
        )
    if tiers.get("defect"):
        print("  red marks a number bound to nothing. Yellow is not a verification.")
    return 0


def _marked_up(
    project, paper: Path, supplement: Path | None, *, since: Path | None,
    round_number: int | None, form: str, since_supplement: Path | None = None,
    by_option: bool = True,
) -> tuple[list[tuple[Path, Path]], list[str]]:  # fmt: skip
    """The marked-up copies of a built paper and supplement, each with the document it was
    compared with; and what to say of any not made. The supplement is held to the paper's
    rules: kept by the round as the paper is, or named with `since_supplement`, and marked
    up by the same comparison. Raises `MarkedUpError` where a copy asked for cannot be made,
    saying which. `by_option` is whether the command has `--since` and `--since-supplement`
    to name what was sent: `submit` has not. The caller takes earlier copies away first
    (`_cleared_marked_up`)."""
    from manuscript_guard.build.kept import make_way, written
    from manuscript_guard.gates.revision import rounds
    from manuscript_guard.markedup import MarkedUpError
    from manuscript_guard.markedup.rounds import (
        PAPER,
        SUPPLEMENT,
        Asked,
        describe,
        make,
        sent_copy,
        target_for,
    )
    from manuscript_guard.roundtrip import RoundTripError, cited_of

    if since_supplement is not None and supplement is None:
        raise MarkedUpError("`--since-supplement` names a supplement, and none was built")
    numbers = [n for n, _path in rounds(project)]
    if round_number is not None and round_number not in numbers:
        raise MarkedUpError(f"there is no revision round {round_number}")
    number = round_number if round_number is not None else max(numbers, default=None)

    def sent(given: Path | None, name: str, option: str) -> Path | None:
        found = given if given is not None else (
            sent_copy(project, number, name) if number is not None else None
        )  # fmt: skip
        if found is not None and not found.is_file():
            raise MarkedUpError(f"{found} does not exist")
        if found is None and name == PAPER:
            where = (
                "no revision round is open"
                if number is None
                else f"round {number} kept no copy of the document the journal received"
            )
            named = f"name the document sent with `{option}`, or " if by_option else ""
            raise MarkedUpError(f"{where}; {named}put it at revision/round-<n>/submitted/{name}")
        return found

    asked = [(sent(since, PAPER, "--since"), paper)]
    notes: list[str] = []
    if supplement is not None:
        old_supplement = sent(since_supplement, SUPPLEMENT, "--since-supplement")
        if old_supplement is None:
            named = "name it with `--since-supplement`, or " if by_option else ""
            notes.append(
                f"{_NOT_MARKED_UP}: the round kept no copy of the one the "
                f"journal received; {named}put it at revision/round-<n>/submitted/{SUPPLEMENT}"
            )
        else:
            asked.append((old_supplement, supplement))
    made = []
    for old, new in asked:
        try:
            differ = cited_of(old) != cited_of(new)
        except RoundTripError:
            differ = False
        if differ:
            notes.append(
                f"{old.name} and {new.name} format their citations differently (live Zotero "
                f"fields against citeproc, or another style), so a citation may show as "
                f"changed that is not; build as the document sent was built"
            )
        target = target_for(project, new, form)
        # What the clearing left: a file of that name that does not say it is a marked-up copy.
        make_way(project, target)
        try:
            result = make(project, Asked(old, new, target, number), form)
        except MarkedUpError as exc:
            which = "the supplement" if new == supplement else "the paper"
            kept = "".join(f"; {_shown_path(project, done)} was made" for _o, done in made)
            raise MarkedUpError(f"no marked-up copy of {which}: {exc}{kept}") from exc
        written(project, target)
        build_told.made(target, build_told.MARKED_UP)
        print(
            f"marked up {target.relative_to(project.root).as_posix()} against "
            f"{_shown_path(project, old)}: {describe(result)}"
        )
        made.append((old, target))
    return made, notes


def _refused_inputs(since: list[Path | None]) -> str | None:
    """Why the documents `--since` and `--since-supplement` name cannot be compared, before
    anything is taken away: a marked-up copy, which may be the very file a run would replace
    (round 2 of #396), or nothing at all."""
    from manuscript_guard.markedup import marked_up_of

    for given in since:
        if given is None:
            continue
        if not given.is_file():
            return f"{given} does not exist"
        if marked_up_of(given) is not None:
            return f"{given.name} is itself a marked-up copy; name the document that was sent"
    return None


def _cleared_marked_up(project) -> None:
    """Take away the marked-up copies an earlier run left in build/marked-up/, known by the
    property each carries and nothing else, so that a run that stops before it writes leaves
    none of an older source to be sent (round 2 of #396). One someone changed is kept under a
    name of its own, and a copy so kept stays."""
    from manuscript_guard.build.kept import is_kept_copy, take_away
    from manuscript_guard.markedup import marked_up_of
    from manuscript_guard.markedup.rounds import FOLDER

    folder = project.path("build") / FOLDER
    for path in sorted(folder.glob("*.docx")) if folder.is_dir() else []:
        if marked_up_of(path) is not None and not is_kept_copy(path.name):
            take_away(project, path)


def _shown_path(project, path: Path) -> str:
    try:
        return path.resolve().relative_to(project.root.resolve()).as_posix()
    except ValueError:
        return str(path)


def _build_latex(project, report, args: argparse.Namespace) -> int:
    """`build` for a LaTeX manuscript: its PDF, and its supplement's, compiled in a copy in
    `build/latex/` and given as `build/manuscript.pdf` and `build/supplementary.pdf`, an
    unchecked one named so, as the Word build names its documents (step 9)."""
    from manuscript_guard.build.document import BuildError
    from manuscript_guard.build.latex import LatexMissing, build_latex

    if getattr(args, "marked_up", False) or getattr(args, "annotated", False):
        return build_told.refused(2, build_told.OPTIONS,
                                  "--marked-up and --annotated make Word copies, and a LaTeX "
                                  "manuscript is built as a PDF")  # fmt: skip
    if not report.ok and not args.skip_checks:
        return _refused_by_checks(project, report)
    build_told.in_latex(args.offline)
    build_told.step("write")
    namespace, results, _literature, _ = load_namespace(project)
    try:
        compiled = build_latex(project, namespace, results, engine=_cli()._latex_engine(project))
    except LatexMissing as exc:
        return build_told.refused(2, build_told.NO_LATEX, str(exc))
    except (BuildError, OSError) as exc:
        return build_told.refused(1 if isinstance(exc, BuildError) else 2,
                                  build_told.code_of(exc, build_told.LATEX),
                                  f"the PDF is not built: {exc}")  # fmt: skip
    from manuscript_guard.build.code_links import latex_code_links

    _said_code_links(project, latex_code_links(project, results))
    return _cli()._pdfs_built(project, report, args, compiled)


def _without_stale_document(report, project, args: argparse.Namespace):
    """`report` less the `document-stale` of each document in `build/` that this Word build
    writes over, the one finding it clears by running: the paper, under its checked or
    UNCHECKED name, where `--output` sends it nowhere else; the supplement, where there is
    one, on the same terms, as `--output` sends it beside the paper (Drug_Japan D48); and the
    annotated copy, which an annotated build writes in their place. Every
    `document-stale` was set aside, so a stale `build/x.docx`, which no build rewrites, was
    passed without a word (round 1 of #452)."""
    from dataclasses import replace

    from manuscript_guard.build.document import ANNOTATED

    if getattr(args, "annotated", False):
        rewritten = {ANNOTATED}
    else:
        # `submit` has no `--output`, and writes the paper under its checked name alone: the
        # other it takes away, as a checked build does.
        named = getattr(args, "output", None) is not None
        rewritten = set() if named else {"manuscript.docx", "manuscript.UNCHECKED.docx"}
        if not named:
            # And each box set apart, which the build writes again or takes away.
            from manuscript_guard.build.apart import separate_rules, written_before

            rewritten |= written_before(project.path("build"))
            rewritten |= {f"{rule.id}.docx" for rule in separate_rules(project)}
            # Where the build writes one: from the supplement's Markdown, and from nothing else
            # in its folder. Any file there set the staleness aside, and a `notes.txt` beside no
            # Markdown left the old supplement stale behind a build that passed.
            from manuscript_guard.gates.numbers import has_supplement

            if has_supplement(project.path("manuscript")):
                rewritten.add("supplementary.docx")
    build = project.path("build").resolve()

    def rewrites(finding) -> bool:
        where = Path(finding.path).resolve() if finding.path else None
        return where is not None and where.parent == build and where.name in rewritten

    kept = tuple(f for f in report.findings if not (f.code == "document-stale" and rewrites(f)))
    return replace(report, findings=kept)


def _left_stale(project, before, after) -> Report:
    """Of the staleness `_without_stale_document` took out of `before`, what the build did not
    clear. A box whose record in `build/.cache` was lost is neither written again nor taken away
    once the paper has it no more, and the pack takes each box that is there."""
    from manuscript_guard.gates.freshness import _check_built_document

    aside = tuple(f for f in before.findings if f not in after.findings)
    if not aside:
        return Report()
    still = {f.path for f in _check_built_document(project).findings if f.code == "document-stale"}
    return Report(tuple(f for f in aside if f.path in still))


def _superseded_unchecked(project) -> None:
    """The UNCHECKED copy of an older source taken away once a checked build has written
    `manuscript.docx`: left, it stayed stale with no build that could clear it. One someone
    changed is kept under a name of its own."""
    from manuscript_guard.build.document import SOURCE_STAMP
    from manuscript_guard.build.kept import take_away

    unchecked = project.path("build") / "manuscript.UNCHECKED.docx"
    take_away(project, unchecked)
    stamp = unchecked.with_name(unchecked.name + SOURCE_STAMP)
    if stamp.is_file():
        stamp.unlink()


def _refused_by_checks(project, report) -> int:
    """No document made of a manuscript whose checks fail: what they found, and how to have
    one all the same."""
    print(report.render(project.root))
    says = f"{len(report.failures)} failing; not building."
    build_told.stopped(build_told.CHECKS, says, build_told.SKIP_CHECKS)
    print(f"\n{says} {build_told.SKIP_CHECKS.says}")
    return 1


def _not_assembled(project, report) -> int:
    """No document made where its sources do not go together, whatever the checks were told:
    a value bound to nothing, a table that is not there."""
    build_told.found(report)
    build_told.stopped(build_told.BUILD, f"the manuscript could not be put together: "
                       f"{len(report.failures)} failing.")  # fmt: skip
    print(report.render(project.root))
    return 1


def cmd_build(args: argparse.Namespace) -> int:
    """`build`: what it did told as it goes, and with `--json` printed as one object, on every
    exit but a command line it could not read. The sentences then go to standard error, where
    a person still reads them, so that standard output holds the object alone."""
    return _told(args, build_told, _build)


def _told(args: argparse.Namespace, telling: ModuleType, run: Callable[..., int]) -> int:
    """The exit status `run` ends with, recorded by `telling`, the module that keeps what the
    command tells and gives it as JSON."""
    from manuscript_guard.confidential import Confidential

    as_json = getattr(args, "json", False)
    with telling.recording() as told:
        aside = contextlib.redirect_stdout(sys.stderr) if as_json else contextlib.nullcontext()
        try:
            with aside:
                told.status = run(args)
        except BrokenPipeError:
            raise
        except (Exception, Confidential) as exc:
            # `cli.main` says it, and ends with 2.
            told.status = 2
            build_told.raised(exc)
            if as_json:
                print(telling.as_json(told))
            raise
        if as_json:
            print(telling.as_json(told))
        return told.status


def told_in_confidence(args: argparse.Namespace, says: str) -> bool:
    """`cli.main` starts no command on a paper marked as somebody else's. Of the three that promise
    an object on every exit, asked for `--json`, that is said here, on standard error and in the
    object. False, with nothing said, of any other."""
    if not getattr(args, "json", False) or args.command not in ("build", "submit", "package"):
        return False
    if getattr(args, "made", False):
        return False  # another object, which promises none where it reads nothing

    def packaged(_args: argparse.Namespace, told: package_told.Told) -> int:
        print(f"manuscript-guard: {says}", file=sys.stderr)
        return told.stopped(2, package_told.IN_CONFIDENCE, says)

    if args.command == "package":
        package_told.answered(args, packaged)
    else:
        _told(args, build_told if args.command == "build" else submit_told,
              lambda _args: build_told.refused(2, build_told.IN_CONFIDENCE, says))  # fmt: skip
    return True


def _takes_marked_up(args: argparse.Namespace) -> bool:
    """Whether this build, given `--marked-up` as well, would not be refused for it: a marked-up
    copy is a Word document of a Markdown manuscript, and never the annotated one. Asked before
    the project is loaded, so one that cannot be read has none either."""
    if getattr(args, "annotated", False) or getattr(args, "latex", False):
        return False
    try:
        project, _report = load_project(args.path)
        return manuscript_format(project.path("manuscript")) != LATEX
    except (ContractError, OSError):
        return False


def _build(args: argparse.Namespace) -> int:
    """Produce the .docx. Gates run first unless the author insists otherwise.

    Building without checking is offered because an author mid-draft wants to see the
    document, not a list of unfinished bindings. It is a flag rather than the default,
    so that the version you send anyone has passed.
    """
    from manuscript_guard.build.document import LIVE, OFFLINE, BuildError, MisreadError

    marked_up = getattr(args, "marked_up", False)
    if marked_up and getattr(args, "annotated", False):
        return build_told.refused(2, build_told.OPTIONS,
                                  "--marked-up and --annotated make different copies; ask for "
                                  "one at a time")  # fmt: skip
    marked_options = ("since", "since_supplement", "round", "highlight")
    if not marked_up and any(getattr(args, name, None) for name in marked_options):
        offered = (build_told.WITH_MARKED_UP,) if _takes_marked_up(args) else ()
        return build_told.refused(2, build_told.OPTIONS,
                                  "--since, --since-supplement, --round and --highlight go with "
                                  "--marked-up", *offered)  # fmt: skip
    build_told.step("check")
    report, project, stage, _deferred = running.run_all(
        args.path, submission=args.submission, stage=getattr(args, "stage", None)
    )
    in_latex = manuscript_format(project.path("manuscript")) == LATEX
    if in_latex or getattr(args, "latex", False):
        build_told.held_to(stage, report)
        _no_page_where_blind(project)
    if in_latex:
        return _build_latex(project, report, args)
    if getattr(args, "latex", False):
        done = _cli()._build_markdown_latex(project, report, args)
        if done == 0 and report.ok and _cli()._round_begun(project, stage):
            _cli()._round_pages(project)
        return done
    # A stale .docx is this build's to clear: counted, it refused the build that would
    # rewrite it, and `--skip-checks` wrote an UNCHECKED copy beside it, a second finding.
    # What `check` counts, kept for what is said of an unchecked build: each stale document
    # set aside here is a failing check until a build has written over it, and the count
    # printed was one short of `check`'s for each.
    failing = len(report.failures)
    report = _without_stale_document(report, project, args)
    build_told.held_to(stage, report)
    if marked_up:
        refused = _refused_inputs([args.since, args.since_supplement])
        if refused is not None:
            return build_told.refused(1, build_told.NOT_MARKED_UP,
                                      f"no marked-up copy: {refused}")  # fmt: skip
        _cleared_marked_up(project)
    if not report.ok and not args.skip_checks:
        return _refused_by_checks(project, report)

    build_told.step("write")
    namespace, results, _literature, _ = load_namespace(project)
    from manuscript_guard.build.code_links import code_links

    # The links to each display's script, where `code_links` is on: in the document and the
    # page the ordinary build writes, and not in the annotated copy.
    links = None if getattr(args, "annotated", False) else code_links(project, results)
    assembled, assemble_report = _cli().assemble(project, namespace, results, links=links)
    if not assemble_report.ok:
        return _not_assembled(project, assemble_report)
    _cli()._print_assembly_warnings(assemble_report, project)
    # A work cited by its identifier has no Zotero item: the paper and its supplement are
    # built as `--offline` builds them, which the note says (the design's answer 3).
    args, by_citeproc = _by_citeproc(project, assembled, args)
    mode = OFFLINE if args.offline else LIVE
    build_told.in_mode(mode, None if by_citeproc is None else by_citeproc.message)

    if getattr(args, "annotated", False):
        _no_page_where_blind(project)
        # Wrapped like the ordinary build. Without this a pandoc failure - Zotero down
        # being the common one - came out of the annotated path as a Python traceback
        # instead of the message that names `--offline`.
        try:
            return _build_annotated(project, namespace, results, assembled, args)
        except BuildError as exc:
            _said_build_error(exc, args.offline)
            return 2

    # An unchecked build gets a name that says so. Left as `manuscript.docx` it is the file
    # a co-author opens and a journal receives, and reverting the source afterwards makes
    # `check` pass while the stale document still holds the wrong number — the check and the
    # artefact disagreeing, silently, with nothing on disk recording which one was skipped.
    output = args.output
    if output is None and not report.ok:
        output = project.path("build") / "manuscript.UNCHECKED.docx"

    style = _cli()._journal_style(project, args)
    try:
        result = _cli().build_document(project, assembled, mode=mode, csl=style, output=output)
    except MisreadError as exc:
        # A refusal, like a failing gate, not a build that could not run.
        return build_told.refused(1, build_told.MISREAD, str(exc))
    except BuildError as exc:
        _said_build_error(exc, args.offline)
        return 2

    build_told.made(result.output, build_told.MANUSCRIPT)
    for box in result.boxes:
        build_told.made(box, build_told.BOX)
    build_told.found(result.report)
    print(f"built {result.output} ({result.mode})")
    if not report.ok:
        # With `--output` the name is the author's, and saying it is UNCHECKED was untrue.
        called = "this is named UNCHECKED" if args.output is None else "it is unchecked"
        says = (f"{failing} check(s) were failing, so {called}. "
                "Fix them and rebuild before sending it anywhere.")  # fmt: skip
        build_told.not_to_send(build_told.UNCHECKED, says)
        print(says)
    elif args.output is None:
        _superseded_unchecked(project)
    if result.report.findings:
        print(result.report.render(project.root))
    _said_live_citations(result.report.counts.get("zotero_fields"))

    from manuscript_guard.gates.numbers import is_supplementary

    if any(is_supplementary(project.path("manuscript"), one.path) for one in assembled):
        build_told.step("supplement")
    try:
        beside = None if args.output is None else _cli()._supplement_beside(args.output, ".docx")
        supplement = _cli()._build_supplement(project, assembled, mode=mode, csl=style,
                                              output=beside)  # fmt: skip
    except MisreadError as exc:
        return build_told.refused(1, build_told.MISREAD, f"the supplement is not built: {exc}")
    build_told.step("look-over")
    if supplement is not None:
        print(f"built {supplement} (supplementary material, its own document)")
    _said_code_links(project, links)
    for box in result.boxes:
        print(f"built {box} (a box the journal takes as a file of its own, left out of "
              "the manuscript)")  # fmt: skip
    if mode == OFFLINE and by_citeproc is None:
        # Not where the note said why: Zotero would be asked what a live build would meet.
        _cli()._said_offline_citations(project, result, supplement)
    # Built, and said, but not to be sent: the journal's review is blind and the document
    # names an author. The supplement's findings were printed as it was built.
    from manuscript_guard.build.blinding import CODE, check_blinded

    # A document the blind check could not read is no more to be sent than one it read a
    # name in, and the build exited 0 for its own (`docx-unreadable`).
    # The blind check's own, though: the live-field check says `docx-unreadable` too, of a
    # document it could not open, and that one was told its journal reviews blind.
    unread = [f for f in result.report.failures if f.code == "docx-unreadable"]
    named = any(f.code == CODE or _of_blind_check(f) for f in result.report.failures)
    broken = any(not _of_blind_check(f) for f in unread)
    if supplement is not None:
        named = named or not check_blinded(project, supplement).ok
    # Nor one that holds text its reader does not see; the supplement's findings were
    # printed as it was built.
    from manuscript_guard.build.hidden_text import check_hidden_text, hides

    hidden = hides(result.report) or (
        supplement is not None and hides(check_hidden_text(supplement))
    )
    # Told before the marked-up copies, which may end the build before the sentences below.
    _not_to_send(hidden=hidden, named=named, broken=broken)
    if getattr(args, "marked_up", False):
        from manuscript_guard.markedup import MarkedUpError

        form = "highlighted" if args.highlight else "tracked"
        try:
            made, notes = _marked_up(
                project, result.output, supplement, since=args.since,
                round_number=args.round, form=form, since_supplement=args.since_supplement,
            )  # fmt: skip
        except MarkedUpError as exc:
            message = str(exc)
            if not message.startswith("no marked-up copy"):
                message = f"no marked-up copy: {message}"
            return build_told.refused(1, build_told.NOT_MARKED_UP, message)
        for note in notes:
            build_told.before_sending(build_told.MARKED_UP_NOTE, note)
            print(f"  {note}")
        for _old, marked in made:
            blind = check_blinded(project, marked)
            build_told.found(blind)
            if blind.findings:  # a warning too: a family name alone (round 1 of #1014)
                print(blind.render(project.root))
            if not blind.ok:
                named = True
            unseen = check_hidden_text(marked)
            build_told.found(unseen)
            if hides(unseen):
                print(unseen.render(project.root))
                hidden = True
    for says in _not_to_send(hidden=hidden, named=named, broken=broken):
        print(says)
    # The pages of a checked draft that may be sent: an unchecked one's may ask about a number
    # the next check fails on.
    sendable = not (named or hidden or broken)
    if report.ok and sendable and _cli()._round_begun(project, stage):
        _cli()._round_pages(project)
    return 0 if sendable else 1


def _not_to_send(*, hidden: bool, named: bool, broken: bool) -> list[str]:
    """The sentence that says not to send what was built, for each reason there is, told as
    each is made: what is printed and what `--json` says of it are one list."""
    against = [
        (code, says) for held, code, says in (
            (hidden, build_told.HIDES_TEXT,
             "The document holds text its reader does not see, or words to a model where its "
             "reader does not look: do not send it."),
            (named, build_told.NAMES_AUTHOR,
             "The document names an author, or could not be read for their names, and the "
             "journal's review is blind: do not send it."),
            (broken, build_told.UNREADABLE,
             "The document could not be opened to look at what was built: do not send it."),
        ) if held
    ]  # fmt: skip
    for code, says in against:
        build_told.not_to_send(code, says)
    return [says for _code, says in against]


def _no_page_where_blind(project) -> None:
    """Where the journal's review is blind, the page an earlier build wrote is removed by a
    build that writes none, the annotated build and `submit --document`, and by one that is
    refused before it would: it names the repository (rounds 1 and 2 of #1116)."""
    from manuscript_guard.build.code_links import blind

    if blind(project):
        _said_code_links(project, None)


def _said_code_links(project, links) -> None:
    """The page of code links written and said, where they are on; and a page an earlier
    build wrote removed where they are not, since a journal's review may have become blind
    since, and the page names the repository."""
    from manuscript_guard.build.code_links import SETTING, blind
    from manuscript_guard.build.code_links_page import NAME, write

    build = project.path("build")
    if links is None:
        stale = build / NAME
        if stale.is_file():
            stale.unlink()
            print(f"removed {stale} (code links are not written for this build)")
        if project.setting(SETTING) is True and blind(project):
            print("no code links: the journal's review is blind, and a link names the "
                  "repository and so its owner")  # fmt: skip
        return
    title = project.setting("title")
    written = write(links, build, title if isinstance(title, str) else None)
    build_told.made(written, build_told.CODE_LINKS)
    print(f"wrote {written} ({links.linked()} of {len(links.items)} items linked to their "
          "script at a commit)")  # fmt: skip
    if links.linked() and links.linker.repository is not None:
        # Asking the host would make an offline build link differently from a connected one.
        says = (f"A reader can follow the links only once {links.linker.repository.address} "
                "is public.")  # fmt: skip
        build_told.before_sending(build_told.OPEN_REPOSITORY, says)
        print(f"  {says}")


def _of_blind_check(finding) -> bool:
    """Whether a `docx-unreadable` is the blind check's, which says what it was reading
    for; the live-field check's says it could not inspect the built document."""
    from manuscript_guard.build.blinding import UNREAD_FOR

    return finding.code == "docx-unreadable" and UNREAD_FOR in finding.message


def _by_citeproc(project, assembled, args: argparse.Namespace
                 ) -> tuple[argparse.Namespace, Finding | None]:  # fmt: skip
    """`args` as `--offline` gives them where the paper or its supplement cites a work by its
    identifier, with the note that says so, printed here; as they are, and None, otherwise.
    Taken before the style is: an offline build formats in the journal's (`_journal_style`)."""
    from manuscript_guard.build.document import cited_by_identifier, citeproc_note
    from manuscript_guard.gates.numbers import is_supplementary

    if getattr(args, "offline", False):
        return args, None
    keys = cited_by_identifier(assembled)
    if not keys:
        return args, None
    folder = project.path("manuscript")
    note = citeproc_note(keys, supplement=any(is_supplementary(folder, path)
                                              for path in _cli().source_files(folder)))
    noted = Report().with_findings(note)
    build_told.found(noted)
    print(noted.render(project.root))
    return argparse.Namespace(**{**vars(args), "offline": True}), note


def _said_live_citations(fields: int | None) -> None:
    """How many live Zotero citation fields the document holds, and that its reader sees them,
    and its reference list, only once Zotero refreshes them in Word. Sent on as it was built,
    a co-author's copy showed placeholders and "{Bibliography: in Word, open the Zotero tab and
    click Refresh}" (athlete-leakage-study A8; Basile, 2026-12-11)."""
    if not fields:
        return
    print(f"{fields} live Zotero citation field{'' if fields == 1 else 's'}")
    build_told.before_sending(build_told.REFRESH, build_told.TO_REFRESH)
    print(f"  {build_told.TO_REFRESH}")


def _said_build_error(exc: BuildError, offline: bool) -> None:
    """A build that could not run, said. A live build Zotero could not have made says its
    own reason (`ZoteroNotReady`), and so does a document held open in Word
    (`DocumentHeldOpen`); any other names `--offline` in case Zotero was the cause."""
    from manuscript_guard.build.document import (
        DocumentHeldOpen,
        LiveBuildFailed,
        ZoteroNotReady,
    )

    print(f"manuscript-guard: {exc}", file=sys.stderr)
    perhaps = not offline and not isinstance(exc, (ZoteroNotReady, DocumentHeldOpen))
    if perhaps:
        print(f"  {build_told.IF_ZOTERO.says}", file=sys.stderr)
    code = build_told.code_of(exc, build_told.BUILD)
    instead = (build_told.OFFLINE_INSTEAD if code == build_told.NO_ZOTERO
               else build_told.IF_ZOTERO if perhaps and isinstance(exc, LiveBuildFailed)
               else None)  # fmt: skip
    build_told.stopped(code, str(exc), *([instead] if instead else []))


def cmd_submit(args: argparse.Namespace) -> int:
    """`submit`: what it did told as it goes, and with `--json` printed as one object, as a
    build's is (`cmd_build`). With `--made` it makes none, and says which one is there."""
    if getattr(args, "made", False):
        from manuscript_guard import pack_told

        return pack_told.command(args)
    return _told(args, submit_told, _submit)


def _submit(args: argparse.Namespace) -> int:
    """Assemble everything a journal asks for, once the submission check passes."""
    from manuscript_guard.build.document import LIVE, OFFLINE, BuildError, MisreadError

    build_told.step("check")
    report, project, stage, _deferred = running.run_all(args.path, submission=True)
    from manuscript_guard.gates.revision import rounds
    from manuscript_guard.text.reader import LATEX, manuscript_format

    in_latex = manuscript_format(project.path("manuscript")) == LATEX or getattr(
        args, "latex", False)  # fmt: skip
    found = report
    if args.document is None and not in_latex:
        # As `build` does: this writes the Word documents anew, and a change to the paper stopped
        # the pack until it had been built once for nothing (2027-01-01).
        report = _without_stale_document(report, project, args)
    build_told.held_to(stage, report)
    submit_told.into(project.path("build") / "submission")

    # A marked-up copy given as the document is refused by name before the copies are
    # cleared: in build/marked-up/, it would be taken away first and reported missing.
    if args.document is not None and (
        refused := _cli()._refused_marked_up(args.document, "packed as the manuscript")
    ):
        build_told.stopped(submit_told.DOCUMENT, refused)
        return 1
    if rounds(project):
        # Before anything can stop the pack, as `build` does: a copy left by an earlier run
        # is of an older source (round 3 of #396).
        _cleared_marked_up(project)
    if not report.ok and not args.skip_checks:
        print(report.render(project.root))
        says = (f"{len(report.failures)} failing. A submission pack is the version you send "
                "anywhere, so it is not assembled while anything is outstanding.")  # fmt: skip
        build_told.stopped(build_told.CHECKS, says, submit_told.TO_SEE_IT)
        print(f"\n{says}\n{submit_told.TO_SEE_IT.says}")
        return 1

    from manuscript_guard.gates.pack import standing

    # Before the documents are built, which takes a while: a change made meanwhile may be in
    # them or not, and the pack is then said to be of an earlier version. A document given was
    # built before, and says of what itself.
    of = standing(project, given=args.document)
    build_told.step("write")
    if in_latex:
        _no_page_where_blind(project)
        return _submit_latex(project, report, args, of)
    namespace, results, _literature, _ = load_namespace(project)
    from manuscript_guard.build.code_links import code_links
    from manuscript_guard.gates.numbers import is_supplementary

    # A document a co-author edited is packed as it came back: none is built here.
    links = code_links(project, results) if args.document is None else None
    if args.document is not None:
        _no_page_where_blind(project)
    assembled, assemble_report = _cli().assemble(project, namespace, results, links=links)
    if not assemble_report.ok:
        return _not_assembled(project, assemble_report)
    _cli()._print_assembly_warnings(assemble_report, project)
    # As `build` does, where the document is built here.
    by_citeproc = None
    if args.document is None:
        args, by_citeproc = _by_citeproc(project, assembled, args)

    document = args.document
    if document is None:
        mode = OFFLINE if args.offline else LIVE
        build_told.in_mode(mode, None if by_citeproc is None else by_citeproc.message)
        style = _cli()._journal_style(project, args)
        try:
            built = _cli().build_document(project, assembled, mode=mode, csl=style)
        except MisreadError as exc:
            return build_told.refused(1, build_told.MISREAD, str(exc))
        except BuildError as exc:
            _said_build_error(exc, args.offline)
            return 2
        build_told.found(built.report)
        # `build` prints this report and `submit` used to drop it, so `submit` verified
        # strictly less than an ordinary build. The finding it discarded was
        # `no-live-citations` — the case where the Zotero filter failed quietly and every
        # citation in the pack is dead text that vanishes when someone hits Refresh in Word.
        # That is the least acceptable place to be the quieter command.
        if built.report.findings:
            print(built.report.render(project.root))
        if not built.report.ok:
            return _no_pack(build_told.BUILD, "The document did not build cleanly.")
        _said_live_citations(built.report.counts.get("zotero_fields"))
        document = built.output
        if report.ok:
            _superseded_unchecked(project)
        # Built here as well as in `build`, so the supplement in the pack is the one that
        # belongs to this manuscript. Taking whatever `supplementary.docx` happened to be
        # lying in build/ is how a supplement arrives at a journal a version behind the
        # paper it is supplementing.
        if any(is_supplementary(project.path("manuscript"), one.path) for one in assembled):
            build_told.step("supplement")
        try:
            _cli()._build_supplement(project, assembled, mode=mode, csl=style, needed=True)
        except MisreadError as exc:
            build_told.refused(1, build_told.MISREAD, f"the supplement is not built: {exc}")
            print("\nThe pack is not assembled.")
            return 1
        except BuildError as exc:
            # The one on disk is an earlier build's, and was packed as this one's.
            why = exc.__cause__ if isinstance(exc.__cause__, BuildError) else exc
            build_told.refused(2, build_told.code_of(why, build_told.BUILD), str(exc))
            print(f"\nThe pack is not assembled.{_earlier_pack(project)}")
            return 2
        left = _left_stale(project, found, report)
        if left.findings:
            report = report.merge(left)
            build_told.held_to(stage, report)
            print(left.render(project.root))
            if not args.skip_checks:
                return _no_pack(build_told.CHECKS,
                                "A document in the build folder is of an earlier version, and this "
                                "build did not write it again: move it out.")  # fmt: skip
        _said_code_links(project, links)

    # A build refused as a misread removes its document and its supplement, and a pack was
    # then assembled without either, and reported as made.
    from manuscript_guard.build.submission import supplement_for

    supplement = supplement_for(project, document)
    wants_supplement = any(
        is_supplementary(project.path("manuscript"), p)
        for p in _cli().source_files(project.path("manuscript"))
    )
    for needed in [document, *([supplement] if wants_supplement else [])]:
        if not needed.is_file():
            return build_told.refused(2, submit_told.MISSING,
                                      f"{needed} does not exist; build it first")  # fmt: skip
    # The document packed may be a copy a co-author edited in Word, which is where the
    # author fields come from; the build checked only the one it made.
    from manuscript_guard.build.blinding import check_blinded

    # At a revision, the copy that shows what changed since the round's document, which
    # journals ask for beside the manuscript itself.
    marked: list[tuple[Path, str]] = []
    marked_notes: list[submit_told.Note] = []
    if rounds(project):
        from manuscript_guard.markedup import MarkedUpError

        build_told.step("marked-up")
        form = "highlighted" if args.highlight else "tracked"
        try:
            made, said = _marked_up(
                project, document, supplement if wants_supplement else None,
                since=None, round_number=None, form=form, by_option=False,
            )  # fmt: skip
            marked_notes = [
                submit_told.Note(submit_told.MARKED_UP, one, not_packed=True)
                if _NOT_MARKED_UP in one else submit_told.Note(build_told.MARKED_UP_NOTE, one)
                for one in said
            ]  # fmt: skip
        except MarkedUpError as exc:
            marked_notes = [_no_marked_up(str(exc))]
            made = []
        suffix = "-highlighted" if form == "highlighted" else "-marked-up"
        marked = [(path, f"{path.name.split('.')[0]}{suffix}.docx") for _old, path in made]

    build_told.step("look-over")
    packed = [document] if args.document is not None else []
    packed += [supplement] if wants_supplement else []
    packed += [path for path, _name in marked]
    blind = merge_all([check_blinded(project, path) for path in packed])
    build_told.found(blind)
    if blind.findings:
        print(blind.render(project.root))
    if not blind.ok:
        return _no_pack(build_told.NAMES_AUTHOR,
                        "The document names an author, or could not be read to tell, and the "
                        "journal's review is blind.")  # fmt: skip
    # Each document packed, as the one built was: a co-author's copy can hold what the
    # build did not write. The supplement built here was checked as it was built.
    from manuscript_guard.build.hidden_text import check_hidden_text, hides

    unseen = merge_all([check_hidden_text(path) for path in packed])
    build_told.found(unseen)
    if hides(unseen):
        print(unseen.render(project.root))
        return _no_pack(build_told.HIDES_TEXT,
                        "A document holds text its reader does not see, or words to a model where "
                        "its reader does not look.")  # fmt: skip

    return _assembled(project, report, document, marked_notes, of=of, extra=marked)


def _assembled(project, report, document: Path, notes: list[submit_told.Note],
               **parts: Any) -> int:  # fmt: skip
    """The pack made of the documents, `parts` being the rest `assemble_pack` is given, and what
    is said of it. Where it stops once the folder was emptied, that is said too: `submit` names the
    pack of an earlier run where it leaves one, and said nothing where that was gone."""
    from manuscript_guard.build import SubmissionError, assemble_pack

    build_told.step("pack")
    try:
        coauthors = _coauthor_verification(project)
        pack = assemble_pack(project, document, checked=report.ok,
                             coauthor_verification=coauthors.text, **parts)  # fmt: skip
    except SubmissionError as exc:
        status = build_told.refused(2, submit_told.PACK, str(exc))
        _said_emptied(project)
        return status
    except Exception:
        _said_emptied(project)
        raise
    return _packed(project, report, pack, notes, coauthors)


def _said_emptied(project) -> None:
    if submit_told.emptied():
        folder = _shown_path(project, project.path("build") / "submission")
        print(f"{submit_told.EMPTIED} {folder} is a part of one.")


def _no_pack(code: str, why: str) -> int:
    """No pack is made of what was built, and why."""
    says = f"{why} The pack is not assembled."
    build_told.stopped(code, says)
    print(f"\n{says}")
    return 1


def _no_marked_up(why: str) -> submit_told.Note:
    return submit_told.Note(submit_told.MARKED_UP, f"no marked-up copy is packed: {why}",
                            not_packed=True)  # fmt: skip


def _earlier_pack(project) -> str:
    """Said where a pack is not assembled and one is there: it is left as it was, and nothing in
    its folder says that it is not the one just asked for. Files with no manifest are none."""
    pack = project.path("build") / "submission"
    return (f" {_shown_path(project, pack)} holds the pack of an earlier run."
            if (pack / "MANIFEST.yaml").is_file() else "")  # fmt: skip


def _submit_latex(project, report, args: argparse.Namespace, of: dict[str, Any]) -> int:
    """`submit` for a LaTeX manuscript, or `submit --latex` for a Markdown one: the source as
    one folder, `latex/`, compiled alone, and that compile's PDFs as the documents (steps 10
    and 11)."""
    from manuscript_guard.build.blinding import check_blinded_latex
    from manuscript_guard.build.document import BuildError
    from manuscript_guard.build.latex import LatexMissing
    from manuscript_guard.build.latex_pack import pack_latex
    from manuscript_guard.gates.revision import rounds

    if args.document is not None:
        return build_told.refused(2, build_told.OPTIONS,
                                  "--document packs a Word document a co-author edited, and a "
                                  "LaTeX manuscript is packed from its source")  # fmt: skip
    build_told.in_latex(args.offline)
    from manuscript_guard.text.reader import LATEX, manuscript_format

    if manuscript_format(project.path("manuscript")) != LATEX:
        packed = _cli()._latex_from_markdown(project, args)
        if isinstance(packed, int):
            return packed
    else:
        namespace, results, _literature, _ = load_namespace(project)
        try:
            packed = pack_latex(project, namespace, results, engine=_cli()._latex_engine(project))
        except LatexMissing as exc:
            return build_told.refused(2, build_told.NO_LATEX, str(exc))
        except (BuildError, OSError) as exc:
            return build_told.refused(1 if isinstance(exc, BuildError) else 2,
                                      build_told.code_of(exc, build_told.LATEX),
                                      f"the pack is not assembled: {exc}")  # fmt: skip
        from manuscript_guard.build.code_links import latex_code_links

        _said_code_links(project, latex_code_links(project, results))
    if packed.undefined:
        for left in packed.undefined:
            print(f"LaTeX left the {left} undefined")
        return _no_pack(build_told.UNDEFINED,
                        "An undefined citation or reference fails at submission: the PDF prints "
                        f"`?` where it stands ({', '.join(packed.undefined)}).")  # fmt: skip
    build_told.step("look-over")
    blind = check_blinded_latex(project, list(packed.files))
    build_told.found(blind)
    if blind.findings:
        print(blind.render(project.root))
    if not blind.ok:
        says = "The source names an author, and the journal's review is blind."
        return _no_pack(build_told.NAMES_AUTHOR, says)
    notes = []
    if rounds(project):
        notes.append(_no_marked_up("`build --marked-up` makes Word copies, and the LaTeX source "
                                   "is packed without one"))  # fmt: skip
    return _assembled(project, report, packed.documents[0], notes, of=of,
                      extra=[(path, f"latex/{path.name}") for path in packed.files],
                      supplements=packed.documents[1:])  # fmt: skip


@dataclass(frozen=True)
class _Coauthors:
    """What `submit` packs and says of the co-authors' checking: the publisher's copy of the
    recap, where the project has a record; a warning for each flag still open; and why no copy
    is packed, where one is not."""

    text: str | None = None
    flags: Report = field(default_factory=Report)
    notes: tuple[str, ...] = ()


def _coauthor_verification(project) -> _Coauthors:
    """The publisher's recap for the pack, and `coauthor-flag-open` for each current `wrong`
    or `code` that is still the latest answer of the person who gave it. Said, and never
    refused: whether to send with a co-author's flag open is the corresponding author's call
    (decision 7 (a)). The warnings need the record and the items only, so they are said where
    the copy cannot be made, the register unreadable, say (round 2 of #465)."""
    import csv
    import io

    from manuscript_guard.checking.items import ItemsError
    from manuscript_guard.checking.recap import RecapError, earlier_for, flags_of, make
    from manuscript_guard.checking.store import decisions_path
    from manuscript_guard.text.reader import LATEX, manuscript_format

    if not decisions_path(project.root).is_file():
        return _Coauthors()
    if manuscript_format(project.path("manuscript")) == LATEX:
        return _Coauthors(notes=(f"{_NO_RECAP}: `checker` reads a Markdown manuscript only",))
    said = io.StringIO()
    try:
        # What it prints of the items it leaves out is for `checker`; what it could not read
        # is said below, since the table is the poorer for it.
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(said):
            items = _cli()._checking_items(project, None)
    except ItemsError as exc:
        return _Coauthors(notes=(f"{_NO_RECAP}: {exc}",))
    unread = tuple(f"coauthor-verification.md: {line}" for line in said.getvalue().splitlines())
    try:
        text = make(project, items, earlier=earlier_for(project), publisher=True).text
    except RecapError as exc:
        text, unread = None, (*unread, f"{_NO_RECAP}: {exc}")
    try:
        open_ = flags_of(project.root, items)
    except (OSError, UnicodeDecodeError, csv.Error):
        # The record itself cannot be read: the note above says so.
        open_ = ()
    flags = tuple(
        Finding(
            gate="BUILD", code="coauthor-flag-open", severity=WARN,
            message=say(
                "{person} answered {status} on {item}, and has given no later answer on it, nor "
                "has it changed since: {note}", person=flag.by, status=repr(flag.status),
                item=flag.title or flag.id, note=flag.note or say("no note")),
            path=decisions_path(project.root),
            hint="any later answer of theirs on it, or an edit to the item, closes it: change "
            "what they asked for, or ask them again (`checker build`); `checker recap` lists "
            "each with its sentence or its steps",
        )
        for flag in open_
    )  # fmt: skip
    return _Coauthors(text, Report(flags), unread)


def _packed(project, report, pack, notes: list[submit_told.Note],
            coauthors: _Coauthors | None = None) -> int:  # fmt: skip
    """What `submit` says of the pack it assembled."""
    submit_told.packed(pack)
    print(f"submission pack: {pack.directory}")
    if not report.ok:
        submit_told.noted(submit_told.Note(
            submit_told.UNCHECKED,
            f"assembled with --skip-checks; {pack.manifest.name} records that."))  # fmt: skip
    for path in pack.files:
        print(f"  {path.relative_to(pack.directory)}")
    print(f"  {pack.manifest.name}")
    for note in (*pack.noted, *notes):
        submit_told.noted(note)
    # Said, and not refused: whether to send without an approval is the corresponding
    # author's call, and an approval given by e-mail is still one.
    from manuscript_guard.approvals import check_approvals

    _said_to_settle(project, submit_told.APPROVAL, check_approvals(project))
    coauthors = coauthors or _Coauthors()
    for note in coauthors.notes:
        submit_told.noted(submit_told.Note(submit_told.COAUTHORS, note, _NO_RECAP in note))
    # As the approvals are: said, not refused (decision 7 (a) of Task 1).
    _said_to_settle(project, submit_told.COAUTHOR_ANSWER, coauthors.flags)
    if says := _no_letter(project):
        submit_told.before_sending(submit_told.COVERING_LETTER, says)
        print(f"\n{says}")
    _declare_in_letter(project)
    return 0


def _no_letter(project) -> str | None:
    """That there is no covering letter, and how one is begun; None where there is one. Said, and
    not refused: some journals take none (Basile, 2026-12-31)."""
    from manuscript_guard import covering_letter

    says = "Still to write, where the journal takes one: the covering letter"
    letter = covering_letter.of(project)
    if letter is None:
        return f"{says}. It is begun once `target_journal` in paper.yaml names the journal."
    if letter.path.is_file():
        return None
    if letter.round is not None:
        says += " that goes with this revision"
    return (f"{says}. `manuscript-guard covering-letter --begin` begins {letter.file(project)} "
            "with what is on record.")  # fmt: skip


def _said_to_settle(project, code: str, report: Report) -> None:
    """What only a person settles, found of a pack that is made all the same."""
    build_told.found(report)
    for finding in report.findings:
        submit_told.before_sending(code, finding.message)
    if report.findings:
        print()
        print(report.render(project.root))


def _declare_in_letter(project) -> None:
    """The earlier outputs the covering letter has to declare and does not name: G8 sees whether
    the manuscript cites them."""
    from manuscript_guard import covering_letter
    from manuscript_guard.build import covering

    try:
        said = covering.text(project) or ""
    except ContractError:
        return  # said among what is not packed
    overlapping = covering_letter.undeclared(project, said)
    if overlapping:
        print("Declare in the covering letter the earlier outputs this paper overlaps with "
              "(ICMJE):")  # fmt: skip
        for output in overlapping:
            named = f"{output.kind}: {output.citekey or output.title}"
            submit_told.before_sending(submit_told.EARLIER_OUTPUT, submit_told.DECLARE + named)
            print(f"  {named}")


def add_package(sub: argparse._SubParsersAction) -> None:
    """Add `package` and `deposit`."""
    package = sub.add_parser(
        "package",
        help="write the package to deposit for reproducibility: the code, the results and "
        "what they ran with, never the data a custodian keeps",
        description="Writes build/package/<name>/ and its .zip: the analysis scripts, the "
        "results and their digests, the figure scripts and figures, the plan, the literature "
        "ledger, the lockfiles and the licence, with a README that says how to run it again "
        "and what `verify` checks, CITATION.cff, the results the paper binds (BOUND.md), the "
        "inputs and where each is (INPUTS.md), and every file's SHA-256. An input goes in "
        "only when it is declared synthetic or listed in paper.yaml's package.share; a "
        "restricted one never does. Refused while G1 fails, while a fragment holds a count "
        "below the custodian's minimum, and, where the custodian restricts sending, until "
        "they sign the package off. It uploads nothing. --citation, --ro-crate, "
        "--root-citation and --companion add a description of the package made from the "
        "records (docs/deposit.md).",
    )
    package.add_argument("path", nargs="?", type=Path, default=Path.cwd())
    package.add_argument("--dry-run", action="store_true",
                         help="list what would go in and what would be left out, and write "
                         "nothing")  # fmt: skip
    package.add_argument("--with-manuscript", action="store_true",
                         help="add the manuscript's source; BOUND.md is there either way")
    package.add_argument("--skip-checks", action="store_true",
                         help="write it although G1 fails, and say so in MANIFEST.yaml")
    package.add_argument("--citation", action="store_true",
                         help="add .zenodo.json, the metadata of a Zenodo record of the "
                         "package, beside CITATION.cff")  # fmt: skip
    package.add_argument("--ro-crate", action="store_true",
                         help="describe the package as an RO-Crate 1.1 "
                         "(ro-crate-metadata.json), with only the relationships its files "
                         "show to hold, the rest in RELATIONS.md, and the model cards in "
                         "MODELS.md; implies --citation")  # fmt: skip
    package.add_argument("--root-citation", action="store_true",
                         help="also write CITATION.cff and .zenodo.json at the project's root, "
                         "each only where none is there; one there is never written over. "
                         "Implies --citation")  # fmt: skip
    package.add_argument("--companion", action="store_true",
                         help="add the companion page, ro-crate-preview.html, and its copy "
                         "index.html: one self-contained page of the paper's findings, the "
                         "evidence for each, its figures, methods, limitations and the "
                         "co-authors' checking, made from the records with pandoc; implies "
                         "--ro-crate")  # fmt: skip
    package.add_argument("--json", action="store_true",
                         help="what goes in, what is left out and why, and what stops it, as "
                         "JSON, for a program that shows them; with or without --dry-run")
    package.set_defaults(func=_cli().cmd_package)

    from manuscript_guard.deposit.bundles import BUNDLES, TARGETS

    deposit = sub.add_parser(
        "deposit",
        help="stage a bundle for Zenodo, OSF, arXiv, medRxiv or a GitHub Pages site in "
        "build/deposit/, with a deterministic archive, once the data custodian's checks pass; "
        "it sends nothing unless asked to reserve a Zenodo DOI, stage at Zenodo or OSF, or "
        "publish at Zenodo",
        description="Writes build/deposit/<target>-<bundle>/ and a .zip of it, or for arXiv "
        "a .tar.gz of the LaTeX source, and lists what went in and what stayed out. The data "
        "custodian's checks come first and stop it: a count below the minimum in the results "
        "it carries, or for a preprint in the manuscript; an input declared restricted that "
        "git tracks or that it would carry; and, where the custodian restricts sending, a "
        "bundle they have not signed off (DEPOSIT/custodian/<target>/<bundle>). A plan the "
        "first results were written from is no pre-registration, and goes only with "
        "--retrospective. A release and a preprint are refused while `check --stage submission` "
        "fails. Nothing is uploaded and nothing is pushed, unless --reserve-doi, --stage or "
        "--publish asks, with the host's token in the environment; --publish asks you at a "
        "terminal to type the DOI (docs/deposit.md).",
    )
    deposit.add_argument("path", nargs="?", type=Path, default=Path.cwd())
    deposit.add_argument("--target", required=True, choices=TARGETS,
                         help="where the bundle is for")  # fmt: skip
    deposit.add_argument("--bundle", required=True, choices=BUNDLES,
                         help="what it holds: the analysis plan, the release of the package "
                         "and how it was checked, or the preprint")  # fmt: skip
    deposit.add_argument("--dry-run", action="store_true",
                         help="list what would go in and what would stay out, and write "
                         "nothing in build/deposit/")  # fmt: skip
    deposit.add_argument("--retrospective", metavar="WHY",
                         help="deposit a plan the first results were already written from, "
                         "labelled as deposited after them, with why it is deposited now")
    deposit.add_argument("--reserve-doi", action="store_true",
                         help="Zenodo: make a draft with its DOI reserved, recorded in "
                         "deposit/receipts/; for a release at Zenodo itself, write it into "
                         "paper.yaml as package.doi once you say yes (ZENODO_TOKEN, or "
                         "ZENODO_SANDBOX_TOKEN, in the environment)")  # fmt: skip
    deposit.add_argument("--stage", action="store_true",
                         help="stage the bundle and send it: to the Zenodo draft, or as a "
                         "private OSF project (OSF_TOKEN); each file's md5 is checked")
    deposit.add_argument("--publish", action="store_true",
                         help="Zenodo: publish the staged draft, only when the bundle is "
                         "unchanged since it was staged and you type its DOI at a terminal; "
                         "--yes does not answer that")  # fmt: skip
    deposit.add_argument("--yes", action="store_true",
                         help="with --reserve-doi, write package.doi without asking")
    deposit.set_defaults(func=_cli().cmd_deposit)


def add_proof(sub: argparse._SubParsersAction) -> None:
    """Add `proof` and `communicate`."""
    proof = sub.add_parser(
        "proof",
        help="compare the publisher's proof with the document sent, and list the corrections",
        description="Reads the typeset proof (PDF, JATS XML, HTML or text) and holds it to "
        "the document in the submission pack, part by part and table cell by cell, and its "
        "title page to authors.yaml. A changed number, sign, decimal mark, unit, citation, "
        "reference, name, affiliation, ORCID iD or e-mail address, or a part the proof "
        "leaves out, is a correction; a copy-editor's change of words is shown for you to "
        "accept or query. Nothing is sent.",
    )
    proof.add_argument("proof", type=Path, help="the proof: .pdf, .xml, .html or .txt")
    proof.add_argument("path", nargs="?", type=Path, default=Path.cwd())
    proof.add_argument(
        "--against", type=Path, metavar="DOCX",
        help="the document to compare with, where it is not the submission pack's",
    )  # fmt: skip
    proof.add_argument(
        "--supplementary", action="store_true",
        help="the proof is of the supplement, typeset as its own document",
    )  # fmt: skip
    proof.add_argument(
        "--out", type=Path, metavar="FILE",
        help="also write the corrections as a numbered list, to paste into the reply",
    )  # fmt: skip
    proof.add_argument("--json", action="store_true", help="the report as JSON")
    proof.set_defaults(func=_cli().cmd_proof)

    from manuscript_guard.communicate.templates import TEMPLATES

    communicate = sub.add_parser(
        "communicate",
        help="write the brief and the graphical abstract, and hold what is said of the paper "
        "outside it to the paper",
        description="Opt-in: `communication: {enabled: true}` in paper.yaml. `brief` writes "
        "communication/brief.yaml, the paper's own sentences that every communication restates; "
        "`graphical-abstract` draws two concepts of a graphical abstract from it, as SVG, with "
        "their alternative text; `build` writes each channel's text from the brief, with slots "
        "for what only a person or an agent can write, and preview.html; `status` says what "
        "is due, given the publication's status and its dates; `check` holds the brief to the "
        "manuscript, and each text under communication/ and the graphical abstract to the "
        "brief, the results, the embargo and the journal's sharing policy; `approve` records an "
        "author's approval of a channel's text; `publish` writes what it would send to "
        "communication/outbox/, and with --post posts it to Bluesky or Mastodon, once checked, "
        "approved and past the embargo; `orcid` asks ORCID's public records whether the paper's "
        "DOI is on them. Nothing else is sent, and `check` never reads communication/.",
    )
    communicate.add_argument(
        "verb", choices=["brief", "graphical-abstract", "check", "build", "status", "approve",
                         "publish", "orcid"],
    )  # fmt: skip
    communicate.add_argument(
        "words", nargs="*", metavar="[CHANNEL] [PATH]",
        help="approve, publish: the channel, then the project's folder; the rest: the folder",
    )  # fmt: skip
    communicate.add_argument(
        "--as", dest="as_author", metavar="AUTHOR",
        help="approve: the author, as authors.yaml names them, whose account posts the text; "
        "publish researchgate --done: who took the steps",
    )  # fmt: skip
    communicate.add_argument(
        "--post", action="store_true",
        help="publish: post it, once checked, approved and past the embargo, with the "
        "credentials in the environment; the author's to run, never an agent's",
    )  # fmt: skip
    communicate.add_argument(
        "--resume", action="store_true",
        help="publish --post: post the rest of a thread that stopped part-way",
    )  # fmt: skip
    communicate.add_argument(
        "--done", action="store_true",
        help="publish researchgate: record that you took the steps",
    )  # fmt: skip
    communicate.add_argument(
        "--was-posted", metavar="LINK_OR_ID",
        help="publish --post --resume, Mastodon: the post whose answer was lost is on the "
        "account's page, at this link or id; it is recorded, and the rest is posted",
    )  # fmt: skip
    communicate.add_argument(
        "--not-posted", action="store_true",
        help="publish --post --resume, Mastodon: the post whose answer was lost is not on the "
        "account's page; it is sent again, under a new key",
    )  # fmt: skip
    communicate.add_argument(
        "--abandon", action="store_true",
        help="publish: record that a thread stopped part-way is left as it is, so that a new "
        "one may begin; the author's to run",
    )  # fmt: skip
    communicate.add_argument(
        "--force", action="store_true",
        help="brief, build: write it again over the one there is, and what was written "
        "into it",
    )  # fmt: skip
    communicate.add_argument(
        "--channels", action="append", metavar="NAME[,NAME]",
        help="build: the channels to write (bluesky, bluesky-thread, mastodon, "
        "mastodon-thread, overview, poster, storyboard, data-announcement, linkedin, "
        "researchgate, press-release, pitch, newsletter, plain-language-summary, "
        "plain-language-patients, plain-language-clinicians, plain-language-policymakers, "
        "video-script, translation-<language>); paper.yaml's communication.channels where "
        "none is named",
    )  # fmt: skip
    communicate.add_argument(
        "--prepare", action="store_true",
        help="status: write the texts that are due and not yet written",
    )  # fmt: skip
    communicate.add_argument(
        "--template", choices=sorted(TEMPLATES),
        help="graphical-abstract: the panels' headings, where the study_type's are not wanted",
    )  # fmt: skip
    communicate.add_argument("--json", action="store_true", help="check: the report as JSON")
    communicate.add_argument(
        "--only", choices=["brief", "texts", "graphical-abstract"],
        help="check: one part of what is checked",
    )  # fmt: skip
    communicate.set_defaults(func=_cli().cmd_communicate)


def add_render(sub: argparse._SubParsersAction) -> None:
    """Add `render`."""
    render = sub.add_parser("render", help="substitute bindings into build/rendered")
    render.add_argument("path", nargs="?", type=Path, default=Path.cwd())
    render.set_defaults(func=_cli().cmd_render)


def add_build(sub: argparse._SubParsersAction) -> None:
    """Add `build`."""
    build = sub.add_parser("build", help="produce the .docx")
    build.add_argument("path", nargs="?", type=Path, default=Path.cwd())
    build.add_argument(
        "--offline",
        action="store_true",
        help="format citations from references.bib instead of live Zotero fields, and fetch "
        "nothing from the web",
    )
    build.add_argument(
        "--annotated",
        action="store_true",
        help="write manuscript.annotated.docx instead: every number highlighted by what "
        "backs it, with its source shown on hover",
    )
    build.add_argument(
        "--csl",
        type=Path,
        help="citation style, for offline builds; the journal's, kept by `style`, otherwise",
    )
    build.add_argument("-o", "--output", type=Path)
    build.add_argument("--skip-checks", action="store_true", help="build even if gates fail")
    build.add_argument("--stage", choices=STAGES, help="how far along you are")
    build.add_argument(
        "--submission",
        action="store_true",
        help="the version you send anywhere: unanswered review findings fail the build",
    )
    build.add_argument(
        "--json",
        action="store_true",
        help="print what was built, whether it may be sent and why not, and what was found, "
        "for a program to read; the sentences go to standard error",
    )
    build.add_argument(
        "--latex",
        action="store_true",
        help="a Markdown manuscript as LaTeX: the source pandoc writes, checked against the "
        "Markdown, in build/latex/submission/, and its PDF",
    )
    build.add_argument(
        "--marked-up",
        action="store_true",
        help="also write build/marked-up/: the revision with every change since the document "
        "the journal received shown as Word tracked changes",
    )
    build.add_argument(
        "--since",
        type=Path,
        help="with --marked-up: the document sent, where the revision round kept none",
    )
    build.add_argument(
        "--since-supplement",
        type=Path,
        help="with --marked-up: the supplement sent, where the revision round kept none",
    )
    build.add_argument(
        "--round",
        type=_cli().Whole(1),
        help="with --marked-up: the revision round, the latest by default",
    )
    build.add_argument(
        "--highlight",
        action="store_true",
        help="with --marked-up: show the changes highlighted and struck through, not tracked",
    )
    build.set_defaults(func=_cli().cmd_build)


def add_submit(sub: argparse._SubParsersAction) -> None:
    """Add `submit`."""
    submit = sub.add_parser("submit", help="assemble the submission pack")
    submit.add_argument("path", nargs="?", type=Path, default=Path.cwd())
    submit.add_argument("--offline", action="store_true")
    submit.add_argument("--csl", type=Path)
    submit.add_argument("--document", type=Path, help="use an existing .docx instead of building")
    submit.add_argument(
        "--latex",
        action="store_true",
        help="pack a Markdown manuscript as LaTeX: the source in latex/ and its PDF",
    )
    submit.add_argument("--skip-checks", action="store_true")
    submit.add_argument(
        "--highlight",
        action="store_true",
        help="at a revision, pack the changes highlighted and struck through, not tracked",
    )
    submit.add_argument(
        "--json",
        action="store_true",
        help="print the files of the pack, what is not in it and why, and what is still to be "
        "done before it is sent, for a program to read; the sentences go to standard error",
    )
    submit.add_argument(
        "--made",
        action="store_true",
        help="make none, and say which pack is there: whether it was finished, passed the checks "
        "and is of the paper as it is, and what became of its files; with --json, for a program",
    )
    submit.set_defaults(func=_cli().cmd_submit)
