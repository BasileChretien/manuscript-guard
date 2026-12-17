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
from pathlib import Path

import pytest
from test_checking import PIXEL, write_items

from manuscript_guard import cli
from manuscript_guard.checking import bundle, load_items
from manuscript_guard.checking.bundle import TEMPLATE, build_page, why_replaced
from manuscript_guard.checking.reading import Figure, Paper, ReadingError, render
from manuscript_guard.contracts import load_project

pytestmark = pytest.mark.paper_view
needs_pandoc = pytest.mark.skipif(shutil.which("pandoc") is None, reason="pandoc is not here")

#: Every attribute pandoc writes of a tree the view cleaned, and the view's own.
ATTRIBUTES = frozenset({"id", "class", "href", "title", "alt", "src", "style", "role",
                        "data-mark", "data-figure", "data-cites", "colspan", "rowspan",
                        "start", "type", "aria-hidden"})  # fmt: skip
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
    assert html.count('<article class="mg-doc">') == 2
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
    assert render(loaded).marks == tuple(marks)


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
    why = {figure.named: figure.why for figure in paper.figures}
    assert "the page loads nothing else" in why["p.png"]
    assert "the page loads nothing else" in why["outside.png"]
    assert "a browser does not show a .tif picture" in why["forest.tif"]
    assert why["forest.png"] == ""
    assert any("outside.png is not shown" in line for line in paper.said)


def test_the_page_fills_a_figure_only_from_its_own_data_and_opens_links_apart() -> None:
    page = TEMPLATE.read_text(encoding="utf-8")
    assert r"/^data:image\/(png|jpeg|gif|webp|svg\+xml);base64,/.test(f.src" in page
    assert 'a.target = "_blank"; a.rel = "noopener noreferrer"' in page
    assert 'gone.textContent = `${f.name || "A figure"} is not in this file' in page
    # No answer is recorded while the paper is read: no item is in front of the person.
    assert 'if (document.body.classList.contains("reading")) {' in page


# ----------------------------------------------------------------- the page follows the paper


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
