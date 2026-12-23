"""The files a package writes for its reader: README.md, CITATION.cff, BOUND.md, INPUTS.md,
and the project file `verify` reads.

Each is made from the project's records, and none holds a date, a clock or the commit: two
packages of an unchanged project are the same bytes, and a sign-off of one by the data
custodian holds for the other. The commit and the version of the tool that packaged it are
in MANIFEST.yaml, which nobody signs.
"""

from __future__ import annotations

from pathlib import Path

import yaml

from manuscript_guard import r_package
from manuscript_guard.contracts.project import Project
from manuscript_guard.contracts.results import Fragment, Results
from manuscript_guard.said import say
from manuscript_guard.titles import printed_setting

from .helpers import WHY
from .plan import Entry, Input, generated, settings

#: How each script is run from the package's root, by its suffix, as `verify` runs it.
RUN = {
    ".py": "python {}",
    ".r": "Rscript --vanilla {}",
    ".rmd": 'Rscript --vanilla -e "rmarkdown::render(\'{}\')"',
    ".qmd": "quarto render {}",
}

#: What `paper.yaml` keeps in the package: what `verify` and a reader need, and none of the
#: journal, the review panel or the models.
PAPER_KEYS = ("schema", "title", "short_title", "english_variant", "demonstration", "paths",
              "custodian", "verify")  # fmt: skip

#: Rows of the table of contents, by the first part of a path, in the order they are shown.
FOLDERS = (
    ("analysis/", "the scripts the analysis is made of"),
    ("results/", "the results, one file for each script that wrote any, each with the "
     "SHA-256 of its bytes in the `.sha256` file beside it"),
    ("figures/", "the scripts that draw the figures from the results, the figures drawn, "
     "and what each drew (`*.render.json`)"),
    ("design/", "the analysis plan, and the copy of it kept when the first results were "
     "written"),
    ("literature/", "the values taken from the literature, each with its quotation "
     "(`ledger.yaml`), and the reference list"),
    ("manuscript/", "the manuscript's source"),
)


def _cell(text: object) -> str:
    return " ".join(str(text).split()).replace("|", "\\|")


def _documents(results: Results) -> dict[Path, dict]:
    from .counts import read_fragment

    return {f.path: read_fragment(f.path) for f in results.fragments}


def licences(project: Project) -> list[str]:
    said = settings(project).get("licence")
    return [str(said)] if isinstance(said, str) else [str(one) for one in said or []]


def citation(project: Project) -> str:
    """CITATION.cff: the authors as `authors.yaml` lists them, with their ORCID iDs and
    affiliations and without their addresses."""
    authors = project.authors or {}
    places = {a.get("id"): a.get("text") for a in authors.get("affiliations") or []}
    people = []
    for author in authors.get("authors") or []:
        person = {"family-names": str(author.get("family", "")),
                  "given-names": str(author.get("given", ""))}  # fmt: skip
        if author.get("orcid"):
            person["orcid"] = f"https://orcid.org/{author['orcid']}"
        named = [str(places[a]) for a in author.get("affiliations") or [] if places.get(a)]
        if named:
            person["affiliation"] = "; ".join(named)
        people.append(person)
    record: dict = {
        "cff-version": "1.2.0",
        "message": "If you use this package, cite it as below, and cite the paper it supports.",
        "type": "software",
        "title": f"Code and results for \"{printed_setting(project, 'title')}\"",
        "authors": people or [{"name": "The authors of the paper"}],
    }
    found = licences(project)
    if found:
        record["license"] = found[0] if len(found) == 1 else found
    doi = settings(project).get("doi")
    if doi:
        record["doi"] = str(doi)
    return yaml.safe_dump(record, sort_keys=False, allow_unicode=True, width=1000)


def project_file(project: Project) -> str:
    kept = {key: project.paper[key] for key in PAPER_KEYS if key in project.paper}
    return (
        "# The project file of this package, for `manuscript-guard verify`: the paper's own,\n"
        "# with what verify and a reader need and nothing else.\n"
        + yaml.safe_dump(kept, sort_keys=False, allow_unicode=True)
    )


def bound(project: Project, results: Results) -> str:
    """BOUND.md: each results value, table and figure the manuscript binds, what it prints,
    and where, in a Markdown manuscript or a LaTeX one (`bound.py`)."""
    from .bound import bound_rows

    rows: dict[str, list[str]] = {"results": [], "table": [], "figure": []}
    for found in bound_rows(project):
        where = f"{found.file}, {_cell(found.section)}"
        rows[found.namespace].append(_bound_row(project, results, found, where))
    printed = len({row.split(" | ")[0] for row in rows["results"]})
    out = ["# The results the paper prints", "",
           "Each value, table and figure of the results that the manuscript binds, with what "
           "it prints and where. The manuscript is not in this package unless it was asked "
           "for; the place is given all the same.", ""]  # fmt: skip
    for namespace, heading, columns in (
        ("results", "Values", "| Key | Prints | Results file | Where |"),
        ("table", "Tables", "| Key | Caption | Results file | Where |"),
        ("figure", "Figures", "| Key | | | Where |"),
    ):
        if rows[namespace]:
            out += [f"## {heading}", "", columns, "|---|---|---|---|", *rows[namespace], ""]
    out.append(f"Of the {len(results.values)} values the results hold, the manuscript binds "
               f"{printed}.")  # fmt: skip
    return "\n".join(out) + "\n"


