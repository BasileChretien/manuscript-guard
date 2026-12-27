"""A document built offline is made with nothing fetched: `build --offline` and each command that
builds one, held to a server on this computer that writes down what it is asked."""

from __future__ import annotations

import base64
import re
import shutil
import socket
import subprocess
import threading
import zipfile
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from manuscript_guard.build import document, offline
from manuscript_guard.cli import main

needs_pandoc = pytest.mark.skipif(shutil.which("pandoc") is None, reason="pandoc is not installed")

#: A picture of one point.
PICTURE = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5E"
    "rkJggg=="
)
#: A style that prints a citation as [[its title]], which pandoc's own never does.
PARENT = """<?xml version="1.0" encoding="utf-8"?>
<style xmlns="http://purl.org/net/xbiblio/csl" class="in-text" version="1.0"><info>
<title>A style</title><id>style</id><updated>2020-01-01T00:00:00+00:00</updated></info>
<citation><layout prefix="[[" suffix="]]"><text variable="title"/></layout></citation>
<bibliography><layout><text variable="title"/></layout></bibliography></style>"""
DEPENDENT = """<?xml version="1.0" encoding="utf-8"?>
<style xmlns="http://purl.org/net/xbiblio/csl" version="1.0"><info><title>A journal</title>
<id>{parent}/journal</id><link href="{parent}" rel="independent-parent"/>
<updated>2020-01-01T00:00:00+00:00</updated></info></style>"""


class _Web(BaseHTTPRequestHandler):
    """Gives whatever it is asked for, so that a build that asks is one that succeeds."""

    def do_GET(self) -> None:  # noqa: N802 - the name http.server looks for
        self.server.asked.append(self.path)
        self.send_response(200)
        self.end_headers()
        self.wfile.write(PICTURE if self.path.endswith(".png") else PARENT.encode())

    def log_message(self, *args) -> None:
        pass


@pytest.fixture
def web(monkeypatch) -> Iterator[ThreadingHTTPServer]:
    for proxy in ("http_proxy", "HTTP_PROXY", "all_proxy", "ALL_PROXY"):
        monkeypatch.delenv(proxy, raising=False)
    monkeypatch.setenv("no_proxy", "127.0.0.1")
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Web)
    server.asked = []
    server.at = f"http://127.0.0.1:{server.server_address[1]}"
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server
    server.shutdown()
    server.server_close()


@pytest.fixture
def paper(tmp_path: Path, monkeypatch) -> Path:
    """A small paper that cites one work."""
    monkeypatch.delenv("CI", raising=False)
    root = tmp_path / "small"
    assert main(["init", str(root), "--title", "A small paper"]) == 0
    (root / "literature").mkdir(exist_ok=True)
    (root / "literature" / "references.bib").write_text(
        "@article{a2020, title={A cited work}, author={Ada, B.}, year={2020}, journal={J}}\n",
        encoding="utf-8",
    )
    adds(root, "The work is cited [@a2020].")
    return root


def adds(root: Path, text: str) -> None:
    """The paper with `text` at its end."""
    main_text = root / "manuscript" / "main.md"
    main_text.write_text(main_text.read_text(encoding="utf-8") + f"\n{text}\n", encoding="utf-8")


def built(root: Path, *options: str) -> int:
    return main(["build", str(root), "--offline", "--skip-checks", *options])


#: The ways a paper has of placing a picture from the web, `{at}` its address without the
#: picture's name: in brackets, by a reference, by an entity, with the scheme in capitals.
PLACED = [
    "![The flow]({at}/flow.png)",
    "As ![the flow]({at}/flow.png) shows.",
    "![The flow][flow]\n\n[flow]: {at}/flow.png",
    "![The flow](&#104;ttp{after}/flow.png)",
    "![The flow](HTTP{after}/flow.png)",
]


