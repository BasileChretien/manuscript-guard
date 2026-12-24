"""G4: what the Data availability statement says, where the journal's profile declares it.

G4 found the statement's heading and read nothing under it. A journal's policy says more:
Springer Nature asks that data which cannot be shared openly say why and how they can be had,
and PLOS that data be in a repository by the time of publication, named with a persistent
identifier. Those rules differ from one journal to the next, and a universal one would fail
this toolkit's own example, whose statement names no identifier. So each rule is the
profile's, read from the journal's own page and dated, and nothing is checked where the
profile declares none:

- a phrasing the journal does not accept, unless the statement also gives what makes it
  acceptable, a reason or a route (`data-statement-forbidden`);
- no persistent identifier, where the journal requires one and the statement is none of the
  journal's own forms for having no data (`data-identifier-missing`).

And two warnings wherever the profile declares a policy: a link to storage that is neither
persistent nor archived, a shared drive or a bare repository on a code host
(`data-link-temporary`), and a DOI in the statement that the reference list does not cite
(`data-doi-uncited`), since data the conclusions rest on are cited like any other source.
"""

from __future__ import annotations

import re
from pathlib import Path

from manuscript_guard.contracts.project import Project
from manuscript_guard.findings import WARN, Finding, Report, cut
from manuscript_guard.said import anded, in_turn, ored, say
from manuscript_guard.text.sections import scannable, split_sections

GATE = "G4"
BIB_FILE = "references.bib"

#: What stands before a Data availability statement's title in its heading or its label:
#: marks and digits ("7.", "6.1", "**"), and a number in letters, a Roman numeral with its
#: stop or without ("IV. ", "IV "), as G4's reading of the declarations takes one off "IV.
#: Funding" (`disclosures._NUMBER`), or a capital letter with its stop ("A. "), as IEEE's
#: template letters a subsection. Without it, "IV. Data availability" was no statement,
#: though "6. Data availability" was. In capitals, as `_NUMBER` takes one, and only
#: before the title: "A data sharing agreement" opens with a word, and "I" or "V" before a
#: word that names no statement reads nothing. A pattern to put first in another, of no
#: flags, to be read ignoring case.
NUMBERED = r"^[\W\d]*(?:(?-i:[IVX]+\.?|[A-Z]\.)\s+)?"

#: The statement's heading where the profile names none, numbered or not: "7. Data
#: availability", "IV. Data availability", "Data and code availability".
HEADING = (
    rf"(?i){NUMBERED}(?:data (?:and code |and materials )?availability|availability of data"
    r"|data sharing)\b"
)

#: What names a dataset so that it can be found again: a DOI, an accession number of the
#: archives clinical and biomedical data go to, a handle or an ARK, and a page archived by a
#: web archive. A profile adds the journal's own with `identifier_patterns`.
IDENTIFIERS = (
    r"\b10\.\d{4,9}/\S",  # a DOI, bare or in a doi.org link
    r"\bGS[EM]\d{3,}\b",  # GEO series and samples
    r"\b[SED]R[APRSXZ]\d{6,}\b",  # SRA, ENA and DDBJ studies, runs and samples
    r"\bPRJ[EDN][A-Z]\d+\b",  # BioProject
    r"\bEGA[SD]\d{11}\b",  # European Genome-phenome Archive
    r"\bE-[A-Z]{4}-\d+\b",  # ArrayExpress and BioStudies
    r"\bphs\d{6}(?:\.v\d+)?\b",  # dbGaP
    r"\bhdl\.handle\.net/\S+",
    r"\bark:/\d+/\S+",
    r"\bzenodo\.org/records?/\d+",
    r"\bosf\.io/[a-z0-9]{5}\b",
    r"\bweb\.archive\.org/web/\d+",
    r"\bperma\.cc/\S+",
)

#: Storage that is neither persistent nor archived: a shared drive, and a repository on a
#: code host linked bare, which its owner can rewrite or delete. A release, a tag or a commit
#: of one is a fixed version, and is not here.
TEMPORARY = re.compile(
    r"https?://(?:www\.)?(?:drive\.google\.com|docs\.google\.com|dropbox\.com"
    r"|dl\.dropboxusercontent\.com|1drv\.ms|onedrive\.live\.com|(?:[\w-]+\.)?box\.com"
    r"|wetransfer\.com|we\.tl)\S*"
    r"|https?://(?:www\.)?(?:github|gitlab)\.com/[\w.-]+/[\w.-]+/?(?![\w/-])",
    re.IGNORECASE,
)

