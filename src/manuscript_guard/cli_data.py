"""The commands of analysis and data.

`verify`, `harvest`, `vault`, `dictionary`, `palettes`, `models`, `values`, `trace` and
`related`: what each does, and the arguments each takes. `cli.build_parser` calls the
`add_...` functions where it added these subcommands itself, so they stand in the order they
stood in. Each
takes its command's function from `cli`, by name, as `build_parser` did (`_cli`): `cli`
imports this module, so nothing here imports `cli` when it is loaded.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from types import ModuleType

from manuscript_guard.assurance import record_verified
from manuscript_guard.contracts import load_namespace, load_project


def _cli() -> ModuleType:
    """`manuscript_guard.cli`, read when a command runs."""
    from manuscript_guard import cli

    return cli


def cmd_verify(args: argparse.Namespace) -> int:
    """Re-run the analysis and check it still produces the recorded results.

    Separate from `check` on purpose: it executes the project's own code, which a gate must
    never do, and it takes as long as the analysis does.
    """
    from manuscript_guard.verify import VerifyError, render, verify

    if args.package is not None:
        return _verify_package(args)
    project, contract_report = load_project(args.path)
    if not contract_report.ok:
        print(contract_report.render(project.root))
        return 2
    if args.receipt is not None:
        return _receipt(project, args.receipt, args.only, rscript=args.rscript,
                        python=args.python, timeout=args.timeout)  # fmt: skip
    try:
        result = verify(project, only=args.only, rscript=args.rscript, python=args.python,
                        timeout=args.timeout)  # fmt: skip
    except VerifyError as exc:
        print(f"manuscript-guard: {exc}", file=sys.stderr)
        return 2

    print(f"manuscript-guard verify — {project.root}")
    print(render(result, project.root))
    if result.verified_nothing:
        # 2 is "could not run", which is exactly what this is. Exiting 0 here would make a
        # run that re-ran nothing indistinguishable, to CI, from one that reproduced
        # everything.
        print("\nNothing was re-run, so nothing was verified.", file=sys.stderr)
        return 2
    if not args.only:
        # What `check` says of reproducibility: a run of every script, and only that.
        record_verified(project, result)
    return 0 if result.ok else 1


def _verify_package(args: argparse.Namespace) -> int:
    """`verify --package PKG`: the analysis run again from the package alone, and recorded
    where the package is one a project has in its build folder."""
    from manuscript_guard.verify import VerifyError, render
    from manuscript_guard.verify_package import owner, record_run, verify_package, withheld_lines

    if args.receipt is not None:
        print("manuscript-guard: --receipt runs where the data are, and a package holds none "
              "of them; give one of --package and --receipt", file=sys.stderr)  # fmt: skip
        return 2
    print(f"manuscript-guard verify --package {args.package}\n"
          "This runs the package's own code on this computer, in a copy of the package alone.")
    try:
        run = verify_package(args.package, only=args.only, rscript=args.rscript,
                             python=args.python, timeout=args.timeout)  # fmt: skip
    except VerifyError as exc:
        print(f"manuscript-guard: {exc}", file=sys.stderr)
        return 2
    print("\n".join([*withheld_lines(run), render(run.result, args.package)]))
    project = None if args.only else owner(args.package)
    if project is not None:
        record_run(project, run)
    if run.result.verified_nothing:
        print("\nNothing was re-run, so nothing was verified.", file=sys.stderr)
        return 2
    return 0 if run.result.ok else 1


def _receipt(project, site: str, only: list[str] | None, *, rscript: str | None = None,
             python: str | None = None, timeout: int | None = None) -> int:  # fmt: skip
    """`verify --receipt SITE`, run where the data are: each harvest entry naming the site
    run in a copy, and the receipt written."""
    from manuscript_guard.harvest import HarvestError, make_receipt

    if only:
        print("manuscript-guard: --receipt runs every entry naming the site; it takes no "
              "--only", file=sys.stderr)  # fmt: skip
        return 2
    try:
        path, written, warned = make_receipt(project, site, rscript=rscript, python=python,
                                             timeout=timeout)  # fmt: skip
    except HarvestError as exc:
        print(f"manuscript-guard: no receipt written: {exc}", file=sys.stderr)
        return 1
    print(f"manuscript-guard verify --receipt {site} — {project.root}")
    for said in warned:
        print(f"  [WARN] {said}")
    for name in written:
        print(f"  wrote {name}, from the run")
    print(f"  wrote {path.relative_to(project.root).as_posix()}")
    print("\nSend the outputs and the receipt, never the data. The receipt is not signed: it "
          "is this site's declaration of what ran and what came out.")
    return 0


def _from_project(root: Path, given: str | Path) -> str:
    """A path the command was given, as harvest.yaml writes it: from the project's root,
    where a relative one is read from too."""
    from manuscript_guard.harvest import HarvestError

    path = Path(given)
    if path.is_absolute():
        try:
            path = path.resolve().relative_to(root.resolve())
        except ValueError:
            raise HarvestError(f"{given} is outside the project {root}") from None
    return path.as_posix()


def cmd_vault(args: argparse.Namespace) -> int:
    """Register the vault, say whether this session can read it, or draw the synthetic copy
    (`vault/command.py`)."""
    from manuscript_guard.vault.command import cmd_vault as run

    return run(args)


def cmd_harvest(args: argparse.Namespace) -> int:
    """Add an entry to harvest.yaml and harvest it, or harvest every entry again. It reads
    output files and writes results fragments; it runs nothing."""
    from manuscript_guard.harvest import HarvestError, load_entries

    project, contract_report = load_project(args.path)
    if not contract_report.ok:
        print(contract_report.render(project.root))
        return 2
    root = project.root
    try:
        flags = ("script", "key", "input", "row_key", "columns", "digits", "receipt",
                 "counts", "restricted", "synthetic", "not_quoted")  # fmt: skip
        given = [name for name in flags
                 if getattr(args, name) is not None and getattr(args, name) is not False]
        if args.output is None and given:
            raise HarvestError(
                f"--{given[0].replace('_', '-')} describes an entry to add, and no OUTPUT was "
                "given: name it first, before --input, --columns or --counts, which take "
                "every word after them")  # fmt: skip
        entries = [_added(root, args)] if args.output is not None else load_entries(root)
        if not entries:
            raise HarvestError("harvest.yaml names no output to harvest: add one with "
                               "`harvest OUTPUT --script S --key K`")  # fmt: skip
    except HarvestError as exc:
        print(f"manuscript-guard: {exc}", file=sys.stderr)
        return 2
    return _harvest_each(root, entries)


def _added(root: Path, args: argparse.Namespace):
    """The entry the command's flags describe, checked and added to harvest.yaml."""
    from manuscript_guard.contracts._schema import validate
    from manuscript_guard.harvest import (
        Entry,
        HarvestError,
        Input,
        append_entry,
        harvested_document,
    )
    from manuscript_guard.harvest.config import HARVEST_FILE

    if not (args.script and args.key):
        raise HarvestError("an output is added with --script, the script that writes it, and "
                           "--key, the name its results go by")  # fmt: skip
    entry = Entry(
        key=args.key, output=_from_project(root, args.output),
        script=_from_project(root, args.script),
        inputs=tuple(Input(_from_project(root, given), args.restricted, args.synthetic)
                     for given in args.input or ()),
        row_key=args.row_key, columns=tuple(args.columns) if args.columns else None,
        digits=args.digits, receipt=args.receipt, quoted=not args.not_quoted,
        counts=tuple(args.counts) if args.counts else None,
    )  # fmt: skip
    checked = validate({"entries": [entry.spec()]}, "harvest", root / HARVEST_FILE)
    if not checked.ok:
        raise HarvestError(checked.render(root))
    # Read first, so that an output that cannot be harvested leaves no entry behind.
    harvested_document(root, entry)
    append_entry(root, entry)
    return entry