@needs_pandoc
@pytest.mark.parametrize("placed", PLACED)
def test_a_picture_of_the_web_stops_an_offline_build_that_asks_for_nothing(
    placed: str, web: ThreadingHTTPServer, paper: Path, capsys
) -> None:
    adds(paper, placed.format(at=web.at, after=web.at.removeprefix("http")))
    assert built(paper) == 2
    said = capsys.readouterr().err
    assert "/flow.png" in said and "save the picture in the project" in said
    assert web.asked == []
    assert not list((paper / "build").glob("*.docx"))


@needs_pandoc
def test_a_refused_build_leaves_the_word_file_of_the_last_one(
    web: ThreadingHTTPServer, paper: Path
) -> None:
    """As a picture on another computer does: nothing is written, moved or copied."""
    assert built(paper) == 0
    before = {one: one.read_bytes() for one in (paper / "build").glob("*.docx")}
    adds(paper, f"![The flow]({web.at}/flow.png)")
    assert built(paper) == 2
    assert {one: one.read_bytes() for one in (paper / "build").glob("*.docx")} == before
    assert before and web.asked == []


@needs_pandoc
def test_a_picture_the_text_does_not_place_is_stopped_as_pandoc_asks_for_it(
    web: ThreadingHTTPServer, paper: Path, capsys
) -> None:
    """A bibliography's entry can place one, which no reading of the text finds: pandoc is kept
    from asking, and what it says of that is a refusal, not a warning beside a Word file."""
    bib = paper / "literature" / "references.bib"
    entry = bib.read_text(encoding="utf-8")
    bib.write_text(entry.replace("cited work", rf"\includegraphics{{{web.at}/bib.png}} work"),
                   encoding="utf-8")  # fmt: skip
    assert built(paper) == 2
    assert f"{web.at}/bib.png" in capsys.readouterr().err
    assert web.asked == []
    assert not list((paper / "build").glob("*.docx"))


@needs_pandoc
def test_a_supplement_with_a_picture_of_the_web_is_not_made_and_submit_stops(
    web: ThreadingHTTPServer, paper: Path, capsys
) -> None:
    """As for any supplement that cannot be made: `build` makes the paper and says so."""
    folder = paper / "manuscript" / "supplementary"
    folder.mkdir(exist_ok=True)
    (folder / "tables.md").write_text(f"# More\n\n![The flow]({web.at}/flow.png)\n",
                                      encoding="utf-8")  # fmt: skip
    assert built(paper) == 0
    assert main(["submit", str(paper), "--offline", "--skip-checks"]) == 2
    said = capsys.readouterr().err
    assert said.count("the supplement did not build: the text places a picture from the web") == 2
    assert f"{web.at}/flow.png" in said
    assert web.asked == []
    assert not (paper / "build" / "supplementary.docx").exists()


@needs_pandoc
def test_a_picture_kept_in_the_project_is_in_the_document(paper: Path) -> None:
    """What pandoc's `--sandbox` would have cost: it hides these from the Word writer."""
    (paper / "manuscript" / "flow.png").write_bytes(PICTURE)
    adds(paper, "![The flow](manuscript/flow.png)")
    assert built(paper) == 0
    (word,) = (paper / "build").glob("manuscript*.docx")
    with zipfile.ZipFile(word) as archive:
        assert [one for one in archive.namelist() if one.startswith("word/media/")]


# ------------------------------------------------------------- a box that is a file of its own

#: The pictures a box's own rule does not see, which reads `![...](` alone: by a reference, and
#: with a bracket in the description.
IN_A_BOX = ["![The flow][flow]\n\n[flow]: {at}/flow.png", "![Flow [1]]({at}/flow.png)"]


