"""What the build, `verify` and a document's reading for hidden text say keeps its pattern and
its values (`said`), as `test_said.py` holds the other areas."""

from __future__ import annotations

import importlib
import json
import subprocess
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest

from manuscript_guard import cli_build, crossref, verify
from manuscript_guard.build import (
    blinding,
    document,
    hidden_text,
    latex_check,
    latex_out,
    latex_values,
    reading,
    tex_check,
)
from manuscript_guard.hidden.screen import described
from manuscript_guard.hidden.word import BACKGROUND, HIDDEN, TO_A_MODEL, Hidden
from manuscript_guard.said import Said, made_of, say
from manuscript_guard.sent.keys import WITHHELD
from manuscript_guard.text.placeholders import parse

# The package gives the function `assemble` under the module's own name.
assemble = importlib.import_module("manuscript_guard.build.assemble")

TOKEN = "ghp_" + "a1B2c3D4e5F6g7H8i9J0k1L2m3N4o5P6q7R8"
DOCX = Path("manuscript.docx")
WORD = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
AUTHORS = {
    "authors": [
        {"given": "Ada", "family": "Example", "orcid": "0000-0001-2345-6789",
         "email": "ada@example.org"},
        {"given": "Sean", "family": "O'Brien", "email": "sean.o'brien@example.org"},
        {"given": "Mary", "family": "Absent", "orcid": "0000-0009-8765-4321",
         "email": "mary@example.org"},
    ],
    "affiliations": [{"text": "Department of Invented Studies, Oslo"},
                     {"text": "Institute of Unnamed Matters, Bergen"}],
}  # fmt: skip


def _values(said: str | None) -> list[str]:
    """Every text among the values of a sentence, those of a sentence inside it too."""
    if not isinstance(said, Said):
        return []
    held: list[str] = []
    for value in said.values.values():
        for one in value if isinstance(value, (list, tuple)) else [value]:
            held += _values(one) if isinstance(one, Said) else [str(one)]
    return held


def _docx(path: Path, body: str, **parts: str) -> Path:
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("word/document.xml",
                         f'<w:document xmlns:w="{WORD}"><w:body>{body}</w:body></w:document>')
        for name, text in parts.items():
            archive.writestr(f"docProps/{name}.xml", text)
    return path


def _project(root: Path = Path("paper"), **paper) -> SimpleNamespace:
    return SimpleNamespace(paper=paper, root=root, path=lambda name: root / name, authors=AUTHORS,
                           setting=paper.get, target_journal=None)  # fmt: skip


# ---------------------------------------------------------------------- the blind check


@pytest.mark.parametrize("kind", ["double", "triple"])
def test_the_blind_check_s_values_hold_no_name_its_text_leaves_out(
    kind: str, tmp_path, monkeypatch
) -> None:
    """The finding names what the document holds, and `authors.yaml` holds more: an author, an
    address and an institution that are not in it reach no part of the finding."""
    from manuscript_guard.gates import journal

    core = ('<c:coreProperties xmlns:c="http://schemas.openxmlformats.org/package/2006/metadata/'
            'core-properties" xmlns:d="http://purl.org/dc/elements/1.1/"><d:creator>Ada Example'
            "</d:creator></c:coreProperties>")  # fmt: skip
    text = ("By Ada Example (ada@example.org, 0000-0001-2345-6789) and sean.o'brien@example.org, "
            "Department of Invented Studies. O'Brien alone.")  # fmt: skip
    path = _docx(tmp_path / "m.docx", f"<w:p><w:r><w:t>{text}</w:t></w:r></w:p>", core=core)
    monkeypatch.setattr(journal, "blinding", lambda _project: kind)
    monkeypatch.setattr(blinding, "_figures", lambda _project: [])
    found = blinding.check_blinded(_project(tmp_path), path).findings
    assert [one.code for one in found] == [blinding.CODE] * 6 + [blinding.FAMILY_CODE]
    for one in found:
        printed = f"{one.message}\n{one.hint}"
        for value in (*_values(one.message), *_values(one.hint)):
            assert value in printed
        whole = json.dumps(one.as_dict(), ensure_ascii=False)
        for absent in ("Mary", "Absent", "8765", "Unnamed Matters", "Oslo", "Bergen"):
            assert absent not in whole
        # One finding says one name, and not who else is in the document.
        assert sum(name in whole for name in ("Ada Example", "O'Brien", "sean.o'brien",
                                              "ada@", "2345", "Invented Studies")) == 1  # fmt: skip


