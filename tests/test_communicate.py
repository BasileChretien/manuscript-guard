"""The `communicate` group: the brief, the graphical abstract, and `communicate check`.

Each code `communicate check` reports is made to fire on a text, a brief or a graphical
abstract that has the fault, and to stay silent on the one without it; the brief's scaffold,
the SVG's bytes and attributes and the alternative text are pinned; and `check` is shown to
read nothing under `communication/` while the group is off.
"""

from __future__ import annotations

import builtins
import hashlib
import io
import json
import re
import shutil
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest
import yaml

from manuscript_guard import claims
from manuscript_guard.cli import main
from manuscript_guard.communicate import brief as brief_module
from manuscript_guard.communicate import checking, svg, templates, texts
from manuscript_guard.communicate.brief import Brief, Statement
from manuscript_guard.contracts import load_project
from manuscript_guard.findings import FAIL, INFO, WARN


def enable(root: Path) -> None:
    with (root / "paper.yaml").open("a", encoding="utf-8", newline="\n") as handle:
        handle.write("\ncommunication:\n  enabled: true\n")


def brief_file(root: Path) -> Path:
    return root / "communication" / "brief.yaml"


def edit_brief(root: Path, change) -> None:
    path = brief_file(root)
    document = yaml.safe_load(path.read_text(encoding="utf-8"))
    change(document)
    path.write_bytes(brief_module.dump(document).encode("utf-8"))


def mark_primary(root: Path, statement: str = "findings.2") -> None:
    def change(document: dict) -> None:
        for finding in document["findings"]:
            finding["primary"] = finding["id"] == statement

    edit_brief(root, change)


@pytest.fixture
def ready(project: Path) -> Path:
    """The example with the group on, its brief written and findings.2 marked primary."""
    enable(project)
    assert main(["communicate", "brief", str(project)]) == 0
    mark_primary(project)
    return project


def found(root: Path, only: str | None = None) -> list[tuple[str, str]]:
    project, _ = load_project(root)
    report = checking.check(project, only=only)
    return [(one.code, one.severity) for one in report.findings]


def text(root: Path, name: str, body: str, front: str = "channel: bluesky") -> Path:
    path = root / "communication" / name
    path.write_text(f"---\n{front}\n---\n{body}\n", encoding="utf-8", newline="\n")
    return path


def codes(root: Path, only: str | None = None, severity: str | None = None) -> set[str]:
    return {code for code, said in found(root, only) if severity is None or said == severity}


# ------------------------------------------------------------------------------- opt-in


@pytest.mark.parametrize("verb", ["brief", "graphical-abstract", "check"])
def test_every_verb_refuses_while_paper_yaml_leaves_the_group_off(
    project: Path, verb: str, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["communicate", verb, str(project)]) == 2
    said = capsys.readouterr().err
    assert "communication" in said and "enabled: true" in said, said
    assert not (project / "communication").exists()


