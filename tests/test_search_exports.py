"""The files a database exports, read into rows of nine columns (`literature/exports.py`).

Each layout is one a database writes: which tag holds a record's number, its PMID or its DOI,
what stands before the first record and how a long value is broken were taken from exports
published under CC0 (asreview/citation-file-formatting) and in the repositories of published
reviews, on 2026-12-23. The records are invented.
"""

from __future__ import annotations

import pytest

from manuscript_guard.literature.exports import (
    COLUMNS,
    CSV,
    PUBMED,
    RIS,
    Row,
    UnreadableExport,
    read_export,
)

SCOPUS = """\
\ufeffTY  - JOUR
AU  - Example, A.
AU  - Example, B.N.
TI  - Lithium and the kidney after ten years
PY  - 2024
T2  - Journal of Invented Nephrology
VL  - 15
IS  - 1
C7  - 2864
DO  - 10.1234/JIN.2024.001
UR  - https://www.scopus.com/inward/record.uri?eid=2-s2.0-85000000001&doi=10.1234%2fJIN&partnerID=40
AD  - University of Nowhere, 1 No Street
AB  - One hundred people.
SN  - 20411723 (ISSN)
C2  - 38000001
J2  - J. Inv. Nephrol.
DB  - Scopus
N1  - Export Date: 05 August 2024; Cited By: 2
ER  -
"""
WEB_OF_SCIENCE = """\
TY  - JOUR
AU  - Example, AB
TI  - Lithium and the kidney
T2  - INVENTED LETTERS
AB  - Background: Ten years.
   Methods: Here we describe two cohorts.
   Conclusions: None.
C3  - University of Nowhere
JI  - Inv. Lett.
DA  - SEP 22
PY  - 2010
VL  - 5
SP  - 1123
EP  - 1130
DO  - 10.1234/il.2010.7
AN  - WOS:000200000100002
N1  - Times Cited in Web of Science Core Collection:  142
Total Times Cited:  162
Cited Reference Count:  49
ER  -

"""
COCHRANE = """\
Record #1 of 1
Provider: John Wiley & Sons, Ltd.
Content: text/plain; charset="UTF-8"

TY  -  JOUR
AN  -  CN-00700001
A1  -  Example, T
A1  -  Example, J
T1  -  Lithium in children: a trial
JA  -  Trials
PY  -  2011
VL  -  12
SP  -  39
C3  -  PUBMED 21000001
DO  -  10.1234/trial-12-39
UR  -  https://www.cochranelibrary.com/central/doi/10.1002/central/CN-00700001/full
ER  -  

"""
EMBASE = """\
TY  - JOUR
M3  - Article
Y1  - 2024
VL  - 15
JF  - Invented Communications
JO  - Inv. Commun.
UR  - https://www.embase.com/search/results?subaction=viewrecord&id=L2020000001&from=export
U2  - L2020000001
C5  - 38000002
DB  - Embase
DB  - Medline
L2  - http://dx.doi.org/10.1234/ic.2024.5
DO  - 10.1234/ic.2024.5
A1  - Example, Z.
T1  - Lithium and thirst
ER  - 
"""
EMBASE_OVID = """\
1. 
TY  - JOUR
DB  - Embase Weekly Updates
AN  - 2030000001
ID  - 40000003
T1  - Lithium in the surgical ward
A1  - Example E.
Y1  - 2025//
JF  - Journal of Invented Surgery
JA  - J. Inv. Surg.
VL  - 313
SP  - 345
 EP  - 350
C5  - S0022480000000001
DO  - https://dx.doi.org/10.1234/jis.2025.06
L2  - http://ovidsp.ovid.com/ovidweb.cgi?T=JS&PAGE=reference&D=emexb&NEWS=N&AN=2030000001
UR  - https://library.example/openurl?sid=OVID:embase&id=pmid:40000003&id=doi:10.1234%2Fjis
ER  -
"""
PSYCINFO_OVID = """\
2. 
TY  - JOUR
DB  - APA PsycInfo <2021>
ID  - 2021-94000-001
DO  - https://dx.doi.org/10.1234/s1-021-1
T1  - Lithium and mood.
A1  - Example, Amy
A2  - Example, T., Example, L.
Y1  - 2021//
JF  - Journal of Invented Moods
VL  - 13
M1  - Another, T. (2000). A work this one cites. PMID: 11111111.
ER  -  
"""
EBSCO = """\
TY  - JOUR
AU  - Example, Kristina
T1  - Lithium in early life.
JO  - Inv ONE
JF  - Inv ONE
Y1  - 2024/04/03/
VL  - 19
SP  - 1
EP  - 60
N1  - Accession Number: 176000001; Example, Kristina 1; Email Address: nobody@example.org
L3  - 10.1234/inv.pone.0298
UR  - https://search.ebscohost.com/login.aspx?direct=true&db=aph&AN=176000001&site=ehost-live
DP  - EBSCOhost
DB  - aph
ER  - 
"""
PROQUEST = """\
TY  - THES
T1  - THE BIOLOGY OF LITHIUM
AN  - 303000001
JF  - ProQuest Dissertations and Theses
AU  - EXAMPLE, LESLIE
Y1  - 1981
PY  - 1981
SP  - 147
DB  - ProQuest Dissertations & Theses Global
ER  - 
"""
MEDLINE = """\

PMID- 22000001
OWN - NLM
VI  - 13
IP  - 6
DP  - 2011 Nov
TI  - The kidney in lithium treatment: biology and implications for 
      treatment.
PG  - 227-35
LID - S1000-0000(11)30059-X [pii]
LID - 10.1234/bcr2912 [doi]
AB  - One hundred people.
      TI  - is not a title here.
FAU - Example, Andrew E
AU  - Example AE
FAU - Jin Example, Sung
AU  - Jin Example S
TA  - Inv Res
JT  - Invented research : IR
SO  - Inv Res. 2011;13(6):227-35. doi: 10.1234/bcr2912.

PMID- 22000002
OWN - NLM
DP  - 2012
TI  - A second work.
CN  - The Invented Group
TA  - Inv Res
AID - 10.1234/bcr2913 [doi]
SO  - Inv Res. 2012.
"""


