"""`tools/reading.py`, which scores what `audit` reads of a PDF against the publisher's XML.

Everything here is made up: a few articles' XML, a PDF's text as pdftotext would write it,
and what a build's audit read, written in `tmp_path`. No real paper is in the repository; the
probe alone is tried on a PDF, which the package's own writer makes, where pdftotext is there.
"""

from __future__ import annotations

import collections
import hashlib
import importlib.util
import json
import shutil
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
TOOLS = REPO / "tools"


def _load(name: str):
    if name in sys.modules:
        return sys.modules[name]
    sys.path.insert(0, str(TOOLS))
    spec = importlib.util.spec_from_file_location(name, TOOLS / f"{name}.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module  # dataclasses look their module up there
    spec.loader.exec_module(module)
    return module


key_ = _load("reading_key")
printed_ = _load("reading_printed")
score_ = _load("reading_score")
report_ = _load("reading_report")
tool = _load("reading")

DOCTYPE = ('<!DOCTYPE article PUBLIC "-//NLM//DTD JATS (Z39.96) Journal Archiving and '
           'Interchange DTD v1.3 20210610//EN" "https://example.org/never-fetched.dtd">')


def ref(rid: str, label: str, surname: str, title: str, source: str, year: str, volume: str,
        page: str, doi: str = "", pmid: str = "") -> str:  # fmt: skip
    ids = (f'<pub-id pub-id-type="doi">{doi}</pub-id>' if doi else "") + (
        f'<pub-id pub-id-type="pmid">{pmid}</pub-id>' if pmid else "")
    return (f'<ref id="{rid}"><label>{label}</label><element-citation publication-type="journal">'
            f'<person-group><name><surname>{surname}</surname><given-names>A</given-names>'
            f'</name></person-group><article-title>{title}</article-title><source>{source}'
            f'</source><year>{year}</year><volume>{volume}</volume><fpage>{page}</fpage>{ids}'
            "</element-citation></ref>")  # fmt: skip


REFS = [
    ("r1", "1", "Smith", "Walking speed and frailty in older adults", "J Aging", "2019", "12",
     "101", "10.1000/jag.2019.101", "31000001"),
    ("r2", "2", "Lee", "Grip strength predicts falls in a cohort", "Age Ageing", "2020", "49",
     "55", "10.1093/ageing/afz055", "32000002"),
    ("r3", "3", "Okafor", "Sleep duration and cognitive decline", "Sleep Med", "2018", "7", "310",
     "", ""),
]


ABSTRACT = ("<abstract><title>Abstract</title><sec><title>Background</title><p>x</p></sec>"
            "</abstract>")


def article(body: str = "", refs: list | None = None, back: str = "", extra: str = "",
            abstract: str = ABSTRACT, meta: str = "") -> bytes:  # fmt: skip
    listed = "".join(ref(*one) for one in (REFS if refs is None else refs))
    return (f'<?xml version="1.0" encoding="UTF-8"?>\n{DOCTYPE}\n'
            '<article xmlns:xlink="http://www.w3.org/1999/xlink" article-type="research-article"'
            ' xml:lang="en"><front><journal-meta><journal-title-group><journal-title>Journal of '
            "Examples</journal-title></journal-title-group><publisher><publisher-name>Example "
            "Press</publisher-name></publisher></journal-meta><article-meta><pub-date><year>2021"
            f"</year></pub-date>{abstract}{meta}</article-meta></front>"
            f"<body>{body}</body><back>{back}<ref-list><title>References</title>{listed}"
            f"</ref-list></back>{extra}</article>").encode()  # fmt: skip


BODY = ('<sec><title>Introduction</title><p>Frailty matters [<xref ref-type="bibr" rid="r1">1'
        '</xref>&#x2013;<xref ref-type="bibr" rid="r3">3</xref>].</p></sec>'
        '<sec><title>Methods</title><sec><title>Participants</title><p>See Table 1.</p>'
        '<table-wrap id="t1"><label>Table 1</label><caption><p>x</p></caption></table-wrap>'
        '<fig id="f1"><label>Fig. 1.</label><caption><p>x</p></caption></fig>'
        '<fig id="fs1"><label>Figure S1</label></fig></sec></sec>'
        '<sec><title>Results</title><p>x</p></sec>')


# --- the key ---------------------------------------------------------------------------


def test_the_key_reads_entries_headings_displays_and_citations():
    key = key_.key_of(article(BODY, back="<ack><title>Acknowledgements</title><p>x</p></ack>"))
    assert (key.journal, key.publisher, key.year) == ("Journal of Examples", "Example Press",
                                                       "2021")  # fmt: skip
    assert [(one.number, one.surname, one.doi, one.pmid) for one in key.references] == [
        (1, "Smith", "10.1000/jag.2019.101", "31000001"),
        (2, "Lee", "10.1093/ageing/afz055", "32000002"), (3, "Okafor", "", "")]
    assert key.references[0].title == "Walking speed and frailty in older adults"
    assert key.references[2].first_page == "310"
    assert [(one.title, one.depth) for one in key.headings] == [
        ("Abstract", 1), ("Background", 2), ("Introduction", 1), ("Methods", 1),
        ("Participants", 2), ("Results", 1), ("Acknowledgements", 1), ("References", 1)]
    # "Figure S1" is the supplement's.
    assert key.displays == (("table", 1), ("figure", 1))
    # "1-3" cites 2 as well.
    assert key.cited == frozenset({1, 2, 3})
    assert key.cites == "bracketed"


def test_the_key_reads_wiley_s_citations_by_name_and_a_raised_one():
    wiley = ('<p>As shown (Smith, <xref ref-type="ref" rid="c1">2019</xref>; Lee, '
             '<xref ref-type="ref" rid="c2">2020</xref>).</p>')
    refs = [(rid.replace("r", "b"), "", *rest) for rid, _label, *rest in REFS[:2]]
    xml = article(wiley, refs).replace(b'<element-citation publication-type="journal">',
                                       b'<element-citation publication-type="journal" id="cX">')
    xml = xml.replace(b'id="cX"', b'id="c1"', 1).replace(b'id="cX"', b'id="c2"', 1)
    key = key_.key_of(xml)
    assert key.cited == frozenset({1, 2}) and key.cites == "by name"
    assert [one.number for one in key.references] == [None, None]
    raised = '<p>Frailty<sup><xref ref-type="bibr" rid="r2">2</xref></sup>.</p>'
    assert key_.key_of(article(raised)).cites == "raised"


def test_the_key_takes_a_mixed_citation_s_wording_and_an_ext_link_s_doi():
    mixed = ('<ref id="m1"><label>4.</label><mixed-citation publication-type="other">World '
             'Health Organization. Global report on falls prevention in older age. Geneva: WHO; '
             '2007. <ext-link ext-link-type="uri" xlink:href="https://doi.org/10.5555/WHO.2007">'
             "link</ext-link></mixed-citation></ref>")
    xml = article().replace(b"</ref-list>", mixed.encode() + b"</ref-list>")
    found = key_.key_of(xml).references[-1]
    assert found.title == "" and found.doi == "10.5555/who.2007"
    assert found.said.startswith("World Health Organization. Global report")


def test_the_key_leaves_out_a_sub_article_s_entries_and_headings():
    other = ref("s1", "1", "Nobody", "Not this one at all", "X", "2000", "1", "1")
    sub = ('<sub-article article-type="reply"><body><sec><title>Reply</title></sec></body>'
           f"<back><ref-list>{other}</ref-list></back></sub-article>")
    key = key_.key_of(article(BODY, extra=sub))
    assert len(key.references) == 3
    assert "Reply" not in {one.title for one in key.headings}


@pytest.mark.parametrize("xml", [
    b'<!DOCTYPE article [<!ENTITY a "aaaaaaaa">]><article>&a;</article>',
    b'<!DOCTYPE article [<!ELEMENT article ANY>]><article/>',
    b'<!DOCTYPE article SYSTEM "https://example.org/x.dtd"><article>&undefined;</article>',
    b'<!DOCTYPE article [<!ENTITY % p SYSTEM "file:///etc/passwd"> %p;]><article/>',
])
def test_the_key_refuses_an_entity_and_an_internal_subset(xml):
    with pytest.raises(key_.UnreadableKey):
        key_.key_of(xml)


def test_the_key_fetches_nothing_an_external_dtd_names(monkeypatch):
    import urllib.request

    monkeypatch.setattr(urllib.request, "urlopen", lambda *a, **k: pytest.fail("fetched"))
    assert key_.key_of(article()).references


def test_the_key_holds_the_abstract_the_text_and_what_is_not_the_text():
    abstract = ("<abstract><title>Abstract</title><p>Frailty is <italic>common</italic> in old "
                'age.</p></abstract><abstract abstract-type="graphical"><p>A drawing of it.</p>'
                "</abstract>")
    meta = ("<contrib-group><contrib><name><surname>Smith</surname><given-names>Ann"
            "</given-names></name></contrib></contrib-group>"
            '<author-notes><corresp>Write to A. Smith.</corresp><fn fn-type="COI-statement"><p>'
            'None declared.</p></fn><fn fn-type="edited-by"><p>Edited by B. Jones.</p></fn>'
            "</author-notes><permissions><license><p>Licensed under CC BY.</p></license>"
            "</permissions>")
    body = ("<sec><title>Introduction</title><p>Frailty matters.</p><boxed-text><p>Key points: "
            "what this adds.</p></boxed-text></sec>")
    extra = ("<floats-group><table-wrap><label>Table 1</label><caption><p>Cohort</p></caption>"
             "</table-wrap></floats-group><sub-article><body><p>Decision letter.</p></body>"
             "</sub-article>")
    key = key_.key_of(article(body, back="<ack><title>Acknowledgements</title><p>Thanks.</p>"
                              "</ack>", extra=extra, abstract=abstract, meta=meta))
    assert key.abstract == "Abstract Frailty is common in old age."
    # The box, the reference list and the decision letter are not the text.
    assert key.text == ("Abstract Frailty is common in old age. Introduction Frailty matters. "
                        "Acknowledgements Thanks. Table 1 Cohort")
    # An author's name as a page prints it.
    assert key.front == ("Journal of Examples Example Press 2021 A drawing of it. Ann Smith "
                         "Write to A. Smith. Edited by B. Jones. Licensed under CC BY.")
    assert key.statements == "None declared."
    assert key.boxes == "Key points: what this adds."
    assert key.apart == "Decision letter."
    assert key.listed.startswith("References 1 Smith A Walking speed and frailty")


def test_an_address_for_correspondence_set_as_a_note_is_front_matter():
    meta = ('<author-notes><fn fn-type="corresp"><p>Write to A. Smith.</p></fn>'
            '<fn fn-type="con"><p>Both wrote it.</p></fn></author-notes>')
    key = key_.key_of(article(meta=meta))
    assert "Write to A. Smith." in key.front and "Smith" not in key.statements
    assert key.statements == "Both wrote it."


def test_three_words_in_a_row_are_held_and_a_run_of_words_not_held_is_found():
    grams = key_.shingles(key_.tokens("frailty is common in old age"))
    said = key_.tokens("so frailty is common in old age said the paper")
    assert key_.held(said, grams) == [False, True, True, True, True, True, True, False, False,
                                      False]  # fmt: skip
    assert key_.runs(key_.held(said, grams), 3) == [(7, 10)]
    # Fewer words than three are held where all of them stand so.
    assert key_.held(["old", "age"], grams) == [True, True]
    assert key_.held(["age", "old"], grams) == [False, False]


def test_the_key_refuses_what_is_no_article():
    with pytest.raises(key_.UnreadableKey, match="no article"):
        key_.key_of(b"<book/>")
    with pytest.raises(key_.UnreadableKey, match="malformed"):
        key_.key_of(b"<article><p></article>")


# --- what the PDF prints ----------------------------------------------------------------

#: A PDF's reference list as pdftotext writes it: a running head on each page, a title
#: broken at a hyphen, entry 2's DOI and every PMID left out, entry 3 untitled in the XML's
#: words but printed.
PAGES = [
    "Journal of Examples 2021\nIntroduction\nFrailty matters [1-3].\nTable 1 Participants\n"
    "Fig. 1 Flow of participants\nx\n",
    "Journal of Examples 2021\nReferences\n1. Smith A, Jones B. Walking speed and frailty in\n"
    "older adults. J Aging 2019;12:101-9. doi:10.1000/jag.2019.101\n2. Lee A. Grip strength "
    "pre-\ndicts falls in a cohort. Age Ageing 2020;49:55-60.\n",
    "Journal of Examples 2021\n3. Okafor A. Sleep duration and cognitive decline. Sleep Med "
    "2018;7:310-5.\nx\n",
]
TEXT = "\f".join(PAGES)
#: An Abstract, a body with a box, and a licence, and the page that prints the Abstract.
PROSE_ABSTRACT = ("<abstract><title>Abstract</title><p>Frailty is common in old age and predicts "
                  "falls, disability and death in cohorts of older adults.</p></abstract>")
PROSE_BODY = ("<sec><title>Introduction</title><p>Walking speed is a simple measure of frailty "
              "that clinics can take in a minute.</p></sec><sec><title>Methods</title><p>We "
              "followed two thousand adults for ten years in three towns.</p><boxed-text><p>Key "
              "points: walking speed predicts falls in older adults living at home.</p>"
              "</boxed-text></sec>")
PROSE_META = ("<permissions><license><p>This is an open access article under the terms of the "
              "Creative Commons licence.</p></license></permissions>")
ABSTRACT_PAGE = ("A made-up paper\nAbstract\nFrailty is common in old age and predicts falls, "
                 "disability and death in co-\nhorts of older adults.\n")


def test_an_abstract_is_printed_where_half_its_words_stand_in_the_pdf_s_texts():
    key = key_.key_of(article(BODY, abstract=PROSE_ABSTRACT))
    assert printed_.printed(key, [printed_.text_of("one", ABSTRACT_PAGE + "\f" + TEXT)]).abstract
    assert not printed_.printed(key, [printed_.text_of("one", TEXT)]).abstract


def test_a_value_the_pdf_does_not_print_is_dropped():
    key = key_.key_of(article(BODY))
    found = printed_.printed(key, [printed_.text_of("one", TEXT)])
    values = [one.values for one in found.entries]
    assert {"title", "doi", "year", "volume", "first_page", "surname"} <= values[0]
    assert "pmid" not in values[0]
    # Its title broken at "pre-dicts" is printed; its DOI is not.
    assert "title" in values[1] and "doi" not in values[1]
    assert "title" in values[2]


def test_a_running_head_is_taken_out_and_not_read_as_a_heading():
    text = printed_.text_of("one", TEXT)
    assert "Journal of Examples 2021" not in text.said
    key = key_.key_of(article(BODY))
    found = printed_.printed(key, [text])
    assert set(found.headings) == {"introduction", "references"}
    assert found.displays == frozenset({("table", 1), ("figure", 1)})


def test_how_a_section_s_title_is_printed_is_said():
    apostrophe = "\N{RIGHT SINGLE QUOTATION MARK}"
    xml = article(BODY, back=f"<ack><title>Authors{apostrophe} contributions</title><p>x</p>"
                  "</ack>")
    key = key_.key_of(xml)
    text = "\n".join(["A B S T R A C T", "x", "1 | INTRODUCTION", "Frailty.", "Methods", "x",
                      "Results: none.", f"Authors{apostrophe}contributions", "x", ""])
    found = printed_.printed(key, [printed_.text_of("one", text)]).headings
    assert found == {"abstract": "letter-spaced", "introduction": "after a number and a bar",
                     "methods": "alone", "results": "run in",
                     "authorscontributions": "its words run together"}


def test_the_style_is_read_from_how_the_entries_are_set():
    key = key_.key_of(article(BODY))
    found = printed_.printed(key, [printed_.text_of("one", TEXT)])
    assert (found.number_form, found.order) == ("1.", "A T J Y V P")
    assert found.style == "1. A T J Y V P (J Y;V:P)"
    apa = ("References\nSmith, A. (2019). Walking speed and frailty in older adults. J Aging, "
           "12, 101-109.\nLee, A. (2020). Grip strength predicts falls in a cohort. Age Ageing, "
           "49, 55-60.\nOkafor, A. (2018). Sleep duration and cognitive decline. Sleep Med, 7, "
           "310-315.\n")
    found = printed_.printed(key, [printed_.text_of("one", apa)])
    assert (found.number_form, found.order) == ("none", "A Y T J V P")
    nature = ("References\n1.\nSmith, A. Walking speed and frailty in older adults. J Aging 12, "
              "101-109 (2019).\n2.\nLee, A. Grip strength predicts falls in a cohort. Age Ageing "
              "49, 55-60 (2020).\n3.\nOkafor, A. Sleep duration and cognitive decline. Sleep Med "
              "7, 310-315 (2018).\n")
    found = printed_.printed(key, [printed_.text_of("one", nature)])
    assert (found.number_form, found.order) == ("apart", "A T J V P Y")


def test_an_untitled_entry_is_found_by_its_author_volume_and_page():
    refs = [*REFS[:2], ("r3", "3", "Okafor", "", "Sleep Med", "2018", "7", "310", "", "")]
    key = key_.key_of(article(BODY, refs))
    found = printed_.printed(key, [printed_.text_of("one", TEXT)])
    assert found.entries[2].printed and "year" in found.entries[2].values


def test_an_entry_the_pdf_does_not_print_is_none():
    refs = [*REFS, ("r4", "4", "Absent", "A title no page of this PDF prints", "X", "2001", "3",
                    "4", "10.1000/absent", "")]
    found = printed_.printed(key_.key_of(article(BODY, refs)), [printed_.text_of("one", TEXT)])
    assert not found.entries[3].printed


# --- the score --------------------------------------------------------------------------

LIST = TEXT.split("References\n", 1)[1].replace("Journal of Examples 2021\n", "")
ENTRY_TEXTS = [
    "1. Smith A, Jones B. Walking speed and frailty in older adults. J Aging 2019;12:101-9. "
    "doi:10.1000/jag.2019.101",
    "2. Lee A. Grip strength predicts falls in a cohort. Age Ageing 2020;49:55-60.",
    "3. Okafor A. Sleep duration and cognitive decline. Sleep Med 2018;7:310-5.",
]


def entry(number: int, text: str, title: str | None, dois=(), family="", year=None) -> dict:
    return {"number": number, "text": text, "dois": list(dois), "pmids": [], "held_back": False,
            "kind": "article", "title": title, "titles": [title] if title else [],
            "family": family, "year": year}  # fmt: skip


def probe(entries: list[dict] | None = None, **reading) -> dict:
    read = {"reader": "pdftotext", "headings": ["Introduction", "References"], "placed": True,
            "list": LIST, "note": "", "style": "numbered", "untold": "",
            "entries": entries if entries is not None else [
                entry(1, ENTRY_TEXTS[0], "Walking speed and frailty in older adults",
                      ["10.1000/jag.2019.101"], "Smith", 2019),
                entry(2, ENTRY_TEXTS[1], "Grip strength predicts falls", (), "Lee", 2020),
                entry(3, ENTRY_TEXTS[2], None, (), "", None)],
            "dois": ["10.1000/jag.2019.101"], "pmids": [], "unsent": [], "cited": [1, 2, 3]}
    read.update(reading)
    return {"version": "0", "missing": [], "reference_list": read,
            "displays": {"unread": "", "legends": [["table", 1]]},
            "names": ["introduction", "methods", "results", "references"]}


def scored(the_probe: dict, refs: list | None = None) -> object:
    key = key_.key_of(article(BODY, refs))
    return score_.score("paper", key, printed_.printed(key, [printed_.text_of("one", TEXT)]),
                        the_probe)


def test_entries_told_apart_and_what_was_read_right():
    found = scored(probe())
    counts = found.counts
    assert found.list_found and found.list_whole and found.told
    assert (counts["entries"], counts["told_apart"], counts["numbered_right"]) == (3, 3, 3)
    assert (counts["dois"], counts["dois_read"], counts["dois_with_entry"]) == (1, 1, 1)
    assert counts["dropped_dois"] == 1 and counts["dropped_pmids"] == 2
    assert (counts["titles"], counts["titles_right"], counts["titles_wrong"]) == (3, 1, 1)
    assert found.causes["title read wrong: part of the title"] == 1
    assert found.causes["title not read: sorted as article, its title not found"] == 1
    # Its year and first author are scored only where its title was read.
    assert (counts["years"], counts["years_right"]) == (2, 2)
    assert (counts["headings"], counts["headings_found"]) == (2, 2)
    assert (counts["named"], counts["named_found"]) == (2, 2)
    assert (counts["displays"], counts["displays_found"]) == (2, 1)
    assert (counts["cited"], counts["cited_read"]) == (3, 3)


def test_an_entry_with_no_first_page_is_told_apart_by_its_number_author_and_year():
    refs = [*REFS[:2], ("r3", "3", "Okafor", "Sleep duration and cognitive decline", "Sleep Med",
                        "2018", "7", "", "", "")]
    # The audit's reader lost a ligature: its text holds the title otherwise than the page.
    lost = ENTRY_TEXTS[2].replace("duration", "duraon")
    the_probe = probe([entry(1, ENTRY_TEXTS[0], None), entry(2, ENTRY_TEXTS[1], None),
                       entry(3, lost, "Sleep duraon and cognitive decline")])
    found = scored(the_probe, refs)
    assert found.counts["told_apart"] == 3
    assert found.causes["title not whole in the entry's text as the audit read it"] == 1


def test_a_web_page_s_title_is_not_scored():
    xml = article(BODY).replace(b'<ref id="r3"><label>3</label><element-citation '
                                b'publication-type="journal">', b'<ref id="r3"><label>3</label>'
                                b'<element-citation publication-type="webpage">')
    key = key_.key_of(xml)
    found = score_.score("paper", key, printed_.printed(key, [printed_.text_of("one", TEXT)]),
                         probe())
    assert found.counts["titles"] == 2


def test_a_title_read_less_a_word_before_it_is_told_from_one_cut_short():
    assert score_._wrong("betaagonist", "abetaagonist").startswith("the title less a word")
    assert score_._wrong("walking", "walkingspeedandfrailty") == "part of the title"
    assert score_._wrong("jaging2019", "walkingspeed") == "other words"


def test_two_entries_read_as_one_are_not_told_apart():
    merged = entry(1, f"{ENTRY_TEXTS[0]} {ENTRY_TEXTS[1]}", None)
    found = scored(probe([merged, entry(3, ENTRY_TEXTS[2], None)]))
    assert found.counts["told_apart"] == 1
    assert found.causes["entry not told apart: merged with another"] == 2


def test_the_share_of_titles_dropped_counts_every_title_the_key_could_be_found_by():
    # Entry 4 is not printed; no entry is told apart, so no title is scored.
    refs = [*REFS, ("r4", "4", "Nakamura", "Balance training in care homes", "Gait Posture",
                    "2017", "3", "44", "", "")]
    found = scored(probe([], style="its entries not told apart"), refs)
    assert found.counts["titles"] == 0
    assert (found.counts["dropped_titles"], found.counts["key_titles"]) == (1, 4)
    shown = report_.render([found], {}, "r")
    assert "1 / 4 (25%) of its titles" in shown


def test_entries_are_numbered_as_printed_only_where_the_xml_and_the_pdf_number_them():
    unlabelled = [(rid, "", *rest) for rid, _label, *rest in REFS]
    found = scored(probe(), unlabelled)
    assert found.counts["told_apart"] == 3 and found.counts["numbered"] == 0
    assert "| Entries told apart, numbered as printed | - |" in report_.render([found], {}, "r")
    # A list the PDF prints with no number in front of its entries is not counted either.
    unnumbered = TEXT.replace("\n1. Smith", "\nSmith").replace("\n2. Lee", "\nLee").replace(
        "\n3. Okafor", "\nOkafor")
    key = key_.key_of(article(BODY))
    shown = printed_.printed(key, [printed_.text_of("one", unnumbered)])
    assert shown.number_form == "none"
    assert score_.score("paper", key, shown, probe()).counts["numbered"] == 0


def test_an_entry_the_list_cut_off_is_not_in_it_by_parts_strewn_over_others():
    # Entry 3's author, volume and first page stand in entries 1 and 2, not together.
    listed = ("1. Smith A, Jones B. Walking speed and frailty in older adults. J Aging "
              "2019;12:101-9. Erratum in: J Aging 2019;7:310.\n2. Lee A, Okafor C. Grip strength "
              "predicts falls in a cohort. Age Ageing 2020;49:55-60.\n")
    found = scored(probe(probe()["reference_list"]["entries"][:2], list=listed))
    assert found.counts["in_list"] == 2 and not found.list_whole
    # Together, as an untitled entry prints them, they are.
    together = listed + "3. Okafor A. Sleep Med 2018;7:310-5.\n"
    assert scored(probe(list=together)).counts["in_list"] == 3


def test_a_base_run_with_nothing_scored_still_has_its_column():
    found = scored(probe())
    refused = score_.Score("pmc-0", refused="the audit read nothing of it")
    shown = report_.render([found], {}, "r", base=[refused])
    assert "| What | Read | Base |" in shown
    assert "| Entries told apart | 3 / 3 (100%) | - |" in shown


def test_a_title_inside_another_s_does_not_merge_their_entries():
    refs = [*REFS[:2], ("r3", "3", "Okafor", "Walking speed", "Sleep Med", "2018", "7", "310", "",
                        "")]
    key = key_.key_of(article(BODY, refs))
    text = TEXT.replace("Sleep duration and cognitive decline", "Walking speed")
    found = score_.score("paper", key, printed_.printed(key, [printed_.text_of("one", text)]),
                         probe([entry(1, ENTRY_TEXTS[0], None),
                                entry(2, ENTRY_TEXTS[1], None),
                                entry(3, ENTRY_TEXTS[2].replace(
                                    "Sleep duration and cognitive decline", "Walking speed"),
                                    None)]))  # fmt: skip
    assert found.counts["told_apart"] == 3


def test_entries_not_told_apart_say_why_with_how_the_pdf_numbers_them():
    found = scored(probe([], style="its entries not told apart",
                         untold="its first entry carries no number, so none is told from the next"))
    assert not found.told and found.counts["told_apart"] == 0
    assert found.causes["entries not told apart: its first line holds no number (entries "
                        "numbered: 1.)"] == 1
    # Its DOI is still read, though not with an entry.
    assert found.counts["dois_read"] == 1 and found.counts["dois_with_entry"] == 0


def test_a_doi_cut_at_a_line_s_end_and_one_run_on_are_told_apart():
    cut = probe(dois=[], unsent=["10.1000/"])
    cut["reference_list"]["entries"][0]["dois"] = []
    found = scored(cut)
    assert found.causes["doi cut short at a line's end, held back"] == 1
    whole = probe(dois=[], unsent=["10.1000/jag.2019.101"])
    whole["reference_list"]["entries"][0]["dois"] = []
    assert scored(whole).causes["doi held back whole: it ends a line its entry goes on after"] == 1
    for listed, cause in (("doi:10.1000/jag.\n2019.101", "at a line's end, looked up as one "
                           "that may run on"), ("doi:10.1000/jag. 2019.101", "within its line")):
        cut = probe(dois=["10.1000/jag."], list=listed)
        cut["reference_list"]["entries"][0]["dois"] = ["10.1000/jag."]
        assert scored(cut).causes[f"doi cut short {cause}"] == 1
    run_on = probe(dois=["10.1000/jag.2019.1012"])
    run_on["reference_list"]["entries"][0]["dois"] = ["10.1000/jag.2019.1012"]
    assert scored(run_on).causes["doi run on into what follows"] == 1


def test_no_list_found_is_a_cause_and_a_paper_with_nothing_read_is_refused():
    found = scored(probe([], note="no reference list was found under a heading, so none was "
                         "counted", list=""))
    assert not found.list_found
    assert found.causes["no list: no reference list was found under a heading"] == 1
    assert scored({"reference_list": None}).refused == "the audit read nothing of it"
    unread = scored({"reference_list": {"unreadable": ["a scan"]}})
    assert unread.refused.startswith("the audit could not read it")


# --- what is read as the text -------------------------------------------------------------

#: What G14 read of a PDF, by part: the Abstract, a box and a licence read as the main text,
#: and parts it reads otherwise, which are not counted.
PROSE = [
    ["title page", "A made-up paper\nAnn Smith"],
    ["abstract", "## Abstract"],
    ["abstract", "Frailty is common in old age and predicts falls, disability and death in co-\n"
                 "horts of older adults."],
    ["undue", "Keywords: frailty, falls"],
    ["main", "# Introduction"],
    ["main", "Walking speed is a simple measure of frailty that clinics can take in a minute."],
    ["main", "Key points: walking speed predicts falls in older adults living at home."],
    ["main", "This is an open access article under the terms of the Creative Commons licence."],
    ["main", "Downloaded from the publisher's site on a later day."],
    ["running", "Journal of Examples 2021"],
    ["display", "Table 1 Cohort"],
    ["main", "We followed two thousand adults for ten years in three towns."],
    ["references", "1. Smith A, Jones B. Walking speed and frailty in older adults."],
    ["main", "2. Lee A. Grip strength predicts falls in a cohort. Age Ageing 2020;49:55-60."],
]


def prose_scored(prose: list) -> object:
    key = key_.key_of(article(PROSE_BODY, abstract=PROSE_ABSTRACT, meta=PROSE_META))
    texts = [printed_.text_of("one", ABSTRACT_PAGE + "\f" + TEXT)]
    return score_.score("paper", key, printed_.printed(key, texts), {**probe(), "prose": prose})


def test_words_read_as_the_text_that_the_xml_s_text_does_not_hold_are_counted_by_where():
    found = prose_scored(PROSE)
    counts = found.counts
    # The Abstract (18 words, its title with them), the body (1 + 15 + 11) and the four
    # stretches the XML's text does not hold (12 + 14 + 10 + 16); the title page, the
    # keywords, the running line, the table and the reference list are not read as the text,
    # and an entry read after the list is.
    assert counts["prose_words"] == 18 + 27 + 52
    assert counts["prose_apart"] == 52
    assert found.causes["read as the text: a box"] == 1
    assert found.causes["read as the text: the XML's front matter"] == 1
    assert found.causes["read as the text: nowhere in the XML"] == 1
    assert found.causes["read as the text: the XML's reference list"] == 1


def test_a_word_broken_otherwise_than_the_xml_spells_it_is_not_read_apart():
    found = prose_scored([["main", "Walking speed is a sim ple measure of frailty that clinics "
                                   "can take in a minute."]])
    assert found.counts["prose_words"] == 16 and found.counts["prose_apart"] == 0


def test_the_abstract_s_words_read_under_the_abstract():
    found = prose_scored(PROSE)
    assert (found.counts["abstract_words"], found.counts["abstract_read"]) == (18, 18)
    assert (found.counts["abstract_said"], found.counts["abstract_more"]) == (18, 0)


def test_an_abstract_that_runs_on_into_the_body_is_said():
    prose = [*PROSE[1:3], ["abstract", PROSE[5][1]], *PROSE[6:]]
    found = prose_scored(prose)
    assert (found.counts["abstract_said"], found.counts["abstract_more"]) == (33, 15)
    assert found.causes["read under the Abstract: the XML's text"] == 1


def test_an_abstract_read_as_the_main_text_is_said():
    prose = [["main", said] for _part, said in PROSE[1:3]] + PROSE[4:]
    found = prose_scored(prose)
    assert (found.counts["abstract_words"], found.counts["abstract_read"]) == (18, 0)
    assert found.causes["the Abstract's words read as the main text"] == 1


def test_an_abstract_the_pdf_does_not_print_is_not_scored():
    key = key_.key_of(article(PROSE_BODY, abstract=PROSE_ABSTRACT, meta=PROSE_META))
    found = score_.score("paper", key, printed_.printed(key, [printed_.text_of("one", TEXT)]),
                         {**probe(), "prose": PROSE[4:]})
    assert found.counts["abstract_words"] == 0
    assert not [cause for cause in found.causes if "Abstract" in cause]


def test_the_totals_give_what_is_read_as_the_text_and_under_the_abstract():
    one = score_.Score("pmc-1", counts=collections.Counter(
        prose_words=200, prose_apart=20, abstract_words=50, abstract_read=40, abstract_said=45,
        abstract_more=5))
    said = report_.render([one], {"sha": "a" * 40}, "r1")
    assert "| Words read as the text that the XML's text does not hold | 20 / 200 (10%) |" in said
    assert "| Words of the Abstract read under the Abstract | 40 / 50 (80%) |" in said
    assert ("| Words read under the Abstract that are not the Abstract's | 5 / 45 (11%) |"
            in said)
    assert "| Read apart | Abstract |" in said


#: A table of two rows, its cells as the XML tags them.
TABLE = ('<table-wrap id="t1"><label>Table 1</label><caption><p>Characteristics of the '
         "cohort</p></caption><table><thead><tr><th>Characteristic</th><th>Women, n = 120</th>"
         "</tr></thead><tbody><tr><td>Body mass index in kilograms</td><td>27.4 (25.1, 30.2)"
         "</td></tr><tr><td>Grip strength in newtons</td><td>211 (180, 246)</td></tr></tbody>"
         "</table></table-wrap>")


def tables_scored(prose: list) -> object:
    key = key_.key_of(article(PROSE_BODY + TABLE, abstract=PROSE_ABSTRACT, meta=PROSE_META))
    texts = [printed_.text_of("one", ABSTRACT_PAGE + "\f" + TEXT)]
    return score_.score("paper", key, printed_.printed(key, texts), {**probe(), "prose": prose})


def test_the_key_holds_its_tables_cells_apart_and_with_the_text():
    key = key_.key_of(article(PROSE_BODY + TABLE, abstract=PROSE_ABSTRACT))
    assert key.cells == ("Characteristic", "Women, n = 120", "Body mass index in kilograms",
                         "27.4 (25.1, 30.2)", "Grip strength in newtons", "211 (180, 246)")
    assert key.tables == ("Characteristic Women, n = 120 Body mass index in kilograms 27.4 "
                          "(25.1, 30.2) Grip strength in newtons 211 (180, 246)")
    assert key.tables in key.text
    assert "Grip strength" not in key.untabled
    assert key.untabled.endswith("Table 1 Characteristics of the cohort")


def test_words_of_a_table_read_as_the_text_are_counted():
    rows = "Body mass index in kilograms 27.4 (25.1, 30.2)\nGrip strength in newtons 211"
    text = "We followed two thousand adults for ten years in three towns."
    found = tables_scored([["main", text], ["main", rows]])
    # The sixteen words of the rows, "27 4 25 1 30 2" among them, only the table holds; the
    # text's eleven, the text less the table holds.
    assert found.counts["prose_words"] == 11 + 16
    assert found.counts["tabled_words"] == 16
    # The table's legend is the text's; a table read as a display is not counted.
    legend = tables_scored([["main", "Table 1 Characteristics of the cohort"],
                            ["display", rows]])  # fmt: skip
    assert found.counts["prose_apart"] == 0 and legend.counts["tabled_words"] == 0


def test_two_cells_read_as_one_paragraph_of_a_display_are_counted():
    joined = tables_scored([["display", "Characteristic\nBody mass index in kilograms\n"
                                        "27.4 (25.1, 30.2)"]])  # fmt: skip
    # Side by side: characteristic-body, body-mass, mass-index, index-in, in-kilograms,
    # kilograms-27, 27-4, 4-25, 25-1, 1-30, 30-2; two of them run from a cell into the next.
    assert (joined.counts["cell_pairs"], joined.counts["cells_joined"]) == (11, 2)
    apart = tables_scored([["display", "Characteristic"], ["display", "Body mass index in "
                           "kilograms"], ["display", "27.4 (25.1, 30.2)"]])  # fmt: skip
    assert (apart.counts["cell_pairs"], apart.counts["cells_joined"]) == (9, 0)


def test_the_totals_give_the_tables_read_as_the_text_and_their_cells_joined():
    one = score_.Score("pmc-1", counts=collections.Counter(
        prose_words=200, tabled_words=30, cell_pairs=40, cells_joined=10))
    said = report_.render([one], {"sha": "a" * 40}, "r1")
    assert "| Words read as the text that the XML holds only in a table | 30 / 200 (15%) |" in said
    assert "| Words of a table read in a display next to another cell's | 10 / 40 (25%) |" in said


#: A line of a maths font read wrongly, as pdftotext gives one: "|a><b|" as "jaæÆbj", "(4)"
#: as "ð4Þ".
MISREAD = ("where Ua\u00abb ; ja\u00e6\u00c6bj1jb\u00e6\u00c6aj1I \u2013 ja\u00e6\u00c6aj \u2013 "
           "jb\u00e6\u00c6bj is the unitary error \u00f04\u00de")


def test_a_character_a_maths_font_read_wrongly_gives_is_counted():
    assert score_.misread(MISREAD) == 10
    # A control character no text prints counts, a space's does not.
    assert score_.misread("28 \x05 C and 37 \x05 C\f\t") == 2
    assert score_.misread("Gu\u00f0mundsd\u00f3ttir") == 1


def test_words_read_apart_on_lines_of_a_maths_font_read_wrongly_are_said():
    found = prose_scored([["main", "We followed two thousand adults for ten years in three "
                                   "towns.\n" + MISREAD]])
    assert found.causes["read as the text: a maths font read wrongly"] == 1
    assert not found.causes["read as the text: nowhere in the XML"]
    # One such character on a line is not enough.
    one = prose_scored([["main", "where the unitary error \u00f0 exchanges two states of it"]])
    assert one.causes["read as the text: nowhere in the XML"] == 1
    assert not one.causes["read as the text: a maths font read wrongly"]


def test_words_passed_over_are_counted_with_those_the_xml_s_text_holds():
    said = ("Walking speed is a simple measure of frailty \u00f01\u00de that clinics can take in "
            "a minute.")
    found = prose_scored([["garbled", said], ["main", PROSE[7][1]]])
    assert (found.counts["garbled_held"], found.counts["garbled_words"]) == (15, 16)
    # Passed over, they are not read as the text.
    assert found.counts["prose_words"] == 14


def test_the_abstract_s_words_on_a_line_passed_over_are_said():
    prose = [["garbled", PROSE[2][1]], *PROSE[4:]]
    found = prose_scored(prose)
    assert (found.counts["abstract_words"], found.counts["abstract_read"]) == (18, 0)
    assert found.causes["the Abstract's words read on a line passed over as a maths font read "
                        "wrongly"] == 1


def test_the_totals_give_the_words_passed_over_as_a_maths_font_read_wrongly():
    one = score_.Score("pmc-1", counts=collections.Counter(garbled_words=40, garbled_held=10))
    said = report_.render([one], {"sha": "a" * 40}, "r1")
    assert ("| Words passed over as a maths font read wrongly that the XML's text holds | "
            "10 / 40 (25%) |" in said)
    nothing = report_.render([score_.Score("pmc-1")], {"sha": "a" * 40}, "r1")
    assert ("| Words passed over as a maths font read wrongly that the XML's text holds | - |"
            in nothing)


def test_words_taken_out_as_the_publisher_s_matter_are_counted_with_those_the_text_holds():
    licence = PROSE[7][1]
    found = prose_scored([["publisher", licence], ["publisher", PROSE[5][1]],
                          ["main", PROSE[6][1]]])
    # The licence is the front matter's, the sentence of the Introduction the text's.
    assert (found.counts["publisher_held"], found.counts["publisher_words"]) == (15, 29)
    # Taken out, they are not read as the text.
    assert found.counts["prose_words"] == 12
    assert not found.causes["read as the text: the XML's front matter"]


def test_the_abstract_s_words_taken_out_as_the_publisher_s_matter_are_said():
    found = prose_scored([["publisher", PROSE[2][1]], *PROSE[4:]])
    assert (found.counts["abstract_words"], found.counts["abstract_read"]) == (18, 0)
    assert found.causes["the Abstract's words read as the publisher's matter"] == 1


def test_the_totals_give_the_words_taken_out_as_the_publisher_s_matter():
    one = score_.Score("pmc-1", counts=collections.Counter(publisher_words=80, publisher_held=8))
    said = report_.render([one], {"sha": "a" * 40}, "r1")
    assert ("| Words taken out as the publisher's matter that the XML's text holds | "
            "8 / 80 (10%) |" in said)
    nothing = report_.render([score_.Score("pmc-1")], {"sha": "a" * 40}, "r1")
    assert ("| Words taken out as the publisher's matter that the XML's text holds | - |"
            in nothing)


def test_the_causes_of_what_is_read_as_the_text_stand_apart_from_the_others():
    old = [score_.Score(f"pmc-{at}", number_form="1.", order="A T J Y V P",
                        causes=collections.Counter({f"cause {at:02d}": 1})) for at in range(20)]
    new = [score_.Score(f"pmc-n{at}", number_form="1.", order="A T J Y V P",
                        causes=collections.Counter({"read as the text: a box": 2}))
           for at in range(3)]  # fmt: skip
    said = report_.render([*old, *new], {"sha": "a" * 40}, "r1")
    # The twenty causes main lists keep their rows, which a cause in more papers took.
    reach = said.split("## What was read wrong, by the papers it reaches")[1].split("## ")[0]
    assert "| cause 19 | 1 | 1 |" in reach and "read as the text" not in reach
    by_style = said.split("## What was read wrong, by style")[1].split("## ")[0]
    assert "read as the text" not in by_style
    apart = said.split("## What is read as the text, by the papers it reaches")[1]
    assert "| read as the text: a box | 3 | 6 |" in apart


# --- the tool ---------------------------------------------------------------------------


def _folder(root: Path, slugs: tuple[str, ...] = ("pmc-1", "pmc-2")) -> Path:
    for slug in slugs:
        files = root / "papers" / slug / "files"
        files.mkdir(parents=True)
        data = {"paper.pdf": b"%PDF-1.4 made up", "paper.xml": article(BODY)}
        for name, body in data.items():
            (files / name).write_bytes(body)
        meta = {"slug": slug, "pdf": "paper.pdf", "xml": "paper.xml", "files": {
            name: {"sha256": hashlib.sha256(body).hexdigest()} for name, body in data.items()}}
        (root / "papers" / slug / "meta.json").write_text(json.dumps(meta), "utf-8")
        texts = root / "texts" / slug
        texts.mkdir(parents=True)
        (texts / "path-raw.txt").write_text(TEXT, "utf-8")
        run = root / "runs" / "r1"
        run.mkdir(parents=True, exist_ok=True)
        (run / f"{slug}.json").write_text(json.dumps(probe()), "utf-8")
    (root / "runs" / "r1" / "run.json").write_text(json.dumps({"sha": "a" * 40}), "utf-8")
    return root


def test_score_writes_totals_styles_journals_and_causes(tmp_path, capsys):
    root = _folder(tmp_path / "reading")
    out = tmp_path / "score.md"
    assert tool.main(["--folder", str(root), "score", "r1", "--out", str(out),
                      "--json", str(tmp_path / "s.json")]) == 0
    text = out.read_text("utf-8")
    assert "| Entries told apart | 6 / 6 (100%) |" in text
    assert "## By style" in text and "| 1. | A T J Y V P | 2 |" in text
    assert "## By journal" in text and "## What was read wrong, by style" in text
    assert "| title read wrong: part of the title | 2 | 2 |" in text
    assert "title read wrong: part of the title: 2 in 2 papers" in text
    rows = json.loads((tmp_path / "s.json").read_text("utf-8"))
    assert [row["slug"] for row in rows] == ["pmc-1", "pmc-2"]
    # Scored two at a time, the same.
    again = tmp_path / "again.md"
    assert tool.main(["--folder", str(root), "score", "r1", "--out", str(again),
                      "--jobs", "2"]) == 0
    assert again.read_text("utf-8") == text


def test_a_held_out_folder_is_scored_with_totals_alone(tmp_path, capsys):
    root = _folder(tmp_path / "held")
    (root / tool.HELD_OUT).write_text("held out", "utf-8")
    assert tool.main(["--folder", str(root), "score", "r1"]) == 0
    said = capsys.readouterr().out
    assert "| Entries told apart | 6 / 6 (100%) |" in said
    assert "By style" not in said and "pmc-1" not in said and "By journal" not in said
    assert tool.main(["--folder", str(root), "score", "r1", "--json",
                      str(tmp_path / "s.json")]) == 2
    assert "totals alone" in capsys.readouterr().err


def test_a_file_that_is_not_the_one_meta_names_is_not_scored(tmp_path, capsys):
    root = _folder(tmp_path / "reading", ("pmc-1",))
    (root / "papers" / "pmc-1" / "files" / "paper.xml").write_bytes(b"<article/>")
    assert tool.main(["--folder", str(root), "score", "r1"]) == 1
    assert "Not scored: no key (1)" in capsys.readouterr().out


def test_the_folder_and_what_is_written_stay_outside_the_checkout(tmp_path, capsys):
    assert tool.main(["--folder", str(REPO / "tests"), "score", "r1"]) == 2
    assert "inside the manuscript-guard checkout" in capsys.readouterr().err
    root = _folder(tmp_path / "reading", ("pmc-1",))
    assert tool.main(["--folder", str(root), "score", "r1", "--out",
                      str(REPO / "score.md")]) == 2
    assert not (REPO / "score.md").exists()


def test_base_run_is_set_beside_the_new_one(tmp_path, capsys):
    root = _folder(tmp_path / "reading", ("pmc-1",))
    shutil.copytree(root / "runs" / "r1", root / "runs" / "r0")
    worse = probe([], style="its entries not told apart", untold="its numbers go from 1 to 3")
    (root / "runs" / "r0" / "pmc-1.json").write_text(json.dumps(worse), "utf-8")
    assert tool.main(["--folder", str(root), "score", "r1", "--base", "r0"]) == 0
    assert "| Entries told apart | 3 / 3 (100%) | 0 / 3 (0%) |" in capsys.readouterr().out


# --- the probe --------------------------------------------------------------------------


@pytest.mark.skipif(shutil.which("pdftotext") is None, reason="no pdftotext")
def test_the_probe_reads_a_pdf_as_the_audit_does(tmp_path):
    from manuscript_guard import pdfwriter

    pdf = pdfwriter.Pdf("A made-up paper")
    pdf.heading("Introduction")
    pdf.text("Frailty matters [1, 2].")
    pdf.heading("References")
    pdf.text("1. Smith A. Walking speed and frailty in older adults. J Aging 2019;12:101-9. "
             "doi:10.1000/jag.2019.101")
    pdf.text("2. Lee A. Grip strength predicts falls in a cohort. Age Ageing 2020;49:55-60.")
    path = tmp_path / "paper.pdf"
    path.write_bytes(pdf.bytes())
    said = _load("reading_probe").probe(path)
    assert said["missing"] == []
    read = said["reference_list"]
    assert "Introduction" in read["headings"]
    assert read["dois"] == ["10.1000/jag.2019.101"]
    assert read["cited"] == [1, 2]
    assert "introduction" in {one.casefold() for one in said["names"]}
    # What G14 reads, by part: the text as the main text, the entries as the reference list.
    parts = said["prose"]
    assert ["main", "Frailty matters [1, 2]."] in parts
    assert not [said for part, said in parts if part == "main" and "Walking speed" in said]
    assert [said for part, said in parts if part == "references" and "Walking speed" in said]


def test_the_probe_says_a_line_g14_passes_over_as_a_maths_font_read_wrongly():
    from manuscript_guard.auditing import gates

    text = f"# Introduction\n\nWe read the records.\n{MISREAD}\nIt held.\n"
    staged = gates._Staged({"main.md": text}, {"main.md": Path("paper.pdf")})
    parts = _load("reading_probe")._prose(staged)
    assert ["garbled", MISREAD] in parts
    assert ["main", "We read the records."] in parts and ["main", "It held."] in parts


def test_the_probe_says_what_the_audit_took_out_as_the_publisher_s_matter():
    from manuscript_guard.auditing import gates
    from manuscript_guard.auditing.pdf import PdfText

    text = "# Introduction\n\nWe read the records.\n"
    placer = PdfText(Path("paper.pdf"), "pdftotext", 1, "We read the records.", (),
                     taken=("OPEN ACCESS", "Received: 3 May\n2024"))
    staged = gates._Staged({"main.md": text}, {"main.md": Path("paper.pdf")}, placer=placer)
    parts = _load("reading_probe")._prose(staged)
    assert parts[-2:] == [["publisher", "OPEN ACCESS"], ["publisher", "Received: 3 May\n2024"]]
    assert ["main", "We read the records."] in parts


def test_run_reads_each_paper_once_and_refuses_a_file_that_changed(tmp_path, monkeypatch, capsys):
    root = _folder(tmp_path / "reading")
    shutil.rmtree(root / "runs")
    fake = tmp_path / "probe.py"
    fake.write_text("import json, sys\nprint(json.dumps({'read': sys.argv[1][-9:]}))\n", "utf-8")
    monkeypatch.setattr(tool.corpus_run, "resolve", lambda repo, commit: "b" * 40)
    monkeypatch.setattr(tool.corpus_run, "install", lambda builds, repo, sha: Path(sys.executable))
    monkeypatch.setattr(tool, "PROBE", fake)
    monkeypatch.setattr(tool, "readers", dict)
    (root / "papers" / "pmc-2" / "files" / "paper.pdf").write_bytes(b"%PDF changed")
    record = tool.run(root, "main", "r2", 2, None)
    assert record["sha"] == "b" * 40
    said = capsys.readouterr().out
    assert "r2 pmc-1: ok" in said and "pmc-2: runner error" in said
    assert json.loads((root / "runs" / "r2" / "pmc-1.json").read_text("utf-8")) == {
        "read": "paper.pdf"}
    assert not (root / "runs" / "r2" / "pmc-2.json").exists()
    monkeypatch.setattr(tool.corpus_run, "resolve", lambda repo, commit: "c" * 40)
    with pytest.raises(tool.CorpusError, match="holds a run of bbbbbbbbb"):
        tool.run(root, "other", "r2", 1, None)
