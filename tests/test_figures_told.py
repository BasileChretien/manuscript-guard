"""`review --figures`: each figure and where its reading stands, as sentences and as data.

A program shows this in place of `check`'s findings, so each state is held to what G10 says of the
same record, and what it adds, the legend and the alternative text, to the paper.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
import yaml
from lsp_client import link_folder

from manuscript_guard.cli import main
from manuscript_guard.contracts import load_project
from manuscript_guard.gates.figure_legends import legends, named
from manuscript_guard.gates.figure_review import REQUIRED_CHECKS, check_figure_reviews
from manuscript_guard.gates.figures import content_digest
from manuscript_guard.policy import apply_stage

REVIEW = Path("figures") / "forest.review.yaml"
MAIN = Path("manuscript") / "main.md"


def told(capsys: pytest.CaptureFixture[str], root: Path) -> dict[str, Any]:
    """What `review --figures --json` prints, which is held to its schema (`held_json`)."""
    capsys.readouterr()
    assert main(["review", str(root), "--figures", "--json"]) == 0, capsys.readouterr().err
    return json.loads(capsys.readouterr().out)


def only(said: dict[str, Any]) -> dict[str, Any]:
    (one,) = said["figures"]
    return one


def edited(path: Path, change: Callable[[dict[str, Any]], Any]) -> None:
    kept = yaml.safe_load(path.read_text(encoding="utf-8"))
    change(kept)
    path.write_text(yaml.safe_dump(kept, sort_keys=False, allow_unicode=True), "utf-8")


def replaced(path: Path, old: str, new: str) -> None:
    text = path.read_text(encoding="utf-8")
    assert text.count(old) == 1, old
    path.write_text(text.replace(old, new), "utf-8")


# -------------------------------------------------------------------- where each stands


def drawn_again(root: Path) -> None:
    replaced(root / "figures" / "forest.svg", "</svg>", "<rect width='4' height='4'/></svg>")


STATES: dict[str, tuple[Callable[[Path], None], str]] = {
    "passed": (lambda root: None, "read by claude-opus-5 on 2026-08-03, who passes it"),
    "unread": (lambda root: (root / REVIEW).unlink(), "nobody has read it"),
    "unreadable": (lambda root: edited(root / REVIEW, lambda d: d.pop("verdict")),
                   "its record, figures/forest.review.yaml, cannot be read"),
    "stale": (drawn_again, "changed since claude-opus-5 read it on 2026-08-03"),
    "incomplete": (lambda root: edited(root / REVIEW, lambda d: d["checks"].pop()),
                   "read by claude-opus-5 on 2026-08-03, with a question of the seven left out"),
    "concerns": (lambda root: edited(root / REVIEW, lambda d: d.update(verdict="concerns")),
                 "read by claude-opus-5 on 2026-08-03, who has concerns"),
}  # fmt: skip


@pytest.mark.parametrize("stage", ["drafting", "submission"])
@pytest.mark.parametrize("state", STATES)
def test_a_figure_stands_where_check_finds_it(
    project: Path, capsys, state: str, stage: str
) -> None:
    change, line = STATES[state]
    edited(project / "paper.yaml", lambda d: d.update(stage=stage))
    change(project)
    said = told(capsys, project)
    one = only(said)
    assert (said["stage"], one["name"], one["state"]) == (stage, "forest.svg", state)
    loaded, _ = load_project(project)
    checked = apply_stage(check_figure_reviews(loaded, content_digest), stage)[0]
    assert [(f["code"], f["severity"], f["message"]) for f in one["findings"]] == [
        (f.code, f.severity, str(f.message)) for f in checked.findings]  # fmt: skip
    assert checked.counts["figures_reviewed"] == (state == "passed")
    assert (one["reading"] is None) == (state in ("unread", "unreadable"))
    assert main(["review", str(project), "--figures"]) == 0
    assert capsys.readouterr().out == f"forest.svg: {line}\n"


def test_a_record_that_is_no_yaml_is_said_of_its_figure_alone(project: Path, capsys) -> None:
    other = project / "figures" / "other.svg"
    other.write_bytes((project / "figures" / "forest.svg").read_bytes())
    (project / "figures" / "other.review.yaml").write_bytes((project / REVIEW).read_bytes())
    edited(project / "figures" / "other.review.yaml",
           lambda d: d.update(content_sha256=content_digest(other)))  # fmt: skip
    (project / REVIEW).write_text("verdict: [\n", "utf-8")
    said = {one["name"]: one for one in told(capsys, project)["figures"]}
    assert {name: one["state"] for name, one in said.items()} == {
        "forest.svg": "unreadable", "other.svg": "passed"}  # fmt: skip
    (finding,) = said["forest.svg"]["findings"]
    assert finding["message"].startswith("the review of forest.svg cannot be read")


def test_a_reply_that_is_no_yaml_leaves_the_review_as_it_is(project: Path, capsys) -> None:
    """Said to be the review's, somebody would take a good review away."""
    (project / "figures" / "forest.reply.yaml").write_text("answers: [\n", "utf-8")
    one = only(told(capsys, project))
    assert (one["state"], one["reading"]["by"]) == ("passed", "claude-opus-5")
    (finding,) = [found for found in one["findings"] if found["code"] == "schema-violation"]
    assert finding["message"].startswith("the reply to the review of forest.svg cannot be read")
    assert finding["path"].endswith("forest.reply.yaml")
    assert main(["review", str(project), "--figures"]) == 0
    assert capsys.readouterr().out == f"forest.svg: {STATES['passed'][1]}\n"


