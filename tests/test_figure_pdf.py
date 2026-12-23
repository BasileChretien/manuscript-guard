"""The fonts, text and lines of a PDF figure (`gates/figure_pdf.py`)."""

from __future__ import annotations

from pathlib import Path

import pytest
from generated import pdf_document

from manuscript_guard.gates.figure_pdf import parse_pdf, read_pdf

TYPE3 = b"<< /Type /Font /Subtype /Type3 /BaseFont /ABCDEF+DejaVuSans >>"
HELVETICA = b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"
TRUETYPE = (b"<< /Type /Font /Subtype /TrueType /BaseFont /Arial /FontDescriptor {n} 0 R >>\n"
            b"endobj\n{n} 0 obj\n<< /Type /FontDescriptor /FontName /Arial /FontFile2 9 0 R >>")
TYPE0 = (b"<< /Type /Font /Subtype /Type0 /BaseFont /Sans /DescendantFonts [{n} 0 R] >>\n"
         b"endobj\n{n} 0 obj\n<< /Type /Font /Subtype /CIDFontType2 /FontDescriptor 30 0 R >>\n"
         b"endobj\n30 0 obj\n<< /Type /FontDescriptor /FontFile2 9 0 R >>")
TYPE0_BARE = (b"<< /Type /Font /Subtype /Type0 /BaseFont /Bare /DescendantFonts [{n} 0 R] >>\n"
              b"endobj\n{n} 0 obj\n<< /Type /Font /Subtype /CIDFontType0 /FontDescriptor 31 0 R"
              b" >>\nendobj\n31 0 obj\n<< /Type /FontDescriptor >>")  # fmt: skip


@pytest.mark.parametrize(
    ("content", "sizes"),
    [
        (b"BT /F1 10 Tf 0 0 Td (a) Tj ET", [10.0]),
        (b"q 0.5 0 0 0.5 0 0 cm BT /F1 10 Tf (a) Tj ET Q", [5.0]),
        (b"BT /F1 1 Tf 8 0 0 8 30 40 Tm (a) Tj ET", [8.0]),
        # A text turned a quarter keeps its size; one under a scale of 2 and 0.5 is half.
        (b"BT /F1 10 Tf 0 1 -1 0 0 0 Tm (a) Tj ET", [10.0]),
        (b"q 2 0 0 0.5 0 0 cm BT /F1 10 Tf (a) Tj ET Q", [5.0]),
        (b"q 2 0 0 2 0 0 cm Q BT /F1 10 Tf (a) Tj ET", [10.0]),
        (b"BT /F1 9 Tf [(a) -100 (b)] TJ (c) ' ET", [9.0, 9.0]),
        # A size set before a q is the size after its Q.
        (b"BT /F1 7 Tf ET q BT /F1 12 Tf ET Q BT (a) Tj ET", [7.0]),
    ],
)
def test_a_text_s_size_is_carried_through_every_transform(content: bytes, sizes: list) -> None:
    figure = parse_pdf(pdf_document(content))
    assert figure is not None
    assert [round(size, 9) for _text, size in figure.texts] == sizes


@pytest.mark.parametrize(
    ("content", "widths"),
    [
        (b"0.5 w 0 0 m 1 1 l S", [0.5]),
        (b"0 0 m 1 1 l S", [1.0]),
        (b"q 3 0 0 3 0 0 cm 0.5 w 0 0 m 1 1 l S Q", [1.5]),
        # A filled path draws no line; one filled and stroked does.
        (b"0.5 w 0 0 m 1 1 l 1 0 l f", []),
        (b"0.5 w 0 0 m 1 1 l 1 0 l B", [0.5]),
        # A hairline, as thin as the printer draws.
        (b"0 w 0 0 m 1 1 l S", [0.0]),
    ],
)
def test_a_line_s_width_is_carried_through_every_transform(content: bytes, widths: list) -> None:
    figure = parse_pdf(pdf_document(content))
    assert figure is not None
    assert [round(width, 9) for width in figure.lines] == widths


def test_a_form_draws_under_its_matrix_and_where_it_is_drawn() -> None:
    document = pdf_document(
        b"q 2 0 0 2 0 0 cm /X1 Do Q",
        forms={"X1": (b"BT /F1 4 Tf (a) Tj ET 0.25 w 0 0 m 1 1 l S", "1.5 0 0 1.5 0 0")},
    )
    figure = parse_pdf(document)
    assert figure is not None
    assert [round(s, 9) for _t, s in figure.texts] == [12.0]
    assert [round(w, 9) for w in figure.lines] == [0.75]


