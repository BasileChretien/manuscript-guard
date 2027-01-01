"""`review --suggestions --json`: the wordings a round asks for, and where each stands in the
text."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Iterable

from manuscript_guard.contracts import load_project


def cmd_suggested(args: argparse.Namespace, others: Iterable[str]) -> int:
    """Print them. `others` are the options of `review` that are not taken here."""
    from manuscript_guard import suggestions_told
    from manuscript_guard.suggestions import SuggestionsError

    given = next((name for name in others if getattr(args, name, None) not in (None, False)), None)
    if given is not None:
        print("manuscript-guard: --suggestions --json says which wordings a round asks for, on "
              f"its own or with --round, and not with --{given.replace('_', '-')}",
              file=sys.stderr)  # fmt: skip
        return 2
    project, _ = load_project(args.path)
    try:
        said = suggestions_told.told(project, args.round)
    except SuggestionsError as error:
        print(f"manuscript-guard: {error}", file=sys.stderr)
        return 2
    print(suggestions_told.as_json(suggestions_told.as_data(project, said)))
    return 0


__all__ = ["cmd_suggested"]