def _harvest_each(root: Path, entries: list) -> int:
    """Harvest each entry, saying what each wrote or why it could not."""
    from manuscript_guard.harvest import HarvestError, harvest_entry

    failed = 0
    for entry in entries:
        try:
            written = harvest_entry(root, entry)
        except HarvestError as exc:
            failed += 1
            print(f"  [FAIL] {entry.key}: {exc}")
            continue
        print(f"  {entry.output} -> {written.relative_to(root).as_posix()}, table.{entry.key}")
    receipted = any(entry.receipt for entry in entries)
    print("\nNothing was run: that each script writes its output is declared, and `check` "
          "says so until `verify` re-runs it"
          + (", or the site's receipt covers it." if receipted else "."))
    return 1 if failed else 0


def cmd_palettes(args: argparse.Namespace) -> int:
    """List the palettes shipped with the toolkit, with what the colour check says of each,
    or show one. Reads nothing of a project."""
    import json as json_module

    from manuscript_guard import palettes

    if args.show:
        try:
            found = palettes.palette(args.show)
            codes = palettes.colours(args.show, args.colours)
        except palettes.PaletteError as exc:
            print(f"manuscript-guard: {exc}", file=sys.stderr)
            return 2
        if args.json:
            print(json_module.dumps({"name": found.name, "colours": codes,
                                     "collection": found.collection, "kind": found.kind,
                                     "distinct": found.distinct, "lightness": found.lightness,
                                     "lightness_kept": found.lightness_kept,
                                     "claims_cvd": found.claims_cvd}, indent=1))  # fmt: skip
            return 0
        for line in palettes.describe(found, codes):
            print(line)
        return 0
    try:
        rows = palettes.chosen(kind=args.kind, colours=args.colours, safe=args.safe,
                               collection=args.collection)  # fmt: skip
    except palettes.PaletteError as exc:
        print(f"manuscript-guard: {exc}", file=sys.stderr)
        return 2
    if args.json:
        print(json_module.dumps([palettes.row(found) for found in rows], indent=1))
        return 0
    if not rows:
        print("no palette answers that; `manuscript-guard palettes` lists them all")
        return 1
    for line in palettes.table(rows, args.colours):
        print(line)
    return 0