@pytest.fixture
def boxed(tmp_path: Path, monkeypatch) -> Path:
    """A small paper that cites nothing, for a journal that takes its highlights as a file of
    their own. Its live build asks Zotero nothing, and is given a filter that does nothing."""
    empty = tmp_path / "none.lua"
    empty.write_text("return {}\n", encoding="utf-8")
    monkeypatch.setattr(document, "ensure_zotero_lua", lambda _cache: empty)
    monkeypatch.delenv("CI", raising=False)
    root = tmp_path / "small"
    assert main(["init", str(root), "--title", "A small paper"]) == 0
    journals = root / "profiles" / "journals"
    journals.mkdir(parents=True, exist_ok=True)
    (journals / "one.yaml").write_text(
        "schema: manuscript-guard/journal/1\nname: A journal\n"
        "source_url: https://example.invalid/instructions\nretrieved_on: 2026-08-03\n"
        "boxes:\n  - {id: highlights, heading: ^highlights$, file: separate}\n",
        encoding="utf-8",
    )
    with (root / "paper.yaml").open("a", encoding="utf-8") as file:
        file.write("\ntarget_journal: one\n")
    adds(root, "# Highlights\n\n- One of them.")
    return root


def pictures(word: Path) -> list[str]:
    with zipfile.ZipFile(word) as archive:
        return [one for one in archive.namelist() if one.startswith("word/media/")]


@needs_pandoc
@pytest.mark.parametrize("placed", IN_A_BOX)
def test_a_box_s_picture_of_the_web_stops_an_offline_build_and_leaves_the_last_files(
    placed: str, web: ThreadingHTTPServer, boxed: Path, capsys
) -> None:
    assert built(boxed) == 0
    before = {one: one.read_bytes() for one in (boxed / "build").glob("*.docx*")}
    assert boxed / "build" / "highlights.docx" in before
    adds(boxed, placed.format(at=web.at))
    capsys.readouterr()
    assert built(boxed) == 2
    said = capsys.readouterr().err
    assert f"{web.at}/flow.png" in said and "save the picture in the project" in said
    assert web.asked == []
    assert {one: one.read_bytes() for one in (boxed / "build").glob("*.docx*")} == before


@needs_pandoc
@pytest.mark.parametrize("placed", IN_A_BOX)
def test_a_live_build_fetches_a_box_s_picture(
    placed: str, web: ThreadingHTTPServer, boxed: Path
) -> None:
    """As it does the paper's own: a box written without it said nothing (round 1 of #1297)."""
    adds(boxed, placed.format(at=web.at))
    assert main(["build", str(boxed), "--skip-checks"]) == 0
    assert web.asked == ["/flow.png"]
    assert pictures(boxed / "build" / "highlights.docx")


@needs_pandoc
def test_a_live_build_warns_of_a_picture_it_cannot_reach_in_a_box_and_in_the_paper(
    boxed: Path, monkeypatch, capsys
) -> None:
    """The box's file was written without its picture and nothing said so, where the same
    picture in the paper is a warning. Each is said at the document that lacks it."""
    for proxy in ("http_proxy", "HTTP_PROXY", "all_proxy", "ALL_PROXY"):
        monkeypatch.delenv(proxy, raising=False)
    with socket.socket() as held:  # bound and not listening, so a connection is refused
        held.bind(("127.0.0.1", 0))
        at = f"http://127.0.0.1:{held.getsockname()[1]}"
        adds(boxed, f"![Flow [1]]({at}/box.png)\n\n![Flow [2]]({at}/second.png)\n\n"
                    f"# Another box\n\n![The flow]({at}/paper.png)")  # fmt: skip
        capsys.readouterr()
        assert main(["build", str(boxed), "--skip-checks"]) == 0
    said = capsys.readouterr().out.replace("[WARNING]", "")
    in_box, in_paper = sorted(re.findall(r"\[WARN\] BUILD build.(\S+)([^\0]+?)(?=  \[|\Z)", said))
    assert (in_box[0], in_paper[0]) == ("highlights.docx", "manuscript.docx")
    # Each picture, where the first alone was named, and why it was not had (#1303).
    lacks = re.compile(r"fetch resource (\S+): ConnectionFailure\n")
    assert lacks.findall(in_box[1]) == [f"{at}/box.png", f"{at}/second.png"]
    assert lacks.findall(in_paper[1]) == [f"{at}/paper.png"]
    assert not pictures(boxed / "build" / "highlights.docx")