#: A DOI as a statement writes it: a parenthesis inside it is the DOI's own, "10.1016/
#: S0140-6736(20)30183-5", and the marks of emphasis or quotation round it are not.
_DOI = re.compile(r"\b10\.\d{4,9}/(?:[^\s,;()<>\[\]\"\u201d*]|\([^\s()]*\))+")


def statement_text(text: str, heading: str | None = None) -> str | None:
    """The text under the Data availability heading, comments and listings blanked, or None
    where the manuscript has no such heading. Of several headings that match, the outermost:
    "### Data sharing between sites" in the Methods is not the statement (round 1 of #269)."""
    wanted = re.compile(heading or HEADING, re.IGNORECASE)
    found = [s for s in split_sections(scannable(text)) if s.title and wanted.search(s.title)]
    if not found:
        return None
    return min(found, key=lambda section: section.level).enclosed


def judge_statement(statement: str, policy: dict, cited: set[str] | None,
                    path: Path) -> Report:  # fmt: skip
    """What the journal's data policy says of one statement. `cited` None is no reference
    list read, and whether a dataset is cited is then not said (`audit --journal`)."""
    report = Report()
    for rule in policy.get("forbidden") or []:
        found = re.search(rule["pattern"], statement, re.IGNORECASE)
        unless = rule.get("unless")
        if found is None or (unless and re.search(unless, statement, re.IGNORECASE)):
            continue
        report = report.with_findings(
            Finding(
                gate=GATE,
                code="data-statement-forbidden",
                message=say(
                    "the data availability statement says {found}, which "
                    "the journal does not accept as it stands",
                    found=repr(found.group(0)),
                ),
                path=path,
                context=cut(" ".join(statement.split()), 160),
                hint=rule.get("why") or say(
                    "the profile forbids {pattern}", pattern=repr(rule["pattern"])
                ),
            )
        )
    if policy.get("identifier_required") and not _identified(statement, policy):
        report = report.with_findings(
            Finding(
                gate=GATE,
                code="data-identifier-missing",
                message="the data availability statement names no persistent identifier, "
                "and the journal requires one",
                path=path,
                context=cut(" ".join(statement.split()), 160),
                hint="name the repository and the dataset's DOI or accession number, or use "
                "one of the journal's own forms for an article with no data",
            )
        )
    for link in TEMPORARY.finditer(statement):
        report = report.with_findings(
            Finding(
                gate=GATE,
                code="data-link-temporary",
                severity=WARN,
                message=say(
                    "{link} is storage that is neither persistent nor archived",
                    link=repr(link.group(0)),
                ),
                path=path,
                hint="deposit the data in a repository that gives a DOI or an accession "
                "number, or link a release or an archived copy",
            )
        )
    for doi in sorted({_plain_doi(found.group(0)) for found in _DOI.finditer(statement)}):
        if cited is not None and doi not in cited:
            report = report.with_findings(
                Finding(
                    gate=GATE,
                    code="data-doi-uncited",
                    severity=WARN,
                    message=say(
                        "the dataset {doi} is named in the statement and not cited", doi=doi
                    ),
                    path=path,
                    hint="cite the dataset in the reference list as well, with its creator, "
                    "title, repository, year and DOI",
                )
            )
    return report


def _identified(statement: str, policy: dict) -> bool:
    patterns = list(IDENTIFIERS) + list(policy.get("identifier_patterns") or [])
    patterns += list(policy.get("no_data") or [])
    return any(re.search(pattern, statement, re.IGNORECASE) for pattern in patterns)


def _plain_doi(written: str) -> str:
    return written.rstrip(".:").lower()


def cited_dois(project: Project) -> set[str]:
    """The DOIs of every entry of the committed reference list, as the statement's are read."""
    from manuscript_guard.gates.identifiers import normal_doi
    from manuscript_guard.literature.bibfile import read_entries

    path = project.path("literature") / BIB_FILE
    if not path.is_file():
        return set()
    return {
        _plain_doi(normal_doi(fields["doi"]))
        for fields in read_entries(path).values()
        if fields.get("doi")
    }