def _only(text: str) -> Row:
    (row,) = read_export(text.encode("utf-8"), "export.ris").rows
    return row


@pytest.mark.parametrize(("text", "row"), [
    (SCOPUS, Row("2-s2.0-85000000001", "10.1234/jin.2024.001", "38000001",
                 "Lithium and the kidney after ten years", "Example, A.; Example, B.N.", "2024",
                 "Journal of Invented Nephrology", "15", "2864")),
    (WEB_OF_SCIENCE, Row("WOS:000200000100002", "10.1234/il.2010.7", "",
                         "Lithium and the kidney", "Example, AB", "2010", "INVENTED LETTERS",
                         "5", "1123")),
    (COCHRANE, Row("CN-00700001", "10.1234/trial-12-39", "21000001",
                   "Lithium in children: a trial", "Example, T; Example, J", "2011", "Trials",
                   "12", "39")),
    (EMBASE, Row("L2020000001", "10.1234/ic.2024.5", "38000002", "Lithium and thirst",
                 "Example, Z.", "2024", "Invented Communications", "15", "")),
    (EMBASE_OVID, Row("2030000001", "10.1234/jis.2025.06", "40000003",
                      "Lithium in the surgical ward", "Example E.", "2025",
                      "Journal of Invented Surgery", "313", "345")),
    (PSYCINFO_OVID, Row("2021-94000-001", "10.1234/s1-021-1", "", "Lithium and mood.",
                        "Example, Amy", "2021", "Journal of Invented Moods", "13", "")),
    (EBSCO, Row("176000001", "10.1234/inv.pone.0298", "", "Lithium in early life.",
                "Example, Kristina", "2024", "Inv ONE", "19", "1")),
    (PROQUEST, Row("303000001", "", "", "THE BIOLOGY OF LITHIUM", "EXAMPLE, LESLIE", "1981",
                   "ProQuest Dissertations and Theses", "", "147")),
], ids=["scopus", "web of science", "cochrane", "embase", "embase by ovid", "psycinfo by ovid",
        "ebsco", "proquest"])  # fmt: skip
def test_each_database_s_ris_is_read_by_the_tags_it_writes(text: str, row: Row) -> None:
    assert _only(text) == row
    assert _only(text.replace("\n", "\r\n")) == row


