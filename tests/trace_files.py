"""Inputs with a number at a known place in each kind of file `trace` reads, and a results
fragment that names those places (Drug_Japan D30).

Each file holds 1,278,354 at one place, and 1,200 at another of the same kind: data row 2 of
`data/rows.csv` and `data/rows.tsv`, under `n`, and row 1; line 2 of `data/notes.txt`, its lines
ended by CRLF, LF and CR, and line 1; page 2 of `data/report.pdf`, and page 1; and the cell
`Counts!B3` of `data/book.xlsx`, a number, beside `Counts!C3`, the same as text, and
`Counts!B2`, with `'Other sheet'!B3` holding another number.
"""

from __future__ import annotations

from pathlib import Path

from proof_pdf import Piece, pdf

from manuscript_guard.xlsx import write_workbook

VALUE = 1278354
DISPLAY = "1,278,354"
#: Where each kind of file holds the value, and where it holds another number.
HOLDS = {
    "row": {"path": "data/rows.csv", "row": 2, "column": "n"},
    "tsv": {"path": "data/rows.tsv", "row": 2, "column": "n"},
    "line": {"path": "data/notes.txt", "line": 2},
    "page": {"path": "data/report.pdf", "page": 2},
    "cell": {"path": "data/book.xlsx", "cell": "Counts!B3"},
}
ELSEWHERE = {
    "row": {"path": "data/rows.csv", "row": 1, "column": "n"},
    "tsv": {"path": "data/rows.tsv", "row": 2, "column": "label"},
    "line": {"path": "data/notes.txt", "line": 1},
    "page": {"path": "data/report.pdf", "page": 1},
    "cell": {"path": "data/book.xlsx", "cell": "'Other sheet'!B3"},
}
INPUTS = ("data/rows.csv", "data/rows.tsv", "data/notes.txt", "data/report.pdf",
          "data/book.xlsx")  # fmt: skip


def write_sources(root: Path) -> None:
    """The five files under `root/data`."""
    data = root / "data"
    data.mkdir(parents=True, exist_ok=True)
    (data / "rows.csv").write_bytes(b'year,n,label\n2018,1200,a\n2019,1278354,b\n'
                                    b'2020,"13,278,354",c\n')
    (data / "rows.tsv").write_bytes(b"year\tn\tlabel\n2018\t1200\ta\n2019\t1 278 354\tb\n")
    (data / "notes.txt").write_bytes(b"in 2018, 1,200 reports\r\nthe total was 1,278,354 "
                                     b"reports\nand in 2020, 41,278,354\rlast\n")  # fmt: skip
    (data / "report.pdf").write_bytes(pdf([
        [Piece(72, 700, "Table 1. Arrests"), Piece(72, 680, "2018 1,200 2020 12,783,540")],
        [Piece(72, 700, "Table 2. Arrests"), Piece(72, 680, "2019 1,278,354")],
    ]))  # fmt: skip
    write_workbook(data / "book.xlsx", {
        "Counts": [["year", "n", "label"], [2018, 1200, "a"], [2019, VALUE, DISPLAY]],
        "Other sheet": [["year", "n"], [2018, 1200], [2020, 1301002]],
    })  # fmt: skip


def emit(root: Path, values: list[tuple[str, object, dict]]) -> Path:
    """A second analysis script, `analysis/02_places.py`, and its fragment: each value
    with its keyword arguments, `at` among them, the five files declared its inputs."""
    from manuscript_guard.emit import Emitter

    script = root / "analysis" / "02_places.py"
    script.parent.mkdir(parents=True, exist_ok=True)
    script.write_text("# reads the counts of each source\n", encoding="utf-8")
    em = Emitter(script, root=root, inputs=list(INPUTS))
    for key, value, given in values:
        em.value(key, value, **given)
    return em.write()


def bind(root: Path, keys: list[str]) -> None:
    """A paragraph after the manuscript's last that binds each key."""
    main = root / "manuscript" / "main.md"
    said = " ".join(f"Count {{{{results.{key}}}}} was read." for key in keys)
    main.write_text(main.read_text(encoding="utf-8") + f"\n{said}\n", encoding="utf-8")