def test_a_name_an_orcid_id_and_a_place_are_apart_in_the_blind_check() -> None:
    wanted = blinding.sought(AUTHORS)
    text = "Ada Example, 0000-0001-2345-6789, sean.o'brien@example.org"
    places = [(blinding._THE_TEXT, text)]
    name, orcid, email = blinding.found_in(places, wanted, "double", DOCX).findings
    assert made_of(name.message) == {
        "pattern": "{what} is in {where} of {file}, and the journal's review is {kind}-blind",
        "values": {"what": "'Ada Example'", "where": {"pattern": "the text", "values": {}},
                   "file": "manuscript.docx", "kind": {"pattern": "double", "values": {}}},
    }  # fmt: skip
    assert orcid.message.startswith("'the ORCID iD 0000-0001-2345-6789' is in the text of ")
    assert made_of(orcid.message)["values"]["what"] == {
        "pattern": "'{what}'",
        "values": {"what": {"pattern": "the ORCID iD {value}",
                            "values": {"value": "0000-0001-2345-6789"}}}}  # fmt: skip
    # Python's `repr` turns to double quotes round an apostrophe, and so does the pattern.
    assert email.message.startswith('"the e-mail address sean.o\'brien@example.org" is in ')
    assert made_of(email.message)["values"]["what"]["pattern"] == '"{what}"'


def test_a_name_with_both_quotes_is_shown_as_it_was() -> None:
    what = say("the e-mail address {value}", value="a'b\"c")
    assert blinding._quoted(what) == repr(str(what))
    assert not isinstance(blinding._quoted(what), Said)


def test_the_hint_of_a_family_name_alone_takes_the_place_s_own() -> None:
    families = blinding.family_names(AUTHORS)
    places = [(say("a figure ({file})", file="f.svg"), "Example"), (blinding._THE_TEXT, "Example")]
    figure, text = blinding._alone(places, families, [], "double", DOCX).findings
    assert made_of(figure.hint) == {
        "pattern": "where it names the author: {remedy}; a word, or another person of that name, "
        "needs nothing",
        "values": {"remedy": {"pattern": "draw the figure again without it", "values": {}}}}
    assert made_of(figure.message)["values"]["where"] == {
        "pattern": "a figure ({file})", "values": {"file": "f.svg"}}  # fmt: skip
    assert text.hint == blinding._ALONE_HINT


def test_a_document_the_blind_check_cannot_read_is_told_from_another_check_s(
    tmp_path, monkeypatch
) -> None:
    """`build` asks it by the words of `UNREAD_FOR`, which the pattern writes out."""
    from manuscript_guard.gates import journal

    path = tmp_path / "m.docx"
    path.write_bytes(b"no archive")
    monkeypatch.setattr(journal, "blinding", lambda _project: "double")
    (found,) = blinding.check_blinded(_project(tmp_path), path).findings
    assert cli_build._of_blind_check(found)
    assert made_of(found.message)["values"]["file"] == "m.docx"
    (other,) = document._verify_live_fields(path).findings
    assert not cli_build._of_blind_check(other)
    assert made_of(other.message)["pattern"] == "could not inspect the built document: {error}"


# --------------------------------------------------------------------- tokens and keys


def _of_a_mail() -> object:
    wanted = blinding.sought({"authors": [{"email": TOKEN}]})
    return blinding.found_in([("the text", TOKEN)], wanted, "double", DOCX).findings[0]


def _of_hidden_text() -> object:
    item = Hidden(HIDDEN, say("the body"), TOKEN, say("hidden by its own formatting"), "p")
    return hidden_text._finding(item, DOCX)


def _of_tex() -> object:
    return tex_check.findings_of([f"\\key{{{TOKEN}}}"], [], [("a.md", "x")], ["x"], [DOCX])[0]


