"""`review --json`: where the review panel stands, for a program that shows it.

What it says is what `review` prints, and never its own: each finding `check` gives of the
review is there once, beside the round, the reading or the raised finding it is about; each
reading has its verdict, its counts and its sections as printed; and the sentences several
readers are about are those printed. The one thing more is whether a quote still stands in the
text as it is today.
"""

from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path

import pytest
import yaml
from test_review_places import twin  # noqa: F401
from test_review_quotes import (
    SUPPLEMENT,
    contained,
    file_by_hand,
    hand_findings,
    loaded,
    model_readings,
    quoting,
    seal,
)
from test_review_run import (
    MODEL_A,
    MODEL_B,
    Providers,
    answer,
    configure,
    everything_under,
    providers,  # noqa: F401
    reply_text,
)

from manuscript_guard.cli import main
from manuscript_guard.gates import check_review
from manuscript_guard.gates.review import reading_digest


def _said(root: Path, capsys, *options: str, code: int | None = 0) -> dict:
    """What `review --json` prints: all of it, which `held_json.py` holds to the schema."""
    capsys.readouterr()
    status = main(["review", str(root), "--json", *options])
    said = json.loads(capsys.readouterr().out)
    assert said["ok"] == (status == 0)
    assert code is None or status == code
    return said


def _printed(root: Path, capsys, *options: str) -> str:
    capsys.readouterr()
    main(["review", str(root), *options])
    return capsys.readouterr().out


def _readings(said: dict) -> list[dict]:
    return [reading for one in said["rounds"] for by in one["reviewers"]
            for reading in by["readings"]]  # fmt: skip


def _raised(said: dict) -> dict[str, dict]:
    """By reading and id, for a paper with one round."""
    return {f"{reading['who']} {one['id']}" if len(_readings(said)) > 1 else one["id"]: one
            for reading in _readings(said) for one in reading["raised"]}  # fmt: skip


def _found(said: dict) -> list[dict]:
    """Every finding of the check, wherever it is."""
    parts = [said, *said["rounds"], *_readings(said),
             *(one for reading in _readings(said) for one in reading["raised"]),
             *said["comments"],
             *(one for by in said["comments"] for one in by["raised"])]  # fmt: skip
    return [one for part in parts for one in part["findings"]]


def _codes(part: dict) -> list[str]:
    return [one["code"] for one in part["findings"]]


def _edit(path: Path, change) -> None:
    held = yaml.safe_load(path.read_text(encoding="utf-8"))
    change(held)
    path.write_text(yaml.safe_dump(held, sort_keys=False, allow_unicode=True),
                    encoding="utf-8", newline="\n")  # fmt: skip


def _rewrite(root: Path, old: str, new: str) -> None:
    text = root / "manuscript" / "main.md"
    held = text.read_text(encoding="utf-8")
    assert held.count(old) == 1, old
    text.write_text(held.replace(old, new), encoding="utf-8", newline="\n")


@pytest.fixture
def by_a_model(project: Path, providers: Providers) -> Path:  # noqa: F811
    """One round read by one model, whose findings quote the paper each way there is."""
    return _run(project, providers, MODEL_A)


@pytest.fixture
def by_two_models(project: Path, providers: Providers) -> Path:  # noqa: F811
    return _run(project, providers, MODEL_A, MODEL_B)


def _run(root: Path, providers: Providers, *models: str) -> Path:  # noqa: F811
    shutil.rmtree(root / "review")
    configure(root, *models)
    raised = quoting(root)
    providers.default = lambda request: answer(reply_text("major-revision", raised))
    assert main(["review", str(root), "--run", "--yes"]) == 0
    return root


@pytest.fixture
def by_hand(project: Path) -> Path:
    """One round, read by one person and sealed."""
    shutil.rmtree(project / "review")
    file_by_hand(project, hand_findings(project), "--by", "Ada Example")
    assert seal(project) == 0
    return project


# ------------------------------------------------------------- the same as `review` and `check`


@pytest.mark.parametrize("options", [[], ["--submission"]])
def test_every_finding_of_the_check_is_there_once_and_no_other(
    project: Path, by_two: None, capsys, options: list[str]
) -> None:
    _holds_every_finding(project, capsys, *options)