def test_check_reads_nothing_under_communication_while_the_group_is_off(
    project: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """A brief that is no brief, a text full of faults and a graphical abstract that is no
    SVG change nothing `check` says, and not one of them is opened."""
    assert main(["check", str(project), "--json"]) in (0, 1)
    before = json.loads(capsys.readouterr().out)
    folder = project / "communication"
    (folder / "graphical-abstract").mkdir(parents=True)
    (folder / "brief.yaml").write_text("schema: [not a brief\n", encoding="utf-8")
    (folder / "bluesky.md").write_text("The drug caused 99 deaths. As an AI, oaicite.\n",
                                       encoding="utf-8")  # fmt: skip
    (folder / "graphical-abstract" / "concept-1.svg").write_text("<svg", encoding="utf-8")
    opened: list[str] = []
    real_open, real_io_open = builtins.open, io.open

    def watched(opener):
        def open_(file, *args, **kwargs):
            if "communication" in Path(str(file)).parts:
                opened.append(str(file))
            return opener(file, *args, **kwargs)

        return open_

    monkeypatch.setattr(builtins, "open", watched(real_open))
    monkeypatch.setattr(io, "open", watched(real_io_open))
    assert main(["check", str(project), "--json"]) in (0, 1)
    after = json.loads(capsys.readouterr().out)
    assert opened == []
    assert after["ok"] == before["ok"]
    assert [(f["code"], f["severity"]) for f in after["findings"]] == [
        (f["code"], f["severity"]) for f in before["findings"]
    ]


# ------------------------------------------------------------------------------ the brief


def test_the_brief_reads_a_plan_section_named_by_its_identifier(project: Path) -> None:
    """Round 1 of #824: a plan heading may name its section exactly, `{#population}`, and
    the brief took the population only from a heading of the section's words, so a plan G12
    found complete gave the brief no population."""
    plan = project / "design" / "plan.md"
    text = plan.read_text(encoding="utf-8")
    assert "## Population and data source\n" in text
    enable(project)
    for heading in ("## Who {#population}\n", "## {#population}\n"):
        # The second is a heading that is only its block, whose title is empty (round 2).
        plan.write_text(text.replace("## Population and data source\n", heading),
                        encoding="utf-8")  # fmt: skip
        assert main(["communicate", "brief", str(project), "--force"]) == 0
        document = yaml.safe_load(brief_file(project).read_bytes())
        assert [one["id"] for one in document.get("population", [])] == ["population.1"], (
            heading)


def test_the_brief_is_scaffolded_from_the_plan_and_the_manuscript_the_same_every_time(
    project: Path,
) -> None:
    enable(project)
    assert main(["communicate", "brief", str(project)]) == 0
    written = brief_file(project).read_bytes()
    document = yaml.safe_load(written)
    assert document["schema"] == "communication-brief/1"
    ids = {part: [one["id"] for one in document.get(part, [])] for part in brief_module.SECTIONS}
    assert ids == {
        "question": ["question.1"], "design": ["design.1"], "population": ["population.1"],
        "methods": ["methods.1"], "primary_outcome": ["primary_outcome.1"],
        "findings": ["findings.1", "findings.2"],
        # The example's limitations stand under its Discussion, and under no heading of
        # their own: the paragraph that opens on them is taken (F13 of the Known-gaps
        # triage).
        "limitations": ["limitations.1", "limitations.2", "limitations.3", "limitations.4"],
        "conclusion": ["conclusion.1", "conclusion.2"],
    }  # fmt: skip
    assert document["question"][0]["from"] == {
        "file": "design/plan.md",
        "quote": "Is hepatic injury reported disproportionately often for example-drug, "
        "relative to all other drugs in the same database?",
    }
    # The plan's own title, "Analysis plan", is not its Analysis.
    assert document["methods"][0]["text"].startswith("Reporting odds ratio from the 2 x 2")
    second = document["findings"][1]
    assert second["from"]["file"] == "manuscript/main.md"
    assert second["keys"] == ["results.ror.point", "results.ror.ci_low", "results.ror.ci_high"]
    # Nothing infers the primary finding.
    assert [one["primary"] for one in document["findings"]] == [False, False]
    assert all(one["text"] == one["from"]["quote"] for part in brief_module.SECTIONS
               for one in document.get(part, []))  # fmt: skip
    assert document["conclusion"][1]["from"]["quote"] == (
        "Disproportionality is not incidence and cannot establish risk."
    )
    # The label "**Results.**" opens the part and is no part of the quote.
    assert document["findings"][0]["from"]["quote"].startswith("Of {{results.cohort.n_reports}}")
    # Written again with --force, the same bytes; without it, refused.
    assert main(["communicate", "brief", str(project)]) == 2
    assert main(["communicate", "brief", str(project), "--force"]) == 0
    assert brief_file(project).read_bytes() == written
    # What the scaffold wrote passes its own quote check.
    assert "brief-quote-not-in-source" not in codes(project, "brief")


def test_a_quote_its_file_does_not_hold_fails_and_one_rewrapped_passes(ready: Path) -> None:
    assert codes(ready, "brief", FAIL) == set()

    def rewrap(document: dict) -> None:
        quote = document["conclusion"][0]["from"]["quote"]
        document["conclusion"][0]["from"]["quote"] = quote.replace(" ", "\n  ", 2)

    edit_brief(ready, rewrap)
    assert "brief-quote-not-in-source" not in codes(ready, "brief")

    def misquote(document: dict) -> None:
        document["conclusion"][0]["from"]["quote"] = "Reporting is disproportionate."

    edit_brief(ready, misquote)
    assert "brief-quote-not-in-source" in codes(ready, "brief", FAIL)

    def elsewhere(document: dict) -> None:
        document["question"][0]["from"]["file"] = "README.md"

    edit_brief(ready, elsewhere)
    assert ("brief-quote-not-in-source", FAIL) in found(ready, "brief")


def test_a_brief_with_no_primary_finding_fails_and_one_that_is_no_brief_is_said(
    project: Path,
) -> None:
    enable(project)
    assert codes(project, "brief") == {"brief-missing"}
    main(["communicate", "brief", str(project)])
    assert "comm-primary-missing" in codes(project, "brief", FAIL)
    mark_primary(project)
    assert "comm-primary-missing" not in codes(project, "brief")
    brief_file(project).write_text("schema: communication-brief/1\nfindings: [{id: x}]\n",
                                   encoding="utf-8")  # fmt: skip
    assert codes(project, "brief", FAIL) == {"brief-invalid"}


def test_a_brief_text_that_claims_more_than_its_quote_fails(ready: Path) -> None:
    def stronger(document: dict) -> None:
        document["conclusion"][0]["text"] = "Example-drug caused hepatic injury."

    edit_brief(ready, stronger)
    assert "comm-claim-stronger" in codes(ready, "brief", FAIL)

    def shorter(document: dict) -> None:
        document["conclusion"][0]["text"] = "Reporting of hepatic injury is disproportionate."

    edit_brief(ready, shorter)
    assert codes(ready, "brief", FAIL) == set()


# ------------------------------------------------------------------------------ the texts

CLEAN = (
    "The reporting odds ratio was {{results.ror.point}} (95% CI {{results.ror.ci_low}} to "
    "{{results.ror.ci_high}}) [](#brief:findings.2). Nobody here says more."
)


def test_a_clean_text_is_told_nothing(ready: Path) -> None:
    text(ready, "bluesky.md", CLEAN)
    assert [one for one in found(ready, "texts") if one[1] != INFO] == []


#: Each code a text can be told, the text that has the fault, its channel, and whether it
#: fails or warns.
TEXT_CASES = {
    "comm-number-unbound": ("The reporting odds ratio was 3.84 [](#brief:findings.2).",
                            "channel: bluesky", FAIL),
    "comm-binding-unknown": ("It was {{results.no_such_key}} [](#brief:findings.2).",
                             "channel: bluesky", FAIL),
    "comm-claim-unanchored": ("Use was associated with hepatic injury.", "channel: bluesky",
                              FAIL),
    "comm-anchor-unknown": (CLEAN.replace("findings.2", "findings.9"), "channel: bluesky", FAIL),
    "comm-fact-not-in-source": (
        "The reporting odds ratio was {{results.ror.point}} in {{results.cohort.n_reports}} "
        "reports [](#brief:findings.2).", "channel: bluesky", FAIL),
    "comm-claim-stronger": (
        "Example-drug caused hepatic injury, with a reporting odds ratio of "
        "{{results.ror.point}} [](#brief:findings.2).", "channel: bluesky", FAIL),
    "comm-claim-weaker": (
        "The reporting odds ratio may have been {{results.ror.point}} [](#brief:findings.2).",
        "channel: bluesky", WARN),
    "comm-claim-moved": (
        "Example-drug may have caused hepatic injury, with a reporting odds ratio of "
        "{{results.ror.point}} [](#brief:findings.2).", "channel: bluesky", FAIL),
    "comm-limitation-dropped": (CLEAN, "channel: press-release", FAIL),
    # A newsletter tells the whole finding and asks for no limitation: its one fault is the
    # primary finding left out, the conclusion anchored to a statement the brief has.
    "comm-primary-missing": (
        "Reporting of hepatic injury is disproportionate for example-drug in these synthetic "
        "data [](#brief:conclusion.1).", "channel: newsletter", FAIL),
    "comm-secondary-as-primary": (
        "Of {{results.cohort.n_reports}} reports, {{results.case.n_cases}} described hepatic "
        "injury with example-drug [](#brief:findings.1). " + CLEAN, "channel: bluesky", WARN),
    "comm-status-words": ("Our paper is published. " + CLEAN, "channel: bluesky", WARN),
    "comm-doi-malformed": ("Read it at doi:10.12/abc. " + CLEAN, "channel: bluesky", FAIL),
    "comm-link-temporary": ("The code is at https://drive.google.com/abc. " + CLEAN,
                            "channel: bluesky", WARN),
    "comm-over-limit": ("Read the paper. " * 25 + CLEAN, "channel: bluesky", FAIL),
    "comm-front-matter": (CLEAN, "channel: [bluesky", FAIL),
    "comm-allow-unused": (CLEAN, "channel: bluesky\nallow:\n  - sentence: words nowhere\n"
                          "    reason: a reason", WARN),
    "model-artefact": ("[insert the date] " + CLEAN, "channel: bluesky", FAIL),
}  # fmt: skip


@pytest.mark.parametrize("code", sorted(TEXT_CASES))
def test_each_code_a_text_is_told_fires_on_its_fault_and_not_on_a_clean_text(
    ready: Path, code: str
) -> None:
    body, front, severity = TEXT_CASES[code]
    text(ready, "post.md", CLEAN)
    assert code not in codes(ready, "texts")
    text(ready, "post.md", body, front)
    assert (code, severity) in found(ready, "texts"), found(ready, "texts")


def test_a_value_the_paper_reports_nowhere_fails(ready: Path) -> None:
    project, _ = load_project(ready)
    from manuscript_guard.contracts import load_namespace
    from manuscript_guard.gates.reported import _shows

    namespace, results, _lit, _report = load_namespace(project)
    reported = checking._reported_keys(project, results)
    printed = checking._printed_elsewhere(project, results)
    key = next(ref for ref, value in sorted(namespace.items())
               if ref.startswith("results.") and ref not in reported
               and not _shows(printed, value.display))  # fmt: skip
    text(ready, "post.md", f"It was {{{{{key}}}}} [](#brief:findings.2).")
    assert ("comm-not-reported", FAIL) in found(ready, "texts")
    text(ready, "post.md", CLEAN)
    assert "comm-not-reported" not in codes(ready, "texts")


def _allowing(sentence: str, reason: str = "so it is") -> str:
    return f"channel: bluesky\nallow:\n  - sentence: '{sentence}'\n    reason: '{reason}'"


_STRONGER = (
    "Example-drug caused hepatic injury, with a reporting odds ratio of "
    "{{results.ror.point}}"
)


def test_a_sentence_the_front_matter_allows_with_a_reason_is_a_note(ready: Path) -> None:
    body, _front, _severity = TEXT_CASES["comm-claim-stronger"]
    text(ready, "post.md", body, _allowing(_STRONGER + "."))
    told = found(ready, "texts")
    assert ("comm-claim-stronger", INFO) in told and ("comm-claim-stronger", FAIL) not in told
    assert "comm-allow-unused" not in {code for code, _ in told}
    # With no reason, nothing is allowed, and that is said.
    text(ready, "post.md", body, _allowing(_STRONGER, ""))
    told = found(ready, "texts")
    assert ("comm-claim-stronger", FAIL) in told and ("comm-allow-no-reason", WARN) in told


def test_an_allowed_sentence_is_the_whole_sentence_and_only_that_one(ready: Path) -> None:
    """Round 1 of #470: an entry of a few words allowed every sentence that held them."""
    body, _front, _severity = TEXT_CASES["comm-claim-stronger"]
    second = body.replace("Example-drug", "Example-drug alone")
    text(ready, "post.md", f"{body}\n\n{second}", _allowing(_STRONGER))
    told = found(ready, "texts")
    assert ("comm-claim-stronger", INFO) in told and ("comm-claim-stronger", FAIL) in told
    text(ready, "post.md", body, _allowing("caused hepatic injury"))
    told = found(ready, "texts")
    assert ("comm-claim-stronger", FAIL) in told and ("comm-allow-unused", WARN) in told
    # An entry for a sentence that claims no more than its statement allowed nothing.
    clean_sentence = CLEAN.split(" Nobody")[0].replace(" [](#brief:findings.2)", "")
    text(ready, "post.md", CLEAN, _allowing(clean_sentence))
    assert ("comm-allow-unused", WARN) in found(ready, "texts")


def test_a_published_paper_may_be_linked_and_said_published(ready: Path) -> None:
    with (ready / "paper.yaml").open("a", encoding="utf-8", newline="\n") as handle:
        handle.write("publication:\n  status: accepted\n  doi: 10.1234/demo.5678\n")
    text(ready, "post.md", "Read it at https://doi.org/10.1234/demo.5678. " + CLEAN)
    assert "comm-status-ahead" in codes(ready, "texts", FAIL)
    # A link's query, fragment or closing slash is no part of the DOI (fix-only round).
    for link in ("https://doi.org/10.1234/demo.5678?utm_source=bsky",
                 "https://doi.org/10.1234/demo.5678#x", "https://doi.org/10.1234/demo.5678/"):
        text(ready, "post.md", f"Read it at {link} " + CLEAN)
        assert "comm-status-ahead" in codes(ready, "texts", FAIL), link
    text(ready, "post.md", "Read it at https://doi.org/10.1234/demo.5678. " + CLEAN)
    paper = (ready / "paper.yaml").read_text(encoding="utf-8")
    (ready / "paper.yaml").write_text(paper.replace("status: accepted",
                                                    "status: published-online"),
                                      encoding="utf-8")  # fmt: skip
    text(ready, "post.md", "Our paper is published at https://doi.org/10.1234/demo.5678. "
         + CLEAN)  # fmt: skip
    assert codes(ready, "texts", FAIL) == set()


def test_a_limit_paper_yaml_gives_is_the_one_held(ready: Path) -> None:
    body = "Read the paper. " * 40 + CLEAN
    text(ready, "post.md", body, "channel: mastodon")
    assert "comm-over-limit" in codes(ready, "texts", FAIL)
    with (ready / "paper.yaml").open("a", encoding="utf-8", newline="\n") as handle:
        handle.write("  limits:\n    mastodon: 5000\n")
    assert "comm-over-limit" not in codes(ready, "texts")
    # A thread is held post by post.
    thread = "\n\n---\n\n".join(["Read the paper. " * 12] * 3 + [CLEAN])
    text(ready, "post.md", thread, "channel: bluesky")
    assert "comm-over-limit" not in codes(ready, "texts")


def test_graphemes_count_what_a_reader_sees() -> None:
    assert checking.graphemes("cafe" + chr(0x301)) == 4
    family = chr(0x1F468) + chr(0x200D) + chr(0x1F469) + chr(0x200D) + chr(0x1F467)
    assert checking.graphemes(family) == 1
    assert checking.graphemes("ok" + chr(0x1F44D) + chr(0x1F3FD)) == 3


# --------------------------------------------------------------------------- the anchors


def test_an_anchor_belongs_to_its_sentence_after_its_stop_or_opening_a_paragraph() -> None:
    read = texts.read(
        "---\nchannel: x\n---\n"
        "Use was associated with it [](#brief:a.1). The ratio was {{results.r}}. "
        "[](#brief:b.1)\nNothing here.\n\n[](#brief:c.1) Signals need care. "
        "`[](#brief:d.1)` was 12 days.\n<!-- brief: e.1, e.2 -->\n\n<!-- not brief: f.1 -->\n"
    )
    assert [(s.line, bool(s.why), s.anchors) for s in read.sentences] == [
        (4, True, ("a.1",)),
        (4, True, ("b.1",)),
        (5, False, ()),
        (7, False, ("c.1",)),
        (7, True, ("e.1", "e.2")),
    ]
    assert [one.id for one in read.anchors] == ["a.1", "b.1", "c.1", "e.1", "e.2"]


def test_compare_pair_reads_a_paraphrase_against_its_source_whole() -> None:
    source = "Use was associated with a higher rate. It may reflect reporting."
    said = "Use was linked to a higher rate, which may reflect reporting."
    assert claims.compare_pair(source, said) is None
    # Read whole: the hedge of the second sentence dropped is a claim made stronger.
    assert claims.compare_pair(source, "Use was linked to a higher rate.").code == (
        claims.STRONGER
    )
    assert claims.compare_pair(source, "Use caused a higher rate.").code == claims.STRONGER
    assert claims.compare_pair("It was not seen.", "It was seen.").code == claims.NEGATION
    assert claims.compare_pair("Use increased it.", "Use was associated with it.").code == (
        claims.WEAKER
    )
    assert claims.compare_pair(source, "") is None


def test_a_statement_s_hedge_is_lent_to_a_text_that_drops_it_from_its_sentence(
    ready: Path,
) -> None:
    """A known gap (DESIGN.md, Known gaps, "A claim is compared with its statements read
    whole, as one stretch"): a statement that hedges one sentence and asserts another lends
    its "may" to a text that drops it from the sentence that had it and puts it on the
    other, and the text is told nothing; dropped altogether, the text claims more."""

    def two_sentences(document: dict) -> None:
        finding = next(one for one in document["findings"] if one["id"] == "findings.2")
        finding["from"]["quote"] = ("Use may be associated with hepatic injury. Use increased "
                                    "the reports.")

    edit_brief(ready, two_sentences)
    claim_codes = {"comm-claim-stronger", "comm-claim-weaker", "comm-claim-moved"}
    text(ready, "post.md", "Use was associated with hepatic injury, and may have increased "
         "the reports [](#brief:findings.2).")  # fmt: skip
    assert codes(ready, "texts") & claim_codes == set()
    text(ready, "post.md", "Use was associated with hepatic injury, and increased the reports "
         "[](#brief:findings.2).")  # fmt: skip
    assert ("comm-claim-stronger", FAIL) in found(ready, "texts")


# ------------------------------------------------------------------- the graphical abstract


def _small_brief() -> Brief:
    path = Path("communication/brief.yaml")
    quote = "Use was associated with injury ({{results.ror}})."
    return Brief(path, (
        Statement("question.1", "question", "Is use linked to injury?", "design/plan.md",
                  "Is use linked to injury?"),
        Statement("design.1", "design", "A cohort study.", "design/plan.md", "A cohort study."),
        Statement("findings.1", "findings", quote, "manuscript/main.md", quote,
                  ("results.ror",), True),
        Statement("findings.2", "findings", "Few were *serious*.", "manuscript/main.md",
                  "Few were *serious*.", (), False),
        Statement("conclusion.1", "conclusion", "Use may matter.", "manuscript/main.md",
                  "Use may matter."),
    ))  # fmt: skip


class _Shown:
    def __init__(self, display: str) -> None:
        self.display = display


def test_the_concepts_are_the_same_bytes_from_the_same_brief_and_name_what_they_print() -> None:
    brief = _small_brief()
    template = templates.TEMPLATES["observational"]
    size = svg.size_of({})
    assert (size.width, size.height, size.default) == (1328, 531, True)
    namespace = {"results.ror": _Shown("1.85")}
    colours = ["#0072b2", "#e69f00", "#009e73"]
    one = svg.concept_1(brief, template, size, colours, namespace)
    assert one == svg.concept_1(brief, template, size, colours, namespace)
    # The bytes, pinned: a change of the drawing is seen here, and made on purpose.
    two = svg.concept_2(brief, template, size, colours, namespace)
    assert [hashlib.sha256(drawn).hexdigest() for drawn in (one, two)] == [
        "92e081630683aea152aa8955cee1f3566f6db138fe40aec4436c21d5b8cbb2fe",
        "70ab4e03ec4a6017246c1946dd88e7567007f5d989faf5e50eadbe8bb093df26",
    ]
    assert one.startswith(b'<?xml version="1.0" encoding="UTF-8"?>\n<svg xmlns=')
    root = ET.fromstring(one)
    assert (root.get("width"), root.get("height"), root.get("viewBox")) == (
        "1328", "531", "0 0 1328 531")  # fmt: skip
    drawn = root.findall("{http://www.w3.org/2000/svg}text")
    assert all("data-statement" in node.attrib and "data-binding" in node.attrib
               for node in drawn)  # fmt: skip
    by_statement: dict[str, list[ET.Element]] = {}
    for node in drawn:
        by_statement.setdefault(node.get("data-statement"), []).append(node)
    assert [node.text for node in by_statement[""]] == list(template.headings)
    primary = by_statement["findings.1"]
    secondary = by_statement["findings.2"]
    assert "1.85" in " ".join(node.text for node in primary)
    assert [node.get("data-binding") for node in primary if "1.85" in node.text] == [
        "results.ror"
    ]
    assert int(primary[0].get("font-size")) > int(secondary[0].get("font-size"))
    assert all(node.get("font-weight") == "bold" for node in primary)
    # Emphasis is the brief's Markdown, not the picture's words.
    assert "serious" in secondary[-1].text and "*" not in secondary[-1].text
    painted = {node.get("stroke") for node in root.iter() if node.get("stroke")}
    assert painted <= set(colours) and {node.get("fill") for node in drawn} == {"#000000"}
    two = ET.fromstring(svg.concept_2(brief, template, size, colours, namespace))
    assert {node.get("data-statement") for node in two.iter("{http://www.w3.org/2000/svg}text")
            } >= {"question.1", "findings.1", "findings.2", "conclusion.1"}  # fmt: skip


def test_the_size_is_the_journals_where_its_profile_gives_one() -> None:
    def sized(rules: dict) -> tuple[int, int, bool]:
        size = svg.size_of(rules)
        return size.width, size.height, size.default

    assert sized({"width_px": 1200, "height_px": 600}) == (1200, 600, False)
    assert sized({"aspect_ratio": "16:9", "width_px": 1600}) == (1600, 900, False)
    assert sized({"min_width_px": 2000}) == (2000, 531, False)
    assert sized({"aspect_ratio": "1:1"}) == (1328, 1328, False)


def test_the_alternative_text_is_written_from_the_brief_with_its_bindings() -> None:
    brief = _small_brief()
    said = svg.alt_text(brief, templates.TEMPLATES["rct"])
    assert said == (
        "Graphical abstract. The trial: Is use linked to injury? The result: Use was "
        "associated with injury ({{results.ror}}). What it means: Use may matter.\n"
    )


def test_the_template_follows_the_study_type() -> None:
    assert templates.chosen(None, "trial")[0].name == "rct"
    assert templates.chosen(None, "cohort")[0].name == "observational"
    assert templates.chosen(None, "prediction-model")[0].name == "computational"
    assert templates.chosen("lab", "trial")[0].name == "lab"
    assert templates.chosen(None, None)[0].name == templates.DEFAULT
    # A design with no template of its own is drawn as one that names none, and says so.
    template, why = templates.chosen(None, "other")
    assert template.name == templates.DEFAULT and why.startswith("study_type other has no")


def test_every_design_of_the_table_has_its_template() -> None:
    """A design added to `data/study_types.yaml` is given a template here too, or its
    graphical abstract is drawn as a paper's that names no design and says it has none (a
    cross-sectional study, the first design added after the table's seven, is observational)."""
    from manuscript_guard.gates.design import study_types

    assert set(templates.BY_STUDY_TYPE) == set(study_types())
    assert templates.chosen(None, "cross-sectional")[0].name == "observational"


def test_the_graphical_abstract_is_drawn_and_its_report_is_what_check_says(ready: Path) -> None:
    assert main(["communicate", "graphical-abstract", str(ready)]) == 0
    folder = ready / "communication" / "graphical-abstract"
    assert sorted(path.name for path in folder.iterdir()) == [
        "alt-text.md", "concept-1.svg", "concept-2.svg", "concept.md", "validation-report.md",
    ]  # fmt: skip
    project, _ = load_project(ready)
    report = checking.check(project, only="graphical-abstract")
    assert (folder / "validation-report.md").read_text(encoding="utf-8") == checking.render(
        report, ready, "communicate check --only graphical-abstract"
    )
    assert [(one.code, one.severity) for one in report.findings] == [
        ("comm-ga-size-default", INFO)
    ]
    first = (folder / "concept-1.svg").read_bytes()
    assert main(["communicate", "graphical-abstract", str(ready)]) == 0
    assert (folder / "concept-1.svg").read_bytes() == first
    assert "{{results.ror.point}}" in (folder / "alt-text.md").read_text(encoding="utf-8")


def test_the_graphical_abstract_is_refused_without_a_primary_finding(project: Path) -> None:
    enable(project)
    main(["communicate", "brief", str(project)])
    assert main(["communicate", "graphical-abstract", str(project)]) == 2


def _drawn(root: Path) -> Path:
    assert main(["communicate", "graphical-abstract", str(root)]) == 0
    return root / "communication" / "graphical-abstract" / "concept-1.svg"


def test_a_line_whose_value_changed_or_whose_words_were_edited_fails(ready: Path) -> None:
    concept = _drawn(ready)
    drawn = concept.read_text(encoding="utf-8")
    assert codes(ready, "graphical-abstract", FAIL) == set()
    concept.write_text(drawn.replace("ratio was 3.84", "ratio was"), encoding="utf-8")
    assert "comm-ga-stale" in codes(ready, "graphical-abstract", FAIL)
    concept.write_text(drawn.replace(">The reporting odds<", ">The striking odds<"),
                       encoding="utf-8")  # fmt: skip
    assert "comm-ga-text-not-in-statement" in codes(ready, "graphical-abstract", FAIL)
    concept.write_text(drawn.replace('data-statement="findings.2"', 'data-statement="x.9"', 1),
                       encoding="utf-8")  # fmt: skip
    assert "comm-anchor-unknown" in codes(ready, "graphical-abstract", FAIL)
    concept.write_text(drawn.replace('data-binding="results.ror.point"',
                                     'data-binding="results.nope"'), encoding="utf-8")  # fmt: skip
    assert "comm-binding-unknown" in codes(ready, "graphical-abstract", FAIL)
    label = ('<text x="5" y="5" font-size="20" data-statement="" data-binding="">'
             "12 sites</text></svg>")  # fmt: skip
    concept.write_text(drawn.replace("</svg>", label), encoding="utf-8")
    told = codes(ready, "graphical-abstract", FAIL)
    assert {"comm-number-unbound", "comm-claim-unanchored"} <= told


def test_a_graphical_abstract_that_draws_no_primary_finding_fails(ready: Path) -> None:
    concept = _drawn(ready)
    drawn = concept.read_text(encoding="utf-8")
    kept = re.sub(r'\s*<text[^>]*data-statement="findings\.2"[^>]*>[^<]*</text>', "", drawn)
    concept.write_text(kept, encoding="utf-8")
    assert "comm-primary-missing" in codes(ready, "graphical-abstract", FAIL)
    concept.write_text(drawn, encoding="utf-8")
    mark_primary(ready, "findings.1")
    assert ("comm-secondary-as-primary", WARN) in found(ready, "graphical-abstract")


def test_the_graphical_abstract_is_held_to_the_journals_rules(ready: Path) -> None:
    _drawn(ready)
    profile = ready / "profiles" / "journals" / "demo-journal.yaml"
    rules = ("\ngraphical_abstract:\n  width_px: 1000\n  height_px: 500\n  aspect_ratio: '2:1'"
             "\n  max_words: 10\n  max_labels: 2\n  alt_text_max_chars: 50\n")  # fmt: skip
    profile.write_text(profile.read_text(encoding="utf-8") + rules, encoding="utf-8")
    told = found(ready, "graphical-abstract")
    for code in ("comm-ga-size", "comm-ga-aspect", "comm-ga-words", "comm-ga-labels",
                 "comm-alt-long"):  # fmt: skip
        assert (code, WARN) in told, (code, told)
    assert "comm-ga-size-default" not in {code for code, _ in told}
    # Drawn again, at the journal's size.
    _drawn(ready)
    told = {code for code, _ in found(ready, "graphical-abstract")}
    assert not told & {"comm-ga-size", "comm-ga-aspect"}, told


def test_an_alternative_text_missing_or_with_a_typed_number_is_told(ready: Path) -> None:
    _drawn(ready)
    alt = ready / "communication" / "graphical-abstract" / "alt-text.md"
    alt.write_text("The odds ratio was 3.84.\n", encoding="utf-8")
    assert ("figure-alt-number", FAIL) in found(ready, "graphical-abstract")
    alt.unlink()
    assert ("comm-alt-missing", WARN) in found(ready, "graphical-abstract")


def test_colours_that_one_reader_cannot_tell_apart_are_warned(ready: Path) -> None:
    concept = _drawn(ready)
    drawn = concept.read_text(encoding="utf-8")
    added = ('<rect x="1" y="1" width="5" height="5" fill="#d62728" />'
             '<rect x="9" y="1" width="5" height="5" fill="#2ca02c" /></svg>')  # fmt: skip
    concept.write_text(drawn.replace("</svg>", added), encoding="utf-8")
    assert "figure-colours-confused" in codes(ready, "graphical-abstract", WARN)


def test_the_graphical_abstracts_confused_colours_are_keyed_by_its_path_from_the_root(
    ready: Path,
) -> None:
    """The colour check on the graphical abstract keys its finding as G3 keys a figure's: the
    file from the project's root and the way of seeing (round 1 of #720)."""
    concept = _drawn(ready)
    added = ('<rect x="1" y="1" width="5" height="5" fill="#d62728" />'
             '<rect x="9" y="1" width="5" height="5" fill="#2ca02c" /></svg>')  # fmt: skip
    concept.write_text(concept.read_text(encoding="utf-8").replace("</svg>", added),
                       encoding="utf-8")  # fmt: skip
    project, _ = load_project(ready)
    said = [one.key for one in checking.check(project, only="graphical-abstract").findings
            if one.code == "figure-colours-confused"]  # fmt: skip
    shown = "communication/graphical-abstract/concept-1.svg@"
    assert f"COMM|figure-colours-confused|{shown}deuteranopia|-" in said, said
    assert all(key.split("|")[2].startswith(shown) for key in said), said


def test_the_json_lists_failures_apart_from_warnings(
    ready: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    text(ready, "post.md", TEXT_CASES["comm-claim-weaker"][0])
    shutil.rmtree(ready / "communication" / "graphical-abstract", ignore_errors=True)
    assert main(["communicate", "check", str(ready), "--json"]) == 0
    said = json.loads(capsys.readouterr().out)
    assert said["ok"] is True and said["failures"] == []
    assert [one["code"] for one in said["warnings"]] == ["comm-claim-weaker"]
    assert said["warnings"][0]["path"] == "communication/post.md"
    text(ready, "post.md", TEXT_CASES["comm-claim-stronger"][0])
    assert main(["communicate", "check", str(ready)]) == 1
    assert main(["communicate", "check", str(ready), "--only", "brief"]) == 0
    assert main(["communicate", "brief", str(ready), "--json"]) == 2


# ------------------------------------------------------------------- round 1 of #470


def test_an_anchor_opening_its_line_before_a_sentence_is_that_sentences() -> None:
    """Finding 1: as docs/communicate.md writes it, a comment opening a line is the anchor
    of the sentence after it on that line; one after a stop on the stop's line is the
    sentence's before."""
    read = texts.read("A was associated [](#brief:f.1).\n<!-- brief: l.1 --> B caused it.")
    assert [s.anchors for s in read.sentences] == [("f.1",), ("l.1",)]
    read = texts.read("A was associated. [](#brief:f.1)\nB caused it.")
    assert [s.anchors for s in read.sentences] == [("f.1",), ()]


@pytest.mark.parametrize(
    ("before", "code"),
    [
        # Finding 2: a mention and a hashtag are no citation and no number.
        ("With @alice.bsky.social and #covid19 in mind: ", "comm-fact-not-in-source"),
        ("With @alice.bsky.social and #covid19 in mind: ", "comm-number-unbound"),
        # Finding 3: "published" said of other work.
        # Words never fail now (Basile, 2026-10-29), so their warning is what is held.
        ("Previously published studies differ. ", "comm-status-words"),
        ("Published reports differ. ", "comm-status-words"),
        ("See https://example.org/published/1 too. ", "comm-status-words"),
        # Finding 4: a thread's counter.
        ("1/3 " + chr(0x1F9F5) + " ", "comm-number-unbound"),
        ("1/3 ", "comm-claim-unanchored"),
    ],
)
def test_what_a_post_holds_and_the_paper_does_not_is_no_fault(
    ready: Path, before: str, code: str
) -> None:
    text(ready, "post.md", before + CLEAN)
    assert code not in codes(ready, "texts")


def test_a_counter_at_the_end_of_a_post_is_no_number_and_a_fraction_is_one(ready: Path) -> None:
    text(ready, "post.md", CLEAN + " 2/3")
    assert codes(ready, "texts", FAIL) == set()
    text(ready, "post.md", CLEAN + " It was 3/4")
    assert "comm-number-unbound" in codes(ready, "texts", FAIL)


def test_this_paper_said_published_warns_and_its_url_linked_fails(ready: Path) -> None:
    """Basile, 2026-10-29: the paper's own DOI or URL linked is the exact signal, and fails;
    words that read as this paper being out only warn, read broadly."""
    with (ready / "paper.yaml").open("a", encoding="utf-8", newline="\n") as handle:
        handle.write("publication:\n  status: accepted\n  url: https://journal.example/a/1\n")
    text(ready, "post.md", "Read it at https://journal.example/a/1 now. " + CLEAN)
    assert "comm-status-ahead" in codes(ready, "texts", FAIL)
    for said in ("Our study is published today. ", "This paper has been published. ",
                 "The present article is now out. ",
                 # The fix-only round's: an adverb in the verb, a trial, "out!", a headline.
                 "Our study has now been published in JAMA. ", "This trial is now published. ",
                 "Our new paper is out! ", "Published today, our study shows more. ",
                 "Published: hepatic injury and example-drug. ", "Now published in X. ",
                 "Just published! ", chr(0x1F389) + " Out now! ", "**Out today.** ",
                 "Published in X this week. "):  # fmt: skip
        text(ready, "post.md", said + CLEAN)
        told = found(ready, "texts")
        assert ("comm-status-words", WARN) in told, said
        assert "comm-status-ahead" not in {code for code, _ in told}, said
    for said in ("Our study will be published soon. ", "Published reports differ. ",
                 "Previously published studies differ. ", "Out of the sites, none. ",
                 # Round 2 of #470: other work, and a negation.
                 "Our findings agree with published reports. ",
                 "We published the protocol in 2024. ", "Our study is not yet published. ",
                 "Published in 2021, the ABC trial found more. ",
                 "This work is out of scope. "):  # fmt: skip
        text(ready, "post.md", said + CLEAN)
        assert not {"comm-status-ahead", "comm-status-words"} & codes(ready, "texts"), said


def test_a_thread_is_parted_at_a_rule_after_a_blank_line_and_not_at_an_underline() -> None:
    """Finding 11."""
    assert len(texts.read("Title\n---\nA post.\n").posts) == 1
    assert len(texts.read("A post.\n\n---\n\nAnother.\n").posts) == 2
    assert len(texts.read("A post.\n\n***\n\nStill it.\n").posts) == 1


def test_a_drawn_line_left_without_its_negation_claims_more_than_its_statement(
    ready: Path,
) -> None:
    """Finding 5: each line is in its statement, and the lines left draw a claim the paper
    does not make."""
    concept = _drawn(ready)
    drawn = concept.read_text(encoding="utf-8")
    lines = re.findall(r'\s*<text[^>]*data-statement="conclusion\.2"[^>]*>[^<]*</text>', drawn)
    holding = [line for line in lines if "cannot" in line]
    assert holding and not any("cannot" in line and " not " in line for line in lines)
    concept.write_text(drawn.replace(holding[0], ""), encoding="utf-8")
    told = found(ready, "graphical-abstract")
    assert ("comm-claim-stronger", FAIL) in told
    assert "comm-ga-text-not-in-statement" not in {code for code, _ in told}


def test_a_heading_line_is_no_statement(project: Path) -> None:
    """Finding 6: a heading over the limitations, and one over the abstract's conclusion."""
    paper = project / "manuscript" / "main.md"
    written = paper.read_text(encoding="utf-8")
    written = written.replace("**Conclusions.** ", "### Conclusions\n\n").replace(
        "Several limitations follow", "## Limitations\n\nSeveral limitations follow")
    paper.write_text(written, encoding="utf-8")
    enable(project)
    assert main(["communicate", "brief", str(project)]) == 0
    document = yaml.safe_load(brief_file(project).read_text(encoding="utf-8"))
    said = [one["text"] for part in brief_module.SECTIONS for one in document.get(part, [])]
    assert not [one for one in said if one.lstrip().startswith("#")], said
    assert document["limitations"][0]["text"] == "Several limitations follow from the design."
    assert document["conclusion"][0]["text"].startswith("Reporting of hepatic injury")


def test_a_label_this_does_not_know_ends_the_conclusion(project: Path) -> None:
    """Finding 7: a trial's registration and the funding after the conclusion are neither
    conclusion nor result."""
    paper = project / "manuscript" / "main.md"
    written = paper.read_text(encoding="utf-8")
    added = ("cannot establish risk.\n**Funding.** None was received.\n"
             "Trial Registration ClinicalTrials.gov Identifier: NCT01234567.\n")  # fmt: skip
    paper.write_text(written.replace("cannot establish risk.\n", added, 1), encoding="utf-8")
    enable(project)
    assert main(["communicate", "brief", str(project)]) == 0
    document = yaml.safe_load(brief_file(project).read_text(encoding="utf-8"))
    assert [one["id"] for one in document["conclusion"]] == ["conclusion.1", "conclusion.2"]
    assert brief_module.opening("**Results**. Of 4000 reports")[1] == "results"


_ROR = "The reporting odds ratio was {{results.ror.point}}"
_CASES = "hepatic injury with example-drug. The reporting odds ratio"


@pytest.mark.parametrize(
    ("old", "new", "ror_found", "concluded"),
    [
        # Up to five words before a colon, opening with a capital, end the Results.
        (_CASES, "hepatic injury with example-drug.\nMain point: reports were frequent.\n"
                 "The reporting odds ratio", False, True),
        # The other side: a sentence opening with an article is no label.
        (_CASES, "hepatic injury with example-drug.\nThe main point: reports were frequent.\n"
                 "The reporting odds ratio", True, True),
        # A label with no stop or colon, and JAMA's set apart in bold: the Results run on.
        ("**Conclusions.** ", "Conclusions ", True, False),
        ("**Conclusions.** ", "**Conclusions and Relevance**\n\n", True, False),
    ],
)  # fmt: skip
def test_a_part_of_the_abstract_is_ended_by_any_label_and_by_nothing_else(
    project: Path, old: str, new: str, ror_found: bool, concluded: bool
) -> None:
    """A known gap (DESIGN.md, Known gaps, "What `communicate check` reads of a text, the
    brief and the graphical abstract"): "Main point: ..." in the Results ends them, and the
    finding after it is none; a label with no stop or colon, or JAMA's "**Conclusions and
    Relevance**" set apart in bold, is not read, and the Results run on over the
    conclusion."""
    document = _scaffolded(project, old, new)
    texts_ = [one["text"] for one in document["findings"]]
    assert any(one.startswith(_ROR) for one in texts_) is ror_found, texts_
    assert bool(document["conclusion"]) is concluded
    if concluded:
        assert document["conclusion"][0]["text"].startswith("Reporting of hepatic injury")


def test_a_name_and_a_colon_in_an_abstract_of_no_parts_sends_its_findings_to_the_results(
    project: Path,
) -> None:
    """A known gap (DESIGN.md, Known gaps, "What `communicate check` reads of a text, the
    brief and the graphical abstract"): in an abstract with no part of its own, a sentence
    opening "Example-drug: ..." opens one, none of the results, so no sentence of the
    abstract is a finding and the findings are read from the Results section; without it,
    from the abstract. A registration opens a part only as a label."""
    paper = project / "manuscript" / "main.md"
    text_ = paper.read_text(encoding="utf-8")
    abstract = text_[text_.index("# Abstract"):text_.index("# Introduction")]
    unparted = abstract
    for label in ("**Background.** ", "**Methods.** ", "**Results.** ", "**Conclusions.** "):
        unparted = unparted.replace(label, "")
    named = unparted.replace("The reporting odds ratio", "Example-drug: the reporting odds ratio")
    document = _scaffolded(project, abstract, named)
    assert [one["text"][:24] for one in document["findings"]] == [
        "The database contained {", "Hepatic injury was repor", "Reporting of hepatic inj",
        "The signal criterion def", "Adjusted for age group a"]
    document = _scaffolded(project, named, unparted)
    assert [one["text"][:24] for one in document["findings"]] == [
        "Disproportionality analy", "Of {{results.cohort.n_re", "The reporting odds ratio"]
    said = "Example-drug: the reporting odds ratio was high."
    at, part = brief_module.opening(said)
    assert (said[at:], part) == ("the reporting odds ratio was high.", "other")
    assert brief_module.opening("The finding: it was high.") == (0, None)
    # A known part's name, and words in emphasis with no colon, are labels too.
    assert brief_module.opening("Results: it was high.")[1] == "results"
    assert brief_module.opening("*Main point.* It was high.")[1] == "other"
    assert brief_module.opening("Trial registration: NCT01234567.")[1] == "other"
    assert brief_module.opening("Registration of the trial was done late.")[1] is None


def test_an_abstract_whose_parts_no_label_names_has_every_bound_sentence_for_a_finding(
    project: Path,
) -> None:
    """A known gap (DESIGN.md, Known gaps, "What `communicate check` reads of a text, the
    brief and the graphical abstract"): an abstract that names its parts by no heading and
    no label the scaffold reads has its findings read from every sentence of it that binds
    a value, the Methods' among them; labelled, from its Results alone."""
    paper = project / "manuscript" / "main.md"
    text_ = paper.read_text(encoding="utf-8")
    abstract = text_[text_.index("# Abstract"):text_.index("# Introduction")]
    unnamed = abstract
    for label in ("Background", "Methods", "Results", "Conclusions"):
        unnamed = unnamed.replace(f"**{label}.** ", f"**{label}** ")
    document = _scaffolded(project, abstract, unnamed)
    assert [one["text"][:24] for one in document["findings"]] == [
        "**Methods** Disproportio", "**Results** Of {{results", "The reporting odds ratio"]
    document = _scaffolded(project, unnamed, abstract)
    assert [one["text"][:24] for one in document["findings"]] == [
        "Of {{results.cohort.n_re", "The reporting odds ratio"]


def test_a_latex_manuscript_s_statements_are_quoted_from_its_printed_view(
    project: Path,
) -> None:
    """A known gap (DESIGN.md, Known gaps, "What `communicate check` reads of a text, the
    brief and the graphical abstract"): a LaTeX manuscript's statements are quoted as its
    printed view gives them, and held to it, not to the `.tex` as typed."""
    folder = project / "manuscript"
    for path in folder.rglob("*.md"):
        path.unlink()
    (folder / "main.tex").write_text(
        "\\documentclass{article}\n\\begin{document}\n\\begin{abstract}\n\\textbf{Results.} "
        "Of \\mg{results.cohort.n_reports} reports, it was \\emph{high}.\n\\end{abstract}\n"
        "\\section{Introduction}\nx\n\\section{Results}\nIt was so.\n\\end{document}\n",
        encoding="utf-8",
    )
    enable(project)
    assert main(["communicate", "brief", str(project)]) == 0
    document = yaml.safe_load(brief_file(project).read_text(encoding="utf-8"))
    said = "Of {{results.cohort.n_reports}} reports, it was high."
    assert [(one["text"], one["from"]) for one in document["findings"]] == [
        (said, {"file": "manuscript/main.tex", "quote": said})]
    assert "brief-quote-not-in-source" not in codes(project, "brief")


def test_a_quote_cut_from_inside_a_sentence_fails(ready: Path) -> None:
    """Finding 8: "cannot establish risk" of "Disproportionality is not incidence and cannot
    establish risk." is no sentence of the paper."""
    def cut(document: dict) -> None:
        document["conclusion"][1]["from"]["quote"] = "cannot establish risk."
        document["conclusion"][1]["text"] = "cannot establish risk."

    edit_brief(ready, cut)
    assert "brief-quote-not-in-source" in codes(ready, "brief", FAIL)

    def two(document: dict) -> None:
        both = ("Reporting of hepatic injury is disproportionate for example-drug in these "
                "synthetic data. Disproportionality is not incidence and cannot establish risk.")
        source = {"file": "manuscript/main.md", "quote": both}
        document["conclusion"] = [{"id": "conclusion.1", "text": both, "from": source}]

    edit_brief(ready, two)
    assert "brief-quote-not-in-source" not in codes(ready, "brief")


def _scaffolded(project: Path, old: str, new: str) -> dict:
    paper = project / "manuscript" / "main.md"
    written = paper.read_text(encoding="utf-8")
    assert written.count(old) == 1, old
    paper.write_text(written.replace(old, new), encoding="utf-8")
    enable(project)
    assert main(["communicate", "brief", str(project), "--force"]) == 0
    return yaml.safe_load(brief_file(project).read_text(encoding="utf-8"))


_LIMITS = "Several limitations follow from the design."


def test_the_limitations_are_a_limitations_sections_and_nothing_else(project: Path) -> None:
    """Round 2 of #470, finding 3: a section headed for the limitations, and of it the
    first paragraph whose own sentences say so. A sentence of the Introduction that says
    the word is none of them."""
    document = _scaffolded(project, "This analysis asks whether", "Earlier studies had "
                           "limitations of their own.\n\nThis analysis asks whether")  # fmt: skip
    assert [one["text"] for one in document["limitations"]][:1] == [_LIMITS]
    assert not [one for one in document["limitations"] if "Earlier studies" in one["text"]]
    strengths = ("### 4.2 Strengths and limitations\n\nThe data are complete for every "
                 "report.\n\n- " + _LIMITS)  # fmt: skip
    document = _scaffolded(project, _LIMITS, strengths)
    said = [(one["text"], one["from"]["quote"]) for one in document["limitations"]]
    assert said[0] == (_LIMITS, _LIMITS), said
    assert "brief-quote-not-in-source" not in codes(project, "brief")


@pytest.mark.parametrize("heading", [
    "", "## Strengths and limitations of this study", "## Limitations of the study",
    "## Limitations", "### 4.3 Study limitations", "## Limitations and strengths.",
    "## Strengths and Limitations of the Study:",
])  # fmt: skip
def test_limitations_under_a_heading_of_the_list_or_opening_a_discussion_s_paragraph_are_taken(
    project: Path, heading: str
) -> None:
    """F13 of the Known-gaps triage (Basile, 2026-12-11): the limitations were taken only
    under "Limitations" or "Strengths and limitations", so the example's, in its Discussion
    under no heading, BMJ Open's "Strengths and limitations of this study" and "Limitations
    of the study" left the brief without any. The headings are a closed list, each alone or
    with "of this study" or "of the study"; with none of them, the first paragraph of the
    Discussion that opens on a sentence saying "limitation" is taken."""
    over = heading + "\n\n" if heading else ""
    document = _scaffolded(project, "Several limitations follow",
                           over + "Several limitations follow")  # fmt: skip
    said = [one["text"] for one in document["limitations"]]
    assert said[0] == _LIMITS and len(said) == 4, said
    assert "brief-quote-not-in-source" not in codes(project, "brief")


@pytest.mark.parametrize(("old", "new"), [
    # The word is not in the sentence the Discussion's paragraph opens on.
    ("Several limitations follow from the design. Spontaneous reports are subject to "
     "notoriety\nbias, and the denominator is unknown.",
     "Spontaneous reports are subject to notoriety\nbias, and the denominator is unknown. "
     "Several limitations follow from the design."),
    # A heading that is not of the list, outside the Discussion.
    ("Several limitations follow", "# Limitations of earlier work\n\nSeveral limitations follow"),
], ids=["not-the-opening-sentence", "another-heading-outside-the-discussion"])  # fmt: skip
def test_limitations_that_open_no_paragraph_of_the_discussion_leave_the_brief_without_any(
    project: Path, old: str, new: str
) -> None:
    """A known gap (DESIGN.md, Known gaps, "What `communicate check` reads of a text, the
    brief and the graphical abstract"): limitations a paragraph of the Discussion does not
    open on, or under a heading that is not of the list and not in the Discussion, are none
    of the brief's; a press release, a plain-language summary and a pitch then fail
    `comm-limitation-dropped` until one is written in."""
    document = _scaffolded(project, old, new)
    assert document["limitations"] == []
    mark_primary(project)
    for channel in ("press-release", "plain-language-summary", "pitch"):
        text(project, "post.md", CLEAN, f"channel: {channel}")
        assert ("comm-limitation-dropped", FAIL) in found(project, "texts"), channel

    def written_in(document: dict) -> None:
        document["limitations"] = [{"id": "limitations.1", "text": _LIMITS,
                                    "from": {"file": "manuscript/main.md", "quote": _LIMITS}}]

    edit_brief(project, written_in)
    text(project, "post.md", f"{CLEAN} {_LIMITS} [](#brief:limitations.1)",
         "channel: press-release")  # fmt: skip
    assert "comm-limitation-dropped" not in codes(project, "texts")


def test_a_numbered_heading_is_no_statement(project: Path) -> None:
    """Round 2 of #470, finding 2: "## 4. Limitations" is cut after "4.", and its
    "Limitations" is no sentence."""
    document = _scaffolded(project, _LIMITS, f"## 4. Limitations\n\n{_LIMITS}")
    said = [one["text"] for part in brief_module.SECTIONS for one in document.get(part, [])]
    assert "Limitations" not in said and "4." not in said
    assert document["limitations"][0]["text"] == _LIMITS
    assert brief_module.on_heading_line("x\n## 5. Conclusions\ny", 6)


def test_a_sentence_run_on_under_its_heading_keeps_what_follows_the_heading() -> None:
    """The fix-only round of #470: "## Limitations" with the paragraph on the next line, no
    blank line between, keeps the paragraph."""
    text_ = "## Limitations\n" + _LIMITS
    assert brief_module.past_headings(text_, 0, len(text_)) == len("## Limitations\n")


def test_a_paragraph_run_on_under_a_limitations_heading_is_the_limitation(
    project: Path,
) -> None:
    document = _scaffolded(project, _LIMITS, "## Limitations\n" + _LIMITS)
    assert [one["text"] for one in document["limitations"]][:1] == [_LIMITS]


def test_a_statement_is_drawn_as_printed_without_its_markup() -> None:
    """Finding 13 of round 1, and 13 and 14 of round 2: a bracketed citation, a list's
    marker and emphasis are not drawn, and a pointer is the number the build gives it; a
    narrative citation and a LaTeX cross-reference are not drawn at all."""
    shown = {"ref.table.t": svg.Shown("Table 2"), "results.r": _Shown("1.85")}
    said = svg.printed("- Use was *linked* [@smith2020] to _it_ ({{ref.table.t}}), "
                       "{{results.r}}.", shown)  # fmt: skip
    assert said == "Use was linked to it (Table 2), 1.85."
    brief = Brief(Path("b.yaml"), (
        Statement("question.1", "question", "> Is it? See {{num.table.t}}.", "f", "q"),
        Statement("findings.1", "findings", "It was {{results.r}} [@smith2020].", "f", "q",
                  ("results.r",), True),
    ))  # fmt: skip
    alt = svg.alt_text(brief, templates.TEMPLATES["rct"], {"num.table.t": svg.Shown("2")})
    assert alt == ("Graphical abstract. The trial: Is it? See 2. The result: It was "
                   "{{results.r}}.\n")  # fmt: skip
    assert svg.not_drawn("As @smith2020 showed, it was so.")
    assert svg.not_drawn("See Figure " + chr(0xE000) + ".")
    assert not svg.not_drawn("It was so [@smith2020] at alice@example.org.")


def test_a_statement_the_picture_cannot_print_is_not_drawn(ready: Path) -> None:
    def narrative(document: dict) -> None:
        document["conclusion"][0]["text"] = "As @fictionalClassSignal2019 found, it is so."

    edit_brief(ready, narrative)
    assert main(["communicate", "graphical-abstract", str(ready)]) == 2


def test_the_graphical_abstract_refuses_a_narrative_citation_naming_the_statement(
    ready: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A known gap (DESIGN.md, Known gaps, "What `communicate check` reads of a text, the
    brief and the graphical abstract"): a statement that holds a narrative citation is not
    drawn, and `communicate graphical-abstract` refuses, naming it, until its text is
    shortened; a bracketed one is drawn without it."""
    def narrative(document: dict) -> None:
        document["conclusion"][0]["text"] = "As @fictionalClassSignal2019 found, it is so."

    saved = brief_file(ready).read_bytes()
    edit_brief(ready, narrative)
    capsys.readouterr()
    assert main(["communicate", "graphical-abstract", str(ready)]) == 2
    assert capsys.readouterr().err.startswith(
        "manuscript-guard: the graphical abstract does not draw what it cannot print as the "
        "build does: conclusion.1: it cites a work in the sentence, @key,")
    brief_file(ready).write_bytes(saved)

    def bracketed(document: dict) -> None:
        document["conclusion"][0]["text"] = "It is so [@fictionalClassSignal2019]."

    edit_brief(ready, bracketed)
    assert main(["communicate", "graphical-abstract", str(ready)]) != 2
    # A LaTeX cross-reference, which the printed view marks, is not drawn either.
    assert svg.not_drawn("See Figure " + chr(0xE000) + ".")


def test_an_allow_entry_copied_with_its_anchor_matches(ready: Path) -> None:
    """Round 2 of #470, finding 8."""
    body, _front, _severity = TEXT_CASES["comm-claim-stronger"]
    text(ready, "post.md", body, _allowing(_STRONGER + " [](#brief:findings.2)."))
    assert ("comm-claim-stronger", INFO) in found(ready, "texts")


def test_a_mention_has_a_domain_and_a_bare_key_is_a_citation(ready: Path) -> None:
    """Round 2 of #470, finding 6."""
    tail = " the reporting odds ratio was {{results.ror.point}} [](#brief:findings.2)."
    text(ready, "post.md", "With @alice@example.social and @alice.bsky.social," + tail)
    assert "comm-fact-not-in-source" not in codes(ready, "texts")
    text(ready, "post.md", "As @fictionalClassSignal2019 found," + tail)
    assert "comm-fact-not-in-source" in codes(ready, "texts", FAIL)


def test_a_link_is_the_papers_url_whole_or_up_to_a_path(ready: Path) -> None:
    """Round 2 of #470, finding 5."""
    with (ready / "paper.yaml").open("a", encoding="utf-8", newline="\n") as handle:
        handle.write("publication:\n  status: accepted\n  url: https://journal.example/a/1\n")
    text(ready, "post.md", "See https://journal.example/a/10 too. " + CLEAN)
    assert "comm-status-ahead" not in codes(ready, "texts")
    for link in ("https://journal.example/a/1/", "https://journal.example/a/1?x=2",
                 "https://journal.example/a/1#s", "http://journal.example/a/1",
                 "https://www.journal.example/a/1", "<https://journal.example/a/1>"):  # fmt: skip
        text(ready, "post.md", f"See {link} too. " + CLEAN)
        assert "comm-status-ahead" in codes(ready, "texts", FAIL), link


def test_a_funding_or_registration_ends_a_part_only_as_a_label() -> None:
    """Round 2 of #470, finding 10."""
    assert brief_module.opening("Funding: none.")[1] == "other"
    assert brief_module.opening("**Data sharing.** Open.")[1] == "other"
    assert brief_module.opening("Registration of the trial was done late.")[1] is None
    assert brief_module.opening("- Item one.")[0] == 2
