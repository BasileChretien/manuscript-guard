"""Write the corrected text of the mock paper, then build both versions as Word files and PDFs.

`submitted.md` is the paper as first sent, with the mistakes put into it on purpose.
`CORRECTIONS` puts each one right, as an exact replacement, and writes `corrected.md`.
Then pandoc makes each .docx, and Word adds the running header, removes the personal
information Word keeps in a file, saves it and saves its PDF, as an author would.

Needs pandoc, and Word on Windows (through pywin32):

    python build.py
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
HEADER = "Invented example: not a real study (manuscript-guard showcase)"

#: Each correction: what it puts right, the text as first sent, and the text corrected.
CORRECTIONS: tuple[tuple[str, str, str], ...] = (
    ("the note on the title page",
     "and mistakes were put into this version on purpose, to show what manuscript-guard's "
     "audit finds and what it misses.",
     "and this is the corrected version: the mistakes put into the first version on purpose, "
     "to show what manuscript-guard's audit finds and what it misses, are put right."),
    ("1. the Abstract kept an earlier run's estimate",
     "(adjusted risk ratio 1.52, 95% CI 1.17 to 1.97)",
     "(adjusted risk ratio 1.47, 95% CI 1.13 to 1.90)"),
    ("2. a crude risk ratio typed with two digits swapped",
     "The crude risk ratio was 1.35", "The crude risk ratio was 1.53"),
    ("3. a percentage that is not its count's share",
     "94 of 663 (12.4%)", "94 of 663 (14.2%)"),
    ("4. a count in Table 1 that leaves its rows short of the column's n",
     "| Former | 212 (32.0) | 338 (34.2) |", "| Former | 212 (32.0) | 383 (34.2) |"),
    ("5. a P value that does not follow from its test statistic",
     "(χ²(1) = 2.54, P = 0.011)", "(χ²(1) = 2.54, P = 0.11)"),
    ("6. a mean no 13 whole-number scores can have",
     "| 5.64 (1.56) |", "| 5.46 (1.56) |"),
    ("7. a reference whose DOI is another paper's",
     "doi:10.1002/pst.433", "doi:10.1080/00273171.2011.568786"),
    ("8. a retracted paper cited",
     "1. Mehra MR, Desai SS, Kuy S, Henry TD, Patel AN. Cardiovascular disease, drug therapy, "
     "and mortality in Covid-19. N Engl J Med. 2020;382(25):e102. doi:10.1056/NEJMoa2007621",
     "1. Schneeweiss S, Avorn J. A review of uses of health care utilization databases for "
     "epidemiologic research on therapeutics. J Clin Epidemiol. 2005;58(4):323-337. "
     "doi:10.1016/j.jclinepi.2004.10.012"),
    ("9. a method cited to a paper that is not its source",
     "we computed the E-value [5].", "we computed the E-value [6]."),
    ("9. the method's source, added to the references",
     "doi:10.2307/2530643\n",
     "doi:10.2307/2530643\n6. VanderWeele TJ, Ding P. Sensitivity analysis in observational "
     "research: introducing the E-value. Ann Intern Med. 2017;167(4):268-274. "
     "doi:10.7326/M16-2607\n"),
    ("10. Methods that say the estimate was adjusted for more than it was",
     "crude and adjusted for age group, sex, diabetes and a fall in the previous year by",
     "crude and adjusted for age group and sex by"),
    ("10. the same, in Table 2's note",
     "stratified by age group, sex, diabetes and a fall in the previous year.",
     "stratified by age group and sex."),
    ("11. a figure whose legend names the two groups the wrong way round",
     "../figures/figure1-draft.png", "../figures/figure1.png"),
    ("not put in on purpose: a P value rounded twice, 0.00148 to 0.0015 to 0.002",
     "(χ²(1) = 10.10, P = 0.002)", "(χ²(1) = 10.10, P = 0.001)"),
)


def correct(text: str) -> str:
    for what, old, new in CORRECTIONS:
        if text.count(old) != 1:
            raise SystemExit(f"{what}: the text to correct is not there exactly once")
        text = text.replace(old, new)
    return text


def pandoc(source: Path, target: Path) -> None:
    program = shutil.which("pandoc")
    if program is None:
        raise SystemExit("pandoc is not on PATH")
    subprocess.run([program, source.name, "-o", target.name], cwd=HERE, check=True,
                   timeout=120)  # fmt: skip


def in_word(docx: Path, pdf: Path) -> None:
    """Add the header, remove the personal information, save the file and its PDF."""
    import win32com.client

    word = win32com.client.DispatchEx("Word.Application")
    word.Visible = False
    word.DisplayAlerts = 0
    try:
        document = word.Documents.Open(str(docx))
        for index in range(1, document.Sections.Count + 1):
            document.Sections(index).Headers(1).Range.Text = HEADER
        document.RemoveDocumentInformation(99)  # wdRDIAll
        document.Save()
        document.SaveAs2(str(pdf), FileFormat=17)  # wdFormatPDF
        document.Close(0)
    finally:
        word.Quit(0)


def main() -> None:
    if sys.platform != "win32":
        raise SystemExit("the build needs Word, on Windows")
    submitted = HERE / "submitted.md"
    corrected = HERE / "corrected.md"
    corrected.write_bytes(correct(submitted.read_bytes().decode("utf-8")).encode("utf-8"))
    for name in ("submitted", "corrected"):
        docx = HERE / f"{name}.docx"
        pandoc(HERE / f"{name}.md", docx)
        in_word(docx, HERE / f"{name}.pdf")


if __name__ == "__main__":
    main()