@pytest.mark.parametrize(
    ("fonts", "said"),
    [
        ({"F1": TYPE3}, [("ABCDEF+DejaVuSans", "Type3", True)]),
        ({"F1": HELVETICA}, [("Helvetica", "Type1", False)]),
        ({"F1": TRUETYPE}, [("Arial", "TrueType", True)]),
        ({"F1": TYPE0}, [("Sans", "Type0", True)]),
        ({"F1": TYPE0_BARE}, [("Bare", "Type0", False)]),
    ],
)
def test_each_font_says_whether_it_is_type_3_or_not_in_the_pdf(fonts: dict, said: list) -> None:
    figure = parse_pdf(pdf_document(b"BT /F1 10 Tf (a) Tj ET", fonts))
    assert figure is not None
    assert [(f.name, f.subtype, f.embedded) for f in figure.fonts] == said


def test_a_font_inside_an_object_stream_is_read() -> None:
    figure = parse_pdf(pdf_document(b"BT /F1 10 Tf (a) Tj ET", {"F1": TYPE3}, packed=True))
    assert figure is not None
    assert [(f.name, f.subtype) for f in figure.fonts] == [("ABCDEF+DejaVuSans", "Type3")]


def test_a_page_not_compressed_is_read_and_one_under_another_filter_is_not() -> None:
    plain = parse_pdf(pdf_document(b"BT /F1 10 Tf (a) Tj ET", compress=False))
    assert plain is not None and [s for _t, s in plain.texts] == [10.0]
    # The same text, under a filter that is not read.
    data = b"BT /F1 10 Tf (a) Tj ET".hex().encode() + b">"
    hexed = pdf_document(data, compress=False).replace(
        b"<< /Length %d >>" % len(data), b"<< /Length %d /Filter /ASCIIHexDecode >>" % len(data)
    )
    figure = parse_pdf(hexed)
    assert figure is not None and figure.texts == []


def _pages(*kids: bytes) -> bytes:
    """A PDF whose page tree holds a page for each content of `kids`, in that order, each
    with its own font, F1 to Fn: Helvetica, then Times-Roman, then Courier."""
    named = (b"Helvetica", b"Times-Roman", b"Courier")
    count = len(kids)
    refs = b" ".join(b"%d 0 R" % (3 + i) for i in range(count))
    pages = [b"<< /Type /Page /Parent 2 0 R /Resources << /Font << /F%d %d 0 R >> >>"
             b" /Contents %d 0 R >>" % (i + 1, 3 + count + 2 * i, 4 + count + 2 * i)
             for i in range(count)]  # fmt: skip
    rest = []
    for i, content in enumerate(kids):
        rest += [b"<< /Type /Font /Subtype /Type1 /BaseFont /%s >>" % named[i], _stream(content)]
    return _raw(b"<< /Type /Catalog /Pages 2 0 R >>",
                b"<< /Type /Pages /Kids [%s] /Count %d /MediaBox [0 0 216 144] >>"
                % (refs, count), *pages, *rest)  # fmt: skip


def test_only_the_first_page_of_a_pdf_figure_is_read() -> None:
    """A known gap (DESIGN.md, Known gaps, "A PDF figure is read for its first page"): the
    second page's font, its 4 pt text and its hairline are not read."""
    first = b"BT /F1 10 Tf (a) Tj ET"
    second = b"BT /F2 4 Tf (b) Tj ET 0.1 w 0 0 m 1 1 l S"
    figure = parse_pdf(_pages(first, second))
    assert figure is not None
    assert (figure.texts, figure.lines) == ([("a", 10.0)], [])
    assert [font.name for font in figure.fonts] == ["Helvetica"]
    alone = parse_pdf(_pages(second))
    assert alone is not None and (alone.texts, alone.lines) == ([("b", 4.0)], [0.1])


def test_the_first_page_read_is_the_lowest_numbered_page_object() -> None:
    """A known gap (DESIGN.md, Known gaps, "A PDF figure is read for its first page"): with
    its page tree listing object 4 before object 3, the PDF's first page is object 4, and
    object 3 is the one read: its 10 pt text and its font, and nothing of object 4, neither
    its text nor its line nor its font. Object 4 is written first in the file as well, so
    the page read is neither the tree's first nor the file's, but the lowest-numbered."""
    import re

    document = _pages(b"BT /F1 10 Tf (a) Tj ET", b"BT /F2 4 Tf (b) Tj ET 0.1 w 0 0 m 1 1 l S")
    turned = document.replace(b"/Kids [3 0 R 4 0 R]", b"/Kids [4 0 R 3 0 R]")
    head, *objects = re.split(rb"(?=^\d+ 0 obj$)", turned, flags=re.MULTILINE)
    objects[2], objects[3] = objects[3], objects[2]
    turned = head + b"".join(objects)
    assert b"/Kids [4 0 R 3 0 R]" in turned
    assert turned.index(b"\n4 0 obj\n") < turned.index(b"\n3 0 obj\n")
    figure = parse_pdf(turned)
    assert figure is not None and (figure.texts, figure.lines) == ([("a", 10.0)], [])
    assert [font.name for font in figure.fonts] == ["Helvetica"]


