"""Writing the one file a co-author is sent.

Everything is inside it: the items, the sentences, and the evidence, the images and the pages of
cited works (`pages.py`) included, as data URIs, and the paper with its figures
(`reading.py`). That is not elegance, it is the requirement — a
co-author who receives a folder opens the page from inside the zip viewer, the images do not
load, and they conclude the thing is broken. One file has nothing to go wrong.

The page is served from nowhere. It makes no request, loads no font, no script and no stylesheet
from a network, and works on a laptop in a hospital with no connection. The two things it writes
are the viewer's own browser storage (which keeps their answers across a closed tab, though not
a note they have typed and not yet attached to one, and nothing at all where a browser refuses
storage) and the answers file they
send back.
"""

from __future__ import annotations

import base64
import hashlib
import html
import json
import mimetypes
import re
import unicodedata
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING

from manuscript_guard.checking import register
from manuscript_guard.checking.items import CODE_BY_DIGEST, Items, as_payload
from manuscript_guard.checking.register import state_of
from manuscript_guard.other_computers import other_computer

if TYPE_CHECKING:
    from manuscript_guard.checking.pages import Carried, SourcePages
    from manuscript_guard.checking.reading import Paper

TEMPLATE = Path(__file__).with_name("checker.html")
#: Big enough for a page image of a scanned table, small enough that nobody's mail server
#: refuses it. A project that needs more should render its pages smaller, not raise this.
MAX_IMAGE_BYTES = 4 * 1024 * 1024
MAX_BUNDLE_BYTES = 24 * 1024 * 1024
#: What the paper's figures may come to together in a page, written as its data holds them: the
#: rest is the items' and the cited works' (DESIGN.md, "A co-author reads the paper where its
#: checks are").
MAX_FIGURES_BYTES = 8 * 1024 * 1024
#: What a browser will show from a data URI without a plugin.
IMAGE_TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
               ".gif": "image/gif", ".webp": "image/webp", ".svg": "image/svg+xml"}


class BundleError(Exception):
    """The bundle cannot be written, and the message says what to change."""


def slug(name: str) -> str:
    """A file name from a person's name, keeping it recognisable and portable.

    Accents are folded rather than dropped, because "answers-cabe.json" should be readable by
    the person who sent it; a name in another script that folds to nothing falls back to a hash
    so that two co-authors never share a file name.
    """
    folded = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode("ascii")
    cleaned = re.sub(r"[^A-Za-z0-9]+", "-", folded).strip("-").lower()
    return cleaned or hashlib.sha256(name.encode("utf-8")).hexdigest()[:8]


def _data_uri(path: Path) -> str:
    if not path.is_file():
        raise BundleError(
            f"{path} is named as evidence and is not there. The items file points at its "
            f"evidence by path, relative to itself."
        )
    kind = IMAGE_TYPES.get(path.suffix.lower()) or mimetypes.guess_type(path.name)[0]
    if kind not in IMAGE_TYPES.values():
        raise BundleError(
            f"{path} is {kind or 'of an unknown type'}; evidence images must be PNG, JPEG, GIF, "
            f"WebP or SVG, which a browser shows without anything installed."
        )
    raw = path.read_bytes()
    if len(raw) > MAX_IMAGE_BYTES:
        raise BundleError(
            f"{path} is {len(raw) // 1024} kB, over the {MAX_IMAGE_BYTES // 1024} kB a single "
            f"piece of evidence may be. Render the page smaller: a checker reads a value, not "
            f"the typesetting."
        )
    return f"data:{kind};base64," + base64.b64encode(raw).decode("ascii")


@dataclass(frozen=True)
class Built:
    """One page written: where, how large, and what the register keeps of it."""

    path: Path
    size: int
    person: str
    orcid: str
    bundle: str
    token: str
    state: str
    items: int
    built_on: str
    told: tuple[str, ...] = ()
    #: What an approval given on it is of; "" where it asks for none.
    approves: str = ""


def build_bundle(
    items: Items,
    *,
    person: str,
    title: str,
    out: Path,
    to: str = "",
) -> tuple[Path, int]:
    """Write the page for one person. Returns the file and its size in bytes."""
    built = build_page(items, person=person, title=title, out=out, to=to)
    return built.path, built.size


