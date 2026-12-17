"""Invent the cohort of the showcase's mock paper, analyse it, and write what it found.

Nothing here is real. Exemplamine and comparadol are invented drugs, the people are drawn
from a seeded random generator, and the "Example Regional Health Database" does not exist.
The paper in `paper/` was then written by hand from these outputs, as a paper is when no
tool binds its numbers, and mistakes were put into it on purpose (see docs/showcase.md).

Seeded, so every run writes the same files. Needs numpy and matplotlib.

    python analysis.py
"""

from __future__ import annotations

import csv
import math
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
RESULTS = HERE / "results"
FIGURES = HERE / "figures"
SEED = 20261217
IDENTIFIED = 2431
DAYS = 365
AGE_GROUPS = ((65, 74, "65-74"), (75, 84, "75-84"), (85, 200, "85+"))
SMOKING = ("never", "former", "current")
DRUGS = ("exemplamine", "comparadol")


def _logistic(x: np.ndarray) -> np.ndarray:
    return 1.0 / (1.0 + np.exp(-x))


def invent(rng: np.random.Generator) -> dict[str, np.ndarray]:
    """Everyone the database would list as starting either drug, before any exclusion."""
    n = IDENTIFIED
    age = np.clip(np.rint(rng.normal(76, 8, n)), 55, 99).astype(int)
    prior_use = rng.random(n) < 0.12
    missing = rng.random(n) < 0.10
    woman = rng.random(n) < 0.60
    diabetes = rng.random(n) < 0.22
    smoking = rng.choice(3, size=n, p=(0.55, 0.33, 0.12))
    prior_fall = rng.random(n) < _logistic(-1.6 + 0.05 * (age - 76))
    medicines = rng.poisson(np.clip(4 + 0.08 * (age - 76), 1, None))
    exposed = rng.random(n) < _logistic(-0.55 + 0.03 * (age - 76) + 0.45 * prior_fall)
    risk = _logistic(-2.55 + 0.045 * (age - 76) + 0.75 * prior_fall + 0.15 * woman
                     + math.log(1.35) * exposed)  # fmt: skip
    fell = rng.random(n) < risk
    day = np.where(fell, np.minimum(DAYS, 1 + np.floor(rng.random(n) * DAYS)), DAYS).astype(int)
    return {"age": age, "prior_use": prior_use, "missing": missing, "woman": woman,
            "diabetes": diabetes, "smoking": smoking, "prior_fall": prior_fall,
            "medicines": medicines, "exposed": exposed, "fell": fell, "day": day}  # fmt: skip


def age_group(age: np.ndarray) -> np.ndarray:
    group = np.zeros(age.shape, dtype=int)
    for index, (low, high, _) in enumerate(AGE_GROUPS):
        group[(age >= low) & (age <= high)] = index
    return group


def flow(people: dict[str, np.ndarray]) -> tuple[list[tuple[str, int]], np.ndarray]:
    young = people["age"] < 65
    used = ~young & people["prior_use"]
    eligible = ~young & ~used
    missing = eligible & people["missing"]
    kept = eligible & ~missing
    steps = [
        ("identified", IDENTIFIED),
        ("excluded_under_65", int(young.sum())),
        ("excluded_prior_use", int(used.sum())),
        ("eligible", int(eligible.sum())),
        ("excluded_missing_data", int(missing.sum())),
        ("analysed", int(kept.sum())),
        ("analysed_exemplamine", int((kept & people["exposed"]).sum())),
        ("analysed_comparadol", int((kept & ~people["exposed"]).sum())),
    ]
    return steps, kept


def smd_binary(p1: float, p0: float) -> float:
    pooled = (p1 * (1 - p1) + p0 * (1 - p0)) / 2
    return 0.0 if pooled == 0 else (p1 - p0) / math.sqrt(pooled)


def smd_continuous(x1: np.ndarray, x0: np.ndarray) -> float:
    return (x1.mean() - x0.mean()) / math.sqrt((x1.var(ddof=1) + x0.var(ddof=1)) / 2)


