"""A work cited by its identifier, compiled with the TeX on the machine (A1, the build).

BibTeX, through plain `\\cite` and through natbib, reads a DOI key holding `:`, `/`, `(` and
`)`, in English and with babel's French loaded where it does not stop natbib (Known gaps: natbib
loaded after babel's French). biber reads a DOI key holding none of `( ) ' =` and refuses one
holding any of them, which BibTeX reads: G7's `identifier-key-latex` says so where biber
reads references.bib (`gates/identifier_keys.py`, `BIBER_UNREADABLE`).

Each test needs latexmk and pdfLaTeX, and BibTeX or biber, and skips without them. CI's `latex`
job installs them with babel's French and sets `MANUSCRIPT_GUARD_REQUIRE_LATEX`, with which a
missing program fails here rather than skips.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from manuscript_guard.build import BuildError
from manuscript_guard.build import latex as latex_build
from manuscript_guard.contracts import load_namespace, load_project
from manuscript_guard.gates.identifier_keys import BIBER_UNREADABLE

TWIN = Path(__file__).parent / "data" / "latex" / "manuscript"
_REQUIRED = bool(os.environ.get("MANUSCRIPT_GUARD_REQUIRE_LATEX"))
_LATEX = shutil.which("latexmk") and shutil.which("pdflatex")
needs_bibtex = pytest.mark.skipif(not _REQUIRED and not (_LATEX and shutil.which("bibtex")),
                                  reason="latexmk, pdflatex and bibtex are needed")  # fmt: skip
needs_biber = pytest.mark.skipif(not _REQUIRED and not (_LATEX and shutil.which("biber")),
                                 reason="latexmk, pdflatex and biber are needed")  # fmt: skip


def _biber_version() -> tuple[int, ...]:
    """The version `biber --version` prints, as numbers."""
    said = subprocess.run(["biber", "--version"], capture_output=True, text=True, timeout=120)
    return tuple(int(part) for part in re.search(r"(\d+)\.(\d+)", said.stdout).groups())

#: A Lancet DOI, with brackets, and one with none of the characters biber cannot read.
LANCET = "doi:10.1016/S0140-6736(20)30183-5"
NATURE = "doi:10.1038/nature12373"
_FRENCH = "\\usepackage[T1]{fontenc}\n\\usepackage[french]{babel}\n"
_NATBIB = "\\usepackage[numbers]{natbib}\n"
_BIBLATEX = ("\\usepackage{biblatex}\n\\addbibresource{references.bib}\n",
             "\\printbibliography\n")  # fmt: skip


@pytest.fixture
def twin(project: Path) -> Path:
    """The example project with the twin for its manuscript: its `main.tex`."""
    shutil.rmtree(project / "manuscript")
    shutil.copytree(TWIN, project / "manuscript")
    return project / "manuscript" / "main.tex"


def _cite(project: Path, twin: Path, key: str, preamble: str,
          bibliography: str | None = None) -> None:  # fmt: skip
    """The twin citing `key` once more, before its Discussion, with `preamble` after its
    `\\documentclass` and an entry under `key` in references.bib; with `bibliography`, that in
    the place of the twin's `\\bibliographystyle{plain}` and `\\bibliography{references}`."""
    text = twin.read_text(encoding="utf-8")
    text = text.replace("\\documentclass{article}\n", "\\documentclass{article}\n" + preamble, 1)
    text = text.replace("\\section{Discussion}",
                        f"A work cited by its DOI \\cite{{{key}}}.\n\n\\section{{Discussion}}", 1)
    if bibliography is not None:
        text = text.replace("\\bibliographystyle{plain}\n\\bibliography{references}\n",
                            bibliography, 1)  # fmt: skip
    assert f"\\cite{{{key}}}" in text and (bibliography is None or bibliography in text)
    twin.write_text(text, encoding="utf-8")
    bib = project / "literature" / "references.bib"
    entry = (f"@article{{{key},\n  title = {{A work cited by its identifier}},\n"
             "  author = {Doe, Jane},\n  journal = {Journal},\n  year = {2020}\n}\n")
    bib.write_text(bib.read_text(encoding="utf-8") + "\n" + entry, encoding="utf-8")


