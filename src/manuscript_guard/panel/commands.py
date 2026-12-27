"""What `manuscript-guard review --providers` and `review --run` print and return.

Kept out of `cli.py`, which only parses the flags and hands over.
"""

from __future__ import annotations

import sys
from collections.abc import Mapping, Sequence
from pathlib import Path

from manuscript_guard.contracts import ContractError, load_project
from manuscript_guard.contracts.project import PAPER_FILE, find_root
from manuscript_guard.gates.review import reading_slug
from manuscript_guard.panel.providers import (
    ConfigError,
    Provider,
    configured_models,
    key_is_set,
    known_providers,
    passed_on,
    read_key,
    untold,
)

EXAMPLE = "review:\n  models: [openai/<model>, mistral/<model>, moonshot/<model>]"


def _key_words(provider: Provider, environ: Mapping[str, str] | None) -> tuple[str, str]:
    """The variable's name and whether it is set. Never anything of the key."""
    state = key_is_set(provider, environ)
    if state is None:
        return "(none)", "-"
    return provider.key_env or "", "set" if state else "unset"


def _shown(path: Path, root: Path) -> str:
    """A path as the author is shown it: relative to the project where it is inside it."""
    try:
        return path.relative_to(root).as_posix()
    except ValueError:
        return path.as_posix()


def _table(rows: Sequence[tuple[str, ...]]) -> str:
    widths = [max(len(row[i]) for row in rows) for i in range(len(rows[0]))]
    return "\n".join(
        "  ".join(cell.ljust(width) for cell, width in zip(row, widths, strict=True)).rstrip()
        for row in rows
    )


def list_providers(start: Path, environ: Mapping[str, str] | None = None, *,
                   as_json: bool = False) -> int:  # fmt: skip
    """List the providers, each key's variable and whether it is set, or with `as_json` say it as
    data, with each one's terms. Where the list holds a model that Ollama serves here, that
    Ollama is asked where it runs (`panel.ollama`).

    Works outside a project, where it shows the built-in providers only.
    """
    from manuscript_guard.panel.ollama import located
    from manuscript_guard.panel.plan import where_one_goes

    try:
        find_root(start)
    except ContractError:
        project = None
    else:
        # A paper.yaml that cannot be read is an error to report, not a missing project.
        project, _ = load_project(start)
    paper = project.paper if project is not None else {}

    try:
        known = known_providers(paper)
        models = located(configured_models(paper))
    except ConfigError as exc:
        print(f"manuscript-guard: {exc}", file=sys.stderr)
        return 2

    if as_json:
        from manuscript_guard.panel.as_data import providers

        print(providers(project, known, models, environ))
        return 0

    rows = [("provider", "key variable", "key", "host")]
    for provider in known.values():
        variable, state = _key_words(provider, environ)
        where = provider.host + ("  (this machine)" if provider.local else "")
        rows.append((provider.name, variable, state, where))
    print(_table(rows))
    print()

    if project is None:
        print("No paper.yaml here, so only the built-in providers are shown.")
        return 0
    if not models:
        print("paper.yaml lists no models. To have a panel read by several, add:\n")
        print(EXAMPLE)
        return 0

    print("review.models in paper.yaml:")
    ready = []
    for model in models:
        state = "ready"
        if key_is_set(model.provider, environ) is False:
            state = f"{model.provider.key_env} is not set"
        else:
            try:
                read_key(model.provider, environ)
            except ConfigError:
                state = f"{model.provider.key_env} is set, but to something that is not a key"
        if passed_on(model) or untold(model):
            state += f"; {where_one_goes(model)}"
        ready.append((f"  {model.reader}", state))
    print(_table(ready))
    return 0