def test_pubmed_s_format_is_read() -> None:
    read = read_export(MEDLINE.encode("utf-8"), "pubmed-lithium-set.txt")
    assert read.format == PUBMED
    assert read.rows == (
        Row("22000001", "10.1234/bcr2912", "22000001",
            "The kidney in lithium treatment: biology and implications for treatment.",
            "Example AE; Jin Example S", "2011", "Invented research : IR", "13", "227"),
        Row("22000002", "10.1234/bcr2913", "22000002", "A second work.", "The Invented Group",
            "2012", "Inv Res", "", ""),
    )  # fmt: skip


def test_the_format_is_told_by_what_the_file_holds_and_not_by_its_name() -> None:
    assert read_export(MEDLINE.encode(), "savedrecs.ris").format == PUBMED
    assert read_export(EBSCO.encode(), "savedrecs.csv").format == RIS
    assert read_export(b"title,doi\nA work,10.1234/a\n", "savedrecs.txt").format == CSV


def test_several_records_are_each_a_row() -> None:
    read = read_export((COCHRANE + EMBASE_OVID + PSYCINFO_OVID).encode(), "all.ris")
    assert [row.number for row in read.rows] == ["CN-00700001", "2030000001", "2021-94000-001"]


def test_a_record_the_next_one_cuts_short_is_still_one() -> None:
    """Some tools leave a record's closing tag out between two; at the end of the file nothing
    tells that from a file cut short, which is refused."""
    first = PROQUEST.replace("ER  - \n", "")
    assert len(read_export((first + EBSCO).encode(), "x.ris").rows) == 2
    with pytest.raises(UnreadableExport, match="ends inside its last record"):
        read_export((EBSCO + first).encode(), "x.ris")


def test_a_file_in_pubmed_s_format_cut_inside_its_last_record_is_not_told() -> None:
    """The format marks no end of a record. RIS does, and is refused there."""
    cut = MEDLINE[:MEDLINE.index("second work") + 6]
    assert [row.title for row in read_export(cut.encode(), "x.nbib").rows][1] == "A second"


@pytest.mark.parametrize("name", ["ID  - 23", "ID  - 105"])
def test_a_reference_manager_s_own_count_is_no_number_of_the_source(name: str) -> None:
    """EndNote numbers the records of a library in the tag Ovid gives a source's own number in."""
    text = f"TY  - JOUR\n{name}\nTI  - A work\nPY  - 2020\nER  - \n"
    assert _only(text).number == ""


@pytest.mark.parametrize("line", ["ID  - Smith2020", "ID  - Smith-2020-1", "ID  - 2020-1"])
def test_a_citation_key_is_no_number_of_the_source(line: str) -> None:
    """A publisher's site and some reference managers write one in `ID`, and two works by one
    author in one year have the same: later they would be called one record."""
    assert _only(f"TY  - JOUR\n{line}\nTI  - A work\nER  - \n").number == ""
    # Nor is a PMID the record gives elsewhere the number its source knows it by.
    link = "UR  - https://pubmed.ncbi.nlm.nih.gov/31000002/"
    row = _only(f"TY  - JOUR\n{line}\nTI  - A work\n{link}\nER  - \n")
    assert (row.number, row.pmid) == ("", "31000002")


@pytest.mark.parametrize("base", ["Medline", "PubMed", "MEDLINE"])
def test_a_count_of_a_library_taken_from_pubmed_is_no_pmid(base: str) -> None:
    """A reference manager keeps the database's name, and its own count in `ID`."""
    row = _only(f"TY  - JOUR\nDB  - {base}\nID  - 23\nTI  - A work\nER  - \n")
    assert (row.pmid, row.number) == ("", "")
    row = _only(f"TY  - JOUR\nDB  - {base}\nAN  - 31000001\nID  - 23\nTI  - A work\nER  - \n")
    assert (row.pmid, row.number) == ("31000001", "31000001")


def test_a_count_under_ovid_s_own_name_is_read_as_a_pmid() -> None:
    text = "TY  - JOUR\nDB  - Ovid MEDLINE(R) ALL\nID  - 23\nTI  - A work\nER  - \n"
    assert _only(text).pmid == "23"