def test_the_gate_counts_the_records_it_read(project: Path) -> None:
    """Beside its findings, which are what they were before a program could ask."""
    loaded, _ = load_project(project)
    counts = {"figure_review_files": 1, "figures_reviewed": 1, "figures_outstanding": 0}
    assert check_figure_reviews(loaded, content_digest).counts == counts
    (project / "figures" / "forest.reply.yaml").write_text(
        "schema: manuscript-guard/figure-review-reply/1\nfigure: forest.svg\nanswers: []\n",
        "utf-8")
    assert check_figure_reviews(loaded, content_digest).counts == {
        **counts, "figure_review_reply_files": 1}  # fmt: skip


def test_a_page_that_cannot_be_read_is_named(project: Path, capsys) -> None:
    """Which figures it places is not known, so none is said to be placed or not."""
    (project / "manuscript" / "odd.md").write_bytes(b"caf\xe9\n")
    capsys.readouterr()
    assert main(["review", str(project), "--figures", "--json"]) == 2
    said = capsys.readouterr()
    assert (said.out, "odd.md: cannot read as UTF-8" in said.err) == ("", True)


def test_what_was_seen_and_raised_and_answered_is_there(project: Path, capsys) -> None:
    said = told(capsys, project)
    kept = yaml.safe_load((project / REVIEW).read_text(encoding="utf-8"))
    one = only(said)
    assert [asked["id"] for asked in said["questions"]] == list(REQUIRED_CHECKS)
    assert one["reading"]["checks"] == kept["checks"]
    assert [(raised["message"], raised["answer"]) for raised in one["reading"]["raised"]] == [
        (raised["message"], None) for raised in kept["findings"]]  # fmt: skip
    words = "Reporting of hepatic injury was disproportionate for example-drug"
    (project / "figures" / "forest.reply.yaml").write_text(yaml.safe_dump({
        "schema": "manuscript-guard/figure-review-reply/1", "figure": "forest.svg",
        "answers": [{"finding": kept["findings"][0]["message"], "quote": words}],
    }), "utf-8")  # fmt: skip
    raised = only(told(capsys, project))["reading"]["raised"]
    assert [one["answer"] for one in raised] == [words, None]


def test_the_picture_stands_for_what_it_shows(project: Path, capsys) -> None:
    """Of every file of it, since the paper prints one and a reader may have looked at another."""
    before = only(told(capsys, project))
    assert before["files"] == ["figures/forest.png", "figures/forest.svg"]
    assert before["content_sha256"] == before["reading"]["content_sha256"]
    with (project / "figures" / "forest.png").open("ab") as picture:
        picture.write(b"changed")
    after = only(told(capsys, project))
    assert after["content_sha256"] != before["content_sha256"]
    assert (after["state"], after["reading"]["content_sha256"]) == (
        "stale", before["content_sha256"])  # fmt: skip


def test_a_reading_of_an_earlier_picture_keeps_what_was_answered(project: Path, capsys) -> None:
    """Whoever reads the figure again asks what became of each point raised before."""
    message = yaml.safe_load((project / REVIEW).read_text("utf-8"))["findings"][0]["message"]
    words = "Reporting of hepatic injury was disproportionate for example-drug"
    reply = project / "figures" / "forest.reply.yaml"
    reply.write_text(yaml.safe_dump({
        "schema": "manuscript-guard/figure-review-reply/1", "figure": "forest.svg",
        "answers": [{"finding": message, "quote": words}],
    }), "utf-8")  # fmt: skip
    edited(project / REVIEW, lambda kept: kept["checks"].pop())
    for state in ("incomplete", "stale"):
        one = only(told(capsys, project))
        assert (one["state"], one["reading"]["raised"][0]["answer"]) == (state, words)
        assert {found["code"] for found in one["findings"]} <= {
            "figure-review-stale", "figure-review-incomplete", "figure-alt-missing"}  # fmt: skip
        drawn_again(project)
    reply.write_text("answers: [\n", "utf-8")
    assert only(told(capsys, project))["reading"]["raised"][0]["answer"] is None