def test_an_encrypted_pdf_figure_s_text_and_lines_are_not_read(monkeypatch) -> None:
    """A known gap (DESIGN.md, Known gaps, "A PDF figure is read for its first page"): the
    same page, written by pypdf as it is and encrypted, is read as it is and shows nothing
    once encrypted; its font, a name in a dictionary, is still listed. Its content is
    compressed before it is encrypted, as a plotting library writes it, so the encrypted
    stream is no Flate stream, and the document is the same bytes on every run."""
    import io
    import secrets

    pypdf = pytest.importorskip("pypdf")
    from pypdf.generic import ContentStream, DictionaryObject, NameObject

    # pypdf 7 draws the file's identifier at random, and the key is made from it.
    monkeypatch.setattr(secrets, "token_bytes", lambda count: bytes(range(count)))

    def written(encrypted: bool) -> bytes:
        writer = pypdf.PdfWriter()
        page = writer.add_blank_page(216, 144)
        font = DictionaryObject({NameObject("/Type"): NameObject("/Font"),
                                 NameObject("/Subtype"): NameObject("/Type1"),
                                 NameObject("/BaseFont"): NameObject("/Helvetica")})  # fmt: skip
        page[NameObject("/Resources")] = DictionaryObject(
            {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})}
        )
        content = ContentStream(None, None)
        content.set_data(b"BT /F1 10 Tf (a) Tj ET 0.5 w 0 0 m 1 1 l S")
        page.replace_contents(content)
        page.compress_content_streams()
        if encrypted:
            writer.encrypt("", "owner", algorithm="RC4-128")
        out = io.BytesIO()
        writer.write(out)
        return out.getvalue()

    assert written(True) == written(True)
    plain, encrypted = parse_pdf(written(False)), parse_pdf(written(True))
    assert plain is not None and (plain.texts, plain.lines) == ([("a", 10.0)], [0.5])
    assert encrypted is not None and (encrypted.texts, encrypted.lines) == ([], [])
    assert [font.name for font in encrypted.fonts] == ["Helvetica"]


@pytest.mark.parametrize("shown", [b"(a) Tj", b"50 Tz 3 Ts (a) Tj"], ids=["plain", "rise, scaling"])
def test_a_type_3_font_s_matrix_and_the_lines_of_its_glyphs_are_not_read(shown: bytes) -> None:
    """A known gap (DESIGN.md, Known gaps, "A PDF figure is read for its first page"): a
    Type 3 font of a hundred units to the em, set at 10, draws its text ten times as large,
    and is read at 10; and the stroke its glyph draws is no line. A horizontal scaling and a
    rise (`50 Tz 3 Ts`) change nothing of what is read: the text is still read at 10."""
    font = (b"<< /Type /Font /Subtype /Type3 /FontMatrix [0.01 0 0 0.01 0 0] /FontBBox"
            b" [0 0 100 100] /CharProcs << /a 6 0 R >> /Encoding << /Type /Encoding"
            b" /Differences [97 /a] >> /FirstChar 97 /LastChar 97 /Widths [100] >>")  # fmt: skip
    document = _raw(
        b"<< /Type /Catalog /Pages 2 0 R >>", PAGES, PAGE % (b"5 0 R", b""), font,
        _stream(b"BT /F1 10 Tf " + shown + b" ET"), _stream(b"100 0 d0 0.2 w 0 0 m 100 100 l S"),
    )  # fmt: skip
    figure = parse_pdf(document)
    assert figure is not None
    assert (figure.texts, figure.lines) == ([("a", 10.0)], [])
    assert [(f.subtype, f.embedded) for f in figure.fonts] == [("Type3", True)]


