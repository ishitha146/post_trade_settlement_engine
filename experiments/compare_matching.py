"""Compare the three matching approaches against the injected labels.

For each true trade we know whether a break was injected. A trade counts as
"flagged" by an approach if any of its reports is left outside a MATCHED pair.

  precision  of the trades flagged, how many really had a break
  recall     of the trades with a break, how many were flagged
  F1         balance of the two

For version 3 we also check whether the break type it reports is the right one.

We run two scenarios, each over 5 random seeds:
  normal  the default break rates (about 6% of trades)
  stress  four times the break rates (about 25% of trades)
  busy    stress break rates and ten times the volume (1,200 trades a day).
          The same two brokers now often trade the same stock several times a
          day, so a broken report has look-alikes it could be paired with.

Run:  python experiments/compare_matching.py
"""

import sys
import time

import pandas as pd

sys.path.insert(0, "src")
from ptengine.capture import validate_reports  # noqa: E402
from ptengine.generate import PARTICIPANTS, generate_all  # noqa: E402
from ptengine.matching import match_exact, match_tolerance, match_two_stage  # noqa: E402

G = "data/generated/"
EXPECTED_STATUS = {
    "qty": "QTY_BREAK",
    "price": "PRICE_BREAK",
    "settle_date": "SETTLE_DATE_BREAK",
    "missing": "MISSING_COUNTERPART",
    "invalid": "MISSING_COUNTERPART",  # its partner was rejected at capture
    "duplicate": "DUPLICATE",
}


def report_status(results: pd.DataFrame) -> pd.DataFrame:
    """One row per report id with the status the approach gave it."""
    b = results[["buy_report_id", "status"]].dropna().rename(columns={"buy_report_id": "report_id"})
    s = results[["sell_report_id", "status"]].dropna().rename(columns={"sell_report_id": "report_id"})
    return pd.concat([b, s], ignore_index=True)


def score(results, truth, labels) -> dict:
    st = report_status(results).merge(truth, on="report_id")
    flagged = st.groupby("trade_id")["status"].apply(lambda x: (x != "MATCHED").any())
    flagged = flagged.reindex(labels["trade_id"], fill_value=True)  # all reports rejected
    actual = labels.set_index("trade_id")["break_type"].ne("none")

    tp = int((flagged & actual).sum())
    fp = int((flagged & ~actual).sum())
    fn = int((~flagged & actual).sum())
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {"flagged": int(flagged.sum()), "true_breaks": int(actual.sum()),
            "false_alarms": fp, "missed": fn,
            "precision": round(precision, 3), "recall": round(recall, 3), "f1": round(f1, 3)}


def type_accuracy(results, truth, labels) -> tuple[float, pd.DataFrame]:
    """For trades with a break, did version 3 name the right break type?"""
    st = report_status(results).merge(truth, on="report_id")
    non_matched = st[st["status"] != "MATCHED"].groupby("trade_id")["status"].first()
    broken = labels[labels["break_type"] != "none"].set_index("trade_id")
    got = non_matched.reindex(broken.index).fillna("NOT_FLAGGED")
    want = broken["break_type"].map(EXPECTED_STATUS)
    table = pd.crosstab(broken["break_type"], got)
    return round(float((got == want).mean()), 3), table


APPROACHES = [("1. exact", match_exact), ("2. tolerance", match_tolerance),
              ("3. two-stage", match_two_stage)]
SEEDS = [1, 2, 3, 4, 5]


def run_scenario(prices, break_scale, per_day) -> tuple[pd.DataFrame, list]:
    rows, accs = [], []
    for seed in SEEDS:
        data = generate_all(prices, seed=seed, break_scale=break_scale, trades_per_day=per_day)
        accepted, _ = validate_reports(data["reports"], prices,
                                       PARTICIPANTS["participant"].tolist())
        for name, fn in APPROACHES:
            start = time.perf_counter()
            res = fn(accepted)
            secs = time.perf_counter() - start
            rows.append({"approach": name, **score(res, data["truth"], data["labels"]),
                         "seconds": secs})
            if name.startswith("3"):
                accs.append(type_accuracy(res, data["truth"], data["labels"])[0])
    table = pd.DataFrame(rows).groupby("approach").mean().round(3).reset_index()
    return table, accs


def main() -> None:
    prices = pd.read_csv("data/prices.csv")
    out = ["# Matching approaches compared\n",
           "Each scenario is averaged over 5 seeds. A trade is flagged "
           "if any of its reports is not in a matched pair.\n"]
    for scenario, scale, per_day in [("normal", 1.0, 120), ("stress", 4.0, 120),
                                     ("busy", 4.0, 1200)]:
        table, accs = run_scenario(prices, scale, per_day)
        acc = sum(accs) / len(accs)
        print(f"\n== {scenario} (break rates x{scale:g}, {per_day} trades/day) ==")
        print(table.to_string(index=False))
        print(f"Version 3 break type accuracy: {acc:.1%}")
        out += [f"\n## {scenario.capitalize()} scenario (break rates x{scale:g}, {per_day} trades a day)\n",
                table.to_markdown(index=False),
                f"\n\nVersion 3 names the correct break type for {acc:.1%} of broken trades.\n"]

    # Confusion table for the committed data set (seed 7)
    reports = pd.read_csv(G + "reports.csv")
    truth = pd.read_csv(G + "truth.csv")
    labels = pd.read_csv(G + "labels.csv")
    accepted, _ = validate_reports(reports, prices, PARTICIPANTS["participant"].tolist())
    _, conf = type_accuracy(match_two_stage(accepted), truth, labels)
    out += ["\n## Version 3 on the committed data set\n",
            "Injected break (rows) vs status given by version 3 (columns):\n",
            conf.to_markdown(), ""]
    print("\n" + conf.to_string())

    with open("reports/matching_comparison.md", "w") as f:
        f.write("\n".join(out))
    print("\nSaved reports/matching_comparison.md")


if __name__ == "__main__":
    main()
