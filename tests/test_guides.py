"""The site's guides: pages of docs/ served under guides/, made by web/build.py (`guides`).

Each is its file of docs/ in the frame of web/guide.html, so a guide is changed in docs/.
These hold that each is served whole, under a policy that refuses what it does not need, with
its links leading where the repository's do.
"""

from __future__ import annotations

import html
import importlib.util
import posixpath
import re
import shutil
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web"
DOCS = ROOT / "docs"
needs_pandoc = pytest.mark.skipif(
    shutil.which("pandoc") is None, reason="pandoc is not installed")  # fmt: skip


def build_script():
    spec = importlib.util.spec_from_file_location("web_build_guides", WEB / "build.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


BUILD = build_script()


@pytest.fixture(scope="module")
def site(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The landing page and the guides, as the site serves them."""
    out = tmp_path_factory.mktemp("site")
    BUILD.landing(out)
    BUILD.guides(out)
    return out


def served(site: Path) -> dict[str, str]:
    """Each page of guides/, the list of them among these, by its folder in the site."""
    return {path.parent.relative_to(site).as_posix(): path.read_text(encoding="utf-8")
            for path in (site / BUILD.GUIDES_AT).rglob("index.html")}  # fmt: skip


WORD = re.compile(r"[^\W_]+")


def shown(markup: str) -> list[str]:
    """The words and the numbers a page shows, in order."""
    return WORD.findall(html.unescape(re.sub(r"<[^>]*>", " ", markup)))


def typed(text: str) -> list[str]:
    """The words and the numbers a Markdown file types, in order, read here and not by pandoc,
    so that one the build loses is missed: all but where a link leads, the language a listing
    names, the number of a list's item and the words that stand for a drawing, which a page does
    not show as text."""
    text = re.sub(r"^<picture>.*?^</picture>", "", text, flags=re.MULTILINE | re.DOTALL)
    text = re.sub(r"^```\w+$", "```", text, flags=re.MULTILINE)
    text = re.sub(r"^ *\d+\. ", "", text, flags=re.MULTILINE)
    return WORD.findall(re.sub(r"(?<=\])\([^\s)]+\)", " ", text))


def ids(page: str) -> set[str]:
    return set(re.findall(r'\sid="([^"]+)"', page))


@needs_pandoc
def test_each_guide_is_its_file_of_docs_whole(site: Path) -> None:
    """The page says every word of the file, in its order, but for the line that leads back to
    the README, which the page's own header and footer stand for; and it names the file and
    the version."""
    package = (ROOT / "src" / "manuscript_guard" / "__init__.py").read_text(encoding="utf-8")
    version = re.search(r'^__version__ = "([^"]+)"', package, re.MULTILINE).group(1)
    last = ["Back", "to", "the", "README"]
    pages = served(site)
    assert set(pages) == {BUILD.GUIDES_AT, *(f"{BUILD.GUIDES_AT}/{one}" for one in BUILD.GUIDES)}
    for name, guide in BUILD.GUIDES.items():
        page = pages[f"{BUILD.GUIDES_AT}/{name}"]
        heading = re.search(r"<h1\b.*?</h1>", page, re.DOTALL).group(0)
        article = re.search(r"<article>(.*)</article>", page, re.DOTALL).group(1)
        whole = typed((DOCS / guide.file).read_text(encoding="utf-8"))
        assert shown(heading + article) == (whole[:-4] if whole[-4:] == last else whole), name
        foot = re.sub(r"<[^>]*>", "", page.split("<footer", 1)[1])
        assert f"docs/{guide.file} of the repository, as it stood at version {version}." in foot


@needs_pandoc
def test_a_guide_runs_nothing_and_loads_only_its_frames_files(site: Path) -> None:
    """No script and no style in the page, which its policy would refuse, and no picture named
    that is not a file of the site."""
    for folder, page in served(site).items():
        policy = re.search(r'http-equiv="Content-Security-Policy" content="([^"]+)"', page)
        rules = {rule.split()[0]: rule.split()[1:] for rule in policy.group(1).split(";")}
        assert rules == {"default-src": ["'none'"], "img-src": ["'self'"],
                         "style-src": ["'self'"], "base-uri": ["'none'"],
                         "form-action": ["'none'"]}, folder  # fmt: skip
        assert page.index("Content-Security-Policy") < page.index("<link")
        assert not re.search(r"<(script|style|iframe|form|object|embed)\b|\s(style|on\w+)=",
                             page, re.IGNORECASE), folder  # fmt: skip
        for named in re.findall(r'(?:src|srcset)="([^"]+)"', page):
            assert (site / folder / named).is_file(), f"{folder}: {named}"


@needs_pandoc
def test_a_drawing_in_a_guides_file_is_on_its_page(site: Path) -> None:
    """Each drawing the file shows, light and dark, is served as docs/img has it, with the words
    the file gives for a reader who cannot see it."""
    seen = 0
    for name, guide in BUILD.GUIDES.items():
        file = (DOCS / guide.file).read_text(encoding="utf-8")
        folder = f"{BUILD.GUIDES_AT}/{name}"
        page = (site / folder / "index.html").read_text(encoding="utf-8")
        article = re.search(r"<article>(.*)</article>", page, re.DOTALL).group(1)
        named = re.findall(r'(?:src|srcset)="img/([^"]+)"', file)
        assert re.findall(r'(?:src|srcset)="../../img/([^"]+)"', article) == named, name
        assert re.findall(r'alt="([^"]+)"', article) == re.findall(r'alt="([^"]+)"', file), name
        for one in named:
            kept = (DOCS / "img" / one).read_bytes()
            assert (site / folder / "../../img" / one).read_bytes() == kept, one
        seen += len(named)
    assert seen, "no drawing was read"


@needs_pandoc
def test_each_link_of_a_guide_leads_somewhere(site: Path) -> None:
    """One within the site, to a page built, at a heading it has; one into the repository, to
    what is there; and none to GitHub for a file that has its own page here, but the page's
    own."""
    pages = {folder: text for folder, text in served(site).items()}
    homes = {f"docs/{guide.file}": f"{BUILD.GUIDES_AT}/{name}"
             for name, guide in BUILD.GUIDES.items()}  # fmt: skip
    within = 0
    for folder, page in pages.items():
        for link in map(html.unescape, re.findall(r'href="([^"]+)"', page)):
            if link.startswith(BUILD.REPOSITORY + "/"):
                found = re.match(r"(blob|tree)/main/([^#]+)", link[len(BUILD.REPOSITORY) + 1:])
                if found is None:
                    continue  # its issues, its releases
                path = ROOT / found.group(2)
                assert path.is_file() if found.group(1) == "blob" else path.is_dir(), link
                assert homes.get(found.group(2), folder) == folder, f"{folder}: {link}"
                continue
            if link.startswith(BUILD.SITE):
                link = posixpath.relpath("/" + link.removeprefix(BUILD.SITE), "/" + folder)
            elif re.match(r"[a-z][a-z0-9+.-]*:", link):
                continue  # another site
            path, _, part = link.partition("#")
            leads = posixpath.normpath(posixpath.join(folder, path))
            assert not leads.startswith(".."), f"{folder}: {link}"
            if leads == BUILD.AUDIT:
                continue  # the audit page, which the whole site has
            target = site / leads
            assert (target if target.is_file() else target / "index.html").is_file(), link
            if part:
                assert part in ids(pages[leads]), f"{folder}: {link}: no such heading"
                within += 1
    assert within > len(pages), "no link to a heading was read"


#: A drawing as a guide's file writes it: the light file, and what else its tag says.
PICTURE = (
    '<picture>\n  <source media="(prefers-color-scheme: dark)" srcset="img/loop-dark.svg">\n'
    '  <img src="{}" width="860" alt="A drawing."{}>\n</picture>'
)


@needs_pandoc
@pytest.mark.parametrize(
    "typed, says",
    [("[a page](gone.md)", "links to gone.md, which is not there"),
     ("![a drawing](img/brand/banner-light.svg)", "shows a picture"),
     (PICTURE.format("img/gone.svg", ""), "shows img/gone.svg, which is not there"),
     (PICTURE.format("img/../../README.svg", ""), "holds HTML, <picture>"),
     (PICTURE.format("https://example.org/a.svg", ""), "holds HTML, <picture>"),
     (PICTURE.format("img/loop-light.svg", ' onload="x()"'), "holds HTML, <picture>"),
     ("from <names> here", "holds HTML, <names>,"),
     ("<script>alert(1)</script>", "holds HTML, <script>"),
     ("text\n\n<style>p{}</style>", "holds HTML, <style>")],
)  # fmt: skip
def test_a_guide_that_would_be_served_broken_stops_the_build(
    tmp_path: Path, monkeypatch, typed: str, says: str
) -> None:
    """A link to nothing, a picture no one copies, a drawing that is not there or not of
    docs/img, and HTML: a placeholder in angle brackets,
    which GitHub hides from its reader, as much as a script. In code each is words."""
    (tmp_path / "one.md").write_text(f"# One\n\n{typed}\n", encoding="utf-8")
    monkeypatch.setattr(BUILD, "DOCS", tmp_path)
    monkeypatch.setattr(BUILD, "GUIDES", {"one": BUILD.Guide("one.md", "One", "One page.")})
    with pytest.raises(SystemExit, match=says):
        BUILD.guides(tmp_path / "site")
    (tmp_path / "one.md").write_text(f"# One\n\n```\n{typed}\n```\n", encoding="utf-8")
    BUILD.guides(tmp_path / "site")


@needs_pandoc
def test_each_guide_lists_its_sections_and_the_list_names_each_guide(site: Path) -> None:
    pages = served(site)
    for folder, page in pages.items():
        sections = re.findall(r'<h2 id="([^"]+)"', page)
        listed = re.search(r'<nav class="contents".*?</nav>', page, re.DOTALL)
        assert re.findall(r'href="#([^"]+)"', listed.group(0) if listed else "") == sections
        assert len(sections) >= 3 or folder == BUILD.GUIDES_AT, f"{folder}: a page of one piece"
    front = pages[BUILD.GUIDES_AT]
    assert re.findall(r'<a class="door" href="([^"]+)/">', front) == list(BUILD.GUIDES)


@needs_pandoc
def test_each_guide_says_what_it_is_to_a_search_engine(site: Path) -> None:
    """Its own address, and a title and a description no other page has, short enough to be
    shown whole, as a title of about 60 characters and a description of about 160 are: each
    title's own words come before the tool's name."""
    said = set()
    for folder, page in served(site).items():
        address = f"{BUILD.SITE}{folder}/"
        assert BUILD.CANONICAL.findall(page) == [address]
        assert f'<meta property="og:url" content="{address}">' in page
        title = html.unescape(re.search(r"<title>(.*) \| manuscript-guard</title>", page).group(1))
        about = html.unescape(re.search(r'name="description" content="([^"]*)"', page).group(1))
        assert len(title) <= 60 and 70 <= len(about) <= 160, (folder, len(title), len(about))
        said |= {title, about}
    assert len(said) == 2 * (len(BUILD.GUIDES) + 1)


def test_no_page_sends_a_reader_to_github_for_a_guide() -> None:
    """The landing page, in each language, links to the site's own page of a file that has one."""
    for page in (WEB / "landing").rglob("index.html"):
        text = page.read_text(encoding="utf-8")
        for guide in BUILD.GUIDES.values():
            assert f"/docs/{guide.file}" not in text, f"{page}: {guide.file} has a page here"
        assert re.search(r'href="(\.\./)?guides/"', text), f"{page} does not lead to the guides"
