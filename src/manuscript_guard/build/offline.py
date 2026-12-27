"""A document built offline is made with nothing fetched.

pandoc asks the web by itself for a picture named by a web address, where it writes a Word file,
and for the style a dependent citation style names, where it formats the citations and finds no
copy. The build refuses both before pandoc runs, by name (`elsewhere.refuse_elsewhere`,
`document.beside_the_style`). What it does not see, a picture in a bibliography's entry for
instance, pandoc is kept from asking for (`environment`), and what it then says is read as a
refusal (`stopped`).

`--sandbox`, pandoc's own option, is not the way: citeproc is a filter, which it does not limit,
so the style is fetched all the same, and it hides the paper's own pictures from the Word writer
(measured, pandoc 3.9.0.2).
"""

from __future__ import annotations

import os
import re
from typing import TYPE_CHECKING

from manuscript_guard.said import say

if TYPE_CHECKING:
    from manuscript_guard.build.document import BuildError

#: What `http_proxy` holds for a pandoc that is to ask for nothing. Pandoc reads it as an address
#: before it opens a connection, whatever the scheme of what it asks for, and this is none, so it
#: stops there (`openURL`, the same in 2.19, 3.9 and 3.15) and quotes it.
NO_ADDRESS = "manuscript-guard-fetches-nothing"
_ASKED_FOR = re.compile(rf'Could\s+not\s+fetch\s+(?:resource\s+)?(\S+?):?\s+\w+\s+"{NO_ADDRESS}"')
_ADDRESS = re.compile(r'[a-z][a-z0-9+.-]+://[^\s"]+', re.IGNORECASE)


def environment() -> dict[str, str]:
    """The environment of a pandoc that is to ask the web for nothing."""
    others = {name: value for name, value in os.environ.items() if name.lower() != "http_proxy"}
    return {**others, "http_proxy": NO_ADDRESS}


def stopped(printed: str) -> BuildError | None:
    """The refusal of a document for which pandoc, run in `environment`, asked for something by
    a web address, named from what it `printed`; None where it asked for nothing."""
    from manuscript_guard.build.document import BuildError

    if NO_ADDRESS not in printed:
        return None
    asked = _ASKED_FOR.findall(printed) or _ADDRESS.findall(printed) or ["a web address"]
    return BuildError(say(
        "pandoc asked for {addresses}, which the paper, its bibliography or its citation style "
        "names on the web, and a document built offline is made with nothing fetched. The "
        "document is not built: save the file in the project, and name it there",
        addresses=list(dict.fromkeys(asked))))  # fmt: skip


__all__ = ["NO_ADDRESS", "environment", "stopped"]
