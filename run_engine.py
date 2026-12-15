"""Run the engine on the generated data and save every output to output/.

Run:  python run_engine.py
"""

import os
import sys

import pandas as pd

sys.path.insert(0, "src")
from ptengine.engine import run_engine  # noqa: E402

G = "data/generated/"


def main() -> None:
    out = run_engine(
        prices=pd.read_csv("data/prices.csv"),
        reports=pd.read_csv(G + "reports.csv"),
        opening_securities=pd.read_csv(G + "opening_securities.csv"),
        opening_cash=pd.read_csv(G + "opening_cash.csv"),
    )
    os.makedirs("output", exist_ok=True)
    for name, df in out.items():
        df.to_csv(f"output/{name}.csv", index=False)

    print(f"Reports accepted: {len(out['accepted'])}, rejected: {len(out['rejected'])}")
    print("\nMatching results:")
    print(out["match_results"]["status"].value_counts().to_string())
    legs = out["settlement_legs"]
    print(f"\nSettlement legs: {len(legs)}, failed: {(legs['status'] == 'FAILED').sum()}")
    found = out["recon_breaks"][["settle_date", "participant", "symbol", "break_type"]]
    want = out["recon_injected"].rename(columns={"injected": "break_type"})
    caught = want.merge(found, how="left", indicator=True)["_merge"].eq("both").sum()
    print(f"Reconciliation breaks found: {len(found)} (injected {len(want)}, caught {caught})")
    print("\nConsistency checks:")
    print(out["checks"].to_string(index=False))
    print("\nSaved all outputs to output/")


if __name__ == "__main__":
    main()
