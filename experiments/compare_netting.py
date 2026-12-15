"""Compare gross, bilateral and multilateral netting on the matched trades.

For every settlement date we net that day's trades with each method and add
up how many transfers are needed and how much value moves.

Run:  python experiments/compare_netting.py
"""

import sys

import pandas as pd

sys.path.insert(0, "src")
from ptengine.capture import validate_reports  # noqa: E402
from ptengine.generate import PARTICIPANTS  # noqa: E402
from ptengine.matching import match_two_stage, matched_trades  # noqa: E402
from ptengine.netting import bilateral, gross, multilateral, summarize  # noqa: E402


def main() -> None:
    prices = pd.read_csv("data/prices.csv")
    reports = pd.read_csv("data/generated/reports.csv")
    accepted, _ = validate_reports(reports, prices, PARTICIPANTS["participant"].tolist())
    trades = matched_trades(match_two_stage(accepted), accepted)

    totals = {m: {} for m in ["gross", "bilateral", "multilateral"]}
    for trade_date, day in trades.groupby("trade_date"):
        closes = prices[prices["date"] == trade_date].set_index("symbol")["close"]
        for name, fn in [("gross", gross), ("bilateral", bilateral),
                         ("multilateral", multilateral)]:
            s = summarize(fn(day), closes)
            for k, v in s.items():
                totals[name][k] = totals[name].get(k, 0) + v

    table = pd.DataFrame(totals).T
    base = table.loc["gross"]
    table["instructions_saved"] = (1 - table["instructions"] / base["instructions"]).map("{:.1%}".format)
    table["value_saved"] = (1 - (table["shares_value_delivered"] + table["cash_paid"]) /
                            (base["shares_value_delivered"] + base["cash_paid"])).map("{:.1%}".format)
    for col in ["shares_value_delivered", "cash_paid"]:
        table[col] = (table[col] / 1e6).round(1)
    table = table.rename(columns={"shares_value_delivered": "shares_delivered_$m",
                                  "cash_paid": "cash_paid_$m"})
    table.index.name = "method"

    print(f"{len(trades)} matched trades over {trades['trade_date'].nunique()} days")
    print(table.to_string())

    with open("reports/netting_comparison.md", "w") as f:
        f.write("# Netting methods compared\n\n")
        f.write(f"{len(trades)} matched trades between 6 participants over "
                f"{trades['trade_date'].nunique()} trading days. Each day is netted separately. "
                "Share deliveries are valued at that day's closing price. Value counts what "
                "participants must deliver or pay (CCP payouts are not counted twice).\n\n")
        f.write(table.reset_index().to_markdown(index=False))
        f.write("\n")
    print("\nSaved reports/netting_comparison.md")


if __name__ == "__main__":
    main()
