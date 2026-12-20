"""The landing page at the root of the site (web/landing/): what its policy lets it load, that
each of its links leads somewhere once the site is built, that each picture has its words, and
that where it repeats the README or the brand it says what they say. Its translations
(web/landing/<code>/index.html) are held to the same, and to the English page's markup.

The page in a real browser, loading under its own policy and asking no other host, is held by
CI's `web` job (`web/test/browser.mjs`).
"""

from __future__ import annotations

import hashlib
import html
import importlib.util
import json
import posixpath
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web"
LANDING = WEB / "landing"
PAGE = LANDING / "index.html"
#: The translations of the page, each the index.html of a folder named by its language.
TRANSLATED = sorted(LANDING.glob("*/index.html"))
PAGES = [PAGE, *TRANSLATED]
#: The language each page declares, by its folder ("." for the English page).
LANGUAGES = {".": "en", "ja": "ja", "zh": "zh-Hans"}
REPOSITORY = "https://github.com/BasileChretien/manuscript-guard"


def where(page: Path) -> str:
    """The page's folder in the site, "." for the English page."""
    return page.parent.relative_to(LANDING).as_posix()


each_page = pytest.mark.parametrize("each", PAGES, ids=where)


def script(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def build_script():
    return script("web_build", WEB / "build.py")


def page(each: Path = PAGE) -> str:
    return each.read_text(encoding="utf-8")


@each_page
def test_the_landing_page_may_load_its_own_files_and_do_nothing_else(each: Path) -> None:
    """It runs no script and sends nothing: its one script element is a block of data, which a
    browser never runs. A style written into the page, as an attribute or an element, would be
    refused by its own policy and the page would show unstyled, so there is none; and the
    policy comes before the first thing the page loads."""
    text = page(each)
    policy = re.search(r'http-equiv="Content-Security-Policy" content="([^"]+)"', text).group(1)
    rules = {rule.split()[0]: rule.split()[1:] for rule in policy.split(";") if rule.strip()}
    assert rules == {
        "default-src": ["'none'"], "img-src": ["'self'"], "style-src": ["'self'"],
        "media-src": ["'self'"], "base-uri": ["'none'"], "form-action": ["'none'"],
    }
    assert text.index("Content-Security-Policy") < text.index("<link")
    assert re.findall(r"<script\b([^>]*)>", text, re.IGNORECASE) == [' type="application/ld+json"']
    assert not re.search(r"<style|\sstyle=", text, re.IGNORECASE)


@each_page
def test_each_link_of_the_landing_page_leads_somewhere_once_the_site_is_built(
    tmp_path: Path, each: Path
) -> None:
    """A relative address names a file of the built site, from the page's own folder, or the
    audit page's folder, or a guide's; a fragment, an id of the page; a link into the
    repository, a file there; and an address on the site itself, such as the social preview a
    card is drawn from, a file built."""
    build = build_script()
    assert build.landing(tmp_path), "the landing page shows no picture"
    text = page(each)
    shown = build.pictures(text)
    assert shown, f"{where(each)} shows no picture"
    # A picture from anywhere else would be refused by the page's policy. Headless browsers
    # draw the light scheme, so a dark <source> is never loaded by browser.mjs: it is held
    # here (round 1 of #559).
    named = re.findall(r"""(?:src|srcset|poster)\s*=\s*(?:"([^"]*)"|'([^']*)')""", text, re.I)
    for value in ("".join(pair) for pair in named):
        for candidate in filter(None, (part.split()[:1] for part in value.split(","))):
            picture = candidate[0]
            assert not re.match(r"[a-z][a-z0-9+.-]*:|//", picture, re.I), (
                f"{picture}: a picture from elsewhere"
            )
    ids = set(re.findall(r'\sid="([^"]+)"', text))
    addresses = [*re.findall(r'(?:href|src|srcset)="([^"]+)"', text),
                 *re.findall(rf'content="({re.escape(build.SITE)}[^"]*)"', text)]
    checked = 0
    for address in addresses:
        folder = where(each)
        if address.startswith(build.SITE):
            address, folder = address.removeprefix(build.SITE) or "./", "."
        elif address.startswith(REPOSITORY + "/blob/main/"):
            path = address.removeprefix(REPOSITORY + "/blob/main/").split("#")[0]
            assert (ROOT / path).is_file(), f"{address}: no {path} in the repository"
            checked += 1
            continue
        elif re.match(r"[a-z]+:|//", address):
            continue  # another site
        if address.startswith("#"):
            assert address[1:] in ids, f"{address}: no such id on the page"
            checked += 1
            continue
        served = posixpath.normpath(posixpath.join(folder, address))
        assert not served.startswith(".."), f"{address} leaves the site"
        if served == build.AUDIT:
            assert (WEB / "index.html").is_file()  # the audit page, built in that folder
        elif served == build.GUIDES_AT or posixpath.dirname(served) == build.GUIDES_AT:
            # tests/test_guides.py builds them, with pandoc.
            assert served == build.GUIDES_AT or posixpath.basename(served) in build.GUIDES
        elif address.endswith("/"):
            assert (tmp_path / served / "index.html").is_file(), f"{address}: no page there"
        else:
            assert (tmp_path / served).is_file(), f"{address} is not in the built site"
        checked += 1
    assert checked >= len(shown) + 5


@pytest.mark.parametrize(
    "named",
    ["img/nothing-here.svg", "img/../../pyproject.toml", "media/nothing.mp4",
     "media/../../build.py"],
)
def test_a_picture_the_landing_page_names_that_docs_img_lacks_stops_the_build(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, named: str
) -> None:
    build = build_script()
    landing = tmp_path / "landing"
    landing.mkdir()
    (landing / "index.html").write_text(f'<img src="{named}" alt="">', encoding="utf-8")
    (landing / "style.css").write_text("", encoding="utf-8")
    monkeypatch.setattr(build, "LANDING", landing)
    monkeypatch.setattr(build, "MEDIA", landing / "media")
    monkeypatch.setattr(build, "TRANSLATIONS", ())
    with pytest.raises(SystemExit, match="which is not a file"):
        build.landing(tmp_path / "site")
    assert not (tmp_path / "site").exists(), "the build stopped after copying"


def test_the_landing_pages_example_of_a_convention_is_one_the_tool_has_built_in() -> None:
    """A convention the shipped list has needs no entry in paper.yaml, so an example of one
    the author must justify there would send a new user to write one (round 1 of #559)."""
    card = re.search(r"<h3>A convention of writing</h3>\s*<p>(.*?)</p>", page(), re.DOTALL)
    words = " ".join(card.group(1).split())
    assert "built in" in words and "paper.yaml" in words
    number, example = re.search(r"such as the ([\d.]*\d) of an? (.+?)\.(?:\s|$)", words).groups()
    assert re.search(rf"(?<![\d.]){re.escape(number)}(?![\d.])", example), (number, example)
    from manuscript_guard.classify import _shipped

    assert any(rule.pattern.search(example) for rule in _shipped()[0]), (
        f"{example!r} is not on the shipped list of conventions"
    )


def alt(text: str, source: str) -> str:
    found = re.search(rf'<img\b[^>]*\ssrc="{re.escape(source)}"[^>]*?\salt="([^"]*)"', text)
    assert found, f"no picture {source} with alternative text"
    return " ".join(html.unescape(found.group(1)).split())


@each_page
def test_each_picture_on_the_landing_page_has_its_words(each: Path) -> None:
    """Every picture has alternative text, empty for a drawing whose name is written beside
    it, and the English banner's is the character sheet's."""
    text = page(each)
    pictures = re.findall(r"<img\b[^>]*>", text)
    assert pictures and all(re.search(r'\salt="', picture) for picture in pictures)
    if each != PAGE:
        assert alt(text, "../img/brand/banner-light.svg"), "the banner has no words"
        return
    sheet = (ROOT / "brand" / "README.md").read_text(encoding="utf-8")
    assert alt(text, "img/brand/banner-light.svg") == alt(
        sheet, "../docs/img/brand/banner-light.svg"
    )


def video(each: Path = PAGE) -> tuple[str, str]:
    """The page's one video: its opening tag, and the whole element."""
    (whole,) = re.findall(r"<video\b[^>]*>.*?</video>", page(each), re.DOTALL)
    return re.match(r"<video\b[^>]*>", whole).group(), whole


@each_page
def test_the_video_plays_muted_with_controls_and_its_captions_and_still_frame(
    tmp_path: Path, each: Path
) -> None:
    """It plays muted and loops, as Basile chose, with controls to pause it. Its captions are
    in a WebVTT track as well as on screen, and its still frame takes its place for a reader
    who asks for less motion, by a rule of the style, since the page runs no script."""
    opening, whole = video(each)
    for attribute in ("autoplay", "muted", "loop", "playsinline", "controls"):
        assert re.search(rf"\s{attribute}[\s>]", opening), f"the video is not {attribute}"
    poster = re.search(r'\sposter="([^"]+)"', opening).group(1)
    tracks = re.findall(r'<track\b[^>]*\skind="captions"[^>]*>', whole)
    captions = [re.search(r'\ssrc="([^"]+)"', track).group(1) for track in tracks]
    film = re.search(r'<source\b[^>]*\ssrc="([^"]+)"[^>]*\stype="video/mp4"', whole).group(1)
    build_script().landing(tmp_path)

    def served(name: str) -> Path:
        return tmp_path / posixpath.normpath(posixpath.join(where(each), name))

    assert captions, "the video has no captions"
    for name in (poster, *captions, film):
        assert served(name).is_file(), f"{name} is not in the built site"
    assert served(film).stat().st_size < 4_000_000, "the video is 4 MB or more"
    for name in captions:
        assert served(name).read_text(encoding="utf-8").startswith("WEBVTT\n")
    assert alt(page(each), poster), "the still frame has no words"
    css = (WEB / "landing" / "style.css").read_text(encoding="utf-8")
    assert re.search(r"\.film \.still \{ display: none; \}\s*@media \(prefers-reduced-motion: "
                     r"reduce\) \{\s*\.film video \{ display: none; \}\s*\.film \.still \{ "
                     r"display: block; \}\s*\}", css), "the still does not replace the video"


def decoded(text: str) -> str:
    """The three references make-vtt.mjs reads, and WebVTT escapes, in the order that
    cannot read one twice."""
    return text.replace("&lt;", "<").replace("&gt;", ">").replace("&amp;", "&")


def cues(vtt: str) -> list[tuple[str, str, str]]:
    """Each cue of a WebVTT file: its start, its end and its words."""
    found = []
    for block in vtt.strip().split("\n\n")[1:]:
        lines = block.splitlines()
        start, end = lines[1].split(" --> ")
        words = " ".join(lines[2:])
        assert not re.search(r"<|&(?!(?:amp|lt|gt);)", words), f"unescaped in WebVTT: {words}"
        found.append((start, end, decoded(words)))
    return found


def stamp(seconds: float) -> str:
    ms = round(seconds * 1000)
    return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d}.{ms % 1000:03d}"


