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
    """It runs no script and sends nothing. A style written into the page, as an attribute or
    an element, would be refused by its own policy and the page would show unstyled, so there
    is none; and the policy comes before the first thing the page loads."""
    text = page(each)
    policy = re.search(r'http-equiv="Content-Security-Policy" content="([^"]+)"', text).group(1)
    rules = {rule.split()[0]: rule.split()[1:] for rule in policy.split(";") if rule.strip()}
    assert rules == {
        "default-src": ["'none'"], "img-src": ["'self'"], "style-src": ["'self'"],
        "media-src": ["'self'"], "base-uri": ["'none'"], "form-action": ["'none'"],
    }
    assert text.index("Content-Security-Policy") < text.index("<link")
    assert "<script" not in text.lower()
    assert not re.search(r"<style|\sstyle=", text, re.IGNORECASE)


@each_page
def test_each_link_of_the_landing_page_leads_somewhere_once_the_site_is_built(
    tmp_path: Path, each: Path
) -> None:
    """A relative address names a file of the built site, from the page's own folder, or the
    audit page's folder; a fragment, an id of the page; a link into the repository, a file
    there; and an address on the site itself, such as the social preview a card is drawn
    from, a file built."""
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


#: What media/video/stamp.mjs records of package.json: the versions that render the film and the
#: commands that make it.
STAMPED_TOOLS = ("hyperframes", "gsap")
STAMPED_STEPS = ("render", "encode", "poster")
#: A file the composition loads: by src= or href=, or by url() in a style, quoted or not, as
#: stamp.mjs reads it.
LOADS = r"""(?:\b(?:src|href)\s*=\s*["']?|\burl\(\s*["']?)([^"'()\s>]+)"""


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def unrendered(root: Path) -> list[str]:
    """What differs from media/video/rendered.json, which stamp.mjs writes as the film is built:
    each file the film is made from or made into whose digest is not the one recorded, and the
    lists, versions and commands the record no longer matches."""
    folder = root / "media" / "video"
    stamped = json.loads((folder / "rendered.json").read_text(encoding="utf-8"))
    composed = (folder / "index.html").read_text(encoding="utf-8")
    package = json.loads((folder / "package.json").read_text(encoding="utf-8"))
    loaded = {name for name in re.findall(LOADS, composed)
              if not re.match(r"node_modules/|#|data:", name)}  # fmt: skip
    opening, whole = video(root / "web" / "landing" / "index.html")
    shown = (re.search(r'\sposter="([^"]+)"', opening).group(1),
             re.search(r'<source\b[^>]*\ssrc="([^"]+)"', whole).group(1))  # fmt: skip
    sources = sorted(f"media/video/{name}" for name in {"index.html", *loaded})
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
    for loads in (before.replace('src="assets/', 'src="assets/new-', 1),
                  before + "<style>p { background: url('assets/x.svg') }</style>"):  # fmt: skip
        composition.write_bytes(loads.encode("utf-8"))
        assert "the files the composition loads" in unrendered(tmp_path)


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_stamp_records_only_a_film_made_by_the_build_it_saw_begin(tmp_path: Path) -> None:
    """`npm run build` begins with `stamp.mjs --begin` and ends with `stamp.mjs`, which writes
    the record only when the render, the film and the still were made after that beginning,
    from the sources, versions and commands noted there. Run on its own after a pin, a command
    or the film changed, it would record a film it never saw made, and refuses instead."""
    stamped = json.loads((ROOT / "media" / "video" / "rendered.json").read_text(encoding="utf-8"))
    for name in ("media/video/stamp.mjs", "media/video/package.json", "web/landing/index.html",
                 *stamped["sources"], *stamped["film"]):  # fmt: skip
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_bytes((ROOT / name).read_bytes())
    folder = tmp_path / "media" / "video"

    def install(versions: dict[str, str]) -> None:
        for tool, version in versions.items():
            (folder / "node_modules" / tool).mkdir(parents=True, exist_ok=True)
            (folder / "node_modules" / tool / "package.json").write_text(
                json.dumps({"name": tool, "version": version}), encoding="utf-8")

    def stamp(*args: str) -> bool:
        done = subprocess.run(["node", "stamp.mjs", *args], cwd=folder, capture_output=True,
                              text=True, timeout=60)  # fmt: skip
        return done.returncode == 0

    def build() -> None:
        """What render, encode and poster leave behind, in their order."""
        (folder / "renders").mkdir(exist_ok=True)
        (folder / "renders" / "vord-raw.mp4").write_bytes(b"raw")
        for name in stamped["film"]:
            (tmp_path / name).write_bytes((tmp_path / name).read_bytes())

    install(stamped["tools"])
    assert not stamp(), "a record written though no build began"
    assert stamp("--begin")
    build()
    assert stamp(), "a build that began and ended was not recorded"
    assert unrendered(tmp_path) == []
    assert not stamp(), "a second record of the same build"
    package = folder / "package.json"
    before = package.read_bytes()
    after = before.replace(b"-crf 18", b"-crf 20", 1)
    assert after != before, "the encode command no longer says -crf 18"
    for change in (lambda: package.write_bytes(after),
                   lambda: install({"hyperframes": "0.0.1"}),
                   lambda: (folder / "index.html").write_bytes(b"<!-- changed -->")):  # fmt: skip
        assert stamp("--begin")
        build()
        change()
        assert not stamp(), "a record of a build whose sources or tools changed before it ended"
        package.write_bytes(before)
        install(stamped["tools"])
        (folder / "index.html").write_bytes((ROOT / "media" / "video" / "index.html").read_bytes())
    assert stamp("--begin")
    (folder / "renders" / "vord-raw.mp4").write_bytes(b"raw")
    assert not stamp(), "a record of a film older than its render"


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
    """Each number of the page's status is one the README's box of evidence gives, and a
    translation's status has each number the English one has. A number changed in the README
    and not here fails; a sentence changed around the same number does not, which a reader
    of the diff has to see."""

    def status_of(text: str) -> str:
        return text.split('<section id="status">', 1)[1].split("</section>", 1)[0]

    status = status_of(page(each))
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    box = readme.split("> **What it rests on so far.**", 1)[1].split("[Status](#status)", 1)[0]
    numbers = re.findall(r"\d[\d,.]*\d|\d", re.sub(r"<[^>]+>", " ", status))
    assert numbers
    english = re.findall(r"\d[\d,.]*\d|\d", re.sub(r"<[^>]+>", " ", status_of(page())))
    assert sorted(numbers) == sorted(english), "the translation's numbers are not the page's"
    scope = "740 references of 16 published open-access pharmacology and epidemiology papers"
    flat = " ".join(re.sub(r"<[^>]+>", " ", status).split())
    assert scope in " ".join(box.replace(">", " ").split()), scope
    assert each != PAGE or scope in flat, scope
    for number in numbers:
        assert re.search(rf"(?<![\d,.]){re.escape(number)}(?![\d,]|\.\d)", box), (
            f"the landing page's status says {number}; the README's box does not"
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


# --------------------------------------------------------------------------- translations


def test_each_translation_is_one_the_site_builds() -> None:
    """A folder of web/landing with a page in it is a translation web/build.py copies, and
    each it copies is there: one left out of TRANSLATIONS would be held here and never
    served."""
    build = build_script()
    assert [where(each) for each in TRANSLATED] == sorted(build.TRANSLATIONS)
    assert set(build.TRANSLATIONS) | {"."} == set(LANGUAGES)


@each_page
def test_each_page_says_its_language_and_leads_to_the_others(each: Path) -> None:
    """The page declares its language, names every page as an alternate in its language,
    and its switch shows its own language as plain text and the others as links."""
    text = page(each)
    own = LANGUAGES[where(each)]
    assert re.search(rf'<html lang="{own}">', text), f"{where(each)} does not say it is {own}"
    alternate = r'<link rel="alternate" hreflang="([^"]+)" href="([^"]+)">'
    alternates = dict(re.findall(alternate, text))
    assert set(alternates) == set(LANGUAGES.values())
    for folder, language in LANGUAGES.items():
        assert posixpath.normpath(posixpath.join(where(each), alternates[language])) == folder
    switch = re.search(r'<span class="langs">(.*?)</span>\s*</nav>', text, re.DOTALL).group(1)
    assert re.search(rf'<span lang="{own}" aria-current="page">', switch)
    linked = re.findall(r'<a href="[^"]+" hreflang="([^"]+)" lang="([^"]+)">', switch)
    assert sorted(code for code, again in linked if code == again) == sorted(
        set(LANGUAGES.values()) - {own}
    )


def markup(text: str) -> dict[str, object]:
    """What a translation keeps of the English page: its ids, the classes of its elements in
    order, the pictures and media it names, and its links to other sites."""
    named = sorted(set(re.findall(r'(?:src|srcset|poster)="(?:\.\./)?([^"]+)"', text)))
    return {
        "ids": re.findall(r'\sid="([^"]+)"', text),
        "classes": [name for name in re.findall(r'\sclass="([^"]+)"', text)
                    if name not in {"langs", "translated"}],  # fmt: skip
        "pictures": [name for name in named if not re.search(r"vord\.[a-z-]+\.vtt$", name)],
        "elsewhere": sorted(set(re.findall(r'href="(https://[^"]+)"', text))),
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