def run_panel(
    start: Path,
    *,
    round_number: int | None,
    one_each: bool,
    dry_run: bool,
    yes: bool = False,
    environ: Mapping[str, str] | None = None,
    design: bool = False,
    as_json: bool = False,
    agreed: str | None = None,
) -> int:
    """Have a round of the panel read by the models in `review.models`: of the manuscript,
    or with `design` a design round, which reads the plan.

    The same statement is printed whether or not anything is sent: which files go to which
    host, and how many calls that is. A dry run stops there, and with `as_json` says it as data
    in place of the text. A run then needs a yes, typed at a terminal or given as `--yes`, and
    without one sends nothing and writes nothing. `agreed` is the fingerprint of the statement a
    front end showed the person who said yes: a run that would send anything else sends nothing.
    """
    from manuscript_guard.panel.plan import PlanError, describe, make_plan, unread
    from manuscript_guard.panel.prompt import leads_out

    project, contract = load_project(start)
    # What a request says about the paper is read from paper.yaml, so a file its schema
    # refuses is not planned from: a keyword list written as one string was sent letter by
    # letter. `check` reports the same findings; here they stop the plan.
    broken = [
        finding
        for finding in contract.failures
        if finding.path is not None and finding.path.name == PAPER_FILE
    ]
    if broken:
        said = "; ".join(finding.message for finding in broken[:5])
        print(
            f"manuscript-guard: {PAPER_FILE} does not fit its schema, so nothing is planned "
            f"from it: {said}",
            file=sys.stderr,
        )
        return 2
    # A front end's person reads what is sent on its screen, not `paper.yaml`, whose author may be
    # somebody else: one could have another paper of theirs sent as this one, or what would be
    # sent written to a shared folder of the author's before anybody said yes.
    asks = as_json or agreed is not None
    out = leads_out(project) if asks else None
    if out is not None:
        which, folder = out
        return _refused_outside(f"{folder}, which is `paths.{which}` in {PAPER_FILE},")
    try:
        plan = make_plan(project, round_number=round_number, one_each=one_each, design=design)
    except PlanError as exc:
        print(f"manuscript-guard: {exc}", file=sys.stderr)
        return 2
    linked = _linked_outside(plan, project) if asks else None
    if linked is not None:
        return _refused_outside(_shown(linked, project.root))

    if as_json:
        return _dry_run_as_data(plan, project, environ)
    print(describe(plan, project, environ))
    print()
    if not plan.calls:
        waiting = unread(project, plan.round, design=plan.design)
        if waiting:
            print(
                "Every reading this run would ask for is on file, so there is nothing to "
                "send. The round is not complete:"
            )
            print(_still_waiting(waiting, design=plan.design, round_number=plan.round))
            return 1
        print("Every reading of this round is already on file, so there is nothing to send.")
        return 0
    stopped = " ".join(_not_to_be_sent(plan, project))
    if stopped and not dry_run:
        print(f"manuscript-guard: nothing was sent. {stopped}", file=sys.stderr)
        return 2
    if agreed is not None and agreed != plan.fingerprint:
        print("manuscript-guard: nothing was sent. What this run would send is not what was "
              "agreed to: the manuscript, the panel or paper.yaml has changed since. Ask `review "
              "--run --dry-run --json` again, and show the person what it says now.",
              file=sys.stderr)  # fmt: skip
        return 2
    if dry_run:
        if stopped:
            print(f"A run would send nothing: {stopped}\n")
        return _dry_run(plan, project)
    return _send(plan, project, yes, environ)


def _refused_outside(what: str) -> int:
    print(f"manuscript-guard: nothing was sent. {what} is outside the paper's folder, or is "
          "reached by a link that leads out of it. Where a front end asks the person, the panel "
          "reads and writes in the paper's own folder only. Keep it there, or run "
          "`manuscript-guard review --run` in a terminal.", file=sys.stderr)  # fmt: skip
    return 2


def _linked_outside(plan, project) -> Path | None:
    """Of what this plan reads and writes further in than the folders `leads_out` asks of, the
    first that a link takes out of the paper's folder. The manuscript's files are held to it as
    they are read (`panel.prompt`)."""
    from manuscript_guard.gates.design import plan_path
    from manuscript_guard.methods_review import review_path
    from manuscript_guard.panel.plan import dry_run_dir
    from manuscript_guard.panel.prompt import _inside
    from manuscript_guard.panel.run import refused_path

    places = [plan_path(project), review_path(project)] if plan.design else []
    places += [dry_run_dir(plan, project), plan.panel]
    places += [refused_path(project, plan, call) for call in plan.calls]
    return next((one for one in places if not _inside(one, project.root)), None)


def _not_to_be_sent(plan, project) -> list[str]:
    """Why this plan is not sent, whatever the person says: Ollama has not said whether one of
    its models stays on this machine, or the data custodian restricts sending and has not
    authorised a provider off it as it now stands. Of a model Ollama has said nothing of, the
    first is said and not the second, which it may turn out not to need."""
    from manuscript_guard.panel.custodian import unauthorised
    from manuscript_guard.panel.plan import not_known

    called = [call.model for call in plan.calls if not untold(call.model)]
    restricted = " ".join(f"{f.message}; {f.hint}." for f in unauthorised(project, called))
    return [why for why in (not_known(plan), restricted) if why]