def _of_layout() -> object:
    return document.does_nothing([f"\\label{{{TOKEN}}}"], [("a.md", "x")], ["x"]).findings[0]


def _of_a_script_s_output() -> object:
    failed = say("{script} exited {status}\n{output}", script="a.py", status=1,
                 output=f"HTTP 401 for {TOKEN}")  # fmt: skip
    compared = verify.Comparison("a.json", ran=False, error=failed)
    return verify.to_report(verify.VerifyReport([compared])).findings[0]


def _of_a_value() -> object:
    compared = verify.Comparison("a.json", differed=(("k", ("x", "x"), (TOKEN, TOKEN)),))
    return verify.to_report(verify.VerifyReport([compared])).findings[0]


@pytest.mark.parametrize("made", [
    _of_a_mail, _of_hidden_text, _of_tex, _of_layout, _of_a_script_s_output, _of_a_value,
])  # fmt: skip
def test_a_token_is_withheld_from_the_values_as_from_the_text(made) -> None:
    found = made()
    whole = json.dumps(found.as_dict())
    assert TOKEN not in whole and TOKEN not in repr(_values(found.message))
    assert WITHHELD in found.message
    assert WITHHELD in json.dumps(made_of(found.message))


def test_a_password_a_script_prints_is_withheld_from_the_values_too() -> None:
    secret = "hunter2-Xy7!pQ"
    failed = say("{script} exited {status}\n{output}", script="a.py", status=1,
                 output=f"cannot sign in with\npassword = \"{secret}\"")  # fmt: skip
    compared = verify.Comparison("a.json", ran=False, error=failed)
    (found,) = verify.to_report(verify.VerifyReport([compared])).findings
    assert WITHHELD in found.message and secret not in json.dumps(found.as_dict())


# ------------------------------------------------------------------------- hidden text


def test_hidden_text_says_where_how_and_that_a_model_is_addressed_apart() -> None:
    where = say("{part}, paragraph {number}", part=say("the body"), number=3)
    how = say("{colour} text on {behind} ({back})", colour="#fff", behind=say("the page"),
              back="#fff")  # fmt: skip
    said = described(Hidden(BACKGROUND, where, "it's", how, "p", model="rule"))
    assert said == ("the body, paragraph 3: text too close in colour to what is behind it to be "
                    "read, #fff text on the page (#fff): \"it's\"; its words are addressed to a "
                    "model")  # fmt: skip
    made = made_of(said)
    assert made["pattern"] == "{where}: {what}: {text}; its words are addressed to a model"
    assert made["values"]["where"]["values"]["part"] == {"pattern": "the body", "values": {}}
    assert made["values"]["what"]["pattern"].startswith("text too close in colour")
    assert described(Hidden(TO_A_MODEL, where, "x", how, "p")).pattern == "{where}: {how}: {text}"


def test_a_name_that_does_not_print_is_escaped_in_the_value(tmp_path) -> None:
    """A part's or a style's name could turn the direction of a terminal's text: escaped, the
    sentence keeps its pattern."""
    unseen = chr(0x202E)
    said = described(Hidden(HIDDEN, f"a{unseen}b", "x", say("hidden by the style {styles}",
                                                            styles="'s'"), "p"))  # fmt: skip
    assert said.startswith("a\\u202eb: hidden by the style 's': 'x'")
    assert made_of(said)["values"]["where"] == "a\\u202eb"
    path = tmp_path / f"m{unseen}.docx"
    path.write_bytes(b"no archive")
    (found,) = hidden_text.check_hidden_text(path).findings
    assert unseen not in json.dumps(found.as_dict()["message"], ensure_ascii=False)
    assert made_of(found.message)["values"]["file"] == "m\\u202e.docx"