@pytest.fixture
def by_two(project: Path) -> None:
    """The example's own rounds, with a reading that never came, one that is a note, a co-author's
    comment aside, a major finding nobody answered, and one repeated under one id."""
    _edit(project / "review" / "panel-14.yaml",
          lambda held: held["reviewers"].append({"id": "nobody", "remit": "what no one read"}))
    (project / "review" / "round-14" / "pharmacoepidemiologist.old.yaml").write_text("a note\n")
    last = project / "review" / "round-14" / "pharmacoepidemiologist.yaml"
    twice = {"id": "again", "severity": "major", "finding": "The estimand is not said."}
    _edit(last, lambda held: held.update(findings=[*held.get("findings", []), twice, twice]))


def _holds_every_finding(root: Path, capsys, *options: str) -> dict:
    said = _said(root, capsys, *options, code=None)
    report = check_review(loaded(root), submission="--submission" in options)
    assert said["ok"] == report.ok and said["counts"] == dict(report.counts)
    assert said["submission"] == ("--submission" in options)
    given = sorted((one["code"], one["severity"], one["message"]) for one in _found(said))
    assert given == sorted((one.code, one.severity, str(one.message)) for one in report.findings)
    # Each as `check` gives it, its key among the rest: what is decided of one is found there.
    capsys.readouterr()
    main(["check", str(root), "--json", *options])
    asked = [one for one in json.loads(capsys.readouterr().out)["findings"]
             if one["gate"] == "G11"]  # fmt: skip
    same = ("key", "code", "message", "path", "hint")
    assert sorted([one[name] or "" for name in same] for one in _found(said)) == sorted(
        [one[name] or "" for name in same] for one in asked)
    return said


def test_each_finding_is_beside_what_it_is_about(project: Path, by_two: None, capsys) -> None:
    said = _said(project, capsys)
    last = next(one for one in said["rounds"] if one["round"] == 14)
    assert sorted(_codes(last)) == ["reading-unnamed", "review-missing", "round-not-blinded"]
    assert last["complete"] is False
    assert [(by["id"], by["asked"], len(by["readings"])) for by in last["reviewers"]] == [
        ("pharmacoepidemiologist", [{"reader": None, "filed": True}], 1),
        ("nobody", [{"reader": None, "filed": False}], 0)]  # fmt: skip
    (reading,) = last["reviewers"][0]["readings"]
    assert "reading-altered" in _codes(reading)
    raised = [one for one in reading["raised"] if one["id"] == "again"]
    # Two of one id are two findings, both said, and neither twice.
    assert sum((_codes(one) for one in raised), []) == ["open-major-finding"] * 2
    # An earlier round is history: said so, with the round that took its place.
    first = said["rounds"][0]
    assert first["complete"] and first["outdated"]
    assert {code for reading in _readings({"rounds": [first]}) for code in _codes(reading)} >= {
        "review-stale" if first["superseded_by"] is None else "review-superseded"}


def test_a_round_is_said_superseded_where_the_check_says_so(project: Path, capsys) -> None:
    said = _said(project, capsys)
    *earlier, last = said["rounds"]
    assert last["superseded_by"] is None and last["complete"] and not last["outdated"]
    for one in earlier:
        history = any(finding["code"] == "review-superseded"
                      for finding in _found({"findings": [], "rounds": [one],
                                             "comments": []}))  # fmt: skip
        assert (one["superseded_by"] == last["round"]) == history, one["round"]


def test_what_is_printed_of_a_round_is_in_the_data(by_two_models: Path, capsys) -> None:
    said, printed = _said(by_two_models, capsys), _printed(by_two_models, capsys)
    assert f"manuscript digest: {said['manuscript_sha256']}" in printed
    (one,) = said["rounds"]
    first = one["strictest"]
    assert f"strictest verdict: {first['verdict']} ({first['reviewer']}, {first['reader']})" in (
        printed)
    assert len(_readings(said)) == 8
    for by in one["reviewers"]:
        assert [asked["reader"] for asked in by["asked"]] == [MODEL_A, MODEL_B]
        assert all(asked["filed"] for asked in by["asked"])
        for reading in by["readings"]:
            counts = reading["counts"]
            assert counts == {"raised": 6, "major": 3, "major_open": 3, "anchored": 3,
                              "unanchored": 3}  # fmt: skip
            row = next(line for line in printed.splitlines()
                       if line.split()[:2] == [by["id"], reading["reader"]])  # fmt: skip
            assert row.split()[2] == reading["verdict"] == "major-revision"
            assert "6 findings, 3 major (3 open); 3 anchored, 3 unanchored" in row
            listed = ", ".join(f"{it['label']} {it['raised']}" for it in reading["sections"])
            assert f"quotes in: {listed}" in printed
    shared = one["shared"]
    assert len(shared["places"]) == 3 and shared["alone"] == 0
    for place in shared["places"]:
        assert f"{len(place['readers'])} readers, {place['label']}" in printed
        for by in place["readers"]:
            listed = ", ".join(f"{it['id']} ({it['reviewer']})" for it in by["findings"])
            assert f"{by['who']}: {listed}" in printed
    # In the words the check has for them, whose place is the round's: every reader a model of
    # two companies says nothing of it.
    assert "round-one-provider" not in _codes(one)