def table1(cohort: dict[str, np.ndarray]) -> list[dict[str, object]]:
    exposed = cohort["exposed"]
    groups = (exposed, ~exposed)
    rows: list[dict[str, object]] = []

    def counts(name: str, level: str, flag: np.ndarray) -> None:
        row: dict[str, object] = {"variable": name, "level": level}
        shares = []
        for drug, mask in zip(DRUGS, groups, strict=True):
            n = int((flag & mask).sum())
            share = n / int(mask.sum())
            row[f"{drug}_n"] = n
            row[f"{drug}_percent"] = round(100 * share, 3)
            shares.append(share)
        row["smd"] = round(smd_binary(*shares), 4)
        rows.append(row)

    def mean_sd(name: str, values: np.ndarray) -> None:
        row: dict[str, object] = {"variable": name, "level": "mean_sd"}
        for drug, mask in zip(DRUGS, groups, strict=True):
            row[f"{drug}_mean"] = round(float(values[mask].mean()), 4)
            row[f"{drug}_sd"] = round(float(values[mask].std(ddof=1)), 4)
        row["smd"] = round(smd_continuous(values[exposed], values[~exposed]), 4)
        rows.append(row)

    rows.append({"variable": "participants", "level": "n",
                 "exemplamine_n": int(exposed.sum()), "comparadol_n": int((~exposed).sum())})
    mean_sd("age_years", cohort["age"].astype(float))
    groups_of = age_group(cohort["age"])
    for index, (_, _, label) in enumerate(AGE_GROUPS):
        counts("age_group", label, groups_of == index)
    counts("women", "yes", cohort["woman"])
    counts("diabetes", "yes", cohort["diabetes"])
    counts("prior_fall", "yes", cohort["prior_fall"])
    for index, label in enumerate(SMOKING):
        counts("smoking", label, cohort["smoking"] == index)
    mean_sd("medicines", cohort["medicines"].astype(float))
    return rows


def mantel_haenszel(cohort: dict[str, np.ndarray]) -> tuple[float, float, float]:
    """The risk ratio over strata of age group and sex, with Greenland and Robins's variance."""
    strata = age_group(cohort["age"]) * 2 + cohort["woman"].astype(int)
    numerator = denominator = variance_sum = 0.0
    for stratum in np.unique(strata):
        mask = strata == stratum
        exposed = cohort["exposed"][mask]
        fell = cohort["fell"][mask]
        a, n1 = float((fell & exposed).sum()), float(exposed.sum())
        c, n0 = float((fell & ~exposed).sum()), float((~exposed).sum())
        total = n1 + n0
        numerator += a * n0 / total
        denominator += c * n1 / total
        variance_sum += (n1 * n0 * (a + c) - a * c * total) / total**2
    ratio = numerator / denominator
    se = math.sqrt(variance_sum / (numerator * denominator))
    return ratio, ratio * math.exp(-1.96 * se), ratio * math.exp(1.96 * se)


def crude(cohort: dict[str, np.ndarray]) -> tuple[float, float, float]:
    exposed, fell = cohort["exposed"], cohort["fell"]
    a, n1 = float((fell & exposed).sum()), float(exposed.sum())
    c, n0 = float((fell & ~exposed).sum()), float((~exposed).sum())
    ratio = (a / n1) / (c / n0)
    se = math.sqrt(1 / a - 1 / n1 + 1 / c - 1 / n0)
    return ratio, ratio * math.exp(-1.96 * se), ratio * math.exp(1.96 * se)


def e_value(ratio: float) -> float:
    return ratio + math.sqrt(ratio * (ratio - 1)) if ratio > 1 else 1.0


def chi_square(flag: np.ndarray, fell: np.ndarray) -> tuple[float, float]:
    """Pearson's chi-square, one degree of freedom, no continuity correction."""
    table = np.array([[(flag & fell).sum(), (flag & ~fell).sum()],
                      [(~flag & fell).sum(), (~flag & ~fell).sum()]], dtype=float)  # fmt: skip
    expected = np.outer(table.sum(1), table.sum(0)) / table.sum()
    statistic = float(((table - expected) ** 2 / expected).sum())
    return statistic, math.erfc(math.sqrt(statistic / 2))