@pytest.mark.parametrize(("said", "page"), [
    ("227-35", "227"), ("1123-1130", "1123"), ("S12-S19", "S12"), ("e12-9", "e12"),
    ("345\N{EN DASH}350", "345"), ("xi-xiv", "xi"), ("12", "12"), ("CD001234", "CD001234"),
    ("123-30; discussion 131-2", "123"), ("123-30, 140", "123"), ("7; author reply 8", "7"),
    # The pages an article has online alone, after those it has in print.
    ("1582-1598.e10", "1582"), ("1582-98.e10", "1582"), ("123.e1-123.e8", "123.e1"),
    ("P-12", "P-12"),
    # An article's own number may hold a hyphen, and is no range: the second is the year's.
    ("e00456-21", "e00456-21"), ("e00412-21", "e00412-21"), ("2021-0045", "2021-0045"),
    ("345-12", "345-12"),
])  # fmt: skip
def test_the_first_page_of_a_range_and_an_article_s_number_whole(said: str, page: str) -> None:
    text = f"PMID- 31000001\nTI  - A work\nPG  - {said}\n"
    assert _only(text).first_page == page


@pytest.mark.parametrize("tag", ["N1", "M1", "AB", "A2", "KW"])
def test_a_pmid_a_note_or_an_abstract_names_is_not_the_record_s(tag: str) -> None:
    """A note lists the works a record cites, and its PMIDs with them."""
    text = f"TY  - JOUR\nTI  - A work\n{tag}  - Cites PMID: 11111111 and PUBMED 22222222.\nER  - \n"
    assert _only(text).pmid == ""


@pytest.mark.parametrize(("line", "pmid"), [
    ("AN  - MEDLINE:31000001", "31000001"), ("C3  - PUBMED 21000001,EMBASE 620000001", "21000001"),
    ("UR  - https://pubmed.ncbi.nlm.nih.gov/31000002/", "31000002"),
    ("UR  - https://www.ncbi.nlm.nih.gov/pubmed/31000003", "31000003"),
    ("DB  - Ovid MEDLINE(R) ALL <1946 to July 2024>\nAN  - 31000004", "31000004"),
    ("DB  - Ovid MEDLINE(R)\nID  - 31000005", "31000005"),
    ("DB  - Embase\nAN  - 2030000001", ""), ("C2  - 38000001", ""), ("C5  - 38000001", ""),
])  # fmt: skip
def test_a_pmid_is_read_only_where_the_file_says_it_is_one(line: str, pmid: str) -> None:
    """`C2` is a PMID in Scopus's export and `C5` in Embase's own, and anything elsewhere."""
    assert _only(f"TY  - JOUR\nTI  - A work\n{line}\nER  - \n").pmid == pmid


def test_a_doi_is_read_where_it_is_written_whole_and_well_formed() -> None:
    def doi(*lines: str) -> str:
        return _only("\n".join(["TY  - JOUR", "TI  - A work", *lines, "ER  - ", ""])).doi

    assert doi("DO  - DOI: 10.1234/AB.C") == "10.1234/ab.c"
    assert doi("DO  - not given", "UR  - https://doi.org/10.1234/ab") == "10.1234/ab"
    assert doi("UR  - https://example.org/10.1234/ab") == ""
    assert doi("N1  - 10.1234/ab") == ""


def test_a_value_is_one_line_of_text_whatever_the_export_put_in_it() -> None:
    row = _only("TY  - JOUR\nTI  - A\ttitle\x1b[31m over\n  two lines\nER  - \n")
    assert row.title == "A title[31m over two lines"


# ------------------------------------------------------------------------------ CSV


def _csv(text: str, name: str = "export.csv") -> tuple[Row, ...]:
    return read_export(text.encode("utf-8"), name).rows


def test_a_csv_is_read_by_its_headings() -> None:
    assert _csv("\ufeffnumber,title,authors,year,journal,volume,first_page,doi,pmid\n"
                'T-1,"A work, in two parts","Example, A.; Example, B.",2020,Inv J,4,12,'
                "10.1234/A,31000001\n") == (
        Row("T-1", "10.1234/a", "31000001", "A work, in two parts", "Example, A.; Example, B.",
            "2020", "Inv J", "4", "12"),)  # fmt: skip