def cited_in(statement: str, project: Project) -> str:
    """The DOIs of the datasets the statement cites by key, as the reference list prints them:
    a dataset cited as `[@doe2024]`, which is how a data citation is meant to be made, is named
    by its DOI (round 1 of #269). Only an entry of type `dataset` is one: a cohort profile or a
    methods paper cited in the statement names no data (round 2). BibTeX has no `@dataset`,
    so `@misc` with a `type = {dataset}` field is one too (round 1 of #345)."""
    from manuscript_guard.gates.identifiers import normal_doi
    from manuscript_guard.literature.bibfile import TYPE_FIELD, read_entries
    from manuscript_guard.zotero import find_citations

    path = project.path("literature") / BIB_FILE
    keys = {use.citekey for use in find_citations(statement, path)}
    if not keys or not path.is_file():
        return ""
    entries = read_entries(path)
    return " ".join(
        normal_doi(fields["doi"])
        for fields in (entries.get(key, {}) for key in sorted(keys))
        if fields.get("doi")
        and "dataset" in (fields.get("type", "").lower(), fields.get(TYPE_FIELD, "").lower())
    )


#: A DOI as a statement may name the deposit by: as `_DOI` reads one, and after an
#: underscore too, which `\b` does not let it begin after, "_10.5281/zenodo.1_" in emphasis;
#: without a backtick or a quotation mark round it (round 1 of #388).
_NAMED_DOI = re.compile(
    r"(?<![0-9A-Za-z.])10\.\d{4,9}/"
    r"(?:[^\s,;()<>\[\]\"\N{RIGHT DOUBLE QUOTATION MARK}\N{RIGHT SINGLE QUOTATION MARK}*`]"
    r"|\([^\s()]*\))+"
)

#: Where a deposit of code may be named besides the data availability statement: "Code
#: availability", "Software availability", "Code and data availability", "Data and software
#: availability" (round 1 of #388), numbered as the Data availability statement's heading
#: is, in digits or in letters ("6.", "IV.", "IV", "A.", `NUMBERED`).
CODE_HEADING = (
    rf"(?i){NUMBERED}(?:(?:code|software)(?: and (?:data|materials))? availability"
    r"|data and software availability|availability of (?:code|software))\b"
)


def names_doi(text: str, doi: str) -> bool:
    """Whether a statement names this DOI: as one of the DOIs it writes, bare or in a link,
    in any case, in emphasis, a code span or quotation marks, and not as the start of a longer
    one ("10.5281/zenodo.12345678" does not name 10.5281/zenodo.1234567)."""
    from manuscript_guard.gates.identifiers import normal_doi

    wanted = _plain_doi(normal_doi(doi))
    # An underscore Markdown escapes is an underscore (round 2 of #388).
    unescaped = text.replace("\\_", "_")
    return any(_plain_doi(found.group(0).rstrip("._:'`")) == wanted
               for found in _NAMED_DOI.finditer(unescaped))  # fmt: skip


def outside_gaps(text: str) -> str:
    """The text with each gap marker G6 reads blanked, character for character: a DOI in
    "[insert 10.5281/zenodo.1234567 once published]" is a note to the authors, and names
    nothing to a reader (athlete-leakage-study, A2)."""
    from manuscript_guard.gates.writing import artefacts_in, load_rules

    spans = [match.span() for rule, match in artefacts_in(load_rules(), text, manuscript=True)
             if rule["id"].startswith("placeholder")]  # fmt: skip
    for start, end in sorted(spans, reverse=True):
        text = text[:start] + re.sub(r"[^\n]", " ", text[start:end]) + text[end:]
    return text


def _cited_dois(statement: str, project: Project) -> str:
    """The DOIs of every work the statement cites by key, whatever its type: a package cited
    as `[@doe2026code]` is named by its DOI, whether the entry calls it software or data."""
    from manuscript_guard.literature.bibfile import read_entries
    from manuscript_guard.zotero import find_citations

    path = project.path("literature") / BIB_FILE
    if not path.is_file():
        return ""
    keys = {use.citekey for use in find_citations(statement, path)}
    entries = read_entries(path)
    return " ".join(str(entries[key]["doi"]) for key in sorted(keys)
                    if entries.get(key, {}).get("doi"))  # fmt: skip


def _profile_heading(project: Project) -> str | None:
    """The heading the journal's profile gives the statement, where it gives one."""
    from manuscript_guard.contracts._schema import ContractError, read_structured
    from manuscript_guard.gates.journal import profile_path

    slug = project.target_journal
    path = profile_path(project, slug) if slug else None
    try:
        document = read_structured(path) if path is not None and path.is_file() else None
    except ContractError:
        return None  # G4 says the profile cannot be read
    policy = document.get("data_availability") if isinstance(document, dict) else None
    return policy.get("heading") if isinstance(policy, dict) else None