def _still_waiting(
    waiting: Sequence[tuple[str, str]], *, design: bool = False, round_number: int = 1
) -> str:
    """The readers the panel names that have not reported, and the two ways out. The command
    names the round, which `--record` takes as the first where it is not given (round 1 of
    #316: a reading of round 2 was filed in round 1)."""
    rows = _table([(f"  {reviewer}", reader) for reviewer, reader in waiting])
    return (
        "the panel names these readers, and their readings are not on file:\n"
        f"{rows}\n"
        "This run did not ask them: they are not in review.models, or --one-each dealt "
        "another model to that reviewer. A model is listed there and the command run again. "
        "A person files their own reading: `manuscript-guard review --record <reviewer> "
        + ("--design " if design else "") +
        f"--round {round_number} --reading <who> --verdict <verdict>`. A reader that is not "
        "going to report is taken out of its reviewer's `readers` in the panel file."
    )


def _not_asked(plan, waiting: list[tuple[str, str]]) -> list[tuple[str, str]]:
    """Of the readers a round waits for, those this run does not ask."""
    asked = {(call.reviewer, call.filename) for call in plan.calls}
    return [(reviewer, reader) for reviewer, reader in waiting
            if (reviewer, f"{reviewer}.{reading_slug(reader)}") not in asked]  # fmt: skip


def _dry_run_as_data(plan, project, environ: Mapping[str, str] | None) -> int:
    """The dry run as data: the same requests written, and the same exit status."""
    from manuscript_guard.panel.as_data import sending
    from manuscript_guard.panel.plan import unread, write_dry_run
    from manuscript_guard.panel.run import unfileable

    waiting = _not_asked(plan, unread(project, plan.round, design=plan.design))
    if not plan.calls:
        print(sending(plan, project, waiting=waiting, environ=environ))
        return 1 if waiting else 0
    write_dry_run(plan, project)
    unfiled = unfileable(project, plan)
    stops = [*_not_to_be_sent(plan, project), *([unfiled] if unfiled else [])]
    print(sending(plan, project, stops=stops, waiting=waiting, environ=environ))
    return 0


def _dry_run(plan, project) -> int:
    from manuscript_guard.panel.plan import AS_TEXT, dry_run_dir, write_dry_run

    written = write_dry_run(plan, project)
    where = _shown(dry_run_dir(plan, project), project.root)
    print(
        "Dry run: nothing was sent. The request bodies, exactly as a run would send them, "
        f"are in {where}/ with the SHA-256 of each:"
    )
    by_name = {call.filename: call for call in plan.calls}
    print(_table([(f"  {path.name}", by_name[path.stem].prompt_sha256) for path in written]))
    print(f"\nTo read what they say, open {where}/{AS_TEXT}.")
    return 0


def interactive() -> bool:
    """Whether somebody is there to be asked."""
    try:
        return sys.stdin.isatty()
    except (AttributeError, ValueError):
        return False


def _agreed(plan, hosts: str) -> bool:
    """Ask, and take nothing but the word yes for an answer."""
    calls = f"{len(plan.calls)} call{'' if len(plan.calls) == 1 else 's'}"
    try:
        typed = input(f"Send these {calls} to {hosts}? Type yes to send: ")
    except (EOFError, KeyboardInterrupt):
        # A closed prompt, or Ctrl+C, which is how many people say no.
        return False
    return typed.strip().lower() == "yes"


