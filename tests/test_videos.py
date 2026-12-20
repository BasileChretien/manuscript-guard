"""The README's three films, made in `media/readme-films/` with HyperFrames: a question taken to
a checked paper (`idea`), the audit page (`audit`) and a co-author's page (`coauthor`). GitHub
plays each from the address the README gives it, beside the digest of the file uploaded there,
and `films.mjs` records what each was rendered from, so that a film whose source changed is
rendered again and uploaded again. What a film says of the tool is the tool's: the worked
example's paper and numbers, the gates, the showcase report's counts, the audit page's words
and the co-author page's questions. The rest is illustrated, which each film says at its end."""

from __future__ import annotations

import functools
import hashlib
import importlib.util
import json
import math
import re
import shutil
import subprocess
from html.parser import HTMLParser
from pathlib import Path

import pytest
import yaml
from test_docs import FILM

from manuscript_guard.cli import main

REPO = Path(__file__).resolve().parents[1]
README = REPO / "README.md"
FOLDER = REPO / "media" / "readme-films"
EXAMPLE = REPO / "example"
SHOWCASE = REPO / "docs" / "showcase"
#: The films, in the order index.html mounts them and the README shows them.
NAMES = ["idea", "audit", "coauthor"]
#: GitHub plays an attached video of up to 10 MB.
MOST = 10 * 1024 * 1024
#: What the record notes the films were made with, and by.
TOOLS = ("hyperframes", "gsap")
STEPS = ("render", "encode", "poster")
#: An address GitHub gives a file uploaded to it.
UPLOADED = re.compile(
    r"https://github\.com/user-attachments/assets/"
    r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
)
#: A scene host of index.html: the film's name, where it starts and how long it lasts.
HOST = re.compile(
    r'<div\s+id="(\w+)"\s+data-composition-id="\1"\s+data-composition-src="[^"]+"'
    r'\s+data-start="([\d.]+)"\s+data-duration="([\d.]+)"'
)
#: What each film's end card says is shown as it is, and what is illustrated.
FINE = {
    "idea": "Scenes illustrated. The checks' findings are the worked example's.",
    "audit": "The real audit page, on an invented paper. Other scenes illustrated.",
    "coauthor": "The worked example's own page, made for Ada Example.",
}


def text_of(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    loaded = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(loaded)
    return loaded


def figures():
    return module("readme_figures", REPO / "tools" / "readme_figures.py")


# --------------------------------------------------------------------------- the films' pages

#: Elements that have no end tag.
VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source",
        "track", "wbr"}  # fmt: skip