def test_the_captions_file_says_what_the_video_shows_and_the_page_lists_it() -> None:
    """The WebVTT file has the words and times of the captions the composition burns in
    (media/video/index.html), and the page's list of the video's words is the file's."""
    composed = (ROOT / "media" / "video" / "index.html").read_text(encoding="utf-8")
    burned = [(stamp(float(start)), stamp(float(start) + float(length)),
               decoded(re.sub(r"<[^>]+>", "", words)))
              for start, length, words in re.findall(
                  r'<div id="cap-\d+" class="cap clip" data-start="([\d.]+)" '
                  r'data-duration="([\d.]+)"[^>]*><span>(.+?)</span></div>$', composed,
                  re.MULTILINE)]  # fmt: skip
    assert burned and len(burned) == composed.count('class="cap clip"')
    vtt = (WEB / "landing" / "media" / "vord.en.vtt").read_text(encoding="utf-8")
    assert cues(vtt) == burned
    listed = re.search(r'<ol class="words">(.*?)</ol>', page(), re.DOTALL).group(1)
    items = [" ".join(html.unescape(re.sub(r"<[^>]+>", "", item)).split())
             for item in re.findall(r"<li>(.*?)</li>", listed, re.DOTALL)]  # fmt: skip
    assert items == [words for _, _, words in burned]