def cmd_models(args: argparse.Namespace) -> int:
    """Print each model the analysis fitted as its card, with what G15 says of it.

    The card is what a co-author reads to say whether the model is the right one: what it is
    called, what the author says it is for, the sentence made from the fit, and each variable
    with the kind it was declared and how it entered."""
    from manuscript_guard.cards import model_cards

    project, _ = load_project(args.path)
    _namespace, results, _literature, _loaded = load_namespace(project)
    if not results.models:
        print("no models: an analysis records one with em.model() in Python, em$model() in R")
        return 0
    lines, report = model_cards(project, results)
    for line in lines:
        print(line)
    return 0 if report.ok else 1


def cmd_values(args: argparse.Namespace) -> int:
    """Write each LaTeX document's values file, `mgvalues.sty`, beside its entry file, from the
    results as they stand (DESIGN.md, "LaTeX manuscripts", "The values file")."""
    from manuscript_guard.build.latex_values import bound_refs, values_files

    project, _ = load_project(args.path)
    namespace, results, _literature, load_report = load_namespace(project)
    if not load_report.ok:
        print(load_report.render(project.root))
        return 2
    written = values_files(project, namespace, results)
    if not written:
        folder = project.path("manuscript")
        print("manuscript-guard: values writes a LaTeX manuscript's values file, and "
              f"{folder} holds no LaTeX entry file", file=sys.stderr)  # fmt: skip
        return 2
    bound = bound_refs(project)
    for each in written:
        each.path.write_text(each.text, encoding="utf-8", newline="\n")
        entries = each.text.count(r"\expandafter\def")
        print(f"wrote {each.path} ({entries} entr{'y' if entries == 1 else 'ies'})")
    # A value it has no way to print is left out; one a document binds prints `??` there.
    refused = [found for each in written for found in each.refused
               if found.ref in bound.get(each.path.parent, set())]  # fmt: skip
    for found in refused:
        print(f"manuscript-guard: {found}; the document prints ?? for it", file=sys.stderr)
    return 1 if refused else 0


def cmd_trace(args: argparse.Namespace) -> int:
    """List every number the manuscript prints with its document and its place, and check
    each place that can be read (`tracing.py`): exit 1 where a place does not hold its
    number. Writes the rows as the master file only where `--csv` or `--xlsx` is given."""
    from manuscript_guard import tracing
    from manuscript_guard.contracts import read_text
    from manuscript_guard.gates.numbers import source_files
    from manuscript_guard.text.reader import LATEX, manuscript_format

    project, _ = load_project(args.path)
    folder = project.path("manuscript")
    if folder.is_dir() and manuscript_format(folder) != LATEX:
        for path in source_files(folder):
            read_text(path)  # a file not UTF-8 is refused in a sentence, exit 2
    rows = tracing.trace_rows(project, quoted=not args.places_only)
    if rows:
        # A fragment that cannot be read would list its values as no such value: what is
        # wrong with it is said instead. A manuscript that binds nothing needs no results.
        _namespace, _results, _literature, load_report = load_namespace(project)
        if not load_report.ok:
            print(load_report.render(project.root))
            return 2
    said = sys.stderr if args.json else sys.stdout
    if args.json:
        print(tracing.as_json(rows))
    else:
        for line in tracing.table_lines(rows):
            print(line)
    if args.csv is not None:
        tracing.write_csv(args.csv, rows)
        print(f"wrote {args.csv}", file=said)
    if args.xlsx is not None:
        tracing.write_xlsx(args.xlsx, rows)
        print(f"wrote {args.xlsx}", file=said)
    return 1 if tracing.mismatched(rows) else 0


