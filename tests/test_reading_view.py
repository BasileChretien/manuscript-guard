"""A co-author reads the paper in their checker page, each number marked by what backs it.

DESIGN.md, "A co-author reads the paper where its checks are" (Basile, 2026-12-17): the page
shows the paper as the build makes it, with its supplement, every number in the annotated
copy's four tiers, and follows the paper, so that a change to its text alone writes every page
again, and says that nothing new is asked. Nothing in the text runs in the page, and a paper
that does not fit leaves the page written all the same.
"""

from __future__ import annotations

import base64
import json
import re
import shutil
from html.parser import HTMLParser
from pathlib import Path

import pytest
from test_checking import PIXEL, write_items

from manuscript_guard import cli
from manuscript_guard.checking import bundle, load_items
from manuscript_guard.checking.bundle import TEMPLATE, build_page, why_replaced
from manuscript_guard.checking.placing import READ_OTHERWISE, sentences
from manuscript_guard.checking.reading import Figure, Paper, ReadingError, render
from manuscript_guard.contracts import load_project

pytestmark = pytest.mark.paper_view
needs_pandoc = pytest.mark.skipif(shutil.which("pandoc") is None, reason="pandoc is not here")

#: Every attribute pandoc writes of a tree the view cleaned, and the view's own.
ATTRIBUTES = frozenset({"id", "class", "href", "title", "alt", "src", "style", "role",
                        "data-mark", "data-figure", "data-cites", "colspan", "rowspan",
                        "start", "type", "aria-hidden", "data-said", "data-document",
                        "data-para"})  # fmt: skip
#: What pandoc writes in a `style` of its own: a column's width and a cell's alignment.
STYLES = re.compile(r"width: \d+%|text-align: (?:left|right|center);")
_TAG = re.compile(r"<[a-zA-Z][^>]*>")
_ATTRIBUTE = re.compile(r'\s([^\s=/>]+)(?:="([^"]*)")?')