def build_page(
    items: Items,
    *,
    person: str,
    title: str,
    out: Path,
    to: str = "",
    orcid: str = "",
    token: str | None = None,
    shown: str = "",
    chosen: tuple[str, ...] = (),
    sources: SourcePages | None = None,
    drawn: bool = True,
    paper: Paper | None = None,
    anchor: str = "",
    earlier: tuple[str, ...] = (),
    placed: bool = False,
    author: bool = False,
) -> Built:
    """Write the page for one person, carrying their name, their ORCID iD where they have one
    and a random token of its own (`register.new_token`, unless one is given).

    `person` is the name their answers are recorded under, which the answers file carries;
    `shown`, where given, the name the page greets them by, which `checker build` makes the
    same. `chosen` names what of `title` and `to` the author gave for this page: a page written
    again with the paper keeps those, and follows the project for the other. `sources` draws
    what the items show of the works they quote; with `drawn` false the page only names it, to
    be compared with another page and not sent. `paper` is the paper the page shows, with every
    number marked (`reading.render`), where there is one; the page leaves out what of it does
    not fit, and `told` says what. `anchor` is the first page the project's register records,
    which the browser keeps the notes on the paper under, with the person; none where this page
    is to be the first. `earlier` are the other pages it records, and `placed` whether one of
    them was at this page's file: the page reads the notes kept under those too, each with the
    person (`notes_earlier`). `author` is whether they are an author of the paper: where the page
    carries it, they can approve it there (`approving.py`)."""
    person = person.strip()
    if not person:
        raise BundleError("say who the file is for: a decision is recorded under their name")

    payload = as_payload(items)
    # One image, carried once. A page of a source document is evidence for every value printed
    # on it, so in a real queue one page can be named by twenty-five items; inlined per item it
    # would be carried twenty-five times and the file would not fit in an email.
    images: dict[str, str] = {}
    pictures: dict[Path, str] = {}
    for item in payload["items"]:
        evidence = []
        for one in item.get("evidence") or ():
            copy = dict(one)
            if copy.get("kind") == "image":
                named = copy.pop("file", None)
                if named:
                    if other_computer(str(named), items.path.absolute().parent):
                        raise BundleError(
                            f"{named} is named as evidence and is on another computer, where it is "
                            "not looked for: on Windows that alone signs you in there. Copy it "
                            "beside the items file and name it there"
                        )
                    path = (items.path.parent / str(named)).resolve()
                    # By the picture itself, so that the same page is the same on another
                    # computer, and a picture filed twice is carried once.
                    if path not in pictures:
                        picture = _data_uri(path)
                        pictures[path] = hashlib.sha256(picture.encode("utf-8")).hexdigest()[:12]
                        images[pictures[path]] = picture
                    copy["img"] = pictures[path]
            evidence.append(copy)
        if evidence:
            item["evidence"] = evidence
    carried = len(images)
    told = _with_paper(payload, paper, images, author=author)
    held = _with_sources(payload, sources, images, drawn=drawn)

    built_on = datetime.now().astimezone().isoformat(timespec="seconds")
    token = token or register.new_token()
    digests = [i["digest"] for i in payload["items"]]
    # Where the browser keeps a co-author's unsent answers: the items and who they went to, so a
    # page rebuilt with nothing changed for them keeps their progress.
    storage = hashlib.sha256((json.dumps(digests, sort_keys=True) + person).encode()).hexdigest()
    # The page's own name, which the register keys on: that, and the token, so that no two
    # builds share one and an answers file names the one page it came from.
    identity = hashlib.sha256((storage + token).encode()).hexdigest()[:12]
    # Where the browser keeps the notes they write on the paper (`notes.py`): who the page is
    # for, and the first page the project's register records (`anchor`), or this one where it
    # is the first. The register is committed with the project and never rewritten, so the key
    # is the same wherever the paper is built, in a moved folder or another computer's copy,
    # whatever the page asks; and no other project's, which a key of the person alone would
    # share (Basile, 2026-12-18, round 1 of #1176).
    notes = hashlib.sha256(f"{anchor or identity}\n{person}".encode()).hexdigest()[:12]
    # The keys the page reads the notes under too, and brings under its own. Each other page the
    # register records: a clone that built a page before the registers were merged kept the
    # notes under its first, which another clone's then follows. And the key a page of #1176
    # made of its own place, only where the register records a page of this project at this
    # file, whoever it was for (`placed`): a page of another project written there shares it
    # (Basile, 2026-12-18, round 1 of #1179). Every key is made with the person this page is
    # for, so it holds no one else's notes (round 1 of #1180). A page is written beside its
    # place first (`cli._write_page`), under its name and ".part".
    place = out.resolve()
    place = place.with_name(place.name.removesuffix(".part"))
    keys = [*earlier, *([place] if placed else [])]
    keyed = (hashlib.sha256(f"{one}\n{person}".encode()).hexdigest()[:12] for one in keys)
    before = [key for key in dict.fromkeys(keyed) if key != notes]
    orcid = orcid.strip()
    state = state_of(digests)
    payload.update(
        {
            "images": images,
            "files": held.files,
            "bundle": identity,
            "storage": storage[:12],
            "notes": notes,
            "notes_earlier": before,
            "by": person,
            "person": {"name": shown.strip() or person, "orcid": orcid},
            "token": token,
            "state": state,
            "to": to,
            "chosen": [name for name in ("title", "to") if name in chosen],
            "built_on": built_on,
            "filename": f"answers-{slug(shown.strip() or person)}.json",
        }
    )

    template = TEMPLATE.read_text(encoding="utf-8")
    page = template.replace("__BUNDLE__", _encoded(payload)).replace("__TITLE__", _escape(title))
    if "__BUNDLE__" in page or "__TITLE__" in page:
        raise BundleError("the page template no longer carries both of its placeholders")

    # Measured before it is written: a page refused for its size used to be left on disk, where
    # it could be sent all the same.
    data = page.encode("utf-8")
    size = len(data)
    if size > MAX_BUNDLE_BYTES:
        raise BundleError(
            f"{out.name} would come to {size // 1024 // 1024} MB, over the "
            f"{MAX_BUNDLE_BYTES // 1024 // 1024} MB a mail server will usually carry. It holds "
            f"{carried} distinct image(s): render them smaller, or split the items between "
            f"files."
        )
    if sources is not None and drawn:
        sources.carried.append(held)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(data)
    return Built(path=out, size=size, person=person, orcid=orcid, bundle=identity, token=token,
                 state=state, items=len(digests), built_on=built_on, told=told,
                 approves=paper.version.fingerprint if "approves" in payload else "")  # fmt: skip