def cmd_related(args: argparse.Namespace) -> int:
    """Copy an earlier output's project in, or list how this paper compares with each."""
    import json

    from manuscript_guard.gates.related import compare_related
    from manuscript_guard.keys import keyed_json
    from manuscript_guard.literature.related import TakeError, load_related, read_snapshot, take

    project, _ = load_project(args.path)
    related, report = load_related(project)
    if related is None:
        if report.findings:
            print(report.render(project.root), file=sys.stderr)
            return 2
        print("manuscript-guard: there is no literature/related.yaml; the related-outputs "
              "skill says how to write one", file=sys.stderr)  # fmt: skip
        return 2
    if args.take is not None:
        return _take(project, related, args.take, take, TakeError)
    namespace, results, _literature, _loaded = load_namespace(project)
    found, rows = compare_related(project, namespace, results)
    if args.json:
        print(json.dumps({
            "outputs": [
                {"id": o.id, "kind": o.kind, "citekey": o.citekey, "title": o.title,
                 "shares": list(o.shares),
                 "copy": getattr(read_snapshot(project, o.id)[0], "manifest", None),
                 "compared": [vars(r) for r in rows if r.output == o.id]}
                for o in related.outputs
            ],
            "findings": keyed_json([f.keyed() for f in found.findings],
                                   [f.as_dict() for f in found.findings]),
        }, indent=2, ensure_ascii=False))  # fmt: skip
        return 0
    for output in related.outputs:
        print(f"{output.name}, {output.kind}, shares {' and '.join(output.shares)}")
        copy = read_snapshot(project, output.id)[0]
        if copy is not None:
            m = copy.manifest
            at = f" at {m['revision']}" if m.get("revision") else ""
            commit = f" (commit {m['commit'][:12]})" if m.get("commit") else ""
            print(f"  copy of {m['project']}{at}{commit}, taken {m['taken_on']}")
        for row in (r for r in rows if r.output == output.id):
            named = row.earlier if row.earlier == row.here else f"{row.earlier} = {row.here}"
            print(f"  {named}: {row.then} there, {row.now} here: {row.state}")
    print()
    print(found.render(project.root))
    return 0


def _take(project, related, wanted: list[str], take, failed) -> int:
    """Copy each named output's project in; all those that name one where none is named."""
    known = {output.id: output for output in related.outputs}
    unknown = [name for name in wanted if name not in known]
    if unknown:
        print(f"manuscript-guard: no earlier output is named {', '.join(unknown)} in "
              "literature/related.yaml", file=sys.stderr)  # fmt: skip
        return 2
    chosen = [known[name] for name in wanted] or [o for o in related.outputs if o.project]
    if not chosen:
        print("manuscript-guard: no earlier output names its project (`project:`), so there "
              "is nothing to copy", file=sys.stderr)  # fmt: skip
        return 2
    code = 0
    for output in chosen:
        try:
            record = take(project, output)
        except failed as exc:
            print(f"manuscript-guard: {exc}", file=sys.stderr)
            code = 2
            continue
        try:
            into = record.parent.relative_to(project.root).as_posix()
        except ValueError:  # `paths:` can put the literature folder outside the project
            into = str(record.parent)
        at = f" at {output.revision}" if output.revision else ""
        print(f"{output.id}: copied {output.project}{at} into {into}/")
    return code


