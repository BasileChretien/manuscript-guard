"""Derive `src/manuscript_guard/data/spdx_ids.txt` from the SPDX License List.

The data announcement links each licence of a deposit by its page on the SPDX list, and the
page's address holds the identifier in the list's own case: `MIT.html`, and no `mit.html`.
So the package holds the identifiers, and nothing else of the list: no name, no text.

The source file is not in this repository. To derive the data again:

    python tools/derive_spdx_ids.py path/to/licenses.json

The file must be the one pinned below, by its SHA-256, so that the committed data is a
function of a known source and of this script. To move to a later list, change `SOURCE`
here, run this, and read the diff of the data file.

Every identifier of the list is kept, the deprecated ones too: each still has its page.
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

#: The file this data is a function of.
SOURCE = {
    "name": "licenses.json",
    "version": "SPDX License List 3.29.0",
    "repository": "https://github.com/spdx/license-list-data",
    "tag": "v3.29.0",
    "path": "json/licenses.json",
    "sha256": "47d1cc681abe31166b342b6cc4aab13a6ba8ea5c48794697fe3bf8b1dbaf509a",
}

TARGET = Path(__file__).resolve().parent.parent / "src/manuscript_guard/data/spdx_ids.txt"


def derive(document: dict) -> list[str]:
    """The identifiers, sorted without regard to case. Two that differ by case alone would
    make the lookup a guess, so they are refused."""
    found = sorted({str(one["licenseId"]) for one in document["licenses"]}, key=str.lower)
    folded = [one.lower() for one in found]
    twice = sorted({one for one in folded if folded.count(one) > 1})
    if twice:
        raise SystemExit(f"identifiers that differ by case alone: {', '.join(twice)}")
    return found


def render(ids: list[str]) -> str:
    head = [
        "# The identifiers of the SPDX License List, one to a line, in the list's own case.",
        f"# Derived by tools/derive_spdx_ids.py from {SOURCE['path']} of",
        f"# {SOURCE['repository']} at {SOURCE['tag']} ({SOURCE['version']}),",
        f"# SHA-256 {SOURCE['sha256']}.",
        "# Never edited by hand. ATTRIBUTION.md says where the list is from.",
    ]
    return "\n".join([*head, *ids]) + "\n"


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(__doc__)
        return 2
    data = Path(argv[1]).read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    if digest != SOURCE["sha256"]:
        print(f"{argv[1]} is not the pinned source: its SHA-256 is {digest}, and "
              f"{SOURCE['sha256']} is the one named here", file=sys.stderr)  # fmt: skip
        return 1
    TARGET.write_bytes(render(derive(json.loads(data.decode("utf-8")))).encode("utf-8"))
    print(f"wrote {TARGET}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
