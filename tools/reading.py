"""Measure what `manuscript-guard audit` reads of a PDF, with the publisher's own XML of the
same paper as the answer key: no judge and no model.

Run by hand or by a session, never by pytest or CI: the papers are kept outside the
repository, in a folder `MANUSCRIPT_GUARD_READING` or `--folder` names.

    python tools/reading.py run <commit> [--name NAME] [--jobs N] [--only SLUG ...]
    python tools/reading.py score <run> [--base RUN] [--out F.md] [--json F.json]

`run` installs that commit as `tools/corpus.py` does, writes each PDF's text by every
`pdftotext` there is (the one on PATH, and poppler's where `MANUSCRIPT_GUARD_POPPLER` names
it), in both its orders, and asks the build what its audit reads of each PDF
(`tools/reading_probe.py`). `score` makes each paper's key from its XML (`reading_key`),
drops what the PDF does not print (`reading_printed`), and scores what was read
(`reading_score`), by style and by journal, with the causes of what was read wrong. A folder
with a file named `HELD-OUT` at its root is scored with totals alone. docs/corpus.md, "What is
read of a PDF", has the rest.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import corpus_run  # noqa: E402 - beside this file, in tools/, which is no package
import reading_key  # noqa: E402
import reading_printed  # noqa: E402
import reading_report  # noqa: E402
import reading_score  # noqa: E402
from corpus_run import SLUG, CorpusError, in_a_checkout, load_json  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
ENV = "MANUSCRIPT_GUARD_READING"
PROBE = Path(__file__).resolve().parent / "reading_probe.py"
#: A folder holding this file at its root is held out: its scores are given as totals alone.
HELD_OUT = "HELD-OUT"
#: Seconds one paper's probe, or one text, may take.
LIMIT = 600
ORDERS: tuple[tuple[str, list[str]], ...] = (("raw", ["-raw"]), ("layout", []))


def folder_of(given: str | None) -> Path:
    text = given or os.environ.get(ENV)
    if not text:
        raise CorpusError(f"name the papers' folder with --folder or {ENV}")
    root = Path(text).resolve()
    if in_a_checkout(root):
        raise CorpusError(f"{root} is inside the manuscript-guard checkout: keep the papers, "
                          "their XML and the runs outside it (docs/corpus.md)")  # fmt: skip
    if not (root / "papers").is_dir():
        raise CorpusError(f"{root} has no papers/ folder (docs/corpus.md)")
    return root


def papers(root: Path) -> list[dict]:
    """Each paper's meta.json, its slug its folder's name and its two files named."""
    found = []
    for meta in sorted((root / "papers").glob("*/meta.json")):
        data = load_json(meta)
        if not isinstance(data, dict) or not {"slug", "pdf", "xml", "files"} <= set(data):
            raise CorpusError(f"{meta}: a paper's meta.json names its slug, pdf, xml and files")
        if data["slug"] != meta.parent.name or not SLUG.fullmatch(str(data["slug"])):
            raise CorpusError(f"{meta}: its slug is not its folder's name")
        found.append(data)
    if not found:
        raise CorpusError(f"{root / 'papers'} holds no paper")
    return found


def file_of(root: Path, meta: dict, which: str) -> Path:
    """A paper's PDF or XML, refused where its SHA-256 is not the one its meta.json gives."""
    name = meta[which]
    path = root / "papers" / meta["slug"] / "files" / name
    want = meta["files"].get(name, {}).get("sha256")
    if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != want:
        raise CorpusError(f"{path} is missing or is not the file its meta.json names")
    return path


def readers() -> dict[str, str]:
    """Each pdftotext there is, by name: the one on PATH, and the one `MANUSCRIPT_GUARD_POPPLER`
    names."""
    found = {}
    if shutil.which("pdftotext"):
        found["path"] = shutil.which("pdftotext") or ""
    named = os.environ.get("MANUSCRIPT_GUARD_POPPLER", "").strip()
    if named and Path(named).is_file():
        found["poppler"] = named
    return found


def _texts(root: Path, meta: dict, programs: dict[str, str]) -> list[str]:
    """Each text of the PDF, written once under texts/<slug>/ for each reader and order."""
    pdf = file_of(root, meta, "pdf")
    out = root / "texts" / meta["slug"]
    out.mkdir(parents=True, exist_ok=True)
    made = []
    for name, program in programs.items():
        for order, extra in ORDERS:
            path = out / f"{name}-{order}.txt"
            if not path.is_file():
                done = subprocess.run([program, *extra, "-enc", "UTF-8", str(pdf), "-"],
                                      capture_output=True, timeout=LIMIT, cwd=root)  # fmt: skip
                if done.returncode != 0:
                    continue
                path.write_bytes(done.stdout)
            made.append(path.name)
    return made


