"""The README's videos, which `media/video/readme-media.mjs` makes: each is shown with a still for
a reader who turns motion off, and is small enough for a front page. The first shows an agent
session as the plugin's hooks and `check` see it: each line they say in it is what they print on
the worked example. The tour of the stages shows the tool as it is: its stages are those of
docs/features.yaml, its commands parse, and each line it shows of a file is a line of the worked
example, of the README or of what a command writes."""

from __future__ import annotations

import importlib.util
import json
import re
import shlex
import shutil
import tempfile
from pathlib import Path

import pytest
import yaml

from manuscript_guard.cli import build_parser, main
from manuscript_guard.hooks import dispatch

REPO = Path(__file__).resolve().parents[1]
README = REPO / "README.md"
VIDEO = REPO / "media" / "video"
SHOWN = REPO / "docs" / "img" / "video"
EXAMPLE = REPO / "example"
#: A front page loads every picture on it, so each video is held under a mebibyte, and the
#: four together under two.
MOST = 1024 * 1024
MOST_IN_ALL = 2 * 1024 * 1024
#: The README's column, as readme-media.mjs encodes them.
WIDTH = 860
#: The still of the first video is the picture tools/readme_figures.py draws of the same two runs
#: of `check`; the others are a frame of their own video.
STILLS = {"agent": ("docs/img/demo-dark.svg", "docs/img/demo-light.svg")}
#: The commands of the tour that are not manuscript-guard's.
OTHER_COMMANDS = {("pip", "install", "manuscript-guard"), ("cd", "my-paper")}

needs_pandoc = pytest.mark.skipif(shutil.which("pandoc") is None, reason="pandoc is not installed")