def _bound_row(project: Project, results: Results, placeholder, where: str) -> str:
    key = placeholder.key
    if placeholder.namespace == "results":
        value = results.values.get(key)
        if value is None:
            return f"| `{key}` | not in the results | | {where} |"
        source = value.source.relative_to(project.root).as_posix() if value.source else ""
        return f"| `{key}` | {_cell(value.display)} | {source} | {where} |"
    if placeholder.namespace == "table":
        table = results.tables.get(key)
        if table is None:
            return f"| `table.{key}` | not in the results | | {where} |"
        source = table.source.relative_to(project.root).as_posix()
        return f"| `table.{key}` | {_cell(table.caption or '')} | {source} | {where} |"
    return f"| `figure.{key}` | | | {where} |"


def inputs_text(project: Project, inputs: list[Input]) -> str:
    """INPUTS.md: every input the analysis declared, its size and digest, and whether it is
    here; and how to obtain the ones that are not."""
    out = ["# The inputs the analysis read", "",
           "Every file the analysis declared it read, with the SHA-256 of its bytes when the "
           "results were written. A copy obtained elsewhere is the one the results were "
           "computed from when `sha256sum` gives the same digest.", "",
           "| Input | Bytes | SHA-256 | Read by | In this package |",
           "|---|---|---|---|---|"]
    for found in inputs:
        here = f"yes: {found.why}" if found.included else f"no: {found.why}"
        size = "" if found.size is None else str(found.size)
        readers = ", ".join(f"`{script}`" for script in found.read_by)
        out.append(f"| `{found.path}` | {size} | {found.sha256} | {readers} | {here} |")
    if any(not found.included for found in inputs):
        out += ["", "## How to obtain the inputs that are not here", "",
                str(settings(project).get("request") or "Not said.")]  # fmt: skip
    return "\n".join(out) + "\n"


def _session_line(fragment: Fragment, document: dict) -> str:
    session = fragment.session or {}
    said = f"{session.get('language', 'an unknown language')} {session.get('version', '')}"
    tool = (document.get("provenance") or {}).get("tool") or {}
    parts = [said.strip()]
    if session.get("platform"):
        parts.append(f"on {session['platform']}")
    if tool.get("version"):
        # R's emitter has a number of its own, the release it last changed in (#807).
        emitter = f"the R package {r_package.NAME}" if tool.get("name") == r_package.NAME \
            else "manuscript-guard"  # fmt: skip
        parts.append(f"with {emitter} {tool['version']}")
    line = f"- `{fragment.generated_by}`: " + ", ".join(parts)
    packages = session.get("packages")
    if isinstance(packages, dict) and packages:
        line += "; R packages " + ", ".join(f"{n} {v}" for n, v in sorted(packages.items()))
    # Read from the fragment itself: a version two scripts record is kept once in the results,
    # by the first fragment, and each script still declared it.
    software = sorted(
        (key.removeprefix("software."), str(spec.get("display", spec.get("value"))))
        for key, spec in (document.get("values") or {}).items()
        if isinstance(spec, dict) and spec.get("role") == "software"
        and key.startswith("software.")
    )  # fmt: skip
    if software:
        line += "; the software it declared: " + ", ".join(f"{name} {version}"
                                                         for name, version in software)  # fmt: skip
    return line + "."


def _licence_name(entries: list[Entry]) -> str:
    """The name of the licence file the package holds, as the project calls it."""
    return next((entry.path for entry in entries if entry.why == "the licence"), "LICENSE")


#: Rows of the table of contents for the files an option adds, by their names.
DESCRIBED = {
    ".zenodo.json": "the metadata a Zenodo record of this package is made from",
    "MODELS.md": "each model the analysis fitted, as `manuscript-guard models` prints it",
    "ro-crate-metadata.json": "this package described as an RO-Crate: its files, the runs "
    "that wrote the results and the drawings of the figures, and the authors",
    "RELATIONS.md": "what ro-crate-metadata.json does not state, and why",
    "ro-crate-preview.html": "the companion page: this package as a reader sees it, made "
    "from its records, to open in a browser",
    "index.html": "the companion page again, as the front page of a site",
}