def test_what_hides_a_text_in_word_is_a_sentence(tmp_path) -> None:
    hidden = "<w:r><w:rPr><w:vanish/></w:rPr><w:t>unseen</w:t></w:r>"
    white = '<w:r><w:rPr><w:color w:val="FFFFFF"/></w:rPr><w:t>white</w:t></w:r>'
    many = f"<w:p>{hidden}</w:p>" * (hidden_text.SHOWN + 2)
    path = _docx(tmp_path / "m.docx",
                 f"<w:p><w:r><w:t>Seen</w:t></w:r>{white}</w:p>{many}")  # fmt: skip
    first, second, *_rest, last = hidden_text.check_hidden_text(path).findings
    assert made_of(first.message)["values"]["where"] == {
        "pattern": "{part}, paragraph {number}, which begins {words}",
        "values": {"part": {"pattern": "the body", "values": {}}, "number": 1,
                   "words": "'Seen'"}}  # fmt: skip
    assert made_of(second.message)["values"]["what"] == {
        "pattern": "hidden by its own formatting", "values": {}}  # fmt: skip
    assert made_of(last.message) == {
        "pattern": "and {count} more places like these", "values": {"count": 3}}  # fmt: skip


def test_a_document_that_hides_nothing_is_read_without_a_sentence_for_each_paragraph(
    tmp_path, monkeypatch
) -> None:
    """A place is put in words where something is found: a paper has thousands of paragraphs, and
    as many strings in its other parts, and wording each took a quarter of the reading again."""
    from manuscript_guard.hidden import word

    made: list[str] = []
    monkeypatch.setattr(word, "say", lambda pattern, **values: made.append(pattern) or
                        say(pattern, **values))  # fmt: skip
    seen = "".join(f"<w:p><w:r><w:t>Paragraph {n} is seen.</w:t></w:r></w:p>" for n in range(40))
    custom = "<r>" + "<v>words nobody hides, worth reading</v>" * 40 + "</r>"
    clean = _docx(tmp_path / "clean.docx", seen, custom=custom)
    assert not hidden_text.check_hidden_text(clean).findings and made == []
    hidden = "<w:p><w:r><w:rPr><w:vanish/></w:rPr><w:t>unseen</w:t></w:r></w:p>"
    (found,) = hidden_text.check_hidden_text(_docx(tmp_path / "one.docx", seen + hidden)).findings
    assert "paragraph 41: hidden by its own" in found.message
    assert [one for one in made if "paragraph" in one] == ["{part}, paragraph {number}"]


# --------------------------------------------------------------- TeX, and what the build says


def test_tex_the_word_writer_leaves_out_is_one_sentence_the_build_and_check_share() -> None:
    read, built = [("a.md", "x \\approx {{results.n}}")], ["x \\approx 3"]
    (found,) = tex_check.findings_of(["\\approx 3", "\\approx 3"], [], read, built, [Path("a.md")])
    assert made_of(found.message) == {
        "pattern": "pandoc reads as TeX {tex}, which the Word writer leaves out of the document "
        "with whatever the command takes after it",
        "values": {"tex": {
            "pattern": "{tex}, and {count} more like it",
            "values": {"count": 1, "tex": {"pattern": "{tex} ({file}:{line})",
                                           "values": {"tex": "`\\approx 3`", "file": "a.md",
                                                      "line": 1}}}}}}  # fmt: skip
    (html,) = tex_check.findings_of([reading.Html("<b and c>")], [], [("a.md", "a<b and c>d")],
                                    ["a<b and c>d"], [Path("a.md")])  # fmt: skip
    assert made_of(html.message) == {
        "pattern": "pandoc reads as HTML {html}, which the Word writer leaves out of the document "
        "with the words in it",
        "values": {"html": {
            "pattern": "{tex} ({file}:{line})",
            "values": {"tex": "`<b and c>`", "file": "a.md", "line": 1}}}}  # fmt: skip
    refused = reading._tex_left_out(["\\approx 3", "\\b"], read, built)
    assert refused.startswith("as TeX `\\approx 3` (a.md:1), and 1 more after it, which the Word")
    assert reading._tex_left_out([], read, built) is None