def substudy(rng: np.random.Generator, cohort: dict[str, np.ndarray]) -> list[dict[str, object]]:
    """A telephone questionnaire in a random 13 and 15 of the two groups: an adherence score
    from 0 to 10, a whole number for each person."""
    rows = []
    for drug, mask, size, chance in (("exemplamine", cohort["exposed"], 13, 0.62),
                                     ("comparadol", ~cohort["exposed"], 15, 0.66)):  # fmt: skip
        chosen = rng.choice(np.flatnonzero(mask), size=size, replace=False)
        scores = rng.binomial(10, chance, size=size)
        rows.append({"group": drug, "n": size, "people": len(chosen),
                     "score_sum": int(scores.sum()),
                     "score_mean": round(float(scores.mean()), 4),
                     "score_sd": round(float(scores.std(ddof=1)), 4)})  # fmt: skip
    return rows


def write(path: Path, rows: list[dict[str, object]]) -> None:
    fields: list[str] = []
    for row in rows:
        fields += [key for key in row if key not in fields]
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def figure(cohort: dict[str, np.ndarray], path: Path, swapped: bool) -> None:
    """The cumulative share with a fall by day. `swapped` draws it with the two groups'
    names exchanged, as the draft the paper was first sent with had it."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    days = np.arange(DAYS + 1)
    fig, ax = plt.subplots(figsize=(6, 4), dpi=150)
    names = ("Comparadol", "Exemplamine") if swapped else ("Exemplamine", "Comparadol")
    for name, mask, style in zip(names, (cohort["exposed"], ~cohort["exposed"]), ("-", "--"),
                                 strict=True):  # fmt: skip
        fell, day = cohort["fell"][mask], cohort["day"][mask]
        share = [100 * float((fell & (day <= d)).sum()) / mask.sum() for d in days]
        ax.step(days, share, style, where="post", color="black", label=name)
    ax.set_xlabel("Days since the first prescription")
    ax.set_ylabel("Fell and needed hospital care (%)")
    ax.set_xlim(0, DAYS)
    ax.set_ylim(0, 16)
    ax.legend(frameon=False, loc="upper left")
    ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    fig.savefig(path, metadata={"Software": None})
    plt.close(fig)


def main() -> None:
    rng = np.random.default_rng(SEED)
    people = invent(rng)
    steps, kept = flow(people)
    cohort = {name: values[kept] for name, values in people.items()}
    RESULTS.mkdir(exist_ok=True)
    FIGURES.mkdir(exist_ok=True)
    write(RESULTS / "flow.csv", [{"step": step, "n": n} for step, n in steps])
    write(RESULTS / "table1.csv", table1(cohort))

    outcomes = []
    for drug, mask in zip(DRUGS, (cohort["exposed"], ~cohort["exposed"]), strict=True):
        events, n = int(cohort["fell"][mask].sum()), int(mask.sum())
        outcomes.append({"group": drug, "n": n, "falls": events,
                         "risk_percent": round(100 * events / n, 3)})  # fmt: skip
    write(RESULTS / "outcomes.csv", outcomes)

    effects = []
    for model, (ratio, low, high), adjusted in (
        ("crude", crude(cohort), "none"),
        ("mantel_haenszel", mantel_haenszel(cohort), "age group; sex"),
    ):
        effects.append({"model": model, "risk_ratio": round(ratio, 4), "ci_low": round(low, 4),
                        "ci_high": round(high, 4), "adjusted_for": adjusted,
                        "e_value": round(e_value(ratio), 4),
                        "e_value_ci_low": round(e_value(low), 4)})  # fmt: skip
    write(RESULTS / "effects.csv", effects)

    tests = []
    for name, flag in (("falls_by_drug", cohort["exposed"]), ("falls_by_sex", cohort["woman"])):
        statistic, p = chi_square(flag, cohort["fell"])
        tests.append({"test": name, "chi_square": round(statistic, 4), "df": 1,
                      "p": round(p, 4)})  # fmt: skip
    write(RESULTS / "tests.csv", tests)
    write(RESULTS / "substudy.csv", substudy(rng, cohort))

    figure(cohort, FIGURES / "figure1.png", swapped=False)
    figure(cohort, FIGURES / "figure1-draft.png", swapped=True)


if __name__ == "__main__":
    main()