#: What the blocks showing a work's page may come to in the page's data, for each one named.
_BLOCK = 2048


def _with_paper(payload: dict, paper: Paper | None, images: dict[str, str], *,
                author: bool) -> tuple[str, ...]:  # fmt: skip
    """Put the paper in the page's data, after the items and their evidence, which the page
    cannot do without, and before the cited works' pages, which are drawn in what is left.
    Its figures go in the order they come while they fit; the paper goes without its view where
    its text does not, and the page is written all the same. On the page of an author that
    carries the paper goes what they approve it by. Returns what to say of it."""
    if paper is None:
        return ()
    approves = paper.approves() if author else None
    taken = (len(_encoded(payload).encode("utf-8")) + sum(len(one) for one in images.values())
             + TEMPLATE.stat().st_size + _BLOCK * 32)  # fmt: skip
    taken += len(_encoded(paper.payload({})).encode("utf-8"))
    taken += len(_encoded(approves or {}).encode("utf-8"))
    if taken > MAX_BUNDLE_BYTES:
        why = (f"with the paper the page would come to more than "
               f"{MAX_BUNDLE_BYTES // 1024 // 1024} MB")  # fmt: skip
        payload["paper"] = {"why": why}
        return (f"A page carries no view of the paper: {why}",)
    figures: dict[str, dict] = {}
    told, used = [], 0
    for figure in paper.figures:
        why, address = figure.why, figure.address
        if not why and (used + len(address) > MAX_FIGURES_BYTES
                        or taken + used + len(address) > MAX_BUNDLE_BYTES):  # fmt: skip
            why = (f"the figures before it take the "
                   f"{MAX_FIGURES_BYTES // 1024 // 1024} MB a page has for them")  # fmt: skip
            told.append(f"{figure.named} is not shown in the paper in the pages: {why}")
        if why:
            figures[figure.key] = {"name": figure.named, "why": why}
        else:
            figures[figure.key] = {"name": figure.named, "src": address}
            used += len(address)
    payload["paper"] = paper.payload(figures, [item.get("id") for item in payload["items"]])
    if approves is not None:
        payload["approves"] = approves
    return tuple(told)