def text_of(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def pictures() -> dict[str, str]:
    """Each video the README shows, by its name, with the `<picture>` that shows it."""
    found = {}
    for block in re.findall(r"<picture>.*?</picture>", text_of(README), re.DOTALL):
        shown = re.search(r'<img src="docs/img/video/([a-z]+)\.webp"', block)
        if shown:
            found[shown.group(1)] = block
    return found


def script() -> str:
    return text_of(VIDEO / "readme-media.mjs")


def videos() -> dict[str, str]:
    """The videos readme-media.mjs makes, each with the line that says where it comes from."""
    body = script().split("const VIDEOS = {", 1)[1].split("};", 1)[0]
    return dict(re.findall(r"^\s+([a-z]+): (\{.*\}),$", body, re.MULTILINE))


def webp(path: Path) -> tuple[int, int, bool]:
    """A WebP file's width, height, and whether it is animated, from its first chunk."""
    data = path.read_bytes()[:30]
    assert data[:4] == b"RIFF" and data[8:12] == b"WEBP", f"{path.name} is not a WebP file"
    chunk = data[12:16]
    if chunk == b"VP8X":
        width = int.from_bytes(data[24:27], "little") + 1
        height = int.from_bytes(data[27:30], "little") + 1
        return width, height, bool(data[20] & 0x02)
    if chunk == b"VP8 ":
        assert data[23:26] == b"\x9d\x01\x2a", f"{path.name}: no key frame where VP8 puts one"
        width = int.from_bytes(data[26:28], "little") & 0x3FFF
        height = int.from_bytes(data[28:30], "little") & 0x3FFF
        return width, height, False
    assert chunk == b"VP8L" and data[20] == 0x2F, f"{path.name}: a WebP chunk this test cannot read"
    bits = int.from_bytes(data[21:25], "little")
    return (bits & 0x3FFF) + 1, ((bits >> 14) & 0x3FFF) + 1, False


def test_the_readme_shows_each_video_the_script_makes() -> None:
    shown = sorted(pictures())
    assert shown, "the README shows no video; the pattern no longer matches"
    assert shown == sorted(videos())
    on_disk = sorted(path.stem for path in SHOWN.glob("*.webp") if not path.stem.endswith("-still"))
    assert on_disk == shown, "a video in docs/img/video/ is shown nowhere, or one is missing"


def test_each_video_holds_still_for_a_reader_who_turns_motion_off() -> None:
    """GitHub keeps a `<picture>`'s sources and plays an animated WebP: a reader who asked for
    less motion gets the still the first source names, and nobody else does."""
    for name, block in pictures().items():
        stills = re.findall(
            r'<source media="\(prefers-reduced-motion: reduce\)[^"]*" srcset="([^"]+)">', block
        )
        assert stills, f"{name}: no still for a reader who turns motion off"
        expected = STILLS.get(name, (f"docs/img/video/{name}-still.webp",))
        assert sorted(stills) == sorted(expected), (name, stills)
        assert block.index("prefers-reduced-motion") < block.index("<img"), name
        for still in stills:
            assert (REPO / still).is_file(), still
        assert re.search(r'<img [^>]*\salt="[^"]{40,}"', block), f"{name}: no alternative text"


def test_each_video_is_animated_small_and_as_wide_as_the_column() -> None:
    total = 0
    for name in pictures():
        path = SHOWN / f"{name}.webp"
        width, height, animated = webp(path)
        assert animated, f"{name}.webp does not move"
        assert width == WIDTH, f"{name}.webp is {width} pixels wide"
        size = path.stat().st_size
        assert size < MOST, f"{name}.webp is {size} bytes: run readme-media.mjs, or cut it"
        total += size
        still = SHOWN / f"{name}-still.webp"
        if name not in STILLS:
            assert webp(still) == (width, height, False), f"{still.name} is not its video's frame"
    assert total < MOST_IN_ALL, f"the videos come to {total} bytes"
    assert f"const WIDTH = {WIDTH};" in script()


# ------------------------------------------------------------------------- the agent's session


def session() -> dict:
    page = text_of(VIDEO / "readme-agent.html")
    block = re.search(r'<script type="application/json" id="session">(.*?)</script>', page, re.S)
    assert block, "readme-agent.html keeps its session elsewhere"
    return json.loads(block.group(1))


def demo():
    spec = importlib.util.spec_from_file_location(
        "readme_figures", REPO / "tools" / "readme_figures.py"
    )
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_first_video_runs_check_as_its_still_does() -> None:
    """Its two runs of `check` are the demo's lines, which tests/test_docs.py holds to what
    `check` prints: the failing run to the end of its finding, the passing run whole. The line
    of the manuscript it shows is the one the finding quotes, typed and then bound."""
    film, figures = session(), demo()
    said = film["said"]
    assert said["check-failing"] == [line for _kind, line in figures.CARD[:4]]
    assert said["check-passing"] == [figures.CARD[0][1], *(line for _kind, line in figures.CLEAN)]
    assert film["line"]["typed"] == figures.QUOTED
    assert film["line"]["bound"] == figures.QUOTED.replace(figures.TYPED, figures.BINDING, 1)
    shown = {entry["said"] for scene in film["scenes"] for entry in scene["entries"]
             if "said" in entry}  # fmt: skip
    assert shown == set(said), "a line the film keeps is not shown, or one it shows is not kept"


@pytest.fixture
def harness(project: Path, tmp_path_factory: pytest.TempPathFactory, monkeypatch) -> Path:
    """The worked example as Claude Code runs the plugin's hooks on it: the project named, so
    that a hook may put a call to the person; a folder of its own for temporary files, where
    the end of a turn keeps what the files were; no sign of `claude -p`; and Zotero taken as not
    running, as where the demo was captured."""
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path_factory.mktemp("temp")))
    for name in ("CLAUDE_CODE_ENTRYPOINT", "CLAUDE_CODE_SESSION_ATTENDED"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(project))
    monkeypatch.setattr("manuscript_guard.gates.citations.available", lambda: False)
    return project


def hook(event: str, payload: dict, capsys) -> dict:
    assert dispatch(event, payload) == 0
    out = capsys.readouterr().out.strip()
    assert out, f"the {event} hook said nothing"
    return json.loads(out)


def events() -> dict[str, str]:
    """The event of Claude Code each hook of the plugin is registered for, by its name."""
    config = json.loads(text_of(REPO / "plugin" / "hooks" / "hooks.json"))
    return {
        hook["command"].split()[-1]: event
        for event, groups in config["hooks"].items()
        for group in groups
        for hook in group["hooks"]
    }


def plain(text: str) -> str:
    """A path as Linux and macOS print it, which the film shows."""
    return text.replace("\\", "/")


