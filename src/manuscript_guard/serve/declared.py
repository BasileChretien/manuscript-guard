"""What the parser cannot say of a command: what it may do beyond the paper's folder, and what
each path it takes is.

A front end asks the person before a command sends something off the computer, installs
something or does what only a person may, and it cannot tell which do from their arguments.
`COMMANDS` says it, one row a command, and the capabilities document carries it: each command's
`effects`, and `x-path` on each path (docs/serve.md).

**An effect listed may not happen; one not listed does not.** `lookup` sends nothing where every
reference was looked up already, and is listed as sending. The sentence in `says` is for the
person, before the command is run. What another program does by its own settings is not the
command's: Zotero, which is asked on this computer, syncs when it likes.

**What is not declared is never said to be nothing.** A row names every argument of its command,
those that change no effect in `plain`. A command with no row has `effects` null in the
document, and an argument its row does not name is in `undeclared`; a front end asks before
either (`applying`). `tests/test_declared.py` fails on both, and holds the rows to the code: to
the connections each command opens, the prompts it shows, the questions the plugin's hooks put
to the person and the tools `mcp` gives an agent.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

#: The kinds of effect. SENDS: a request leaves this computer, with something of the paper in it
#: or only the name of a file to fetch. INSTALLS: a program, a package or an agent's skill is
#: put on this computer or updated, outside the paper's folder. ACT: it records or does, in a
#: person's name, what only that person can say or do, so no assistant and no automatic run
#: starts it. TERMINAL: it needs standard input, which a job does not have, for a question typed
#: at a terminal or for the program at its other end. RUNS: it runs code that is not the
#: engine's, whose own effects the engine cannot say.
SENDS, INSTALLS, ACT, TERMINAL, RUNS = "sends", "installs", "act", "terminal", "runs"
KINDS = (SENDS, INSTALLS, ACT, TERMINAL, RUNS)
#: What a front end is told of a command, or of an argument given, that nothing declares.
UNDECLARED = "undeclared"

#: What a path is: a file to read, a folder, or a file to be written.
READ, FOLDER, WRITE = "read", "folder", "write"
ROLES = (READ, FOLDER, WRITE)


@dataclass(frozen=True)
class Given:
    """That an argument is given: a flag that is on, or any value; with `among`, one of these."""

    argument: str
    among: tuple[str, ...] = ()

    def holds(self, values: dict[str, Any]) -> bool:
        value = values.get(self.argument)
        if value is None or value is False:
            return False
        if not self.among:
            return True
        return any(one in self.among for one in (value if isinstance(value, list) else [value]))

    def as_json(self) -> dict[str, Any]:
        return {"argument": self.argument, **({"among": list(self.among)} if self.among else {})}


@dataclass(frozen=True)
class Effect:
    """Something a command may do, where every `when` holds and no `unless` does. `yes` is the
    argument that gives the person's yes, where the command asks them for one itself; without
    it, a job of that command refuses or does no more than it says. `keys` says that it is done
    under a key of the person's, which `run` can be given for that job (`serve.jobs`)."""

    kind: str
    says: str
    when: tuple[Given, ...] = ()
    unless: tuple[Given, ...] = ()
    yes: str | None = None
    keys: bool = False

    def applies(self, values: dict[str, Any]) -> bool:
        return (all(one.holds(values) for one in self.when)
                and not any(one.holds(values) for one in self.unless))  # fmt: skip

    def as_json(self) -> dict[str, Any]:
        return {"kind": self.kind, "says": self.says, "when": [one.as_json() for one in self.when],
                "unless": [one.as_json() for one in self.unless], "yes": self.yes,
                "keys": self.keys}  # fmt: skip


@dataclass(frozen=True)
class Declared:
    """A command's row: its effects, the arguments that change none of them, and its paths."""

    effects: tuple[Effect, ...] = ()
    plain: frozenset[str] = frozenset()
    paths: dict[str, tuple[str, ...]] = field(default_factory=dict)

    def names(self) -> frozenset[str]:
        """Every argument the row names."""
        in_effects = {given.argument for one in self.effects for given in (*one.when, *one.unless)}
        yes = {one.yes for one in self.effects if one.yes}
        return self.plain | self.paths.keys() | in_effects | yes