@pytest.mark.parametrize(("text", "row"), [
    # PubMed's own.
    ("PMID,Title,Authors,Citation,First Author,Journal/Book,Publication Year,Create Date,PMCID,"
     "NIHMS ID,DOI\n31000001,A work.,Example A,Inv J. 2020,Example A,Inv J,2020,2020/01/02,,,"
     "10.1234/a\n",
     Row("31000001", "10.1234/a", "31000001", "A work.", "Example A", "2020", "Inv J", "", "")),
    # Scopus's.
    ("Authors,Author full names,Title,Year,Source title,Volume,Issue,Art. No.,Page start,"
     "Page end,DOI,PubMed ID,EID\nExample A.,\"Example, Ada (1)\",A work,2020,Inv J,4,1,,12,19,"
     "10.1234/a,31000001,2-s2.0-85000000001\n",
     Row("2-s2.0-85000000001", "10.1234/a", "31000001", "A work", "Example A.", "2020", "Inv J",
         "4", "12")),
    # A register's.
    ("NCT Number,Study Title,Study URL,Study Status\nNCT00000001,A trial of lithium,"
     "https://example.org,COMPLETED\n",
     Row("NCT00000001", "", "", "A trial of lithium", "", "", "", "", "")),
    # One kept by hand, saved where a comma is a decimal sign.
    ("Title;Year;DOI\nA work, in two parts;2020;10.1234/a\n",
     Row("", "10.1234/a", "", "A work, in two parts", "", "2020", "", "", "")),
], ids=["pubmed", "scopus", "a register", "by hand"])  # fmt: skip
def test_the_headings_of_the_usual_sources_are_known(text: str, row: Row) -> None:
    assert _csv(text) == (row,)


def test_a_csv_with_headings_alone_holds_no_record() -> None:
    assert _csv("title,year\n\n") == ()


def test_a_row_with_more_cells_than_headings_is_refused() -> None:
    """A comma no quotation mark holds moves every cell after it into the next column."""
    with pytest.raises(UnreadableExport, match="line 3 has 3 cells, and the headings name 2"):
        _csv("title,year\nA work,2020\nA work, in two parts,2020\n")
    # So it does where the last column is empty, and the cell too many with it.
    with pytest.raises(UnreadableExport, match="line 2 has 4 cells, and the headings name 3"):
        _csv("title,year,doi\nA work, in two parts,2020,\n")
    # A spreadsheet pads every line, the headings' too, and a line of nothing is no record.
    assert [row.year for row in _csv("title,year,,\nA work,2020,,\n,,,,,\n")] == ["2020"]


def test_a_column_named_number_is_the_source_s_own_in_the_nine_columns_alone() -> None:
    """Elsewhere it is an issue's number, or a line's: works that share one are not one work."""
    scholar = ("Authors,Title,Publication,Volume,Number,Pages,Year,Publisher\n"
               "\"Example, A\",A work,Inv J,12,4,1-9,2020,Inv Press\n")  # fmt: skip
    (row,) = _csv(scholar)
    assert (row.number, row.volume, row.first_page) == ("", "12", "1")
    assert _csv("Number,Title\n1,A work\n")[0].number == ""
    assert _csv("Accession number,Title\nT-1,A work\n")[0].number == "T-1"


def test_a_cell_longer_than_python_s_own_limit_is_read() -> None:
    import csv

    before = csv.field_size_limit()
    assert _csv("title,references\nA work," + "x" * 200_000 + "\n")[0].title == "A work"
    assert csv.field_size_limit() == before


@pytest.mark.parametrize(("data", "said"), [
    (b"", "holds nothing"), (b"  \n\n", "holds nothing"),
    (b"PK\x03\x04\x14\x00\xff\xfe", "is not UTF-8"),
    # A workbook's first bytes, and text saved as UTF-16 with no mark of it.
    (b"PK\x03\x04\x14\x00\x00", "is not UTF-8"),
    ("title,doi\nLithium,\n".encode("utf-16-le"), "is not UTF-8"),
    (b"year,doi\n2020,10.1234/a\n", "no heading for a title"),
    (b"A list of works\nin no format\n", "no heading for a title"),
    ("TY  - JOUR\nTI  - Caf\u00e9\nER  - \n".encode("latin-1"), "is not UTF-8"),
])  # fmt: skip
def test_a_file_that_is_no_export_is_refused_and_told_what_is_read(data: bytes, said: str) -> None:
    with pytest.raises(UnreadableExport, match=said) as refused:
        read_export(data, "savedrecs.txt")
    assert "savedrecs.txt" in str(refused.value)


def test_an_export_saved_as_utf_16_is_read() -> None:
    assert read_export(EBSCO.encode("utf-16"), "x.ris").rows == (_only(EBSCO),)


def test_the_columns_are_the_nine_of_the_design() -> None:
    assert COLUMNS == ("number", "doi", "pmid", "title", "authors", "year", "journal", "volume",
                       "first_page") == Row._fields  # fmt: skip