def cmd_dictionary(args: argparse.Namespace) -> int:
    """Write the data dictionary out for whoever builds the form: REDCap's data dictionary,
    a plain CSV, or the form's outline. Each is written only where the dictionary reads and
    the shape can hold it; nothing is written on a refusal."""
    import os

    from manuscript_guard.contracts.dictionary import DICTIONARY, load_dictionary
    from manuscript_guard.dictionary_export import ExportRefused, outline, plain_csv, redcap

    wanted = [(target, make) for target, make in
              ((args.redcap, redcap), (args.csv, plain_csv), (args.outline, outline))
              if target is not None]  # fmt: skip
    if not wanted:
        print("say what to write: --redcap, --csv or --outline", file=sys.stderr)
        return 2
    # One file under two spellings, out.csv and OUT.csv on Windows, is one file (round 2).
    if len({os.path.normcase(target.resolve()) for target, _make in wanted}) < len(wanted):
        print("each of --redcap, --csv and --outline needs a file of its own", file=sys.stderr)
        return 2
    project, _ = load_project(args.path)
    dictionary, report = load_dictionary(project)
    if dictionary is None:
        if report.ok:
            print(f"there is no {DICTIONARY.as_posix()} to write out", file=sys.stderr)
            return 2
        print(report.render(project.root))
        return 1
    try:
        written = [(target, make(dictionary)) for target, make in wanted]
    except ExportRefused as refused:
        print(f"nothing written: {refused}", file=sys.stderr)
        return 1
    for target, made in written:
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(made.text.encode("utf-8"))
        except OSError as exc:
            print(f"cannot write {target}: {exc.strerror or exc}", file=sys.stderr)
            return 1
        print(f"wrote {target}")
        for said in made.left_out:
            print(f"  left out {said}")
    return 0