def test_each_file_of_a_figure_is_there_whatever_a_journal_takes(project: Path, capsys) -> None:
    (project / "figures" / "map.webp").write_bytes(b"RIFF")
    (project / "figures" / "forest.webp").write_bytes(b"RIFF")
    files = {one["name"]: one["files"] for one in told(capsys, project)["figures"]}
    assert files == {"forest.svg": ["figures/forest.png", "figures/forest.svg",
                                    "figures/forest.webp"],
                     "map.webp": ["figures/map.webp"]}  # fmt: skip


def test_a_paper_with_no_figure_says_so(project: Path, capsys) -> None:
    for path in (project / "figures").iterdir():
        path.unlink()
    assert told(capsys, project)["figures"] == []
    assert main(["review", str(project), "--figures"]) == 0
    assert capsys.readouterr().out == "the paper has no figure to read\n"


@pytest.mark.parametrize("more", [
    ("--submission",), ("--round", "1"), ("--digest",), ("--record-figure", "forest"),
    ("--verdict", "pass"), ("--design",), ("--answer", "r1", "--in", "a.yaml", "--done", "x"),
    ("--panel",),
])  # fmt: skip
def test_it_goes_with_nothing_that_would_be_passed_over(
    project: Path, capsys, more: tuple[str, ...]
) -> None:
    capsys.readouterr()
    assert main(["review", str(project), "--figures", *more]) == 2
    said = capsys.readouterr()
    assert (said.out, "manuscript-guard: " in said.err) == ("", True)


# ------------------------------------------------------------ the legend and the other text


def test_the_legend_and_the_alternative_text_are_as_they_print(project: Path, capsys) -> None:
    replaced(project / MAIN, "{{figure.forest}}\n",
             "{{figure.forest}}\n\n**Figure 1.** The estimate,\n{{results.ror.point}},"
             " on a log scale.\n")  # fmt: skip
    one = only(told(capsys, project))
    line = next(at for at, text in enumerate(
        (project / MAIN).read_text(encoding="utf-8").splitlines(), 1) if "**Figure 1.**" in text)
    assert one["legend"] == {
        "text": "**Figure 1.** The estimate, 3.84, on a log scale.",
        "file": "manuscript/main.md", "line": line}  # fmt: skip
    assert (one["placed"], one["supplementary"]) == ("bound", False)
    assert "log scale: 3.84 (95% CI 2.89 to 5.12)" in one["alt"]
    edited(project / "figures" / "forest.guard.yaml", lambda d: d.pop("alt"))
    one = only(told(capsys, project))
    assert (one["alt"], one["alt_file"]) == (None, "figures/forest.guard.yaml")


def test_a_figure_typed_in_and_one_nobody_placed(project: Path, capsys) -> None:
    folder = project / "manuscript" / "media"
    folder.mkdir()
    svg = (project / "figures" / "forest.svg").read_bytes()
    (folder / "flow chart.svg").write_bytes(svg)
    (project / "figures" / "spare.svg").write_bytes(svg)
    with (project / "manuscript" / "supplementary" / "S1_code_lists.md").open(
            "a", encoding="utf-8") as page:  # fmt: skip
        page.write("\n![How the reports were chosen](manuscript/media/flow%20chart.svg)\n")
    said = {one["name"]: one for one in told(capsys, project)["figures"]}
    flow = said["manuscript/media/flow chart.svg"]
    assert (flow["placed"], flow["supplementary"], flow["state"]) == ("typed", True, "unread")
    assert flow["legend"]["text"] == "How the reports were chosen"
    assert flow["alt_file"] == "manuscript/media/flow chart.guard.yaml"
    spare = said["spare.svg"]
    assert (spare["placed"], spare["supplementary"], spare["legend"]) == ("not-placed", None, None)