def test_a_round_read_by_the_models_of_one_company_says_it(by_a_model: Path, capsys) -> None:
    (one,) = _holds_every_finding(by_a_model, capsys)["rounds"]
    assert _codes(one) == ["round-one-provider"]
    assert {tuple(reading["model"].values()) for reading in _readings({"rounds": [one]})} == {
        ("openai", "model-a")}


def test_a_model_that_passed_figures_it_cannot_see_is_said_of_its_reading(
    project: Path, providers: Providers, capsys  # noqa: F811
) -> None:
    shutil.rmtree(project / "review")
    configure(project, MODEL_A)
    providers.default = lambda request: answer(reply_text("pass", []))
    assert main(["review", str(project), "--run", "--yes"]) == 0
    path = next((project / "review").glob("panel-1.yaml"))
    _edit(path, lambda held: held["reviewers"][0].update(remit="The figures and their legends."))
    said = _holds_every_finding(project, capsys)
    first, *rest = _readings(said)
    assert "figures-not-seen" in _codes(first)
    assert not any("figures-not-seen" in _codes(reading) for reading in rest)


def test_a_reader_that_did_not_answer_is_named(by_two_models: Path, capsys) -> None:
    gone = model_readings(by_two_models)[0]
    gone.unlink()
    said = _holds_every_finding(by_two_models, capsys)
    (one,) = said["rounds"]
    assert not one["complete"] and "reading-missing" in _codes(one)
    absent = [(by["id"], asked["reader"]) for by in one["reviewers"] for asked in by["asked"]
              if not asked["filed"]]  # fmt: skip
    assert len(absent) == 1 and gone.name.startswith(f"{absent[0][0]}.")


# ------------------------------------------------------------------------------- the quotes


def test_what_was_found_of_each_quote_is_told_apart(by_a_model: Path, capsys) -> None:
    for reading in _readings(_said(by_a_model, capsys)):
        given = {one["id"]: one["filed"]["quote"] for one in reading["raised"]}
        assert given == {"r1-01": "found", "r1-02": "found", "r1-03": "not-found",
                         "r1-04": "none", "r1-05": "found", "r1-06": "not-found"}  # fmt: skip
        first = reading["raised"][0]
        (place,) = first["filed"]["places"]
        assert place["file"] == "main.md" and place["label"] == "Results"
        assert first["quote"] == contained(by_a_model)
        # Nothing changed since: what stands today is what stood then, but for the binding as
        # the source writes it, which no model was sent and which stands in the file.
        *rest, last = reading["raised"]
        assert all(one["today"] == one["filed"] for one in rest)
        assert last["today"]["quote"] == "found"
        assert reading["raised"][3]["quote"] is None


def test_a_supplement_s_sentence_is_said_to_be_in_it(by_a_model: Path, capsys) -> None:
    second = _readings(_said(by_a_model, capsys))[0]["raised"][1]
    (place,) = second["today"]["places"]
    assert place["file"].startswith("supplementary/") and place["label"].endswith("(supplement)")
    assert place["sentence"].startswith(SUPPLEMENT)


def test_a_sentence_changed_since_no_longer_stands_and_the_record_s_place_is_kept(
    by_hand: Path, capsys
) -> None:
    before = _raised(_said(by_hand, capsys))
    assert before["h2"]["today"]["quote"] == "found"
    _rewrite(by_hand, "The database contained", "The source held")
    said = _said(by_hand, capsys)
    after = _raised(said)
    # Out of date, and its words are gone from the text; where they stood is still said.
    assert _readings(said)[0]["outdated"] and "review-stale" in _codes(_readings(said)[0])
    assert after["h2"]["filed"] == before["h2"]["filed"]
    assert after["h2"]["today"] == {"quote": "not-found", "places": []}
    # A finding about another sentence still finds it.
    assert after["h4"]["today"] == before["h4"]["today"]
    assert after["h4"]["today"]["quote"] == "found"