def test_the_videos_terminal_prints_what_check_prints() -> None:
    """The composition copies the lines of the README's demo, which tests/test_docs.py holds
    to what `check` prints on the worked example; a copy changed in one place only would show
    readers a finding the tool does not give."""
    figures = script("readme_figures", ROOT / "tools" / "readme_figures.py")
    composed = (ROOT / "media" / "video" / "index.html").read_text(encoding="utf-8")

    string = r'"((?:[^"\\]|\\.)*)"'

    def lines(name: str) -> list[tuple[str, str]]:
        body = re.search(rf"const {name} = \[\n(.*?)\n\s*\];", composed, re.DOTALL).group(1)
        return [(kind, json.loads(f'"{text}"'))
                for kind, text in re.findall(rf'\["(\w+)", {string}\]', body)]  # fmt: skip

    def value(pattern: str) -> str:
        return json.loads(f'"{re.search(pattern.replace("STRING", string), composed).group(1)}"')

    assert [("prompt", value(r"const COMMAND = STRING;")), *lines("CARD")] == figures.CARD
    assert lines("CLEAN") == figures.CLEAN
    assert value(r"const BINDING = STRING;") == figures.BINDING
    # The editor: the number typed, a character at a time, the line it is on, the place the
    # finding names, and the sentence the finding quotes.
    typed = re.search(r"\[(\"[^\]]*)\]\.forEach\(\(v, i\) => layer\(\"L-t\"", composed).group(1)
    states = [json.loads(f'"{one}"') for one in re.findall(string, typed)]
    assert states == [figures.TYPED[:n] for n in range(1, len(figures.TYPED) + 1)]
    for shown in ("L-flag", "L-sel2"):
        assert value(rf'layer\("{shown}", STRING') == figures.TYPED
    assert value(r'<span id="g11" class="gutter">(\d+)</span>') == figures.LINE
    where = re.search(r"manuscript/main\.md:\d+:\d+", figures.CARD[2][1]).group()
    assert set(re.findall(r"manuscript/main\.md:\d+:\d+", composed)) == {where}
    cases = value(r"const CASES = STRING;")
    # The line as layer() writes it with the number typed: its literals and the two values.
    written = re.search(r"div\.innerHTML =\s*(.*?);\n", composed, re.DOTALL).group(1)
    pieces = re.findall(r"'((?:[^'\\]|\\.)*)'|\"((?:[^\"\\]|\\.)*)\"|esc\((\w+)\)", written)
    shown = "".join({"value": figures.TYPED, "CASES": cases}.get(name, single or double)
                    for single, double, name in pieces)  # fmt: skip
    assert re.sub(r"<[^>]*>", "", shown) == figures.QUOTED


#: What media/video/build.mjs records of package.json: the versions that render the film and the
#: commands that make it.
STAMPED_TOOLS = ("hyperframes", "gsap")
STAMPED_STEPS = ("render", "encode", "poster")
#: Where the composition names a file it loads, as build.mjs reads it: the value of a src, href or
#: srcset attribute, of a url() or of an @import, quoted or not. A style sheet's own loads are
#: not followed; the composition keeps its style inline.
LOADS = re.compile(
    r"""\b(src|href|srcset)\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'>]+))"""
    r"""|\burl\(\s*(?:"([^"]*)"|'([^']*)'|([^\s"')]+))\s*\)"""
    r"""|@import\s+(?:"([^"]*)"|'([^']*)')"""
)


