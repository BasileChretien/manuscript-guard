"""The R emitter must produce a fragment the Python gates accept.

Cross-language agreement is the whole reason the results file is a contract rather than an
implementation detail, so it gets a test that actually runs R rather than a promise in the
documentation.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from manuscript_guard.contracts import load_results, validate
from manuscript_guard.digests import read_digest, sha256_of

REPO = Path(__file__).resolve().parent.parent
EMIT_R = REPO / "r" / "manuscriptguard" / "R" / "emit.R"


def find_rscript() -> str | None:
    found = shutil.which("Rscript")
    if found:
        return found
    candidates = sorted(Path("C:/Program Files/R").glob("R-*/bin/x64/Rscript.exe"), reverse=True)
    return str(candidates[0]) if candidates else None


RSCRIPT = find_rscript()
pytestmark = pytest.mark.skipif(RSCRIPT is None, reason="R is not installed")

SCRIPT = """
if (!requireNamespace("jsonlite", quietly = TRUE) || !requireNamespace("digest", quietly = TRUE)) {
  cat("MISSING_DEPS\\n"); quit(status = 3)
}
source("%(emit)s")
em <- mg_emitter("%(root)s/analysis/01_r.R", inputs = "%(root)s/data/tiny.csv")
em$value("cohort.n_reports", 4000L)
em$value("cohort.n_sites", 12)
em$value("ror.point", 3.4211, digits = 2)
em$value("model.aic", 918.22, digits = 1, quoted = FALSE)
em$value("cohort.label", "2015-2024")
em$interval("prr", 2.5104, 1.8022, 3.4411, digits = 2)
em$interval("prr", low = 1.9411, high = 3.1002, level = "90%%", digits = 2)
em$table(
  "baseline",
  list("Group", em$cell("Exposed (n = {})", 412L), "ROR", "p", "n/N"),
  list(
    list(
      "Hepatic injury",
      77L,
      em$cell("{} (95%% CI {} to {})", list(3.84, 2), list(2.10, 2), list(7.02, 2)),
      em$cell("{}", list(0.00000032, "<0.001")),
      em$cell("{}/{}", 77L, 412L)
    )
  ),
  caption = "Reports by group."
)
em$code_list(
  "outcome_codes",
  list(
    list(concept = "Hepatic injury", system = "ICD-10", codes = c("K71.0", "K71.9")),
    list(concept = "Hepatic injury", system = "MedDRA PT", codes = c("10019663"))
  ),
  caption = "Code lists used to identify the outcome (RECORD 6.1)."
)
em$write()
"""


@pytest.fixture
def r_project(tmp_path: Path) -> Path:
    return _built_r_project(tmp_path)


def _built_r_project(tmp_path: Path, at_root: dict[str, str] | None = None) -> Path:
    """A project the R emitter has written a fragment for, with `at_root`'s files at its
    root first."""
    root = tmp_path / "rpaper"
    for sub in ("analysis", "data", "manuscript", "results"):
        (root / sub).mkdir(parents=True)
    for name, content in (at_root or {}).items():
        (root / name).write_text(content, encoding="utf-8")
    (root / "paper.yaml").write_text(
        'schema: manuscript-guard/paper/1\ntitle: "R"\nenglish_variant: en-GB\n', encoding="utf-8"
    )
    (root / "data" / "tiny.csv").write_text("a,b\n1,2\n", encoding="utf-8")
    (root / "analysis" / "01_r.R").write_text("# placeholder\n", encoding="utf-8")

    script = tmp_path / "run.R"
    script.write_text(
        SCRIPT % {"emit": EMIT_R.as_posix(), "root": root.as_posix()}, encoding="utf-8"
    )
    out = subprocess.run(
        [RSCRIPT, "--vanilla", str(script)],
        capture_output=True,
        text=True,
        # R reports errors in the system locale, which on this machine is not cp1252 and on
        # CI is not the same as here. Decoding with the default killed the harness with a
        # UnicodeDecodeError, which reads as a failure in the code under test.
        encoding="utf-8",
        errors="replace",
        cwd=root,
    )
    if out.returncode == 3:
        pytest.skip("R packages jsonlite and digest are not installed")
    assert out.returncode == 0, f"{out.stdout}\n{out.stderr}"
    return root


SUFFIXES_R = """
if (!requireNamespace("jsonlite", quietly = TRUE) || !requireNamespace("digest", quietly = TRUE)) {
  cat("MISSING_DEPS\\n"); quit(status = 3)
}
source("%(emit)s")
cat(jsonlite::toJSON(list(source = MG_SOURCE_SUFFIXES, data = MG_DATA_SUFFIXES)))
"""


def test_both_emitters_digest_the_same_suffixes_without_their_line_endings(
    tmp_path: Path,
) -> None:
    """The suffixes of a script and of data whose line endings are left out of the digest
    are one list in each language, and R's comments say they must stay identical to
    Python's: nothing held them so, and R once had txt and sql where Python had not, so the
    two emitters digested one file two ways (Drug_Japan D13, fixed by #113)."""
    from manuscript_guard import digests

    script = tmp_path / "suffixes.R"
    script.write_text(SUFFIXES_R % {"emit": EMIT_R.as_posix()}, encoding="utf-8")
    out = _run_r(script, tmp_path)
    assert out.returncode == 0, out.stderr
    from_r = json.loads(out.stdout)
    assert sorted(from_r["source"]) == sorted(s.removeprefix(".") for s in digests._SOURCE_SUFFIXES)
    assert sorted(from_r["data"]) == sorted(s.removeprefix(".") for s in digests._DATA_SUFFIXES)


def test_both_emitters_record_the_lockfiles_alike(tmp_path: Path) -> None:
    """Item 18: the packages the analysis ran with, as the lockfiles pin them, in the same
    order and with the same digests whichever language wrote the fragment."""
    from manuscript_guard.digests import lockfile_digest
    from manuscript_guard.paths import lockfiles

    files = {
        "renv.lock": '{"R": {"Version": "4.4.1"}}\r\n',
        "requirements.txt": "pandas==2.2.2\n",
        "requirements-dev.txt": "pytest\n",
    }
    root = _built_r_project(tmp_path, files)
    fragment = next((root / "results").glob("*.json"))
    recorded = json.loads(fragment.read_text(encoding="utf-8"))["provenance"]["environment"]
    expected = [
        {"path": path.name, "sha256": lockfile_digest(path)} for path in lockfiles(root)
    ]
    assert [entry["path"] for entry in expected] == [
        "renv.lock", "requirements-dev.txt", "requirements.txt"
    ]  # fmt: skip
    assert recorded == expected


def _environments(root: Path) -> tuple[list[str], list[str]]:
    """The lockfiles R recorded in the project's fragment, and those Python records."""
    from manuscript_guard.emit import Emitter

    fragment = next((root / "results").glob("*.json"))
    from_r = json.loads(fragment.read_text(encoding="utf-8"))["provenance"]["environment"]
    python = Emitter(root / "analysis" / "01_r.R", root=root).document()
    return ([entry["path"] for entry in from_r],
            [entry["path"] for entry in python["provenance"]["environment"]])  # fmt: skip


def test_a_lockfile_that_links_elsewhere_is_recorded_by_r_where_it_points(tmp_path: Path) -> None:
    """A known gap (DESIGN.md, Known gaps, "The environment is the lockfiles at the project
    root, and only a warning"): a lockfile that is a link to a file elsewhere is recorded by
    R under the path it links to, and by Python under its own name; a lockfile in a
    subfolder is recorded by neither."""
    root = tmp_path / "rpaper"
    (root / "locks").mkdir(parents=True)
    (root / "locks" / "renv.lock").write_text('{"R": {"Version": "4.4.1"}}\n', encoding="utf-8")
    (root / "locks" / "requirements.txt").write_text("pandas==2.2.2\n", encoding="utf-8")
    try:
        (root / "renv.lock").symlink_to(root / "locks" / "renv.lock")
    except OSError:
        pytest.skip("this system makes no symbolic links")
    _built_r_project(tmp_path)
    assert _environments(root) == (["locks/renv.lock"], ["renv.lock"])


@pytest.mark.parametrize("name", ["renv.lock", "requirements.txt"])
def test_both_emitters_digest_an_empty_lockfile_alike(tmp_path: Path, name: str) -> None:
    """A known gap (DESIGN.md, Known gaps, "The emitters"): an empty lockfile is recorded by R
    with the digest Python gives it, the SHA-256 of no bytes."""
    import hashlib

    from manuscript_guard.digests import lockfile_digest

    root = _built_r_project(tmp_path, {name: ""})
    fragment = next((root / "results").glob("*.json"))
    recorded = json.loads(fragment.read_text(encoding="utf-8"))["provenance"]["environment"]
    assert recorded == [{"path": name, "sha256": lockfile_digest(root / name)}]
    assert recorded[0]["sha256"] == hashlib.sha256(b"").hexdigest()


PLAN_R = """
if (!requireNamespace("jsonlite", quietly = TRUE) || !requireNamespace("digest", quietly = TRUE)) {
  cat("MISSING_DEPS\\n"); quit(status = 3)
}
source("%(emit)s")
em <- mg_emitter("%(script)s")
em$value("n", 1L)
em$write()
"""


@pytest.mark.parametrize(
    ("written", "kept"),
    [
        (b"", True),
        (b"\xc0\xaf", False),  # an overlong form of "/"
        (b"\xe0\x80\xaf", False),  # another, in three bytes
        (b"\xed\xa0\x80", False),  # the surrogate U+D800
        (b"\xf4\x90\x80\x80", False),  # past U+10FFFF
    ],
    ids=["utf-8", "overlong in two bytes", "overlong in three bytes", "surrogate",
         "out of range"],
)
def test_r_s_validutf8_and_python_s_decoder_refuse_the_same_plans(
    tmp_path: Path, written: bytes, kept: bool
) -> None:
    """A known gap (DESIGN.md, Known gaps, "The emitters"): a plan holding an overlong form, a
    surrogate or a code point past U+10FFFF is not UTF-8 to R's `validUTF8` nor to Python's
    decoder, and neither emitter keeps a frozen copy of it; plain UTF-8 both keep."""
    from manuscript_guard.emit import Emitter

    root = _parameter_project(tmp_path)
    (root / "design").mkdir()
    (root / "design" / "plan.md").write_bytes(b"# Analysis plan\n\nAlpha " + written + b".\n")
    frozen = root / "design" / "plan.frozen.yaml"
    script = root / "analysis" / "plan.R"
    script.write_text(PLAN_R % {"emit": EMIT_R.as_posix(), "script": script.as_posix()},
                      encoding="utf-8")  # fmt: skip
    out = _run_r(script, root)
    assert out.returncode == 0, out.stderr
    by_r = frozen.exists()
    frozen.unlink(missing_ok=True)
    em = Emitter(script, root=root)
    em.value("n", 1)
    em.write()
    assert (by_r, frozen.exists()) == (kept, kept)


@pytest.mark.parametrize("name", ["Requirements.txt", "requirements.txt", "RENV.lock"])
def test_both_emitters_list_a_lockfile_in_another_case_where_the_system_ignores_case(
    tmp_path: Path, name: str
) -> None:
    """F07 of the Known-gaps triage: on Windows R listed the lockfiles in their case, so
    `Requirements.txt` was not seen where Python recorded it. Both match a name in any case
    on Windows, and record it as the folder lists it; elsewhere only in its own case."""
    root = _built_r_project(tmp_path, {name: "pandas==2.2.2\n"})
    seen = [name] if os.name == "nt" or name == name.lower() else []
    assert _environments(root) == (seen, seen)


def test_r_fragment_matches_the_schema(r_project: Path) -> None:
    fragment = r_project / "results" / "01_r.json"
    document = json.loads(fragment.read_text(encoding="utf-8"))
    report = validate(document, "results", fragment)
    assert report.ok, report.render()


def test_r_fragment_names_the_version_of_the_package(r_project: Path) -> None:
    """#807: every copy wrote 0.1.0, whatever it held."""
    from manuscript_guard import r_package

    document = json.loads((r_project / "results" / "01_r.json").read_text(encoding="utf-8"))
    assert document["provenance"]["tool"] == {"name": r_package.NAME,
                                              "version": r_package.shipped()}  # fmt: skip


def test_r_fragment_loads_and_formats_like_python(r_project: Path) -> None:
    results, report = load_results(r_project / "results")
    assert report.ok, report.render()
    assert results.values["cohort.n_reports"].display == "4000"
    assert results.values["cohort.n_sites"].display == "12", "whole-number doubles read as counts"
    assert results.values["ror.point"].display == "3.42"
    assert results.values["model.aic"].quoted is False
    assert results.values["cohort.label"].display == "2015-2024"


def test_r_writes_a_usable_digest_sidecar(r_project: Path) -> None:
    fragment = r_project / "results" / "01_r.json"
    assert read_digest(fragment) == sha256_of(fragment)


def test_r_can_express_an_interval_at_all(r_project: Path) -> None:
    """The sentence a disproportionality paper exists to carry, from R.

    R had only `value()`, so an R analysis could publish three keys named point, ci_low and
    ci_high and no gate could know they were one estimate. `interval-reversed` therefore
    could not fire on an R project, whatever the manuscript said — the check was Python-only
    without anything saying so.
    """
    results, report = load_results(r_project / "results")
    assert report.ok, report.render()
    assert results.values["prr.point"].display == "2.51"
    low, high = results.values["prr.ci_low"], results.values["prr.ci_high"]
    assert (low.bounds, low.bound) == ("prr.point", "low")
    assert (high.bounds, high.bound) == ("prr.point", "high")


def test_r_and_python_derive_the_same_keys_for_a_level(r_project: Path) -> None:
    """The same call in either language has to produce the same keys.

    Otherwise a manuscript's bindings depend on which language the analysis was written in,
    and porting an analysis silently breaks every sentence that quotes the second interval.
    """
    from manuscript_guard.emit import Emitter

    results, report = load_results(r_project / "results")
    assert report.ok, report.render()

    python = Emitter(r_project / "analysis" / "01_r.R", root=r_project)
    python.interval("prr", 2.5104, 1.8022, 3.4411, digits=2)
    python.interval("prr", low=1.9411, high=3.1002, level="90%", digits=2)

    from_r = {k for k in results.values if k.startswith("prr.")}
    assert from_r == set(python.document()["values"]), from_r
    assert results.values["prr.ci90_low"].level == "90%"
    assert results.values["prr.ci90_low"].display == "1.94"


BRACKET_CHECK = """
if (!requireNamespace("jsonlite", quietly = TRUE) || !requireNamespace("digest", quietly = TRUE)) {
  cat("MISSING_DEPS\\n"); quit(status = 3)
}
source("%(emit)s")
em <- mg_emitter("%(root)s/analysis/01_r.R", inputs = "%(root)s/data/tiny.csv")
ok <- tryCatch({ em$interval("ror", 12.0, 2.10, 7.02, digits = 2); TRUE },
               error = function(e) FALSE)
if (isTRUE(ok)) { cat("ACCEPTED\\n"); quit(status = 1) }
cat("REFUSED\\n")
"""


def test_r_refuses_an_interval_that_does_not_bracket_its_estimate(r_project: Path) -> None:
    """Mirroring the Python emitter, which has refused this since it gained `interval()`."""
    script = r_project / "bracket.R"
    script.write_text(
        BRACKET_CHECK % {"emit": EMIT_R.as_posix(), "root": r_project.as_posix()},
        encoding="utf-8",
    )
    out = subprocess.run(
        [RSCRIPT, "--vanilla", str(script)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        cwd=r_project,
    )
    if out.returncode == 3:
        pytest.skip("R packages jsonlite and digest are not installed")
    assert out.returncode == 0, f"{out.stdout}\n{out.stderr}"
    assert "REFUSED" in out.stdout


DISPLAY_CHECK = """
source("%(emit)s")
cases <- list(
  list("ror", 0.9487, "3.84 (95%% CI 2.10 to 7.02)", FALSE),
  list("ror", 0.9487, "3.84", FALSE),
  list("n", 41200, "99999", FALSE),
  list("ror", 0.9487, "0.95", TRUE),
  list("n", 41200, "41,200", TRUE),
  list("pct", 12.4, "12.4%%", TRUE),
  list("lab", "2015-2024", "2015-2024", TRUE),
  list("r", 3.4211, "3.42", TRUE),
  # Comparators. R had no branch for these at all, so a p-value too small to state was
  # legal in Python and an error in R - the divergence this whole test exists to prevent,
  # and it survived here until a cross-language *table* test tripped over it. The cases
  # below are the ones test_emit.py asserts on the Python side.
  list("p", 0.0000004, "<0.001", TRUE),
  list("p", 0.0000004, "< 0.001", TRUE),
  list("n", 1200, ">1000", TRUE),
  list("p", 0.04, "≤0.05", TRUE),
  list("p", 0.4, "<0.001", FALSE),
  list("n", 900, ">1000", FALSE),
  # Scientific notation, in the two spellings a paper uses. R had only the programmer's one,
  # and its tolerance was computed from the mantissa alone - so it accepted a display of
  # "9.99e-6" for a value of 1.2e-6 while Python refused it. A live divergence in the
  # cross-language contract that this harness missed because no case carried an exponent.
  list("p", 0.0000000032, "3.2e-9", TRUE),
  list("p", 0.0000000032, "3.2 × 10⁻⁹", TRUE),
  list("p", 0.0000000032, "3.2 x 10^-9", TRUE),
  list("p", 0.0000000032, "3.2 × 10⁻⁸", FALSE),
  list("p", 3.2, "3.2 × 10⁻⁹", FALSE),
  list("v", 0.0000012, "1.2 × 10⁻⁶", TRUE),
  list("v", 0.0000012, "9.99 × 10⁻⁶", FALSE),
  # APA's p-value and correlation, without the leading zero. Both sides refused them.
  list("p", 0.661, ".661", TRUE),
  list("p", -0.05, "−.05", TRUE),
  list("p", 0.0000004, "< .001", TRUE),
  list("p", 0.9996, "> .999", TRUE),
  list("p", 0.661, ".561", FALSE),
  list("p", 0.661, ".67", FALSE),
  list("p", 1.661, ".661", FALSE),
  list("p", 0.4, "< .001", FALSE)
)
for (c in cases) {
  ok <- tryCatch({ mg_check_display(c[[1]], c[[2]], c[[3]]); TRUE }, error = function(e) FALSE)
  if (!identical(ok, c[[4]])) {
    cat("MISMATCH:", c[[1]], c[[3]], "expected", c[[4]], "got", ok, "\\n")
    quit(status = 1)
  }
}
cat("AGREED\\n")
"""


def test_r_and_python_agree_on_what_a_display_may_be(tmp_path: Path) -> None:
    """The results fragment is a cross-language contract.

    A rule enforced on one side only is a rule an author steps around by switching language,
    so the display check added to the Python emitter had to be mirrored in R — and the two
    have to keep agreeing. These are the same cases `tests/test_emit.py` asserts for Python.
    """
    script = tmp_path / "display.R"
    script.write_text(DISPLAY_CHECK % {"emit": EMIT_R.as_posix()}, encoding="utf-8")
    out = subprocess.run([RSCRIPT, "--vanilla", str(script)], capture_output=True, text=True)
    assert out.returncode == 0, f"{out.stdout}\n{out.stderr}"
    assert "AGREED" in out.stdout


def test_r_writes_lf_endings_like_the_python_emitter(r_project: Path) -> None:
    """`writeLines(x, path)` opens a text connection, which is CRLF on Windows.

    `useBytes = TRUE` does not change that — it concerns encoding, not line endings. So an
    R analysis on Windows produced a byte-different fragment from the same analysis on
    Linux, and because the guarantee is a byte digest over the file, a co-author checking
    it out on the other platform saw `results-edited` on a file nobody had touched.
    """
    for name in ("01_r.json", "01_r.json.sha256"):
        raw = (r_project / "results" / name).read_bytes()
        assert b"\r\n" not in raw, name


# --------------------------------------------------- tables, across the language boundary


def test_r_emits_a_table_the_schema_accepts(r_project: Path) -> None:
    fragment = r_project / "results" / "01_r.json"
    document = json.loads(fragment.read_text(encoding="utf-8"))
    report = validate(document, "results", fragment)
    assert report.ok, report.render()
    assert document["tables"]["baseline"]["rows"][0][4] == "77/412"
    assert document["tables"]["baseline"]["columns"][1] == "Exposed (n = 412)"
    assert document["tables"]["baseline"]["rows"][0][3] == "<0.001"
    assert document["code_lists"]["outcome_codes"][0]["codes"] == ["K71.0", "K71.9"]


def test_an_r_table_passes_the_gate_that_judges_a_python_one(r_project: Path) -> None:
    """The point of moving the cell rule out of the emitter.

    G2 reads the fragment, so it applies to a table whichever language wrote it. If R could
    emit tables the gate did not judge, "tables are emitted, not written" would be a rule an
    author steps around by switching language.
    """
    from manuscript_guard.classify import Classifier
    from manuscript_guard.gates.numbers import _emitted_tables

    results, report = load_results(r_project / "results")
    assert report.ok, report.render()
    assert not _emitted_tables(results, Classifier.load()).findings


def test_the_same_table_from_both_languages_produces_the_same_fragment(
    r_project: Path, tmp_path: Path
) -> None:
    """The contract is the fragment, so the fragments have to agree."""
    from manuscript_guard.emit import Emitter

    root = tmp_path / "pypaper"
    (root / "analysis").mkdir(parents=True)
    (root / "results").mkdir()
    (root / "paper.yaml").write_text(
        'schema: manuscript-guard/paper/1\ntitle: "P"\nenglish_variant: en-GB\n', encoding="utf-8"
    )
    script = root / "analysis" / "01_r.py"
    script.write_text("# placeholder\n", encoding="utf-8")

    em = Emitter(script, root=root)
    em.value("cohort.n_reports", 4000)
    em.table(
        "baseline",
        ["Group", em.cell("Exposed (n = {})", 412), "ROR", "p", "n/N"],
        [
            [
                "Hepatic injury",
                77,
                em.cell("{} (95% CI {} to {})", (3.84, 2), (2.10, 2), (7.02, 2)),
                em.cell("{}", (0.00000032, "<0.001")),
                em.cell("{}/{}", 77, 412),
            ]
        ],
        caption="Reports by group.",
    )
    em.code_list(
        "outcome_codes",
        [
            {"concept": "Hepatic injury", "system": "ICD-10", "codes": ["K71.0", "K71.9"]},
            {"concept": "Hepatic injury", "system": "MedDRA PT", "codes": ["10019663"]},
        ],
        caption="Code lists used to identify the outcome (RECORD 6.1).",
    )
    python = em.document()
    r = json.loads((r_project / "results" / "01_r.json").read_text(encoding="utf-8"))

    assert r["tables"] == python["tables"]
    assert r["code_lists"] == python["code_lists"]


def test_r_refuses_a_number_typed_into_a_cell(tmp_path: Path) -> None:
    """The refusal has to be in both emitters, not only in the gate: a message naming the
    call you just made is worth more than a finding two commands later."""
    root = tmp_path / "rp"
    (root / "analysis").mkdir(parents=True)
    (root / "results").mkdir()
    (root / "paper.yaml").write_text(
        'schema: manuscript-guard/paper/1\ntitle: "R"\nenglish_variant: en-GB\n', encoding="utf-8"
    )
    (root / "analysis" / "x.R").write_text("# placeholder\n", encoding="utf-8")
    script = tmp_path / "bad.R"
    script.write_text(
        f'source("{EMIT_R.as_posix()}")\n'
        f'em <- mg_emitter("{root.as_posix()}/analysis/x.R")\n'
        'em$table("t", list("Group", "n"), list(list("Exposed", "9999")))\n',
        encoding="utf-8",
    )
    out = subprocess.run(
        [RSCRIPT, "--vanilla", str(script)],
        capture_output=True,
        text=True,
        # R reports errors in the system locale, which on this machine is not cp1252 and on
        # CI is not the same as here. Decoding with the default killed the harness with a
        # UnicodeDecodeError, which reads as a failure in the code under test.
        encoding="utf-8",
        errors="replace",
        cwd=root,
    )
    assert out.returncode != 0
    assert "number written as text" in out.stderr


CAPTION_R = """
if (!requireNamespace("jsonlite", quietly = TRUE) || !requireNamespace("digest", quietly = TRUE)) {
  cat("MISSING_DEPS\\n"); quit(status = 3)
}
source("%(emit)s")
em <- mg_emitter("%(script)s")
em$value("cohort.n", 412L)
em$table(
  "t", list("Group", em$cell("Exposed (n = {})", 412L)), list(list("Hepatic", 77L)),
  caption = em$cell("Reporting odds ratio {} (95%% CI {} to {}).",
                    list(3.84, 2), list(2.10, 2), list(7.02, 2))
)
em$write()
"""


def test_r_and_python_compose_a_caption_alike(tmp_path: Path) -> None:
    """A caption took only text in both emitters, so a count in it could only be typed."""
    from manuscript_guard.classify import Classifier
    from manuscript_guard.emit import Emitter
    from manuscript_guard.gates.numbers import _emitted_tables

    root = _parameter_project(tmp_path)
    script = root / "analysis" / "cap.R"
    script.write_text(
        CAPTION_R % {"emit": EMIT_R.as_posix(), "script": script.as_posix()}, encoding="utf-8"
    )
    out = _run_r(script, root)
    assert out.returncode == 0, out.stderr
    fragment = root / "results" / "cap.json"
    r = json.loads(fragment.read_text(encoding="utf-8"))
    assert validate(r, "results", fragment).ok

    (root / "analysis" / "cap.py").write_text("# placeholder\n", encoding="utf-8")
    em = Emitter(root / "analysis" / "cap.py", root=root)
    em.value("cohort.n", 412)
    em.table(
        "t", ["Group", em.cell("Exposed (n = {})", 412)], [["Hepatic", 77]],
        caption=em.cell("Reporting odds ratio {} (95% CI {} to {}).",
                        (3.84, 2), (2.10, 2), (7.02, 2)),
    )  # fmt: skip
    assert r["tables"] == em.document()["tables"]
    assert r["tables"]["t"]["caption"] == "Reporting odds ratio 3.84 (95% CI 2.10 to 7.02)."

    results, report = load_results(root / "results")
    assert report.ok, report.render()
    assert not _emitted_tables(results, Classifier.load()).findings


@pytest.mark.parametrize(
    ("caption", "header", "where"),
    [
        ('"Follow-up of {{pc.design.min_minutes}} minutes."', '"n"', "caption of table 't'"),
        ("NULL", '"n ({{rv10.bootstrap.n}})"', "table 't' column 1 header"),
        ("NULL", 'em$cell("n ({{rv10.bootstrap.n}}, {})", 4L)', "table 't' column 1 header"),
    ],
)
def test_r_refuses_a_binding_left_in_table_text(
    tmp_path: Path, caption: str, header: str, where: str
) -> None:
    """Python refuses it when the fragment is written; R checks no table there."""
    root = _parameter_project(tmp_path)
    script = root / "analysis" / "bad.R"
    script.write_text(
        f'source("{EMIT_R.as_posix()}")\nem <- mg_emitter("{script.as_posix()}")\n'
        f'em$table("t", list("Group", {header}), list(list("Exposed", 77L)), '
        f"caption = {caption})\n",
        encoding="utf-8",
    )
    out = _run_r(script, root)
    assert out.returncode != 0 and f"{where}: " in out.stderr, out.stderr
    assert "holds the binding {{" in out.stderr, out.stderr


ROUNDING_CHECK = """
source("%(emit)s")
# A rounding that turns a real number into zero is not a rounding of it.
bad <- tryCatch({ mg_display("p", 0.0000000032, NULL, 2); TRUE }, error = function(e) FALSE)
if (isTRUE(bad)) { cat("ACCEPTED 0.00\n"); quit(status = 1) }
neg <- tryCatch({ mg_display("d", -0.000000001, NULL, 2); TRUE }, error = function(e) FALSE)
if (isTRUE(neg)) { cat("ACCEPTED -0.00\n"); quit(status = 1) }
# A value that really is zero still rounds.
if (!identical(mg_display("z", 0, NULL, 2), "0.00")) { cat("ZERO BROKEN\n"); quit(status = 1) }
if (!identical(mg_display("r", 3.4211, NULL, 2), "3.42")) { cat("BROKEN\n"); quit(status = 1) }
cat("AGREED\n")
"""


def test_r_and_python_agree_that_rounding_to_zero_is_not_rounding(tmp_path: Path) -> None:
    """The same case `tests/test_emit.py` asserts for Python.

    A p-value of 3.2e-9 emitted with two decimal places was published as "0.00" in either
    language, which is the emitter printing a number that is not the number.
    """
    script = tmp_path / "rounding.R"
    script.write_text(ROUNDING_CHECK % {"emit": EMIT_R.as_posix()}, encoding="utf-8")
    out = subprocess.run(
        [RSCRIPT, "--vanilla", str(script)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    assert out.returncode == 0, out.stdout + out.stderr
    assert "AGREED" in out.stdout


YEAR_CHECK = """
source("%(emit)s")
# G2's hint sends a year computed from the data to em$value(key, min(d$year)): a year
# prints as one, with no thousands separator, from an integer column or a double one.
d <- data.frame(year = c(2012L, 2010L), when = c(2012, 2010))
for (shown in list(mg_display("y", min(d$year), NULL, NULL),
                   mg_display("y", min(d$when), NULL, NULL))) {
  if (!identical(shown, "2010")) { cat("SHOWN", shown, "\n"); quit(status = 1) }
}
cat("AGREED\n")
"""


def test_r_prints_a_year_computed_from_the_data_as_python_does(tmp_path: Path) -> None:
    """The case `tests/test_corruption.py` asserts for Python: 2010 is "2010"."""
    script = tmp_path / "year.R"
    script.write_text(YEAR_CHECK % {"emit": EMIT_R.as_posix()}, encoding="utf-8")
    out = subprocess.run(
        [RSCRIPT, "--vanilla", str(script)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    assert out.returncode == 0, out.stdout + out.stderr
    assert "AGREED" in out.stdout


def test_both_emitters_digest_a_script_the_same_way(tmp_path: Path) -> None:
    """`generated_by_sha256` is written by whichever emitter ran and read by one gate.

    If R and Python disagree about a script's digest, an R-written fragment and a
    Python-written one describe the same file differently, and G1's answer depends on which
    language the analysis happened to be in. Both normalise line endings, because git rewrites
    them on checkout and CRLF instead of LF cannot change what a script computed.
    """
    from manuscript_guard.digests import source_digest

    variants = {
        "lf.py": b"x = 1\ny = 2\n",
        "crlf.py": b"x = 1\r\ny = 2\r\n",
        "cr.py": b"x = 1\ry = 2\r",
        "changed.py": b"x = 1\ny = 3\n",
    }
    for name, content in variants.items():
        (tmp_path / name).write_bytes(content)

    probe = tmp_path / "probe.R"
    # The same MISSING_DEPS guard the other R script in this file carries. Without it a
    # runner that has R but not `digest` — which is every windows-latest runner in this
    # repository's CI — dies inside mg_source_digest with a bare non-zero exit. That used to
    # be swallowed by a blanket skip, so this test was quietly not running on Windows at all;
    # tightening the skip is what surfaced it.
    probe.write_text(
        'if (!requireNamespace("digest", quietly = TRUE)) {\n'
        '  cat("MISSING_DEPS\\n"); quit(status = 3)\n'
        "}\n"
        f'source("{EMIT_R.as_posix()}")\n'
        f'for (f in commandArgs(trailingOnly = TRUE)) cat(mg_source_digest(f), "\n")\n',
        encoding="utf-8",
        newline="\n",
    )
    names = list(variants)
    result = subprocess.run(
        [RSCRIPT, "--vanilla", str(probe), *[str(tmp_path / n) for n in names]],
        capture_output=True, text=True, timeout=120, check=False)
    # Skip only for the one condition that genuinely means "R cannot run this here". Skipping
    # on any non-zero exit would turn a syntax error or a digest regression in emit.R into a
    # skipped test, which reads exactly like a passing one.
    if "MISSING_DEPS" in result.stdout:
        pytest.skip("R is present but jsonlite/digest is not installed")
    assert result.returncode == 0, f"the R probe failed: {result.stderr.strip()[:400]}"

    from_r = dict(zip(names, result.stdout.split(), strict=True))
    for name in names:
        assert from_r[name] == source_digest(tmp_path / name), f"{name}: R and Python disagree"

    # And the normalisation must be real on both sides, not agreement on doing nothing.
    assert from_r["lf.py"] == from_r["crlf.py"] == from_r["cr.py"]
    assert from_r["changed.py"] != from_r["lf.py"]


PARAMETERS_R = """
if (!requireNamespace("jsonlite", quietly = TRUE) || !requireNamespace("digest", quietly = TRUE)) {
  cat("MISSING_DEPS\\n"); quit(status = 3)
}
source("%(emit)s")
em <- mg_emitter("%(script)s")
alpha <- em$parameter("alpha", 0.025)
z <- qnorm(1 - alpha / 2)
min_cases <- em$parameter("signal.min_cases", 3L)
em$parameter("forgotten", 7L)
signal <- 5 >= em$parameter("inline", 2L)
ratio <- em$parameter("ratio", 0.123456, digits = 2)
em$software("R")
em$software("stats")
em$write()
"""

PARAMETERS_PY = """
from statistics import NormalDist
from manuscript_guard.emit import Emitter
em = Emitter(__file__)
alpha = em.parameter("alpha", 0.025)
z = NormalDist().inv_cdf(1 - alpha / 2)
min_cases = em.parameter("signal.min_cases", 3)
em.parameter("forgotten", 7)
signal = 5 >= em.parameter("inline", 2)
ratio = em.parameter("ratio", 0.123456, digits=2)
em.software("python")
em.write()
"""


def _parameter_project(tmp_path: Path) -> Path:
    root = tmp_path / "paper"
    (root / "analysis").mkdir(parents=True)
    (root / "paper.yaml").write_text(
        'schema: manuscript-guard/paper/1\ntitle: "P"\nenglish_variant: en-GB\n', encoding="utf-8"
    )
    return root


def _run_r(script: Path, root: Path) -> subprocess.CompletedProcess:
    out = subprocess.run(
        [RSCRIPT, "--vanilla", str(script)],
        capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=root,
    )  # fmt: skip
    if out.returncode == 3:
        pytest.skip("R packages jsonlite and digest are not installed")
    return out


RESTRICTED_R = """
if (!requireNamespace("jsonlite", quietly = TRUE) || !requireNamespace("digest", quietly = TRUE)) {
  cat("MISSING_DEPS\\n"); quit(status = 3)
}
source("%(emit)s")
em <- mg_emitter("%(script)s")
em$add_input("data/kept.csv", restricted = TRUE)
em$add_input("data/open.csv")
em$value("n", 412L)
em$write()
"""


def test_r_and_python_record_an_input_declared_restricted_alike(tmp_path: Path) -> None:
    """An input the data custodian keeps is written into the provenance by either language,
    so that G1 can hold it out of git whichever wrote the results."""
    from manuscript_guard.emit import Emitter

    root = _parameter_project(tmp_path)
    (root / "data").mkdir()
    for name in ("kept.csv", "open.csv"):
        (root / "data" / name).write_text("a,b\n1,2\n", encoding="utf-8")
    script = root / "analysis" / "restricted.R"
    script.write_text(RESTRICTED_R % {"emit": EMIT_R.as_posix(), "script": script.as_posix()},
                      encoding="utf-8")  # fmt: skip
    out = _run_r(script, root)
    assert out.returncode == 0, out.stderr
    fragment = next((root / "results").glob("*.json"))
    from_r = json.loads(fragment.read_text(encoding="utf-8"))["provenance"]["inputs"]
    em = Emitter(script, root=root)
    em.add_input("data/kept.csv", restricted=True)
    em.add_input("data/open.csv")
    em.value("n", 412)
    from_python = json.loads(em.write().read_text(encoding="utf-8"))["provenance"]["inputs"]
    assert [(i["path"], i.get("restricted")) for i in from_r] == [
        (i["path"], i.get("restricted")) for i in from_python
    ] == [("data/kept.csv", True), ("data/open.csv", None)]


SYNTHETIC_R = """
if (!requireNamespace("jsonlite", quietly = TRUE) || !requireNamespace("digest", quietly = TRUE)) {
  cat("MISSING_DEPS\\n"); quit(status = 3)
}
source("%(emit)s")
em <- mg_emitter("%(script)s", inputs = "data/real.csv")
em$add_input("data/simulated.csv", synthetic = TRUE)
em$add_input("data/real.csv")
em$add_input(c("data/real.csv", "data/other.csv"))
em$add_input(character(0))
em$value("n", 412L)
em$write()
"""


def test_r_and_python_record_an_input_declared_synthetic_alike(tmp_path: Path) -> None:
    """Item 42: an input that is not the real data is written into the provenance by either
    language, and declaring one already given does not list it twice. R takes several paths
    at once, as `list.files()` gives them, or none."""
    from manuscript_guard.emit import Emitter

    root = _parameter_project(tmp_path)
    (root / "data").mkdir()
    for name in ("simulated.csv", "real.csv", "other.csv"):
        (root / "data" / name).write_text("a,b\n1,2\n", encoding="utf-8")
    script = root / "analysis" / "synthetic.R"
    script.write_text(SYNTHETIC_R % {"emit": EMIT_R.as_posix(), "script": script.as_posix()},
                      encoding="utf-8")  # fmt: skip
    out = _run_r(script, root)
    assert out.returncode == 0, out.stderr
    fragment = next((root / "results").glob("*.json"))
    from_r = json.loads(fragment.read_text(encoding="utf-8"))["provenance"]["inputs"]
    em = Emitter(script, root=root, inputs=["data/real.csv"])
    em.add_input("data/simulated.csv", synthetic=True)
    em.add_input("data/real.csv")
    em.add_input("data/other.csv")
    em.value("n", 412)
    from_python = json.loads(em.write().read_text(encoding="utf-8"))["provenance"]["inputs"]
    assert [(i["path"], i.get("synthetic")) for i in from_r] == [
        (i["path"], i.get("synthetic")) for i in from_python
    ] == [("data/real.csv", None), ("data/simulated.csv", True), ("data/other.csv", None)]


CONTROL_R = """
if (!requireNamespace("jsonlite", quietly = TRUE) || !requireNamespace("digest", quietly = TRUE)) {
  cat("MISSING_DEPS\\n"); quit(status = 3)
}
source("%(emit)s")
em <- mg_emitter("%(script)s", inputs = "data/real.csv")
em$interval("ror", 3.84, 2.10, 7.02, digits = 2)
em$control("control.shuffled", 1.04, 0.81, 1.33,
           inputs = c("data/simulated.csv", "./data/simulated.csv"), digits = 2)
em$control("control.headache", 0.97, 0.70, 1.35, digits = 2)
refused <- tryCatch({
  em$control("control.real", 1, 0.5, 2, inputs = "data/real.csv"); "no"
}, error = function(e) conditionMessage(e))
cat(refused, "\\n")
again <- tryCatch({
  em$add_input("data/simulated.csv", synthetic = TRUE); "no"
}, error = function(e) conditionMessage(e))
cat(again, "\\n")
em$write()
"""


def test_r_and_python_emit_a_control_alike(tmp_path: Path) -> None:
    """Item 5: a control is published as an interval, named in the fragment, and its own
    data are synthetic and marked as its, by either language; a real input is refused."""
    from manuscript_guard.emit import Emitter

    root = _parameter_project(tmp_path)
    (root / "data").mkdir()
    for name in ("real.csv", "simulated.csv"):
        (root / "data" / name).write_text(f"{name}\n1\n", encoding="utf-8")
    script = root / "analysis" / "control.R"
    script.write_text(CONTROL_R % {"emit": EMIT_R.as_posix(), "script": script.as_posix()},
                      encoding="utf-8")  # fmt: skip
    out = _run_r(script, root)
    assert out.returncode == 0, out.stderr
    assert "data/real.csv is an input of the run" in out.stdout
    assert "data/simulated.csv is control control.shuffled's data" in out.stdout
    from_r = json.loads(next((root / "results").glob("*.json")).read_text(encoding="utf-8"))
    em = Emitter(script, root=root, inputs=["data/real.csv"])
    em.interval("ror", 3.84, 2.10, 7.02, digits=2)
    em.control("control.shuffled", 1.04, 0.81, 1.33,
               inputs=["data/simulated.csv", "./data/simulated.csv"], digits=2)  # fmt: skip
    em.control("control.headache", 0.97, 0.70, 1.35, digits=2)
    from_python = json.loads(em.write().read_text(encoding="utf-8"))
    assert from_r["controls"] == from_python["controls"] == {
        "control.shuffled": {"inputs": ["data/simulated.csv"]},
        "control.headache": {"inputs": []},
    }
    marks = [[(i["path"], i.get("synthetic"), i.get("control"))
              for i in fragment["provenance"]["inputs"]]
             for fragment in (from_r, from_python)]  # fmt: skip
    assert marks[0] == marks[1] == [("data/real.csv", None, None),
                                    ("data/simulated.csv", True, "control.shuffled")]  # fmt: skip
    assert from_r["values"] == from_python["values"]


FIRST_READS_R = """
if (!requireNamespace("jsonlite", quietly = TRUE) || !requireNamespace("digest", quietly = TRUE)) {
  cat("MISSING_DEPS\\n"); quit(status = 3)
}
source("%(emit)s")
em <- mg_emitter("%(script)s", inputs = c("data/validation.csv", "models/model.txt"))
em$add_input("data/simulated.csv", synthetic = TRUE)
em$value("auc", 0.71, digits = 2)
em$write()
em$write()
"""


@pytest.mark.parametrize("line", ["held_out:", "  'held_out' :"])
def test_r_and_python_record_first_reads_alike(tmp_path: Path, line: str) -> None:
    """Item 11: the record of first reads, the same from either language: each input's first
    read once, with the digests of the run and the plan's text under its digest; an input
    declared synthetic not entered, and nothing written again."""
    from manuscript_guard.emit import FIRST_READS, Emitter

    root = _parameter_project(tmp_path)
    for folder in ("data", "models", "design"):
        (root / folder).mkdir()
    for name in ("validation.csv", "simulated.csv"):
        (root / "data" / name).write_text(f"{name}\n1\n", encoding="utf-8")
    (root / "models" / "model.txt").write_text("beta 1.2\n", encoding="utf-8")
    plan = "# Plan\r\n\r\n```yaml\r\n" + line + "\r\n  - input: data/validation.csv\r\n```\r\n"
    (root / "design" / "plan.md").write_bytes(b"\xef\xbb\xbf" + plan.encode("utf-8"))
    script = root / "analysis" / "validate.R"
    script.write_text(FIRST_READS_R % {"emit": EMIT_R.as_posix(), "script": script.as_posix()},
                      encoding="utf-8")  # fmt: skip
    out = _run_r(script, root)
    assert out.returncode == 0, out.stderr
    record = root / FIRST_READS
    from_r = json.loads(record.read_text(encoding="utf-8"))
    record.unlink()
    em = Emitter(script, root=root, inputs=["data/validation.csv", "models/model.txt"])
    em.add_input("data/simulated.csv", synthetic=True)
    em.value("auc", 0.71, digits=2)
    em.write()
    from_python = json.loads(record.read_text(encoding="utf-8"))

    def kept(found: dict) -> tuple:
        reads = [{k: v for k, v in read.items() if k != "read_at"} for read in found["reads"]]
        return found["schema"], found["plans"], reads

    assert kept(from_r) == kept(from_python)
    assert [(read["script"], read["input"]) for read in from_python["reads"]] == [
        ("analysis/validate.R", "data/validation.csv"),
        ("analysis/validate.R", "models/model.txt")]  # fmt: skip
    assert list(from_python["plans"].values()) == [plan], "kept without its byte-order mark"


LABELS_R = """
if (!requireNamespace("jsonlite", quietly = TRUE) || !requireNamespace("digest", quietly = TRUE)) {
  cat("MISSING_DEPS\\n"); quit(status = 3)
}
source("%(emit)s")
em <- mg_emitter("%(script)s", ci_level = "95%%")
em$interval("ror", 3.8, 2.1, 7.0, digits = 2)
em$interval("ror", low = 2.5, high = 5.9, level = "90%%", digits = 2)
em$value("age.mean", 45.2, digits = 1)
em$value("age.sd", 12.3, digits = 1, spread = "sd", of = "age.mean")
em$write()
"""


def test_r_and_python_record_a_level_and_a_spread_alike(tmp_path: Path) -> None:
    """Item 33: the level the script states once, an interval's own, and a spread's kind."""
    from manuscript_guard.emit import Emitter

    root = _parameter_project(tmp_path)
    script = root / "analysis" / "labels.R"
    script.write_text(LABELS_R % {"emit": EMIT_R.as_posix(), "script": script.as_posix()},
                      encoding="utf-8")  # fmt: skip
    out = _run_r(script, root)
    assert out.returncode == 0, out.stderr
    fragment = next((root / "results").glob("*.json"))
    from_r = json.loads(fragment.read_text(encoding="utf-8"))["values"]
    em = Emitter(script, root=root, ci_level="95%")
    em.interval("ror", 3.8, 2.1, 7.0, digits=2)
    em.interval("ror", low=2.5, high=5.9, level="90%", digits=2)
    em.value("age.mean", 45.2, digits=1)
    em.value("age.sd", 12.3, digits=1, spread="sd", of="age.mean")
    from_python = em.document()["values"]
    for key in ("ror.ci_low", "ror.ci_high", "ror.ci90_low", "age.sd"):
        said = {k: from_r[key].get(k) for k in ("level", "spread", "of")}
        assert said == {k: from_python[key].get(k) for k in ("level", "spread", "of")}, key
    assert from_r["ror.ci_low"]["level"] == "95%" and from_r["age.sd"]["spread"] == "sd"


SKEW_R = """
if (!requireNamespace("jsonlite", quietly = TRUE) || !requireNamespace("digest", quietly = TRUE)) {
  cat("MISSING_DEPS\\n"); quit(status = 3)
}
source("%(emit)s")
em <- mg_emitter("%(script)s")
em$value("crp.mean", 5.1, digits = 1, variable = "crp",
         skewed_ok = "reported as the trial registered it")
em$value("crp.sd", 4.2, digits = 1, spread = "sd", of = "crp.mean")
em$value("los.mean", 6L, variable = "los")
em$write()
"""


def test_r_and_python_record_a_variable_and_a_reason_for_skew_alike(tmp_path: Path) -> None:
    """The variable of the data dictionary a mean is of, and the reason its skew is let
    stand, are written by both emitters as the same JSON for the same call."""
    from manuscript_guard.emit import Emitter

    root = _parameter_project(tmp_path)
    script = root / "analysis" / "skew.R"
    script.write_text(SKEW_R % {"emit": EMIT_R.as_posix(), "script": script.as_posix()},
                      encoding="utf-8")  # fmt: skip
    out = _run_r(script, root)
    assert out.returncode == 0, out.stderr
    fragment = next((root / "results").glob("*.json"))
    from_r = json.loads(fragment.read_text(encoding="utf-8"))["values"]
    em = Emitter(script, root=root)
    em.value("crp.mean", 5.1, digits=1, variable="crp",
             skewed_ok="reported as the trial registered it")  # fmt: skip
    em.value("crp.sd", 4.2, digits=1, spread="sd", of="crp.mean")
    em.value("los.mean", 6, variable="los")
    from_python = em.document()["values"]
    assert from_r == from_python
    assert from_r["crp.mean"]["variable"] == "crp"
    assert from_r["crp.mean"]["skewed_ok"] == "reported as the trial registered it"
    assert "skewed_ok" not in from_r["los.mean"] and "variable" not in from_r["crp.sd"]


@pytest.mark.parametrize(
    ("call", "said"),
    [
        ('em$value("m", 5, variable = "")', "variable names an entry"),
        ('em$value("m", 5, variable = 3)', "variable names an entry"),
        ('em$value("m", 5, variable = c("a", "b"))', "variable names an entry"),
        ('em$value("m", 5, variable = "crp", skewed_ok = "")', "skewed_ok is a sentence"),
        ('em$value("m", 5, variable = "crp", skewed_ok = "  ")', "skewed_ok is a sentence"),
        ('em$value("m", 5, variable = "crp", skewed_ok = 1)', "skewed_ok is a sentence"),
        ('em$value("m", 5, variable = "crp", skewed_ok = c("a", "b"))',
         "skewed_ok is a sentence"),
        ('em$value("m", 5, skewed_ok = "a reason")', "names its variable"),
    ],
)
def test_the_r_emitter_refuses_what_python_refuses_of_a_variable_and_its_skew(
    tmp_path: Path, call: str, said: str
) -> None:
    """A blank variable, and a reason for skew that is blank, not text, or said of a mean
    that names no variable, are refused by R as by Python (`tests/test_emit.py`)."""
    root = _parameter_project(tmp_path)
    script = root / "analysis" / "bad.R"
    body = SKEW_R.split("em$value(")[0] + call + "\n"
    script.write_text(body % {"emit": EMIT_R.as_posix(), "script": script.as_posix()},
                      encoding="utf-8")  # fmt: skip
    out = _run_r(script, root)
    assert out.returncode != 0 and said in out.stderr, out.stderr


SAME_AS_R = """
if (!requireNamespace("jsonlite", quietly = TRUE) || !requireNamespace("digest", quietly = TRUE)) {
  cat("MISSING_DEPS\\n"); quit(status = 3)
}
source("%(emit)s")
em <- mg_emitter("%(script)s")
em$value("cor.point", 0.4712, digits = 2)
em$value("cor.r", 0.4712, display = ".47", same_as = "cor.point")
res <- tryCatch(em$value("cor.self", 0.4712, digits = 2, same_as = "cor.self"),
                error = function(e) conditionMessage(e))
cat(res, "\\n")
em$write()
"""


def test_r_declares_a_second_display_same_as_its_quantity(tmp_path: Path) -> None:
    """The author's decision on #628: a second display of one value is declared with
    `same_as`, and both papers whose rebuild found it were written in R, whose `value()` had
    no `same_as`. R records it as Python does, and refuses a key declaring itself."""
    from manuscript_guard.emit import Emitter

    root = _parameter_project(tmp_path)
    script = root / "analysis" / "same.R"
    script.write_text(SAME_AS_R % {"emit": EMIT_R.as_posix(), "script": script.as_posix()},
                      encoding="utf-8")  # fmt: skip
    out = _run_r(script, root)
    assert out.returncode == 0, out.stderr
    assert "same_as itself" in out.stdout
    fragment = next((root / "results").glob("*.json"))
    from_r = json.loads(fragment.read_text(encoding="utf-8"))["values"]
    em = Emitter(script, root=root)
    em.value("cor.point", 0.4712, digits=2)
    em.value("cor.r", 0.4712, display=".47", same_as="cor.point")
    assert from_r["cor.r"] == em.document()["values"]["cor.r"]
    assert "cor.self" not in from_r


RAW_R = """
if (!requireNamespace("jsonlite", quietly = TRUE) || !requireNamespace("digest", quietly = TRUE)) {
  cat("MISSING_DEPS\\n"); quit(status = 3)
}
source("%(emit)s")
em <- mg_emitter("%(script)s", inputs = "data/crlf.csv")
em$value("n", 1L)
em$write()
"""


def test_r_and_python_record_an_inputs_raw_digest_alike(tmp_path: Path) -> None:
    """Item 35: the bytes as they are, line endings and all, which a Git LFS or git-annex
    pointer names the content by, beside the digest that ignores line endings."""
    import hashlib

    from manuscript_guard.emit import Emitter

    root = _parameter_project(tmp_path)
    (root / "data").mkdir()
    data = root / "data" / "crlf.csv"
    data.write_bytes(b"a,b\r\n1,2\r\n")
    script = root / "analysis" / "raw.R"
    script.write_text(RAW_R % {"emit": EMIT_R.as_posix(), "script": script.as_posix()},
                      encoding="utf-8")  # fmt: skip
    out = _run_r(script, root)
    assert out.returncode == 0, out.stderr
    fragment = next((root / "results").glob("*.json"))
    [from_r] = json.loads(fragment.read_text(encoding="utf-8"))["provenance"]["inputs"]
    em = Emitter(script, root=root, inputs=["data/crlf.csv"])
    em.value("n", 1)
    [from_python] = json.loads(em.write().read_text(encoding="utf-8"))["provenance"]["inputs"]
    raw = hashlib.sha256(b"a,b\r\n1,2\r\n").hexdigest()
    assert from_r["raw_sha256"] == from_python["raw_sha256"] == raw
    assert from_r["sha256"] == from_python["sha256"] != raw


def test_r_and_python_declare_and_read_parameters_alike(tmp_path: Path) -> None:
    """One meaning in two languages: the same calls give the same keys, values, displays,
    and the same answer to whether the script reads what it declared."""
    import runpy

    root = _parameter_project(tmp_path)
    r_script = root / "analysis" / "params.R"
    r_script.write_text(
        PARAMETERS_R % {"emit": EMIT_R.as_posix(), "script": r_script.as_posix()},
        encoding="utf-8",
    )
    out = _run_r(r_script, root)
    assert out.returncode == 0, f"{out.stdout}\n{out.stderr}"
    py_script = root / "analysis" / "params.py"
    py_script.write_text(PARAMETERS_PY, encoding="utf-8")

    def written(name: str) -> dict:
        path = root / "results" / name
        document = json.loads(path.read_text(encoding="utf-8"))
        validate(document, "results", path)
        return document["values"]

    from_r = written("params.json")
    runpy.run_path(str(py_script), run_name="__main__")
    from_python = written("params.json")
    params_r = {k: v for k, v in from_r.items() if k.startswith("param.")}
    params_py = {k: v for k, v in from_python.items() if k.startswith("param.")}
    assert params_r == params_py
    assert params_py["param.alpha"] == {
        "value": 0.025, "display": "0.025", "role": "parameter", "read": True,
    }  # fmt: skip
    assert [params_py[f"param.{k}"]["read"] for k in ("signal.min_cases", "forgotten")] == [
        False,
        False,
    ]


BELONGS_R = """
if (!requireNamespace("jsonlite", quietly = TRUE) || !requireNamespace("digest", quietly = TRUE)) {
  cat("MISSING_DEPS\\n"); quit(status = 3)
}
source("%(emit)s")
em <- mg_emitter("%(script)s")
em$value("or.point", 2.5, digits = 2)
em$value("or.p", 0.012, digits = 3, of = "or.point", family = "secondary")
em$value("female.pct", 52.1, digits = 1, of = "female.n", over = "cohort.n")
em$correction("secondary", "holm")
em$correction("exploratory", "none", reason = "hypothesis-generating")
em$correction("tertiary", "bonferroni", reason = "")
em$write()
"""

BELONGS_PY = """
from manuscript_guard.emit import Emitter

em = Emitter(__file__)
em.value("or.point", 2.5, digits=2)
em.value("or.p", 0.012, digits=3, of="or.point", family="secondary")
em.value("female.pct", 52.1, digits=1, of="female.n", over="cohort.n")
em.correction("secondary", "holm")
em.correction("exploratory", "none", reason="hypothesis-generating")
em.correction("tertiary", "bonferroni", reason="")
em.write()
"""


def test_r_and_python_say_alike_what_a_statistic_belongs_to(tmp_path: Path) -> None:
    """Item 13: `of`, `over`, `family` and the corrections, the same from either language;
    an empty reason left out by both, since the schema refuses one (round 1 of #267: R
    wrote it)."""
    import runpy

    root = _parameter_project(tmp_path)
    r_script = root / "analysis" / "belongs.R"
    r_script.write_text(
        BELONGS_R % {"emit": EMIT_R.as_posix(), "script": r_script.as_posix()},
        encoding="utf-8",
    )
    out = _run_r(r_script, root)
    assert out.returncode == 0, f"{out.stdout}\n{out.stderr}"
    py_script = root / "analysis" / "belongs.py"
    py_script.write_text(BELONGS_PY, encoding="utf-8")

    def written() -> dict:
        path = root / "results" / "belongs.json"
        document = json.loads(path.read_text(encoding="utf-8"))
        assert validate(document, "results", path).ok
        return {"values": document["values"], "corrections": document["corrections"]}

    from_r = written()
    runpy.run_path(str(py_script), run_name="__main__")
    assert written() == from_r
    assert from_r["values"]["female.pct"]["over"] == "cohort.n"


FROZEN_R = """
if (!requireNamespace("jsonlite", quietly = TRUE) || !requireNamespace("digest", quietly = TRUE)) {
  cat("MISSING_DEPS\\n"); quit(status = 3)
}
source("%(emit)s")
em <- mg_emitter("%(script)s")
em$value("n", 412L)
em$write()
"""


def test_r_and_python_keep_the_plan_alike(tmp_path: Path) -> None:
    """The plan as it stood when the first results were written, the same record from
    either language, and never written again."""
    from manuscript_guard.emit import freeze_plan

    root = _parameter_project(tmp_path)
    (root / "design").mkdir()
    plan = root / "design" / "plan.md"
    written = "# Analysis plan\r\n\r\n## Outcome\r\n\r\nHepatic injury, \u00e9tude.\r\n"
    # With the byte-order mark Notepad writes, which neither keeps (round 1 of #271).
    plan.write_bytes(b"\xef\xbb\xbf" + written.encode())
    script = root / "analysis" / "frozen.R"
    script.write_text(FROZEN_R % {"emit": EMIT_R.as_posix(), "script": script.as_posix()},
                      encoding="utf-8")  # fmt: skip
    out = _run_r(script, root)
    assert out.returncode == 0, out.stderr
    frozen = root / "design" / "plan.frozen.yaml"
    from_r = json.loads(frozen.read_text(encoding="utf-8"))
    out = _run_r(script, root)
    assert json.loads(frozen.read_text(encoding="utf-8")) == from_r, "written once"

    frozen.unlink()
    freeze_plan(root, script)
    from_python = json.loads(frozen.read_text(encoding="utf-8"))
    keep = ("schema", "by", "sha256", "plan")
    assert {k: from_r[k] for k in keep} == {k: from_python[k] for k in keep}
    assert from_python["plan"] == written, "kept without its byte-order mark"


FROZEN_COUNTS_R = """
if (!requireNamespace("jsonlite", quietly = TRUE) || !requireNamespace("digest", quietly = TRUE)) {
  cat("MISSING_DEPS\\n"); quit(status = 3)
}
source("%(emit)s")
em <- mg_emitter("%(script)s")
em$value("feasibility.n_reports", 4000L, quoted = FALSE)
em$value("quality.age.missing", 12L, quoted = FALSE)
%(more)s
em$write()
"""


@pytest.mark.parametrize(
    ("more", "frozen"),
    [
        ("", False),
        ('em$variable("age", "continuous", label = "age")', False),
        ('em$value("feasibility_n", 1L, quoted = FALSE)', True),
        ('em$value("qualityx.rows", 1L, quoted = FALSE)', True),
        ('em$value("cohort.feasibility.n", 1L, quoted = FALSE)', True),
        ('em$value("ror.n", 412L)', True),
        ('em$table("reports", "Reports", list(list(em$cell("{}", "feasibility.n_reports"))))',
         True),
        ('em$model("fit", lm(y ~ x, data.frame(x = 1:9, y = (1:9)^2)), name = "Fit")', True),
    ],
    ids=["counts", "a variable", "lookalike", "another lookalike", "in the middle", "a result",
         "a table", "a model"],
)
def test_r_freezes_the_plan_on_the_writes_python_does(
    tmp_path: Path, more: str, frozen: bool
) -> None:
    """#808: what the data hold freezes nothing, in R as in Python (`test_emit.py`)."""
    root = _parameter_project(tmp_path)
    (root / "design").mkdir()
    (root / "design" / "plan.md").write_text("# Analysis plan\n", encoding="utf-8")
    script = root / "analysis" / "00_feasibility.R"
    script.write_text(FROZEN_COUNTS_R % {"emit": EMIT_R.as_posix(), "script": script.as_posix(),
                                         "more": more}, encoding="utf-8")  # fmt: skip
    out = _run_r(script, root)
    assert out.returncode == 0, out.stderr
    assert (root / "design" / "plan.frozen.yaml").exists() is frozen


def test_r_freezes_nothing_on_a_write_of_no_key(tmp_path: Path) -> None:
    """`names()` of an empty list is NULL in R, and the empty list was written `[]`, which G12
    took for results with no frozen plan, and the schema refuses (rounds 1 and 2 of #883)."""
    from manuscript_guard.emit import counts_only

    root = _parameter_project(tmp_path)
    (root / "design").mkdir()
    (root / "design" / "plan.md").write_text("# Analysis plan\n", encoding="utf-8")
    script = root / "analysis" / "01_declare.R"
    script.write_text(
        (FROZEN_COUNTS_R % {"emit": EMIT_R.as_posix(), "script": script.as_posix(),
                            "more": 'em$variable("age", "continuous", label = "age")'})
        .replace('em$value("feasibility.n_reports", 4000L, quoted = FALSE)\n', "")
        .replace('em$value("quality.age.missing", 12L, quoted = FALSE)\n', ""),
        encoding="utf-8")  # fmt: skip
    out = _run_r(script, root)
    assert out.returncode == 0, out.stderr
    assert not (root / "design" / "plan.frozen.yaml").exists()
    written = root / "results" / "01_declare.json"
    document = json.loads(written.read_text(encoding="utf-8"))
    assert document["values"] == {} and counts_only(document)
    assert validate(document, "results", written).ok


FROZEN_SYNTHETIC_R = """
if (!requireNamespace("jsonlite", quietly = TRUE) || !requireNamespace("digest", quietly = TRUE)) {
  cat("MISSING_DEPS\\n"); quit(status = 3)
}
source("%(emit)s")
em <- mg_emitter("%(script)s")
em$add_input("simulated.csv", synthetic = TRUE)
em$add_input("codes.csv", synthetic = %(codes)s)
em$value("n", 412L)
em$write()
"""


@pytest.mark.parametrize("real", [False, True])
def test_r_marks_a_plan_frozen_on_synthetic_inputs_as_python_does(
    tmp_path: Path, real: bool
) -> None:
    """Round 1 of #390: both emitters say when the first results came from synthetic
    inputs only, which G12 then does not take for the study's first results. Python's
    mark is held by `test_a_plan_frozen_on_synthetic_inputs_only_says_so`, on the same
    inputs."""
    root = _parameter_project(tmp_path)
    (root / "design").mkdir()
    (root / "design" / "plan.md").write_text("# Analysis plan\n", encoding="utf-8")
    for name in ("simulated.csv", "codes.csv"):
        (root / name).write_text("x\n1\n", encoding="utf-8")
    script = root / "analysis" / "synthetic.R"
    codes = "FALSE" if real else "TRUE"
    script.write_text(FROZEN_SYNTHETIC_R % {"emit": EMIT_R.as_posix(), "script": script.as_posix(),
                                     "codes": codes}, encoding="utf-8")  # fmt: skip
    out = _run_r(script, root)
    assert out.returncode == 0, out.stderr
    kept = json.loads((root / "design" / "plan.frozen.yaml").read_text(encoding="utf-8"))
    assert kept.get("synthetic") is (None if real else True)


FROZEN_LATE_R = """
if (!requireNamespace("jsonlite", quietly = TRUE) || !requireNamespace("digest", quietly = TRUE)) {
  cat("MISSING_DEPS\\n"); quit(status = 3)
}
source("%(emit)s")
em <- mg_emitter("%(script)s")
em$value("n", 1L)
em$write()
"""


@pytest.mark.parametrize("kind", ["nothing", "counts", "no value", "a result", "a table",
                                  "unreadable", "values not a mapping",
                                  "its own earlier results"])  # fmt: skip
def test_r_says_a_plan_kept_when_results_were_already_written_came_late(
    tmp_path: Path, kind: str
) -> None:
    """Both emitters say a plan was kept late where the results folder held results before
    the write (Basile, 2026-12-14): R on what Python's
    `test_a_plan_kept_when_results_were_already_written_says_it_came_late` holds."""
    from test_emit import ON_DISK

    root = _parameter_project(tmp_path)
    (root / "design").mkdir()
    (root / "design" / "plan.md").write_text("# Analysis plan\n", encoding="utf-8")
    script = root / "analysis" / "late.R"
    text, late = ON_DISK[kind]
    if text is not None:
        (root / "results").mkdir(exist_ok=True)
        name = "late.json" if kind == "its own earlier results" else "00_before.json"
        (root / "results" / name).write_text(text, encoding="utf-8")
    script.write_text(FROZEN_LATE_R % {"emit": EMIT_R.as_posix(), "script": script.as_posix()},
                      encoding="utf-8")  # fmt: skip
    out = _run_r(script, root)
    assert out.returncode == 0, out.stderr
    kept = json.loads((root / "design" / "plan.frozen.yaml").read_text(encoding="utf-8"))
    assert kept.get("late") is (True if late else None)


@pytest.mark.parametrize(
    "written",
    [
        pytest.param("# Analysis plan\n".encode("utf-16"), id="UTF-16"),
        pytest.param("# Analysis plan\n".encode("utf-16-le"), id="UTF-16 with no mark"),
        pytest.param("# \u00e9tude\n".encode("cp1252"), id="Windows-1252"),
    ],
)
def test_a_plan_that_is_not_utf8_is_kept_by_neither_language(
    tmp_path: Path, written: bytes
) -> None:
    """Round 1 of #271: R stopped on a plan saved in UTF-16, with its results written and
    the rest of the script not run. Neither emitter keeps a plan that is not UTF-8 text,
    or that holds a NUL, and both finish."""
    from manuscript_guard.emit import freeze_plan

    root = _parameter_project(tmp_path)
    (root / "design").mkdir()
    (root / "design" / "plan.md").write_bytes(written)
    script = root / "analysis" / "frozen.R"
    script.write_text(FROZEN_R % {"emit": EMIT_R.as_posix(), "script": script.as_posix()},
                      encoding="utf-8")  # fmt: skip
    out = _run_r(script, root)
    assert out.returncode == 0, out.stderr
    frozen = root / "design" / "plan.frozen.yaml"
    assert not frozen.exists()
    assert freeze_plan(root, script) is None
    assert not frozen.exists()


UNFOLLOWED_R = """
if (!requireNamespace("jsonlite", quietly = TRUE) || !requireNamespace("digest", quietly = TRUE)) {
  cat("MISSING_DEPS\\n"); quit(status = 3)
}
source("%(emit)s")
em <- mg_emitter("%(script)s")
cfg <- list()
cfg$alpha <- em$parameter("in_a_list", 0.05)
cfg[["beta"]] <- em$parameter("in_a_list_by_name", 0.2)
env <- new.env()
env$min_cases <- em$parameter("in_an_environment", 3L)
both <- list(low = em$parameter("an_argument", 1L))
returned <- function() {
  1
  em$parameter("returned", 2L)  # the value of the block
}
returned_too <- function() {
  em$parameter("returned_too", 6L)
  # a line of comment after it
}
dropped <- function() {
  em$parameter("dropped", 4L)  # not the last
  1
}
signal <- returned() + returned_too() + dropped() + cfg$alpha + env$min_cases
level <- em$parameter("assigned_again", 0.1)
level <- 0.5
if (signal > 0) em$parameter("unbraced", 5L)
em$write()
"""


def test_r_claims_nothing_where_a_parameter_goes_unfollowed(tmp_path: Path) -> None:
    """Into a list or an environment the value is not followed, and R says nothing of it, as
    Python says nothing of an attribute. So does a call that is the value of its block,
    which a comment typed after it used to turn into a parameter never read. The last two
    are the limits DESIGN.md writes down: a name spelt the same anywhere in the file is a
    read, and so is a call with no braces round it and nothing reading it."""
    root = _parameter_project(tmp_path)
    script = root / "analysis" / "unfollowed.R"
    script.write_text(
        UNFOLLOWED_R % {"emit": EMIT_R.as_posix(), "script": script.as_posix()},
        encoding="utf-8",
    )
    out = _run_r(script, root)
    assert out.returncode == 0, f"{out.stdout}\n{out.stderr}"
    path = root / "results" / "unfollowed.json"
    values = json.loads(path.read_text(encoding="utf-8"))["values"]
    read = {
        key.removeprefix("param."): entry.get("read")
        for key, entry in values.items()
        if key.startswith("param.")
    }
    assert read == {
        "in_a_list": None,
        "in_a_list_by_name": None,
        "in_an_environment": None,
        "an_argument": True,
        "returned": None,
        "returned_too": None,
        "dropped": False,
        "assigned_again": True,
        "unbraced": True,
    }


def test_r_software_is_the_version_the_session_loaded(tmp_path: Path) -> None:
    root = _parameter_project(tmp_path)
    script = root / "analysis" / "soft.R"
    script.write_text(
        PARAMETERS_R % {"emit": EMIT_R.as_posix(), "script": script.as_posix()},
        encoding="utf-8",
    )
    out = _run_r(script, root)
    assert out.returncode == 0, out.stderr
    values = json.loads((root / "results" / "soft.json").read_text(encoding="utf-8"))["values"]
    for key in ("software.r", "software.stats"):
        assert values[key]["role"] == "software" and values[key]["label"] is True
        assert values[key]["value"] == values[key]["display"]


@pytest.mark.parametrize(
    ("call", "refusal"),
    [
        ('em$software("splines")', "has not loaded it"),
        ('em$parameter("Alpha", 0.05)', "lowercase letters"),
        ('em$dictionary("WHODrug")', "give its release"),
        ('em$dictionary("MedDRA", "27.0", release_file = "meddra_release.asc")',
         "was given, and meddra_release.asc says 26.1"),
        ('em$dictionary("MedDRA", release_file = "bad/meddra_release.asc")',
         "does not open with a MedDRA version"),
        # Round 1 of #287: 27.0 was recorded as "27", the text printing "MedDRA version 27".
        ('em$dictionary("MedDRA", 27.0)', "give the release as text"),
        # Round 2 of #287: two releases, or NA as text, are not one release.
        ('em$dictionary("WHODrug", c("B3", "C3"))', "give one release"),
        ('em$dictionary("WHODrug", NA_character_)', "give one release"),
    ],
)
def test_r_refuses_what_python_refuses(tmp_path: Path, call: str, refusal: str) -> None:
    root = _parameter_project(tmp_path)
    (root / "meddra_release.asc").write_text("26.1$English$$$$\n", encoding="utf-8")
    (root / "bad").mkdir()
    (root / "bad" / "meddra_release.asc").write_text("English$26.1$\n", encoding="utf-8")
    script = root / "analysis" / "refused.R"
    script.write_text(
        f'source("{EMIT_R.as_posix()}")\nem <- mg_emitter("{script.as_posix()}")\n{call}\n',
        encoding="utf-8",
    )
    out = _run_r(script, root)
    assert out.returncode != 0 and refusal in out.stderr, out.stderr


FLOWS_R = """
if (!requireNamespace("jsonlite", quietly = TRUE) || !requireNamespace("digest", quietly = TRUE)) {
  cat("MISSING_DEPS\\n"); quit(status = 3)
}
source("%(emit)s")
em <- mg_emitter("%(script)s")
em$flow("consort",
        stages = c("Assessed for eligibility" = 412, "Randomised" = 300),
        exclusions = list(c("Not meeting criteria" = 87, "Declined" = 25)),
        arms = c(Drug = 151, Placebo = 149))
em$flow("prisma",
        stages = c("Records" = 120, "Screened" = 100, "Included" = 12),
        exclusions = list(c("Duplicates" = 20), c("Not relevant" = 70, "No outcome" = 30)),
        overlapping = 2, quoted = FALSE)
em$value("cohort.n", 300L)
# A named `of` is still an array of keys (round 2 of #293: sapply over 1:2 names nothing).
em$relation("sum", "cohort.n", c(drug = "flow.consort.arm.1", placebo = "flow.consort.arm.2"))
em$relation("ratio", "cohort.n", c("flow.consort.stage.2", "flow.consort.stage.1"), scale = 412)
em$relation("at_most", "flow.prisma.stage.3", "flow.prisma.stage.2")
em$write()
"""

FLOWS_PY = """
from manuscript_guard.emit import Emitter
em = Emitter(__file__)
em.flow("consort",
        stages={"Assessed for eligibility": 412, "Randomised": 300},
        exclusions=[{"Not meeting criteria": 87, "Declined": 25}],
        arms={"Drug": 151, "Placebo": 149})
em.flow("prisma",
        stages={"Records": 120, "Screened": 100, "Included": 12},
        exclusions=[{"Duplicates": 20}, {"Not relevant": 70, "No outcome": 30}],
        overlapping=[2], quoted=False)
em.value("cohort.n", 300)
em.relation("sum", "cohort.n", ["flow.consort.arm.1", "flow.consort.arm.2"])
em.relation("ratio", "cohort.n", ["flow.consort.stage.2", "flow.consort.stage.1"], scale=412)
em.relation("at_most", "flow.prisma.stage.3", ["flow.prisma.stage.2"])
em.write()
"""


def test_r_and_python_write_the_same_flows_and_relations(tmp_path: Path) -> None:
    """A flow is its counts as values and its record of labels and keys; a relation is its
    kind and keys. The same calls in either language write the same of each, and G8 reads
    either the same way."""
    import runpy

    from manuscript_guard.contracts import load_results
    from manuscript_guard.gates import check_relations

    root = _parameter_project(tmp_path)
    r_script = root / "analysis" / "flows.R"
    r_script.write_text(
        FLOWS_R % {"emit": EMIT_R.as_posix(), "script": r_script.as_posix()}, encoding="utf-8"
    )
    out = _run_r(r_script, root)
    assert out.returncode == 0, f"{out.stdout}\n{out.stderr}"
    path = root / "results" / "flows.json"

    def written() -> dict:
        document = json.loads(path.read_text(encoding="utf-8"))
        assert validate(document, "results", path).ok
        return document

    from_r = written()
    results, report = load_results(root / "results")
    assert report.ok, report.findings
    assert check_relations(results).findings == ()
    (root / "analysis" / "flows.py").write_text(FLOWS_PY, encoding="utf-8")
    runpy.run_path(str(root / "analysis" / "flows.py"), run_name="__main__")
    from_python = written()
    assert from_r["relations"] == from_python["relations"]
    assert from_r["flows"] == from_python["flows"]
    assert from_python["flows"]["prisma"]["overlapping"] == [2]
    assert from_python["relations"][0]["of"] == ["flow.consort.arm.1", "flow.consort.arm.2"]
    assert from_python["flows"]["prisma"]["exclusions"][0] == [
        {"reason": "Duplicates", "key": "flow.prisma.excluded.1.1"}
    ]
    counts = {k: v for k, v in from_python["values"].items() if k.startswith("flow.")}
    assert {k: v for k, v in from_r["values"].items() if k.startswith("flow.")} == counts
    assert counts["flow.consort.excluded.1.2"] == {"value": 25, "display": "25"}
    # A flow drawn and not quoted writes every count as an intermediate (round 2's CI of
    # #293: the example's flow repeats counts it already quotes).
    assert counts["flow.prisma.stage.1"] == {"value": 120, "display": "120", "quoted": False}


@pytest.mark.parametrize(
    ("call", "refusal"),
    [
        ('em$flow("c", stages = c(A = 412, B = 301), exclusions = list(c(X = 87, Y = 25)))',
         "less its exclusions"),
        ('em$flow("c", stages = c(A = 412, B = 300), exclusions = list(c(X = 87, Y = 25)), '
         'arms = c(D = 151, P = 150))', "the arms sum to 301"),
        ('em$flow("c", stages = c(A = 412, B = 300), exclusions = list())', "need 1 set(s)"),
        ('em$flow("c", stages = c(A = 412.5, B = 300), exclusions = list(c(X = 112.5)))',
         "whole number"),
        ('em$flow("c", stages = c(412, 300), exclusions = list(c(X = 112)))', "by its label"),
        ('em$flow("c", stages = c(A = 412, B = 300), exclusions = list(c(X = 60, Y = 40)), '
         'overlapping = TRUE)', "cannot account for the 112 excluded"),
        ('em$flow("c", stages = c(A = 412, B = 300), exclusions = list(c(X = 112)), '
         'overlapping = 2)', "from 1 to 1"),
        ('em$flow("c", stages = c(A = 3, B = 2, C = 1), exclusions = list(c(X = 1, Y = 1), '
         'c(Z = 2)), overlapping = 1)', "stage 2 (2) less its exclusions (2)"),
        ('em$relation("mean", "a", "b")', "the kinds are"),
        ('em$relation("difference", "a", "b")', "is of 2 key"),
        ('em$relation("ratio", "a", c("b", "c"), scale = 0)', "positive number"),
        # Round 1 of #293: a key that is no results key is refused at the call, as Python's.
        ('em$relation("sum", "a", "Cohort N")', "'Cohort N' is no results key"),
        ('em$relation("sum", "a b", "b")', "'a b' is no results key"),
    ],
)  # fmt: skip
def test_r_refuses_the_flows_and_relations_python_refuses(
    tmp_path: Path, call: str, refusal: str
) -> None:
    root = _parameter_project(tmp_path)
    script = root / "analysis" / "refused.R"
    script.write_text(
        f'source("{EMIT_R.as_posix()}")\nem <- mg_emitter("{script.as_posix()}")\n{call}\n',
        encoding="utf-8",
    )
    out = _run_r(script, root)
    assert out.returncode != 0 and refusal in out.stderr, out.stderr


DICTIONARIES = {
    "R": """
if (!requireNamespace("jsonlite", quietly = TRUE) || !requireNamespace("digest", quietly = TRUE)) {
  cat("MISSING_DEPS\\n"); quit(status = 3)
}
source("%(emit)s")
em <- mg_emitter("%(script)s")
em$dictionary("MedDRA", release_file = "data/MedAscii/meddra_release.asc")
em$dictionary("WHODrug", "Global  B3 March 2025")
em$dictionary("ICD-10", "2019")
em$write()
""",
    "py": """
from manuscript_guard.emit import Emitter
em = Emitter(__file__)
em.dictionary("MedDRA", release_file="data/MedAscii/meddra_release.asc")
em.dictionary("WHODrug", "Global  B3 March 2025")
em.dictionary("ICD-10", "2019")
em.write()
""",
}


def test_r_and_python_declare_a_dictionary_alike(tmp_path: Path) -> None:
    """The same calls give the same keys and releases, and the release file as an input."""
    import runpy

    root = _parameter_project(tmp_path)
    folder = root / "data" / "MedAscii"
    folder.mkdir(parents=True)
    (folder / "meddra_release.asc").write_bytes(b"\xef\xbb\xbf26.1$English$$$$\r\n")
    r_script = root / "analysis" / "dict_r.R"
    r_script.write_text(
        DICTIONARIES["R"] % {"emit": EMIT_R.as_posix(), "script": r_script.as_posix()},
        encoding="utf-8",
    )
    out = _run_r(r_script, root)
    assert out.returncode == 0, out.stderr
    py_script = root / "analysis" / "dict_py.py"
    py_script.write_text(DICTIONARIES["py"], encoding="utf-8")
    runpy.run_path(str(py_script), run_name="__main__")

    def read(name: str) -> tuple[dict, list]:
        document = json.loads((root / "results" / name).read_text(encoding="utf-8"))
        return document["values"], [i["path"] for i in document["provenance"]["inputs"]]

    r_values, r_inputs = read("dict_r.json")
    py_values, py_inputs = read("dict_py.json")
    assert r_values == py_values
    assert {key: value["display"] for key, value in py_values.items()} == {
        "dictionary.meddra": "26.1",
        "dictionary.whodrug": "Global B3 March 2025",
        "dictionary.icd_10": "2019",
    }
    assert r_inputs == py_inputs == ["data/MedAscii/meddra_release.asc"]


DATASETS = {
    "R": """
if (!requireNamespace("jsonlite", quietly = TRUE) || !requireNamespace("digest", quietly = TRUE)) {
  cat("MISSING_DEPS\\n"); quit(status = 3)
}
source("%(emit)s")
em <- mg_emitter("%(script)s")
em$dataset("vigibase", "data/extract.csv", extracted = "2024-03-01",
           covers = c(NA, "2023-12-31"), version = "2024  Q1", fingerprint = "%(pin)s",
           dates = as.Date(c("2023-01-05", NA, "2023-12-30")))
em$dataset("faers-q4", c("data/demo.csv", "data/extract.csv"), extracted = "2024-02",
           covers = c("2004", "2023-12"), fingerprint = "%(both)s", dates = c(2004, 2023))
em$value("period.start", "2015-01-01", display = "1 January 2015")
em$write()
""",
    "py": """
from datetime import date
from manuscript_guard.emit import Emitter
em = Emitter(__file__)
em.dataset("vigibase", "data/extract.csv", extracted="2024-03-01",
           covers=(None, "2023-12-31"), version="2024  Q1", fingerprint="%(pin)s",
           dates=[date(2023, 1, 5), None, date(2023, 12, 30)])
em.dataset("faers-q4", ["data/demo.csv", "data/extract.csv"], extracted="2024-02",
           covers=("2004", "2023-12"), fingerprint="%(both)s", dates=[2004, 2023])
em.value("period.start", "2015-01-01", display="1 January 2015")
em.write()
""",
}


def _dataset_project(
    tmp_path: Path, english: str | None = "en-US"
) -> tuple[Path, dict[str, str]]:
    from manuscript_guard.datasets import dataset_digest
    from manuscript_guard.digests import input_digest

    root = _parameter_project(tmp_path)
    paper = root / "paper.yaml"
    text = paper.read_text(encoding="utf-8")
    assert text.count("english_variant: en-GB\n") == 1
    line = "" if english is None else f"english_variant: {english}\n"
    paper.write_text(text.replace("english_variant: en-GB\n", line), encoding="utf-8")
    (root / "data").mkdir()
    # CRLF, so that the digest the pin is of is the one with line endings left out.
    (root / "data" / "extract.csv").write_bytes(b"id,received\r\n1,2023-01-05\r\n")
    (root / "data" / "demo.csv").write_bytes(b"id,age\n1,40\n")
    pins = {
        "pin": input_digest(root / "data" / "extract.csv")[:16],
        "both": dataset_digest(sorted(
            (f"data/{name}", input_digest(root / "data" / name))
            for name in ("extract.csv", "demo.csv")
        ))[:16],
    }  # fmt: skip
    return root, pins


def test_r_and_python_declare_a_dataset_alike(tmp_path: Path) -> None:
    """The same calls give the same keys, displays and records: dates at each precision,
    one end of a period, a version, several files under one pin, and the data's own dates."""
    import runpy

    root, pins = _dataset_project(tmp_path)
    r_script = root / "analysis" / "data_r.R"
    r_script.write_text(DATASETS["R"] % {"emit": EMIT_R.as_posix(), "script": r_script.as_posix(),
                                         **pins}, encoding="utf-8")  # fmt: skip
    out = _run_r(r_script, root)
    assert out.returncode == 0, out.stderr
    py_script = root / "analysis" / "data_py.py"
    py_script.write_text(DATASETS["py"] % pins, encoding="utf-8")
    runpy.run_path(str(py_script), run_name="__main__")

    def read(name: str) -> dict:
        return json.loads((root / "results" / name).read_text(encoding="utf-8"))

    r_document, py_document = read("data_r.json"), read("data_py.json")
    assert r_document["values"] == py_document["values"]
    assert r_document["datasets"] == py_document["datasets"]
    assert py_document["values"]["dataset.vigibase.extracted"]["display"] == "March 1, 2024"
    assert py_document["values"]["dataset.faers_q4.extracted"]["display"] == "February 2024"
    assert py_document["datasets"]["faers-q4"]["observed"] == {
        "earliest": "2004", "latest": "2023", "count": 2,
    }  # fmt: skip
    assert [i["path"] for i in r_document["provenance"]["inputs"]] == [
        i["path"] for i in py_document["provenance"]["inputs"]
    ]
    report = validate(r_document, "results", root / "results" / "data_r.json")
    assert report.ok, report.render(root)


def test_r_and_python_print_day_month_year_where_the_paper_declares_no_english(
    tmp_path: Path,
) -> None:
    """Basile, 2026-10-23: no English declared, a date is printed as the build's English
    with no region has it, the day before the month, by both emitters."""
    import runpy

    root, pins = _dataset_project(tmp_path, None)
    r_script = root / "analysis" / "data_r.R"
    r_script.write_text(DATASETS["R"] % {"emit": EMIT_R.as_posix(), "script": r_script.as_posix(),
                                         **pins}, encoding="utf-8")  # fmt: skip
    out = _run_r(r_script, root)
    assert out.returncode == 0, out.stderr
    py_script = root / "analysis" / "data_py.py"
    py_script.write_text(DATASETS["py"] % pins, encoding="utf-8")
    runpy.run_path(str(py_script), run_name="__main__")
    for name in ("data_r.json", "data_py.json"):
        values = json.loads((root / "results" / name).read_text(encoding="utf-8"))["values"]
        assert values["dataset.vigibase.extracted"]["display"] == "1 March 2024", name


def test_r_reads_the_english_from_its_own_line_and_not_from_a_flow_mapping(
    tmp_path: Path,
) -> None:
    """A known gap (DESIGN.md, Known gaps, "The English a dataset's date is printed in is read
    when the analysis runs"): R reads `english_variant` from its own line of `paper.yaml`, not
    as YAML, and takes no English where it finds none there: a value in a flow mapping is not
    seen, so an American paper that declares itself so prints "1 March 2024" from R, where
    Python prints "March 1, 2024"."""
    import runpy

    root, pins = _dataset_project(tmp_path, None)
    (root / "paper.yaml").write_text(
        '{schema: manuscript-guard/paper/1, title: "P", english_variant: en-US}\n',
        encoding="utf-8")  # fmt: skip
    r_script = root / "analysis" / "data_r.R"
    r_script.write_text(DATASETS["R"] % {"emit": EMIT_R.as_posix(), "script": r_script.as_posix(),
                                         **pins}, encoding="utf-8")  # fmt: skip
    out = _run_r(r_script, root)
    assert out.returncode == 0, out.stderr
    py_script = root / "analysis" / "data_py.py"
    py_script.write_text(DATASETS["py"] % pins, encoding="utf-8")
    runpy.run_path(str(py_script), run_name="__main__")
    shown = {name: json.loads((root / "results" / name).read_text(encoding="utf-8"))["values"][
        "dataset.vigibase.extracted"]["display"] for name in ("data_r.json", "data_py.json")}
    assert shown == {"data_r.json": "1 March 2024", "data_py.json": "March 1, 2024"}


DATASET_INPUTS = {
    "R": """
if (!requireNamespace("jsonlite", quietly = TRUE) || !requireNamespace("digest", quietly = TRUE)) {
  cat("MISSING_DEPS\\n"); quit(status = 3)
}
source("%(emit)s")
em <- mg_emitter("%(script)s", inputs = "data/../data/demo.csv")
em$dataset("vigibase", "./data/extract.csv", extracted = "2024-03-01", fingerprint = "%(pin)s")
em$add_input(factor("data/extract.csv"), restricted = TRUE)
em$add_input(c("%(root)s/data/demo.csv", "../shared.csv"))
em$add_input("%(shared)s", synthetic = TRUE)
em$write()
""",
    "py": """
from manuscript_guard.emit import Emitter
em = Emitter(__file__, inputs=["data/../data/demo.csv"])
em.dataset("vigibase", "./data/extract.csv", extracted="2024-03-01", fingerprint="%(pin)s")
em.add_input("data/extract.csv", restricted=True)
for path in ("%(root)s/data/demo.csv", "../shared.csv"):
    em.add_input(path)
em.add_input("%(shared)s", synthetic=True)
em.write()
""",
}


def test_r_and_python_record_a_file_however_spelt_as_one_input_alike(tmp_path: Path) -> None:
    """The review of 76880fc3 (#392): R declared a dataset's file under its first spelling,
    and Python under its path from the project, so the same calls wrote different inputs. R
    resolved links and a leading ".." where Python read the text. Both now record the path
    from the project with "." and ".." collapsed as text, once, with the marks each spelling
    gave it; in R a path given as a factor keeps its mark too."""
    import runpy

    root, pins = _dataset_project(tmp_path)
    (root.parent / "shared.csv").write_bytes(b"id\n1\n")
    paths = {"root": root.as_posix(), "shared": (root.parent / "shared.csv").as_posix(), **pins}
    r_script = root / "analysis" / "inputs_r.R"
    r_script.write_text(DATASET_INPUTS["R"] % {"emit": EMIT_R.as_posix(),
                                               "script": r_script.as_posix(), **paths},
                        encoding="utf-8")  # fmt: skip
    out = _run_r(r_script, root)
    assert out.returncode == 0, out.stderr
    py_script = root / "analysis" / "inputs_py.py"
    py_script.write_text(DATASET_INPUTS["py"] % paths, encoding="utf-8")
    runpy.run_path(str(py_script), run_name="__main__")

    def inputs(name: str) -> list[dict]:
        document = json.loads((root / "results" / name).read_text(encoding="utf-8"))
        return document["provenance"]["inputs"]

    assert inputs("inputs_r.json") == inputs("inputs_py.json")
    assert [(i["path"], i.get("restricted"), i.get("synthetic"))
            for i in inputs("inputs_r.json")] == [
        ("data/demo.csv", None, None),
        ("data/extract.csv", True, None),
        ("../shared.csv", None, True),
    ]  # fmt: skip


SPELT_R = """
if (!requireNamespace("jsonlite", quietly = TRUE) || !requireNamespace("digest", quietly = TRUE)) {
  cat("MISSING_DEPS\\n"); quit(status = 3)
}
source("%(emit)s")
em <- mg_emitter("%(script)s")
em$dataset("vigibase", "~/paper/data/extract.csv", extracted = "2024-03-01",
           fingerprint = "%(pin)s")
em$add_input("%(via)s/data/extract.csv", restricted = TRUE)
em$add_input("~/paper/data/demo.csv")
em$add_input("%(via)s/data/demo.csv", synthetic = TRUE)
em$write()
"""


def test_r_and_python_name_a_file_spelt_from_home_or_through_a_link_from_the_project(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Round 1 of #409: the root is resolved and an input was read as text, so a path from
    the home folder, or through a folder that links to the project, was recorded as written
    where #392's R recorded the path from the project."""
    from test_review_plan import link_directory

    from manuscript_guard.emit import Emitter

    root, pins = _dataset_project(tmp_path)
    link_directory(tmp_path / "via", root)
    home = {"HOME": str(tmp_path), "R_USER": str(tmp_path), "USERPROFILE": str(tmp_path)}
    script = root / "analysis" / "spelt.R"
    script.write_text(SPELT_R % {"emit": EMIT_R.as_posix(), "script": script.as_posix(),
                                 "via": (tmp_path / "via").as_posix(), **pins},
                      encoding="utf-8")  # fmt: skip
    out = subprocess.run(
        [RSCRIPT, "--vanilla", str(script)], capture_output=True, text=True, encoding="utf-8",
        errors="replace", cwd=root, env={**os.environ, **home},
    )  # fmt: skip
    if out.returncode == 3:
        pytest.skip("R packages jsonlite and digest are not installed")
    assert out.returncode == 0, out.stderr
    from_r = json.loads((root / "results" / "spelt.json").read_text(encoding="utf-8"))
    for name, value in home.items():
        monkeypatch.setenv(name, value)
    em = Emitter(script, root=root)
    em.dataset("vigibase", "~/paper/data/extract.csv", extracted="2024-03-01",
               fingerprint=pins["pin"])  # fmt: skip
    em.add_input(tmp_path / "via" / "data" / "extract.csv", restricted=True)
    em.add_input("~/paper/data/demo.csv")
    em.add_input(tmp_path / "via" / "data" / "demo.csv", synthetic=True)
    from_python = em.document()
    assert from_r["provenance"]["inputs"] == from_python["provenance"]["inputs"]
    assert from_r["datasets"] == from_python["datasets"]
    assert [(i["path"], i.get("restricted"), i.get("synthetic"))
            for i in from_r["provenance"]["inputs"]] == [
        ("data/extract.csv", True, None),
        ("data/demo.csv", None, True),
    ]  # fmt: skip


LINKED_R = """
if (!requireNamespace("jsonlite", quietly = TRUE) || !requireNamespace("digest", quietly = TRUE)) {
  cat("MISSING_DEPS\\n"); quit(status = 3)
}
source("%(emit)s")
em <- mg_emitter("%(script)s")
em$add_input("data/link.csv", restricted = TRUE)
em$value("n", 1L)
em$write()
"""


def test_r_and_python_record_a_linked_input_by_its_own_path(tmp_path: Path) -> None:
    """A git-annex input is a link into the annex, and the link's own path names it. R's
    `normalizePath` followed it to the annex (the review of 76880fc3, #392)."""
    from manuscript_guard.emit import Emitter

    root = _parameter_project(tmp_path)
    (root / "annex").mkdir()
    (root / "annex" / "SHA256E-s6--0a1b.csv").write_bytes(b"id\n1\n")
    (root / "data").mkdir()
    try:
        (root / "data" / "link.csv").symlink_to(root / "annex" / "SHA256E-s6--0a1b.csv")
    except OSError:
        pytest.skip("this system makes no symbolic links")
    script = root / "analysis" / "linked.R"
    script.write_text(LINKED_R % {"emit": EMIT_R.as_posix(), "script": script.as_posix()},
                      encoding="utf-8")  # fmt: skip
    out = _run_r(script, root)
    assert out.returncode == 0, out.stderr
    from_r = json.loads((root / "results" / "linked.json").read_text(encoding="utf-8"))
    em = Emitter(script, root=root)
    em.add_input("data/link.csv", restricted=True)
    em.value("n", 1)
    from_python = json.loads(em.write().read_text(encoding="utf-8"))
    assert from_r["provenance"]["inputs"] == from_python["provenance"]["inputs"]
    assert [i["path"] for i in from_r["provenance"]["inputs"]] == ["data/link.csv"]


WORKDIR_R = """
if (!requireNamespace("jsonlite", quietly = TRUE) || !requireNamespace("digest", quietly = TRUE)) {
  cat("MISSING_DEPS\\n"); quit(status = 3)
}
source("%(emit)s")
em <- mg_emitter("%(script)s")
%(add)s
em$value("n", 1L)
%(between)s
em$write()
"""


def _added_in_r(input: str) -> str:
    """The R call that reads `input`: as an input, or as a dictionary's release file."""
    if input.startswith("release:"):
        named = input.removeprefix("release:")
        return f'em$dictionary("Terms", "1.0", release_file = "{named}")'
    return f'em$add_input("{input}")'


def _without_paths(said: str) -> str:
    """A refusal with the paths it names taken out, the same words in R and in Python."""
    return re.sub(r"(?:[A-Za-z]:[/\\]|(?<![\w.~])/)[^,]*", "<path>", said.strip())


@pytest.mark.parametrize(
    ("ran_in", "between", "input", "recorded"),
    [
        (".", "", "data/tiny.csv", "data/tiny.csv"),
        # Run from a folder that holds another file of that name, both refuse.
        ("analysis", "", "data/tiny.csv", None),
        # Run from a folder that holds none, both read the root's.
        ("elsewhere", "", "data/tiny.csv", "data/tiny.csv"),
        # A `setwd()` between adding the input and `write()` digests the file added.
        (".", 'setwd("analysis")', "data/tiny.csv", "data/tiny.csv"),
        # A dictionary's release file is an input, read where any is.
        ("analysis", "", "release:data/tiny.csv", None),
        ("elsewhere", "", "release:data/tiny.csv", "data/tiny.csv"),
        # `~raw` is a folder of the project, where Python expanded it.
        (".", "", "~raw/tiny.csv", "~raw/tiny.csv"),
        # On Windows `~` is R's home, R_USER (Documents unless set), where Python's is the
        # user's folder: each the folder its language's own readers open (Accepted).
        pytest.param(".", "", "~/tiny.csv", "home",
                     marks=pytest.mark.skipif(os.name != "nt", reason="Windows's home")),
    ],
    ids=["from the root", "beside another file", "from a folder without one",
         "setwd before write", "a release file beside another", "a release file", "~raw",
         "home"],
)  # fmt: skip
def test_both_emitters_read_a_relative_input_from_the_root_and_refuse_another_where_it_runs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, ran_in: str, between: str, input: str,
    recorded: str | None,
) -> None:
    """F07 of the Known-gaps triage (Basile, 2026-12-14): R read a relative input from its
    working directory where a file of that name was there, recorded its path when it was
    added and digested it at `write()`, and took `~raw` for a home. Both emitters read a
    relative input from the project root, refuse it in the same words where the folder the
    analysis runs in holds another file of that name, and digest the file declared; `~` is
    still each language's home."""
    from manuscript_guard.digests import input_digest
    from manuscript_guard.emit import Emitter

    root = _parameter_project(tmp_path)
    r_home, py_home = tmp_path / "r_home", tmp_path / "py_home"
    for folder, text in ((root / "data", "a\n1\n"), (root / "analysis" / "data", "a\n2\n"),
                         (r_home, "a\n3\n"), (py_home, "a\n4\n"), (root / "~raw", "a\n5\n")):
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "tiny.csv").write_text(text, encoding="utf-8")
    (root / "elsewhere").mkdir()
    script = root / "analysis" / "work.R"
    script.write_text(WORKDIR_R % {"emit": EMIT_R.as_posix(), "script": script.as_posix(),
                                   "add": _added_in_r(input), "between": between},
                      encoding="utf-8")  # fmt: skip
    homes = {"R_USER": str(r_home), "HOME": str(r_home), "USERPROFILE": str(py_home)}
    out = subprocess.run(
        [RSCRIPT, "--vanilla", str(script)], capture_output=True, text=True, encoding="utf-8",
        errors="replace", cwd=root / ran_in, env={**os.environ, **homes},
    )  # fmt: skip
    if out.returncode == 3:
        pytest.skip("R packages jsonlite and digest are not installed")
    for name, value in homes.items():
        monkeypatch.setenv(name, value)
    monkeypatch.chdir(root / ran_in)
    em = Emitter(script, root=root)
    named = input.removeprefix("release:")

    def declare() -> None:
        if named != input:
            em.dictionary("Terms", "1.0", release_file=named)
        else:
            em.add_input(input)

    if recorded is None:
        assert out.returncode != 0
        with pytest.raises(ValueError) as raised:
            declare()
        # R says "Error" and "Execution halted" in the system's language: the refusal alone.
        found = re.search(r"\S+: the emitter reads .*? give the path in full", out.stderr, re.S)
        assert found, out.stderr
        by_r = found.group(0)
        assert _without_paths(by_r) == _without_paths(str(raised.value))
        for said in (by_r, str(raised.value)):
            assert said.replace("\\", "/").count("/analysis/data/tiny.csv") == 1, said
        return
    assert out.returncode == 0, out.stderr
    [from_r] = json.loads((root / "results" / "work.json").read_text(encoding="utf-8"))[
        "provenance"]["inputs"]  # fmt: skip
    declare()
    [from_python] = em.document()["provenance"]["inputs"]
    if recorded == "home":
        assert (from_r["path"], from_r["sha256"]) == (
            "../r_home/tiny.csv", input_digest(r_home / "tiny.csv"))
        assert (from_python["path"], from_python["sha256"]) == (
            "../py_home/tiny.csv", input_digest(py_home / "tiny.csv"))
        return
    for written in (from_r, from_python):
        assert (written["path"], written["sha256"]) == (recorded, input_digest(root / recorded))


CASES_R = """
if (!requireNamespace("jsonlite", quietly = TRUE) || !requireNamespace("digest", quietly = TRUE)) {
  cat("MISSING_DEPS\\n"); quit(status = 3)
}
source("%(emit)s")
em <- mg_emitter("%(script)s")
for (spelt in c(%(spelt)s)) em$add_input(spelt)
em$value("n", 1L)
em$write()
"""


def _inputs_by_r(root: Path, spelt: list[str]) -> list[tuple[str, str]]:
    """What R records of the inputs `spelt`, each declared in turn, run from the root."""
    script = root / "analysis" / "cases.R"
    script.write_text(CASES_R % {"emit": EMIT_R.as_posix(), "script": script.as_posix(),
                                 "spelt": ", ".join(f'"{one}"' for one in spelt)},
                      encoding="utf-8")  # fmt: skip
    out = _run_r(script, root)
    assert out.returncode == 0, out.stderr
    inputs = json.loads((root / "results" / "cases.json").read_text(encoding="utf-8"))[
        "provenance"]["inputs"]  # fmt: skip
    return [(one["path"], one["sha256"]) for one in inputs]


def _inputs_by_python(root: Path, spelt: list[str]) -> list[tuple[str, str]]:
    from manuscript_guard.emit import Emitter

    em = Emitter(root / "analysis" / "cases.R", root=root)
    for one in spelt:
        em.add_input(one)
    return [(one["path"], one["sha256"]) for one in em.document()["provenance"]["inputs"]]


def test_both_emitters_record_one_file_spelt_in_two_cases_as_the_disk_names_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """F07 of the Known-gaps triage: on Windows a path was recorded in the case it was written
    in, so one file spelt in two cases was two inputs. Where the system ignores case, both
    emitters record each name as its folder lists it."""
    from manuscript_guard.digests import input_digest

    root = _parameter_project(tmp_path)
    (root / "data" / "sub").mkdir(parents=True)
    (root / "data" / "sub" / "x.csv").write_text("a\n1\n", encoding="utf-8")
    if not (root / "DATA" / "SUB" / "X.csv").exists():
        pytest.skip("a file system that tells case apart")
    spelt = ["DATA/Sub/X.CSV", "data/sub/x.csv", "data/./SUB/x.csv"]
    monkeypatch.chdir(root)
    expected = [("data/sub/x.csv", input_digest(root / "data" / "sub" / "x.csv"))]
    assert _inputs_by_r(root, spelt) == expected
    assert _inputs_by_python(root, spelt) == expected


def test_both_emitters_record_a_path_through_a_link_as_the_file_the_system_reads(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """F07 of the Known-gaps triage: `data/linked/../x.csv`, where `data/linked` is a link,
    was recorded as `data/x.csv` while Linux and macOS read the file beside the link's
    target. Both emitters record the file the system reads; Windows collapses ".." as text."""
    from test_review_plan import link_directory

    from manuscript_guard.digests import input_digest

    root = _parameter_project(tmp_path)
    (root / "data").mkdir()
    (root / "data" / "x.csv").write_text("here\n1\n", encoding="utf-8")
    (root / "elsewhere" / "inner").mkdir(parents=True)
    (root / "elsewhere" / "x.csv").write_text("beside the target\n2\n", encoding="utf-8")
    link_directory(root / "data" / "linked", root / "elsewhere" / "inner")
    monkeypatch.chdir(root)
    read = "data/x.csv" if os.name == "nt" else "elsewhere/x.csv"
    expected = [(read, input_digest(root / read))]
    assert _inputs_by_r(root, ["data/linked/../x.csv"]) == expected
    assert _inputs_by_python(root, ["data/linked/../x.csv"]) == expected


FLOW_STEPS_R = """
if (!requireNamespace("jsonlite", quietly = TRUE) || !requireNamespace("digest", quietly = TRUE)) {
  cat("MISSING_DEPS\\n"); quit(status = 3)
}
source("%(emit)s")
em <- mg_emitter("%(script)s")
em$flow("prisma", stages = c(Records = 1200, Screened = 1000, Sought = 300, Assessed = 250),
        exclusions = list(c(Duplicates = 150, Automation = 80), c(Excluded = 700),
                          c("Not retrieved" = 50)),
        overlapping = %(overlapping)s)
em$write()
"""


@pytest.mark.parametrize(
    ("overlapping", "written"),
    [("c(1, 3)", [1, 3]), ("c(3, 1, 1)", [1, 3]), ("1L", [1]), ("1", [1]),
     # The other side: a number that is not whole names no step.
     ("1.5", None)],
)  # fmt: skip
def test_r_takes_any_numeric_vector_of_whole_values_for_the_overlapping_steps(
    tmp_path: Path, overlapping: str, written: list[int] | None
) -> None:
    """A known gap (DESIGN.md, Known gaps, "A flow's record is checked step by step, and
    nothing more"): R takes any numeric vector of whole values, or a single number, for the
    steps whose reasons overlap."""
    root = _parameter_project(tmp_path)
    script = root / "analysis" / "steps.R"
    script.write_text(FLOW_STEPS_R % {"emit": EMIT_R.as_posix(), "script": script.as_posix(),
                                      "overlapping": overlapping}, encoding="utf-8")  # fmt: skip
    out = _run_r(script, root)
    if written is None:
        assert out.returncode != 0 and "overlapping is TRUE, FALSE" in out.stderr, out.stderr
        return
    assert out.returncode == 0, out.stderr
    document = json.loads((root / "results" / "steps.json").read_text(encoding="utf-8"))
    assert document["flows"]["prisma"]["overlapping"] == written


REFUSED_R = """
if (!requireNamespace("jsonlite", quietly = TRUE) || !requireNamespace("digest", quietly = TRUE)) {
  cat("MISSING_DEPS\\n"); quit(status = 3)
}
source("%(emit)s")
em <- mg_emitter("%(script)s")
%(call)s
"""


@pytest.mark.parametrize(
    ("call", "says"),
    [
        ('em$dataset("vigibase", "data/extract.csv", extracted = "2024-03-01")',
         'pin the extraction to its data, fingerprint = "%(pin)s"'),
        ('em$dataset("vigibase", "data/extract.csv", extracted = "2024-03-01", '
         'fingerprint = "0123456789abcdef")',
         "is not the data pinned as extracted on 2024-03-01"),
        ('em$dataset("vigibase", "data/extract.csv", extracted = "2024-03-01", '
         'covers = c("2010", NA), fingerprint = "%(pin)s", dates = c("2009-12-31"))',
         "1 of 1 dates lie outside the period the data are declared to cover (2010 to ...)"),
        ('em$dataset("vigibase", "data/extract.csv", extracted = "2024-03-01", '
         'fingerprint = "%(pin)s", version = 5)', "give the version as text"),
        ('em$value("period.end", "2015-01-01", display = "1 January 2016")',
         "is 2016-01-01, and the value is 2015-01-01"),
        # Round 1 of #392: an impossible day stopped R inside as.Date, not with the refusal.
        ('em$dataset("vigibase", "data/extract.csv", extracted = "2024-02-30", '
         'fingerprint = "%(pin)s")', "extracted 2024-02-30 is not a date written as ISO 8601"),
        # Round 2 of #392: a month of nought, refused in both languages.
        ('em$value("period.end", "2024-03-15", display = "0/3/2024")', "is not a date"),
    ],
    ids=["unpinned", "other data", "outside the period", "a number", "another date",
         "no such day", "a month of nought"],
)
def test_r_refuses_what_python_refuses_of_a_dataset(tmp_path: Path, call: str, says: str) -> None:
    root, pins = _dataset_project(tmp_path)
    script = root / "analysis" / "refused.R"
    script.write_text(REFUSED_R % {"emit": EMIT_R.as_posix(), "script": script.as_posix(),
                                   "call": call % pins}, encoding="utf-8")  # fmt: skip
    out = _run_r(script, root)
    assert out.returncode != 0
    assert (says % pins) in " ".join(out.stderr.split()), out.stderr


def test_r_reads_a_blank_date_as_missing_and_a_date_in_figures_as_python_does(
    tmp_path: Path,
) -> None:
    """Round 1 of #392: a date of blanks was refused in R and missing in Python; a display
    in figures, "01/03/2024", is read both ways in both."""
    root, pins = _dataset_project(tmp_path)
    script = root / "analysis" / "blank.R"
    call = "\n".join((
        'em$dataset("vigibase", "data/extract.csv", extracted = "2024-03-01", '
        'fingerprint = "%(pin)s", dates = c("2023-01-05", "  ", NA))',
        'em$value("day.a", "2024-01-03", display = "01/03/2024")',
        'em$value("day.b", "2023-12-31", display = "31.12.2023")',
        'em$value("day.c", "2023-12-31", display = "31-Dec-2023")',
        "em$write()",
    )) % pins  # fmt: skip
    script.write_text(REFUSED_R % {"emit": EMIT_R.as_posix(), "script": script.as_posix(),
                                   "call": call}, encoding="utf-8")  # fmt: skip
    out = _run_r(script, root)
    assert out.returncode == 0, out.stderr
    document = json.loads((root / "results" / "blank.json").read_text(encoding="utf-8"))
    assert document["datasets"]["vigibase"]["observed"]["count"] == 1


MODEL_R = """
if (!requireNamespace("jsonlite", quietly = TRUE) || !requireNamespace("digest", quietly = TRUE)) {
  cat("MISSING_DEPS\\n"); quit(status = 3)
}
source("%(emit)s")
em <- mg_emitter("%(script)s")
data <- read.csv("%(data)s", stringsAsFactors = FALSE)
em$variable("g", "categorical", label = "group", levels = c("a", "b", "c"), reference = "a",
            values = data$g)
fit <- glm(y ~ x + g, data = data, family = binomial())
em$model("adjusted", fit, name = "Adjusted model", description = "The primary analysis.",
         unit = "pid")
em$model("subset", glm(y ~ x, data = data, family = binomial(), subset = pid < 40),
         name = "On a subset", unit = "pid")
em$write()
"""


OFFSET_R = """
if (!requireNamespace("jsonlite", quietly = TRUE) || !requireNamespace("digest", quietly = TRUE)) {
  cat("MISSING_DEPS\\n"); quit(status = 3)
}
source("%(emit)s")
em <- mg_emitter("%(script)s")
d <- data.frame(event = c(0, 1, 0, 1, 0, 0, 1, 0), x = 1:8,
                time = c(2, 3, 1.5, 4, 2.5, 3.5, 1, 2))
em$variable("event", "binary", label = "event", levels = c(0, 1))
em$variable("x", "continuous", label = "x")
em$model("rate", glm(event ~ x + offset(log(time)), family = poisson, data = d), name = "Rate")
em$model("risk", glm(event ~ x, family = poisson, data = d), name = "Risk")
em$model("argument", glm(event ~ x, family = poisson, data = d, offset = log(time)),
         name = "Argument")
d$one <- 1
em$model("constant", glm(event ~ x + offset(log(one)), family = poisson, data = d),
         name = "Constant")
em$write()
"""


def test_r_records_an_offset(tmp_path: Path) -> None:
    """Round 1 of #289: a Poisson model of events over person-time is a rate model."""
    root = _parameter_project(tmp_path)
    script = root / "analysis" / "offset.R"
    script.write_text(OFFSET_R % {"emit": EMIT_R.as_posix(), "script": script.as_posix()},
                      encoding="utf-8")  # fmt: skip
    out = _run_r(script, root)
    assert out.returncode == 0, out.stderr
    models = json.loads((root / "results" / "offset.json").read_text(encoding="utf-8"))["models"]
    assert models["rate"]["offset"] is True
    assert "offset" not in models["risk"]
    # Round 2 of #289: glm's own `offset =`, and a constant offset, which makes no rate.
    assert models["argument"]["offset"] is True
    assert "offset" not in models["constant"]


UNITS_R = """
if (!requireNamespace("jsonlite", quietly = TRUE) || !requireNamespace("digest", quietly = TRUE)) {
  cat("MISSING_DEPS\\n"); quit(status = 3)
}
source("%(emit)s")
em <- mg_emitter("%(script)s")
d <- data.frame(y = as.integer((seq_len(60) * 7) %%%% 5 < 2), x = rep(1:6, 10),
                pid = rep(1:20, each = 3))
d$x[5] <- NA
said <- function(label, expr) {
  cat(label, ": ", tryCatch({ force(expr); "none" }, error = function(e) conditionMessage(e)),
      "\\n", sep = "")
}
s <- d[d$pid > 5, ]
em$model("subsetted", glm(y ~ x, data = s, family = binomial()), name = "Subsetted",
         unit = "pid")
em$model("excluded", glm(y ~ x, data = d, family = binomial(), na.action = na.exclude),
         name = "Excluded", unit = "pid")
em$model("linear", lm(x ~ y, data = s), name = "Linear", unit = "pid")
if (requireNamespace("tibble", quietly = TRUE)) {
  em$model("tibble", glm(y ~ x, data = tibble::as_tibble(s), family = binomial()),
           name = "Tibble", unit = "pid")
}
m <- d
m$pid[10] <- NA
said("MISSING", em$model("missing", glm(y ~ x, data = m, family = binomial()),
                         name = "Missing", unit = "pid"))
changed <- s
fit <- lm(x ~ y, data = changed)
changed <- changed[changed$pid > 10, ]
said("CHANGED", em$model("changed", fit, name = "Changed", unit = "pid"))
em$write()
"""


def test_r_counts_the_units_of_the_rows_its_fit_used(tmp_path: Path) -> None:
    """Round 2 of #268: R's refusal of a missing unit, and a subsetted, `na.exclude` or tibble
    frame, had no test of their own; and an lm's data changed after the fit was matched by
    the start of a row name, giving another row's unit or a missing one."""
    root = _parameter_project(tmp_path)
    script = root / "analysis" / "units.R"
    script.write_text(UNITS_R % {"emit": EMIT_R.as_posix(), "script": script.as_posix()},
                      encoding="utf-8")  # fmt: skip
    out = _run_r(script, root)
    assert out.returncode == 0, out.stderr
    said = dict(line.split(": ", 1) for line in out.stdout.splitlines() if ": " in line)
    assert said["MISSING"] == ("model: unit pid is missing in 1 of the rows the model used, so "
                               "how many units they hold cannot be counted")  # fmt: skip
    assert said["CHANGED"].startswith("model: 15 of the rows the model used are not in the data")
    models = json.loads((root / "results" / "units.json").read_text(encoding="utf-8"))["models"]
    units = {key: card["unit"]["units"] for key, card in models.items()}
    expected = {"subsetted": 15, "excluded": 20, "linear": 15}
    if "tibble" in models:
        expected["tibble"] = 15
    assert units == expected


def test_r_and_python_read_the_same_model_from_the_same_data(tmp_path: Path) -> None:
    """One card in two languages: how each variable entered, the counts, the events by level
    and the kind of model agree; only the formula's spelling is each language's own."""
    pd = pytest.importorskip("pandas")
    sm = pytest.importorskip("statsmodels.api")
    smf = pytest.importorskip("statsmodels.formula.api")
    import random

    from manuscript_guard.contracts.models import engine_of
    from manuscript_guard.emit import Emitter

    root = _parameter_project(tmp_path)
    draw = random.Random(2)
    rows = [
        {"y": int(draw.random() < 0.3), "x": i % 10, "g": "abc"[i % 3], "pid": i // 3}
        for i in range(300)
    ]
    data = pd.DataFrame(rows)
    data["x"] = data["x"].astype(float)
    data.loc[7, "x"] = float("nan")
    csv = root / "data.csv"
    data.to_csv(csv, index=False, na_rep="NA")

    script = root / "analysis" / "model.R"
    script.write_text(
        MODEL_R % {"emit": EMIT_R.as_posix(), "script": script.as_posix(), "data": csv.as_posix()},
        encoding="utf-8",
    )
    out = _run_r(script, root)
    assert out.returncode == 0, out.stderr
    path = root / "results" / "model.json"
    document = json.loads(path.read_text(encoding="utf-8"))
    validate(document, "results", path)
    from_r = document["models"]["adjusted"]

    em = Emitter(root / "analysis" / "model.R", root=root)
    fit = smf.glm("y ~ x + C(g, Treatment('a'))", data, family=sm.families.Binomial()).fit()
    em.model("adjusted", fit, name="Adjusted model", description="The primary analysis.",
             unit="pid")  # fmt: skip
    on_subset = smf.glm("y ~ x", data, subset=data["pid"] < 40, family=sm.families.Binomial())
    em.model("subset", on_subset.fit(), name="On a subset", unit="pid")
    from_python = em.document()["models"]["adjusted"]
    # Round 1 of #268: the units of the rows a subset leaves, counted alike.
    assert em.document()["models"]["subset"]["unit"] == document["models"]["subset"]["unit"]
    assert document["models"]["subset"]["unit"] == {"column": "pid", "units": 40}
    # Item 36: the rows each fit used, by their labels: R numbers rows from 1 and pandas from
    # 0, and the eighth row, with no x, is in neither.
    from manuscript_guard.emit_models import rows_digest

    assert from_r["rows_sha256"] == rows_digest(str(i) for i in range(1, 301) if i != 8)
    assert "offset" not in from_r
    assert from_python["rows_sha256"] == rows_digest(str(i) for i in range(300) if i != 7)

    def facts(card: dict) -> dict:
        entered = sorted(
            (r["variables"][0], r["as"], tuple(r.get("levels", ())), r.get("reference"))
            for t in card["terms"] for r in t["entered"]
        )  # fmt: skip
        keep = ("parameters", "n_input", "n_used", "n_dropped", "converged", "events",
                "events_by_level", "name", "description", "unit")  # fmt: skip
        return {
            "kind": engine_of(card["engine"]).kind,
            "outcome": card["outcome"]["variables"],
            "entered": entered,
            **{key: card.get(key) for key in keep},
        }

    assert facts(from_r) == facts(from_python)
    assert from_python["unit"] == {"column": "pid", "units": 100}
    assert (from_r["covariance"], from_python["covariance"]) == ("model-based", "nonrobust")
    assert document["variables"]["g"]["observed"] == {
        "distinct": 3, "missing": 0, "levels": ["a", "b", "c"],
    }  # fmt: skip


NEEDS_R = """
if (!requireNamespace("jsonlite", quietly = TRUE) || !requireNamespace("digest", quietly = TRUE)) {
  cat("MISSING_DEPS\\n"); quit(status = 3)
}
source("%(emit)s")
em <- mg_emitter("%(script)s")
record <- function(key, fit) em$model(key, fit, name = key)
em$value("fits", 1L)
"""

FITS_R = NEEDS_R + """
set.seed(1)
n <- 300
d <- data.frame(
  y = rbinom(n, 1, 0.4), drug = sample(c("X", "Y"), n, TRUE), age = rnorm(n, 50, 10),
  stage = sample(c("I", "II", "III", "IV"), n, TRUE), score = rnorm(n, 5, 2),
  stringsAsFactors = FALSE
)
d$exposed <- d$drug == "X"
em$variable("y", "binary", label = "the outcome", levels = c(0, 1), values = d$y)
em$variable("exposed", "binary", label = "exposure", levels = c(FALSE, TRUE),
            values = d$exposed)
em$variable("age", "continuous", label = "age")
em$variable("stage", "categorical", label = "stage", levels = c("I", "II", "III", "IV"),
            reference = "I", values = d$stage)
em$variable("score", "continuous", label = "score")
knots <- c(40, 60)
age_breaks <- c(0, 40, 60, 120)
cutoff <- 5
late <- c("III", "IV")
record("logical", glm(y ~ exposed, binomial, data = d))
record("spline", glm(y ~ splines::ns(age, knots = knots), binomial, data = d))
record("bands", glm(y ~ cut(age, breaks = age_breaks), binomial, data = d))
record("linear", lm(score ~ splines::ns(age, knots = knots), data = d))
record("dichotomised", glm(I(score > cutoff) ~ I(stage == "IV") + age, binomial, data = d))
record("negated", glm(y ~ I(!(stage %%in%% late)), binomial, data = d))
record("bare", glm(y ~ age >= 65, binomial, data = d))
record("factored", glm(y ~ factor(stage), binomial, data = d))
record("as_logical", glm(y ~ factor(stage == "IV"), binomial, data = d))
record("trend", glm(y ~ as.numeric(factor(stage)), binomial, data = d))
record("no_y", glm(y ~ factor(stage), binomial, data = d, y = FALSE))
yy <- d$y
aa <- d$age
record("vectors", glm(yy ~ splines::ns(aa, knots = knots), binomial))
em$write()
"""


def _judged_from_r(root: Path, text: str, **paths: str) -> tuple[dict, dict[str, set[str]]]:
    """The fragment an R script wrote, and what G15 says of each model in it."""
    from manuscript_guard.contracts import load_namespace, load_project
    from manuscript_guard.gates import check_models

    (root / "manuscript").mkdir()
    (root / "manuscript" / "main.md").write_text("# Methods\n\nText.\n", encoding="utf-8")
    script = root / "analysis" / "fits.R"
    script.write_text(
        text % {"emit": EMIT_R.as_posix(), "script": script.as_posix(), **paths}, encoding="utf-8"
    )
    out = _run_r(script, root)
    assert out.returncode == 0, f"{out.stdout}\n{out.stderr}"
    path = root / "results" / "fits.json"
    document = json.loads(path.read_text(encoding="utf-8"))
    assert validate(document, "results", path).ok
    project, _ = load_project(root)
    _namespace, results, _literature, loaded = load_namespace(project)
    assert loaded.ok, loaded.render(root)
    said: dict[str, set[str]] = {key: set() for key in document["models"]}
    for finding in check_models(project, results).findings:
        key = finding.message.split("'")[1] if finding.message.startswith("model '") else ""
        said.setdefault(key, set()).add(finding.code)
    return document, said


@pytest.fixture(scope="module")
def r_fits(tmp_path_factory: pytest.TempPathFactory) -> tuple[dict, dict[str, set[str]]]:
    return _judged_from_r(_parameter_project(tmp_path_factory.mktemp("fits")), FITS_R)


def _entered_in(document: dict, key: str) -> list[dict]:
    return [record for term in document["models"][key]["terms"] for record in term["entered"]]


def test_a_logical_predictor_in_r_is_a_binary_variable_entered_as_a_number(r_fits) -> None:
    """R gives a logical no `xlevels`, so the term is a number, and writes its two values
    FALSE and TRUE. Declared binary, that is what it is, and nothing is reported."""
    document, said = r_fits
    assert _entered_in(document, "logical") == [
        {"expression": "exposed", "variables": ["exposed"], "as": "numerical"}
    ]
    exposed = document["variables"]["exposed"]
    assert exposed["levels"] == ["FALSE", "TRUE"]
    assert exposed["observed"] == {"distinct": 2, "missing": 0, "levels": ["FALSE", "TRUE"]}
    assert said["logical"] == set() and "" not in said, said


@pytest.mark.parametrize(
    ("key", "variables", "codes"),
    [
        ("spline", ["age"], set()),
        # Bands of a continuous variable are a warning, as they were; `age_breaks` is not read.
        ("bands", ["age"], {"model-number-as-categories"}),
        # An lm keeps no copy of its data: the call's `data` is read again.
        ("linear", ["age"], set()),
        ("negated", ["stage"], set()),
        # With no `data` there are no columns to tell `knots` from: every name, as before.
        ("vectors", ["aa", "knots"], {"model-variable-undeclared"}),
    ],
)
def test_r_keeps_the_names_that_are_columns_of_the_data(
    r_fits, key: str, variables: list[str], codes: set[str]
) -> None:
    document, said = r_fits
    assert [record["variables"] for record in _entered_in(document, key)] == [variables]
    assert said[key] == codes


def test_r_knows_a_comparison_and_g15_does_not_hold_it_to_its_variable(r_fits) -> None:
    """`I(stage == "IV")` is a logical, entered as a number, of a variable declared
    categorical; `I(score > cutoff)` a binary outcome of a continuous one."""
    document, said = r_fits
    card = document["models"]["dichotomised"]
    assert card["outcome"] == {
        "expression": "I(score > cutoff)", "variables": ["score"], "comparison": True,
    }  # fmt: skip
    assert _entered_in(document, "dichotomised") == [
        {"expression": 'I(stage == "IV")', "variables": ["stage"], "as": "numerical",
         "comparison": True},
        {"expression": "age", "variables": ["age"], "as": "numerical"},
    ]  # fmt: skip
    assert card["events"] > 0 and said["dichotomised"] == set()
    for key in ("negated", "bare"):
        assert [r.get("comparison") for r in _entered_in(document, key)] == [True], key
        assert said[key] == set()


@pytest.mark.parametrize(
    ("key", "codes"),
    [
        ("factored", set()),
        ("trend", {"model-categories-as-number"}),
        # A comparison inside another call is not known for one, and is held to `stage`.
        ("as_logical", {"model-level-undeclared", "model-reference"}),
    ],
)
def test_r_marks_nothing_else_a_comparison(r_fits, key: str, codes: set[str]) -> None:
    document, said = r_fits
    assert not any("comparison" in record for record in _entered_in(document, key))
    assert "comparison" not in document["models"][key]["outcome"]
    assert said[key] == codes


def test_r_counts_the_events_of_a_fit_that_kept_its_outcome_and_of_no_other(r_fits) -> None:
    """`glm(..., y = FALSE)` keeps no outcome: no events are recorded for it, where 0 was."""
    models = r_fits[0]["models"]
    kept = models["factored"]
    assert kept["events"] == sum(kept["events_by_level"]["stage"].values()) > 0
    assert not {"events", "events_by_level"} & set(models["no_y"])


#: Fits whose readings DESIGN.md's Known gaps describe, on data made without chance so that
#: Python can count them too: `score` is the row's number modulo 11.
READINGS_R = NEEDS_R + """
i <- seq_len(120)
d <- data.frame(y = as.integer(i %%%% 3 == 0), score = i %%%% 11, age = 30 + i %%%% 50,
                g = c("a", "b")[1 + i %%%% 2], w = 1 + 2 * (i %%%% 4 == 0),
                stringsAsFactors = FALSE)
d$exposed <- d$g == "b"
t <- data.frame(p = c(0, 1, 1, 0, 1, 0), x = c(0, 1, 0, 1, 0, 1), n = c(5, 7, 3, 9, 2, 4))
em$variable("y", "binary", label = "the outcome", levels = c(0, 1))
em$variable("score", "continuous", label = "score")
em$variable("age", "continuous", label = "age")
em$variable("g", "categorical", label = "group", levels = c("a", "b"), reference = "a")
em$variable("exposed", "binary", label = "exposure", levels = c(FALSE, TRUE))
em$variable("p", "continuous", label = "a proportion")
em$variable("x", "binary", label = "exposure", levels = c(0, 1))
knots <- c(40, 60)
record("logical", glm(y ~ exposed, binomial, data = d))
record("factored", glm(y ~ factor(g), binomial, data = d))
record("summed", glm(y ~ g, binomial, data = d, contrasts = list(g = "contr.sum")))
record("outcome", glm(I(score > 5) ~ age, binomial, data = d))
record("weighted", glm(y ~ age, binomial, weights = w, data = d))
record("ones", glm(p ~ x, binomial, weights = n, data = t))
record("ifelse", glm(y ~ ifelse(age > 65, 1, 0), binomial, data = d))
record("joined", glm(y ~ (age > 65) & (g == "b"), binomial, data = d))
record("environment", glm(y ~ splines::ns(age, knots = knots), binomial, data = list2env(d)))
d2 <- d
changed <- lm(score ~ age + w, data = d2)
d2$w <- NULL
record("changed", changed)
f <- score ~ age + w
d3 <- d[, c("score", "age")]
inside <- function() {
  d3 <- d
  lm(f, data = d3)
}
record("elsewhere", inside())
here <- function() {
  d3 <- d
  lm(score ~ age + w, data = d3)
}
record("here", here())
em$write()
"""


@pytest.fixture(scope="module")
def r_readings(tmp_path_factory: pytest.TempPathFactory) -> tuple[dict, dict[str, set[str]]]:
    return _judged_from_r(_parameter_project(tmp_path_factory.mktemp("readings")), READINGS_R)


def test_r_counts_events_by_level_for_no_logical_and_the_level_glm_models(r_readings) -> None:
    """A known gap (DESIGN.md, Known gaps, "Events by level are counted for a term of one
    categorical variable." and "Grouped data are read in the forms that say what the trials
    are."): R counts no events by level for a logical term, which has no `xlevels`, and does
    for a factor, of any coding; for `I(score > 5)` it counts the rows where it is true, the
    level `glm` models, where Python counts the others; a 0/1 outcome with weights, and a table of
    proportions all 0 or 1 with the trials as weights, are counted by their rows, with no
    trials."""
    models = r_readings[0]["models"]
    assert "events_by_level" not in models["logical"]
    assert models["factored"]["events_by_level"] == {"g": {"a": 20, "b": 20}}
    # A coding other than treatment records no reference, and R counts its levels all the
    # same, where Python counts none.
    assert "reference" not in _entered_in(r_readings[0], "summed")[0]
    assert models["summed"]["events_by_level"] == {"g": {"a": 20, "b": 20}}
    above = sum(1 for i in range(1, 121) if i % 11 > 5)
    assert models["outcome"]["events"] == above != 120 - above
    weighted = models["weighted"]
    assert weighted["events"] == 40 and "trials" not in weighted
    assert sum(1 + 2 * (i % 4 == 0) for i in range(1, 121) if i % 3 == 0) != 40
    assert models["ones"]["events"] == 3 and "trials" not in models["ones"]


def test_r_holds_a_comparison_inside_a_call_to_its_variables_and_reads_data_as_it_now_is(
    r_readings,
) -> None:
    """A known gap (DESIGN.md, Known gaps, "A model's terms are those of its formula."):
    `ifelse(age > 65, 1, 0)` and two comparisons joined by `&` are held to the variables
    they read; with `data` an environment every name of the formula is recorded, `knots`
    too; an `lm` whose data lost a column after the fit records it as no variable; and an
    `lm` fitted in a function on a formula made at the top level is read against the top
    level's data of that name, so `w`, declared nowhere, goes unreported, where a formula
    made in the function is reported."""
    document, said = r_readings

    def read(key: str) -> list[tuple[str, list[str], bool]]:
        return [(one["expression"], one["variables"], one.get("comparison", False))
                for one in _entered_in(document, key)]  # fmt: skip

    assert read("ifelse") == [("ifelse(age > 65, 1, 0)", ["age"], False)]
    assert read("joined") == [('(age > 65) & (g == "b")', ["age", "g"], False)]
    assert read("environment") == [("splines::ns(age, knots = knots)", ["age", "knots"], False)]
    assert "model-variable-undeclared" in said["environment"]
    assert read("changed") == [("age", ["age"], False), ("w", [], False)]
    assert read("elsewhere") == [("age", ["age"], False), ("w", [], False)]
    assert "model-variable-undeclared" not in said["elsewhere"]
    assert read("here") == [("age", ["age"], False), ("w", ["w"], False)]
    assert "model-variable-undeclared" in said["here"]


GROUPED_R = NEEDS_R + """
t <- read.csv("%(data)s", stringsAsFactors = FALSE)
t$n <- t$s + t$f
t$p <- t$s / t$n
t$q <- t$p * 0.999
for (name in c("s", "f", "n")) em$variable(name, "count", label = name)
em$variable("p", "continuous", label = "proportion of cases")
em$variable("q", "continuous", label = "another proportion")
em$variable("x", "binary", label = "exposure", levels = c(0, 1), values = t$x)
em$variable("g", "categorical", label = "group", levels = c("a", "b", "c"), reference = "a",
            values = t$g)
record("grouped", glm(cbind(s, f) ~ x + g, binomial, data = t))
record("of_n", glm(cbind(s, n - s) ~ x + g, binomial, data = t))
record("proportion", glm(p ~ x + g, binomial, weights = n, data = t))
record("unread", suppressWarnings(glm(q ~ x + g, binomial, weights = n, data = t)))
em$write()
"""


def test_r_and_python_read_the_same_grouped_table(tmp_path: Path) -> None:
    """`cbind(events, failures)`, and a proportion with the trials as weights, are fitted to
    the proportion of each row: its sum was recorded as the events, 1 for a table of 85. Both
    languages now record the events and the trials the table holds, and by level."""
    pd = pytest.importorskip("pandas")
    sm = pytest.importorskip("statsmodels.api")
    smf = pytest.importorskip("statsmodels.formula.api")
    import warnings

    from manuscript_guard.emit_models import read_statsmodels

    table = pd.DataFrame({
        "s": [10, 20, 30, 25, 0, 0], "f": [90, 80, 70, 75, 100, 100],
        "x": [0, 1, 0, 1, 0, 1], "g": ["a", "a", "b", "b", "c", "c"],
    })  # fmt: skip
    root = _parameter_project(tmp_path)
    csv = root / "table.csv"
    table.to_csv(csv, index=False)
    document, said = _judged_from_r(root, GROUPED_R, data=csv.as_posix())
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")  # no events at level c, which is the point
        fit = smf.glm("s + f ~ x + C(g)", table, family=sm.families.Binomial()).fit()
    from_python = read_statsmodels(fit)

    def facts(card: dict) -> tuple:
        return card["events"], card["trials"], card["n_used"], card["events_by_level"]

    counted = (85, 600, 6, {"g": {"a": 30, "b": 55, "c": 0}})
    models = document["models"]
    assert facts(from_python) == counted
    for key in ("grouped", "of_n", "proportion"):
        assert facts(models[key]) == counted, key
        assert said[key] - {"model-not-converged"} == {"model-empty-level"}, key
    assert sorted(models["grouped"]["outcome"]["variables"]) == from_python["outcome"]["variables"]
    assert models["of_n"]["outcome"] == {"expression": "cbind(s, n - s)", "variables": ["s", "n"]}
    assert models["proportion"]["outcome"]["variables"] == ["p"]
    # A proportion whose events are not whole numbers is no table of counts: nothing is read.
    assert not {"events", "trials", "events_by_level"} & set(models["unread"])


STEPS_R = """
if (!requireNamespace("jsonlite", quietly = TRUE) || !requireNamespace("digest", quietly = TRUE)) {
  cat("MISSING_DEPS\\n"); quit(status = 3)
}
source("%(emit)s")
half <- function(x) x / 2
em <- mg_emitter("%(script)s")
a <- 10
b <- 20
em$step("ror", {
  # the ratio
  ror <- a / b
})
em$step("ci", {
  se <- half(sqrt(1 / a + 1 / b))
})
em$value("ror", ror, digits = 2)
em$value("se", se, digits = 3)
em$write()
"""

STEPS_PY = """
import math
from manuscript_guard.emit import Emitter


def half(x):
    return x / 2


em = Emitter(__file__)
a, b = 10, 20
with em.step("ror"):
    # the ratio
    ror = a / b
with em.step("ci"):
    se = half(math.sqrt(1 / a + 1 / b))
em.value("ror", ror, digits=2)
em.value("se", se, digits=3)
em.write()
"""


def _steps_from_r(root: Path, text: str) -> dict:
    script = root / "analysis" / "steps.R"
    script.write_text(
        text % {"emit": EMIT_R.as_posix(), "script": script.as_posix()}, encoding="utf-8"
    )
    out = _run_r(script, root)
    assert out.returncode == 0, f"{out.stdout}\n{out.stderr}"
    path = root / "results" / "steps.json"
    document = json.loads(path.read_text(encoding="utf-8"))
    assert validate(document, "results", path).ok
    return document["steps"]


def test_r_and_python_mark_steps_alike(tmp_path: Path) -> None:
    """The same steps in either language: the lines of the code inside the step, a digest,
    and the analysis's own functions it calls. The digests are each language's own."""
    import runpy

    root = _parameter_project(tmp_path)
    from_r = _steps_from_r(root, STEPS_R)
    (root / "analysis" / "steps.py").write_text(STEPS_PY, encoding="utf-8")
    runpy.run_path(str(root / "analysis" / "steps.py"))
    from_python = json.loads((root / "results" / "steps.json").read_text(encoding="utf-8"))
    from_python = from_python["steps"]
    shape = {name: {k: v for k, v in s.items() if k != "digest"} for name, s in from_r.items()}
    assert shape == {"ror": {"lines": [12, 12]}, "ci": {"lines": [15, 15], "follows": ["half"]}}
    assert {name: {k: v for k, v in step.items() if k not in ("digest", "lines")}
            for name, step in from_python.items()} == {"ror": {}, "ci": {"follows": ["half"]}}


def test_r_reads_a_step_as_code(tmp_path: Path) -> None:
    root = _parameter_project(tmp_path)
    before = _steps_from_r(root, STEPS_R)
    commented = _steps_from_r(root, STEPS_R.replace("# the ratio", "# the ratio of a to b"))
    assert commented["ror"]["digest"] == before["ror"]["digest"]
    changed = _steps_from_r(root, STEPS_R.replace("ror <- a / b", "ror <- b / a"))
    assert changed["ror"]["digest"] != before["ror"]["digest"]
    assert changed["ci"]["digest"] == before["ci"]["digest"]
    helper = _steps_from_r(root, STEPS_R.replace("x / 2", "x / 3"))
    assert helper["ci"]["digest"] != before["ci"]["digest"], "a function it calls is its code"


STEP_READS_R = """
if (!requireNamespace("jsonlite", quietly = TRUE) || !requireNamespace("digest", quietly = TRUE)) {
  cat("MISSING_DEPS\\n"); quit(status = 3)
}
source("%(emit)s")
half <- function(x) x / 2
fifth <- function(x) x / 5
h <- list(half = function(x) x / 6)
K <- 2
root <- sqrt(4)
values <- c(1, 2)
em <- mg_emitter("%(script)s")
em$step("ci", {
  se <- root / K + sum(sapply(values, half)) + h$half(1) + do.call("fifth", list(1))
})
run <- function() {
  inner <- function(x) x / 7
  em$step("inner", {
    v <- inner(1)
  })
  v
}
v <- run()
em$value("se", se, digits = 3)
em$value("v", v, digits = 2)
em$write()
"""


#: The step of `STEP_READS_R` with nothing in it but the item's own example, `h$half(1)`.
LIST_ONLY = (
    '  se <- root / K + sum(sapply(values, half)) + h$half(1) + do.call("fifth", list(1))',
    "  se <- h$half(1)",
)


@pytest.mark.parametrize(
    ("step", "was", "now", "changed"),
    [
        (None, "K <- 2", "K <- 3", set()),
        (None, "root <- sqrt(4)", "root <- sqrt(9)", set()),
        (None, "function(x) x / 6", "function(x) x / 8", set()),
        (LIST_ONLY, "function(x) x / 6", "function(x) x / 8", set()),
        (LIST_ONLY, "half <- function(x) x / 2", "half <- function(x) x / 3", {"ci"}),
        (None, "fifth <- function(x) x / 5", "fifth <- function(x) x / 8", set()),
        (None, "half <- function(x) x / 2", "half <- function(x) x / 3", {"ci"}),
        (None, "inner <- function(x) x / 7", "inner <- function(x) x / 9", {"inner"}),
    ],
    ids=["a constant", "a variable computed before the block", "a function kept in a list",
         "a function kept in a list, alone in the step",
         "the top-level function of the list's name, alone in the step",
         "a function named by a string", "a function handed on by its name",
         "a function defined inside the function the step runs in"],
)  # fmt: skip
def test_r_follows_a_step_s_functions_by_name_only(
    tmp_path: Path, step: tuple[str, str] | None, was: str, now: str, changed: set[str]
) -> None:
    """A known gap (DESIGN.md, Known gaps, "A step follows only the analysis's own
    functions, in its own script"): in R a constant, a variable computed before the block, a
    function kept in a list (`h$half(1)`) and one named by a string (`do.call("fifth",
    ...)`) can change with the step's digest as it was. A function handed on by its name,
    `sapply(values, half)`, and one defined inside the function the step runs in are
    followed. A name stands in the step wherever it is written, so `h$half(1)` alone
    follows the top-level `half`, and the list's own function is still not followed."""
    script = STEP_READS_R if step is None else STEP_READS_R.replace(*step)
    assert was in script and (step is None or step[1] in script)
    root = _parameter_project(tmp_path)
    before = _steps_from_r(root, script)
    if step is not None:
        assert before["ci"]["follows"] == ["half"]
    after = _steps_from_r(root, script.replace(was, now, 1))
    assert {name for name in before if after[name]["digest"] != before[name]["digest"]} == changed


@pytest.mark.parametrize(
    ("call", "refusal"),
    [
        ('em$step("CI", { x <- 1 })', "lowercase letters"),
        ('em$step("a", { x <- 1 })\nem$step("a", { x <- 2 })', "two different blocks"),
    ],
)
def test_r_refuses_the_steps_python_refuses(tmp_path: Path, call: str, refusal: str) -> None:
    root = _parameter_project(tmp_path)
    script = root / "analysis" / "refused.R"
    # A step's digest needs the digest package, which an R without it cannot compute.
    needs = PARAMETERS_R.split("source(")[0]
    script.write_text(
        f'{needs}source("{EMIT_R.as_posix()}")\nem <- mg_emitter("{script.as_posix()}")\n{call}\n',
        encoding="utf-8",
    )
    out = _run_r(script, root)
    assert out.returncode != 0 and refusal in out.stderr, out.stderr


# A value that is no number to print (item 10). Found writing a real paper (2026-11-26): with
# `digits`, a NaN stopped R with its own "missing value where TRUE/FALSE needed", in the
# session's language and naming no key; a logical NA in a table printed "FALSE". The words
# are the Python emitter's (`contracts/values.py`, `missing_refusal`).
NO_NUMBER_R = """
if (!requireNamespace("jsonlite", quietly = TRUE) || !requireNamespace("digest", quietly = TRUE)) {
  cat("MISSING_DEPS\\n"); quit(status = 3)
}
source("%(emit)s")
em <- mg_emitter("%(script)s")
%(call)s
"""


@pytest.mark.parametrize(
    ("call", "says"),
    [
        ('em$value("ror.point", NaN, digits = 2)', "ror.point: the value is NaN"),
        ('em$value("ror.point", NA_real_, digits = 2)', "ror.point: the value is NA"),
        ('em$value("ror.point", NA_real_, display = "not estimable")',
         "ror.point: the value is NA"),
        ('em$value("ror.point", Inf, digits = 2)', "ror.point: the value is infinite"),
        ('em$value("ror.point", -Inf, digits = 2)', "ror.point: the value is infinite"),
        ('em$value("cohort.n", NA_integer_)', "cohort.n: the value is NA"),
        ('em$value("cohort.flag", NA)', "cohort.flag: the value is NA"),
        ('em$value("cohort.site", NA_character_)', "cohort.site: the value is NA"),
        ('em$parameter("alpha", NaN)', "param.alpha: the value is NaN"),
        ('em$interval("ror", NaN, 1, 2, digits = 2)', "ror.point: the value is NaN"),
        ('em$interval("ror", 1.5, NaN, 2, digits = 2)', "ror.ci_low: the value is NaN"),
        ('em$interval("ror", 1.5, 1, Inf, digits = 2)', "ror.ci_high: the value is infinite"),
        ('em$table("t", list("a"), list(list(NaN)), digits = 1)',
         "table 't' row 0 column 0: the value is NaN"),
        ('em$table("t", list("a"), list(list(NA)))', "table 't' row 0 column 0: the value is NA"),
        ('em$table("t", list("a"), list(list(em$cell("{} (n)", list(NaN, 1)))))',
         "table 't' row 0 column 0: the value is NaN"),
    ],
)
def test_r_refuses_a_value_that_is_no_number_naming_its_key(
    tmp_path: Path, call: str, says: str
) -> None:
    root = _parameter_project(tmp_path)
    script = root / "analysis" / "refused.R"
    script.write_text(
        NO_NUMBER_R % {"emit": EMIT_R.as_posix(), "script": script.as_posix(), "call": call},
        encoding="utf-8",
    )
    out = _run_r(script, root)
    assert out.returncode != 0, out.stdout
    assert says in out.stderr and "there is no number to print" in out.stderr, out.stderr


def test_r_still_prints_what_the_author_says_where_a_logical_na_has_a_display(
    tmp_path: Path,
) -> None:
    """A logical NA with a display was taken before, as Python takes None with one."""
    root = _parameter_project(tmp_path)
    script = root / "analysis" / "kept.R"
    script.write_text(
        NO_NUMBER_R % {"emit": EMIT_R.as_posix(), "script": script.as_posix(),
                       "call": 'em$value("ror.adjusted", NA, display = "not estimable")\n'
                               "em$write()"},
        encoding="utf-8",
    )  # fmt: skip
    out = _run_r(script, root)
    assert out.returncode == 0, out.stderr
    values = json.loads((root / "results" / "kept.json").read_text(encoding="utf-8"))["values"]
    assert values["ror.adjusted"]["display"] == "not estimable"


# Round 1 of #812, as in tests/test_emit.py.


def _r_with(tmp_path: Path, call: str) -> tuple[subprocess.CompletedProcess, Path]:
    root = _parameter_project(tmp_path)
    script = root / "analysis" / "round.R"
    script.write_text(
        NO_NUMBER_R % {"emit": EMIT_R.as_posix(), "script": script.as_posix(), "call": call},
        encoding="utf-8",
    )
    return _run_r(script, root), root


def test_r_takes_an_infinity_with_a_display_its_check_accepts(tmp_path: Path) -> None:
    out, root = _r_with(tmp_path, 'em$value("or.ci_high", Inf, display = ">100")\nem$write()')
    assert out.returncode == 0, out.stderr
    values = json.loads((root / "results" / "round.json").read_text(encoding="utf-8"))["values"]
    assert values["or.ci_high"]["display"] == ">100"


def test_r_tells_an_infinity_with_no_display_to_say_what_is_printed(tmp_path: Path) -> None:
    out, _root = _r_with(tmp_path, 'em$value("or.ci_high", Inf, digits = 2)')
    assert out.returncode != 0
    assert "or.ci_high: the value is infinite" in out.stderr and ">100" in out.stderr, out.stderr


@pytest.mark.parametrize("display", ["NaN", "nan", "Inf", "-Inf", "inf", "NULL", "None", "NONE"])
@pytest.mark.parametrize("missing", ["NA", "NA_character_"])
def test_r_refuses_a_display_that_spells_a_missing_value_naming_the_key(
    tmp_path: Path, missing: str, display: str
) -> None:
    out, _root = _r_with(tmp_path, f'em$value("ror.adjusted", {missing}, display = "{display}")')
    assert out.returncode != 0
    said = f"ror.adjusted: the value is NA, and its display '{display}' spells a missing value"
    assert said in out.stderr, out.stderr


@pytest.mark.parametrize(
    "call",
    [
        'em$interval("ror", 1.5, NaN, 2, digits = 2)',
        'em$interval("ror", 1.5, 1, Inf, digits = 2)',
        'em$interval("ror", 1.5, 1.6, 2, digits = 2)',
        'em$interval("ror", 1.5, 0.001, 2, digits = 2)',
        'em$control("control.headache", 1.5, NaN, 2, digits = 2)',
    ],
)
def test_r_leaves_no_key_behind_a_refused_interval_or_control(tmp_path: Path, call: str) -> None:
    out, root = _r_with(
        tmp_path,
        f'refused <- tryCatch({{{call}; FALSE}}, error = function(e) TRUE)\n'
        'if (!refused) stop("not refused")\n'
        'em$interval("ror", 1.5, 1, 2, digits = 2)\nem$write()',
    )
    assert out.returncode == 0, out.stderr
    values = json.loads((root / "results" / "round.json").read_text(encoding="utf-8"))["values"]
    assert set(values) == {"ror.point", "ror.ci_low", "ror.ci_high"}


# Round 2 of #812, as in tests/test_emit.py.


@pytest.mark.parametrize("display", ["NA", "na", "not applicable", "nan\\u00a0", " None"])
def test_r_takes_a_display_that_is_not_exactly_a_spelling_as_the_author_s(
    tmp_path: Path, display: str
) -> None:
    out, root = _r_with(
        tmp_path, f'em$value("ror.adjusted", NA, display = "{display}")\nem$write()'
    )
    assert out.returncode == 0, out.stderr
    values = json.loads((root / "results" / "round.json").read_text(encoding="utf-8"))["values"]
    assert values["ror.adjusted"]["display"] == display.replace("\\u00a0", "\u00a0")


@pytest.mark.parametrize(
    ("value", "display", "taken"),
    [
        ("Inf", ">100", True), ("Inf", "\\u2265100", True), ("Inf", ">=100", True),
        ("Inf", "7.02", False), ("Inf", "<100", False), ("Inf", "\\u2264100", False),
        ("-Inf", "<-100", True), ("-Inf", "\\u2264-100", True), ("-Inf", "<=-100", True),
        ("-Inf", "100", False), ("-Inf", "-100", False), ("-Inf", ">-100", False),
        ("Inf", "100+", True), ("-Inf", "100+", False),
    ],
)  # fmt: skip
def test_r_takes_only_a_comparator_on_an_infinity_s_own_side(
    tmp_path: Path, value: str, display: str, taken: bool
) -> None:
    out, _root = _r_with(tmp_path, f'em$value("or.ci_high", {value}, display = "{display}")')
    if taken:
        assert out.returncode == 0, out.stderr
    else:
        assert out.returncode != 0 and "or.ci_high: " in out.stderr, out.stderr


def test_r_tells_an_infinite_bound_of_an_interval_to_go_through_value(tmp_path: Path) -> None:
    out, _root = _r_with(tmp_path, 'em$interval("ror", 1.5, 1, Inf, digits = 2)')
    assert out.returncode != 0
    assert "ror.ci_high: the value is infinite" in out.stderr
    assert ('em$value("ror.ci_high", ..., display = ">100", bounds = "ror.point", '
            'bound = "high")') in out.stderr, out.stderr
    assert "A control cannot have an open end" in out.stderr


@pytest.mark.parametrize(
    ("call", "says"),
    [
        ('em$interval("ror", Inf, 1, 2, digits = 2)', "ror.point"),
        ('em$interval("ror", 1.5, -Inf, 2, digits = 2)', "ror.ci_low"),
        ('em$control("control.x", 1.5, 1, Inf, digits = 2)', "control.x.ci_high"),
    ],
)
def test_r_tells_an_infinite_point_or_end_how_to_emit_an_open_end(
    tmp_path: Path, call: str, says: str
) -> None:
    out, _root = _r_with(tmp_path, call)
    assert out.returncode != 0
    assert f"{says}: the value is infinite" in out.stderr, out.stderr
    assert "interval() and control() take no display" in out.stderr
    assert "A control cannot have an open end" in out.stderr


def test_r_writes_an_infinity_as_python_writes_it(tmp_path: Path) -> None:
    """jsonlite wrote the string "Inf", and Python writes Infinity, which json reads back as
    the number (round 2 of #812)."""
    out, root = _r_with(tmp_path, 'em$value("or.ci_high", Inf, display = ">100")\n'
                                  'em$value("or.ci_low", -Inf, display = "<-100")\nem$write()')
    assert out.returncode == 0, out.stderr
    text = (root / "results" / "round.json").read_text(encoding="utf-8")
    assert '"value": Infinity' in text and '"value": -Infinity' in text
    values = json.loads(text)["values"]
    assert values["or.ci_high"]["value"] == float("inf")
    assert values["or.ci_low"]["value"] == float("-inf")
    fragment = root / "results" / "round.json"
    assert read_digest(fragment) == sha256_of(fragment)

# ----------------------------------------------------------- what a figure script rendered

RENDER_R = REPO / "r" / "manuscriptguard" / "R" / "render.R"

RECORD_R = """
if (!requireNamespace("jsonlite", quietly = TRUE) || !requireNamespace("digest", quietly = TRUE)) {
  cat("MISSING_DEPS\\n"); quit(status = 3)
}
source("%(emit)s")
source("%(render)s")
setwd("%(root)s")
mg_record(%(arguments)s)
"""


def _recorded_by_r(tmp_path: Path, root: Path, arguments: str) -> subprocess.CompletedProcess:
    runner = tmp_path / "record.R"
    runner.write_text(RECORD_R % {"emit": EMIT_R.as_posix(), "render": RENDER_R.as_posix(),
                                  "root": root.as_posix(), "arguments": arguments},
                      encoding="utf-8")  # fmt: skip
    return _run_r(runner, root)


@pytest.mark.parametrize("stem", ["forest", "for\N{LATIN SMALL LETTER E WITH CIRCUMFLEX}t's.plot"])
def test_r_records_a_render_as_python_does_byte_for_byte(tmp_path: Path, stem: str) -> None:
    """Drug_Japan D8: an R figure script had no way to record that its PDF and its PNG came
    out of one run, so G3 reported the PNG `figure-render-unproven`. `mg_record()` writes
    the manifest Python's `render.record` writes, byte for byte: its script's digest with
    its line endings left out, its outputs sorted by name, a name with a point or a letter
    outside ASCII as it is; and G3 takes it as the proof it is."""
    from manuscript_guard.render import manifest_path, record, same_render

    root = tmp_path / "paper"
    figures = root / "figures"
    figures.mkdir(parents=True)
    script = figures / f"{stem}.R"
    script.write_bytes(b'pdf("x.pdf")\r\nplot(1:10)\r\ndev.off()\r\n')
    outputs = [figures / f"{stem}.{suffix}" for suffix in ("png", "pdf", "svg")]
    for at, path in enumerate(outputs):
        path.write_bytes(b"%d" % at * 40)
    arguments = ", ".join(f'"{p.relative_to(root).as_posix()}"' for p in [script, *outputs])
    out = _recorded_by_r(tmp_path, root, arguments)
    assert out.returncode == 0, f"{out.stdout}\n{out.stderr}"
    manifest = manifest_path(outputs[0])
    written_by_r = manifest.read_bytes()
    manifest.unlink()
    assert record(script, *outputs) == manifest
    assert written_by_r == manifest.read_bytes()
    manifest.write_bytes(written_by_r)
    assert same_render(outputs[0], outputs[1])


@pytest.mark.parametrize(
    ("stem", "committed"),
    [("forest", True), ("for\N{LATIN SMALL LETTER E WITH CIRCUMFLEX}t's.plot", True),
     ("forest", False)],
)  # fmt: skip
def test_r_records_the_script_s_path_and_commit_as_python_does_byte_for_byte(
    tmp_path: Path, stem: str, committed: bool
) -> None:
    """In a project that is a repository, `mg_record()` names the script by its path from the
    root and the commit checked out, as Python's `render.record` does, byte for byte, so
    that a build links a figure drawn from R to its script at that commit as it links one
    drawn from Python. The script is under analysis/, not beside the figure.

    In a repository with no commit yet, git prints `HEAD` and fails, and R named that as the
    commit (round 1 of #1103): neither names one there."""
    if shutil.which("git") is None:
        pytest.skip("git is not installed")
    from manuscript_guard.render import manifest_path, record

    root = tmp_path / "paper"
    (root / "analysis").mkdir(parents=True)
    (root / "figures").mkdir()
    (root / "paper.yaml").write_text('schema: manuscript-guard/paper/1\ntitle: "P"\n',
                                     encoding="utf-8")  # fmt: skip
    script = root / "analysis" / f"{stem}.R"
    script.write_bytes(b'pdf("x.pdf")\r\nplot(1:10)\r\ndev.off()\r\n')
    outputs = [root / "figures" / f"{stem}.{suffix}" for suffix in ("png", "pdf")]
    for at, path in enumerate(outputs):
        path.write_bytes(b"%d" % at * 40)

    def git(*arguments: str) -> str:
        return subprocess.run(
            ["git", "-c", "core.fsmonitor=false", "-c", "user.name=Test", "-c",
             "user.email=test@example.org", *arguments],
            cwd=root, capture_output=True, text=True, timeout=60, check=True,
        ).stdout.strip()  # fmt: skip

    git("init", "-q")
    if committed:
        git("add", "-A")
        git("commit", "-q", "-m", "first")
    arguments = ", ".join(f'"{p.relative_to(root).as_posix()}"' for p in [script, *outputs])
    out = _recorded_by_r(tmp_path, root, arguments)
    assert out.returncode == 0, f"{out.stdout}\n{out.stderr}"
    manifest = manifest_path(outputs[0])
    written_by_r = manifest.read_bytes()
    manifest.unlink()
    record(script, *outputs)
    assert written_by_r == manifest.read_bytes()
    document = json.loads(written_by_r.decode("utf-8"))
    assert document["rendered_by_path"] == f"analysis/{stem}.R"
    if not committed:
        assert "vcs" not in document
        return
    assert document["vcs"]["sha"] == git("rev-parse", "HEAD")
    assert document["vcs"]["dirty"] is False


def test_r_does_not_record_a_tree_git_did_not_answer_for_as_clean(tmp_path: Path) -> None:
    """As in Python (tests/test_figures.py): a `git status` that failed was read as one that
    listed no file, so a changed tree was recorded as clean, in a figure's record and in a
    results fragment. Neither says whether it was, both name the commit, and the record is
    Python's byte for byte. Nor does R start the repository's file system monitor."""
    if shutil.which("git") is None:
        pytest.skip("git is not installed")
    from manuscript_guard.render import manifest_path, record

    root = tmp_path / "paper"
    (root / "analysis").mkdir(parents=True)
    (root / "figures").mkdir()
    (root / "paper.yaml").write_text('schema: manuscript-guard/paper/1\ntitle: "P"\n',
                                     encoding="utf-8")  # fmt: skip
    script = root / "analysis" / "forest.R"
    script.write_bytes(b"plot(1:10)\n")
    output = root / "figures" / "forest.png"
    output.write_bytes(b"png")

    def git(*arguments: str) -> str:
        return subprocess.run(
            ["git", "-c", "core.fsmonitor=false", "-c", "user.name=Test", "-c",
             "user.email=test@example.org", *arguments],
            cwd=root, capture_output=True, text=True, timeout=60, check=True,
        ).stdout.strip()  # fmt: skip

    def recorded() -> tuple[dict, dict]:
        """What R writes as `vcs` in a figure's record and in a results fragment."""
        manifest_path(output).unlink(missing_ok=True)
        runner = tmp_path / "both.R"
        runner.write_text(
            RECORD_R % {"emit": EMIT_R.as_posix(), "render": RENDER_R.as_posix(),
                        "root": root.as_posix(),
                        "arguments": '"analysis/forest.R", "figures/forest.png"'}
            + 'em <- mg_emitter("analysis/forest.R")\nem$value("n", 1L)\nem$write()\n',
            encoding="utf-8")  # fmt: skip
        out = _run_r(runner, root)
        assert out.returncode == 0, f"{out.stdout}\n{out.stderr}"
        path = root / "results" / "forest.json"
        fragment = json.loads(path.read_text(encoding="utf-8"))
        assert validate(fragment, "results", path).ok
        figure = json.loads(manifest_path(output).read_text(encoding="utf-8"))
        return figure["vcs"], fragment["provenance"]["vcs"]

    git("init", "-q")
    git("add", "-A")
    git("commit", "-q", "-m", "first")
    named = {"sha": git("rev-parse", "HEAD"), "branch": git("rev-parse", "--abbrev-ref", "HEAD")}
    monitor = root / ".git" / "monitor"
    monitor.write_bytes(b"#!/bin/sh\necho ran >> .git/monitor-ran\nexit 1\n")
    monitor.chmod(0o755)
    git("config", "core.fsmonitor", ".git/monitor")
    figure, fragment = recorded()
    # The figure is recorded first, on the clean tree; its record is then the change.
    assert figure == {**named, "dirty": False} and fragment == {**named, "dirty": True}
    assert not (root / ".git" / "monitor-ran").exists()
    subprocess.run(["git", "status", "--porcelain"], cwd=root, capture_output=True, timeout=60,
                   check=True)  # fmt: skip
    assert (root / ".git" / "monitor-ran").exists(), "git runs it where it is not turned off"

    script.write_bytes(b"plot(1:20)\n")
    (root / ".git" / "index").write_bytes(b"no index")
    figure, fragment = recorded()
    assert figure == named and fragment == named
    written_by_r = manifest_path(output).read_bytes()
    manifest_path(output).unlink()
    record(script, output)
    assert written_by_r == manifest_path(output).read_bytes()


def test_r_keeps_a_record_python_wrote_where_the_figure_is_drawn_again_unchanged(
    tmp_path: Path,
) -> None:
    """As Python's `record` does (Basile, 2026-12-16): drawn again after another commit, with
    the same script and outputs, the record is left naming the commit it was first drawn at,
    where that commit holds the script as it is now."""
    if shutil.which("git") is None:
        pytest.skip("git is not installed")
    from manuscript_guard.render import manifest_path, record

    root = tmp_path / "paper"
    (root / "analysis").mkdir(parents=True)
    (root / "figures").mkdir()
    (root / "paper.yaml").write_text('schema: manuscript-guard/paper/1\ntitle: "P"\n',
                                     encoding="utf-8")  # fmt: skip
    script = root / "analysis" / "forest.R"
    script.write_bytes(b"plot(1:10)\n")
    output = root / "figures" / "forest.png"
    output.write_bytes(b"png")

    def git(*arguments: str) -> str:
        return subprocess.run(
            ["git", "-c", "core.fsmonitor=false", "-c", "user.name=Test", "-c",
             "user.email=test@example.org", *arguments],
            cwd=root, capture_output=True, text=True, timeout=60, check=True,
        ).stdout.strip()  # fmt: skip

    git("init", "-q")
    git("add", "-A")
    git("commit", "-q", "-m", "first")
    record(script, output)
    kept = manifest_path(output).read_bytes()
    git("add", "-A")
    git("commit", "-q", "-m", "the record")
    out = _recorded_by_r(tmp_path, root, '"analysis/forest.R", "figures/forest.png"')
    assert out.returncode == 0, f"{out.stdout}\n{out.stderr}"
    assert manifest_path(output).read_bytes() == kept

    output.write_bytes(b"png, drawn otherwise")
    out = _recorded_by_r(tmp_path, root, '"analysis/forest.R", "figures/forest.png"')
    assert out.returncode == 0, f"{out.stdout}\n{out.stderr}"
    written_by_r = manifest_path(output).read_bytes()
    manifest_path(output).unlink()
    record(script, output)
    assert written_by_r == manifest_path(output).read_bytes() != kept

    # Round 2 of #1113: drawn with the output not yet committed, the record names a commit
    # that holds the script, and R keeps it after the next commit.
    git("add", "-A")
    git("commit", "-q", "-m", "the figure drawn otherwise")
    out = _recorded_by_r(tmp_path, root, '"analysis/forest.R", "figures/forest.png"')
    assert out.returncode == 0, f"{out.stdout}\n{out.stderr}"
    assert manifest_path(output).read_bytes() == written_by_r
    assert b'"dirty": true' in written_by_r

    # Round 1 of #1113: one drawn with the script changed and not yet committed names a
    # commit that does not hold it, and R writes it again once it is committed.
    script.write_bytes(b"plot(1:20)\n")
    record(script, output)
    assert b'"dirty": true' in manifest_path(output).read_bytes()
    git("add", "-A")
    git("commit", "-q", "-m", "the changed script")
    out = _recorded_by_r(tmp_path, root, '"analysis/forest.R", "figures/forest.png"')
    assert out.returncode == 0, f"{out.stdout}\n{out.stderr}"
    written_by_r = manifest_path(output).read_bytes()
    assert git("rev-parse", "HEAD").encode() in written_by_r
    assert b'"dirty": false' in written_by_r


def test_r_refuses_to_record_outputs_of_two_figures(tmp_path: Path) -> None:
    """One manifest describes one figure, in R as in Python: outputs of two stems, or one
    not written yet, are refused, and nothing is written."""
    root = tmp_path / "paper"
    (root / "figures").mkdir(parents=True)
    (root / "figures" / "a.R").write_text("plot(1)\n", encoding="utf-8")
    (root / "figures" / "a.pdf").write_bytes(b"1")
    (root / "figures" / "b.png").write_bytes(b"2")
    for arguments, said in (
        ('"figures/a.R", "figures/a.pdf", "figures/b.png"', "different stems: a, b"),
        ('"figures/a.R", "figures/a.pdf", "figures/a.png"', "not written yet: a.png"),
    ):
        out = _recorded_by_r(tmp_path, root, arguments)
        assert out.returncode != 0 and said in out.stderr, out.stderr
        assert not list((root / "figures").glob("*.render.json"))



def test_r_refuses_an_interval_whose_key_is_already_emitted_before_writing_any(
    tmp_path: Path,
) -> None:
    out, root = _r_with(
        tmp_path,
        'em$value("ror.ci_low", 1, digits = 2)\n'
        'refused <- tryCatch({em$interval("ror", 1.5, 1, 2, digits = 2); FALSE}, '
        "error = function(e) {message(conditionMessage(e)); TRUE})\n"
        'if (!refused) stop("not refused")\nem$write()',
    )
    assert out.returncode == 0, out.stderr
    assert "ror.ci_low emitted twice" in out.stderr
    values = json.loads((root / "results" / "round.json").read_text(encoding="utf-8"))["values"]
    assert set(values) == {"ror.ci_low"}


# --------------------------------------------- a date of an event, and the ledger by entry


def test_r_and_python_declare_a_date_of_an_event_alike(tmp_path: Path) -> None:
    """`dates = "event"` writes the same JSON in both languages, and R refuses any other
    word, as Python does (Drug_Japan D38)."""
    from manuscript_guard.emit import Emitter

    out, root = _r_with(tmp_path, 'em$value("law.widened", "2023-04-01", display = '
                                  '"1 April 2023", dates = "event")\nem$write()')  # fmt: skip
    assert out.returncode == 0, out.stderr
    from_r = json.loads((root / "results" / "round.json").read_text(encoding="utf-8"))["values"]
    em = Emitter(root / "analysis" / "round.R", root=root)
    em.value("law.widened", "2023-04-01", display="1 April 2023", dates="event")
    assert from_r == em.document()["values"]
    refused, _root = _r_with(tmp_path / "again", 'em$value("law.widened", "2023-04-01", '
                             'display = "1 April 2023", dates = "data")')  # fmt: skip
    assert refused.returncode != 0 and "dates is 'event'" in refused.stderr, refused.stderr


#: A ledger written each way the reading of an entry's text must follow: line ends of
#: Windows, a comment before an entry and spaces after a line, a quoted passage holding
#: `key:` and a line that opens with `#`, an item whose mapping starts on the next line with
#: its key quoted and last, a key in double quotes, a word that is no ASCII, and a key
#: written twice.
TRICKY_LEDGER = (
    "schema: manuscript-guard/ledger/1\r\n# entries follow\r\nentries:\r\n  # the first\r\n"
    "  - key: a.one   \r\n    value: 14.0\r\n    citekey: k\r\n    depth: full-text\r\n"
    "    source_file: s.txt\r\n    locator: p. 1\r\n    quote: |\r\n"
    "      key: b.two is no key here\r\n      # nor a comment\r\n\r\n  # the next\r\n"
    "  -\r\n    value: 3\r\n    citekey: k\r\n    depth: full-text\r\n"
    "    source_file: s.txt\r\n    locator: p. 2\r\n    quote: three\r\n"
    "    key: 'b.two'  # quoted\r\n"
    '  - key: "c.three"\r\n    value: 4\r\n    citekey: k\r\n    depth: full-text\r\n'
    '    source_file: s.txt\r\n    locator: "Über, p. 3"\r\n    quote: four\r\n'
    "  - key: a.one\r\n    value: 9\r\n"
)


def _ledger_project(tmp_path: Path) -> Path:
    root = _parameter_project(tmp_path)
    (root / "literature").mkdir()
    (root / "literature" / "ledger.yaml").write_bytes(TRICKY_LEDGER.encode("utf-8"))
    return root


def test_r_and_python_read_a_ledger_entry_and_record_it_alike(tmp_path: Path) -> None:
    """`literature(key)` hands back the entry's value and records the ledger among the
    inputs with the digest of each entry read, the same digest in both languages, however
    the ledger is written (Drug_Japan D29, D36)."""
    from manuscript_guard.emit import Emitter
    from manuscript_guard.ledger_entries import entry_digests_of

    root = _ledger_project(tmp_path)
    call = ('one <- em$literature("a.one")\ntwo <- em$literature("b.two")\n'
            'three <- em$literature("c.three")\n'
            'em$value("check.sum", one + two + three, digits = 1, quoted = FALSE)\nem$write()')
    script = root / "analysis" / "round.R"
    script.write_text(NO_NUMBER_R % {"emit": EMIT_R.as_posix(), "script": script.as_posix(),
                                     "call": call}, encoding="utf-8")  # fmt: skip
    out = _run_r(script, root)
    assert out.returncode == 0, out.stderr
    document = json.loads((root / "results" / "round.json").read_text(encoding="utf-8"))
    [from_r] = document["provenance"]["inputs"]
    em = Emitter(script, root=root)
    total = em.literature("a.one") + em.literature("b.two") + em.literature("c.three")
    em.value("check.sum", total, digits=1, quoted=False)
    python = em.document()
    [from_python] = python["provenance"]["inputs"]
    assert from_r == from_python
    assert from_r["path"] == "literature/ledger.yaml"
    assert from_r["entries"] == entry_digests_of(root / "literature" / "ledger.yaml")
    assert list(from_r["entries"]) == ["a.one", "b.two", "c.three"]
    assert document["values"]["check.sum"] == python["values"]["check.sum"]
    assert validate(document, "results", root / "results" / "round.json").ok


@pytest.mark.parametrize(
    ("call", "said"),
    [
        ('em$add_input("literature/ledger.yaml")\nem$literature("a.one")',
         "read entry by entry with literature()"),
        ('em$literature("a.one")\nem$add_input("literature/ledger.yaml")',
         "read entry by entry with literature()"),
        ('em$literature("no.such")', "has no entry of that key"),
    ],
)
def test_the_r_emitter_refuses_the_ledger_read_both_ways_as_python_does(
    tmp_path: Path, call: str, said: str
) -> None:
    """The ledger declared whole and read by entry, either way round, and a key it has no
    entry of, are refused by R as by Python (`tests/test_corruption.py`)."""
    root = _ledger_project(tmp_path)
    script = root / "analysis" / "round.R"
    script.write_text(NO_NUMBER_R % {"emit": EMIT_R.as_posix(), "script": script.as_posix(),
                                     "call": call}, encoding="utf-8")  # fmt: skip
    out = _run_r(script, root)
    assert out.returncode != 0 and said in out.stderr, out.stderr


# ------------------------------------------------------- a value's place in its input (D30)

#: Each kind of place, one of them in the ledger `literature()` read, several at once, one
#: computed, a whole file, and a value with none, as R writes them and as Python does.
PLACES_R = """
em$add_input(c("data/x.csv", "data/notes.txt", "data/r.pdf", "data/b.xlsx"))
low <- em$literature("a.one")
em$value("a.row", 4L, at = list(column = "n", row = 468, path = "data/x.csv"))
em$value("a.many", 4L, at = list(list(path = "data/notes.txt", line = 2L),
                                  list(path = "data/r.pdf", page = 3),
                                  list(path = "data/b.xlsx", cell = "'My sheet'!B4")))
em$value("a.share", 51.6, digits = 1, at = list(path = "data/x.csv", row = 2, computed = TRUE))
em$value("a.whole", 4L, at = list(path = "data/x.csv", computed = FALSE))
em$value("a.ledger", low, digits = 1, at = list(path = "literature/ledger.yaml", line = 5))
em$value("a.none", 4L)
em$write()
"""


def _places_project(tmp_path: Path) -> Path:
    root = _ledger_project(tmp_path)
    (root / "data").mkdir()
    for name in ("x.csv", "notes.txt", "r.pdf", "b.xlsx"):
        (root / "data" / name).write_bytes(b"n\n1\n")
    return root


def test_r_and_python_record_a_value_s_places_alike(tmp_path: Path) -> None:
    """Drug_Japan D30: `at` is written by R as Python writes it, each place's fields in one
    order, a row given as a double written as a whole number, `computed` only where it is
    true, a path in the ledger `literature()` read taken as an input, and a value with no
    place written with no `at`. The fragment is one the results schema takes."""
    from manuscript_guard.emit import Emitter

    root = _places_project(tmp_path)
    script = root / "analysis" / "round.R"
    script.write_text(NO_NUMBER_R % {"emit": EMIT_R.as_posix(), "script": script.as_posix(),
                                     "call": PLACES_R}, encoding="utf-8")  # fmt: skip
    out = _run_r(script, root)
    assert out.returncode == 0, out.stderr
    written = (root / "results" / "round.json").read_text(encoding="utf-8")
    # A whole number as JSON writes one: 468.0 would load as 468 and pass the comparison.
    assert re.search(r'"row": 468\b(?!\.)', written) and '"computed": true' in written, written
    document = json.loads(written)
    em = Emitter(script, root=root)
    em.add_input("data/x.csv")
    em.add_input("data/notes.txt")
    em.add_input("data/r.pdf")
    em.add_input("data/b.xlsx")
    low = em.literature("a.one")
    em.value("a.row", 4, at={"column": "n", "row": 468, "path": "data/x.csv"})
    em.value("a.many", 4, at=[{"path": "data/notes.txt", "line": 2},
                              {"path": "data/r.pdf", "page": 3},
                              {"path": "data/b.xlsx", "cell": "'My sheet'!B4"}])  # fmt: skip
    em.value("a.share", 51.6, digits=1, at={"path": "data/x.csv", "row": 2, "computed": True})
    em.value("a.whole", 4, at={"path": "data/x.csv", "computed": False})
    em.value("a.ledger", low, digits=1, at={"path": "literature/ledger.yaml", "line": 5})
    em.value("a.none", 4)
    python = em.document()["values"]
    for key, spec in python.items():
        assert document["values"][key].get("at") == spec.get("at"), key
        if "at" in spec:
            for from_r, from_python in zip(document["values"][key]["at"], spec["at"],
                                           strict=True):  # fmt: skip
                assert list(from_r) == list(from_python), key
    assert document["values"]["a.row"]["at"] == [{"path": "data/x.csv", "row": 468,
                                                  "column": "n"}]  # fmt: skip
    assert "at" not in document["values"]["a.none"]
    assert validate(document, "results", root / "results" / "round.json").ok


@pytest.mark.parametrize(
    ("at", "said"),
    [
        ('list(path = "data/gone.csv", row = 2)', "its place data/gone.csv is no input of"),
        ('list(path = "data/x.csv", row = 0)', "a row is a whole number from 1"),
        ('list(path = "data/x.csv", row = 2.5)', "a row is a whole number from 1"),
        ('list(path = "data/x.csv", row = 2, line = 3)', "not both"),
        ('list(path = "data/x.csv", column = "n")', "a column narrows a row"),
        ('list(path = "data/x.csv", sheet = "A")', "a place has no sheet"),
        ('list(path = "data/b.xlsx", cell = "B4")', "as Excel writes one"),
        ('list(path = "data/x.csv", computed = NA)', "computed is TRUE or FALSE"),
        ('list(row = 2)', "with `path`"),
        ("list()", "or a list of places"),
        ('"data/x.csv"', "or a list of places"),
    ],
)
def test_r_refuses_a_place_python_refuses(tmp_path: Path, at: str, said: str) -> None:
    """The places R refuses are those Python refuses (`tests/test_emit.py`), in the same
    words, a path that is no input among them."""
    root = _places_project(tmp_path)
    call = (f'em$add_input(c("data/x.csv", "data/b.xlsx"))\n'
            f'em$value("a.wrong", 4L, at = {at})\nem$write()')  # fmt: skip
    script = root / "analysis" / "round.R"
    script.write_text(NO_NUMBER_R % {"emit": EMIT_R.as_posix(), "script": script.as_posix(),
                                     "call": call}, encoding="utf-8")  # fmt: skip
    out = _run_r(script, root)
    assert out.returncode != 0 and said in out.stderr, out.stderr


@pytest.mark.parametrize(
    ("branch", "locale"),
    [("解析".encode(), "C"), ("données".encode(), "C"), ("données".encode("latin-1"), "")],
    ids=["Japanese, in the C locale", "French, in the C locale", "not UTF-8"],
)
def test_r_reads_what_git_prints_as_python_does(tmp_path: Path, branch: bytes, locale: str) -> None:
    """git writes names in UTF-8, and R read them in its locale's encoding: in one that is not
    UTF-8 another branch was recorded, and in one that is, a name that is no UTF-8 stopped the
    analysis. A figure's record is Python's byte for byte, and a fragment names the same
    branch."""
    if shutil.which("git") is None:
        pytest.skip("git is not installed")
    if sys.platform == "darwin" and branch.decode("utf-8", errors="ignore").encode() != branch:
        pytest.skip("macOS opens no file by a name that is not UTF-8, and git asks it to")
    from manuscript_guard.render import manifest_path, record

    root = tmp_path / "paper"
    (root / "analysis").mkdir(parents=True)
    (root / "figures").mkdir()
    (root / "paper.yaml").write_text('schema: manuscript-guard/paper/1\ntitle: "P"\n',
                                     encoding="utf-8")  # fmt: skip
    script = root / "analysis" / "forest.R"
    script.write_bytes(b"plot(1:10)\n")
    output = root / "figures" / "forest.png"
    output.write_bytes(b"png")

    def git(*arguments: str) -> bytes:
        return subprocess.run(
            ["git", "-c", "core.fsmonitor=false", "-c", "user.name=Test", "-c",
             "user.email=test@example.org", *arguments],
            cwd=root, capture_output=True, timeout=60, check=True,
        ).stdout.strip()  # fmt: skip

    git("init", "-q")
    git("add", "-A")
    git("commit", "-q", "-m", "first")
    # The branch as git keeps it, in bytes no command line could carry on every system.
    head = git("rev-parse", "HEAD")
    (root / ".git" / "packed-refs").write_bytes(head + b" refs/heads/" + branch + b"\n")
    (root / ".git" / "HEAD").write_bytes(b"ref: refs/heads/" + branch + b"\n")
    assert git("rev-parse", "--abbrev-ref", "HEAD") == branch

    runner = tmp_path / "both.R"
    runner.write_text(
        (f'invisible(Sys.setlocale("LC_CTYPE", "{locale}"))\n' if locale else "")
        + RECORD_R % {"emit": EMIT_R.as_posix(), "render": RENDER_R.as_posix(),
                      "root": root.as_posix(),
                      "arguments": '"analysis/forest.R", "figures/forest.png"'}
        + 'em <- mg_emitter("analysis/forest.R")\nem$value("n", 1L)\nem$write()\n',
        encoding="utf-8")  # fmt: skip
    out = _run_r(runner, root)
    assert out.returncode == 0, f"{out.stdout}\n{out.stderr}"
    manifest = manifest_path(output)
    written_by_r = manifest.read_bytes()
    named = {"sha": head.decode(), "branch": branch.decode("utf-8", errors="replace")}
    fragment = json.loads((root / "results" / "forest.json").read_text(encoding="utf-8"))
    assert fragment["provenance"]["vcs"] == {**named, "dirty": True}
    # Without what R wrote, so that Python finds the tree as R found it.
    git("clean", "-fdq")
    record(script, output)
    assert written_by_r == manifest.read_bytes()
    assert json.loads(written_by_r.decode("utf-8"))["vcs"] == {**named, "dirty": False}