def _contents(entries: list[Entry], added: tuple[str, ...] = ()) -> list[str]:
    out = ["| Folder or file | What it holds |", "|---|---|"]
    for prefix, said in FOLDERS:
        if any(entry.path.startswith(prefix) for entry in entries):
            out.append(f"| `{prefix}` | {said} |")
    data = sorted({entry.path.split("/")[0] + "/" for entry in entries
                   if entry.why.startswith("an input") and "/" in entry.path})  # fmt: skip
    for prefix in data:
        if prefix not in dict(FOLDERS):
            out.append(f"| `{prefix}` | inputs the analysis read that may be shared |")
    code = sorted({entry.path.split("/")[0] + ("/" if "/" in entry.path else "")
                   for entry in entries if entry.why.startswith(WHY)})  # fmt: skip
    for name in code:
        if name not in dict(FOLDERS) and name not in data:
            out.append(f"| `{name}` | code the scripts load |")
    out += [
        "| `BOUND.md` | the results the paper prints, and where |",
        "| `INPUTS.md` | every input the analysis read, whether it is here, and how to obtain "
        "the rest |",
        "| `paper.yaml` | the project file `manuscript-guard verify` reads |",
        "| `MANIFEST.yaml`, `SHA256SUMS` | every file and its SHA-256 |",
        f"| `{_licence_name(entries)}`, `CITATION.cff` | the terms of reuse, and how to "
        "cite this package |",
    ]
    out += [f"| `{name}` | {DESCRIBED[name]} |" for name in added]
    return out


def readme(project: Project, results: Results, inputs: list[Input], entries: list[Entry],
           with_manuscript: bool, in_git: bool, added: tuple[str, ...] = ()) -> str:  # fmt: skip
    from .readme import readme_text

    documents = _documents(results)
    sessions = [_session_line(f, documents[f.path])
                for f in sorted(results.fragments, key=lambda f: f.generated_by)]  # fmt: skip
    tools = [(d.get("provenance") or {}).get("tool") or {} for d in documents.values()]
    by_r = {str(tool["version"]) for tool in tools
            if tool.get("version") and tool.get("name") == r_package.NAME}  # fmt: skip
    versions = {str(tool["version"]) for tool in tools
                if tool.get("version") and tool.get("name") != r_package.NAME}  # fmt: skip
    return readme_text(project, results, inputs, entries, with_manuscript,
                       contents=_contents(entries, added), sessions=sessions,
                       versions=sorted(versions), r_versions=sorted(by_r), in_git=in_git)


def added_files(results: Results, kind: str) -> tuple[str, ...]:
    """The files an option adds to the package, in the order the README lists them."""
    names: list[str] = []
    if kind in ("citation", "ro-crate", "companion"):
        names.append(".zenodo.json")
    if kind in ("ro-crate", "companion"):
        names += (["MODELS.md"] if results.models else []) + ["ro-crate-metadata.json",
                                                               "RELATIONS.md"]  # fmt: skip
    if kind == "companion":
        names += ["ro-crate-preview.html", "index.html"]
    return tuple(names)


def generated_entries(project: Project, results: Results, inputs: list[Input],
                      entries: list[Entry], with_manuscript: bool, *,
                      in_git: bool, kind: str = "") -> list[Entry]:  # fmt: skip
    """The files the package writes of its own. `kind` is "", "citation", "ro-crate" or
    "companion" (`plan.KINDS`). The crate names every other file by its digest, but the
    companion page, the crate's preview, which names none of the crate's own; the page is
    made last, from every other file."""
    added = added_files(results, kind)
    told = readme(project, results, inputs, entries, with_manuscript, in_git, added)
    made = [
        generated("README.md", told, say("how to run it again")),
        generated("CITATION.cff", citation(project), say("how to cite it")),
        generated("BOUND.md", bound(project, results), say("the results the paper prints")),
        generated("INPUTS.md", inputs_text(project, inputs),
                  say("the inputs, and where they are")),
        generated("paper.yaml", project_file(project), say("the project file verify reads")),
    ]
    if ".zenodo.json" in added:
        from .metadata import zenodo

        made.append(generated(".zenodo.json", zenodo(project),
                              say("how a Zenodo record of it is made")))  # fmt: skip
    if "MODELS.md" in added:
        from manuscript_guard.cards import models_text

        # Only the cards of the results the package holds: one of a withheld fragment would
        # publish counts the custodian's minimum was never read against.
        packaged = {entry.path for entry in entries}
        made.append(generated("MODELS.md", models_text(project, results, packaged) or "",
                              say("the models the analysis fitted")))  # fmt: skip
    if kind in ("ro-crate", "companion"):
        from .crate import CRATE, RELATIONS, crate_files

        every = sorted([*entries, *made], key=lambda entry: entry.path)
        relations, crate = crate_files(project, results, every, inputs, with_manuscript)
        made.append(generated(RELATIONS, relations,
                              say("what ro-crate-metadata.json does not state, and why")))
        made.append(generated(CRATE, crate, say("the package described as an RO-Crate")))
    if kind == "companion":
        from .companion import companion_entries

        every = sorted([*entries, *made], key=lambda entry: entry.path)
        made += companion_entries(project, results, every, inputs)
    return made


__all__ = ["RUN", "added_files", "bound", "citation", "generated_entries", "inputs_text",
           "project_file"]  # fmt: skip