def loads(composed: str) -> set[str]:
    """The files of media/video the composition loads: each name LOADS finds (each candidate of
    a srcset), without its query or fragment, but for an address with a scheme or a host, and
    for GSAP, which comes from node_modules and whose installed version is recorded instead."""
    found = set()
    for match in LOADS.finditer(composed):
        value = next(group for group in match.groups()[1:] if group is not None)
        names = ([candidate.split()[0] for candidate in value.split(",") if candidate.strip()]
                 if match[1] == "srcset" else [value])  # fmt: skip
        for whole in names:
            name = re.split(r"[?#]", whole, maxsplit=1)[0]
            if name and not re.match(r"[A-Za-z][A-Za-z0-9+.-]*:|//|node_modules/", name):
                found.add(name)
    return found


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def unrendered(root: Path) -> list[str]:
    """What differs from media/video/rendered.json, which build.mjs writes as it builds the film:
    each file the film is made from or made into whose digest is not the one recorded, and the
    lists, versions and commands the record no longer matches."""
    folder = root / "media" / "video"
    stamped = json.loads((folder / "rendered.json").read_text(encoding="utf-8"))
    composed = (folder / "index.html").read_text(encoding="utf-8")
    package = json.loads((folder / "package.json").read_text(encoding="utf-8"))
    opening, whole = video(root / "web" / "landing" / "index.html")
    shown = (re.search(r'\sposter="([^"]+)"', opening).group(1),
             re.search(r'<source\b[^>]*\ssrc="([^"]+)"', whole).group(1))  # fmt: skip
    sources = sorted(f"media/video/{name}" for name in {"index.html", *loads(composed)})
    differ = []
    if sorted(stamped["sources"]) != sources:
        differ.append("the files the composition loads")
    if sorted(stamped["film"]) != sorted(f"web/landing/{name}" for name in shown):
        differ.append("the files the page shows")
    differ += [name for name, recorded in {**stamped["sources"], **stamped["film"]}.items()
               if not (root / name).is_file() or sha256(root / name) != recorded]  # fmt: skip
    if stamped["tools"] != {name: package["devDependencies"][name] for name in STAMPED_TOOLS}:
        differ.append("the versions package.json pins")
    if stamped["steps"] != {name: package["scripts"][name] for name in STAMPED_STEPS}:
        differ.append("the commands package.json runs")
    return differ


def test_the_film_is_the_one_rendered_from_the_composition_as_it_is() -> None:
    """The test above holds the composition's terminal to what `check` prints, and this one
    the film to the composition: a change to a line of `check`, a caption or a drawing must be
    rendered before it is committed. The film rendered on 2026-11-07 ended on 13 warnings, and
    every later change of that count reached the composition and never the film."""
    assert unrendered(ROOT) == [], "render the film again: `npm run build` in media/video"


def test_a_composition_changed_without_a_render_or_a_film_changed_alone_is_caught(
    tmp_path: Path,
) -> None:
    stamped = json.loads((ROOT / "media" / "video" / "rendered.json").read_text(encoding="utf-8"))
    for name in ("media/video/rendered.json", "media/video/package.json",
                 "web/landing/index.html", *stamped["sources"], *stamped["film"]):  # fmt: skip
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_bytes((ROOT / name).read_bytes())
    assert unrendered(tmp_path) == []
    composition = tmp_path / "media" / "video" / "index.html"
    before = composition.read_text(encoding="utf-8")
    after = before.replace('["ok", "0 failing, ', '["ok", "0 failing, 1', 1)
    assert after != before, "the composition's last line of `check` is no longer where it was"
    composition.write_bytes(after.encode("utf-8"))
    film = tmp_path / "web" / "landing" / "media" / "vord.mp4"
    film.write_bytes(film.read_bytes() + b"\0")
    assert unrendered(tmp_path) == ["media/video/index.html", "web/landing/media/vord.mp4"]
    for changed in (before.replace('src="assets/', 'src="assets/new-', 1),
                    before + "<style>p { background: url('assets/x.svg') }</style>"):  # fmt: skip
        composition.write_bytes(changed.encode("utf-8"))
        assert "the files the composition loads" in unrendered(tmp_path)