def _row(plain: str = "", *effects: Effect, **paths: str) -> Declared:
    """`plain` and each path's roles are written as words with spaces between."""
    return Declared(effects, frozenset(plain.split()),
                    {name: tuple(roles.split()) for name, roles in paths.items()})  # fmt: skip


def _given(*names: str) -> tuple[Given, ...]:
    return tuple(Given(name) for name in names)


def _is(argument: str, *among: str) -> Given:
    return Given(argument, among)


def _picture_from_the_web(*unless: str) -> Effect:
    """What pandoc fetches by itself in a live build. One made offline refuses what it would
    have fetched (`build/offline.py`)."""
    return Effect(SENDS, "Where the manuscript names an image by a web address, pandoc fetches it "
                  "from there. Nothing of the paper is sent.", unless=_given(*unless))  # fmt: skip


_DRY = _given("dry_run")
#: What goes with a lookup: `lookup.contact` in paper.yaml, or the environment's.
_CONTACT = " The contact address set for lookups, where there is one, goes to Crossref and PubMed."
_AS_A_PERSON = "Only that person can say so."


def _zotero_filter(*unless: str) -> Effect:
    return Effect(SENDS, "For live Zotero citations it downloads, once a project, Better BibTeX's "
                  "filter from GitHub, held to a recorded SHA-256, and pandoc runs it. The filter "
                  "asks retorque.re, Better BibTeX's site, whether there is a newer one, at each "
                  "build. Nothing of the paper is sent.", unless=_given(*unless))  # fmt: skip