@pytest.mark.parametrize(("piece", "said"), [
    ("", "a macro that leaves nothing of the text it takes"),
    ("\\nowhere", "{tex} (not found as written in a source: a macro or a value makes it)"),
    ("\\given", "{tex} ({file}, where a value or a table puts it)"),
])  # fmt: skip
def test_where_a_piece_of_tex_stands_is_a_pattern_for_each_case(piece: str, said: str) -> None:
    whole, _remedy = reading.tex_said(piece, [("a.md", "x")], ["x \\given"])
    assert whole.values["tex"].pattern == said


@pytest.mark.parametrize("times", [1, 3])
def test_a_layout_command_is_counted_apart(times: int) -> None:
    (found,) = document.does_nothing(["\\newpage"] * times, [("a.md", "\\newpage")], ["\\newpage"],
                                     Path("m.docx")).findings  # fmt: skip
    made = made_of(found.message)
    assert made["pattern"] == (
        "{command} does nothing in a Word document, nor do {count} more like it" if times > 1
        else "{command} does nothing in a Word document")  # fmt: skip
    assert made["values"].get("count") == (times - 1 or None)
    assert "`{=latex}`" in found.hint and "{{=latex}}" in made_of(found.hint)["pattern"]


@pytest.mark.parametrize("failure", [
    subprocess.TimeoutExpired("pandoc", 1), OSError("denied"), RecursionError(), None,
])  # fmt: skip
def test_tex_not_judged_names_the_document_it_was_not_judged_in(failure, monkeypatch) -> None:
    def tex_read(*_given):
        if failure is not None:
            raise failure

    monkeypatch.setattr(reading, "tex_read", tex_read)
    monkeypatch.setattr(tex_check, "_front_matter", lambda *_a, **_k: "")
    for supplementary, name in ((False, "the manuscript"), (True, "the supplement")):
        found = tex_check._document(_project(), [], "pandoc", supplementary=supplementary)
        (note,) = found.findings
        assert note.code == tex_check.NOT_JUDGED
        assert made_of(note.message)["values"]["document"] == {"pattern": name, "values": {}}


@pytest.mark.parametrize("count", [1, 3, 5])
def test_works_cited_by_identifier_are_listed_and_the_rest_counted(count: int) -> None:
    note = document.citeproc_note(tuple(f"k{n}" for n in range(count)), supplement=False)
    made = made_of(note.message)
    assert ("by its identifier" if count == 1 else "by their identifiers") in made["pattern"]
    works = made["values"]["works"]
    assert works == (
        [f"@k{n}" for n in range(count)] if count < 4
        else {"pattern": "{works} and {count} more",
              "values": {"works": ["@k0", "@k1", "@k2"], "count": 2}})  # fmt: skip


def test_citations_that_are_text_are_counted_with_a_pattern_for_one(tmp_path) -> None:
    path = _docx(tmp_path / "m.docx", "ZOTERO_ITEM ZOTERO_ITEM")
    (one,) = document._verify_live_fields(path, 3).findings
    (more,) = document._verify_live_fields(path, 4).findings
    assert one.message.startswith("1 of the 3 citations is plain text")
    assert made_of(more.message)["values"] == {"count": 2, "total": 4}
    assert made_of(more.message)["pattern"].startswith("{count} of the {total} citations are ")


def test_a_nocite_a_document_does_not_print_lists_the_works() -> None:
    item = SimpleNamespace(nocite=("@a, @b",), path=Path("m.md"))
    (live,) = document.nocite_not_live([item], ()).findings
    assert made_of(live.message)["values"]["works"] == {
        "pattern": "{works}, which nothing cites", "values": {"works": ["@a", "@b"]}}  # fmt: skip
    (left,) = latex_out._nocite_not_in_template(_project(), "main.tex", {"*"}, {"*"})
    assert made_of(left.message)["values"] == {
        "file": "main.tex", "works": {"pattern": "every entry of references.bib", "values": {}},
        "out": {"pattern": "some of them", "values": {}}}  # fmt: skip
    (printed,) = latex_out._nocite_not_in_template(_project(), "main.tex", {"a", "b"}, set())
    assert made_of(printed.message)["values"] == {"file": "main.tex", "works": ["@a", "@b"]}


# ------------------------------------------------------------ the sources, before the build