def _undefined(project: Path) -> tuple[str, ...]:
    """The keys of the citations the main text's compile left undefined. The build lists each
    as `citation <key>`, beside the references it left undefined."""
    root = load_project(project)[0]
    namespace, results = load_namespace(root)[:2]
    main, *_ = latex_build.build_latex(root, namespace, results)
    assert main.pdf.is_file(), main
    return tuple(left.removeprefix("citation ") for left in main.undefined
                 if left.startswith("citation "))  # fmt: skip


@needs_bibtex
@pytest.mark.parametrize("preamble", [
    "", _NATBIB, _FRENCH, _NATBIB + _FRENCH,
    "\\usepackage[T1]{fontenc}\n\\usepackage[shorthands=off,french]{babel}\n" + _NATBIB,
], ids=["cite", "natbib", "cite-french", "natbib-then-french", "french-shorthands-off-natbib"])
def test_bibtex_reads_a_doi_key_holding_a_colon_a_slash_and_brackets(
    project: Path, twin: Path, preamble: str,
) -> None:
    """A Lancet DOI's key is cited and listed under BibTeX, in English and in French: through
    plain `\\cite`, through natbib, and through natbib where babel's French is loaded after it
    or with its shorthands off, so that `:` is no active character in the key."""
    _cite(project, twin, LANCET, preamble)
    assert LANCET not in _undefined(project)


@needs_bibtex
@pytest.mark.parametrize("held", sorted(BIBER_UNREADABLE))
def test_bibtex_reads_a_key_holding_what_biber_cannot(
    project: Path, twin: Path, held: str,
) -> None:
    """Under BibTeX through natbib a key holding any character biber cannot read is read, so
    G7 says `identifier-key-latex` only where biber reads references.bib."""
    key = f"doi:10.5555/a{held}b"
    _cite(project, twin, key, _NATBIB)
    assert key not in _undefined(project)


@needs_biber
@pytest.mark.parametrize("preamble", ["", _FRENCH], ids=["english", "french"])
def test_biber_reads_a_doi_key_holding_none_of_what_it_cannot(
    project: Path, twin: Path, preamble: str,
) -> None:
    """A DOI key with `:` and `/` is cited and listed under biblatex with biber, its default
    backend, in English and in French."""
    _cite(project, twin, NATURE, preamble + _BIBLATEX[0], _BIBLATEX[1])
    assert NATURE not in _undefined(project)


@needs_biber
@pytest.mark.parametrize("held", sorted(BIBER_UNREADABLE))
def test_biber_cannot_read_a_key_holding_what_g7_says_it_cannot(
    project: Path, twin: Path, held: str,
) -> None:
    """Each character of `BIBER_UNREADABLE` in a key leaves its citation undefined under
    biber, or stops the build: what `identifier-key-latex` says, as this TeX reads it. Biber
    then reads none of the `.bib`, and the example's own citations are undefined with it. The
    build takes a key in LaTeX's warning to its first quotation mark, so it names no key
    holding one (Known gaps). Biber 2.19, TeX Live 2023's on CI, reads a key holding `'`,
    which 2.24 refuses (2026-12-18), and G7 refuses it under both (Known gaps)."""
    key = f"doi:10.5555/a{held}b"
    _cite(project, twin, key, _BIBLATEX[0], _BIBLATEX[1])
    try:
        undefined = _undefined(project)
    except BuildError:
        return
    if held == "'" and _biber_version() <= (2, 19):
        assert undefined == (), undefined
        return
    assert {"fictionalHepaticCohort2021", "fictionalClassSignal2019"} <= set(undefined)
    assert (key in undefined) == (held != "'"), undefined