def test_a_font_the_resources_name_is_listed_whether_any_text_uses_it_or_not() -> None:
    """A known gap (DESIGN.md, Known gaps, "A PDF figure is read for its first page"): the
    page shows text in Helvetica alone, and Times-Roman, which its resources name, and
    Courier, which a form it never draws names, are listed with it; a font no resources name
    is not."""
    document = _raw(
        b"<< /Type /Catalog /Pages 2 0 R >>", PAGES,
        b"<< /Type /Page /Parent 2 0 R /Resources << /Font << /F1 4 0 R /F2 5 0 R >>"
        b" /XObject << /X 6 0 R >> >> /Contents 7 0 R >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Times-Roman >>",
        b"<< /Type /XObject /Subtype /Form /BBox [0 0 1 1] /Resources << /Font << /F3 8 0 R"
        b" >> >> /Length 0 >>\nstream\n\nendstream",
        _stream(b"BT /F1 10 Tf (a) Tj ET"),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Courier >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Symbol >>",
    )  # fmt: skip
    figure = parse_pdf(document)
    assert figure is not None and figure.texts == [("a", 10.0)]
    assert [font.name for font in figure.fonts] == ["Helvetica", "Times-Roman", "Courier"]


def test_a_page_s_width_is_its_media_box_s_or_its_parents() -> None:
    figure = parse_pdf(pdf_document(b"", width=468))
    assert figure is not None and figure.width_pt == 468


@pytest.mark.parametrize("data", [b"", b"not a PDF", b"%PDF-1.4\n%%EOF\n"])
def test_what_is_not_a_pdf_with_a_page_reads_as_nothing(data: bytes) -> None:
    assert parse_pdf(data) is None


def test_a_figure_that_cannot_be_read_from_disk_reads_as_nothing(tmp_path: Path) -> None:
    assert read_pdf(tmp_path / "gone.pdf") is None


@pytest.mark.parametrize(("fonttype", "subtype"), [(3, "Type3"), (42, "Type0")])
def test_a_figure_matplotlib_saves_is_read_as_it_was_drawn(
    tmp_path: Path, fonttype: int, subtype: str
) -> None:
    """matplotlib's own PDFs: Type 3 fonts unless `pdf.fonttype` is 42 (its default is 3, as
    `rcParamsDefault` says in 3.9), its text at the size set and its lines at the width."""
    matplotlib = pytest.importorskip("matplotlib")
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    with matplotlib.rc_context({"pdf.fonttype": fonttype}):
        figure, axes = plt.subplots(figsize=(3, 2))
        axes.plot([1, 2, 3], [1, 4, 2], lw=0.4)
        axes.set_title("Title", fontsize=6)
        path = tmp_path / "figure.pdf"
        figure.savefig(path)
        plt.close(figure)
    read = read_pdf(path)
    assert read is not None and read.width_pt == 216
    assert [(f.subtype, f.embedded) for f in read.fonts] == [(subtype, True)]
    # A Type 0 font's text is not quoted: its bytes may be glyph numbers (round 1 of #303).
    quoted = "Title" if subtype == "Type3" else ""
    assert (quoted, 6.0) in [(t, round(s, 6)) for t, s in read.texts]
    assert 0.4 in [round(w, 6) for w in read.lines]


def _raw(*objects: bytes) -> bytes:
    """A PDF of these objects, numbered from 1, in this order."""
    out = b"%PDF-1.7\n"
    for number, body in enumerate(objects, 1):
        out += b"%d 0 obj\n" % number + body + b"\nendobj\n"
    return out


def _stream(data: bytes, extra: bytes = b"") -> bytes:
    return b"<< /Length %d%s >>\nstream\n" % (len(data), extra) + data + b"\nendstream"


PAGES = b"<< /Type /Pages /Kids [3 0 R] /Count 1 /MediaBox [0 0 216 144] >>"
PAGE = b"<< /Type /Page /Parent 2 0 R /Resources << /Font << /F1 4 0 R >> >> /Contents %s %s >>"


@pytest.mark.parametrize(
    ("content", "form", "texts", "lines"),
    [
        (b"0.2 w /X1 Do", b"0 0 m 1 1 l S", [], [0.2]),
        (b"BT /F1 7 Tf ET /X1 Do", b"BT (a) Tj ET", [7.0], []),
    ],
)
def test_a_form_draws_with_the_line_width_and_font_size_it_is_drawn_with(
    content: bytes, form: bytes, texts: list, lines: list
) -> None:
    """Round 1 of #303: matplotlib sets a marker's width before `/M0 Do`, and the form drew
    with a width of 1 of its own."""
    figure = parse_pdf(pdf_document(content, forms={"X1": (form, "1 0 0 1 0 0")}))
    assert figure is not None
    assert [s for _t, s in figure.texts] == texts and figure.lines == lines