#: Stand-ins for the four steps of the build, run by build.mjs in a copy of the folder: each
#: writes what its step writes, or fails, or changes what the build noted before it began,
#: or (any other name) writes nothing.
STAND_INS = """import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
const step = process.argv[2];
if (step === "render") {
  mkdirSync("renders", { recursive: true });
  writeFileSync("renders/vord-raw.mp4", "raw");
}
if (step === "encode") {
  const raw = readFileSync("renders/vord-raw.mp4", "utf8");
  writeFileSync("../../web/landing/media/vord.mp4", "film of " + raw);
}
if (step === "poster") writeFileSync("../../web/landing/media/vord-poster.png", "still");
if (step === "fail") process.exit(3);
if (step === "edit") writeFileSync("index.html", readFileSync("index.html", "utf8") + "<!-- -->");
if (step === "upgrade") {
  writeFileSync("node_modules/hyperframes/package.json", JSON.stringify({ version: "0.0.1" }));
}
"""
#: A file loaded in each form LOADS reads, and addresses that are not files of the folder.
EVERY_FORM = """
<link rel="preconnect" href="https://fonts.example.org"><a href="#top">top</a>
<script src="//cdn.example.org/x.js"></script>
<img srcset="assets/a.svg 1x, assets/b.svg 2x" src='assets/c.svg?v=2#part' alt="">
<style>@import "extra.css"; p { background: url(assets/d.svg) }
q { background: url( "assets/d.svg#x" ) }</style>
"""


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_the_build_records_only_a_film_it_made_from_what_it_noted(tmp_path: Path) -> None:
    """`npm run build` runs build.mjs, which notes what the film is made from and with, runs the
    four steps, and writes the record only when each step succeeded and nothing it noted changed
    meanwhile. So no record can name a film that its own run did not make. Its reading of the
    composition's loads is the test's: the composition here names files in each form."""
    stamped = json.loads((ROOT / "media" / "video" / "rendered.json").read_text(encoding="utf-8"))
    for name in ("media/video/build.mjs", "web/landing/index.html", *stamped["sources"]):
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_bytes((ROOT / name).read_bytes())
    folder = tmp_path / "media" / "video"
    (tmp_path / "web" / "landing" / "media").mkdir()
    (folder / "stand-ins.mjs").write_bytes(STAND_INS.encode("utf-8"))
    extra = ("assets/a.svg", "assets/b.svg", "assets/c.svg", "assets/d.svg", "extra.css")
    for name in extra:
        (folder / name).write_bytes(name.encode("utf-8"))
    composition = folder / "index.html"
    composed = composition.read_bytes() + EVERY_FORM.encode("utf-8")
    record = folder / "rendered.json"

    def install(versions: dict[str, str]) -> None:
        for tool, version in versions.items():
            (folder / "node_modules" / tool).mkdir(parents=True, exist_ok=True)
            (folder / "node_modules" / tool / "package.json").write_text(
                json.dumps({"name": tool, "version": version}), encoding="utf-8")

    def build(**instead: str) -> bool:
        steps = {step: f"node stand-ins.mjs {instead.get(step, step)}"
                 for step in ("render", "encode", "poster", "vtt")}  # fmt: skip
        package = {"scripts": steps, "devDependencies": stamped["tools"]}
        (folder / "package.json").write_text(json.dumps(package), encoding="utf-8")
        composition.write_bytes(composed)
        install(stamped["tools"])
        record.unlink(missing_ok=True)
        done = subprocess.run(["node", "build.mjs"], cwd=folder, capture_output=True, text=True,
                              timeout=120)  # fmt: skip
        assert (done.returncode == 0) == record.is_file(), done.stderr
        return done.returncode == 0

    assert build(), "a build whose steps all succeeded was not recorded"
    assert unrendered(tmp_path) == []
    recorded = json.loads(record.read_text(encoding="utf-8"))["sources"]
    assert {f"media/video/{name}" for name in extra} < set(recorded)
    assert not [name for name in recorded if re.search(r"example|[#?]|node_modules", name)]
    assert not build(encode="fail"), "a record of a build one of whose steps failed"
    assert not build(poster="edit"), "a record of a composition changed during its build"
    assert not build(poster="upgrade"), "a record of a HyperFrames changed during its build"
    # A step that succeeds and writes nothing, with what an earlier build wrote still on disk.
    assert not build(render="nothing"), "a record of a film encoded from an earlier render"
    assert build()
    assert not build(encode="nothing"), "a record of a film an earlier build encoded"
    assert build()
    assert not build(poster="nothing"), "a record of a still an earlier build cut"


@each_page
def test_each_villain_on_the_landing_page_is_named_with_the_gate_the_banner_gives_it(
    each: Path,
) -> None:
    brand = script("brand_assets", ROOT / "tools" / "brand_assets.py")
    cards = re.findall(r'<li class="foe">(.*?)</li>', page(each), re.DOTALL)
    shown = {
        re.search(r"img/brand/([a-z-]+)-light\.svg", card).group(1):
            re.search(r'<span class="gate">(G\d+)</span>', card).group(1)
        for card in cards
    }  # fmt: skip
    assert shown == dict(brand.CAST)


@each_page
def test_the_status_on_the_landing_page_has_the_readmes_numbers(each: Path) -> None:
    """Each number of the page's status is one the README's Status gives in the two items
    the page repeats, the real paper and the measured set, and a
    translation's status has each number the English one has. A number changed in the README
    and not here fails; a sentence changed around the same number does not, which a reader
    of the diff has to see."""

    def status_of(text: str) -> str:
        return text.split('<section id="status">', 1)[1].split("</section>", 1)[0]

    status = status_of(page(each))
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    evidence = readme.split("\n## Status\n", 1)[1].split("\n- **`audit`**", 1)[0]
    numbers = re.findall(r"\d[\d,.]*\d|\d", re.sub(r"<[^>]+>", " ", status))
    assert numbers
    english = re.findall(r"\d[\d,.]*\d|\d", re.sub(r"<[^>]+>", " ", status_of(page())))
    assert sorted(numbers) == sorted(english), "the translation's numbers are not the page's"
    scope = "740 references of 16 published open-access pharmacology and epidemiology papers"
    flat = " ".join(re.sub(r"<[^>]+>", " ", status).split())
    assert scope in " ".join(evidence.split()), scope
    assert each != PAGE or scope in flat, scope
    for number in numbers:
        assert re.search(rf"(?<![\d,.]){re.escape(number)}(?![\d,]|\.\d)", evidence), (
            f"the landing page's status says {number}; the README's Status does not"
        )


@each_page
def test_the_commands_on_the_landing_page_are_the_readmes(each: Path) -> None:
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    fenced = {block.strip() for block in re.findall(r"```bash\n(.*?)```", readme, re.DOTALL)}
    blocks = re.findall(r"<pre><code>(.*?)</code></pre>", page(each), re.DOTALL)
    assert blocks
    for block in blocks:
        assert html.unescape(block).strip() in fenced, f"not a command of the README: {block}"