@needs_pandoc
def test_a_box_s_picture_that_no_reading_finds_is_stopped_as_pandoc_asks_for_it(
    web: ThreadingHTTPServer, boxed: Path, monkeypatch, capsys
) -> None:
    """None is known: the readings are taken away here, and pandoc is still kept from asking."""
    from manuscript_guard.build import elsewhere

    monkeypatch.setattr(elsewhere, "refuse_elsewhere", lambda *_, **__: None)
    adds(boxed, IN_A_BOX[0].format(at=web.at))
    assert built(boxed) == 2
    assert f"{web.at}/flow.png" in capsys.readouterr().err
    assert web.asked == []
    assert not (boxed / "build" / "highlights.docx").exists()


# ------------------------------------------------------------------------------- the style


def journal(folder: Path, parent: str) -> Path:
    """A style that depends on the one at `parent`."""
    folder.mkdir(exist_ok=True)
    style = folder / "journal.csl"
    style.write_text(DEPENDENT.format(parent=parent), encoding="utf-8")
    return style


@needs_pandoc
@pytest.mark.parametrize("latex", [(), ("--latex",)], ids=["word", "latex"])
@pytest.mark.parametrize("names", ["styles/parent", "styles/parent.csl"])
def test_a_style_whose_parent_is_not_kept_stops_an_offline_build(
    names: str, latex: tuple[str, ...], web: ThreadingHTTPServer, paper: Path, capsys
) -> None:
    style = journal(paper / "styles", f"{web.at}/{names}")
    assert built(paper, "--csl", str(style), *latex) != 0
    said = capsys.readouterr().err
    assert f"{web.at}/{names}" in said and "parent.csl" in said and "journal.csl" in said
    assert web.asked == []


@needs_pandoc
@pytest.mark.parametrize("folder", ["styles", "."], ids=["beside the style", "in the project"])
def test_a_parent_that_is_kept_formats_the_paper(
    folder: str, web: ThreadingHTTPServer, paper: Path
) -> None:
    style = journal(paper / "styles", f"{web.at}/styles/parent")
    (paper / folder / "parent.csl").write_text(PARENT, encoding="utf-8")
    assert built(paper, "--csl", str(style)) == 0
    (word,) = (paper / "build").glob("manuscript*.docx")
    with zipfile.ZipFile(word) as archive:
        assert "[[A cited work]]" in archive.read("word/document.xml").decode("utf-8")
    assert web.asked == []


@pytest.mark.parametrize("folder", ["csl", "csl/dependent"])
def test_a_parent_in_pandoc_s_own_folder_is_kept_too(
    folder: str, tmp_path: Path, monkeypatch
) -> None:
    """The last places pandoc looks in before it would ask, `getStyle` in its citeproc."""
    own = tmp_path / "pandoc"
    monkeypatch.setattr(document, "user_data_dir", lambda exe=None: own)
    style = journal(tmp_path / "styles", "https://styles.invalid/styles/parent")
    assert document.parent_not_kept(style, tmp_path) == (
        "https://styles.invalid/styles/parent", "parent.csl")  # fmt: skip
    (own / folder).mkdir(parents=True)
    (own / folder / "parent.csl").write_text(PARENT, encoding="utf-8")
    assert document.parent_not_kept(style, tmp_path) is None


@pytest.mark.parametrize("written", [PARENT, "no style at all", "<style/>"])
def test_a_style_that_depends_on_none_or_is_none_is_pandoc_s_to_read(
    written: str, tmp_path: Path
) -> None:
    style = tmp_path / "one.csl"
    style.write_text(written, encoding="utf-8")
    assert document.parent_not_kept(style, tmp_path) is None


# ------------------------------------------------------------------- what pandoc is kept from