def test_a_picture_outside_the_project_is_not_the_one_of_its_name_inside(
    project: Path, tmp_path: Path, capsys
) -> None:
    """A page showed the wrong one of the two (app 91): a picture outside is named by its file
    name alone, as one that lies beside the paper is."""
    shared = tmp_path / "somebody" / "shared"
    shared.mkdir(parents=True)
    svg = (project / "figures" / "forest.svg").read_text(encoding="utf-8")
    (project / "away.svg").write_text(svg, "utf-8")
    (shared / "away.svg").write_text(
        svg.replace("</svg>", "<rect width='4' height='4'/></svg>"), "utf-8")
    with (project / MAIN).open("a", encoding="utf-8") as page:
        page.write(f"\n![Shared](<{(shared / 'away.svg').as_posix()}>)\n\n![Ours](away.svg)\n")
    said = told(capsys, project)["figures"]
    ours, theirs = (content_digest(folder / "away.svg") for folder in (project, shared))
    assert ours != theirs
    assert sorted((one["file"], one["outside"], one["content_sha256"]) for one in said) == sorted([
        ("away.svg", False, ours), ("away.svg", True, theirs),
        ("figures/forest.svg", False, content_digest(project / "figures" / "forest.svg"))])
    away = next(one for one in said if one["outside"])
    assert [away["files"], away["alt_file"], away["review_file"], away["legend"]["file"]] == [
        ["away.svg"], "away.guard.yaml", "away.review.yaml", "manuscript/main.md"]  # fmt: skip


def test_a_picture_through_a_link_in_the_project_is_found_by_its_path(
    project: Path, tmp_path: Path, capsys
) -> None:
    """Its `file` leads to it, so it is not said to be outside, wherever the link goes."""
    shared = tmp_path / "shared"
    shared.mkdir()
    (shared / "map.svg").write_bytes((project / "figures" / "forest.svg").read_bytes())
    link_folder(project / "linked", shared)
    with (project / MAIN).open("a", encoding="utf-8") as page:
        page.write("\n![Map](linked/map.svg)\n")
    (one,) = [one for one in told(capsys, project)["figures"] if "map" in one["file"]]
    assert (one["file"], one["outside"]) == ("linked/map.svg", False)
    assert content_digest(project / one["file"]) == one["content_sha256"]


def test_a_dot_in_a_figure_s_name_is_of_its_name(project: Path, capsys) -> None:
    svg = (project / "figures" / "forest.svg").read_bytes()
    for name in ("fig1.svg", "fig1.2.svg"):
        (project / "figures" / name).write_bytes(svg)
    replaced(project / MAIN, "{{figure.forest}}\n",
             "{{figure.forest}}\n\n![Flow](figures/fig1.2.svg)\n")  # fmt: skip
    said = {one["name"]: one for one in told(capsys, project)["figures"]}
    assert (said["fig1.svg"]["placed"], said["fig1.svg"]["legend"]) == ("not-placed", None)
    assert (said["fig1.2.svg"]["placed"], said["fig1.2.svg"]["legend"]["text"]) == (
        "typed", "Flow")  # fmt: skip


def legend_under(project: Path, between: str, paragraph: str) -> str | None:
    """The legend of an image described as "Flow", with `between` and `paragraph` after it."""
    page = project / "manuscript" / "one.md"
    page.write_text(f"![Flow](figures/one.png){between}{paragraph}\n\nMore.\n", "utf-8")
    loaded, _ = load_project(project)
    found = legends(loaded)[named(project / "figures" / "one.png")]
    first = page.read_text(encoding="utf-8").splitlines()[found.line - 1]
    assert first.startswith("![Flow]" if found.text == "Flow" else paragraph.splitlines()[0])
    return found.text


LEGENDS = [
    "**Figure 1.** Risk by arm.", "Figure 1. Risk by arm.", "Figure 1: Risk by arm.",
    "Figure 1 Risk by arm.", "**Figure 1** Risk by arm.", "**Figure 1**\nRisk by arm.",
    "*Figure 1.* Risk by arm.", "__Figure 2__: Risk by arm.", "Fig. 1 | Risk by arm.",
    "Fig 1. Risk by arm.", "FIGURE 1. Risk by arm.", "Figure S1. Risk by arm.",
    "Supplementary Figure 1. Risk by arm.", "Extended Data Fig. 1 | Risk by arm.",
    "Figure 1. 30-day mortality by arm.", "**Figure 1. 30-day mortality by arm.**",
    "Figure 1: 2019 to 2024, by year.", "Figure 1 \N{EN DASH} 30-day mortality by arm.",
    "Figure 1 - 95% CI by arm.", "Figure 1\N{EM DASH}Risk by arm.", "Figure 1A\N{EN DASH}C. Risk.",
    "Figure 1a, b Risk by arm.", "Figure 1 (A) Risk by arm.", "Figure 1. {{results.n}} people.",
]  # fmt: skip
SENTENCES = [
    "Figure 1 shows it.", "**Figure 1** shows it.", "Figure 1, drawn so, shows it.",
    "Figure 1a shows it.", "Figure 1.2 shows it.", "Figure 1 (left) shows it.",
    "Figure 1 (A) shows it.", "Figure 1's bars show it.", "Figure 1 and Table 2 agree.",
    "Figure 1-3 show it.", "Figure 1\N{EN DASH}3, taken together, show it.",
    "Figure 1 - 3 show it.", "Figure 1\N{EN DASH}S3 show it.", "Figure 1A-C show it.",
    "Figure 1-based estimates differ.", "Figures 1 and 2 agree.", "Table 1. Risk by arm.",
]  # fmt: skip