def test_the_checks_of_the_site_open_the_audit_page_where_the_build_puts_it() -> None:
    build = build_script()
    check = script("web_check", WEB / "test" / "check.py")
    assert check.AUDIT == build.AUDIT
    browser = (WEB / "test" / "browser.mjs").read_text(encoding="utf-8")
    assert f'const AUDIT = "/{build.AUDIT}/";' in browser


# ------------------------------------------------------------------- what a search engine reads


def meta(text: str, name: str) -> str:
    """The content of the one meta element of that name or property."""
    (found,) = re.findall(rf'<meta (?:name|property)="{re.escape(name)}" content="([^"]*)">', text)
    return html.unescape(found)


@each_page
def test_each_page_gives_its_own_address_as_the_one_to_list(each: Path) -> None:
    text = page(each)
    assert build_script().CANONICAL.findall(text) == [address(where(each))]
    assert meta(text, "og:url") == address(where(each))


def test_the_english_page_alone_keeps_googles_verification_tag() -> None:
    """Google reads it at the site's root and drops the site's registration once it is gone.
    Not on the audit page, which other hosts serve as it is, nor in the guides' frame."""
    tag = ('<meta name="google-site-verification" '
           'content="uvUot8DjYMxU7lV5AUmnN7I-y_f_CqZRde4M9v-7wMI">')  # fmt: skip
    assert page().split("<body>")[0].count(tag) == 1
    for each in (*PAGES, WEB / "index.html", WEB / "guide.html"):
        assert page(each).count("google-site-verification") == (each == PAGE), each


@each_page
def test_the_data_for_search_engines_says_what_the_page_says(each: Path) -> None:
    """The block of schema.org data names the software, its price and its licence, and says
    it is alpha, as the page's Status does. It is one block on every page but for its
    description, which is the page's own. It gives no rating and no review, of which there are
    none, and no version, which would be a fifth place for the release number."""

    def data(text: str) -> dict:
        (block,) = re.findall(
            r'<script type="application/ld\+json">\n(.*?)\n</script>', text, re.DOTALL)  # fmt: skip
        return json.loads(block)

    text, said = page(each), data(page(each))
    assert said.pop("description") == meta(text, "description")
    english = data(page())
    del english["description"]
    assert said == english
    assert (said["@context"], said["@type"]) == ("https://schema.org", "SoftwareApplication")
    assert (said["name"], said["url"]) == ("manuscript-guard", address("."))
    assert said["image"] == meta(text, "og:image")
    assert said["offers"] == {"@type": "Offer", "price": 0}
    assert said["creativeWorkStatus"] == "Alpha"
    assert "It is alpha." in page()
    assert said["license"] == f"{REPOSITORY}/blob/main/LICENSE"
    assert (ROOT / "LICENSE").read_text(encoding="utf-8").startswith("MIT License")
    least = re.search(r'^requires-python = ">=([0-9.]+)"$',
                      (ROOT / "pyproject.toml").read_text(encoding="utf-8"), re.MULTILINE)
    assert said["softwareRequirements"] == f"Python {least.group(1)} or later"
    assert f"<p>With {said['softwareRequirements']}:</p>" in page()
    systems = {"ubuntu": "Linux", "windows": "Windows", "macos": "macOS"}
    ci = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    tested = re.search(r"^ +os: \[([^\]]+)\]$", ci, re.MULTILINE).group(1)
    assert set(said["operatingSystem"].split(", ")) == {
        systems[runner.strip().removesuffix("-latest")] for runner in tested.split(",")
    }
    for listed in said["sameAs"]:
        assert f'href="{listed}"' in text, f"{listed} is not a link of the page"
    assert not {"aggregateRating", "review", "softwareVersion"} & set(said)


def lane(each: Path, name: str) -> str:
    """The words of one of a page's three lanes: the gates, an agent, a person."""
    found = re.search(rf'<li class="lane {name}">.*?<p>(.*?)</p>', page(each), re.DOTALL)
    return " ".join(html.unescape(found.group(1)).split())


#: How the agent's lane starts to speak of hooks, and what it says of the tools without any,
#: in each page's language.
HOOKS = {".": ("Hooks catch", "with no hooks"), "ja": ("フック（hook）", "フックはありません"),
         "zh": ("钩子（hook）", "没有钩子")}  # fmt: skip


@each_page
def test_each_page_names_the_agent_tools_and_the_providers_there_are(each: Path) -> None:
    """The agent's lane names the tools of docs/agent-tools.md that have hooks, then speaks of
    the hooks, then names the tools without, then says they have none; the gates' lane names
    each provider `review --run` has built in."""
    from manuscript_guard.panel.providers import PRESETS

    rows = re.findall(r"^\| ([^|]+) \| (?:plugin|copy) \| [^|]+ \| (five|none)\b",
                      (ROOT / "docs" / "agent-tools.md").read_text(encoding="utf-8"),
                      re.MULTILINE)  # fmt: skip
    # The skills on their own are a second plugin of Claude Code, which has the first.
    hooks = {tool: given == "five" for tool, given in rows if "`" not in tool}
    words = lane(each, "agent")
    first = {tool: words.index(tool) for tool in hooks}
    having = [first[tool] for tool in hooks if hooks[tool]]
    lacking = [first[tool] for tool in hooks if not hooks[tool]]
    some, none = (words.index(said) for said in HOOKS[where(each)])
    assert max(having) < some < min(lacking) and max(lacking) < none
    names = {"openai": "OpenAI", "anthropic": "Anthropic", "gemini": "Gemini",
             "mistral": "Mistral", "deepseek": "DeepSeek", "moonshot": "Kimi", "kimi": "Kimi",
             "moonshot-cn": "Kimi", "openrouter": "OpenRouter", "ollama": "Ollama"}  # fmt: skip
    assert set(names) == set(PRESETS), "a provider was added or taken away: say so on the pages"
    for name in names.values():
        assert name in lane(each, "gates"), name