COMMANDS: dict[str, Declared] = {
    # -- setup and guide ------------------------------------------------------------------
    "init": _row("title latex english github_actions", path=FOLDER, from_docx=READ),
    "setup": _row("verb json dry_run", path=FOLDER),
    "doctor": _row(
        "only json",
        Effect(SENDS, "Asks this computer's package manager, uv, R's repository, PyPI, "
               "conda-forge and GitHub which programs have a newer version. It names the "
               "programs, and nothing of the paper."),
        Effect(INSTALLS, "Installs and updates what its plan lists, R's packages among them, and "
               "downloads Better BibTeX's file.", _given("install"), yes="agreed"),
        path=FOLDER,
    ),  # fmt: skip
    "next": _row("json all stage leave_out keep_round", path=FOLDER),
    "set": _row(
        "value",
        Effect(ACT, "Moving the paper back a stage, taking a reporting guideline away and "
               "replacing the journal are the author's decisions: each can make a check pass "
               "with nothing fixed.", (_is("key", "stage", "reporting_guideline",
                                           "target_journal"),)),
        Effect(ACT, "Which of the data a deposit holds, under which licence, and the DOI the "
               "repository gave it are the author's to say.",
               (_is("key", "package.share", "package.licence", "package.doi"),)),
        path=FOLDER,
    ),  # fmt: skip
    "stages": _row(),
    "journal": _row(
        "template replace page begin name url value quote as_ agreed json model article_type",
        Effect(SENDS, "Sends the text of the journal's stored pages and the type of article to the "
               "model named, and nothing of the paper. `journal --propose --dry-run` says what "
               "goes to which host.", _given("propose"), _DRY, yes="yes", keys=True),
        Effect(ACT, "Records that a named person read the journal's page and says that a rule is "
               f"the one for this paper. {_AS_A_PERSON}", _given("confirm")),
        Effect(ACT, "Records that a named person looked for a rule on the journal's pages and "
               f"found none. {_AS_A_PERSON}", _given("no_rule")),
        Effect(ACT, "Takes a rule out of the journal's profile, which the paper is then not held "
               "to: it can make a check pass with nothing fixed.", _given("take_out")),
        Effect(TERMINAL, "Asks at a terminal about each rule that nobody has confirmed, one at a "
               "time.", (_is("confirm", "each"),)),
        path=FOLDER, reread=READ, store=READ, add=READ,
    ),  # fmt: skip
    "style": _row(
        "again",
        Effect(SENDS, "Asks the CSL style repository, on GitHub, for the journal's citation "
               "style by its name.", unless=_DRY),
        path=FOLDER,
    ),  # fmt: skip
    "install-skills": _row(
        "project remove",
        Effect(INSTALLS, "Copies the toolkit's skills into the folder an agent tool reads, or "
               "takes them away.", unless=_given("verify", "dry_run")),
        dir=FOLDER,
    ),  # fmt: skip
    "report-issue": _row(
        "fingerprint last list title note with_message about flagged missed snippet said",
        Effect(SENDS, "Opens GitHub's page for a new issue in the browser with the report "
               "filled in, so GitHub is sent its text. Posting it is the person's click.",
               _given("open")),
        snippet_file=READ,
    ),  # fmt: skip
    # -- checking and audit ---------------------------------------------------------------
    "check": _row("json next stage submission leave_out keep_round", path=FOLDER),
    "lsp": _row("stdio", Effect(TERMINAL, "Waits for the editor that starts it.")),
    "serve": _row(
        "",
        Effect(TERMINAL, "Waits for the front end that starts it."),
        Effect(RUNS, "Runs the commands the front end asks for, each with its own effects."),
    ),
    "mcp": _row(
        "",
        Effect(TERMINAL, "Waits for the agent's application that starts it."),
        Effect(RUNS, "Runs the commands an agent asks for, of a closed list, each with its own "
               "effects."),
        path=FOLDER,
    ),  # fmt: skip
    "read": _row("what file section to json", path=FOLDER),
    "audit": _row(
        "english known no_abstract no_results results submission_residue json whole_numbers "
        "binary non_negative minimum_cell_count design details editor strict",
        Effect(SENDS, "Asks Crossref, OpenAlex, DataCite, doi.org, PubMed and, with the "
               "citations written out, Europe PMC about each reference, and ClinicalTrials.gov "
               "or ISRCTN about a trial's registration: the DOIs, PubMed IDs and registration "
               "numbers, and for a "
               "reference with neither its title, first author and year." + _CONTACT,
               _given("lookup"), _DRY),
        paper=f"{READ} {FOLDER}", against=f"{READ} {FOLDER}", lookup_cache=FOLDER, figures=READ,
        journal=READ, authors=READ, cited=WRITE, pdf=WRITE, commented=WRITE, tracked=WRITE,
        package=f"{READ} {FOLDER}", report_draft=WRITE, letter=WRITE,
    ),  # fmt: skip
    "screen": _row("json", files=READ),
    "compare": _row("json", old=f"{READ} {FOLDER}", new=READ, response=READ, comments=READ,
                    out=WRITE, report_draft=WRITE),  # fmt: skip
    "confidential": _row(
        "minutes json",
        Effect(ACT, "Deletes the folder for good, with all that is in it. Whether the paper is "
               "still needed is the person's to say.", (_is("verb", "delete"),), _DRY,
               yes="agreed"),
        Effect(ACT, "Gives the paper to a model that Ollama says it runs on this computer. Many "
               "journals forbid this, or want to be asked first. Whether this one allows it is the "
               "person's to say.", (_is("verb", "read"), *_given("model")), _DRY, yes="agreed"),
        folder=FOLDER, paper=READ, version=READ, letter=READ, comments=READ, file=READ,
        report_draft=WRITE,
    ),  # fmt: skip
    "explain": _row(file=READ),
    "bind": _row("apply only pointers json", path=FOLDER),
    "impact": _row("since json", files=READ),
    "reworded": _row("since json", paths=f"{READ} {FOLDER}", before=READ),
    "methods": _row("reconcile explain", path=FOLDER),
    "checklist": _row("guideline json item quote where not_applicable take_back agreed",
                      path=FOLDER),
    "fetch": _row(
        "guideline url save_url force",
        Effect(SENDS, "Downloads the guideline's own document from its publisher's address, or "
               "the one given. Nothing of the paper is sent."),
        root=FOLDER,
    ),  # fmt: skip
    "transcribe": _row("guideline allow_changed", root=FOLDER),
    # -- analysis and data ----------------------------------------------------------------
    "verify": _row(
        "only python receipt rscript timeout",
        Effect(RUNS, "Runs the analysis scripts of this project, or of the package given, on "
               "this computer with the person's own permissions. What a script does is its "
               "authors' to say."),
        path=FOLDER, package=f"{READ} {FOLDER}",
    ),  # fmt: skip
    "harvest": _row("output script input restricted synthetic key row_key columns digits receipt "
                    "not_quoted counts", path=FOLDER),  # fmt: skip
    "vault": _row(
        "words as_ refresh",
        Effect(RUNS, "Runs the analysis scripts on the data held in the vault.",
               (_is("verb", "run"),)),
        Effect(ACT, "Running the analysis on the vault's data, and releasing what a run wrote, "
               "are a person's to do: the data's custodian or an author.",
               (_is("verb", "run", "release"),)),
        Effect(TERMINAL, "Asks at a terminal before it runs, and for each file it releases.",
               (_is("verb", "run", "release"),)),
        Effect(TERMINAL, "Asks at a terminal before it writes the deny rules into the agent "
               "tool's settings.", (_is("verb", "init"), *_given("agent_settings"))),
        path=FOLDER,
    ),  # fmt: skip
    "values": _row(path=FOLDER),
    "trace": _row("json places_only", path=FOLDER, csv=WRITE, xlsx=WRITE),
    "models": _row(path=FOLDER),
    "dictionary": _row(path=FOLDER, redcap=WRITE, csv=WRITE, outline=WRITE),
    "palettes": _row("kind colours safe collection show json"),
    "related": _row("take json", path=FOLDER),
    # -- literature -----------------------------------------------------------------------
    "lookup": _row(
        "again journals registrations paper resources",
        Effect(SENDS, "Asks the registries about each work cited: PubMed, Crossref, OpenAlex, "
               "DataCite, doi.org, arXiv, Open Library and Citoid are sent its identifiers, or "
               "its title, first author and year where it has none. With the option for it, "
               "asks instead about the journals (PubMed's catalogue and DOAJ), the "
               "registrations (ClinicalTrials.gov, OSF, ISRCTN and the EU PAS register), the "
               "paper's own DOI (Crossref) or the RRIDs (SciCrunch and Cellosaurus)." + _CONTACT,
               unless=_DRY),
        path=FOLDER,
    ),  # fmt: skip
    "search": _row(
        "query since type language limit sort json",
        Effect(SENDS, "Sends the topic as it is written to PubMed, Europe PMC and OpenAlex, and "
               "asks Crossref about the preprints it finds." + _CONTACT, unless=_DRY),
        root=FOLDER,
    ),  # fmt: skip
    "sync-bib": _row(path=FOLDER),
    "sync-sources": _row(
        "",
        Effect(SENDS, "Looks on the web for each work Zotero has no copy of: its DOI, PMCID or "
               "arXiv identifier goes to OpenAlex, Europe PMC, arXiv, Crossref and the "
               "publisher, and the web address its entry gives is asked, or the Wayback Machine "
               "for it.", unless=_given("dry_run", "no_fetch")),
        path=FOLDER, source=FOLDER, inbox=FOLDER,
    ),  # fmt: skip
    "passages": _row("missing json", path=FOLDER),
    "record": _row(
        "citekey locator key value display unit quote row column abstract_only sentence "
        "passage search records on as_ why",
        Effect(ACT, "Files a search a named person ran, with the number of records they read on "
               f"the database's page, in their name. {_AS_A_PERSON}", (_is("kind", "search"),)),
        path=FOLDER, file=READ,
    ),  # fmt: skip
    "references": _row(
        "explain readings mark novelty assess reply quote why replaces as_ terms against forward "
        "not_searched question comments json",
        Effect(SENDS, "Sends the search's terms as they are written to PubMed, Europe PMC, "
               "OpenAlex and ClinicalTrials.gov, and asks them and Crossref about the works it "
               "finds." + _CONTACT,
               _given("search"), _DRY),
        Effect(SENDS, "Sends the entry's recorded searches again to PubMed, Europe PMC, OpenAlex "
               "and ClinicalTrials.gov, and asks them and Crossref about the works they find."
               + _CONTACT,
               _given("replay"), _DRY),
        Effect(ACT, "Records that a named person refused a proposed change to a citation, and "
               f"why. {_AS_A_PERSON}", _given("refuse")),
        Effect(ACT, "Records a co-author's reply as their refusal of a proposed change. Whether "
               "it refuses is the author's to confirm.", (_is("says", "refuses"),)),
        Effect(ACT, "Records a named person's word that a sentence makes no claim about the "
               f"literature. {_AS_A_PERSON}", _given("not_a_claim")),
        Effect(ACT, "Files a search a named person ran by hand, in their name. "
               f"{_AS_A_PERSON}", _given("hand_search")),
        Effect(ACT, "Puts an entry on another sentence, and with it what a person decided or "
               "answered of it.", _given("id")),
        path=FOLDER, reading=READ,
    ),  # fmt: skip
    "cite": _row("format"),
    # -- co-authors and review ------------------------------------------------------------
    "review": _row(
        "digest files submission record reading seal design record_figure verdict round by remit "
        "summary ai_use figures providers one_each json agreed suggestions answer in_ done as_ "
        "take_back place record_digest panel start from_ reviewer role why read_by remove "
        "rationale panel_digest",
        Effect(SENDS, "Sends the panel's requests, with the manuscript's text or in a design "
               "round the analysis plan, to the model providers paper.yaml lists in "
               "review.models. `review --run --dry-run` says which files go to which host.",
               _given("run"), _DRY, yes="yes", keys=True),
        Effect(SENDS, "Asks Crossref, OpenAlex, DataCite, doi.org and PubMed about each work the "
               "report cites, and Europe PMC for its abstract: the DOIs and PubMed IDs the report "
               "gives, and for a work with neither its title, first author and year. No other "
               "words of it are sent."
               + _CONTACT, _given("lookup"), _DRY),
        Effect(ACT, "Records that an author decided to leave a finding as it is, and why. "
               f"{_AS_A_PERSON}", _given("leave")),
        path=FOLDER, report=WRITE, audit=READ, report_check=READ, passages=READ,
        lookup_cache=FOLDER, finished=READ,
    ),  # fmt: skip
    "checker": _row(
        "name every leave_out to title check agreed json",
        Effect(ACT, "Records a co-author's answers under their name, and their approval of the "
               "paper where the file holds one. Which file is taken as a person's word is the "
               "author's decision.", (_is("verb", "import"),), _DRY),
        path=FOLDER, output=f"{WRITE} {FOLDER}", answers=READ, items=READ,
    ),  # fmt: skip
    "import": _row(
        "apply force json agreed",
        # The one document built offline that still fetches: it is compared with the one that came
        # back, where the picture is.
        Effect(SENDS, "Where the manuscript names an image by a web address, or the citation "
               "style depends on another that is not kept beside it, pandoc fetches that from "
               "its address. Nothing of the paper is sent."),
        document=READ, path=FOLDER, csl=READ,
    ),  # fmt: skip
    "respond": _row("open submission word force json point reviewer round comment response "
                    "rebutted reads section at changed note without remove digest",
                    path=FOLDER, source=READ, sent=f"{READ} {FOLDER}", letter=READ,
                    divided=READ),  # fmt: skip
    "approve": _row(
        "as_ note agreed",
        Effect(ACT, "Records that an author read the manuscript as it stands and approves it. "
               f"{_AS_A_PERSON}", unless=_given("json")),
        path=FOLDER,
    ),  # fmt: skip
    "sign": _row(
        "as_ note retrospective finding agreed",
        Effect(ACT, "Records that the person authors.yaml names judged a finding acceptable. "
               f"{_AS_A_PERSON}", unless=_given("json")),
        path=FOLDER,
    ),  # fmt: skip
    "declare": _row(
        "subject as_ none tool purpose what provider reviewed replace agreed",
        Effect(ACT, "Records an author's word for which AI tools were used beyond what the "
               f"records show, in their name. {_AS_A_PERSON}"),
        path=FOLDER,
    ),  # fmt: skip
    # -- build, release and communicate ---------------------------------------------------
    "render": _row(path=FOLDER),
    "build": _row(
        "annotated skip_checks stage submission marked_up round highlight json",
        _zotero_filter("offline", "latex"),
        _picture_from_the_web("offline", "latex"),
        path=FOLDER, csl=READ, output=WRITE, since=READ, since_supplement=READ,
    ),  # fmt: skip
    "covering-letter": _row("begin json", path=FOLDER),
    "submit": _row(
        "skip_checks highlight json",
        _zotero_filter("offline", "latex", "document", "made"),
        _picture_from_the_web("offline", "latex", "document", "made"),
        path=FOLDER, csl=READ, document=READ,
    ),  # fmt: skip
    "package": _row("dry_run with_manuscript skip_checks citation ro_crate root_citation "
                    "companion json", path=FOLDER),  # fmt: skip
    "deposit": _row(
        "target bundle retrospective",
        Effect(SENDS, "Asks Zenodo to make a draft with a DOI reserved, in the account of the "
               "token in the environment.", _given("reserve_doi"), _DRY),
        Effect(SENDS, "Sends the bundle to a Zenodo draft or a private OSF project, in the "
               "account of the token in the environment.", _given("stage"), _DRY),
        Effect(SENDS, "Publishes the staged draft at Zenodo, where it is public and cannot be "
               "deleted.", _given("publish"), _DRY),
        Effect(ACT, "Publishing the record is the author's to do.", _given("publish"), _DRY),
        Effect(TERMINAL, "Asks the author to type the draft's DOI at a terminal before it "
               "publishes.", _given("publish"), _DRY),
        Effect(TERMINAL, "Asks at a terminal whether to write the DOI into paper.yaml, and "
               "leaves the file as it is where nobody answers.", _given("reserve_doi"), _DRY,
               yes="yes"),
        path=FOLDER,
    ),  # fmt: skip
    "proof": _row("supplementary json", proof=READ, path=FOLDER, against=READ, out=WRITE),
    "communicate": _row(
        "words as_author resume was_posted not_posted force channels prepare template json only",
        Effect(SENDS, "Posts the text in public to Bluesky or Mastodon, from the account whose "
               "credentials are in the environment.", (_is("verb", "publish"), *_given("post"))),
        Effect(SENDS, "Asks ORCID's public records about each author's ORCID iD, for the "
               "paper's DOI.", (_is("verb", "orcid"),)),
        Effect(ACT, "Records that an author read a channel's text and approves it to be posted "
               f"under their name. {_AS_A_PERSON}", (_is("verb", "approve"),)),
        Effect(ACT, "Posts under the author's name, in public, what cannot be unseen: it is the "
               "author's to do.", (_is("verb", "publish"), *_given("post"))),
        Effect(ACT, "Records that the author added the paper to ResearchGate by hand. "
               f"{_AS_A_PERSON}", (_is("verb", "publish"), *_given("done"))),
        Effect(ACT, "Records that a thread which stopped part-way is left as it is, its posts "
               f"up under the author's name. {_AS_A_PERSON}",
               (_is("verb", "publish"), *_given("abandon"))),
    ),  # fmt: skip
}