#: What pandoc asks the web for by itself, each as the text and the options that have it ask.
ASKED: dict[str, tuple[str, list[str]]] = {
    "a picture": ("![x]({at}/a.png)", []),
    "a picture with no scheme": ("![x](//{host}/a.png)", []),
    "a title's picture": ("---\ntitle: '![x]({at}/a.png)'\n---\n\nx", []),
    "a style": ("---\ncsl: {at}/style\nreferences: [{{id: a, title: T}}]\n---\n\n[@a]",
                ["--citeproc"]),
    "a bibliography": ("---\nbibliography: {at}/a.bib\n---\n\n[@a]", ["--citeproc"]),
    "abbreviations": ("---\ncitation-abbreviations: {at}/a.json\n---\n\n[@a]", ["--citeproc"]),
}  # fmt: skip


@needs_pandoc
@pytest.mark.parametrize("what", ASKED)
def test_pandoc_run_offline_asks_for_nothing_and_what_it_wanted_is_named(
    what: str, web: ThreadingHTTPServer, tmp_path: Path
) -> None:
    """With the pandoc that is installed. The same run without the environment does ask."""
    text, options = ASKED[what]
    text = text.format(at=web.at, host=web.at.removeprefix("http://"))

    def run(env: dict[str, str] | None) -> str:
        command = ["pandoc", "-f", "markdown", "-o", str(tmp_path / "a.docx"), *options]
        return subprocess.run(command, input=text, capture_output=True, encoding="utf-8",
                              env=env, check=False).stderr  # fmt: skip

    printed = run(offline.environment())
    assert web.asked == []
    refusal = offline.stopped(printed)
    assert refusal is not None and web.at in str(refusal), printed
    assert offline.stopped(run(None)) is None
    assert len(web.asked) >= 1


def test_the_proxy_a_person_set_is_not_asked_either(monkeypatch) -> None:
    """In either spelling, which Linux and macOS can hold at once."""
    monkeypatch.setenv("HTTP_PROXY", "http://proxy.invalid:1")
    monkeypatch.setenv("KEPT", "as it is")
    given = offline.environment()
    proxies = {name: value for name, value in given.items() if name.lower() == "http_proxy"}
    assert proxies == {"http_proxy": offline.NO_ADDRESS} and given["KEPT"] == "as it is"


@pytest.mark.parametrize(("printed", "address"), [
    # pandoc 3.9.0.2, a warning and an error; and a line broken before what stopped it.
    ('[WARNING] Could not fetch resource http://a.org/x.png: InvalidUrlException "{}" "Invalid '
     'URL"\n  Replacing image with description.\n', "http://a.org/x.png"),
    ('Could not fetch http://a.org/style\nInvalidUrlException "{}" "Invalid URL"\n',
     "http://a.org/style"),
    ('[WARNING] Could not fetch resource\n  http://a.org/x.png:\n  InvalidUrlException "{}"\n',
     "http://a.org/x.png"),
    # Said in words no version is known to use: refused all the same, with what it said.
    ("The address http://a.org/x.png was refused by {}", "http://a.org/x.png"),
])  # fmt: skip
def test_what_was_asked_for_is_read_in_what_pandoc_prints(printed: str, address: str) -> None:
    refusal = offline.stopped(printed.replace("{}", offline.NO_ADDRESS))
    assert refusal is not None and address in str(refusal)


@pytest.mark.parametrize("printed", [
    "",
    "[WARNING] Citeproc: citation a not found\n",
    "[WARNING] Could not fetch resource flow.png: replacing image with description\n",
    '[WARNING] Could not fetch resource ftp://a.org/x.png: InvalidUrlException '
    '"ftp://a.org/x.png" "Invalid scheme"\n',
])  # fmt: skip
def test_any_other_warning_is_no_refusal(printed: str) -> None:
    assert offline.stopped(printed) is None


