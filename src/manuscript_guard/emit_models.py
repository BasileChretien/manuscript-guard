"""The model card the emitter reads off a fitted model.

`read_statsmodels` reads the card of a statsmodels fit made through the formula API, and
raises for anything else: a card is read from the fit or not written. The rest of this
module is what it stands on. `emit.py` has the emitter, which publishes the card.
"""

from __future__ import annotations

import ast
import hashlib

from manuscript_guard.python_source import parsed


def _level(level: object) -> str:
    """A level as the fragment writes it: the text a reader sees, whatever its type."""
    if isinstance(level, bool):
        return str(level)
    if isinstance(level, float) and level.is_integer():
        return str(int(level))
    return str(level)


def _variables_in(code: str, columns: set[str]) -> list[str]:
    """The data's columns a formula's factor reads: `C(age, Treatment('18-44'))` reads age."""
    try:
        tree = parsed(code, mode="eval")
    except SyntaxError:
        return [code] if code in columns else []
    return sorted({node.id for node in ast.walk(tree) if isinstance(node, ast.Name)} & columns)


_COMPARISONS = (ast.Eq, ast.NotEq, ast.Lt, ast.LtE, ast.Gt, ast.GtE, ast.In, ast.NotIn)


def _compares(node: ast.AST) -> bool:
    if isinstance(node, ast.Compare):
        return all(isinstance(op, _COMPARISONS) for op in node.ops)
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.Not, ast.Invert)):
        return _compares(node.operand)
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "I":
        return len(node.args) == 1 and not node.keywords and _compares(node.args[0])
    return False


def _is_comparison(code: str) -> bool:
    """Whether a formula's factor is a comparison: `stage == 'IV'`, `I(age >= 65)`.

    Known by its syntax, at the top of the expression, bare or inside `I()`, and the negation
    of one. A comparison is true or false of each row, a binary term of its own, and G15
    does not hold it to the kind, the levels or the reference of the variable it reads. A
    comparison deeper in the expression (`C(stage == 'IV')`, `np.where(age > 65, 1, 0)`) is
    not one: what the call around it makes of it is not known from the syntax.
    """
    try:
        return _compares(parsed(code.strip(), mode="eval").body)
    except SyntaxError:
        return False


def _treatment_levels(categories: tuple, suffixes: list[str]) -> list[str] | None:
    """The level each column of a treatment coding stands for, written as the levels are.

    patsy names such a column "[T.<level>]" with the level as Python prints it, so a float
    code is "[T.2.0]" where the levels say "2". Each suffix is therefore looked up among the
    names patsy gives the categories. None where that does not give one level for each
    column: another coding, or two categories written alike ("1" beside 1), where the
    reference would be a guess.
    """
    levels = [_level(category) for category in categories]
    named = {
        "[T.%s]" % (category,): level  # noqa: UP031 - written as patsy writes it
        for category, level in zip(categories, levels, strict=True)
    }
    if len(named) != len(levels) or len(set(levels)) != len(levels):
        return None
    if not suffixes or any(suffix not in named for suffix in suffixes):
        return None
    return [named[suffix] for suffix in suffixes]


def _entered(factor: object, info: object, contrast: object, columns: set[str]) -> tuple:
    """How a term took one factor, and for a treatment coding the level of each column."""
    record: dict = {"expression": factor.code, "variables": _variables_in(factor.code, columns)}
    shown = None
    if info.type == "categorical":
        record["as"] = "categorical"
        record["levels"] = [_level(level) for level in info.categories]
        suffixes = list(contrast.column_suffixes) if contrast is not None else []
        shown = _treatment_levels(info.categories, suffixes)
        left = [level for level in record["levels"] if level not in shown] if shown else []
        if len(left) == 1:
            record["reference"] = left[0]
    else:
        record["as"] = "numerical"
    if _is_comparison(factor.code):
        record["comparison"] = True
    return record, shown


def _by_level(
    record: dict, shown: list[str], columns_at: range, exog: object, successes: list[float]
) -> dict[str, int]:
    """The events at each level of a term of one categorical variable."""
    by_level = dict.fromkeys(record["levels"], 0.0)
    for row, outcome in zip(exog, successes, strict=True):
        hit = [level for level, at in zip(shown, columns_at, strict=True) if row[at] == 1]
        by_level[hit[0] if hit else record["reference"]] += outcome
    return {level: int(count) for level, count in by_level.items()}


def _outcome(model: object, data: object, columns: set[str]) -> tuple[dict, bool | None]:
    """The outcome as the formula has it, and whether it is two columns of counts.

    statsmodels names a one-column outcome by its expression. A binomial outcome of two
    columns is either grouped data, `successes + failures`, or one categorical variable with
    a column for each level; which, and the expressions, are read from the design of the
    left-hand side. None where there are several columns and no such design to read.
    """
    names = model.endog_names
    info = getattr(getattr(data, "orig_endog", None), "design_info", None)
    factors = [factor for term in getattr(info, "terms", ()) for factor in term.factors]
    if isinstance(names, str) or not factors:
        codes, counts = [str(names)], False if isinstance(names, str) else None
    else:
        codes = [factor.code for factor in factors]
        counts = all(info.factor_infos[factor].type == "numerical" for factor in factors)
    read = {variable for code in codes for variable in _variables_in(code, columns)}
    record: dict = {"expression": " + ".join(codes), "variables": sorted(read)}
    if len(codes) == 1 and _is_comparison(codes[0]):
        record["comparison"] = True
    return record, counts