def _file_of(project: Project, heading: str) -> Path:
    """The main-text file the outermost heading of this kind is in."""
    from manuscript_guard.contracts._schema import read_text
    from manuscript_guard.gates.numbers import source_files

    wanted, best = re.compile(heading, re.IGNORECASE), None
    for path in source_files(project.path("manuscript"), main_text_only=True):
        for section in split_sections(scannable(read_text(path))):
            if section.title and wanted.search(section.title) and \
                    (best is None or section.level < best[0]):  # fmt: skip
                best = (section.level, path)
    return best[1] if best else project.path("manuscript")


def _statements(project: Project, headings: list[str]) -> list[tuple[str, Path]]:
    """Each statement under one of these headings, read in the main text as G4 reads it, one
    string across its files (round 1 of #388), with the file its heading is in."""
    from manuscript_guard.gates.journal import main_text

    text = main_text(project)
    found = []
    for heading in headings:
        statement = statement_text(text, heading)
        if statement is not None:
            found.append((statement, _file_of(project, heading)))
    return found


def check_package_doi(project: Project, *, submission: bool = False) -> Report:
    """Where `paper.yaml` names the DOI of the deposited package (`package.doi`), the Data
    availability statement or the Code availability statement names it: a warning while the
    paper is written, a failure at submission."""
    from manuscript_guard.findings import FAIL

    package = project.setting("package")
    doi = package.get("doi") if isinstance(package, dict) else None
    if not doi:
        return Report()
    severity = FAIL if submission else WARN
    found = _statements(project, [_profile_heading(project) or HEADING, CODE_HEADING])
    for statement, _path in found:
        written = outside_gaps(statement)
        if names_doi(f"{written}\n{_cited_dois(written, project)}", str(doi)):
            return Report()
    if found:
        statement, path = found[0]
        return Report().with_findings(Finding(
            gate=GATE, code="package-doi-not-named", severity=severity, path=path,
            message=say(
                "neither the data nor the code availability statement names {doi}, the "
                "DOI paper.yaml gives the deposited package",
                doi=doi,
            ),
            context=cut(" ".join(statement.split()), 160),
            hint="name the deposit and its DOI in the statement, and cite it in the reference "
            "list; or put package.doi right if the deposit has another",
        ))  # fmt: skip
    return Report().with_findings(Finding(
        gate=GATE, code="package-doi-not-named", severity=severity,
        path=project.path("manuscript"),
        message=say(
            "the manuscript has no data or code availability statement, and paper.yaml "
            "gives the deposited package the DOI {doi}",
            doi=doi,
        ),
        hint="add the statement, under a heading such as `# Data availability`, and name the "
        "deposit and its DOI in it",
    ))  # fmt: skip


def check_deposit_doi(project: Project, *, submission: bool = False) -> Report:
    """`package.doi` held to what the repositories answered: a test DOI, the prefix the
    sandbox mints, fails at every stage (`package-doi-test-prefix`), since no reader can
    resolve it; and one that is not the DOI of a release the receipts record as published
    warns, and fails at submission (`deposit-doi-differs`). A draft reserved or staged and not
    published is said only where the paper still gives its DOI, as `package.doi` or as a
    cited work's (`deposit-unpublished`, `check_reserved_doi`): an author who drops it to
    deposit by hand gives the other DOI. Without a published release's receipt, what
    `package.doi` names is the author's word alone."""
    from manuscript_guard.deposit.remote.receipts import (
        RECEIPTS,
        TEST_PREFIX,
        every,
        is_test_doi,
        plausible_doi,
    )
    from manuscript_guard.findings import FAIL

    reserved = check_reserved_doi(project)
    package = project.setting("package")
    doi = package.get("doi") if isinstance(package, dict) else None
    if not isinstance(doi, str) or not doi:
        return reserved
    where = project.root / "paper.yaml"
    if is_test_doi(doi):
        return reserved.with_findings(Finding(
            gate=GATE, code="package-doi-test-prefix", path=where,
            message=say(
                "package.doi is {doi}, a test DOI ({test_prefix}), which Zenodo's sandbox "
                "mints and no reader can resolve",
                doi=doi,
                test_prefix=TEST_PREFIX,
            ),
            hint="give package.doi the DOI the deposit has at Zenodo itself, or take it out "
            "until it has one",
        ))  # fmt: skip
    recorded = sorted({str(receipt["doi"]) for receipt in every(project)
                       if receipt.get("bundle") == "release" and receipt.get("published_on")
                       and plausible_doi(receipt.get("doi"))
                       and not is_test_doi(receipt.get("doi"))})  # fmt: skip
    if not recorded or doi.lower() in {found.lower() for found in recorded}:
        return reserved
    return reserved.with_findings(Finding(
        gate=GATE, code="deposit-doi-differs", severity=FAIL if submission else WARN,
        path=where,
        message=say(
            "package.doi is {doi}, and the release was published with the DOI "
            "{recorded}, as {receipts}/ records the repository's answer",
            doi=doi,
            recorded=anded(recorded),
            receipts=RECEIPTS,
        ),
        hint="put package.doi right, as the receipt has it; the statement and the package "
        "name the DOI paper.yaml gives",
    ))  # fmt: skip