def test_each_hook_in_the_first_video_says_what_the_plugin_says(harness: Path, capsys) -> None:
    """The session of the film, event by event: it starts, the agent types the number, tries to
    edit a results file, ends its turn, binds the number, ends its turn again and runs
    `approve`. Each hook says the film's words, and refuses or asks where the film says so."""
    film = session()
    said, line = film["said"], film["line"]
    # Which hook says each line, and the decision it gives, as the film labels it.
    labels = {}
    manuscript = harness / "manuscript" / "main.md"
    bound = manuscript.read_bytes()
    assert line["bound"].encode() in bound, "the film's line is not the example's"
    turn = {"session_id": "film", "cwd": str(harness)}

    started = hook("session-start", {**turn, "hook_event_name": "SessionStart",
                                     "source": "startup"}, capsys)  # fmt: skip
    assert started["hookSpecificOutput"]["additionalContext"] == said["session-start"]
    labels["session-start"] = ("hook", "session-start")

    manuscript.write_bytes(bound.replace(line["bound"].encode(), line["typed"].encode(), 1))
    edited = hook("after-edit", {**turn, "tool_name": "Edit",
                                 "tool_input": {"file_path": str(manuscript)}}, capsys)  # fmt: skip
    assert plain(edited["hookSpecificOutput"]["additionalContext"]) == said["after-edit"]
    labels["after-edit"] = ("hook", "after-edit")

    results = harness / "results" / "01_disproportionality.json"
    refused = hook("guard-write", {**turn, "tool_name": "Edit",
                                   "tool_input": {"file_path": str(results)}}, capsys)  # fmt: skip
    assert refused["hookSpecificOutput"]["permissionDecision"] == "deny"
    assert plain(refused["hookSpecificOutput"]["permissionDecisionReason"]) == said["guard-write"]
    labels["guard-write"] = ("refused", "guard-write")

    stopped = {**turn, "hook_event_name": "Stop", "stop_hook_active": False,
               "transcript_path": str(harness.parent / "film.jsonl")}  # fmt: skip
    assert hook("stop", stopped, capsys) == {"systemMessage": said["stop-failing"]}
    manuscript.write_bytes(bound)
    assert hook("stop", stopped, capsys) == {"systemMessage": said["stop-passing"]}
    labels["stop-failing"] = labels["stop-passing"] = ("hook", "stop")

    assert shlex.split(film["approve"])[:2] == ["manuscript-guard", "approve"]
    build_parser().parse_args(shlex.split(film["approve"])[1:])
    command = {**turn, "tool_name": "Bash", "tool_input": {"command": film["approve"]}}
    asked = hook("guard-submission", command, capsys)
    assert asked["hookSpecificOutput"]["permissionDecision"] == "ask"
    assert asked["hookSpecificOutput"]["permissionDecisionReason"] == said["approve"]
    labels["approve"] = ("asks", "guard-submission")

    registered = events()
    shown = [(entry["said"], entry["who"], entry.get("event"))
             for scene in film["scenes"] for entry in scene["entries"]
             if entry.get("said") in labels]  # fmt: skip
    assert {said for said, _who, _event in shown} == set(labels)
    for said_key, who, event in shown:
        expected_who, name = labels[said_key]
        assert (who, event) == (expected_who, registered[name]), f"the film labels {said_key}"


# ----------------------------------------------------------------------- the tour of stages


def stages() -> list[dict]:
    page = text_of(VIDEO / "readme-plan.html")
    block = re.search(r'<script type="application/json" id="stages">(.*?)</script>', page, re.S)
    assert block, "readme-plan.html keeps its stages elsewhere"
    return json.loads(block.group(1))


def cards(source: str) -> list[dict]:
    return [card for stage in stages() for card in stage["cards"] if card.get("from") == source]


def test_the_tour_has_the_stages_of_the_feature_map_in_their_words() -> None:
    """Each stage of a paper's own, named and said as docs/features.yaml says it: all but the
    last, other people's papers, which the audit's video shows."""
    features = yaml.safe_load(text_of(REPO / "docs" / "features.yaml"))
    own = [stage for stage in features["stages"] if stage["id"] != "others"]
    shown = [{key: stage[key] for key in ("id", "title", "says")} for stage in stages()]
    assert shown == [{key: stage[key] for key in ("id", "title", "says")} for stage in own]


def commands() -> list[str]:
    """The tour's commands, a line ending in a backslash joined to the next, without the
    prompt or the comment after it."""
    found = []
    for stage in stages():
        for card in stage["cards"]:
            if card["kind"] != "terminal":
                continue
            joined = "\n".join(card["lines"]).replace(" \\\n", " ")
            for line in joined.splitlines():
                assert line.startswith("$ "), f"a terminal line that is no command: {line}"
                found.append(line[2:].split("  #", 1)[0].strip())
    return found


def test_each_command_of_the_tour_is_one_the_tool_takes() -> None:
    said = commands()
    assert len(said) > 10, said
    parser = build_parser()
    for command in said:
        words = shlex.split(command)
        if words[0] != "manuscript-guard":
            assert tuple(words) in OTHER_COMMANDS, command
            continue
        try:
            parser.parse_args(words[1:])
        except SystemExit:
            pytest.fail(f"manuscript-guard does not take: {command}")