def test_the_hints_of_a_header_s_unprinted_key_open_alike() -> None:
    """Each is written whole, so that a translation has the sentence and not two halves."""
    opening = "the build writes the document's header from paper.yaml and leaves this block out: "
    keys = ("keywords", "short_title", "running_title", "subtitle")
    hints = [assemble._unprinted_hint(key, supplementary=either)
             for key in keys for either in (False, True)]  # fmt: skip
    assert all(hint.startswith(opening) for hint in hints)
    assert len(set(hints)) == 4
    assert assemble._unprinted_hint("keywords", supplementary=True).endswith(
        "move the words into the supplement's text if they are wanted there, or delete the key")
    # A key paper.yaml prints from nowhere is told the same in the paper and in the supplement.
    assert len({assemble._unprinted_hint("subtitle", supplementary=x) for x in (0, 1)}) == 1


def test_a_line_a_source_may_not_hold_is_said_of_its_file() -> None:
    text = "a\n---\n\n```{r}\nx\n```\n\n- i <!-- c\n\n d -->\n"
    found = assemble.refused_shapes(Path("m/main.md"), text)
    assert {one.code for one in found} >= {"rule-opens-a-block", "unclear-fence", "unclear-comment"}
    assert all(made_of(one.message)["values"] == {"file": "main.md"} for one in found)


@pytest.mark.parametrize("kind", crossref.KINDS)
def test_a_ref_with_no_number_says_so_of_a_table_and_of_a_figure_apart(kind: str) -> None:
    def numbers(placed=(), by_hand=()) -> crossref.Numbers:
        shown = tuple(crossref.Display(kind, "a", False, n) for n in placed)
        return crossref.Numbers({(kind, "a"): shown}, {}, frozenset(by_hand), {}, {})

    (binding,), _ = parse(f"{{{{ref.{kind}.a}}}}")
    nothing, twice, by_hand = (
        numbers().display(binding), numbers((1, 2)).display(binding),
        numbers((1,), [(False, kind)]).display(binding))  # fmt: skip
    assert made_of(nothing.message) == {
        "pattern": f"{{binding}} names a {kind} nothing places",
        "values": {"binding": f"{{{{ref.{kind}.a}}}}"}}  # fmt: skip
    assert made_of(twice.message)["values"]["count"] == 2
    assert made_of(by_hand.message)["values"]["why"] == {
        "pattern": f"{{document}} also places a {kind} by hand",
        "values": {"document": {"pattern": "the main text", "values": {}}}}  # fmt: skip
    assert f"every {kind} of" in made_of(by_hand.hint)["pattern"]
    # G2 reads the message by the name it had.
    assert by_hand.why is by_hand.message


# -------------------------------------------------------------------- LaTeX, and a re-run


def test_what_the_values_file_cannot_print_is_said_by_the_error_it_raises() -> None:
    with pytest.raises(latex_values.NotPrintable) as raised:
        latex_values.escaped(chr(0x2248), "results.p")
    assert str(raised.value) == raised.value.message
    assert made_of(raised.value.message)["values"] == {
        "binding": "results.p", "character": repr(chr(0x2248)), "code": "2248"}  # fmt: skip
    _entries, (figure,) = latex_values.entries(
        Path(), {}, SimpleNamespace(tables={}, steps=()), {"f": None})  # fmt: skip
    assert made_of(figure.message)["values"] == {
        "binding": "figure.f", "formats": list(latex_values.PDFLATEX_FIGURES)}  # fmt: skip


@pytest.mark.parametrize(("code", "end", "stopped", "hint"), [
    ("tex-refused", 9, True, latex_check._SKIPPED_HINT),
    ("tex-refused", -1, False, latex_check._TREE_HINT),
    ("tex-refused", -1, True, latex_check._HINTS.get("tex-refused")),
    ("no-such-code", -1, True, None),
])  # fmt: skip
def test_the_hint_of_a_latex_refusal_is_its_kind_s(code, end, stopped, hint) -> None:
    refusal = SimpleNamespace(code=code, end=end)
    assert latex_check._hint(refusal, stopped=stopped) == hint