def check_reserved_doi(project: Project) -> Report:
    """A DOI the paper gives, as `package.doi` or as the DOI of an entry of its reference
    list, that this project reserved at a repository and whose receipt records no
    publication (`deposit-unpublished`). Zenodo registers a reserved DOI only when the
    deposit is published: until then no registry knows it and no reader can resolve it. So
    it is no error while the paper is written, and `policy` holds it to submission.

    One finding for each such DOI, said once whether the paper gives it in one place or both.
    G7 leaves such a DOI to this finding, rather than call it unregistered. A deposit
    published on the repository's own page leaves the receipt as it was; a lookup that found
    the DOI registered says it was published, as no receipt can. `lookup` asks about the works
    the paper cites, so a DOI given only as `package.doi` is found registered once the paper
    cites it, and the hint says so (round 1 of #1055; Basile, 2026-12-12). Every entry of the
    reference list is read, cited or not, as `cited_dois` reads them; the hint says to cite in
    the text an entry no sentence cites, which `lookup` does not ask about either (round 2).
    The manuscript's citations are read only where such a DOI is in the reference list."""
    from manuscript_guard.deposit.remote.receipts import RECEIPTS, unpublished
    from manuscript_guard.gates.identifiers import normal_doi
    from manuscript_guard.literature.bibfile import read_entries

    waiting = unpublished(project)
    if not waiting:
        return Report()
    package = project.setting("package")
    given: dict[str, list[str]] = {}
    keys: dict[str, list[str]] = {}
    doi = package.get("doi") if isinstance(package, dict) else None
    if isinstance(doi, str) and doi.strip():
        given.setdefault(_plain_doi(normal_doi(doi)), []).append(
            say("package.doi in paper.yaml"))  # fmt: skip
    bib = project.path("literature") / BIB_FILE
    for key, fields in sorted((read_entries(bib) if bib.is_file() else {}).items()):
        if fields.get("doi"):
            keys.setdefault(_plain_doi(normal_doi(fields["doi"])), []).append(key)
    for cited, by in keys.items():
        given.setdefault(cited, []).append(
            say("the DOI of {named} in literature/{file}", named=[f"@{key}" for key in by],
                file=BIB_FILE))  # fmt: skip
    found = []
    in_text: set[str] | None = None  # read once, the first time an entry gives a reserved DOI
    for reserved, receipt in sorted(waiting.items()):
        where = given.get(_plain_doi(reserved))
        entries = keys.get(_plain_doi(reserved), [])
        if not where or _registered(project, entries, reserved):
            continue
        if entries and in_text is None:
            from manuscript_guard.gates.gathered import cited_keys  # the keys `lookup` asks about

            in_text = set(cited_keys(project))
        said = say(
            "the publication was sent on {sent} and Zenodo's answer was not the one expected"
            if receipt.get("publish_sent_on")
            else "the receipt records no publication",
            sent=receipt.get("publish_sent_on"),
        )
        on = receipt.get("reserved_on") or receipt.get("created_on")
        found.append(Finding(
            gate=GATE, code="deposit-unpublished",
            path=project.root / RECEIPTS / f"{receipt['target']}-{receipt['bundle']}.yaml",
            message=say(
                "{doi}, given as {where}, is the DOI this project reserved for its {bundle} at "
                "{target} on {on}, and {said}: a reserved DOI is registered only when the "
                "deposit is published, so no reader can resolve it yet"
                if on
                else "{doi}, given as {where}, is the DOI this project reserved for its {bundle} "
                "at {target}, and {said}: a reserved DOI is registered only when the deposit is "
                "published, so no reader can resolve it yet",
                doi=receipt["doi"],
                where=_given_as(where),
                bundle=receipt["bundle"],
                target=receipt["target"],
                on=str(on)[:10],
                said=said,
            ),
            hint=_unpublished_hint(receipt, entries, cited=bool(set(entries) & (in_text or set()))),
        ))  # fmt: skip
    return Report(tuple(found))