def test_a_sentence_moved_is_found_where_it_stands_now(by_hand: Path, capsys) -> None:
    text = by_hand / "manuscript" / "main.md"
    held = text.read_text(encoding="utf-8")
    heading = "# Discussion"
    assert held.count(heading) == 1
    start = held.index("The database contained")
    sentence = held[start:held.index("\n\n", start)]
    moved = held.replace(sentence, "Nothing here.").replace(
        heading, f"{heading}\n\n{sentence}")
    text.write_text(moved, encoding="utf-8", newline="\n")
    second = _raised(_said(by_hand, capsys))["h2"]
    assert [one["section"] for one in second["filed"]["places"]] == ["Results"]
    assert [one["section"] for one in second["today"]["places"]] == ["Discussion"]


def test_a_quote_nobody_looked_for_is_not_said_missing(by_hand: Path, capsys) -> None:
    """A reading that was never sealed has no count of its quotes, and nor has one changed since:
    neither is `not-found`. In the text as it is they are looked for all the same."""
    path = next((by_hand / "review" / "round-9").glob("fresh-reader*.yaml"))
    _edit(path, lambda held: (held.pop("reading_sha256"), held.pop("quotes")))
    raised = _raised(_said(by_hand, capsys))
    assert {name: one["filed"]["quote"] for name, one in raised.items()} == {
        "h1": "not-checked", "h2": "not-checked", "h3": "not-checked", "h4": "not-checked",
        "h5": "not-checked", "h6": "none"}  # fmt: skip
    assert all(one["filed"]["places"] is None for one in raised.values())
    assert {name: one["today"]["quote"] for name, one in raised.items()} == {
        "h1": "found", "h2": "found", "h3": "found", "h4": "found", "h5": "not-found",
        "h6": "none"}  # fmt: skip


def test_a_quote_of_too_few_words_is_not_said_to_be_missing(by_hand: Path, capsys) -> None:
    path = next((by_hand / "review" / "round-9").glob("fresh-reader*.yaml"))

    def short(held: dict) -> None:
        held["findings"][4]["quote"] = "hepatic injury"
        for name in ("quotes", "reading_sha256"):
            held.pop(name)

    _edit(path, short)
    assert seal(by_hand) == 0
    fifth = _raised(_said(by_hand, capsys))["h5"]
    assert fifth["filed"]["quote"] == fifth["today"]["quote"] == "too-short"


def test_a_reading_filed_before_places_were_kept_has_none_known(by_hand: Path, capsys) -> None:
    path = next((by_hand / "review" / "round-9").glob("fresh-reader*.yaml"))

    def older(held: dict) -> None:
        del held["quotes"]["places"]
        held["reading_sha256"] = reading_digest(held)

    _edit(path, older)
    said = _said(by_hand, capsys)
    second = _raised(said)["h2"]
    assert second["filed"] == {"quote": "found", "places": None}
    assert second["today"]["quote"] == "found" and second["today"]["places"]
    assert said["rounds"][0]["shared"]["before"] == 1


def test_where_the_text_cannot_be_printed_it_says_so_and_looks_as_written(
    by_hand: Path, capsys, monkeypatch
) -> None:
    from manuscript_guard.panel import prompt

    def cannot(project: object) -> None:
        raise prompt.PromptError("no value for a binding")

    monkeypatch.setattr(prompt, "gather", cannot)
    said = _said(by_hand, capsys)
    assert "no value for a binding" in said["not_printed"]
    raised = _raised(said)
    # The words as the source writes them are there, and a printed number is not.
    assert raised["h1"]["today"]["quote"] == raised["h4"]["today"]["quote"] == "found"
    assert raised["h2"]["today"]["quote"] == "not-found"


def test_a_paper_whose_results_cannot_be_read_still_has_its_rounds(by_hand: Path, capsys) -> None:
    """`review` prints them, so the data has them too: only what stands today is not known."""
    for path in (by_hand / "results").glob("*.json"):
        path.write_text("{", encoding="utf-8")
    assert main(["review", str(by_hand)]) == 0
    said = _said(by_hand, capsys)
    assert said["not_printed"] and len(_raised(said)) == 6