def _send(plan, project, yes: bool, environ: Mapping[str, str] | None) -> int:
    from manuscript_guard.panel.plan import passed_on_to, unread
    from manuscript_guard.panel.run import (
        REFUSED_DIR,
        missing_keys,
        providers_of,
        run_plan,
        unfileable,
        write_panel,
    )
    from manuscript_guard.record import RecordError

    # Known before anything is sent, so nothing is: half a panel sent for a reason that could
    # have been said in advance is a round to finish and a manuscript already disclosed.
    missing = missing_keys(plan, environ)
    if missing:
        names = ", ".join(f"{p.key_env} (for {p.name})" for p in missing)
        print(
            f"manuscript-guard: nothing was sent. Not set in the environment: {names}. Set "
            "it, or take that provider's models out of review.models in paper.yaml.",
            file=sys.stderr,
        )
        return 2

    for provider in providers_of(plan):
        try:
            read_key(provider, environ)
        except ConfigError as exc:
            print(f"manuscript-guard: nothing was sent. {exc}", file=sys.stderr)
            return 2

    # A record holds more than the reply, and what the tool adds has to fit its schema too.
    why = unfileable(project, plan)
    if why:
        print(
            "manuscript-guard: nothing was sent. No reply could be filed as a review record "
            f"of this {'plan' if plan.design else 'manuscript'} as it stands: {why}",
            file=sys.stderr,
        )
        return 2

    # The line the author answers says where the manuscript goes, not only the address it
    # is handed to: an Ollama cloud model is reached at localhost and sent on from there.
    hosts = ", ".join(
        " and on to ".join([provider.host, *passed_on_to(plan, provider)])
        for provider in providers_of(plan)
    )
    if not yes:
        if not interactive():
            what = "plan" if plan.design else "manuscript"
            print(
                f"manuscript-guard: nothing was sent. The {what} is unpublished and this "
                f"would send it to {hosts}; that needs a yes. Run the command in a terminal "
                "to be asked, or add --yes.",
                file=sys.stderr,
            )
            return 2
        if not _agreed(plan, hosts):
            print("Nothing was sent.", file=sys.stderr)
            return 2

    try:
        panel = write_panel(project, plan)
    except RecordError as exc:
        print(f"manuscript-guard: nothing was sent. {exc}", file=sys.stderr)
        return 2
    print(f"panel: {panel.relative_to(project.root).as_posix()}")

    def say(outcome) -> None:
        who = f"  {outcome.call.reviewer}  {outcome.call.model.reader}"
        if outcome.filed:
            count = f"{outcome.findings} finding{'' if outcome.findings == 1 else 's'}"
            major = f" ({outcome.major} major)" if outcome.major else ""
            quotes = (f"; {outcome.anchored} anchored, {outcome.unanchored} unanchored"
                      + (f" ({outcome.short} too short)" if outcome.short else "")
                      if outcome.anchored or outcome.unanchored else "")  # fmt: skip
            print(f"{who}  filed: {outcome.verdict}, {count}{major}{quotes}", flush=True)
        else:
            print(f"{who}  not filed: {outcome.failure}", flush=True)

    def stopping() -> None:
        print(
            "Stopping: no further call is sent. Waiting for the calls already made, whose "
            "replies are filed; they cannot be recalled.",
            flush=True,
        )

    outcomes = run_plan(project, plan, environ=environ, say=say, stopping=stopping,
                        waiting=_said_waiting)  # fmt: skip
    filed = [outcome for outcome in outcomes if outcome.filed]
    unsent = [outcome for outcome in outcomes if not outcome.sent]
    where = plan.round_dir(project).relative_to(project.root).as_posix()
    print(f"\nFiled {len(filed)} of {len(outcomes)} readings in {where}/.")
    if unsent:
        print(f"The run was stopped: {len(unsent)} of {len(outcomes)} calls were not sent.")
    if len(filed) < len(outcomes):
        print(
            "The round is not complete until the rest are filed: the panel names every "
            "reader that was asked. Run the command again to ask only for those."
        )
        if any(outcome.kept for outcome in outcomes):
            print(
                f"A reply that was refused is kept to read in {where}/{REFUSED_DIR}/. It is "
                "not a review record and no check counts it."
            )
    # Readers the panel names that this run did not ask. Without this the command said two
    # of two were filed, and exited 0, with the panel still waiting for two others.
    others = _not_asked(plan, unread(project, plan.round, design=plan.design))
    if others:
        print("The round is not complete: "
              + _still_waiting(others, design=plan.design, round_number=plan.round))
    print(
        f"`manuscript-guard review{' --design' if plan.design else ''}` shows where the round "
        "stands. Answer each major finding in its record with a `resolution` or an "
        "`overridden`."
    )
    return 0 if len(filed) == len(outcomes) and not others else 1


def _said_waiting(call, seconds: float, timeout: float) -> None:
    """A line while a call is waited for, every minute (Basile, 2026-12-15, "Progress
    lines"): "still waiting (4 min of 10)"."""
    print(f"  {call.reviewer}  {call.model.reader}  {waiting_line(seconds, timeout)}", flush=True)


def waiting_line(seconds: float, timeout: float) -> str:
    """How long a call has been waited for, of how long it may be, in minutes."""
    return f"still waiting ({round(seconds / 60):d} min of {timeout / 60:g})"


__all__ = ["interactive", "list_providers", "run_panel", "waiting_line"]