def run(root: Path, commit: str, name: str | None, jobs: int, only: list[str] | None,
        repo: Path = ROOT) -> dict:  # fmt: skip
    sha = corpus_run.resolve(repo, commit)
    python = corpus_run.install(root / "builds", repo, sha)
    out = root / "runs" / (name or sha[:9])
    out.mkdir(parents=True, exist_ok=True)
    made = load_json(out / "run.json")
    if isinstance(made, dict) and made.get("sha") != sha:
        raise CorpusError(f"{out} holds a run of {str(made.get('sha'))[:9]}: name it otherwise")
    programs = readers()
    record = {"commit": commit, "sha": sha, "readers": {
        name: _version(program) for name, program in programs.items()}}
    env = {**os.environ, "MANUSCRIPT_GUARD_USER_SKILLS": str(root / "no-user-skills"),
           "MANUSCRIPT_GUARD_NO_REPORTS": "1"}  # fmt: skip
    env.pop("MANUSCRIPT_GUARD_DEBUG", None)
    chosen = [meta for meta in papers(root) if not only or meta["slug"] in only]

    def one(meta: dict) -> tuple[str, str]:
        path = out / f"{meta['slug']}.json"
        try:
            _texts(root, meta, programs)
            if not path.is_file():
                pdf = file_of(root, meta, "pdf")
                done = corpus_run.call([str(python), "-I", "-X", "utf8", str(PROBE), str(pdf)],
                                       out, path, env)  # fmt: skip
                if done["exit"] != 0:
                    path.unlink(missing_ok=True)
                    return meta["slug"], f"probe failed: {done['exit']} {done['stderr'][-300:]}"
        except (OSError, subprocess.SubprocessError, CorpusError) as exc:
            return meta["slug"], f"runner error: {exc}"
        return meta["slug"], "ok"

    (out / "run.json").write_text(json.dumps(record, indent=1), "utf-8")
    with ThreadPoolExecutor(max(1, jobs)) as pool:
        said = dict(pool.map(one, chosen))
    if (root / HELD_OUT).is_file():
        print(f"{out.name}: {sum(v == 'ok' for v in said.values())} of {len(said)} read")
    else:
        for slug, outcome in said.items():
            print(f"{out.name} {slug}: {outcome}", flush=True)
    return record


def _version(program: str) -> str:
    try:
        done = subprocess.run([program, "-v"], capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return "unknown"
    return " ".join(f"{done.stdout} {done.stderr}".split()[:3])


def scored(root: Path, run_name: str, jobs: int = 1) -> tuple[list[reading_score.Score], dict]:
    """Every paper's score in a run, `jobs` papers at a time."""
    out = root / "runs" / run_name
    record = load_json(out / "run.json")
    if not isinstance(record, dict):
        raise CorpusError(f"{out} holds no run.json: run it first")
    chosen = [(root, out, meta) for meta in papers(root)]
    if jobs <= 1:
        return [_scored(*one) for one in chosen], record
    with ProcessPoolExecutor(jobs) as pool:
        return list(pool.map(_scored, *zip(*chosen, strict=True))), record


def _scored(root: Path, out: Path, meta: dict) -> reading_score.Score:
    """One paper's score: its key, what of it its PDF prints, and what the run read."""
    slug = meta["slug"]
    try:
        key = reading_key.key_of(file_of(root, meta, "xml").read_bytes())
    except (reading_key.UnreadableKey, CorpusError) as exc:
        return reading_score.Score(slug, refused=f"no key: {exc}")
    texts = [reading_printed.text_of(path.stem, path.read_text("utf-8", errors="replace"))
             for path in sorted((root / "texts" / slug).glob("*.txt"))]  # fmt: skip
    if not texts:
        return reading_score.Score(slug, refused="no text of its PDF: run it first")
    probe = load_json(out / f"{slug}.json")
    return reading_score.score(slug, key, reading_printed.printed(key, texts),
                               probe if isinstance(probe, dict) else None)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="reading.py", description=__doc__.split("\n\n")[0])
    parser.add_argument("--folder", help=f"the papers' folder (default: ${ENV})")
    sub = parser.add_subparsers(dest="command", required=True)
    one = sub.add_parser("run", help="install a commit and read every paper's PDF")
    one.add_argument("commit")
    one.add_argument("--name")
    one.add_argument("--jobs", type=int, default=4)
    one.add_argument("--only", nargs="+")
    two = sub.add_parser("score", help="score a run against the papers' XML")
    two.add_argument("run")
    two.add_argument("--base", help="a run to set beside it, by style")
    two.add_argument("--out", help="write the Markdown here, outside the checkout")
    two.add_argument("--json", help="write each paper's score here, outside the checkout")
    two.add_argument("--jobs", type=int, default=1, help="papers scored at a time")
    args = parser.parse_args(argv)
    try:
        root = folder_of(args.folder)
        if args.command == "run":
            run(root, args.commit, args.name, args.jobs, args.only)
            return 0
        return _score(root, args)
    except CorpusError as exc:
        print(f"reading.py: {exc}", file=sys.stderr)
        return 2


def _score(root: Path, args: argparse.Namespace) -> int:
    held_out = (root / HELD_OUT).is_file()
    for given in (args.out, args.json):
        if given and in_a_checkout(Path(given)):
            raise CorpusError(f"{given} is inside the checkout: its lists name the papers")
    if held_out and args.json:
        raise CorpusError("a held-out folder is scored with totals alone: no --json")
    scores, record = scored(root, args.run, args.jobs)
    base = scored(root, args.base, args.jobs)[0] if args.base else None
    text = reading_report.render(scores, record, args.run, base=base, held_out=held_out)
    if args.out:
        Path(args.out).write_text(text, "utf-8")
    else:
        sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
        print(text)
    if args.json:
        Path(args.json).write_text(json.dumps([one.as_dict() for one in scores], indent=1,
                                              ensure_ascii=False), "utf-8")  # fmt: skip
    return 1 if scores and all(one.refused for one in scores) else 0


if __name__ == "__main__":
    sys.exit(main())