def test_a_latex_paper_s_quotes_are_found_in_it_as_it_is(
    twin: Path, providers: Providers, capsys  # noqa: F811
) -> None:
    shutil.rmtree(twin / "review")
    configure(twin, MODEL_A)
    raised = [{"severity": "minor", "quote": SUPPLEMENT, "finding": "Move it."},
              {"severity": "comment", "quote": "Discussion", "finding": "Well put."}]  # fmt: skip
    providers.default = lambda request: answer(reply_text("minor-revision", raised))
    assert main(["review", str(twin), "--run", "--yes"]) == 0
    first = _readings(_said(twin, capsys))[0]["raised"]
    assert [one["today"] for one in first] == [one["filed"] for one in first]
    (supplement,), (heading,) = (one["today"]["places"] for one in first)
    assert supplement["file"] == "supplementary/main.tex"
    assert supplement["label"] == "Supplementary methods (supplement)"
    assert heading["heading"] and heading["sentence"] == "Discussion"
    text = twin / "manuscript" / "main.tex"
    held = text.read_text(encoding="utf-8").replace("\\section{Discussion}", "\\section{Limits}")
    text.write_text(held, encoding="utf-8", newline="\n")
    first = _readings(_said(twin, capsys))[0]["raised"]
    # A heading's title is found whatever its length. Gone, it is one word, which is not looked
    # for in a sentence.
    assert [one["today"] for one in first][1] == {"quote": "too-short", "places": []}
    assert first[0]["today"]["quote"] == "found"


# ------------------------------------------------------------------------------ the answers


def test_each_answer_is_there_with_who_gave_it_where_the_record_names_them(
    by_hand: Path, capsys
) -> None:
    path = next((by_hand / "review" / "round-9").glob("fresh-reader*.yaml"))

    def answered(held: dict) -> None:
        first, second, third, *_rest = held["findings"]
        first.update(resolution="The counts are in Table 2.", resolved_on="2026-12-30")
        second.update(overridden="It was counted.", overridden_by="Ada Example")
        third.update(overridden="Not asked for by the journal.")

    _edit(path, answered)
    said = _holds_every_finding(by_hand, capsys)
    raised = _raised(said)
    assert raised["h1"]["answer"] == {
        "resolution": "The counts are in Table 2.", "resolved_on": "2026-12-30",
        "overridden": None, "overridden_by": None}  # fmt: skip
    assert raised["h2"]["answer"]["overridden_by"] == "Ada Example"
    # Nobody's name is not somebody's.
    assert raised["h3"]["answered"] and raised["h3"]["answer"]["overridden_by"] is None
    assert not raised["h4"]["answered"] and raised["h4"]["answer"] is None
    # Of the three major ones, one has no answer, and the check says so of that one alone.
    assert [name for name, one in raised.items() if _codes(one)] == ["h5"]
    assert _readings(said)[0]["counts"]["major_open"] == 1


def test_a_blank_answer_is_none(by_hand: Path, capsys) -> None:
    path = next((by_hand / "review" / "round-9").glob("fresh-reader*.yaml"))
    _edit(path, lambda held: held["findings"][0].update(resolution="  "))
    first = _raised(_said(by_hand, capsys))["h1"]
    assert not first["answered"] and first["answer"] is None
    assert _codes(first) == ["open-major-finding"]


def test_each_record_has_its_path_and_the_digest_of_what_was_read(by_hand: Path, capsys) -> None:
    (reading,) = _readings(_said(by_hand, capsys))
    path = by_hand / reading["file"]
    assert reading["file"].startswith("review/round-9/fresh-reader")
    assert reading["digest"] == hashlib.sha256(path.read_bytes()).hexdigest()
    _edit(path, lambda held: held["findings"][0].update(resolution="Done."))
    (after,) = _readings(_said(by_hand, capsys))
    assert after["digest"] != reading["digest"]