@pytest.fixture(autouse=True)
def outside_ci(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CI", raising=False)


def write_pages(root: Path) -> None:
    cli._round_pages(load_project(root)[0])


def pages(root: Path) -> list[Path]:
    return sorted((root / "checks").glob("check-*.html"))


def payload(page: Path) -> dict:
    (line,) = [one for one in page.read_text(encoding="utf-8").splitlines()
               if one.startswith("const BUNDLE = ")]  # fmt: skip
    return json.loads(line.removeprefix("const BUNDLE = ").rstrip(";"))


def attributes(html: str) -> list[tuple[str, str]]:
    return [(name, value) for tag in _TAG.findall(html) for name, value in _ATTRIBUTE.findall(tag)]


class _Passages(HTMLParser):
    """The text of each passage an item asks about, by its anchor, nested ones counted in each
    that holds them."""

    def __init__(self) -> None:
        super().__init__()
        self.open: list[str | None] = []
        self.text: dict[str, str] = {}

    def handle_starttag(self, tag, attrs) -> None:
        if tag == "span":
            anchor = dict(attrs).get("data-said")
            self.open.append(anchor)
            if anchor:
                self.text.setdefault(anchor, "")

    def handle_endtag(self, tag) -> None:
        if tag == "span" and self.open:
            self.open.pop()

    def handle_data(self, data) -> None:
        for anchor in self.open:
            if anchor:
                self.text[anchor] += data


def passages(shown: dict) -> dict[str, list[str]]:
    """Each item's passages, as the page's paper shows them: its words, spaces made one."""
    parser = _Passages()
    parser.feed(shown["html"])
    out: dict[str, list[str]] = {}
    for one in shown["asked"]:
        for identifier in one["items"]:
            out.setdefault(identifier, []).append(" ".join(parser.text[one["anchor"]].split()))
    return out


def items_of(root: Path) -> tuple[dict, ...]:
    return cli._checking_items(load_project(root)[0], None, build=True).items


def item_with(items, words: str, group: str | None = None) -> dict:
    (found,) = [item for item in items if (group is None or item["group"] == group)
                and any(words in sentence["text"] for sentence in item.get("sentences") or ())]
    return found


def written(root: Path, text: str) -> None:
    """`text` added at the end of the paper's main file."""
    path = root / "manuscript" / "main.md"
    path.write_text(path.read_text(encoding="utf-8") + "\n" + text + "\n", encoding="utf-8")


# ------------------------------------------------------------------------- what it shows


@needs_pandoc
def test_the_page_shows_the_paper_and_its_supplement_each_number_marked(project: Path) -> None:
    write_pages(project)
    shown = payload(pages(project)[0])["paper"]
    html = shown["html"]
    assert html.count('<article class="mg-doc" data-document="manuscript">') == 1
    assert html.count('<article class="mg-doc" data-document="supplementary">') == 1
    assert 'id="mg-paper-' in html and 'id="mg-supplement-' in html
    assert 'class="mg-title"' in html and ">References</h1>" in html
    assert "(Fictional and Fictional 2019)" in html  # citeproc, as an offline build
    placed = re.findall(r'class="mg-mark mg-(\w+)" data-mark="(mg-n\d+)"', html)
    marks = {mark["anchor"]: mark for mark in shown["marks"]}
    assert len(placed) == len({anchor for _tier, anchor in placed})
    assert {anchor for _tier, anchor in placed} == {
        anchor for anchor, mark in marks.items() if not mark["unmarked"]}
    assert all(marks[anchor]["tier"] == tier for tier, anchor in placed)
    assert {"traced", "exempt"} <= {mark["tier"] for mark in marks.values()}
    assert set(shown["tiers"]) == {"traced", "attested", "exempt", "defect"}


@needs_pandoc
def test_the_view_marks_each_number_as_the_annotated_copy_does(project: Path) -> None:
    """One substitution for both (`annotate.annotate_assembled`), so they cannot differ."""
    from manuscript_guard.annotate import annotate_assembled
    from manuscript_guard.build.assemble import assemble
    from manuscript_guard.build.document import pandoc
    from manuscript_guard.contracts import load_namespace

    loaded = load_project(project)[0]
    namespace, results, _literature, _report = load_namespace(loaded)
    assembled, _ = assemble(loaded, namespace, results)
    _marked, marks = annotate_assembled(loaded, assembled, namespace, results, pandoc())
    paper = render(loaded, items_of(project))
    assert paper.asked, "the sentences the items ask about are marked too"
    assert paper.marks == tuple(marks)
    # and shown: each mark the annotated copy puts in the text is in the page (round 1 of #1162)
    assert paper.placed == {mark.anchor for mark in marks if not mark.unmarked}


@needs_pandoc
def test_the_title_printed_is_paper_yaml_s_and_not_a_file_header_s(project: Path) -> None:
    """A title left in main.md's own header is printed nowhere: not in the view, nor in the
    annotated copy, as not in the Word copy (`assemble.strip_front_matter`). `check` only warns
    of it, so a co-author would otherwise read the paper under its old title."""
    from manuscript_guard.annotate import annotate_assembled
    from manuscript_guard.build.assemble import assemble
    from manuscript_guard.build.document import pandoc
    from manuscript_guard.contracts import load_namespace

    path = project / "manuscript" / "main.md"
    text = path.read_text(encoding="utf-8")
    path.write_text(re.sub(r'(?m)^title: "[^"]*"', 'title: "An old title"', text, count=1),
                    encoding="utf-8")  # fmt: skip
    assert "An old title" in path.read_text(encoding="utf-8")
    loaded = load_project(project)[0]
    html = render(loaded).html
    assert "An old title" not in html
    assert '<h1 class="mg-title">Reporting of hepatic injury' in html
    namespace, results, _literature, _report = load_namespace(loaded)
    assembled, _ = assemble(loaded, namespace, results)
    marked, _marks = annotate_assembled(loaded, assembled, namespace, results, pandoc())
    assert not any("An old title" in one.text for one in marked)


@needs_pandoc
def test_a_header_a_value_makes_unreadable_is_taken_out_all_the_same(project: Path) -> None:
    """A file's header is found as written, as `assemble` finds it, and cut from the annotated
    text at the line that closes it: a value put in it that YAML cannot read leaves no header
    for pandoc to refuse (round 1 of #1165)."""
    from manuscript_guard.emit import Emitter

    script = project / "analysis" / "02_model.py"
    script.write_text("# names the model\n", encoding="utf-8")
    emitter = Emitter(script, root=project)
    emitter.value("model.name", "Cox: proportional hazards", label=True)
    emitter.write()
    path = project / "manuscript" / "main.md"
    text = path.read_text(encoding="utf-8")
    path.write_text(text.replace("\n---\n", "\nsubtitle: Fit by {{results.model.name}}\n---\n",
                                 1), encoding="utf-8")  # fmt: skip
    html = render(load_project(project)[0]).html
    assert "Fit by" not in html and "proportional hazards" not in html
    assert '<h1 class="mg-title">Reporting of hepatic injury' in html


@needs_pandoc
def test_a_figure_is_carried_in_the_page(project: Path) -> None:
    write_pages(project)
    shown = payload(pages(project)[0])["paper"]
    (key,) = re.findall(r'data-figure="([^"]+)"', shown["html"])
    figure = shown["figures"][key]
    assert figure["name"] == "forest.png" and figure["src"].startswith("data:image/png;base64,")
    carried = base64.b64decode(figure["src"].split(",", 1)[1])
    assert carried == (project / "figures" / "forest.png").read_bytes()
    assert re.search(r'<img src="" class="mg-figure" data-figure="[^"]+" alt="Forest plot',
                     shown["html"])  # fmt: skip


# ---------------------------------------------------------------- nothing in the text runs

HOSTILE = """
<script>alert("raw")</script>

A sentence with [a hostile link](javascript:alert(1)), [a file](file:///etc/passwd), [a page](
https://example.org/a "a title"), [mail](mailto:a@example.org), [a data
address](data:text/html,x), [styled]{.bar #note onclick="alert(1)" style="color: red"} and
`code`{.x onclick=y}. <img src="x" onerror="alert(2)">

# Notes {#save .wrap}

![An outside picture](https://example.org/p.png)

![A picture above the project](../../outside.png)

![A picture of another kind](figures/forest.tif)

::: {.wrap #items onmouseover="alert(3)" style="display: none"}
Inside a div.
:::
"""


@needs_pandoc
def test_nothing_the_text_holds_runs_in_the_page(project: Path) -> None:
    """The title and the short title too, which pandoc reads as Markdown (round 1 of #1157)."""
    (project / "figures" / "forest.tif").write_bytes(b"II*\x00")
    written(project, HOSTILE)
    settings = project / "paper.yaml"
    text = settings.read_text(encoding="utf-8")
    text = re.sub(r'(?m)^title: "', 'title: "A <img src=x onerror=alert(4)> [study](javascript:x) ',
                  text, count=1)  # fmt: skip
    text = re.sub(r'(?m)^short_title: "', 'short_title: "![](https://example.org/t.png) ', text,
                  count=1)  # fmt: skip
    settings.write_text(text, encoding="utf-8")
    paper = render(load_project(project)[0])
    html = paper.html
    for hostile in ("<script", "onclick", "onerror", "onmouseover", "javascript:", "file:",
                    "data:text", "color: red", "display: none", "example.org/p.png",
                    "outside.png", 'class="bar"', 'class="wrap"', 'class="x"', 'id="save"',
                    'id="note"', 'id="items"'):  # fmt: skip
        assert hostile not in html, hostile
    assert "example.org/t.png" not in html and "study</span>" in html
    assert 'href="https://example.org/a" title="a title"' in html
    assert 'href="mailto:a@example.org"' in html and 'id="mg-paper-save"' in html
    assert "Inside a div." in html and "styled" in html and "a hostile link" in html
    for name, value in attributes(html):
        assert name in ATTRIBUTES, name
        assert name != "src" or value == "", value
        assert name != "style" or STYLES.fullmatch(value), value
        assert name != "href" or re.match(r"(https?:|mailto:|#mg-)", value), value
        assert name != "data-document" or value in ("manuscript", "supplementary"), value
        assert name != "data-para" or re.fullmatch(r"mg-p-[A-Za-z0-9_.-]+", value), value
    why = {figure.named: figure.why for figure in paper.figures}
    assert "the page loads nothing else" in why["p.png"]
    assert "the page loads nothing else" in why["outside.png"]
    assert "a browser does not show a .tif picture" in why["forest.tif"]
    assert why["forest.png"] == ""
    assert any("outside.png is not shown" in line for line in paper.said)
    # No item asked: the passages marked are the cited sentences', each with what it rests on
    # (PR 3a), and no other.
    assert set(re.findall(r'data-said="([^"]+)"', html)) == {anchor for anchor, _r in paper.rests}
    assert paper.rests and paper.asked == ()


@needs_pandoc
def test_an_authors_mark_of_a_passage_takes_no_item(project: Path) -> None:
    """A span written as the view writes a passage's, even ahead of the passage, is the author's:
    the view's anchors start with what no file of the manuscript holds."""
    path = project / "manuscript" / "main.md"
    text = path.read_text(encoding="utf-8")
    path.write_text(text.replace("# Abstract\n", '# Abstract\n\nFirst [one]{.mg-said data-said='
                                 '"mgsaid1"} and [two]{.mg-said data-said="mgsaidx2"}.\n', 1),
                    encoding="utf-8")  # fmt: skip
    items = items_of(project)
    paper = render(load_project(project)[0], items)
    found = passages(paper.payload({}))
    assert "mgsaid1" not in paper.html and 'data-said="mgsaidx2"' not in paper.html
    assert {anchor[:8] for anchor, _ids in paper.asked} == {"mgsaidxx"}
    cohort = [item for item in items if item["group"] == "literature"
              and any("In a national cohort" in one["text"] for one in item["sentences"])]
    assert len(cohort) == 2  # the incidence and the class's odds ratio, in one sentence
    for item in cohort:
        assert any(one.startswith("In a national cohort") for one in found[item["id"]])
    assert not any("First one" in one for ones in found.values() for one in ones)


@needs_pandoc
def test_a_span_named_as_a_passage_however_written_marks_neither(project: Path) -> None:
    """Pandoc decodes a character reference in an attribute, and reads the title apart from the
    files: a span that comes to carry a passage's anchor either way makes that anchor ambiguous,
    and neither span is the view's. The passage's items are listed with why (round 1 of
    #1162)."""
    from manuscript_guard.build.document import pandoc
    from manuscript_guard.checking.placing import placing
    from manuscript_guard.checking.reading import NAMED_TWICE
    from manuscript_guard.contracts import load_namespace

    path = project / "manuscript" / "main.md"
    text = path.read_text(encoding="utf-8")
    path.write_text(text.replace("# Abstract\n", '# Abstract\n\nFirst [one]{.mg-said data-said='
                                 '"mg&#115;aid1"}.\n', 1), encoding="utf-8")  # fmt: skip
    settings = project / "paper.yaml"
    forged = 'title: "A [two]{.mg-said data-said=\\"mgsaid2\\"} '
    settings.write_text(re.sub(r'(?m)^title: "', forged, settings.read_text(encoding="utf-8"),
                               count=1), encoding="utf-8")  # fmt: skip
    loaded = load_project(project)[0]
    items = items_of(project)
    first, second = placing(loaded, items, load_namespace(loaded)[0], pandoc()).places[:2]
    assert (first.anchor, second.anchor) == ("mgsaid1", "mgsaid2")
    paper = render(loaded, items)
    assert 'data-said="mgsaid1"' not in paper.html and 'data-said="mgsaid2"' not in paper.html
    assert {"mgsaid1", "mgsaid2"}.isdisjoint(anchor for anchor, _ids in paper.asked)
    for identifier in {*first.items, *second.items}:
        if not any(identifier in ids for _anchor, ids in paper.asked):
            assert (identifier, NAMED_TWICE) in paper.unplaced
    # each kept as the author's plain span: the paper's in the Abstract, the title's at the
    # head of the supplement, which prints paper.yaml's title
    assert "First <span>one</span>" in paper.html and "for: A <span>two</span>" in paper.html


def test_the_page_fills_a_figure_only_from_its_own_data_and_opens_links_apart() -> None:
    page = TEMPLATE.read_text(encoding="utf-8")
    assert r"/^data:image\/(png|jpeg|gif|webp|svg\+xml);base64,/.test(f.src" in page
    assert 'a.target = "_blank"; a.rel = "noopener noreferrer"' in page
    assert 'gone.textContent = `${f.name || "A figure"} is not in this file' in page
    # No answer is recorded while the paper is read: no item is in front of the person.
    assert 'if (document.body.classList.contains("reading")) {' in page


# ----------------------------------------------------------------- the page follows the paper


@needs_pandoc
def test_a_change_the_paper_does_not_show_writes_again_the_pages_that_ask_for_an_approval(
    project: Path, capsys
) -> None:
    """An approval is of the ledger and the results byte for byte, which a run giving the same
    values changes. The paper shows none of it, and each author's page is written again all the
    same, since an approval given on it would be of an earlier version. A page without the paper
    asks for none and is kept (round 1 of #1176), as tests/test_approval_by_page.py holds."""
    write_pages(project)
    before = {page: payload(page) for page in pages(project)}
    ledger = project / "literature" / "ledger.yaml"
    ledger.write_text(ledger.read_text(encoding="utf-8") + "# read again on 18 December\n",
                      encoding="utf-8")  # fmt: skip
    capsys.readouterr()
    write_pages(project)
    assert "it shows the same" in " ".join(capsys.readouterr().out.split())
    assert all(payload(page)["token"] != was["token"] for page, was in before.items())
    write_pages(project)
    assert "checker pages are as they were" in capsys.readouterr().out


@needs_pandoc
def test_a_change_to_the_paper_alone_writes_every_page_again(project: Path, capsys) -> None:
    write_pages(project)
    before = {page: payload(page) for page in pages(project)}
    capsys.readouterr()
    write_pages(project)
    assert "checker pages are as they were" in capsys.readouterr().out
    path = project / "manuscript" / "main.md"
    path.write_text(path.read_text(encoding="utf-8").replace(
        "is a common reason for regulatory action", "is a frequent reason for regulatory action"),
        encoding="utf-8")  # fmt: skip
    write_pages(project)
    said = capsys.readouterr().out
    assert all(f"wrote {page}" in said for page in before), said
    assert said.count("the paper it shows changed, and nothing new is asked") == len(before)
    for page, was in before.items():
        now = payload(page)
        assert now["storage"] == was["storage"] and now["items"] == was["items"]
        assert "a frequent reason" in now["paper"]["html"]


#: A numbered style, to tell the build's citations from pandoc's own.
NUMBERED = """<?xml version="1.0" encoding="utf-8"?>
<style xmlns="http://purl.org/net/xbiblio/csl" class="in-text" version="1.0">
  <info><title>Numbered</title><id>numbered</id><updated>2026-01-01T00:00:00+00:00</updated></info>
  <citation><layout prefix="[" suffix="]" delimiter=","><text variable="citation-number"/></layout>
  </citation>
  <bibliography><layout><text variable="citation-number" suffix=". "/><text variable="title"/>
  </layout></bibliography>
</style>
"""


@needs_pandoc
def test_every_path_draws_the_paper_in_the_style_of_the_word_copy(project: Path, capsys) -> None:
    """`build`, `set stage` and `checker build` take the style from the record of the Word copy
    in build/, also where it was built before the round began, and none writes the pages again
    for a style alone (rounds 1 and 2 of #1157)."""
    style = project / "numbered.csl"
    style.write_text(NUMBERED, encoding="utf-8")
    assert not (project / "checks").exists()
    assert cli.main(["build", str(project), "--offline", "--csl", str(style)]) == 0
    assert not pages(project)  # the round has not begun
    assert cli.main(["set", "stage", "internal-review", "--path", str(project)]) == 0
    assert pages(project)
    assert all(re.search(r"\[\d\]", payload(page)["paper"]["html"]) for page in pages(project))
    capsys.readouterr()
    assert cli.main(["build", str(project), "--offline", "--csl", str(style)]) == 0
    assert "checker pages are as they were" in capsys.readouterr().out
    assert cli.main(["checker", "build", str(project), "--all"]) == 0
    assert all(re.search(r"\[\d\]", payload(page)["paper"]["html"]) for page in pages(project))
    assert cli.main(["build", str(project), "--offline"]) == 0  # given no style
    assert all("(Fictional and Fictional 2019)" in payload(page)["paper"]["html"]
               for page in pages(project))  # fmt: skip


@needs_pandoc
def test_a_copy_in_pandoc_s_style_keeps_it_when_a_journal_style_is_kept_after(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A copy built offline with no style prints in pandoc's own and records none: a journal
    style kept after does not change how it prints, nor the page. With no copy, the page takes
    the journal's (round 3 of #1157)."""
    from manuscript_guard.checking import reading

    style = project / "numbered.csl"
    style.write_text(NUMBERED, encoding="utf-8")
    assert cli.main(["build", str(project), "--offline"]) == 0
    monkeypatch.setattr(reading, "_journals", lambda project: (style, []))
    write_pages(project)
    assert all("(Fictional and Fictional 2019)" in payload(page)["paper"]["html"]
               for page in pages(project))  # fmt: skip
    (project / "build" / "manuscript.docx").unlink()
    write_pages(project)
    assert all(re.search(r"\[\d\]", payload(page)["paper"]["html"]) for page in pages(project))


def test_a_copy_whose_properties_are_not_utf8_leaves_the_style_to_the_journal(
    project: Path,
) -> None:
    """A part that is not UTF-8 is a copy that says nothing of its style, not a fault that
    leaves the pages without the paper (round 3 of #1157)."""
    import zipfile

    from manuscript_guard.checking.reading import _built_in

    document = project / "build" / "manuscript.docx"
    document.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(document, "w") as archive:
        archive.writestr("[Content_Types].xml", "<Types/>")
        archive.writestr("docProps/custom.xml",
                         '<?xml version="1.0" encoding="UTF-16"?><Properties/>'.encode("utf-16"))
    assert _built_in(load_project(project)[0]) == (False, None)


@needs_pandoc
def test_a_copy_whose_record_names_a_style_prints_in_it_whatever_its_property(
    project: Path,
) -> None:
    """The style a copy's record names comes first: a copy that does not say how its
    citations were made, as one built before that property does not, still prints in it (round
    1 of #1162)."""
    import zipfile

    from manuscript_guard.checking.reading import _built_in
    from manuscript_guard.roundtrip import CITED_PROPERTY

    style = project / "numbered.csl"
    style.write_text(NUMBERED, encoding="utf-8")
    assert cli.main(["build", str(project), "--offline", "--csl", str(style)]) == 0
    document = project / "build" / "manuscript.docx"
    with zipfile.ZipFile(document) as archive:
        parts = {name: archive.read(name) for name in archive.namelist()}
    custom = parts["docProps/custom.xml"].decode("utf-8")
    parts["docProps/custom.xml"] = re.sub(
        rf'<property [^>]*name="{CITED_PROPERTY}".*?</property>', "", custom,
        flags=re.DOTALL).encode("utf-8")  # fmt: skip
    assert CITED_PROPERTY not in parts["docProps/custom.xml"].decode("utf-8")
    with zipfile.ZipFile(document, "w") as archive:
        for name, data in parts.items():
            archive.writestr(name, data)
    assert _built_in(load_project(project)[0]) == (True, style.resolve())


# ------------------------------------------------------------ the items at their sentences


@needs_pandoc
def test_each_item_stands_at_its_own_sentence_and_opens_from_it(project: Path) -> None:
    """Every item with sentences is marked where they stand, the passages the page shows being
    the sentences the items hold, values printed; the items with none are left to the second
    view (DESIGN.md, "Each item stands at its sentence")."""
    write_pages(project)
    shown = payload(pages(project)[0])
    paper, items = shown["paper"], shown["items"]
    found = passages(paper)
    assert paper["unplaced"] == []
    with_sentences = [item for item in items if item.get("sentences")]
    assert {"claim", "literature", "methods"} <= {item["group"] for item in with_sentences}
    assert {item["id"] for item in with_sentences} == set(found)
    for item in with_sentences:
        for sentence in item["sentences"]:
            # its opening words, before a citation, a value or an apostrophe pandoc curls
            lead = " ".join(re.split(r"[\[\d`']", sentence["text"])[0].split()[:6])
            assert any(one.startswith(lead) for one in found[item["id"]]), (lead, item["id"])
    assert all(item["id"] not in found for item in items if not item.get("sentences"))
    # A passage is marked once for its items and what it rests on alike (PR 3a).
    marked = {one["anchor"] for one in paper["asked"]} | {
        one["anchor"] for one in paper["rests"] if one.get("anchor")}  # a figure's goes by its name
    assert len(re.findall(r'class="mg-said" data-said="mgsaid\d+"', paper["html"])) == len(marked)


@needs_pandoc
def test_two_sentences_alike_but_for_their_value_each_hold_their_own_item(project: Path) -> None:
    """A passage is an item's own sentence, found by the item's words with each binding by its
    name, never one that only reads like it: also where two bindings end in the same name, which
    the item's words show alike (round 1 of #1162)."""
    ledger = project / "literature" / "ledger.yaml"
    ledger.write_text(ledger.read_text(encoding="utf-8") + """
  - key: signal.reported_incidence
    value: 2.6
    display: "2.6"
    citekey: fictionalClassSignal2019
    depth: abstract-only
    source_file: sources/fictionalClassSignal2019.txt
    locator: "Abstract, Results"
    quote: "A signal was detected for the class as a whole (ROR 2.6, 95% CI 2.1-3.2)."
    verified_on: 2026-08-03
""", encoding="utf-8")
    written(project, "The rate was {{lit.background.reported_incidence}}. The rate was "
            "{{lit.background.class_ror}}.\n\nThe rate was {{lit.background.reported_incidence}}."
            " The rate was {{lit.signal.reported_incidence}}.")  # fmt: skip
    items = items_of(project)
    found = passages(render(load_project(project)[0], items).payload({}))
    incidence = item_with(items, "The rate was [class_ror].", "literature")
    (background,) = [item for item in items
                     if item["title"].endswith("lit.background.reported_incidence")]  # fmt: skip
    (signal,) = [item for item in items if item["title"].endswith("lit.signal.reported_incidence")]
    assert "The rate was 2.6." in found[incidence["id"]]
    assert "The rate was 14." not in found[incidence["id"]]
    assert found[background["id"]].count("The rate was 14.") == 2
    assert "The rate was 2.6." not in found[background["id"]]
    assert found[signal["id"]] == ["The rate was 2.6."]


@needs_pandoc
def test_a_passage_pandoc_would_read_otherwise_is_listed_and_not_marked(project: Path) -> None:
    """A mark around the first sentence would leave the emphasis that runs on into the second
    unclosed: that paragraph loses its mark, the item is listed with why, and the others stay."""
    written(project, "*The rate rose [@fictionalHepaticCohort2021]. It fell later.*")
    items = items_of(project)
    paper = render(load_project(project)[0], items)
    claim = item_with(items, "The rate rose", "claim")
    assert (claim["id"], READ_OTHERWISE) in paper.unplaced
    assert all(claim["id"] not in ids for _anchor, ids in paper.asked)
    assert "<em>The rate rose" in paper.html  # read as the build reads it
    assert len(paper.asked) >= 13 and len(paper.unplaced) == 1


@needs_pandoc
def test_a_mark_cut_inside_code_leaves_the_other_paragraphs_marked(project: Path) -> None:
    """A sentence cut inside inline code puts its mark's attributes in the code, where pandoc
    reads them as the code's letters: that passage is still the one found and left out, and the
    file's other passages stay marked (round 1 of #1162)."""
    before = render(load_project(project)[0], items_of(project))
    written(project, "We used {{lit.background.class_ror}} in `df. Then` as written.")
    items = items_of(project)
    paper = render(load_project(project)[0], items)
    ror = item_with(items, "We used [class_ror] in `df.", "literature")
    assert paper.unplaced == ()  # its other sentences are marked
    assert len(paper.asked) == len(before.asked)
    assert not any("We used" in one for one in passages(paper.payload({}))[ror["id"]])


@needs_pandoc
def test_a_passage_in_a_figure_s_caption_is_marked_there(project: Path) -> None:
    """Pandoc keeps a figure's caption twice, as its caption and as its picture's alternative
    text: the second is no other span carrying the mark's name, and the passage is marked in
    the caption (round 2 of #1162)."""
    written(project, "![Forest plot. The ROR was {{lit.background.class_ror}}. Bars show the "
                     "intervals.](figures/forest.png)")
    items = items_of(project)
    paper = render(load_project(project)[0], items)
    ror = item_with(items, "The ROR was [class_ror].", "literature")
    assert paper.unplaced == ()
    assert any(one.startswith("The ROR was") for one in passages(paper.payload({}))[ror["id"]])


def test_a_citation_s_words_kept_twice_by_pandoc_name_a_mark_once() -> None:
    """With citeproc, pandoc keeps a citation's prefix in the citation and in the words it
    writes for it, and a picture's alternative text beside a figure's caption: only what the
    page shows is counted (round 2 of #1162)."""
    from manuscript_guard.checking.reading import _named_twice

    said = {"t": "Span", "c": [["", ["mg-said"], [["data-said", "mgsaid1"]]],
                               [{"t": "Str", "c": "A"}]]}  # fmt: skip
    cite = {"t": "Cite", "c": [[{"citationId": "k", "citationPrefix": [said],
                                 "citationSuffix": []}], [said]]}  # fmt: skip
    image = {"t": "Image", "c": [["", [], []], [said], ["f.png", ""]]}
    figure = {"t": "Figure", "c": [["", [], []], [None, [{"t": "Plain", "c": [said]}]],
                                   [{"t": "Plain", "c": [image]}]]}  # fmt: skip
    assert _named_twice([{"blocks": [{"t": "Para", "c": [cite]}]}]) == set()
    assert _named_twice([{"blocks": [figure]}]) == set()
    assert _named_twice([{"blocks": [{"t": "Para", "c": [said, said]}]}]) == {"mgsaid1"}


def test_metadata_with_a_key_named_t_is_counted_and_not_taken_for_a_node() -> None:
    """A YAML key `t`, in a header or a mapping, holds no node's kind: the count goes on past it
    (round 3 of #1162)."""
    from manuscript_guard.checking.reading import _named_twice

    meta = {"t": {"t": "MetaInlines", "c": []},
            "opts": {"t": "MetaMap", "c": {"t": {"t": "MetaString", "c": "x"}}}}  # fmt: skip
    assert _named_twice([{"meta": meta, "blocks": []}]) == set()


def test_the_files_the_placing_reads_are_the_files_the_view_prints(project: Path) -> None:
    """What `placing._prefix` rests on: a passage the placing marks stands in a file the view
    prints, the paper's or the supplement's, so the view's own span is in it (round 2 of
    #1162)."""
    from manuscript_guard.build.assemble import assemble
    from manuscript_guard.build.document import document_files
    from manuscript_guard.contracts import load_namespace
    from manuscript_guard.gates.numbers import source_files

    loaded = load_project(project)[0]
    namespace, results, _literature, _report = load_namespace(loaded)
    assembled, _ = assemble(loaded, namespace, results)
    printed = [one.path.resolve() for supplementary in (False, True)
               for one in document_files(loaded, assembled, supplementary=supplementary)]
    read = [path.resolve() for path in source_files(loaded.path("manuscript"))]
    assert any("supplementary" in path.parts for path in read)
    assert sorted(printed) == sorted(read)


@needs_pandoc
def test_a_span_in_a_picture_s_alternative_text_takes_no_passage(project: Path) -> None:
    """A picture's alternative text shows on the page as no words: a span there carrying a
    passage's anchor, however written, is not taken for the passage, which is marked where it
    stands (round 3 of #1162)."""
    from manuscript_guard.build.document import pandoc
    from manuscript_guard.checking.placing import placing
    from manuscript_guard.contracts import load_namespace

    path = project / "manuscript" / "main.md"
    text = path.read_text(encoding="utf-8")
    path.write_text(text.replace("# Abstract\n", '# Abstract\n\nSee ![[one]{.mg-said data-said='
                                 '"mg&#115;aid1"}](figures/forest.png) here.\n', 1),
                    encoding="utf-8")  # fmt: skip
    loaded = load_project(project)[0]
    items = items_of(project)
    first = placing(loaded, items, load_namespace(loaded)[0], pandoc()).places[0]
    assert (first.anchor, first.path.name) == ("mgsaid1", "main.md")
    paper = render(loaded, items)
    assert 'data-said="mgsaid1"' in paper.html
    shown = passages(paper.payload({}))
    assert all(any(shown.get(identifier) or ()) for identifier in first.items)


def test_a_file_whose_change_no_mark_explains_marks_nothing_and_says_so(monkeypatch) -> None:
    """Where pandoc reads a file otherwise with its marks and no mark can be found in what
    changed, all of the file's marks are left out, each with that reason, not the reason of a
    mark that was found."""
    from manuscript_guard.checking import placing as placed

    reads = iter([[{"t": "Para", "c": [{"t": "Str", "c": "A"}]}],
                  [{"t": "Para", "c": [{"t": "Str", "c": "B"}]}]])  # fmt: skip
    monkeypatch.setattr(placed, "_read", lambda text, pandoc: next(reads))
    place = placed.Place("mgsaid1", Path("x.md"), 0, 2, ("a",))
    assert placed._checked("A.", [place], "pandoc") == ([], {"mgsaid1": placed.UNTRACED})


def test_an_item_lost_at_two_passages_for_two_reasons_is_listed_once() -> None:
    """An item none of whose passages the page marks is listed once, with the first reason
    found, as the placing lists it (round 2 of #1162)."""
    from manuscript_guard.checking.reading import NAMED_TWICE, NOT_SHOWN, _unplaced

    asked = {"mgsaid1": ("a",), "mgsaid2": ("a", "b"), "mgsaid3": ("c",)}
    assert _unplaced((("d", "why"),), asked, {"mgsaid3"}, {"mgsaid1"}) == (
        ("d", "why"), ("a", NAMED_TWICE), ("b", NOT_SHOWN))


def test_a_marked_reading_pandoc_fails_leaves_its_marks_unread(monkeypatch) -> None:
    """Where pandoc reads the file but not with its marks, or not in time, the marks not already
    left out for their own paragraph are said to be unread, not untraced (round 2 of #1162)."""
    from manuscript_guard.checking import placing as placed

    plain = [{"t": "Para", "c": [{"t": "Str", "c": "A"}]}]
    blamed = [{"t": "Para", "c": [{"t": "Str", "c": "mgsaid1"}]}]
    places = [placed.Place(f"mgsaid{n}", Path("x.md"), 0, 2, ("a",)) for n in (1, 2)]
    reads = iter([plain, None])
    monkeypatch.setattr(placed, "_read", lambda text, pandoc: next(reads))
    assert placed._checked("A.", places, "pandoc") == (
        [], {"mgsaid1": placed.UNREAD, "mgsaid2": placed.UNREAD})
    reads = iter([plain, blamed, None])
    assert placed._checked("A.", places, "pandoc") == (
        [], {"mgsaid1": placed.READ_OTHERWISE, "mgsaid2": placed.UNREAD})


def test_the_marks_left_once_the_named_are_out_are_read_again(monkeypatch) -> None:
    """Where both attempts find a mark to take out, the file is read once more with the rest:
    they are kept where it reads as it was, and otherwise each is told by what that reading
    names (round 2 of #1162)."""
    from manuscript_guard.checking import placing as placed

    def para(word: str) -> list:
        return [{"t": "Para", "c": [{"t": "Str", "c": word}]}]

    places = [placed.Place(f"mgsaid{n}", Path("x.md"), 0, 2, ("a",)) for n in (1, 2, 3, 4)]
    reads = iter([para("A"), para("mgsaid1"), para("mgsaid2"), para("A")])
    monkeypatch.setattr(placed, "_read", lambda text, pandoc: next(reads))
    assert placed._checked("A.", places, "pandoc") == (
        places[2:], {"mgsaid1": placed.READ_OTHERWISE, "mgsaid2": placed.READ_OTHERWISE})
    reads = iter([para("A"), para("mgsaid1"), para("mgsaid2"), para("mgsaid3")])
    assert placed._checked("A.", places, "pandoc") == ([], {
        "mgsaid1": placed.READ_OTHERWISE, "mgsaid2": placed.READ_OTHERWISE,
        "mgsaid3": placed.READ_OTHERWISE, "mgsaid4": placed.UNTRACED})


def test_a_pandoc_that_hangs_marks_nothing_and_stops(monkeypatch) -> None:
    """Each pandoc run of the placing has the limit the view's others have (round 1 of
    #1162): one that does not finish in time leaves the file unmarked, and says so."""
    import subprocess

    from manuscript_guard.checking import placing as placed
    from manuscript_guard.checking.reading import PANDOC_SECONDS

    limits = []

    def hung(arguments, **options):
        limits.append(options.get("timeout"))
        raise subprocess.TimeoutExpired(arguments, options.get("timeout") or 0)

    monkeypatch.setattr(subprocess, "run", hung)
    place = placed.Place("mgsaid1", Path("x.md"), 0, 2, ("a",))
    assert placed._checked("A.", [place], "pandoc") == ([], {"mgsaid1": placed.UNREAD})
    assert limits == [PANDOC_SECONDS]


@needs_pandoc
def test_a_passage_running_past_the_one_holding_it_is_marked_in_two_parts(project: Path) -> None:
    """A Methods claim ends at its anchor, which can stand inside a sentence that cites: the
    sentence is marked in two parts, one held by the claim and the rest after it, each opening
    the cited sentence's item."""
    written(project, "Reports were deduplicated. We then computed the odds ratio {{method.ror}} as "
            "described [@fictionalClassSignal2019].")  # fmt: skip
    items = items_of(project)
    paper = render(load_project(project)[0], items)
    found = passages(paper.payload({}))
    claim = item_with(items, "as described", "claim")
    method = item_with(items, "Reports were deduplicated", "methods")
    assert found[method["id"]] == ["Reports were deduplicated. We then computed the odds ratio"]
    assert found[claim["id"]] == ["We then computed the odds ratio",
                                  "as described (Fictional and Fictional 2019)."]
    assert paper.unplaced == ()


# ------------------------------------------------------------------- what the text rests on


def rested(paper: Paper) -> dict[str, dict]:
    """Each record of what a passage of the paper rests on, by the words the page marks for it,
    spaces made one."""
    parser = _Passages()
    parser.feed(paper.html)
    return {" ".join(parser.text[anchor].split()): record
            for anchor, records in paper.rests for record in records}  # fmt: skip


def cited_record(paper: Paper, opening: str) -> dict:
    (record,) = [record for words, record in rested(paper).items() if words.startswith(opening)]
    return record


@needs_pandoc
def test_a_cited_sentence_shows_its_works_and_the_passage_recorded_for_it(project: Path) -> None:
    """Each sentence that cites a work rests on it, with the passage the project recorded as
    supporting it or without one, G7's word on the passage beside it (DESIGN.md, "Then what the
    rest rests on"; Basile, 2026-12-18). No item needs to ask about it."""
    paper = render(load_project(project)[0])
    record = cited_record(paper, "In a national cohort, the crude incidence was")
    assert record["kind"] == "cites"
    works = {work["key"]: work for work in record["works"]}
    assert list(works) == ["fictionalClassSignal2019", "fictionalHepaticCohort2021"]
    assert ["Reference", "A disproportionality signal for a fictional drug class"] in works[
        "fictionalClassSignal2019"]["rows"]
    (passage,) = works["fictionalClassSignal2019"]["passages"]
    assert passage == {
        "passage": "A signal was detected for the class as a whole", "locator": "Abstract, Results",
        "found": "found in the work's stored copy", "state": "found", "judged": "",
        "claims": [item_with(items_of(project), "In a national cohort", "claim")["id"]]}
    assert works["fictionalHepaticCohort2021"]["passages"] == []
    assert record["quotations"] == []
    from manuscript_guard.gates.passages import survey_of

    # The example's three, and the sentence citing a work by its DOI (A1).
    cited = [words for words, one in rested(paper).items() if one["kind"] == "cites"]
    assert len(cited) == len(survey_of(load_project(project)[0])[0].sentences) == 4
    assert all(words.endswith(".") for words in cited)
    shown = paper.payload({})
    assert [one["anchor"] for one in shown["rests"] if "figure" not in one] == [
        anchor for anchor, _r in paper.rests]
    assert '"claims"' not in json.dumps(shown)  # the view's own, not the page's


@needs_pandoc
def test_a_quotation_is_held_to_the_stored_source_of_the_work_it_cites(project: Path) -> None:
    written(project, 'The report found that "a signal was detected for the class" in its data '
            '[@fictionalClassSignal2019].\n\nThe report said "the signal was driven by every '
            'country" there [@fictionalClassSignal2019].')  # fmt: skip
    paper = render(load_project(project)[0])
    found = cited_record(paper, "The report found that")["quotations"]
    absent = cited_record(paper, "The report said")["quotations"]
    title = "A disproportionality signal for a fictional drug class"
    assert found == [{"quote": "a signal was detected for the class",
                      "found": f"found in the stored copy of {title}", "state": "found"}]
    assert absent == [{"quote": "the signal was driven by every country",
                       "found": f"not found in the stored copy of {title}",
                       "state": "absent"}]


@needs_pandoc
def test_a_passage_s_judgement_is_left_out_where_the_page_asks_about_its_sentence(
    project: Path,
) -> None:
    """A person's judgement of a passage is shown, but not on a page that asks its co-author
    about the sentence, which would give them the answer before they read (Basile,
    2026-12-18). The item and what the sentence rests on share its one mark."""
    path = project / "literature" / "passages.yaml"
    path.write_text(path.read_text(encoding="utf-8").replace(
        '    # support: supports        # supports | partly | does-not\n'
        '    # judged_by: "A Person"\n    # judged_on: 2026-10-20\n',
        '    support: supports\n    judged_by: "A Person"\n    judged_on: 2026-10-20\n'),
        encoding="utf-8")  # fmt: skip
    items = items_of(project)
    paper = render(load_project(project)[0], items)
    claim = item_with(items, "In a national cohort", "claim")
    (anchor,) = [anchor for anchor, ids in paper.asked if claim["id"] in ids]
    assert anchor in dict(paper.rests)

    def judged(identifiers) -> list[str]:
        shown = paper.payload({}, identifiers)
        (records,) = [one["records"] for one in shown["rests"] if one.get("anchor") == anchor]
        return [passage["judged"] for record in records for work in record["works"]
                for passage in work["passages"]]  # fmt: skip

    there = dict(paper.asked)[anchor]
    assert len(there) > 1  # the claim, and the literature items of its two bound values
    assert judged([]) == ["judged to support the sentence, by A Person on 2026-10-20"]
    assert judged([item["id"] for item in items if item["id"] not in there]) == judged([])
    assert all(judged([one]) == [""] for one in there)


@needs_pandoc
def test_a_passage_s_judgement_is_left_out_wherever_the_page_shows_it_by_another_sentence(
    project: Path,
) -> None:
    """A sentence written twice is one claim, which names its first place, and one with the same
    words and another work is another claim showing the same passage: a page that asks one of
    them shows the passage's judgement beside none (round 1 of #1170)."""
    said = "The class carries a signal"
    once = f"{said} [@fictionalClassSignal2019]."
    other = f"{said} [@fictionalClassSignal2019; @fictionalHepaticCohort2021]."
    written(project, f"{once}\n\nA paragraph between.\n\n{once}\n\n{other}")
    path = project / "literature" / "passages.yaml"
    path.write_text(path.read_text(encoding="utf-8") + (
        f"  - sentence: {said}.\n    citekey: fictionalClassSignal2019\n"
        '    passage: "A signal was detected for the class as a whole"\n'
        '    locator: "Abstract, Results"\n    support: partly\n'
        '    judged_by: "A Person"\n    judged_on: 2026-10-21\n'), encoding="utf-8")  # fmt: skip
    items = items_of(project)
    paper = render(load_project(project)[0], items)
    (first,) = [item for item in items if item["group"] == "claim"
                and item["sentences"][0]["text"] == once]  # fmt: skip
    (second,) = [item for item in items if item["group"] == "claim"
                 and item["sentences"][0]["text"] == other]  # fmt: skip
    parser = _Passages()
    parser.feed(paper.html)

    def judged(identifiers) -> list[str]:
        shown = paper.payload({}, identifiers)
        return [passage["judged"] for one in shown["rests"]
                if parser.text.get(one.get("anchor"), "").startswith(said)
                for record in one["records"] for work in record["works"]
                for passage in work["passages"]]  # fmt: skip

    assert judged([]) == ["judged to support the sentence in part, by A Person on 2026-10-21"] * 3
    assert judged([first["id"]]) == [""] * 3
    assert judged([second["id"]]) == [""] * 3


@needs_pandoc
def test_a_cited_sentence_pandoc_would_read_otherwise_has_no_mark_in_the_margin(
    project: Path,
) -> None:
    """Its mark would leave the emphasis running on into the next sentence unclosed, so the
    paragraph keeps none, and nothing is said of what it rests on (Known gaps)."""
    written(project, "*The rate rose [@fictionalHepaticCohort2021]. It fell later.*")
    paper = render(load_project(project)[0])
    assert "<em>The rate rose" in paper.html
    assert not [words for words in rested(paper) if words.startswith("The rate rose")]
    assert cited_record(paper, "In a national cohort, the crude incidence was")


def methods_record(paper: Paper, opening: str) -> dict:
    (record,) = [record for words, record in rested(paper).items()
                 if words.startswith(opening) and record["kind"] == "methods"]  # fmt: skip
    return record


@needs_pandoc
def test_a_methods_paragraph_shows_the_steps_it_points_at_and_g9_s_word_on_each(
    project: Path,
) -> None:
    """Each step of the code the text points at, where its code is and G9's word on the pair,
    read against the code or not since; a paragraph that points at no step says so (Basile,
    2026-12-18: steps and G9's word, the code itself left to the Methods question)."""
    lock = project / "methods.lock"
    text = lock.read_text(encoding="utf-8")
    ror = "e69d6eb9f9dd3caefdeb61cc79d54cc3949734cc7785d86b9232f1c682fdd419"
    assert text.count(ror) == 1
    lock.write_text(text.replace(ror, "ab" * 32), encoding="utf-8")
    paper = render(load_project(project)[0])
    record = methods_record(paper, "The reporting odds ratio was computed from a 2 x 2 table")
    steps = {step["name"]: step for step in record["steps"]}
    assert list(steps) == ["ror", "ci"]
    assert steps["ci"]["state"] == "matches"
    assert steps["ci"]["read"] == "read against the code on 2026-11-10; neither has changed since"
    assert steps["ror"]["state"] == "changed"
    assert steps["ror"]["read"] == "its code has changed since the text was read against it on " \
        "2026-11-10"
    assert steps["ci"]["where"].startswith("analysis/01_disproportionality.py")
    assert steps["ci"]["ran"] == "" and steps["ci"]["link"] == ""
    # No code lines: they are the Methods question's.
    assert set(steps["ci"]) == {"name", "where", "read", "state", "ran", "ran_state", "link",
                                "unlinked", "at"}  # fmt: skip
    open_ = methods_record(paper, "We analysed a synthetic spontaneous reporting database")
    assert open_["steps"] == []


@needs_pandoc
def test_a_methods_paragraph_never_reconciled_and_a_script_edited_since_its_run_say_so(
    project: Path,
) -> None:
    (project / "methods.lock").unlink()
    script = project / "analysis" / "01_disproportionality.py"
    script.write_text(script.read_text(encoding="utf-8") + "\n# edited\n", encoding="utf-8")
    paper = render(load_project(project)[0])
    (step, _ci) = methods_record(paper, "The reporting odds ratio was computed")["steps"]
    assert step["state"] == "never"
    assert step["read"] == "not yet read against its code: the Methods have never been " \
        "reconciled with the analysis"
    assert step["ran"] == "its script has changed since the run that recorded the step"


@needs_pandoc
def test_a_step_s_script_is_linked_at_its_commit_only_where_code_links_is_on(
    project: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    from manuscript_guard.build import code_links

    paper = render(load_project(project)[0])
    (step, _ci) = methods_record(paper, "The reporting odds ratio was computed")["steps"]
    assert step["link"] == step["unlinked"] == ""
    settings = project / "paper.yaml"
    settings.write_text(settings.read_text(encoding="utf-8") + "\ncode_links: true\n",
                        encoding="utf-8")  # fmt: skip
    paper = render(load_project(project)[0])
    (step, _ci) = methods_record(paper, "The reporting odds ratio was computed")["steps"]
    assert step["link"] == "" and step["unlinked"] == "git finds no commit in the project's folder"

    def link(self, script, digest, recorded):
        return code_links.Link(script, "a" * 40, f"https://example.org/blob/{script}",
                               "https://example.org/commit")  # fmt: skip

    monkeypatch.setattr(code_links.Linker, "link", link)
    monkeypatch.setattr(code_links, "linker", lambda root: code_links.Linker(None, object()))
    paper = render(load_project(project)[0])
    (step, _ci) = methods_record(paper, "The reporting odds ratio was computed")["steps"]
    assert step["link"] == "https://example.org/blob/analysis/01_disproportionality.py"
    assert step["at"] == "a" * 40


@needs_pandoc
def test_a_figure_shows_its_review_record_with_each_check(project: Path) -> None:
    """The verdict, who and when, whether the figure changed since, and each check with what the
    reviewer saw (Basile, 2026-12-18)."""
    paper = render(load_project(project)[0])
    shown = paper.payload({})
    (one,) = [one for one in shown["rests"] if one.get("figure")]
    (record,) = one["records"]
    assert record["kind"] == "figure" and record["figure"] == "forest.svg"
    assert (record["state"], record["verdict"]) == ("reviewed", "pass")
    assert record["found"] == "reviewed on 2026-08-03 by claude-opus-5"
    checks = {check["id"]: check for check in record["checks"]}
    assert checks["values-match-results"]["says"] == "every number shown matches the results file"
    assert checks["values-match-results"]["ok"] is True
    assert checks["values-match-results"]["note"].startswith('Reads "3.84 (95% CI 2.89 to 5.12)"')
    (figure,) = [f for f in paper.figures if f.key == one["figure"]]
    assert figure.named == "forest.png"

    review = project / "figures" / "forest.review.yaml"
    text = review.read_text(encoding="utf-8")
    review.write_text(re.sub(r"content_sha256: \w+", "content_sha256: " + "ab" * 32, text),
                      encoding="utf-8")  # fmt: skip
    (one,) = [one for one in render(load_project(project)[0]).payload({})["rests"]
              if one.get("figure")]  # fmt: skip
    assert one["records"][0]["state"] == "changed"
    assert one["records"][0]["found"] == "changed since it was reviewed on 2026-08-03 by " \
        "claude-opus-5"
    review.unlink()
    (one,) = [one for one in render(load_project(project)[0]).payload({})["rests"]
              if one.get("figure")]  # fmt: skip
    assert one["records"][0] == {"kind": "figure", "figure": "forest.svg", "state": "unreviewed",
                                 "found": "nobody has reviewed it", "verdict": "", "checks": [],
                                 "missing": [], "failed": 0, "findings": []}



def figure_record(project: Path) -> dict:
    (one,) = [one for one in render(load_project(project)[0]).payload({})["rests"]
              if one.get("figure")]  # fmt: skip
    (record,) = one["records"]
    return record


@needs_pandoc
@pytest.mark.parametrize("written", ["checks: [\n", "reviewed_on: 2026-09-31\n"])
def test_a_figure_review_that_does_not_parse_leaves_the_paper_and_says_so(
    project: Path, written: str,
) -> None:
    """A review file that does not parse or a date that is none marks its figure, and leaves
    the paper view as it was (round 1 of #1172)."""
    review = project / "figures" / "forest.review.yaml"
    text = review.read_text(encoding="utf-8")
    review.write_text(written if written.startswith("checks") else
                      re.sub(r"reviewed_on: \S+\n", written, text), encoding="utf-8")  # fmt: skip
    record = figure_record(project)
    assert record["state"] == "unreadable"
    assert record["found"] == "its review, forest.review.yaml, cannot be read"


@needs_pandoc
def test_a_figure_review_g10_fails_is_not_shown_as_a_pass(project: Path) -> None:
    """A review missing a required check, with a check that did not pass, or a finding of its
    own: what G10 says of it, and not "review: pass" alone (round 1 of #1172)."""
    record = figure_record(project)
    assert (record["state"], record["failed"], record["missing"]) == ("reviewed", 0, [])
    assert [one["severity"] for one in record["findings"]] == ["warn", "warn"]
    assert record["findings"][0]["message"].startswith('The "no association" label is centred')
    review = project / "figures" / "forest.review.yaml"
    text = review.read_text(encoding="utf-8")
    review.write_text(text.replace("- id: caption-agrees\n  ok: true", "- id: caption-agrees\n"
                                   "  ok: false").replace("severity: warn", "severity: fail", 1),
                      encoding="utf-8")  # fmt: skip
    record = figure_record(project)
    assert (record["state"], record["failed"]) == ("reviewed", 1)
    assert [one["severity"] for one in record["findings"]] == ["fail", "warn"]
    head, _checks = text.split("checks:\n")
    review.write_text(head + "checks:\n- id: values-match-results\n  ok: true\n",
                      encoding="utf-8")  # fmt: skip
    record = figure_record(project)
    assert record["state"] == "incomplete"
    assert len(record["missing"]) == 6 and "caption-agrees" in record["missing"]
    assert record["found"] == "reviewed on 2026-08-03 by claude-opus-5, without 6 of the " \
        "checks a review needs"


@needs_pandoc
@pytest.mark.parametrize("written", ["<<<<<<< HEAD\n", "- a\n", "pairs: [\n"])
def test_a_methods_lock_that_does_not_parse_leaves_the_paper_and_says_so(
    project: Path, written: str,
) -> None:
    """A `methods.lock` left with a merge's markers, a list or broken text: the Methods steps
    say G9's word cannot be told, and the paper view stands (round 1 of #1172)."""
    (project / "methods.lock").write_text(written, encoding="utf-8")
    record = methods_record(render(load_project(project)[0]), "The reporting odds ratio was")
    assert [step["state"] for step in record["steps"]] == ["untold", "untold"]
    assert record["steps"][0]["read"] == "whether it was read against its code cannot be told: " \
        "methods.lock cannot be read"
    assert record["tally"]["untold"] == 2 and record["tally"]["never"] == 0
    assert record["unrecorded"] == []


@needs_pandoc
def test_a_script_whose_run_recorded_no_digest_is_not_counted_as_changed(
    project: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The margin counts a script the run recorded no digest of apart from one changed since
    (round 1 of #1172)."""
    from dataclasses import replace

    from manuscript_guard.checking import methods

    real = methods.ran_of
    monkeypatch.setattr(methods, "ran_of", lambda project, results: replace(
        real(project, results), changed=frozenset(),
        unrecorded=frozenset({"analysis/01_disproportionality.py"})))
    record = methods_record(render(load_project(project)[0]), "The reporting odds ratio was")
    assert [step["ran_state"] for step in record["steps"]] == ["unrecorded", "unrecorded"]
    assert record["tally"] == {"changed": 0, "missing": 0, "never": 0, "untold": 0}
    # Two steps of one script: the script once, by name, so that a label standing for a
    # paragraph whose texts share it counts it once too (round 3 of #1172).
    assert record["unrecorded"] == ["analysis/01_disproportionality.py"]
    page = TEMPLATE.read_text(encoding="utf-8")
    assert '"changed" || one.ran' not in page and "tally.unrecorded" not in page
    assert "new Set(methods.flatMap((r) => r.unrecorded || []))" in page
    assert 'one.ran_state === "unrecorded" ? "" : "absent"' in page

def test_the_page_lays_what_the_text_rests_on_in_the_margin() -> None:
    page = TEMPLATE.read_text(encoding="utf-8")
    assert '<div id="gutter"></div>' in page
    assert "const RESTS = Object.fromEntries((PAPER.rests || [])" in page
    assert 'label.className = "mg-rests"' in page
    assert '".mg-said, img[data-figure]"' in page and 'r.kind === "methods"' in page
    assert 'if (r.kind === "figure") return figureHtml(r);' in page


def test_a_sentence_is_found_where_it_stands_however_it_is_spaced() -> None:
    body = "First  one.\nSecond\n  one [@k].\n\n  Next paragraph,\n\there."
    found = sentences(body)
    assert [(line, sentence) for line, sentence, _start, _end in found] == [
        (1, "First one."), (1, "Second one [@k]."), (5, "Next paragraph, here.")]
    for _line, sentence, start, end in found:
        assert " ".join(body[start:end].split()) == sentence
        assert not body[start].isspace() and not body[end - 1].isspace()


def test_an_insert_inside_a_number_goes_to_its_edges(project: Path) -> None:
    """What opens inside a piece goes before it and what closes, after: the passage holds the
    number whole, and the number's mark is the one it had."""
    from manuscript_guard.annotate import annotate
    from manuscript_guard.classify import Classifier

    loaded = load_project(project)[0]
    classifier = Classifier.load(loaded.extra_conventions, loaded.extra_terms)
    text = "We saw 3.84 cases."
    plain, marks = annotate(text, {}, classifier, counter=[0])
    put, again = annotate(text, {}, classifier, counter=[0],
                          inserts=[(9, (1,), "<"), (10, (0, -9), ">")])  # fmt: skip
    assert again == marks and len(marks) == 1
    assert put == plain.replace("[[3.84]", "<[[3.84]").replace(" cases.", "> cases.")


def test_without_pandoc_the_pages_are_written_without_the_paper(
    project: Path, monkeypatch: pytest.MonkeyPatch, capsys
) -> None:
    from manuscript_guard.build import document

    def missing() -> str:
        raise document.BuildError("pandoc is not on PATH")

    monkeypatch.setattr(document, "pandoc", missing)
    write_pages(project)
    said = capsys.readouterr().out
    assert pages(project) and all("paper" not in payload(page) for page in pages(project))
    assert "The pages carry no view of the paper: pandoc is not on PATH." in said


def test_a_fault_in_making_the_paper_leaves_the_pages_written_without_it(
    project: Path, monkeypatch: pytest.MonkeyPatch, capsys
) -> None:
    """Under MANUSCRIPT_GUARD_DEBUG it is raised, as every fault the tool did not expect is."""
    from manuscript_guard.checking import reading

    def fault(project, csl=None):
        raise ValueError("a tree of another shape")

    monkeypatch.setattr(reading, "render", fault)
    with pytest.raises(ValueError, match="another shape"):
        write_pages(project)
    monkeypatch.delenv("MANUSCRIPT_GUARD_DEBUG", raising=False)
    write_pages(project)
    said = capsys.readouterr().out
    assert pages(project) and all("paper" not in payload(page) for page in pages(project))
    assert ("The pages carry no view of the paper: it could not be made (ValueError: a tree of "
            "another shape).") in said  # fmt: skip


def test_a_manuscript_that_does_not_assemble_gives_no_paper(project: Path) -> None:
    written(project, "{{figure.nothing_by_this_name}}")
    with pytest.raises(ReadingError, match="does not assemble"):
        render(load_project(project)[0])


def test_why_a_page_is_written_again_names_the_paper(tmp_path: Path) -> None:
    items = load_items(tmp_path, write_items(tmp_path))
    built = {}
    for name, html in (("none", None), ("one", "<p>One.</p>"), ("two", "<p>Two.</p>")):
        built[name] = tmp_path / f"{name}.html"
        build_page(items, person="A Person", title="A paper", out=built[name],
                   paper=None if html is None else Paper(html, (), frozenset()))  # fmt: skip
    assert why_replaced(built["none"], built["one"]) == [
        "it now shows the paper, and nothing new is asked"]
    assert why_replaced(built["one"], built["two"]) == [
        "the paper it shows changed, and nothing new is asked"]
    assert why_replaced(built["two"], built["none"]) == [
        "it no longer shows the paper, and nothing new is asked"]


# ------------------------------------------------------------------------ what fits in a page


def test_a_paper_too_large_for_the_page_leaves_it_out_and_the_page_is_written(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Counted after the items and their evidence, which the page cannot do without."""
    items = load_items(tmp_path, write_items(tmp_path))
    monkeypatch.setattr(bundle, "MAX_BUNDLE_BYTES", 400_000)
    built = build_page(items, person="A Person", title="A paper", out=tmp_path / "page.html",
                       paper=Paper("<p>" + "x" * 400_000 + "</p>", (), frozenset()))  # fmt: skip
    assert payload(built.path)["paper"] == {
        "why": "with the paper the page would come to more than 0 MB"}
    assert built.told == ("A page carries no view of the paper: with the paper the page would "
                          "come to more than 0 MB",)  # fmt: skip
    assert built.size <= 400_000


def test_figures_are_carried_in_order_while_they_fit_and_the_rest_named(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    items = load_items(tmp_path, write_items(tmp_path))
    address = "data:image/png;base64," + base64.b64encode(PIXEL).decode()
    monkeypatch.setattr(bundle, "MAX_FIGURES_BYTES", len(address) + 10)
    figures = (Figure("figure-1", "a.png", address), Figure("figure-2", "b.png", address),
               Figure("figure-3", "c.tif", why="a browser does not show it"))  # fmt: skip
    built = build_page(items, person="A Person", title="A paper", out=tmp_path / "page.html",
                       paper=Paper("<p>A.</p>", (), frozenset(), figures))  # fmt: skip
    carried = payload(built.path)["paper"]["figures"]
    assert carried["figure-1"] == {"name": "a.png", "src": address}
    assert carried["figure-2"]["why"].startswith("the figures before it take the")
    assert carried["figure-3"] == {"name": "c.tif", "why": "a browser does not show it"}
    why = carried["figure-2"]["why"]
    assert built.told == (f"b.png is not shown in the paper in the pages: {why}",)


# ------------------------------------------------- what nothing checks (PR 3c, Basile 2026-12-18)

#: A sentence of the Results and one of the Discussion that claim and rest on neither a result
#: nor a citation, as G8 counts them.
RESULTS_CLAIM = "Serious reports were associated with older age."
DISCUSSION_CLAIM = "Use of example-drug increases the risk of hepatic injury in older patients."


def argued_records(paper: Paper) -> dict[str, dict]:
    return {words: record for words, record in rested(paper).items()
            if record["kind"] == "argued"}  # fmt: skip


def with_claims(project: Path) -> None:
    main = project / "manuscript" / "main.md"
    text = main.read_text(encoding="utf-8")
    assert text.count("{{figure.forest}}\n") == text.count("\n# Data availability") == 1
    text = text.replace("{{figure.forest}}\n", f"{{{{figure.forest}}}}\n\n{RESULTS_CLAIM}\n")
    text = text.replace("\n# Data availability", f"\n{DISCUSSION_CLAIM}\n\n# Data availability")
    main.write_text(text, encoding="utf-8")


@needs_pandoc
def test_a_sentence_nothing_checks_says_why_with_its_claim_words(project: Path) -> None:
    """Each sentence of the Results and the Discussion that claims and rests on neither a result
    nor a citation, the ones G8 counts, is marked with its part and its words of the claim
    ladder with their rungs (Basile, 2026-12-18: "Why, with its claim words")."""
    from manuscript_guard.gates.interpretation import read_paper

    assert argued_records(render(load_project(project)[0])) == {}
    with_claims(project)
    loaded = load_project(project)[0]
    found = argued_records(render(loaded))
    counted = [one.sentence for one in read_paper(loaded).found if not one.rests]
    assert sorted(found) == sorted(counted) == sorted([RESULTS_CLAIM, DISCUSSION_CLAIM])
    results, discussion = found[RESULTS_CLAIM], found[DISCUSSION_CLAIM]
    assert set(discussion) == {"id", "kind", "part", "words"}
    assert (results["part"], discussion["part"]) == ("results", "discussion")
    assert results["words"] == [{"word": "associated", "rung": "association"}]
    assert discussion["words"] == [{"word": "increases", "rung": "effect"}]


@needs_pandoc
def test_a_sentence_of_the_supplement_nothing_checks_is_marked_as_well(project: Path) -> None:
    """The supplement's Results and Discussion are read as G8 reads them (the supplement has the
    paper's rules)."""
    supplement = project / "manuscript" / "supplementary" / "S2_controls.md"
    said = "Example-drug causes hepatic injury."
    supplement.write_text(supplement.read_text(encoding="utf-8") + f"\n## Discussion\n\n{said}\n",
                          encoding="utf-8")  # fmt: skip
    found = argued_records(render(load_project(project)[0]))
    assert found[said]["part"] == "discussion"
    assert found[said]["words"] == [{"word": "causes", "rung": "causation"}]


@needs_pandoc
def test_a_negated_or_hedged_sentence_nothing_checks_is_not_said_to_claim(project: Path) -> None:
    """A negation, a hedge or a limit in the sentence is named with its words of the ladder, by
    its list and without saying what it bears on, and the page never says the sentence claims
    what they name: "was not associated" claims no association (round 1 of #1175), "no fewer
    than" negates nothing (round 2), and "failed to reduce" claims no effect (round 3)."""
    negated = "Exposure was not associated with hepatic injury."
    hedged = "Example-drug may increase the risk of hepatic injury."
    main = project / "manuscript" / "main.md"
    text = main.read_text(encoding="utf-8")
    main.write_text(text.replace("{{figure.forest}}\n", f"{{{{figure.forest}}}}\n\n{negated}\n")
                    .replace("\n# Data availability", f"\n{hedged}\n\n# Data availability"),
                    encoding="utf-8")  # fmt: skip
    found = argued_records(render(load_project(project)[0]))
    assert found[negated]["words"] == [{"word": "not", "kind": "negation"},
                                       {"word": "associated", "rung": "association"}]
    assert found[hedged]["words"] == [{"word": "may", "kind": "hedge"},
                                      {"word": "increase", "rung": "effect"}]
    # Named by its list and nothing more: "no fewer than" negates nothing (round 2 of #1175).
    # And no sentence is said to claim what its words name: "failed to reduce" uses no word of
    # the lists and claims no effect (round 3).
    page = TEMPLATE.read_text(encoding="utf-8")
    assert 'const KIND = { negation: "a negation", hedge: "a hedge", limit: "a limit" };' in page
    panel = page[page.index("function argumentHtml("):page.index("const FINDING = {")]
    assert "its claim words are ` +\n    `${named.join(\" and \")}; it binds no result" in panel
    assert "it claims ${" not in panel and "claims an" not in panel
    assert "negated" not in panel and "speaks of" not in panel


def test_the_margin_counts_what_nothing_checks_in_the_exempt_tier_s_amber() -> None:
    """In the amber of a number nobody checked, not the red of what is wrong (Basile,
    2026-12-18: "Amber, like an exempt number")."""
    page = TEMPLATE.read_text(encoding="utf-8")
    assert 'r.kind === "argued"' in page and "argumentHtml(el, r, shown)" in page
    assert '`${plural(argued, "claim")} unchecked`, "unchecked"' in page
    assert ".mg-rests .unchecked { background: #fff0b3; }" in page
