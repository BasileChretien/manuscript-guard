"""A number is cut from the Chinese, Japanese or Korean characters beside it, and from the
full-width marks, in `audit` and in `check` (`text/east_asian.py`).

These languages put no space between words, and what stood between two spaces was read as one
number: "在120名参与者中，46名好转，比值比为1.82（95%" was one line of the audit's report, "not
found in any output", with four right numbers in it. With 47 for 46 the report was the same, word
for word. Every sentence here is invented.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from manuscript_guard.audit import AuditReport, _numbers_in, audit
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


# ------------------------------------------- what else reads a number (round 1 of #1373)


def against(folder: Path, paper: str, outputs: str, name: str = "results.csv") -> AuditReport:
    (folder / "paper.md").write_text(f"# Results\n\n{paper}\n", encoding="utf-8")
    (folder / name).write_text(outputs, encoding="utf-8")
    return audit([folder / "paper.md"], [folder / name])


@pytest.mark.parametrize(("sentence", "whole"), [
    ("共纳入46万名患者。", "46万"),
    ("46万人が参加した。", "46万"),
    ("46만 명이 참여하였다.", "46만"),
    ("全国１２０万例。", "１２０万"),
    ("約1.2億円であった。", "1.2億"),
    ("3百万人、5千例、3割の患者", "3百万"),
    ("3万5千名が参加した。", "3万5千"),
    ("3천 명과 2억 명", "3천"),
    ("每10万人年有3例", "10万"),
    ("8成患者好转", "8成"),
])  # fmt: skip
def test_a_number_is_not_cut_from_the_character_that_multiplies_it(
    tmp_path: Path, sentence: str, whole: str
) -> None:
    """46万 is 460,000: cut from it, 46 was found in the outputs, and `bind` could write the 46
    of the analysis in its place."""
    assert numbers(sentence)[0] == whole
    report = against(tmp_path, sentence, "a,b,c\n46,120,1.2\n3,5,35000\n10,8,2\n")
    assert whole in [one.text for one in report.unmatched]
    assert unbound(sentence)[0] == whole


@pytest.mark.parametrize(("sentence", "read"), [
    ("体重5千克、身長1.7千米、13千帕", ["5", "1.7", "13"]),
    ("下降了5百分点", ["5"]),
    ("1:1割付、2成分、46成人", ["1:1", "2", "46"]),
    ("SGLT2억제제와 COX-2억제제", ["SGLT2", "COX-2"]),
    ("5兆赫", ["5"]),
    ("43千道尔顿、120千电子伏、5千碱基、1800千卡路里", ["43", "120", "5", "1800"]),
    ("43千道爾頓、120千電子伏特、128千字节、128千字節", ["43", "120", "128", "128"]),
    ("6兆电子伏、370兆贝可、5兆道尔顿、512兆字节", ["6", "370", "5", "512"]),
    ("3成骨细胞、3成对、3成像", ["3", "3", "3"]),
    ("1:1割当、2할당", ["1:1", "2"]),
])  # fmt: skip
def test_a_character_that_opens_another_word_multiplies_nothing(
    sentence: str, read: list[str]
) -> None:
    assert numbers(sentence) == read


@pytest.mark.parametrize(("sentence", "read"), [
    ("题库共3千道题，每篇约5千字。", ["3千", "5千"]),
    ("共發放5千字的說明，抽取2千道", ["5千", "2千"]),
    ("打了5千电话，投资3兆電力", ["5千", "3兆"]),
    ("每年3兆字、3兆道", ["3兆", "3兆"]),
])  # fmt: skip
def test_a_unit_s_first_character_counts_other_things_too(
    tmp_path: Path, sentence: str, read: list[str]
) -> None:
    """道 opens 道尔顿 and counts questions, 字 opens 字节 and counts characters: 3千道题 is 3,000
    questions, and was found in outputs that hold 3."""
    assert numbers(sentence) == read
    report = against(tmp_path, sentence, "a,b,c\n3,5,2\n")
    assert ([one.text for one in report.unmatched], report.matched) == (read, [])


@pytest.mark.parametrize(("sentence", "name"), [
    ("小鼠L929成纤维细胞", "L929"),
    ("CA125만 상승", "CA125"),
    ("CD133만 양성", "CD133"),
    ("CD34만 양성", "CD34"),
    ("NCT1234만", "NCT1234"),
    ("COVID-19만 포함", "COVID-19"),
    ("CA19-9만 상승", "CA19-9"),
    ("PM2.5만 측정", "PM2.5"),
    ("IL-6만", "IL-6"),
])  # fmt: skip
def test_the_digits_of_a_name_are_multiplied_by_nothing(sentence: str, name: str) -> None:
    """"L929成纤维细胞" was "L929成", no name, and was named."""
    assert numbers(sentence) == [name]


@pytest.mark.parametrize("sentence", [
    "约3成的患者", "3成以上", "3成左右", "3成多", "3成患者", "占3成。", "（3成）", "3成", "3成5",
])  # fmt: skip
def test_a_tenth_is_known_by_what_follows_it(sentence: str) -> None:
    assert numbers(sentence)[0].startswith("3成")


def test_a_multiplied_number_is_found_where_the_outputs_print_it_so(tmp_path: Path) -> None:
    assert against(tmp_path, "共纳入46万名患者。", "共46万例\n", "log.txt").unmatched == []
    assert _numbers_in("共46万例，3万5千名") == {"46万", "3万5千"}


@pytest.mark.parametrize(("log", "held"), [
    ("分别为12，15，18例", {"12", "15", "18"}),
    ("n=120，46例好转", {"120", "46"}),
    ("１２，１５，１８例", {"12", "15", "18"}),
    ("共１，２０４例", {"1204"}),
    ("差值为－0.51，（-0.12）；１．８２", {"-0.51", "-0.12", "1.82"}),
    ("比值比1.82（1.10～3.01）", {"1.82", "1.1", "3.01"}),
])  # fmt: skip
def test_a_list_in_the_outputs_is_the_numbers_of_the_list(log: str, held: set[str]) -> None:
    """The comma between two clauses was made a comma of thousands: 12，15，18 was 121518."""
    assert _numbers_in(log) == held


def test_an_english_paper_is_held_to_a_chinese_log(tmp_path: Path) -> None:
    said = "The groups had 12, 15 and 18 patients."
    assert against(tmp_path, said, "分别为12，15，18例\n", "log.txt").unmatched == []


@pytest.mark.parametrize(("term", "sentence", "left"), [
    ("2型糖尿病", "患者为（2型糖尿病）的成人。", []),
    ("2型糖尿病", "2型糖尿病患者接受了治疗。", []),
    ("2型糖尿病", "成人为2型糖尿病。", []),
    ("2型糖尿病", "２型糖尿病の患者", []),
    ("제2형", "제2형 당뇨병 환자를 포함하였다.", []),
    ("第2次随访", "在第2次随访时", []),
    ("CO2分压", "测定CO~2~分压。", []),
    ("白介素-6", "血清白介素-6水平", []),
    ("2型3期", "2型3期患者", []),
    ("100名", "１～１００名、１～９名", ["１", "１", "９"]),
    # And nothing beside it, nor a longer number that ends or starts as it does.
    ("2型糖尿病", "2型糖尿病120例", ["120"]),
    ("2型糖尿病", "12型糖尿病", ["12"]),
    ("2型糖尿病", "2型肝炎", ["2"]),
    ("2型糖尿病", "1-2型糖尿病", ["1-2"]),
    ("第2", "第20次", ["20"]),
    ("nt-9x水平", "测定NT-9X水平46例", ["46"]),
])  # fmt: skip
def test_a_term_the_project_declares_is_known(term: str, sentence: str, left: list[str]) -> None:
    classifier = Classifier.load((), (term,))
    scan = classifier.scan(sentence)
    judged = [(atom.text, classifier.classify(atom, ("Results",), scan))
              for atom in find_atoms(sentence, mask(sentence))]  # fmt: skip
    assert [text for text, verdict in judged if verdict.kind == UNCLASSIFIED] == left
    # Said to be the project's own word, as any declared term's is.
    known = [verdict for _text, verdict in judged if verdict.kind != UNCLASSIFIED]
    assert all(classifier.is_project_exemption(verdict) for verdict in known)


def test_a_name_the_reader_gives_the_audit_is_known(tmp_path: Path) -> None:
    paper, outputs = tmp_path / "paper.md", tmp_path / "results.csv"
    paper.write_text("# Results\n\n제2형 환자 46명, 제3형 9명\n", encoding="utf-8")
    outputs.write_text("n\n46\n", encoding="utf-8")
    report = audit([paper], [outputs], known=("제2형",))
    assert [one.text for one in report.names] == ["2"]
    assert [one.text for one in report.unmatched] == ["3", "9"]


@pytest.mark.parametrize(("sentence", "read"), [
    ("差值为-0.51。", ["-0.51"]),
    ("差值为0.51。", ["0.51"]),
    ("共１２０例，比值比为１．８２。", ["120", "1.82"]),
    ("分别为12，15，18例", ["12", "15", "18"]),
    ("共46万名", ["46万"]),
])  # fmt: skip
def test_the_abstract_reads_the_numbers_the_audit_does(sentence: str, read: list[str]) -> None:
    from manuscript_guard.auditing.abstract import _numbers

    assert _numbers(sentence) == read


@pytest.mark.parametrize(("abstract", "named"), [
    ("共120例，两组差值为-0.51，PD-L1表达为46万。", []),
    ("共１２０例，两组差值为－0.51，结论明确。", []),
    ("共120例，两组差值为0.51，结论明确。", ["0.51"]),
    ("共121例，两组差值为-0.51，结论明确。", ["121"]),
    ("共120例，两组差值为-0.51，表达为46。", ["46"]),
])  # fmt: skip
def test_the_abstract_is_held_to_the_numbers_of_the_results(
    tmp_path: Path, capsys, abstract: str, named: list[str]
) -> None:
    from manuscript_guard.cli import main

    paper, outputs = tmp_path / "paper.md", tmp_path / "results.csv"
    results = "共120例。差值为-0.51。检测PD-L1表达46万次。"
    paper.write_text(f"# 研究\n\n## Abstract\n\n{abstract}\n\n## Results\n\n{results}\n",
                     encoding="utf-8")  # fmt: skip
    outputs.write_text("n,d\n120,-0.51\n", encoding="utf-8")
    main(["audit", str(paper), "--against", str(outputs), "--json"])
    said = json.loads(capsys.readouterr().out)["findings"]
    missing = [one["message"].split()[0] for one in said if one["code"] == "abstract-not-found"]
    assert missing == named


@pytest.mark.parametrize(("drawn", "declared", "left"), [
    ("2019年", "2019年", []),
    ("2019年", "2019", []),
    ("２０１９年", "2019年", []),
    ("（2019年）", "2019年", []),
    ("2019年1月", "2019年1月", []),
    ("2019年度", "2019年", ["2019"]),
    ("2019", "2019年", ["2019"]),
    ("第1–3期", "第1-3期", []),
    # With its last bracket or mark, or without, and a footnote's mark after it.
    *((label, label, []) for label in (
        "对照组（n=60）", "对照组（60例）", "（60例）", "60例，", "第3周：", "对照组(n=60)")),
    ("对照组（60例）*", "对照组（60例）", []),
    ("（60例）", "60例", []),
    ("（60例）", "（61例）", ["60"]),
    ("对照组（60例）", "对照组（60", ["60"]),
])  # fmt: skip
def test_a_figure_s_label_declared_as_it_is_drawn_is_bound(
    drawn: str, declared: str, left: list[str]
) -> None:
    from manuscript_guard.gates.figures import _allowed_ticks, _unbound

    text = f"Reports\n{drawn}\n"
    found = _unbound(find_atoms(text, text), text, set(), _allowed_ticks([declared]),
                     Classifier.load(), None)  # fmt: skip
    assert [atom.text for atom in found] == left


def test_a_figure_draws_a_result_with_its_counter() -> None:
    from manuscript_guard.gates.figures import _allowed, _unbound

    text = "46例\n47例\n"
    found = _unbound(find_atoms(text, text), text, _allowed(["46例"]), frozenset(),
                     Classifier.load(), None)  # fmt: skip
    assert [atom.text for atom in found] == ["47"]


def test_a_table_s_cell_is_a_value_published_with_its_counter() -> None:
    from manuscript_guard.tables import problems_in

    table = {"caption": "患者", "columns": ["项目", "结果"],
             "rows": [["例数", "46例"], ["日期", "2019年1月"], ["人数", "47例"]]}  # fmt: skip
    said = problems_in("t", table, {"46例", "2019年1月"}, Classifier.load())
    assert [(one.text, one.code) for one in said] == [("47例", "unemitted-table-number")]


@pytest.mark.parametrize(("cell", "codes"), [
    ("46例（38.3%）", []),
    ("46例（38.3%）*", []),
    ("**46例（38.3%）**", []),
    ("（46例）", []),
    ("47例（38.3%）", ["typed-composite-cell"]),
    ("46例（38.4%）", ["typed-composite-cell"]),
    ("（47例）", ["unemitted-table-number"]),
])  # fmt: skip
def test_a_cell_that_ends_in_a_full_width_bracket_is_the_value_published(
    cell: str, codes: list[str]
) -> None:
    from manuscript_guard.tables import problems_in

    table = {"columns": ["项目", "结果"], "rows": [["例数", cell]]}
    said = problems_in("t", table, {"46例（38.3%）", "（46例）"}, Classifier.load())
    assert [one.code for one in said] == codes


# ---------------------------------------------------------------------- limits, as written


def test_what_multiplies_a_number_is_not_worked_out(tmp_path: Path) -> None:
    """Known gaps ("The gates read English text")."""
    held = "n,m\n460000,46\n"
    assert [one.text for one in against(tmp_path, "共46万名", held).unmatched] == ["46万"]
    assert against(tmp_path, "共 46 万名", held).unmatched == []
    assert against(tmp_path, "There were 46 thousand.", held).unmatched == []
    assert [one.text for one in against(tmp_path, "46만 호전되었다.", held).unmatched] == ["46만"]


@pytest.mark.parametrize(("sentence", "named"), [
    ("在表3位患者中", []),
    ("结果列于表1", ["1"]),
    ("90%的置信区间覆盖了真值", []),
])  # fmt: skip
def test_where_the_two_rules_are_wrong(sentence: str, named: list[str]) -> None:
    """Known gaps ("The gates read English text")."""
    assert unbound(sentence) == named


def test_a_range_and_a_letter_before_a_multiplied_number(tmp_path: Path) -> None:
    """Known gaps ("The gates read English text")."""
    assert numbers("10～20万人") == ["10", "20万"]
    assert numbers("12-15万例") == ["12-15万"]
    said = against(tmp_path, "共12-15万例", "共12-15万例\n", "log.txt").unmatched
    assert [one.text for one in said] == ["12-15万"]
    assert numbers("RMB50万元，PLT5万") == ["RMB50", "PLT5"]
    assert unbound("费用为RMB50万元") == []
    assert against(tmp_path, "费用为RMB50万元", "a\n7\n").unmatched == []


def test_the_words_a_multiplier_opens_are_a_list(tmp_path: Path) -> None:
    """Known gaps ("The gates read English text")."""
    said = against(tmp_path, "放射源为5千居里，有6成学生参加，费用8千克朗", "a,b,c\n5,6,8\n")
    assert [one.text for one in said.unmatched] == ["5千"]
    assert [one.text for one in said.matched] == ["6", "8"]


def test_a_list_in_full_width_digits_is_one_number() -> None:
    """Known gaps ("The gates read English text")."""
    assert numbers("１２０，１３５，１５０例") == ["１２０，１３５，１５０"]
    assert _numbers_in("１２０，１３５，１５０例") == {"120135150"}


def test_marks_typed_another_way_are_not_read(tmp_path: Path) -> None:
    """Known gaps ("The gates read English text")."""
    assert numbers("共1，234例") == ["1", "234"]
    assert against(tmp_path, "差はー0.51であった。", "d\n0.51\n").unmatched == []
    said = against(tmp_path, "改善率は61.2 ％であった。", "share\n0.612\n")
    assert [one.text for one in said.unmatched] == ["61.2"]