def test_a_record_saved_while_it_is_read_does_not_have_the_digest_it_is_given(
    by_hand: Path, capsys, monkeypatch
) -> None:
    """An answer held to this digest is then refused, which is what it is for."""
    from manuscript_guard import review_told

    path = next((by_hand / "review" / "round-9").glob("fresh-reader*.yaml"))
    read = review_told.read_review

    def saved_just_before(*args: object, **kwargs: object):
        _edit(path, lambda held: held["findings"][0].update(resolution="Done."))
        return read(*args, **kwargs)

    monkeypatch.setattr(review_told, "read_review", saved_just_before)
    (reading,) = _readings(_said(by_hand, capsys))
    assert reading["raised"][0]["answered"]
    assert reading["digest"] != hashlib.sha256(path.read_bytes()).hexdigest()


# ------------------------------------------------------------------------------ the command


def test_with_no_panel_it_says_there_is_none(project: Path, capsys) -> None:
    shutil.rmtree(project / "review")
    said = _said(project, capsys)
    assert said["rounds"] == [] and _codes(said) == ["no-review"]
    assert said["rounds_complete"] == 0 and said["rounds_required"] == 2
    assert _codes(_said(project, capsys, "--submission", code=1)) == ["no-review"]


def test_a_panel_of_another_shape_is_said_not_readable(by_hand: Path, capsys) -> None:
    (panel,) = (by_hand / "review").glob("panel-*.yaml")
    _edit(panel, lambda held: held.pop("reviewers"))
    said = _holds_every_finding(by_hand, capsys)
    (one,) = said["rounds"]
    assert not one["readable"] and not one["complete"]
    assert one["reviewers"] == [] and one["strictest"] is None
    assert one["findings"] and said["ok"] is False


def test_a_record_that_cannot_be_read_prints_nothing_and_says_why(by_hand: Path, capsys) -> None:
    path = next((by_hand / "review" / "round-9").glob("fresh-reader*.yaml"))
    path.write_text("findings: [", encoding="utf-8")
    capsys.readouterr()
    assert main(["review", str(by_hand), "--json"]) == 2
    captured = capsys.readouterr()
    assert captured.out == "" and path.name in captured.err


def test_two_reviewers_of_one_id_say_each_finding_once(by_hand: Path, capsys) -> None:
    (panel,) = (by_hand / "review").glob("panel-*.yaml")
    _edit(panel, lambda held: held["reviewers"].append(dict(held["reviewers"][0])))
    said = _holds_every_finding(by_hand, capsys)
    assert len(said["rounds"][0]["reviewers"]) == 2 and len(_readings(said)) == 2


@pytest.mark.parametrize("one_who_never_came", ["panel-09.yaml", "panel-9.yaml"])
def test_two_panel_files_of_one_number_are_two_rounds(
    by_hand: Path, capsys, one_who_never_came: str
) -> None:
    """Round 1 of the review of #1349: `panel-09.yaml` and `panel-9.yaml` are both round 9, and
    the last stood for both, so that a review nobody filed in the first was said no more, and
    `review --submission` passed. Which of the two has the reviewer more is each way round."""
    record = next((by_hand / "review" / "round-9").glob("fresh-reader*.yaml"))
    _edit(record, lambda held: held.update(findings=[]))
    folder = by_hand / "review"
    shutil.copy(folder / "panel-9.yaml", folder / "panel-09.yaml")
    _edit(folder / one_who_never_came,
          lambda held: held["reviewers"].append({"id": "nobody", "remit": "what no one read"}))
    for options in ([], ["--submission"]):
        said = _holds_every_finding(by_hand, capsys, *options)
        assert "review-missing" in [one["code"] for one in _found(said)]
    assert said["ok"] is False
    assert [(one["round"], one["file"]) for one in said["rounds"]] == [
        (9, "review/panel-09.yaml"), (9, "review/panel-9.yaml")]
    for one in said["rounds"]:
        lacks = one["file"].endswith(one_who_never_came)
        assert one["complete"] is not lacks and ("review-missing" in _codes(one)) is lacks
        assert len(one["reviewers"]) == (2 if lacks else 1)


def test_two_rounds_of_one_number_each_say_what_is_wrong_with_the_record_they_share(
    by_hand: Path, capsys
) -> None:
    """The check says it once for each round. Both beside the first would leave the second with
    an open major finding that looks settled."""
    folder = by_hand / "review"
    _edit(next((folder / "round-9").glob("fresh-reader*.yaml")),
          lambda held: held.update(verdict="pass"))  # changed after it was sealed
    shutil.copy(folder / "panel-9.yaml", folder / "panel-09.yaml")
    first, second = _readings(_holds_every_finding(by_hand, capsys))
    assert first["file"] == second["file"]
    assert _codes(first) == _codes(second) and "reading-altered" in _codes(first)
    beside = [[_codes(one) for one in reading["raised"]] for reading in (first, second)]
    assert beside[0] == beside[1] and beside[0][0] == ["open-major-finding"]