def add_verify(sub: argparse._SubParsersAction) -> None:
    """Add `verify`, `harvest` and `vault`."""
    verify = sub.add_parser(
        "verify",
        help="re-run the analysis and check it still produces the recorded results",
        description="Runs the project's analysis scripts into a scratch copy and compares "
        "the fragments value by value. This is the check a recomputed .sha256 cannot pass: "
        "a digest can be forged, a result cannot be forged into existence. Separate from "
        "`check` because it executes your code, and because it is slow.",
    )
    verify.add_argument("path", nargs="?", type=Path, default=Path.cwd())
    verify.add_argument(
        "--only",
        nargs="+",
        metavar="FRAGMENT",
        help="verify only these fragments, by stem (e.g. 01_disproportionality)",
    )
    verify.add_argument(
        "--receipt",
        metavar="SITE",
        help="at the site that holds the data: run each harvest entry naming SITE in a copy, "
        "and write receipts/SITE.receipt.json of what ran and what came out, by digest; "
        "refused where an output holds a count the custodian forbids",
    )
    verify.add_argument(
        "--package",
        type=Path,
        metavar="PKG",
        help="run the analysis from a package alone, the .zip or the folder `package` or "
        "`deposit` wrote, in a copy outside any project, and compare with the results packaged; "
        "a script that reads an input the package withholds is said not to be run. It runs the "
        "package's own code: for a package that is not yours, in a container or a virtual "
        "machine",
    )
    verify.add_argument(
        "--rscript",
        metavar="PATH",
        help="the Rscript to run R scripts with, for this run; MANUSCRIPT_GUARD_RSCRIPT names "
        "it for the machine, and otherwise the first Rscript on PATH runs them. Each script is "
        "said with the interpreter and version that ran it",
    )
    verify.add_argument(
        "--python",
        metavar="PATH",
        help="the Python to run Python scripts with, for this run; MANUSCRIPT_GUARD_PYTHON "
        "names it for the machine. Otherwise the project's own .venv runs them where it has one, "
        "though never a package's, and manuscript-guard's own Python where it has none",
    )
    verify.add_argument(
        "--timeout",
        type=_cli()._seconds,
        metavar="SECONDS",
        help="how long one script may run before it is stopped, at most 604800 (7 days); "
        "otherwise MANUSCRIPT_GUARD_VERIFY_TIMEOUT, then `verify: {timeout: SECONDS}` in "
        "paper.yaml, then 1800",
    )
    verify.set_defaults(func=_cli().cmd_verify)

    harvest = sub.add_parser(
        "harvest",
        help="take in an output a script writes without the emitter (.csv, .tsv, .json) as "
        "results, by harvest.yaml; it runs nothing",
        description="With OUTPUT, adds an entry to harvest.yaml and harvests it; without, "
        "harvests every entry again. Each output is read as a table and written as "
        "results/<key>.json, its cells <key>.<row>.<column> and its table table.<key>, with "
        "the declared script and inputs as the emitter records them. Nothing is run, so "
        "`check` warns (harvest-declared) until `verify` re-runs the script and reads the "
        "same values, or a site's receipt covers it (docs/harvest.md).",
    )
    harvest.add_argument("output", nargs="?", help="the output file, from the project's root")
    harvest.add_argument("--script", help="the script that writes it")
    harvest.add_argument("--input", nargs="+", metavar="INPUT", help="the data it read")
    harvest.add_argument("--restricted", action="store_true",
                         help="the inputs given are restricted by the data custodian")
    harvest.add_argument("--synthetic", action="store_true",
                         help="the inputs given are synthetic, not the real data")
    harvest.add_argument("--key", help="the name its results go by: results/<key>.json")
    harvest.add_argument("--row-key", help="the column whose cells name the rows")
    harvest.add_argument("--columns", nargs="+", metavar="COLUMN",
                         help="the columns to take in, by header; all where absent")
    # As harvest.yaml's own schema holds an entry's `digits`.
    harvest.add_argument("--digits", type=_cli().Whole(0, 12),
                         help="decimal places to show each number to; the output's own text "
                         "where absent")
    harvest.add_argument("--receipt", metavar="SITE",
                         help="the site that holds the data, whose receipt covers the output")
    harvest.add_argument("--not-quoted", action="store_true",
                         help="the table is working output, not placed in the manuscript")
    harvest.add_argument("--counts", nargs="+", metavar="COLUMN",
                         help="the columns whose cells are counts, held to the custodian's "
                         "minimum; every whole number where absent")
    harvest.add_argument(
        "--path", type=Path, default=Path.cwd(), help="the project (default: the one you are in)"
    )
    harvest.set_defaults(func=_cli().cmd_harvest)

    vault = sub.add_parser(
        "vault",
        help="register the folder where the data are held, outside the project, check "
        "whether this session can read it, and draw the synthetic copy from a released profile",
        description="The vault is the folder where the data are held, which the operating "
        "system keeps from the agent: a second account, a container or a volume mounted only "
        "while you run on it (docs/vault.md). `init FOLDER FILE...` registers the files you "
        "name, or globs for them, by digest in design/vault.yaml, and where the folder is in "
        ".manuscript-guard/vault.local.yaml, which git ignores; it refuses a folder inside "
        "the project and a paper.yaml with no custodian.minimum_cell_count, and prints Claude "
        "Code's deny rules for the folder. `check` opens each registered file without reading "
        "it, and lists the folder: exit 0 not reachable from this session, 1 readable, 2 not "
        "registered here. `init` also starts analysis/00_profile.py (or .R), which profiles "
        "each file with em.profile under `vault run`. `run [SCRIPT ...]`, at a terminal, lists "
        "the analysis scripts changed since the run released last, asks, and runs them on the "
        "data in a copy of the project inside the vault, what they write waiting in its "
        "outbox; the agent is told exit codes and where a script failed, in "
        ".manuscript-guard/vault/last-run.json. `release RUN --as PERSON`, at a terminal, "
        "reads every count of the outbox to the custodian's rules and puts its results into "
        "the project, each file no check reads only where you type its path, recorded in "
        "approvals/vault-releases/. A released file is read by the agent, and through it by "
        "its provider. `synthesize [NAME ...]` draws data/synthetic/NAME from the released "
        "profile profiles/data/NAME.profile.json, the data dictionary and the seed kept beside "
        "the profile, and from nothing else: CSV or TSV, each column drawn alone, the same "
        "bytes from the same profile and seed. Nothing is sent.",
    )
    vault.add_argument("verb", choices=["init", "check", "run", "release", "synthesize"])
    vault.add_argument(
        "words", nargs="*", metavar="[FOLDER FILE ... | NAME ...]",
        help="init: the vault's folder, then the files to register in it, by name or glob; "
        "run: the scripts to run, every one directly in analysis/ where none is named; "
        "release: the run's id; "
        "synthesize: the profiles to draw a copy of (default: every one released)",
    )  # fmt: skip
    vault.add_argument(
        "--as", dest="as_", metavar="PERSON",
        help="init: who registers the files, recorded beside each; release: who releases, "
        "the data custodian where authors.yaml names one, else an author",
    )  # fmt: skip
    vault.add_argument(
        "--refresh", action="store_true",
        help="init: digest the registered files again, after a new extract, and say which "
        "changed",
    )  # fmt: skip
    vault.add_argument(
        "--agent-settings", action="store_true",
        help="init: also write the deny rules into .claude/settings.local.json, once you say "
        "yes at a terminal; alone, write them for the vault registered",
    )  # fmt: skip
    vault.add_argument(
        "--path", type=Path, default=Path.cwd(), help="the project (default: the one you are in)"
    )
    vault.set_defaults(func=_cli().cmd_vault)