def test_the_streams_of_a_page_s_contents_are_drawn_as_one() -> None:
    """Round 1 of #303: a page wrapped in a scaled `q ... Q` by a later editor."""
    document = _raw(
        b"<< /Type /Catalog /Pages 2 0 R >>", PAGES,
        PAGE % (b"[5 0 R 6 0 R 7 0 R]", b""),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        _stream(b"q 0.5 0 0 0.5 0 0 cm"), _stream(b"BT /F1 10 Tf (a) Tj ET"), _stream(b"Q"),
    )  # fmt: skip
    figure = parse_pdf(document)
    assert figure is not None and [s for _t, s in figure.texts] == [5.0]


@pytest.mark.parametrize(
    ("boxes", "width"),
    [
        (b"/MediaBox [0 0 612 792] /CropBox [0 0 216 144]", 216),
        (b"/MediaBox [0 0 144 216] /Rotate 90", 216),
        (b"/MediaBox [0 0 216 144] /Rotate 180", 216),
    ],
)
def test_a_page_prints_its_crop_box_and_turned_as_it_says(boxes: bytes, width: float) -> None:
    """Round 1 of #303: the MediaBox was taken, where a crop or a turn prints otherwise."""
    document = _raw(
        b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        PAGE % (b"5 0 R", boxes), b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        _stream(b""),
    )  # fmt: skip
    figure = parse_pdf(document)
    assert figure is not None and figure.width_pt == width


def test_an_object_written_again_later_in_an_object_stream_is_the_one_read() -> None:
    """Round 1 of #303: an update that wrote a newer font into an object stream after the
    first was ignored."""
    newer = b"4 0 << /Type /Font /Subtype /TrueType /BaseFont /Arial /FontDescriptor 9 0 R >>"
    document = _raw(
        b"<< /Type /Catalog /Pages 2 0 R >>", PAGES, PAGE % (b"5 0 R", b""),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>", _stream(b""),
        b"null", b"null",
        _stream(b"4 0 " + newer[4:], b" /Type /ObjStm /N 1 /First 4"),
        b"<< /Type /FontDescriptor /FontFile2 6 0 R >>",
    )  # fmt: skip
    figure = parse_pdf(document)
    assert figure is not None
    assert [(f.name, f.embedded) for f in figure.fonts] == [("Arial", True)]


def test_a_text_in_a_composite_font_is_not_quoted_by_its_glyph_numbers() -> None:
    """Round 1 of #303: the bytes of a Type 0 font's text are glyph numbers, and were quoted
    as characters: a finding named '$' for glyph 36."""
    figure = parse_pdf(pdf_document(b"BT /F1 4 Tf <0024> Tj ET", {"F1": TYPE0}))
    assert figure is not None and figure.texts == [("", 4.0)]


@pytest.mark.parametrize("ring", ["two forms", "three forms", "back to the page"])
def test_forms_whose_resources_name_each_other_in_a_ring_are_read_once(ring: str) -> None:
    """Known gaps: the fonts of forms whose resources name each other in a ring, or name the
    page's own through another form, were followed until Python's recursion limit raised.
    Each form's resources are read once, and the fonts found in the ring are listed."""
    page = (b"<< /Type /Page /Parent 2 0 R /Resources 5 0 R /MediaBox [0 0 216 144]"
            b" /Contents 6 0 R >>")  # fmt: skip
    form = b"<< /Type /XObject /Subtype /Form /BBox [0 0 1 1] /Resources %d 0 R /Length 0 >>"
    form = form + b"\nstream\n\nendstream"
    # Objects 7, 8 and 9 are forms, and 10, 11 and 12 their resources: the page's draws 7,
    # 7's draws 8, and 8's draws 7 again, or 9, whose draws 7; or 8 has the page's.
    second = {"two forms": 7, "three forms": 9, "back to the page": 7}[ring]
    document = _raw(
        b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        page, b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"<< /XObject << /X 7 0 R >> /Font << /F1 4 0 R >> >>", _stream(b"/X Do"),
        form % 10, form % (5 if ring == "back to the page" else 11), form % 12,
        b"<< /XObject << /X 8 0 R >> /Font << /F2 13 0 R >> >>",
        b"<< /XObject << /X %d 0 R >> >>" % second,
        b"<< /XObject << /X 7 0 R >> >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Times-Roman >>",
    )  # fmt: skip
    figure = parse_pdf(document)
    assert figure is not None
    assert sorted(f.name for f in figure.fonts) == ["Helvetica", "Times-Roman"]