def test_the_english_pages_lists_name_no_other_agent_tool_or_provider() -> None:
    """Each of the lists is compared whole, so that one added to it fails. A sentence after
    the lists is not read."""
    plugin, copied = re.search(r"^(.+?), with a skill for each step, .* them\. (.+?) can take a "
                               r"copy of the skills", lane(PAGE, "agent")).groups()  # fmt: skip
    reviewers, own = re.search(r"read by models from (.+?), or by one on your own computer with "
                               r"(\w+)\.$", lane(PAGE, "gates")).groups()  # fmt: skip
    parts = r", | and | or "
    assert re.split(parts, plugin) == ["Claude Code", "Codex"]
    assert re.split(parts, copied) == ["Gemini CLI", "Mistral Vibe", "Kimi Code CLI"]
    assert [*re.split(parts, reviewers), own] == [
        "OpenAI", "Anthropic", "Google (Gemini)", "Mistral", "DeepSeek", "Moonshot (Kimi)",
        "OpenRouter", "Ollama"]  # fmt: skip


def listed_in(sitemap: bytes) -> dict[str, dict[str, str]]:
    """Each page a sitemap lists, by its address, with its alternates by their language."""
    from xml.etree import ElementTree

    space = {"s": "http://www.sitemaps.org/schemas/sitemap/0.9",
             "x": "http://www.w3.org/1999/xhtml"}  # fmt: skip
    return {
        url.find("s:loc", space).text: {
            link.get("hreflang"): link.get("href") for link in url.findall("x:link", space)}
        for url in ElementTree.fromstring(sitemap).findall("s:url", space)}  # fmt: skip


@pytest.mark.skipif(shutil.which("pandoc") is None, reason="pandoc is not installed")
def test_the_sitemap_lists_each_page_built_with_its_translations(tmp_path: Path) -> None:
    """It is read from the pages the build wrote, so that a page added to the site is listed
    with no second list to keep: those of the landing page, each with the alternates its own
    head gives; the guides; the audit page once it is built; and another page there."""
    build = build_script()
    site = tmp_path / "site"
    assert build.main(["--landing", "--out", str(site)]) == 0
    pages = {address(folder): alternates() for folder in LANGUAGES} | {
        address(f"{build.GUIDES_AT}/{name}".rstrip("/")): {} for name in ("", *build.GUIDES)}
    assert listed_in((site / "sitemap.xml").read_bytes()) == pages
    (site / build.AUDIT).mkdir()
    shutil.copyfile(WEB / "index.html", site / build.AUDIT / "index.html")
    added = site / "guides" / "one"
    added.mkdir(parents=True)
    (added / "index.html").write_text(
        f'<link rel="canonical" href="{address("guides/one")}">', encoding="utf-8")  # fmt: skip
    build.mapped(site)
    assert listed_in((site / "sitemap.xml").read_bytes()) == pages | {
        address(build.AUDIT): {}, address("guides/one"): {}}  # fmt: skip


@pytest.mark.parametrize("folder, given", [("ja", None), ("ja", "."), ("audit", "audit")])
def test_a_page_that_gives_another_address_than_its_own_stops_the_build(
    tmp_path: Path, folder: str, given: str | None
) -> None:
    """One with no canonical link, one with another page's, and the audit page with any: the
    file is the one each journal that hosts the page serves."""
    build = build_script()
    build.landing(tmp_path)
    (tmp_path / build.AUDIT).mkdir()
    shutil.copyfile(WEB / "index.html", tmp_path / build.AUDIT / "index.html")
    build.sitemap(tmp_path)
    changed = tmp_path / folder / "index.html"
    link = "" if given is None else f'<link rel="canonical" href="{address(given)}">'
    changed.write_text(
        build.CANONICAL.sub("", page(changed)).replace("</head>", f"{link}</head>"),
        encoding="utf-8")  # fmt: skip
    with pytest.raises(SystemExit, match="its canonical link says otherwise"):
        build.sitemap(tmp_path)


def test_a_link_to_the_audit_page_is_drawn_as_a_card_that_says_what_the_page_says() -> None:
    """Its title and words are the page's, and its picture is the landing page's social
    preview, with the same words. The page gives no address as its own: the file is served
    byte for byte by each journal that hosts the page, where an address on this site would
    send a search engine, or the reader of a shared link, away from the journal's page."""
    text = (WEB / "index.html").read_text(encoding="utf-8")
    assert meta(text, "og:title") == html.unescape(
        re.search(r"<title>([^<]+)</title>", text).group(1))  # fmt: skip
    assert meta(text, "og:description") == meta(text, "description")
    for name in ("og:type", "og:image", "og:image:width", "og:image:height", "og:image:alt",
                 "twitter:card"):  # fmt: skip
        assert meta(text, name) == meta(page(), name), name
    assert not build_script().CANONICAL.search(text)
    assert 'property="og:url"' not in text