def test_a_script_that_failed_says_why_as_a_sentence_of_its_own() -> None:
    late = verify.timed_out("a.py", 60, verify.time_limit(_project())[1])
    result = verify.VerifyReport([verify.Comparison("a.json", ran=False, error=late)])
    (found,) = verify.to_report(result).findings
    made = made_of(found.message)
    assert made["pattern"] == "{fragment}: {error}"
    assert made["values"]["error"]["values"]["source"] == {"pattern": "the default", "values": {}}
    assert "`verify: {timeout: SECONDS}`" in found.message


@pytest.mark.parametrize("seeds", [(), ("seed",), ("seed", "seed.b")])
def test_a_re_run_that_differs_lists_the_seeds_it_declares(seeds: tuple[str, ...]) -> None:
    compared = verify.Comparison("a.json", differed=(("k", (1, "1"), (2, "2")),), seeds=seeds)
    (found,) = verify.to_report(verify.VerifyReport([compared])).findings
    assert made_of(found.message)["values"] == {
        "fragment": "a.json", "key": "k", "was": "(1, '1')", "now": "(2, '2')"}  # fmt: skip
    if seeds:
        assert made_of(found.hint)["values"] == {"seeds": list(seeds)}
        assert f"it declares {', '.join(seeds)}: check" in found.hint
    else:
        assert made_of(found.hint) is None


def test_a_re_run_on_other_software_names_both_versions() -> None:
    compared = verify.Comparison(
        "a.json", environment=(("software.R", ("4.3", "4.3"), ("4.4", "4.4")),),
        session=("R", "4.3.1", "4.4.0"), interpreter=("R", "4.4.0", "Rscript"))  # fmt: skip
    software, session, locked = verify.to_report(
        verify.VerifyReport([compared], r_pinned="4.3.1")).findings
    assert made_of(software.message)["values"] == {
        "fragment": "a.json", "software": "R", "now": "4.4", "was": "4.3"}  # fmt: skip
    assert made_of(session.message)["values"] == {
        "fragment": "a.json", "language": "R", "now": "4.4.0", "was": "4.3.1"}  # fmt: skip
    assert made_of(locked.hint)["values"] == {
        "version": "4.3", "variable": verify.RSCRIPT_VARIABLE}  # fmt: skip


def test_what_verify_records_for_check_is_the_text_of_a_warning(tmp_path) -> None:
    from manuscript_guard.assurance import record_verified

    (tmp_path / "results").mkdir()
    compared = verify.Comparison("a.json", session=("R", "4.3.1", "4.4.0"))
    written = record_verified(_project(tmp_path), verify.VerifyReport([compared]))
    (kept,) = json.loads(written.read_text(encoding="utf-8"))["environment"]
    assert kept["message"] == ("a.json: the re-run used R 4.4.0, and the results on disk were "
                               "written with R 4.3.1")  # fmt: skip


def test_a_flag_a_co_author_left_open_says_there_is_no_note(tmp_path, monkeypatch) -> None:
    from manuscript_guard import cli
    from manuscript_guard.checking import recap, store

    (tmp_path / "decisions.csv").write_text("x", encoding="utf-8")
    monkeypatch.setattr(store, "decisions_path", lambda _root: tmp_path / "decisions.csv")
    monkeypatch.setattr(cli, "_checking_items", lambda *_a: [])
    monkeypatch.setattr(recap, "earlier_for", lambda _project: None)
    monkeypatch.setattr(recap, "make", lambda *_a, **_k: SimpleNamespace(text="t"))
    flags = [SimpleNamespace(by="A", status="wrong", title="", id="i1", note=note)
             for note in ("", f"see {TOKEN}")]  # fmt: skip
    monkeypatch.setattr(recap, "flags_of", lambda *_a: flags)
    empty, noted = cli_build._coauthor_verification(_project(tmp_path)).flags.findings
    assert made_of(empty.message)["values"] == {
        "person": "A", "status": "'wrong'", "item": "i1",
        "note": {"pattern": "no note", "values": {}}}  # fmt: skip
    assert made_of(noted.message)["values"]["note"] == f"see {WITHHELD}"
    assert TOKEN not in json.dumps(noted.as_dict())