class Node:
    def __init__(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.tag, self.attrs = tag, {name: value or "" for name, value in attrs}
        self.children: list[Node | str] = []

    def text(self, skip: frozenset[str] = frozenset()) -> str:
        """What the element says, its white space collapsed, a line break as a space, and the
        elements whose ids are in `skip` left out."""
        parts = []
        for child in self.children:
            if isinstance(child, str):
                parts.append(child)
            elif child.tag == "br":
                parts.append(" ")
            elif child.attrs.get("id") not in skip:
                parts.append(child.text(skip))
        return " ".join("".join(parts).split())

    def walk(self):
        yield self
        for child in self.children:
            if isinstance(child, Node):
                yield from child.walk()


class Tree(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.root = Node("#root", [])
        self.open = [self.root]

    def handle_starttag(self, tag, attrs) -> None:
        node = Node(tag, attrs)
        self.open[-1].children.append(node)
        if tag not in VOID:
            self.open.append(node)

    def handle_startendtag(self, tag, attrs) -> None:
        self.open[-1].children.append(Node(tag, attrs))

    def handle_endtag(self, tag) -> None:
        for at in range(len(self.open) - 1, 0, -1):
            if self.open[at].tag == tag:
                del self.open[at:]
                return

    def handle_data(self, data) -> None:
        if self.open[-1].tag not in ("script", "style"):
            self.open[-1].children.append(data)


@functools.lru_cache
def scene(name: str) -> Node:
    tree = Tree()
    tree.feed(text_of(FOLDER / "compositions" / f"{name}.html"))
    return tree.root


def by_id(name: str, ident: str) -> Node:
    (found,) = [node for node in scene(name).walk() if node.attrs.get("id") == ident]
    return found


def by_class(name: str, kind: str) -> list[Node]:
    return [node for node in scene(name).walk() if kind in node.attrs.get("class", "").split()]


def child(node: Node, tag: str) -> Node:
    return next(each for each in node.children if isinstance(each, Node) and each.tag == tag)


def by_class_in(node: Node, kind: str) -> str:
    """What the one element of class `kind` under `node` says."""
    (found,) = [each.text() for each in node.walk() if kind in each.attrs.get("class", "").split()]
    return found


def script(name: str) -> str:
    return "\n".join(re.findall(r"<script>(.*?)</script>", text_of(FOLDER / "compositions" /
                                                                    f"{name}.html"), re.S))


# ---------------------------------------------------------------------- the record and the README


def sources(folder: Path) -> list[Path]:
    """What films.mjs records the films as made from: the root composition, the style sheet and
    every file under compositions/ and assets/."""
    found = [folder / "index.html", folder / "films.css"]
    for part in ("compositions", "assets"):
        found += [path for path in (folder / part).rglob("*") if path.is_file()]
    return found


def stretches(folder: Path) -> dict[str, tuple[float, float]]:
    """Each film's stretch of the timeline, as index.html mounts it."""
    found = HOST.findall(text_of(folder / "index.html"))
    return {name: (float(start), round(float(start) + float(length), 3))
            for name, start, length in found}  # fmt: skip


def unrendered(root: Path) -> list[str]:
    """What differs from media/readme-films/rendered.json, which films.mjs writes as it renders
    the films: each file they are made from whose digest is not the one recorded, each poster
    that is not the one rendered, and the lists, versions, commands and stretches the record
    no longer matches."""
    folder = root / "media" / "readme-films"
    stamped = json.loads(text_of(folder / "rendered.json"))
    package = json.loads(text_of(folder / "package.json"))
    made = {path.relative_to(root).as_posix(): sha256(path) for path in sources(folder)}
    differ = []
    if sorted(stamped["sources"]) != sorted(made):
        differ.append("the files the films are made from")
    differ += sorted(name for name in stamped["sources"].keys() & made.keys()
                     if stamped["sources"][name] != made[name])  # fmt: skip
    if stamped["tools"] != {tool: package["devDependencies"][tool] for tool in TOOLS}:
        differ.append("the versions package.json pins")
    if stamped["steps"] != {step: package["filmSteps"][step] for step in STEPS}:
        differ.append("the commands package.json runs")
    recorded = {name: (film["start"], film["end"]) for name, film in stamped["films"].items()}
    if recorded != stretches(folder):
        differ.append("the films index.html mounts")
    for name, film in stamped["films"].items():
        poster = root / film["poster"]
        if not poster.is_file() or sha256(poster) != film["poster_sha256"]:
            differ.append(film["poster"])
        if film["bytes"] > MOST:
            differ.append(f"{name}.mp4 is over 10 MB")
    return differ


def record() -> dict:
    return json.loads(text_of(FOLDER / "rendered.json"))


def films_in_readme() -> list[tuple[str, str, str]]:
    return FILM.findall(text_of(README))


def caption(name: str) -> str:
    """The paragraph under a film in the README, which says what it shows."""
    after = text_of(README).split(f"<!-- film: {name}, ", 1)[1].split("\n\n", 2)[1]
    return " ".join(after.split())


def test_the_readme_plays_each_film_from_an_upload_of_the_render_on_record() -> None:
    """A film rendered again is a new file with a new digest, and this fails until it is
    uploaded and the README given its address and digest."""
    shown = films_in_readme()
    assert [name for name, _digest, _address in shown] == NAMES == list(stretches(FOLDER))
    films = record()["films"]
    for name, digest, address in shown:
        assert digest == films[name]["mp4"], f"the README plays a {name} film not last rendered"
        assert UPLOADED.fullmatch(address), f"{name} is not at an address GitHub gave an upload"
    assert len({address for _name, _digest, address in shown}) == len(shown)


def test_the_films_are_the_ones_rendered_from_the_folder_as_it_is() -> None:
    """A change to a scene, a capture, the music or a font must be rendered before it is
    committed, as the landing page's film must (tests/test_landing.py)."""
    assert unrendered(REPO) == [], "render the films again: `npm run films` in media/readme-films"


def copy(names: list[str], into: Path) -> None:
    for name in names:
        (into / name).parent.mkdir(parents=True, exist_ok=True)
        (into / name).write_bytes((REPO / name).read_bytes())


def test_a_film_changed_without_a_render_or_a_poster_changed_alone_is_caught(
    tmp_path: Path,
) -> None:
    stamped = record()
    posters = [film["poster"] for film in stamped["films"].values()]
    copy(["media/readme-films/rendered.json", "media/readme-films/package.json",
          *stamped["sources"], *posters], tmp_path)  # fmt: skip
    assert unrendered(tmp_path) == []
    folder = tmp_path / "media" / "readme-films"
    audit = folder / "compositions" / "audit.html"
    audit.write_bytes(audit.read_bytes() + b"<!-- -->")
    poster = tmp_path / posters[0]
    poster.write_bytes(poster.read_bytes() + b"\0")
    assert unrendered(tmp_path) == ["media/readme-films/compositions/audit.html", posters[0]]
    (folder / "assets" / "new.svg").write_bytes(b"<svg/>")
    assert "the files the films are made from" in unrendered(tmp_path)
    package = json.loads(text_of(folder / "package.json"))
    package["filmSteps"]["encode"] += " -crf 30"
    (folder / "package.json").write_text(json.dumps(package), encoding="utf-8")
    assert "the commands package.json runs" in unrendered(tmp_path)
    index = folder / "index.html"
    mounted = text_of(index)
    earlier = round(stamped["films"]["audit"]["start"] - 0.1, 3)
    moved = re.sub(r'(data-composition-id="audit"\s+data-composition-src="[^"]+"\s+'
                   r'data-start=")[\d.]+', lambda host: f"{host[1]}{earlier}", mounted,
                   count=1)  # fmt: skip
    assert moved != mounted
    index.write_text(moved, encoding="utf-8")
    assert "the films index.html mounts" in unrendered(tmp_path)


#: Stand-ins for the three steps, run by films.mjs in a copy of the folder: each does its step's
#: work for the film it is given, `render`, `encode` or `poster`, and then, as a third word asks,
#: fails, changes what films.mjs noted before it began, or writes a film too large to upload. A
#: step named `nothing` writes nothing.
STAND_INS = """import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
const [step, film, then] = process.argv.slice(2);
const made = (path) => readFileSync(path, "utf8");
if (step === "render") {
  mkdirSync("renders", { recursive: true });
  writeFileSync(`renders/${film}-raw.mp4`, `raw ${film}`);
}
if (step === "encode") {
  writeFileSync(`renders/${film}.mp4`, `film of ${made(`renders/${film}-raw.mp4`)}`);
}
if (step === "poster") {
  writeFileSync(`../../docs/img/video/${film}.webp`, `still of ${made(`renders/${film}.mp4`)}`);
}
if (then === "fail") process.exit(3);
if (then === "edit") writeFileSync("films.css", made("films.css") + "/* */");
if (then === "upgrade") {
  writeFileSync("node_modules/hyperframes/package.json", JSON.stringify({ version: "0.0.1" }));
}
if (then === "large") writeFileSync(`renders/${film}.mp4`, Buffer.alloc(10 * 1024 * 1024 + 1));
"""


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_films_mjs_records_only_films_it_made_from_what_it_noted(tmp_path: Path) -> None:
    """`npm run films` runs films.mjs, which notes what the films are made from and with, runs
    the steps for each film, and writes the record only when each step succeeded, each film
    fits GitHub's limit and nothing it noted changed meanwhile."""
    stamped = record()
    copy(["media/readme-films/films.mjs", *stamped["sources"]], tmp_path)
    folder = tmp_path / "media" / "readme-films"
    (tmp_path / "docs" / "img" / "video").mkdir(parents=True)
    (folder / "stand-ins.mjs").write_text(STAND_INS, encoding="utf-8")
    rendered = folder / "rendered.json"

    def refused(**then: str) -> str:
        """Why films.mjs recorded nothing, as it says it; empty where it recorded the run."""
        steps = {step: f"node stand-ins.mjs {step} {{film}} {then.get(step, '')}".rstrip()
                 for step in STEPS}  # fmt: skip
        steps |= {step: "node stand-ins.mjs nothing {film}"
                  for step, what in then.items() if what == "nothing"}  # fmt: skip
        package = {"devDependencies": stamped["tools"], "filmSteps": steps}
        (folder / "package.json").write_text(json.dumps(package), encoding="utf-8")
        copy(["media/readme-films/films.css"], tmp_path)
        for tool, version in stamped["tools"].items():
            (folder / "node_modules" / tool).mkdir(parents=True, exist_ok=True)
            (folder / "node_modules" / tool / "package.json").write_text(
                json.dumps({"name": tool, "version": version}), encoding="utf-8")
        rendered.unlink(missing_ok=True)
        done = subprocess.run(["node", "films.mjs"], cwd=folder, capture_output=True, text=True,
                              timeout=120)  # fmt: skip
        assert (done.returncode == 0) == rendered.is_file(), done.stderr
        return "" if done.returncode == 0 else done.stderr

    assert refused() == "", "a render whose steps all succeeded was not recorded"
    assert unrendered(tmp_path) == []
    assert list(json.loads(text_of(rendered))["films"]) == NAMES
    # Each step does its work first, so that only the guard named can refuse the run.
    assert "failed (3)" in refused(encode="fail"), "a record of a render one of whose steps failed"
    assert "changed during the render" in refused(poster="edit"), "sources changed while it ran"
    assert "changed during the render" in refused(poster="upgrade"), "HyperFrames changed"
    assert "over GitHub's" in refused(encode="large"), "a film too large for GitHub to play"
    # A step that succeeds and writes nothing, with what an earlier run wrote still on disk: the
    # encode finds no render to read, and the record no film or poster.
    for step, said in (("render", "failed"), ("encode", "not written"), ("poster", "not written")):
        assert refused() == ""
        assert said in refused(**{step: "nothing"}), f"a record of what an earlier {step} wrote"


# ------------------------------------------------------------------- what the films say of the tool


def front_matter(path: Path) -> dict:
    return yaml.safe_load(text_of(path).split("---", 2)[1])


def emitted() -> dict[str, str]:
    values = json.loads(text_of(EXAMPLE / "results" / "01_disproportionality.json"))["values"]
    return {f"results.{key}": value["display"] for key, value in values.items()}


def test_the_hero_shows_the_worked_examples_paper_and_its_numbers() -> None:
    """The page is the example's: its title, and its Results sentence with the values the
    analysis emits, before the person rewords it. The number typed over the first is the one
    `check` fails in the README's demo, which tests/test_docs.py holds."""
    manuscript = EXAMPLE / "manuscript" / "main.md"
    values, script_ = emitted(), figures()
    assert by_class("idea", "ms-title")[0].text() == front_matter(manuscript)["title"]
    source = " ".join(text_of(manuscript).split())
    results = source.split("**Results.** ", 1)[1].split(" **Conclusions.**", 1)[0]
    assert by_id("idea", "sentence").text(frozenset({"typed", "w-new"})) == re.sub(
        r"\{\{(results\.[\w.]+)\}\}", lambda bound: values[bound[1]], results)
    assert by_id("idea", "typed").text() == script_.TYPED
    assert script_.QUOTED.replace(script_.TYPED, script_.BINDING, 1) in text_of(manuscript)
    assert by_id("idea", "bound").text() == values[script_.BINDING.strip("{}")]
    assert by_class("idea", "ms-more")[0].text() in source


def test_the_heros_forest_plot_puts_the_estimate_where_its_axis_says() -> None:
    """The plot is drawn on a log axis whose ticks are labelled: the point and the ends of its
    interval sit where that axis puts the values the analysis emits, and the label says them."""
    values = emitted()
    point, low, high = (values[f"results.ror.{key}"] for key in ("point", "ci_low", "ci_high"))
    assert by_id("idea", "estimate").text() == f"{point} (95% CI {low} to {high})"
    ticks = [(float(child(tick, "text").text()), float(child(tick, "line").attrs["x1"]))
             for tick in by_class("idea", "tk")]  # fmt: skip
    (one, at_one), (other, at_other) = ticks[0], ticks[-1]
    per = (at_other - at_one) / math.log10(other / one)

    def x(value: str) -> float:
        return at_one + per * math.log10(float(value) / one)

    for value, at in ticks:
        assert abs(x(str(value)) - at) < 0.5, f"the tick {value} is off the axis"
    ci = by_id("idea", "ci").attrs
    assert abs(float(by_id("idea", "point").attrs["cx"]) - x(point)) < 0.5
    assert abs(float(ci["x1"]) - x(low)) < 0.5 and abs(float(ci["x2"]) - x(high)) < 0.5
    assert abs(float(by_id("idea", "ci-lo").attrs["x1"]) - x(low)) < 0.5
    assert abs(float(by_id("idea", "ci-hi").attrs["x1"]) - x(high)) < 0.5


@functools.lru_cache
def features() -> dict[str, dict]:
    """The entries of docs/features.yaml, by id."""
    return {entry["id"]: entry
            for entry in yaml.safe_load(text_of(REPO / "docs" / "features.yaml"))["features"]}


def test_the_heros_checks_are_the_gates_and_the_readme_counts_them() -> None:
    """One tick for each gate, in order; the plan's last line names an entry G12 holds; the
    README's caption counts the gates in words."""
    script_ = figures()
    gates = sorted(script_.gate_names(), key=lambda gate: int(gate[1:]))
    shown = [item.attrs["data-gate"] for item in scene("idea").walk() if "data-gate" in item.attrs]
    assert shown == gates, "the hero's checks are not the gates, one each, in order"
    (sealed,) = by_class("idea", "plan-sealed")
    assert any("G12" in features()[name].get("gates", [])
               for name in sealed.attrs["data-feature"].split()), "no entry G12 holds"
    assert f"{script_.in_words(len(gates))} checks, made by code" in caption("idea")


def test_the_readmes_steps_and_parts_are_the_chapters_of_the_films() -> None:
    """The README's table has one row for each chapter of the hero, by its number and name and
    in its order, and its three ways to use the audit are the parts of the audit film."""

    def chapters(film: str) -> list[tuple[str, str]]:
        return [(child(tag, "b").text(), "".join(
            each for each in tag.children if isinstance(each, str)).strip())
            for tag in by_class(film, "h-chap")]  # fmt: skip

    readme = text_of(README)
    table = readme.split("| Step | You decide | Your agent | manuscript-guard |\n", 1)[1]
    rows = re.findall(r"^\| (\d+)\. ([^|]+?) \|", table.split("\n\n", 1)[0], re.MULTILINE)
    assert rows == chapters("idea")
    parts = readme.split("<!-- film: audit, ", 1)[1].split("\n## ", 1)[0]
    assert re.findall(r"^- \*\*(.+?)\.\*\*", parts, re.MULTILINE) == [
        name for _number, name in chapters("audit")]


def test_the_works_the_hero_proposes_are_the_examples_references() -> None:
    """The agent proposes the worked example's own invented references: each title, its
    authors' family names and its year, as example/literature/references.bib gives them."""
    bib = text_of(EXAMPLE / "literature" / "references.bib")
    entries = []
    for body in re.findall(r"@article\{[^,]+,(.*?)\n\}", bib, re.S):
        field = dict(re.findall(r"^\s*(\w+)\s*=\s*\{(.*)\},?\s*$", body, re.M))
        families = [name.split(",")[0].strip() for name in field["author"].split(" and ")]
        entries.append((field["title"].replace("--", "–"),
                        f"{' and '.join(families)}, {field.get('year') or field['date'][:4]}"))
    works = [(child(work, "p").text(), by_class_in(work, "h-work-a"))
             for work in by_class("idea", "h-work") if "h-more" not in work.attrs["class"]]
    assert len(works) == 2
    for work in works:
        assert work in entries, work


def test_each_line_of_what_manuscript_guard_brings_names_what_holds_it() -> None:
    """Under each scene a line says what manuscript-guard brings there, and names in
    data-feature the entries of docs/features.yaml that promise it, as does the plan's last
    line. A line that leans on an entry still partial or planned says it is in progress, and
    only such a line says so."""
    entries = {name: entry["status"] for name, entry in features().items()}
    lines = [(name, node) for name in ("idea", "audit") for node in scene(name).walk()
             if "data-feature" in node.attrs]  # fmt: skip
    assert len(lines) == 24, "a scene lost the line under it, or gained one"
    for name, node in lines:
        named = node.attrs["data-feature"].split()
        assert named and set(named) <= entries.keys(), (name, named)
        unfinished = any(entries[each] != "works" for each in named)
        assert unfinished == ("In progress" in node.text()), (name, node.text())


def bundle(page: Path) -> dict:
    return json.loads(re.search(r"const BUNDLE = (\{.*?\});\n", text_of(page), re.S).group(1))


@pytest.mark.paper_view
@pytest.mark.skipif(shutil.which("pandoc") is None, reason="pandoc is not installed")
def test_the_co_author_the_films_show_is_the_examples_page(project: Path, capsys) -> None:
    """Ada Example's page as `checker build` writes it: the question it puts of a quoted
    number, the facts beside it, the passage, how many items it holds, and the answers."""
    assert main(["checker", "build", str(project), "--all"]) == 0
    capsys.readouterr()
    built = bundle(project / "checks" / "check-ada-example.html")
    assert built["person"]["name"] == "Ada Example"
    (group,) = [group for group in built["groups"] if group["id"] == "literature"]
    (item,) = [item for item in built["items"] if item["group"] == "literature"
               and ["Value as printed", "2.6"] in item["facts"]]  # fmt: skip
    facts = dict(item["facts"])
    paper = " ".join(re.sub(r"<[^>]+>", "", built["paper"]["html"]).split())
    checker = text_of(REPO / "src" / "manuscript_guard" / "checking" / "checker.html")
    answers = dict(re.findall(r'(\w+): "([^"]+)"', re.search(r"const SAID = \{(.*?)\};",
                                                              checker).group(1)))  # fmt: skip
    done = f"1 of {len(built['items'])} done"

    for film, prefix in (("idea", "co"), ("coauthor", "cf")):
        assert by_class(film, f"{prefix}-q")[0].text() == group["ask"], film
        rows = by_class(film, f"{prefix}-row")
        assert rows, film
        for row in rows:
            label = child(row, "span").text()
            value = "".join(each for each in row.children if isinstance(each, str)).strip()
            assert value == facts[label], f"{film}: {label}"
        assert by_id(film, f"{prefix}-done").text() == done, film
    assert "Ada Example" in by_class("idea", "co-who")[0].text()
    assert by_class("idea", "co-passage")[0].text() in paper
    assert by_id("idea", "co-yes").text() == answers["ok"]
    assert [node.text() for node in by_class("idea", "co-btn")] == [
        answers["ok"], answers["wrong"], answers["unsure"]]
    assert "Save my answers" in text_of(project / "checks" / "check-ada-example.html")
    # The number the co-author film selects, 3.84, is marked on the page as traced.
    assert re.search(r'mg-traced" data-mark="[^"]+">3\.84<', built["paper"]["html"])


def test_the_audit_film_says_what_the_showcase_report_says() -> None:
    """Its counts are line 2 of the report the showcase keeps of the same paper and outputs,
    and the README's words under it say them too."""
    report = text_of(SHOWCASE / "reports" / "submitted-docx.txt").splitlines()[1]
    read, found, rounded, missing = re.fullmatch(
        r"(\d+) numbers read: \d+ set aside .*?, (\d+) found in the outputs, (\d+) found only "
        r"as a rounding of a number there, (\d+) not found\.", report).groups()
    shown = [by_id("audit", ident).text() for ident in ("au-n-read", "au-n1", "au-n2", "au-n3")]
    assert shown == [read, found, rounded, missing]
    counted = [re.search(r'"#au-n-read", \{ textContent: 0 \}, \{ textContent: (\d+)',
                         script("audit")).group(1),
               *re.findall(r'\["#au-row\d", (\d+)\]', script("audit"))]  # fmt: skip
    assert counted == shown, "the counters run up to other numbers than the film shows"
    assert (f"of {read} numbers read, {found} are found in the outputs, {rounded} only as a "
            f"rounding and {missing} not found") in caption("audit")


def test_the_audit_film_shows_the_showcases_paper_on_the_audit_page_in_its_words() -> None:
    """capture.mjs chooses the showcase's paper and outputs on the audit page; each is there,
    the title the film gives the paper is its own, and what the film says of the page is what
    the page says of itself."""
    capture = text_of(FOLDER / "capture.mjs")
    paper = re.search(r'const PAPER = "([^"]+)";', capture).group(1)
    outputs = re.findall(r'"([\w-]+\.csv)"', capture.split("const OUTPUTS", 1)[1].split("\n", 1)[0])
    assert (SHOWCASE / paper).is_file(), paper
    assert outputs
    for name in outputs:
        assert (SHOWCASE / "results" / name).is_file(), name
    title = front_matter(SHOWCASE / paper.replace(".docx", ".md"))["title"]
    assert title.startswith(by_class("audit", "au-doc-title")[0].text())
    page = " ".join(text_of(REPO / "web" / "index.html").split())
    assert "Your paper is never uploaded." in page
    assert by_id("audit", "au-t-page2").text() in page
    assert "Your paper is never uploaded." in by_id("audit", "au-works").text()
    assert "as Word comments" in page


def test_each_film_ends_saying_what_is_real_and_where_to_begin() -> None:
    """Each end card says what of it is shown as it is; the hero's says what to ask the
    agent, in the words the README gives under Try it."""
    for name, said in FINE.items():
        (fine,) = by_class(name, "fine")
        assert fine.text() == said, name
    asked = by_id("idea", "cta").text().strip("“”\"")
    assert f"\n> {asked}\n" in text_of(README), "the hero asks the agent in other words"


def test_the_audit_films_findings_are_the_showcase_reports_lines() -> None:
    """Each finding the referee sees is a line of the report the showcase keeps of the paper,
    and the quote under it is taken from the line the report prints under that one."""
    report = [line.strip() for line in
              text_of(SHOWCASE / "reports" / "submitted-docx.txt").splitlines()]  # fmt: skip
    findings = by_class("audit", "au-finding")
    assert len(findings) == 3
    for finding in findings:
        (said,) = [node.text() for node in finding.walk() if "au-finding-t" in
                   node.attrs.get("class", "").split()]  # fmt: skip
        (quoted,) = [node.text() for node in finding.walk() if "au-finding-q" in
                     node.attrs.get("class", "").split()]  # fmt: skip
        assert said in report, said
        assert quoted in report[report.index(said) + 1], quoted


def test_the_audit_films_revision_is_the_showcases_two_versions() -> None:
    """The first version's lines are the submitted paper's, the revision's are the corrected
    one's, and the marked-up copy is the one with its deletions, the other with its
    insertions."""
    submitted = " ".join(text_of(SHOWCASE / "paper" / "submitted.md").split())
    corrected = " ".join(text_of(SHOWCASE / "paper" / "corrected.md").split())
    for ident, paper in (("au-v1", submitted), ("au-v2", corrected)):
        lines = [node for node in by_id("audit", ident).walk()
                 if "au-v-l" in node.attrs.get("class", "").split()]  # fmt: skip
        assert len(lines) == 3, ident
        for line in lines:
            assert line.text() in paper, (ident, line.text())
    marked = [node for node in by_id("audit", "au-mdoc").walk() if node.tag == "p"
              and node.attrs.get("class") != "au-v-h"]  # fmt: skip
    assert marked
    for line in marked:
        kept, made = (" ".join("".join(
            part if isinstance(part, str) else "" if left in part.attrs.get("class", "") else
            part.text() for part in line.children).split()) for left in ("h-ins", "h-del"))
        assert kept in submitted, kept
        assert made in corrected, made