def of_command(name: str, schema: dict[str, Any]) -> tuple[list[dict[str, Any]] | None, list[str]]:
    """The command's effects as the document gives them, null where nothing declares it, and
    the arguments of its `schema` its row does not name."""
    row = COMMANDS.get(name)
    if row is None:
        return None, sorted(schema["properties"])
    return [one.as_json() for one in row.effects], sorted(set(schema["properties"]) - row.names())


def with_paths(name: str, schema: dict[str, Any]) -> dict[str, Any]:
    """`schema` with `x-path` on each path its command's row says the role of."""
    row = COMMANDS.get(name)
    said = row.paths if row is not None else {}
    properties = {dest: {**prop, "x-path": list(said[dest])} if dest in said else prop
                  for dest, prop in schema["properties"].items()}  # fmt: skip
    return {**schema, "properties": properties}


#: The runs that write in the paper's own text, by the argument that has the command do so. A
#: save of the text waits for one (`serve.texts`). Each writes through `text_files.TextFiles`.
WRITES_TEXT = {"bind": Given("apply"), "import": Given("apply"), "setup": _is("verb", "apply")}


def writes_text(command: str, values: dict[str, Any]) -> bool:
    """Whether a run of `command` with `values` writes in the paper's text."""
    return command in WRITES_TEXT and WRITES_TEXT[command].holds(values)


def _from_json(given: dict[str, Any]) -> Given:
    return Given(given["argument"], tuple(given.get("among", ())))


def applying(command: dict[str, Any], values: dict[str, Any]) -> list[dict[str, Any]]:
    """The effects a `command` of the capabilities document may have with `values`, as a front
    end works them out before it asks the person. A command nothing declares, and an argument
    given that its row does not name, each give one whose kind is `undeclared`."""
    if command["effects"] is None:
        return [{"kind": UNDECLARED, "says": f"{command['name']} is not declared."}]
    unsaid = [one for one in command["undeclared"] if Given(one).holds(values)]
    asked = [{"kind": UNDECLARED, "says": f"{one} is not declared."} for one in unsaid]
    return asked + [
        one for one in command["effects"]
        if all(_from_json(given).holds(values) for given in one["when"])
        and not any(_from_json(given).holds(values) for given in one["unless"])
    ]  # fmt: skip