# --------------------------------------------------------------------------- translations


def test_each_translation_is_one_the_site_builds() -> None:
    """A folder of web/landing with a page in it is a translation web/build.py copies, and
    each it copies is there: one left out of TRANSLATIONS would be held here and never
    served."""
    build = build_script()
    assert [where(each) for each in TRANSLATED] == sorted(build.TRANSLATIONS)
    assert set(build.TRANSLATIONS) | {"."} == set(LANGUAGES)


def address(folder: str) -> str:
    """The whole address a page of the landing page is served at, by its folder."""
    return build_script().SITE + ("" if folder == "." else f"{folder}/")


def alternates() -> dict[str, str]:
    """What each page gives as its alternates: every page by its language, and the English
    one for a reader whose language is none of them."""
    return {language: address(folder) for folder, language in LANGUAGES.items()} | {
        "x-default": address(".")}  # fmt: skip


@each_page
def test_each_page_says_its_language_and_leads_to_the_others(each: Path) -> None:
    """The page declares its language, names every page as an alternate in its language by its
    whole address, which a search engine asks for (Google leaves a relative one unread), and
    its switch shows its own language as plain text and the others as links."""
    text = page(each)
    own = LANGUAGES[where(each)]
    assert re.search(rf'<html lang="{own}">', text), f"{where(each)} does not say it is {own}"
    assert dict(build_script().ALTERNATE.findall(text)) == alternates()
    switch = re.search(r'<span class="langs">(.*?)</span>\s*</nav>', text, re.DOTALL).group(1)
    assert re.search(rf'<span lang="{own}" aria-current="page">', switch)
    linked = re.findall(r'<a href="[^"]+" hreflang="([^"]+)" lang="([^"]+)">', switch)
    assert sorted(code for code, again in linked if code == again) == sorted(
        set(LANGUAGES.values()) - {own}
    )


def markup(text: str) -> dict[str, object]:
    """What a translation keeps of the English page: its ids, the classes of its elements in
    order, the pictures and media it names, its links to the guides and those to other
    sites."""
    named = sorted(set(re.findall(r'(?:src|srcset|poster)="(?:\.\./)?([^"]+)"', text)))
    return {
        "ids": re.findall(r'\sid="([^"]+)"', text),
        "classes": [name for name in re.findall(r'\sclass="([^"]+)"', text)
                    if name not in {"langs", "translated"}],  # fmt: skip
        "pictures": [name for name in named if not re.search(r"vord\.[a-z-]+\.vtt$", name)],
        "guides": re.findall(r'href="(?:\.\./)?(guides/[^"]*)"', text),
        "elsewhere": sorted(one for one in set(re.findall(r'href="(https://[^"]+)"', text))
                            if not one.startswith(build_script().SITE)),  # fmt: skip
    }


@pytest.mark.parametrize("each", TRANSLATED, ids=where)
def test_a_translation_keeps_the_english_pages_markup(each: Path) -> None:
    """A section, a picture or a link added to the English page and not to a translation
    fails here, so that a translation cannot fall behind without a word; its words are its
    translator's to keep."""
    english, translated = markup(page()), markup(page(each))
    for part, kept in english.items():
        assert translated[part] == kept, f"{where(each)}: its {part} are not the English page's"


@pytest.mark.parametrize("each", TRANSLATED, ids=where)
def test_a_translations_captions_keep_the_times_and_the_page_lists_them(each: Path) -> None:
    """Its captions file has the English file's cues at the same times, in its language, and
    its track is the one shown first; the page's list of the video's words is its file's."""
    _, whole = video(each)
    own = LANGUAGES[where(each)]
    track = re.search(rf'<track kind="captions" src="\.\./media/(vord\.{where(each)}\.vtt)" '
                      rf'srclang="{own}" label="[^"]+" default>', whole)  # fmt: skip
    assert track, f"{where(each)}'s video has no captions of its own shown first"
    english = cues((LANDING / "media" / "vord.en.vtt").read_text(encoding="utf-8"))
    translated = cues((LANDING / "media" / track.group(1)).read_text(encoding="utf-8"))
    assert [cue[:2] for cue in translated] == [cue[:2] for cue in english]
    listed = re.search(r'<ol class="words">(.*?)</ol>', page(each), re.DOTALL).group(1)
    items = [" ".join(html.unescape(re.sub(r"<[^>]+>", "", item)).split())
             for item in re.findall(r"<li>(.*?)</li>", listed, re.DOTALL)]  # fmt: skip
    assert items == [words for _, _, words in translated]


@pytest.mark.parametrize("each", TRANSLATED, ids=where)
def test_a_translation_counts_the_gates_there_are(each: Path) -> None:
    """The English page's count is held by tests/test_docs.py; a translation writes it in
    figures, the first number of the gates' lane."""
    import importlib
    import pkgutil

    import manuscript_guard.gates

    gates = {
        getattr(importlib.import_module(f"manuscript_guard.gates.{module.name}"), "GATE", None)
        for module in pkgutil.iter_modules(manuscript_guard.gates.__path__)
    } - {None}
    lane = re.search(r'<li class="lane gates">.*?<p>(.*?)</p>', page(each), re.DOTALL).group(1)
    assert re.search(r"\d+", lane).group() == str(len(gates))
