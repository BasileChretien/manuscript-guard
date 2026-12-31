"""A number is cut from the Chinese, Japanese or Korean characters beside it, and from the
full-width marks, in `audit` and in `check` (`text/east_asian.py`).

These languages put no space between words, and what stood between two spaces was read as one
number: "在120名参与者中，46名好转，比值比为1.82（95%" was one line of the audit's report, "not
found in any output", with four right numbers in it. With 47 for 46 the report was the same, word
for word. Every sentence here is invented.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from manuscript_guard.audit import AuditReport, audit
from manuscript_guard.classify import UNCLASSIFIED, Classifier
from manuscript_guard.text import east_asian
from manuscript_guard.text.masking import mask
from manuscript_guard.text.tokens import find_atoms

OUTPUTS = (
    "group,n,improved,percent,or,low,high,p,difference,sd\n"
    "all,120,46,38.3,1.82,1.10,3.01,0.03,-0.51,0.12\n"
)

ENGLISH = "Among 120 participants, 46 improved; the odds ratio was 1.82 (95% CI 1.10-3.01)."
#: The sentence of `ENGLISH`, in each language and each way it is typed.
SAID = {
    "chinese": "在120名参与者中，46名好转，比值比为1.82（95% CI 1.10–3.01）。",
    "chinese, its own words for the interval":
        "在120名参与者中，46名好转，比值比为1.82（95%置信区间：1.10～3.01）。",
    "chinese in Taiwan's characters":
        "在120名參與者中，46名好轉，勝算比為1.82（95%信賴區間1.10–3.01）。",
    "japanese": "参加者120名のうち46名が改善し、オッズ比は1.82（95% CI 1.10–3.01）だった。",
    "japanese, its own words for the interval":
        "参加者120名のうち46名が改善し、オッズ比は1.82（95％信頼区間1.10〜3.01）であった。",
    "korean": "참가자 120명 중 46명이 호전되었고 오즈비는 1.82 (95% 신뢰구간 1.10–3.01)였다.",
    "full-width digits":
        "共１２０例，其中４６例好转，比值比为１．８２（９５％ＣＩ：１．１０～３．０１）。",
    "spaces round the numbers":
        "在 120 名参与者中， 46 名好转，比值比为 1.82 （95% CI 1.10–3.01）。",
}  # fmt: skip


def audited(folder: Path, sentence: str) -> AuditReport:
    paper, outputs = folder / "paper.md", folder / "results.csv"
    paper.write_text(f"# Results\n\n{sentence}\n", encoding="utf-8")
    outputs.write_text(OUTPUTS, encoding="utf-8")
    return audit([paper], [outputs])


def numbers(text: str) -> list[str]:
    return [atom.text for atom in find_atoms(text, mask(text))]


def unbound(sentence: str) -> list[str]:
    """The numbers of a sentence of the Results that G2 names."""
    classifier = Classifier.load()
    scan = classifier.scan(sentence)
    return [atom.text for atom in find_atoms(sentence, mask(sentence))
            if classifier.classify(atom, ("Results",), scan).kind == UNCLASSIFIED]  # fmt: skip


@pytest.mark.parametrize("sentence", [ENGLISH, *SAID.values()], ids=["english", *SAID])
def test_every_right_number_is_found_in_the_outputs(tmp_path: Path, sentence: str) -> None:
    report = audited(tmp_path, sentence)
    assert [one.text for one in report.unmatched] == []
    assert len(report.matched) >= 4 and report.classified == 1  # the 95 of the interval


@pytest.mark.parametrize("name", SAID)
def test_the_wrong_number_alone_is_named(tmp_path: Path, name: str) -> None:
    wrong = SAID[name].replace("46", "47").replace("４６", "４７")
    assert wrong != SAID[name]
    report = audited(tmp_path, wrong)
    assert [one.text for one in report.unmatched] == ["４７" if "４７" in wrong else "47"]
    assert report.unmatched[0].line == 3


@pytest.mark.parametrize(
    ("sentence", "read"),
    [
        ("差值为-0.51，标准差为0.12。", ["-0.51", "0.12"]),
        ("差值为－0.51。", ["－0.51"]),
        ("46名（38.3%）好转，P=0.03。", ["46", "38.3%", "P=0.03"]),
        ("46名（38.3％）が改善した（P＝0.03）。", ["46", "38.3％", "0.03"]),
        ("**46**名好转，*P*=0.03。", ["46", "P*=0.03"]),
        ("「120」名、『46』名、【38.3】、《1.82》", ["120", "46", "38.3", "1.82"]),
        ("給与量は10㎎、体表面積は1.82㎡", ["10", "1.82"]),
        ("환자 120명 중 46명", ["120", "46"]),
        ("人々46名、個々3件", ["46", "3"]),
        # A name is still a name, and one with no digit is no number.
        ("CYP3A4阻害薬とIL-6、HbA1cを測定した。", ["CYP3A4", "IL-6", "HbA1c"]),
        # Not cut: a number's own marks, whichever width they are typed in.
        ("１，２０４例", ["１，２０４"]),
        ("共1,204例", ["1,204"]),
        # An enumeration's comma is no thousands separator.
        ("分别为12，15，18例", ["12", "15", "18"]),
    ],
)  # fmt: skip
def test_a_number_is_cut_from_what_stands_beside_it(sentence: str, read: list[str]) -> None:
    assert numbers(sentence) == read


@pytest.mark.parametrize("typed", ["－0.51", "-0.51", "−0.51", "－０．５１"])
def test_a_sign_typed_full_width_is_the_sign(tmp_path: Path, typed: str) -> None:
    """-0.51 is in the outputs and 0.51 is not: neither is taken for the other."""
    assert audited(tmp_path, f"差值为{typed}。").unmatched == []
    assert len(audited(tmp_path, "差值为0.51。").unmatched) == 1


def test_a_percentage_typed_full_width_is_one(tmp_path: Path) -> None:
    (tmp_path / "of").mkdir()
    paper, outputs = tmp_path / "of" / "paper.md", tmp_path / "of" / "results.csv"
    paper.write_text("改善率は61.2％であった。\n", encoding="utf-8")
    outputs.write_text("share\n0.612\n", encoding="utf-8")
    report = audit([paper], [outputs])
    assert report.unmatched == [] and len(report.as_percentage) == 1


def test_a_number_of_the_outputs_is_cut_from_them_too(tmp_path: Path) -> None:
    paper, outputs = tmp_path / "paper.md", tmp_path / "log.txt"
    paper.write_text("The difference was -0.51 in 120 patients.\n", encoding="utf-8")
    outputs.write_text("共１２０例，差值为-0.51。\n", encoding="utf-8")
    assert audit([paper], [outputs]).unmatched == []


@pytest.mark.parametrize(
    ("sentence", "left"),
    [
        # What an English rule sets aside is set aside against these characters too: `\b` sees
        # no edge between a Han character and a letter or a digit.
        ("参加者の95% CIを示す。", []),
        ("比值比的95%CI见正文。", []),
        ("见Table 2。", []),
        ("95%的置信区间", []),
        ("95％信頼区間、95%신뢰 구간、99%可信区间", []),
        ("90%置信水平", []),
        # The share of anything else is a result.
        ("95%的患者好转", ["95%"]),
        ("95％の患者で信頼区間を求めた", ["95％"]),
        ("38%置信区间", ["38%"]),
        # A pointer to a table or a figure.
        ("结果见表1。", []),
        ("如图2A所示", []),
        ("表1和表2", []),
        ("結果を表3に示す（図1）。", []),
        ("표 1과 그림 2에 제시하였다", []),
        ("附表3", []),
        # The same character in another word: a count.
        ("代表3个中心", ["3"]),
        ("发表12篇论文", ["12"]),
        ("発表3件", ["3"]),
        ("목표 10명", ["10"]),
        ("企图2次", ["2"]),
        ("意图3人", ["3"]),
        ("在表3名患者中", ["3"]),
        ("见表1，46名好转", ["46"]),
        ("表1的38.3%", ["38.3%"]),
        ("表120例", ["120"]),
        ("表1.82", ["1.82"]),
    ],
)
def test_what_is_set_aside_in_check(sentence: str, left: list[str]) -> None:
    assert unbound(sentence) == left


def test_a_threshold_is_one_in_the_methods_alone() -> None:
    classifier = Classifier.load()
    said = ("以P<0.05为差异有统计学意义。", "P＜０．０５を有意とした。", "IC＞0が基準である。")
    for sentence in said:
        (atom,) = find_atoms(sentence, mask(sentence))
        assert classifier.classify(atom, ("Methods",)).accepted, sentence
        assert not classifier.classify(atom, ("Results",)).accepted, sentence


@pytest.mark.parametrize(
    ("sentence", "named"),
    [
        ("不良反应均为3级。", ["3"]),
        ("第2次随访", ["2"]),
        ("2019年1月至2020年12月", ["2019", "1", "2020", "12"]),
        ("## 2.1 研究对象", ["2.1"]),
        ("图1～3", ["3"]),
    ],
)
def test_of_a_number_s_words_only_a_level_and_a_pointer_are_known(
    sentence: str, named: list[str]
) -> None:
    """Known gaps ("The gates read English text"): in English a grade and a numbered heading
    are set aside."""
    assert unbound(sentence) == named


@pytest.mark.parametrize(("sentence", "whole"), [
    ("好转（OR=1.82(95% CI 1.10-3.01)）。", "OR=1.82(95%"),
    ("오즈비는 1.82(95% 신뢰구간 1.10-3.01)였다.", "1.82(95%"),
    ("OR为1.82,95%CI:1.10-3.01。", "1.82,95%CI:1.10-3.01"),
    ("신뢰구간은 1.10~3.01이었다.", "1.10~3.01"),
    ("The odds ratio was 1.82(95% CI 1.10-3.01).", "1.82(95%"),
    ("The interval was 1.10~3.01.", "1.10~3.01"),
])  # fmt: skip
def test_a_plain_mark_closed_up_to_a_number_does_not_end_it(
    tmp_path: Path, sentence: str, whole: str
) -> None:
    """Known gaps: in every language, English among them, the bracket, the comma, the colon and
    the tilde of a plain keyboard with no space at them leave two numbers one."""
    assert whole in [one.text for one in audited(tmp_path, sentence).unmatched]


@pytest.mark.parametrize("typed", ["3.84", "３．８４"])
def test_bind_replaces_the_number_and_nothing_beside_it(project: Path, typed: str) -> None:
    from manuscript_guard.binding import apply, routes, select, unbound
    from manuscript_guard.contracts import load_namespace, load_project
    from manuscript_guard.text_files import TextFiles

    main = project / "manuscript" / "main.md"
    text = main.read_text(encoding="utf-8")
    main.write_text(f"{text}\n比值比为{typed}（表1），另有4171名。\n", encoding="utf-8")
    loaded = load_project(project)[0]
    found, unknown = unbound(loaded, load_namespace(loaded)[0])
    assert (found.text, found.certain, unknown.text) == (typed, "results.ror.point", "4171")
    # What it says to write in the script is a number to Python.
    assert 'em.value("<key>", 3.84)' in " ".join(routes(found))
    applied, _left = apply(select([found], [], project), TextFiles.of(loaded))
    assert len(applied) == 1
    said = main.read_text(encoding="utf-8")
    assert said.endswith("比值比为{{results.ror.point}}（表1），另有4171名。\n")


def test_no_rule_joins_what_a_character_stands_between() -> None:
    """The characters are an edge to the English rules, not a gap: read as spaces, "grade为3"
    was the label "grade 3"."""
    assert unbound("grade为3") == ["3"]
    assert unbound("Table中3例") == ["3"]


def test_a_project_s_own_rule_reads_the_text_as_it_is_written() -> None:
    """A pattern of `conventions:` in paper.yaml may name these characters."""
    classifier = Classifier.load(({"id": "visit", "why": "a visit", "pattern": r"第\d次随访"},))
    text = "第3次随访时46名好转"
    scan = classifier.scan(text)
    judged = {atom.text: classifier.classify(atom, None, scan).rule
              for atom in find_atoms(text, mask(text))}  # fmt: skip
    assert judged == {"3": "project:visit", "46": None}


@pytest.mark.parametrize("text", [ENGLISH, "Café at 5 µg/m³, n=12, ½ of 3–4 “x” … —", ""])
def test_a_text_with_none_of_these_characters_is_read_as_it_is(text: str) -> None:
    assert not east_asian.holds(text)
    assert east_asian.apart(text) is text and east_asian.folded(text) is text


@pytest.mark.parametrize("sentence", SAID.values(), ids=SAID)
def test_each_view_keeps_every_character_in_its_place(sentence: str) -> None:
    for view in (east_asian.apart(sentence), east_asian.folded(sentence)):
        assert len(view) == len(sentence)
        assert all(new == old for new, old in zip(view, sentence, strict=True) if old.isascii())