def _with_sources(payload: dict, sources: SourcePages | None, images: dict[str, str], *,
                  drawn: bool) -> Carried:  # fmt: skip
    """Put each item's pages of the works it quotes among its evidence, and return what the page
    carries of them. `sources` itself, where a work's file is, is left out of the page; an item
    someone has checked already shows none."""
    from manuscript_guard.checking.pages import Carried, carry, named_only

    found = [(item, item.pop("sources", None) or []) for item in payload["items"]]
    if sources is None:
        return Carried(0)
    quoted = [(item, named) for item, named in found
              if named and not str(item.get("already") or "").strip()]  # fmt: skip
    named = [one for _item, one in quoted]
    if not drawn:
        held, shown = Carried(0), [named_only(one, sources) for one in named]
    else:
        room = (MAX_BUNDLE_BYTES - len(_encoded(payload).encode("utf-8"))
                - sum(len(picture) for picture in images.values()) - TEMPLATE.stat().st_size
                - _BLOCK * (32 + sum(len(one) for one in named)))  # fmt: skip
        held, shown = carry(named, sources, room)
    for (item, _named), blocks in zip(quoted, shown, strict=True):
        if blocks:
            item["evidence"] = [
                block for block in item.get("evidence") or () if block.get("kind") != "none"
            ] + blocks
    return held


def _encoded(payload: dict) -> str:
    """The page's data as its script holds it."""
    # Every `<` in the data is written `\u003c`, which JSON and JavaScript both read back as `<`.
    # Escaping only `</` kept `</script>` from ending the page's own script, but an item holding
    # `<!--` and then `<script` put the browser's parser in a state where the page's real
    # `</script>` closed nothing, and the page showed nothing. The line and paragraph separators
    # are escaped because a JavaScript older than 2019 reads either as the end of a line, inside
    # a string. Written as escapes here too: the characters themselves are invisible in source.
    return (
        json.dumps(payload, ensure_ascii=False)
        .replace("<", "\\u003c")
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )


#: What a page built again has another of though it asks the same: its own name, and the files
#: that show a work's pages, which another computer draws otherwise (`of` says which they are).
#: And where the browser keeps the notes on its paper, which follows the project and the person,
#: and where a page of an earlier release kept them, which follows the page's place: neither is
#: what it asks.
_OF_ITS_OWN = ("bundle", "token", "built_on", "files", "notes", "notes_earlier")
#: The page's data, on its one line of the template.
_DATA = re.compile(r"(?m)^const BUNDLE = (.*);\r?$")
_TITLE = re.compile(r"<title>(.*?)</title>", re.DOTALL)


def _read_page(path: Path) -> tuple[str, dict] | None:
    """The page at `path` and its data, or None where there is none there that reads as one."""
    try:
        text = path.read_text(encoding="utf-8")
        found = _DATA.search(text)
        data = json.loads(found.group(1)) if found is not None else None
    except (OSError, ValueError, RecursionError):  # ValueError: no text, or no JSON
        return None
    return (text, data) if isinstance(data, dict) else None


@dataclass(frozen=True)
class Standing:
    """What a page on disk says of itself: its identifier in the register, and the title and
    the address the author gave it, None for one that is the project's own."""

    bundle: str
    title: str | None
    to: str | None


def standing_page(path: Path) -> Standing | None:
    """The page at `path`, or None where there is none there, or none that reads as a page."""
    read = _read_page(path)
    if read is None:
        return None
    text, data = read
    title = _TITLE.search(text)
    if title is None or not isinstance(data.get("bundle"), str):
        return None
    # A page an earlier release built does not say which the author gave, and follows the
    # project for both.
    chosen = data.get("chosen") if isinstance(data.get("chosen"), list) else []
    to = data.get("to")
    return Standing(data["bundle"], html.unescape(title.group(1)) if "title" in chosen else None,
                    to if "to" in chosen and isinstance(to, str) else None)  # fmt: skip


def _asked(data: dict) -> dict:
    """What a page asks and shows: its data less what is its own, and less the line a sentence
    is on and the lines the toolkit lists a step's code at, which an edit above moves. A source's
    own lines, in an excerpt, stay: no edit of the manuscript moves them. A sentence's `file`,
    its path under `manuscript/`, is left out as its line is: the page shows the `section`, and
    a page built before a sentence recorded its path asks the same as one built after (round 1
    of #1041: each was written again, as asked of other words). Nor what its paper was built
    from, which the notes are filed by and the page does not show. On an author's page that
    counts all the same, in what they approve the paper by: a page kept past a change of it
    would send back an approval of an earlier version, and so would each one sent after it."""
    kept = {name: value for name, value in data.items() if name not in _OF_ITS_OWN}
    items = []
    for item in kept.get("items") or []:
        item = dict(item)
        if item.get("sentences"):
            item["sentences"] = [{name: value for name, value in sentence.items()
                                  if name not in ("line", "file")}
                                 for sentence in item["sentences"]]  # fmt: skip
        if any("of" in block for block in item.get("evidence") or ()):
            # A work's page by what it is of, not by how it was drawn: the same file and the
            # same passage are the same page on a computer with no poppler.
            blocks = [{"of": block["of"]} if "of" in block else block
                      for block in item["evidence"]]  # fmt: skip
            item["evidence"] = [block for at, block in enumerate(blocks)
                                if "of" not in block or block not in blocks[:at]]  # fmt: skip
        if item.get("evidence") and item.get("group") == CODE_BY_DIGEST:
            item["evidence"] = [
                {**block, "lines": [line[1:] for line in block.get("lines") or []]}
                if block.get("kind") == "code" else block
                for block in item["evidence"]
            ]
        items.append(item)
    paper = kept.get("paper")
    if isinstance(paper, dict) and isinstance(paper.get("notes"), dict):
        # The build the notes are filed by digests the results and the ledger byte for byte,
        # which a run giving the same values changes; the page shows none of it (round 1 of
        # #1176: every page was written again, and said that its paper changed). A page kept
        # files its notes under the build it was written from.
        notes = {name: value for name, value in paper["notes"].items() if name != "built_from"}
        kept["paper"] = {**paper, "notes": notes}
    return {**kept, "items": items}


