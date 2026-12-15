"""Generate trades, trade reports, labels and opening balances into data/generated/.

Run:  python scripts/generate_data.py
"""

import os
import sys

import pandas as pd

sys.path.insert(0, "src")
from ptengine.generate import generate_all  # noqa: E402

OUT_DIR = "data/generated"


def main() -> None:
    os.makedirs(OUT_DIR, exist_ok=True)
    data = generate_all(pd.read_csv("data/prices.csv"))
    for name, df in data.items():
        df.to_csv(f"{OUT_DIR}/{name}.csv", index=False)
        print(f"{name:<20} {len(df):>6} rows")
    print("\nInjected breaks per trade:")
    print(data["labels"]["break_type"].value_counts().to_string())


if __name__ == "__main__":
    main()