class _Refuses(BaseHTTPRequestHandler):
    """Gives no picture: a page that says so, or the same address again for ever. Each answer
    has a number of its own, as it has its hour."""

    def do_GET(self) -> None:  # noqa: N802 - the name http.server looks for
        self.server.asked.append(self.path)
        page = b"Not here.\n  Replacing image with this\n[WARNING] Nothing"
        self.send_response(302 if "loop" in self.path else 404)
        self.send_header("X-Answer", str(len(self.server.asked)))
        self.send_header("Location", self.path)
        self.send_header("Content-Length", str(len(page)))
        self.end_headers()
        self.wfile.write(page)

    def log_message(self, *args) -> None:
        pass


@needs_pandoc
def test_what_is_said_of_a_picture_that_was_not_had_is_the_same_at_each_run(
    web: ThreadingHTTPServer, tmp_path: Path
) -> None:
    """Its key is made of it, and pandoc prints the whole answer, its hour in it, or the number
    of a socket: a second build gave another key (round 1 of #1306)."""
    web.RequestHandlerClass = _Refuses
    with socket.socket() as held:  # bound and not listening, so a connection is refused
        held.bind(("127.0.0.1", 0))
        closed = f"127.0.0.1:{held.getsockname()[1]}"
        why = {f"{web.at}/gone.png": "404 Not Found", f"{web.at}/loop.png": "TooManyRedirects",
               f"http://{closed}/a.png": "ConnectionFailure",
               f"https://{closed}/b.png": "HostCannotConnect"}  # fmt: skip
        text = "\n\n".join(f"![A picture]({at})" for at in why)
        printed = [subprocess.run(
            ["pandoc", "-f", "markdown", "-o", str(tmp_path / "a.docx")], input=text,
            capture_output=True, encoding="utf-8", timeout=120, check=True).stderr
            for _run in range(2)]  # fmt: skip
    assert printed[0] != printed[1]
    first, second = ([str(one.message) for one in document.pandoc_warned(
        one_run, tmp_path / "a.docx").findings] for one_run in printed)  # fmt: skip
    assert first == second == ["\n".join(
        f"[WARNING] Could not fetch resource {at}: {word}\n  Replacing image with description."
        for at, word in why.items())]  # fmt: skip


@pytest.mark.parametrize("failed", [
    "(ConnectionFailure user error (Network.Socket.gai_strerror not supported: 11001))",
    "(ConnectionFailure Network.Socket.getAddrInfo (called with preferred socket type/protocol: "
    'AddrInfo {addrFlags = []}, host name: Just "a.org"): does not exist (Name or service not '
    "known))",
], ids=["Windows", "Linux"])  # fmt: skip
def test_a_host_that_is_not_found_is_said_in_no_system_s_own_words(failed: str) -> None:
    said = "[WARNING] Could not fetch resource http://a.org/x.png: "
    after = "\n  Replacing image with description."
    printed = f'{said}HttpExceptionRequest Request {{\n    host = "a.org"\n  }}\n   {failed}{after}'
    (warned,) = document.pandoc_warned(printed, Path("a.docx")).findings
    assert str(warned.message) == f"{said}ConnectionFailure{after}"


def test_what_pandoc_warned_of_is_said_to_be_cut_where_it_is() -> None:
    line = "[WARNING] Citeproc: citation {} not found"
    for many in (3, 300):
        printed = "\n".join(line.format(f"a{number}") for number in range(many))
        (warned,) = document.pandoc_warned(printed, Path("a.docx")).findings
        assert (str(warned.message) == printed) is (many == 3)
        assert warned.hint == (None if many == 3 else "pandoc printed more than is said here")
    assert not document.pandoc_warned(" \n", Path("a.docx")).findings


def test_every_run_of_pandoc_that_could_ask_is_given_the_environment() -> None:
    """A run of pandoc that writes a Word file or formats citations, in a module that has one,
    names what it is kept from; a module added with one fails in `tests/test_declared.py`."""
    source = Path(document.__file__).parent
    for module in ("document.py", "apart.py", "latex_out.py", "../checking/reading.py"):
        text = (source / module).read_text(encoding="utf-8")
        assert re.search(r"offline\.environment\(\)", text), module