def same_page(one: Path, other: Path) -> bool:
    """Whether two pages ask the same, with the same evidence, of the same person: the same
    file but for what each build of it has of its own, and where in a file a text stands."""
    pages = [_read_page(path) for path in (one, other)]
    if None in pages:
        return False
    (first, asked), (second, also) = pages
    try:
        return (_DATA.sub("", first) == _DATA.sub("", second)
                and _asked(asked) == _asked(also))  # fmt: skip
    except (AttributeError, TypeError, ValueError, KeyError):  # edited by hand into another shape
        return False


#: What a page's data holds of its items, and changes with them: the items, the pictures their
#: evidence shows, and the digests of them the browser keeps answers under.
_OF_THE_ITEMS = ("items", "images", "storage", "state")


def why_replaced(standing: Path, new: Path) -> list[str]:
    """What a page built now changes of the page standing in its place, as `same_page` compares
    them: the items it asks that are new, gone or changed in their words or their evidence, what
    it shows beside them, and the page around them. `build` wrote every co-author's page again,
    and said only that it wrote each (HTA B7). Empty where either page cannot be read."""
    pages = [_read_page(path) for path in (standing, new)]
    if None in pages:
        return []
    (first, asked), (second, also) = pages
    try:
        before, after = _asked(asked), _asked(also)
        was = {str(item.get("id")): item for item in before.get("items") or []}
        now = {str(item.get("id")): item for item in after.get("items") or []}
        around = _DATA.sub("", first) != _DATA.sub("", second)
    except (AttributeError, TypeError, ValueError, KeyError):  # edited by hand into another shape
        return []
    added = sum(1 for key in now if key not in was)
    gone = sum(1 for key in was if key not in now)
    changed = sum(1 for key, item in now.items() if key in was and was[key] != item)
    said = [f"{count} item{'' if count == 1 else 's'} {what}" for count, what in (
        (added, "new"), (gone, "no longer asked"),
        (changed, "asked of other words or evidence")) if count]  # fmt: skip
    beside = [{name: value for name, value in data.items()
               if name not in _OF_THE_ITEMS and name not in ("paper", "approves")}
              for data in (before, after)]  # fmt: skip
    if beside[0] != beside[1]:
        said.append("what it shows beside its items changed")
    shown = [(data.get("paper") or {}).get("html") for data in (before, after)]
    if before.get("paper") != after.get("paper"):
        paper = ("it now shows the paper" if not shown[0] else
                 "it no longer shows the paper" if not shown[1] else
                 "the paper it shows changed")  # fmt: skip
        said.append(paper if said or around else f"{paper}, and nothing new is asked")
    said += _approval_replaced(before, after, bool(said))
    if around:
        said.append("the page around its items is not the one this release of "
                    "manuscript-guard makes")  # fmt: skip
    return said


def _approval_replaced(before: dict, after: dict, said: bool) -> list[str]:
    """What is new in what an author approves the paper by, where the rest does not say it: what
    is printed in their name, or nothing the page shows."""
    was, now = (data.get("approves") for data in (before, after))
    if not isinstance(was, dict) or not isinstance(now, dict) or was == now:
        return []
    if was.get("front") != now.get("front"):
        return ["what is printed in the authors' names, shown under the paper, changed"]
    return [] if said else [
        "it shows the same, but the results or the references were written again since, and an "
        "approval given on it would have been of the earlier version"]  # fmt: skip


def _escape(text: str) -> str:
    return (
        text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")
    )
