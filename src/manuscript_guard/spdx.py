"""The identifiers of the SPDX License List, and an identifier in the list's own case.

`data/spdx_ids.txt` is derived (`tools/derive_spdx_ids.py`) and never edited by hand.
"""

from __future__ import annotations

from functools import lru_cache
from importlib import resources

#: Where a licence's SPDX identifier is read: its page on the SPDX list.
PAGE = "https://spdx.org/licenses/{}.html"


@lru_cache(maxsize=1)
def _listed() -> dict[str, str]:
    text = resources.files("manuscript_guard").joinpath("data/spdx_ids.txt").read_text("utf-8")
    ids = [line.strip() for line in text.splitlines() if line.strip() and line[0] != "#"]
    return {one.lower(): one for one in ids}


def listed(written: str) -> str | None:
    """`written` as the SPDX list spells it, whatever its case: "MIT" for "mit". None for
    an identifier the list does not hold, a `LicenseRef-` of a project's own among them."""
    return _listed().get(written.strip().lower())


def page(written: str) -> str:
    """The page of a licence on the SPDX list, by the list's spelling of its identifier;
    by the identifier as written where the list does not hold it."""
    return PAGE.format(listed(written) or written)