@pytest.mark.parametrize("number", ["0", "-1"])
def test_a_round_has_the_number_its_file_has(by_hand: Path, capsys, number: str) -> None:
    folder = by_hand / "review"
    (folder / "panel-9.yaml").rename(folder / f"panel-{number}.yaml")
    (folder / "round-9").rename(folder / f"round-{number}")
    (one,) = _holds_every_finding(by_hand, capsys)["rounds"]
    assert one["round"] == int(number) and len(one["reviewers"][0]["readings"]) == 1


def test_an_open_major_finding_is_beside_itself_and_not_another_of_its_id(
    by_hand: Path, capsys
) -> None:
    path = next((by_hand / "review" / "round-9").glob("fresh-reader*.yaml"))
    _edit(path, lambda held: held["findings"][4].update(id="h2"))
    (reading,) = _readings(_holds_every_finding(by_hand, capsys))
    second, fifth = reading["raised"][1], reading["raised"][4]
    assert (second["id"], second["severity"]) == ("h2", "minor") and _codes(second) == []
    assert (fifth["id"], fifth["severity"]) == ("h2", "major")
    assert _codes(fifth) == ["open-major-finding"]


@pytest.mark.parametrize(("id_", "filed", "today"), [
    ("h5", "not-checked", "not-found"),  # its words are in no file
    ("h6", "none", "none"),  # it quotes nothing
    ("h3", "not-checked", "found"),  # a heading, which stands elsewhere than h2's words
])  # fmt: skip
def test_what_was_found_of_two_findings_of_one_id_is_said_of_neither(
    project: Path, capsys, id_: str, filed: str, today: str
) -> None:
    """The review of #1349: a record keeps what was found of a quote by its finding's id, so of
    two that share one it does not say which. The one whose words were not in the paper was told
    as found, with the place of the other."""
    shutil.rmtree(project / "review")
    findings = yaml.safe_load(hand_findings(project))
    findings[int(id_[1:]) - 1]["id"] = "h2"
    file_by_hand(project, yaml.safe_dump(findings, allow_unicode=True), "--by", "Ada Example")
    assert seal(project) == 0
    (reading,) = _readings(_holds_every_finding(project, capsys))
    pair = [one for one in reading["raised"] if one["id"] == "h2"]
    assert len(pair) == 2
    second = next(one for one in pair if one["finding"] == "Say what was counted.")
    other = next(one for one in pair if one is not second)
    assert (second["filed"]["quote"], second["today"]["quote"]) == ("not-checked", "found")
    assert (other["filed"]["quote"], other["today"]["quote"]) == (filed, today)
    assert second["filed"]["places"] is None and other["filed"]["places"] is None
    # What stands today is looked for by the finding's place, and is each one's own.
    assert second["today"]["places"] and second["today"]["places"] != other["today"]["places"]
    # The findings with an id of their own are said as they were.
    first = next(one for one in reading["raised"] if one["id"] == "h1")
    assert first["filed"]["quote"] == "found" and first["filed"]["places"]


def test_two_readers_filed_under_one_name_are_answered_by_one_reading_once(
    project: Path, capsys
) -> None:
    shutil.rmtree(project / "review")
    file_by_hand(project, hand_findings(project), "--reading", "Dr. Tanaka")
    _edit(project / "review" / "panel-9.yaml",
          lambda held: held["reviewers"][0]["readers"].append("Dr Tanaka"))
    (one,) = _holds_every_finding(project, capsys)["rounds"]
    assert not one["complete"] and "duplicate-reader" in _codes(one)
    assert one["reviewers"][0]["asked"] == [
        {"reader": "Dr. Tanaka", "filed": True}, {"reader": "Dr Tanaka", "filed": False}]


def test_it_writes_nothing_and_sends_nothing(
    by_two_models: Path, providers: Providers, capsys  # noqa: F811
) -> None:
    sent, before = len(providers.requests), everything_under(by_two_models)
    _said(by_two_models, capsys)
    assert len(providers.requests) == sent and everything_under(by_two_models) == before