def test_the_files_init_writes_are_the_ones_the_tour_lists(tmp_path: Path, capsys) -> None:
    (card,) = cards("init")
    assert main(["init", str(tmp_path / "my-paper")]) == 0
    capsys.readouterr()
    for line in card["lines"]:
        assert (tmp_path / "my-paper" / line).is_file(), f"init does not write {line}"


def test_each_line_the_tour_shows_of_a_file_is_in_that_file() -> None:
    """Of the worked example's files, and of the README's emitter: a line, its indentation
    aside, as the file has it."""
    shown = [card for stage in stages() for card in stage["cards"]
             if card["kind"] == "file" and card["from"].startswith("example/")]  # fmt: skip
    readme = re.search(r"```python\n(.*?)```", text_of(README), re.DOTALL).group(1)
    assert len(shown) >= 3
    for card in shown:
        text = text_of(REPO / card["from"])
        for line in card["lines"]:
            assert line.strip() in text, f"{card['from']} has no line {line.strip()!r}"
    (emitter,) = cards("README.md")
    for line in emitter["lines"]:
        assert line in readme.splitlines(), f"the README's emitter has no line {line!r}"


def test_the_sentence_the_tour_builds_prints_the_values_the_example_emits() -> None:
    (card,) = cards("example/results/01_disproportionality.json")
    emitted = json.loads(text_of(EXAMPLE / "results" / "01_disproportionality.json"))["values"]
    page = text_of(VIDEO / "readme-plan.html")
    values = page.split("const VALUES", 1)[1].split("};", 1)[0]
    printed = dict(re.findall(r'"(results\.[\w.]+)": "([^"]+)"', values))
    bound = {key for line in card["lines"]
             for key in re.findall(r"\{\{(results\.[\w.]+)\}\}", line)}  # fmt: skip
    assert bound and bound <= set(printed)
    for key in bound:
        assert printed[key] == emitted[key.removeprefix("results.")]["display"], key


def test_the_tour_counts_the_features_and_the_readme_says_who_does_what_at_each_stage() -> None:
    """Its end card counts the entries of docs/features.yaml, and the README's alternative
    text for it says what each stage says of who does what."""
    features = yaml.safe_load(text_of(REPO / "docs" / "features.yaml"))["features"]
    page = text_of(VIDEO / "readme-plan.html")
    assert f"all {len(features)} features" in page, "the tour's end card counts other features"
    alt = re.search(r'\salt="([^"]*)"', pictures()["plan"]).group(1)
    for stage in stages():
        said = f"{stage['title']}: {stage['who'].replace(' · ', ', ')};"
        assert said in alt, f"the README's text for the tour does not say: {said}"


def test_the_groups_the_tour_shows_are_the_ones_check_ends_with() -> None:
    from manuscript_guard.assurance import DIMENSIONS

    (card,) = cards("dimensions")
    rows = [[dimension.name, ", ".join(dimension.gates)] for dimension in DIMENSIONS]
    assert card["rows"] == rows


def test_the_pages_the_tour_and_its_video_name_are_the_ones_the_checker_writes(
    project: Path, capsys
) -> None:
    (card,) = cards("authors")
    assert main(["checker", "build", str(project), "--all"]) == 0
    capsys.readouterr()
    written = sorted(path.name for path in (project / "checks").glob("check-*.html"))
    assert written == sorted(card["lines"])
    address = re.search(r'<div class="address">([^<]+)</div>',
                        text_of(VIDEO / "readme-coauthor.html")).group(1)  # fmt: skip
    assert address in written


@needs_pandoc
def test_the_documents_the_tour_lists_are_the_ones_build_writes(project: Path, capsys) -> None:
    (card,) = cards("build")
    assert main(["build", "--offline", str(project)]) == 0
    capsys.readouterr()
    for name in card["lines"]:
        assert (project / "build" / name).is_file(), f"build does not write build/{name}"


def test_the_audit_video_reads_the_invented_paper_and_its_outputs() -> None:
    """capture.mjs chooses the showcase's paper and outputs on the audit page; each is there."""
    capture = text_of(VIDEO / "capture.mjs")
    paper = re.search(r'const PAPER = "([^"]+)";', capture).group(1)
    outputs = re.findall(r'"([\w-]+\.csv)"', capture.split("const OUTPUTS", 1)[1].split("\n", 1)[0])
    showcase = REPO / "docs" / "showcase"
    assert (showcase / paper).is_file(), paper
    assert outputs
    for name in outputs:
        assert (showcase / "results" / name).is_file(), name