def add_palettes(sub: argparse._SubParsersAction) -> None:
    """Add `palettes`."""
    palettes_ = sub.add_parser(
        "palettes",
        help="list the palettes shipped, with what the colour check says of each, or show one",
    )
    palettes_.add_argument("--kind", choices=("qualitative", "sequential", "diverging",
                                              "multi-sequential", "cyclic"))  # fmt: skip
    palettes_.add_argument(
        "--colours", type=_cli().Whole(1), help="how many colours the figure needs"
    )
    palettes_.add_argument("--safe", action="store_true",
                           help="only those every reader can read for that use")  # fmt: skip
    palettes_.add_argument("--collection", help="e.g. MetBrewer, Crameri, ColorBrewer")
    palettes_.add_argument("--show", metavar="NAME", help="one palette's colours and licence")
    palettes_.add_argument("--json", action="store_true")
    palettes_.set_defaults(func=_cli().cmd_palettes)


def add_models(sub: argparse._SubParsersAction) -> None:
    """Add `models`."""
    models = sub.add_parser(
        "models", help="print each fitted model as its card, with what G15 says of it"
    )
    models.add_argument("path", nargs="?", type=Path, default=Path("."))
    models.set_defaults(func=_cli().cmd_models)


def add_values(sub: argparse._SubParsersAction) -> None:
    """Add `values`."""
    values = sub.add_parser(
        "values", help="write a LaTeX manuscript's values file, mgvalues.sty, from the results"
    )
    values.add_argument("path", nargs="?", type=Path, default=Path.cwd())
    values.set_defaults(func=_cli().cmd_values)


def add_trace(sub: argparse._SubParsersAction) -> None:
    """Add `trace`."""
    trace = sub.add_parser(
        "trace",
        help="list every number the manuscript prints with its document and its place, row, "
        "line, page or cell, and check that the place prints it",
    )
    trace.add_argument("path", nargs="?", type=Path, default=Path.cwd())
    trace.add_argument("--json", action="store_true", help="the rows as JSON")
    trace.add_argument("--places-only", action="store_true",
                       help="of a place that does not hold its number, say where it is and not "
                       "what it holds, which can be a row of the data")  # fmt: skip
    trace.add_argument("--csv", type=Path, metavar="FILE",
                       help="write the rows as the master file, a CSV")  # fmt: skip
    trace.add_argument("--xlsx", type=Path, metavar="FILE",
                       help="write the rows as an Excel workbook")  # fmt: skip
    trace.set_defaults(func=_cli().cmd_trace)


def add_related(sub: argparse._SubParsersAction) -> None:
    """Add `related`."""
    related = sub.add_parser(
        "related",
        help="compare the paper with the earlier outputs of the same data in "
        "literature/related.yaml, or copy an earlier project in",
    )
    related.add_argument("path", nargs="?", type=Path, default=Path.cwd())
    related.add_argument(
        "--take",
        nargs="*",
        metavar="ID",
        help="copy the results and plan of each named output's project, at its revision, into "
        "literature/related/<id>/ (all that name a project, where none is given)",
    )
    related.add_argument("--json", action="store_true", help="the comparison as JSON")
    related.set_defaults(func=_cli().cmd_related)


def add_dictionary(sub: argparse._SubParsersAction) -> None:
    """Add `dictionary`."""
    dictionary = sub.add_parser(
        "dictionary",
        help="write the data dictionary out: REDCap's data dictionary, a plain CSV or the "
        "form's outline",
    )
    dictionary.add_argument("path", nargs="?", type=Path, default=Path.cwd())
    dictionary.add_argument("--redcap", type=Path, help="REDCap's data dictionary, as CSV")
    dictionary.add_argument("--csv", type=Path, help="one row per variable, as CSV")
    dictionary.add_argument("--outline", type=Path, help="the form's outline, as Markdown")
    dictionary.set_defaults(func=_cli().cmd_dictionary)