def _given_as(places: list[str]) -> str:
    """The places with "and as" between them, joined in halves as `said.anded` joins its own."""
    if len(places) < 2:
        return places[0]
    half = len(places) // 2
    return say("{first} and as {rest}", first=_given_as(places[:half]),
               rest=_given_as(places[half:]))  # fmt: skip


def _unpublished_hint(receipt: dict, entries: list[str], *, cited: bool) -> str:
    """What puts `deposit-unpublished` right: publishing the deposit, from a terminal or, where
    a publication was sent and its answer not taken (`publish_sent_on`, which `--publish` does
    not send again), on the repository's page; then the lookup that finds the DOI registered,
    through an entry of the reference list, giving the DOI, that the text cites (`cited`);
    `entries` are those that give it, cited or not (rounds 1 and 2 of #1055)."""
    if receipt.get("publish_sent_on"):
        publish = say(
            "open the deposit on the repository's own page and publish it there if it is not"
        )
    else:
        publish = say(
            "publish the deposit (`manuscript-guard deposit --target {target} "
            "--bundle {bundle} --publish`, at a terminal, after `--stage` "
            "where nothing is staged yet)",
            target=receipt["target"],
            bundle=receipt["bundle"],
        )
    looked = say(
        "run `manuscript-guard lookup --again`, which finds it registered: `lookup` "
        "asks about the works the text cites"
    )
    if cited:
        found = say(
            "then run `manuscript-guard lookup --again`, which finds it registered, "
            "published here or on the repository's own page"
        )
    elif entries:
        named = ored([f"@{key}" for key in entries])
        found = say(
            "then cite {named} in the text by its key, as the statement should, and "
            "{looked}, and no sentence cites {named} yet",
            named=named,
            looked=looked,
        )
    else:
        found = say(
            "then add it to the reference list with its DOI, cite it in the text by its "
            "key, as the statement should, and {looked}, and package.doi alone is "
            "none",
            looked=looked,
        )
    elsewhere = say("or, where the paper is deposited elsewhere, give that deposit's DOI")
    return in_turn([publish, found, elsewhere])


#: The registries whose finding a DOI says it is registered (`lookup`'s names).
_REGISTRIES = ("crossref", "datacite", "doi_org")


def _registered(project: Project, keys: list[str], doi: str) -> bool:
    """Whether the lookup of a cited entry that gives this DOI found it registered, in a
    record as `lookup` wrote it: unedited, and of the DOI."""
    from manuscript_guard.literature.lookups import answers_digest, read_record

    for key in keys:
        record = read_record(project, key)
        if (
            record is None
            or answers_digest(record) != record.get("answers_sha256")
            or str(record.get("identifiers", {}).get("doi", "")).lower() != doi
        ):
            continue
        sources = record.get("sources") or {}
        if any((sources.get(name) or {}).get("status") == "found" for name in _REGISTRIES):
            return True
    return False


def check_data_statement(document: dict, text: str, path: Path, project: Project, *,
                         cited: set[str] | None = None,
                         from_project: bool = True) -> Report:  # fmt: skip
    """The statement held to the profile's data policy, where the profile declares one: the
    datasets it cites read from the project's references.bib, where one is cited by key. For
    a paper in no project (`audit --journal`, `from_project` False), `cited` is the DOIs its
    own reference list prints, or None where no list was read, and then whether a dataset is
    cited is not said: a LaTeX paper's .bib is not read."""
    policy = document.get("data_availability")
    if not isinstance(policy, dict):
        return Report()
    statement = statement_text(text, policy.get("heading"))
    if statement is None:
        return Report()  # the required statement's own check says it is missing
    if not from_project:
        return judge_statement(statement, policy, cited, path)
    printed = f"{statement}\n{cited_in(statement, project)}"
    return judge_statement(printed, policy, cited_dois(project), path)
