"""The README's videos, which `media/video/readme-media.mjs` makes: each is shown with a still for
a reader who turns motion off, and is small enough for a front page. The tour of the stages
shows the tool as it is: its stages are those of docs/features.yaml, its commands parse, and
each line it shows of a file is a line of the worked example, of the README or of what a
command writes."""

from __future__ import annotations

import json
import re
import shlex
import shutil
from pathlib import Path

import pytest
import yaml

from manuscript_guard.cli import build_parser, main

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
#: The still of the first video is the picture tools/readme_figures.py draws of the same two
#: scenes; the others are a frame of their own video.
STILLS = {"catch": ("docs/img/demo-dark.svg", "docs/img/demo-light.svg")}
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


def test_the_first_video_is_the_landing_film_cut_after_the_mistake_is_caught() -> None:
    """It is the film's first two scenes: cut after the caption that binds the number again
    has ended, and no later than the scene of the villains begins."""
    catch = videos()["catch"]
    film = re.search(r'film: "([^"]+)"', catch).group(1)
    assert (VIDEO / film).resolve() == REPO / "web" / "landing" / "media" / "vord.mp4"
    until = float(re.search(r"until: ([\d.]+)", catch).group(1))
    composition = text_of(VIDEO / "index.html")

    def clip(element: str) -> tuple[float, float]:
        tag = re.search(rf'id="{element}"[^>]*data-start="([\d.]+)" data-duration="([\d.]+)"',
                        composition)  # fmt: skip
        start, duration = map(float, tag.groups())
        return start, start + duration

    assert clip("cap-05")[1] <= until <= clip("s3")[0]
    assert "Bind it to the result" in composition.split('id="cap-05"', 1)[1].split("</div>", 1)[0]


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