@pytest.fixture
def bare(project: Path) -> Path:
    for path in (project / "manuscript").rglob("*.md"):
        path.unlink()
    return project


def test_a_legend_however_it_is_typed(bare: Path) -> None:
    assert {typed: legend_under(bare, "\n\n", typed) for typed in LEGENDS} == {
        typed: " ".join(typed.split()) for typed in LEGENDS}  # fmt: skip


def test_a_sentence_that_names_a_figure_is_no_legend(bare: Path) -> None:
    """The reader would be asked whether the figure agrees with a sentence, and never shown the
    caption that prints."""
    assert {typed: legend_under(bare, "\n\n", typed) for typed in SENTENCES} == dict.fromkeys(
        SENTENCES, "Flow")  # fmt: skip


@pytest.mark.parametrize("between", [
    "{width=50%}\n\n", "{#fig:a .wide\nwidth=50%}\n\n", "  \n\n", "\\\n\n", "\n",
    "\n\n<!-- a note -->\n\n"])  # fmt: skip
def test_what_stands_after_the_picture_does_not_hide_its_legend(bare: Path, between: str) -> None:
    assert legend_under(bare, between, "**Figure 1.** Risk.") == "**Figure 1.** Risk."


def test_a_picture_on_another_computer_is_never_looked_for(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Windows gives that computer the user's name and a password's digest when it looks."""
    replaced(project / MAIN, "{{figure.forest}}\n",
             "{{figure.forest}}\n\n![Theirs](//elsewhere/share/a.png)\n\n![Too](%2F%2Felsewhere/b.png)"
             "\n\n![And](file://elsewhere/share/c.png)\n")  # fmt: skip
    looked: list[str] = []
    resolve = Path.resolve

    def watched(path: Path, *rest: Any) -> Path:
        looked.append(path.as_posix())
        return resolve(path, *rest)

    monkeypatch.setattr(Path, "resolve", watched)
    loaded, _ = load_project(project)
    assert legends(loaded) == {}
    assert looked and not [path for path in looked if "elsewhere" in path]


LATEX = r"""\documentclass{article}
\usepackage{graphicx}
\begin{document}
\section{Results}
\begin{figure}
\includegraphics{one}
\caption{The first, at \mg{results.ror.point}.}
\end{figure}
\begin{figure}
\includegraphics{two}\includegraphics{three}
\caption{Both of them.}
\end{figure}
\end{document}
"""


def in_latex(project: Path, text: str) -> dict[str, tuple[str, int]]:
    """The legends of the paper `text`, in LaTeX, beside its pictures one, two and three."""
    folder = project / "manuscript"
    for path in folder.rglob("*.md"):
        path.unlink()
    (folder / "main.tex").write_text(text, "utf-8")
    for name in ("one", "two", "three"):
        (folder / f"{name}.png").write_bytes(b"\x89PNG")
    loaded, _ = load_project(project)
    return {name: (one.text, one.line) for (_folder, name), one in legends(loaded).items()}


def test_a_float_s_caption_is_the_legend_of_the_one_figure_it_holds(project: Path) -> None:
    """Of two figures with one caption, which it is of is not guessed at."""
    assert in_latex(project, LATEX) == {"one": ("The first, at {{results.ror.point}}.", 7)}


@pytest.mark.parametrize("more", [
    r"\includegraphics{lost}", r"\caption*{Of something else.}", r"\caption{A second.}",
    r"\captionof{figure}{Another.}", r"\captionof*{figure}{Another.}",
])  # fmt: skip
def test_a_second_picture_or_caption_leaves_a_float_with_no_legend(
    project: Path, more: str
) -> None:
    """A picture that is not found is one too, and so is a caption that LaTeX does not number."""
    line = r"\includegraphics{one}"
    assert in_latex(project, LATEX.replace(line, line + "\n" + more)) == {}
    assert in_latex(project, LATEX.replace(line, line + " % " + more)) == {
        "one": ("The first, at {{results.ror.point}}.", 7)}  # fmt: skip