def _successes(model: object, data: object, counts: bool | None) -> tuple:
    """For a binary outcome, the events of each row and, for grouped data, the trials in all.

    Grouped data are read where the outcome is two columns of counts: the first holds the
    events, and `n_trials` the total of each row. An outcome of one column that is not 0 or
    1 is a proportion, whose trials are in weights that may be anything else as well, so no
    events are recorded for it. (None, None) for whatever cannot be read exactly.
    """
    trials = getattr(model, "n_trials", None)
    if counts is None or (counts and trials is None):
        return None, None
    if counts:
        return [float(row[0]) for row in data.endog], int(round(sum(map(float, trials))))
    each = [float(value) for value in model.endog]
    if any(value not in (0.0, 1.0) for value in each):
        return None, None
    return each, None


def _statsmodels_engine(model: object) -> dict:
    engine = {"language": "Python", "package": "statsmodels", "class": type(model).__name__}
    family = getattr(model, "family", None)
    if family is not None:
        engine["family"] = type(family).__name__
        engine["link"] = type(family.link).__name__
    return engine


def _converged(fit: object) -> bool:
    if hasattr(fit, "converged"):
        return bool(fit.converged)
    if isinstance(getattr(fit, "mle_retvals", None), dict):
        return bool(fit.mle_retvals.get("converged", True))
    return True


def _units(frame, data, unit: str) -> int:
    """How many distinct values of `unit` the rows the model used hold.

    The frame is the data the fit read, `subset=` applied, and the rows it dropped for
    missing values are left out. A row with no unit is refused: how many units such rows
    hold cannot be counted, and counted one way here and another in R, the two emitters
    disagreed (round 1 of #268).
    """
    if unit not in {str(column) for column in frame.columns}:
        raise ValueError(
            f"model: unit {unit!r} is not a column of the data the model was fitted on"
        )
    dropped = set(getattr(data, "missing_row_idx", None) or [])
    used = [at for at in range(len(frame)) if at not in dropped]
    column, missing = frame[unit], frame[unit].isna()
    absent = sum(1 for at in used if missing.iloc[at])
    if absent:
        raise ValueError(
            f"model: unit {unit!r} is missing in {absent} of the rows the model used, so how "
            f"many units they hold cannot be counted"
        )
    return len({column.iloc[at] for at in used})


def rows_digest(labels) -> str:
    """The digest of a fit's rows: the SHA-256 of their labels, one to a line."""
    return hashlib.sha256("\n".join(labels).encode("utf-8")).hexdigest()


def read_statsmodels(fit: object, unit: str | None = None) -> dict:
    """The model card of a statsmodels fit made through the formula API.

    Raises ValueError for anything else: a card is read from the fit or not written, since
    a model described by hand is the thing this exists to replace.

    `unit` names the column of the data whose values the rows belong to, a patient or a
    site: the card then counts the units among the rows used, beside the fit's covariance
    type, so that G15 can say when several rows of one unit were taken as independent.
    """
    model = getattr(fit, "model", None)
    data = getattr(model, "data", None)
    spec = getattr(data, "design_info", None) or getattr(data, "model_spec", None)
    frame = getattr(data, "frame", None)
    if model is None or spec is None or frame is None or not hasattr(spec, "term_codings"):
        raise ValueError(
            "model: not a statsmodels fit made through the formula API (smf.glm, smf.logit, "
            "smf.ols and the like), so the terms cannot be read from it"
        )
    columns = {str(column) for column in frame.columns}
    engine = _statsmodels_engine(model)
    outcome, counts = _outcome(model, data, columns)
    binary = engine.get("family") == "Binomial" or engine["class"] in ("Logit", "Probit")
    successes, trials = _successes(model, data, counts) if binary else (None, None)

    slices = dict(spec.term_name_slices)
    exog = model.exog
    terms, events_by_level = [], {}
    for term in spec.terms:
        if not term.factors:
            continue
        entered = []
        for coding in spec.term_codings[term]:
            for factor in coding.factors:
                contrast = coding.contrast_matrices.get(factor)
                record, shown = _entered(factor, spec.factor_infos[factor], contrast, columns)
                if successes is not None and len(term.factors) == 1 and "reference" in record:
                    columns_at = range(*slices[term.name()].indices(exog.shape[1]))
                    counted = _by_level(record, shown, columns_at, exog, successes)
                    for variable in record["variables"]:
                        events_by_level[variable] = dict(counted)
                entered.append(record)
        terms.append({"term": term.name(), "entered": entered})

    card: dict = {
        "engine": engine,
        "formula": str(model.formula),
        "outcome": outcome,
        "terms": terms,
        "parameters": int(exog.shape[1] - getattr(model, "k_constant", 0)),
        "n_input": len(frame),
        "n_used": len(model.endog),
        "n_dropped": len(list(getattr(data, "missing_row_idx", None) or [])),
        "converged": _converged(fit),
    }
    covariance = getattr(fit, "cov_type", None)
    if isinstance(covariance, str):
        card["covariance"] = covariance
    labels = getattr(data, "row_labels", None)
    if labels is not None:
        card["rows_sha256"] = rows_digest(str(label) for label in labels)
    if _varies(getattr(model, "offset", None)) or _varies(getattr(model, "exposure", None)):
        card["offset"] = True
    if unit is not None:
        card["unit"] = {"column": unit, "units": _units(frame, data, unit)}
    if successes is not None:
        card["events"] = int(sum(successes))
        if trials is not None:
            card["trials"] = trials
        if events_by_level:
            card["events_by_level"] = events_by_level
    return card


def _varies(values: object) -> bool:
    """Whether an offset or an exposure differs between rows. A constant one, nought or the
    log of one person-time for all, is the intercept's and makes no rate (round 2 of #289:
    it was taken for a rate model, and the variance of a risk ratio went unread)."""
    if values is None:
        return False
    import numpy as np

    array = np.asarray(values, dtype=float).ravel()
    return array.size > 1 and bool(np.ptp(array) > 0)
