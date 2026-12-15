"""Cut the Kaggle S&P 500 price file down to the slice this project uses.

Source: "S&P 500 stock data" on Kaggle (camnugent/sandp500), file all_stocks_5yr.csv.
It has daily open, high, low, close and volume for about 500 US stocks from
2013-02-08 to 2018-02-07.

We keep 20 heavily traded stocks and the last 30 trading days. That is enough
to generate a few thousand realistic trades and keeps the repo small.

Run:  python scripts/prepare_prices.py data/raw/all_stocks_5yr.csv
"""

import sys

import pandas as pd

TICKERS = [
    "AAPL", "MSFT", "INTC", "CSCO", "ORCL", "NVDA", "AMD", "MU", "FB", "T",
    "VZ", "JPM", "BAC", "C", "WFC", "GE", "F", "PFE", "MRK", "CMCSA",
]
N_DAYS = 30
OUT = "data/prices.csv"


def main(path: str) -> None:
    raw = pd.read_csv(path)
    raw = raw.rename(columns={"Name": "symbol"})
    raw = raw[raw["symbol"].isin(TICKERS)]

    last_days = sorted(raw["date"].unique())[-N_DAYS:]
    prices = raw[raw["date"].isin(last_days)]
    prices = prices[["date", "symbol", "open", "high", "low", "close", "volume"]]
    prices = prices.sort_values(["date", "symbol"]).reset_index(drop=True)

    # Basic sanity checks on the source data
    assert prices.isna().sum().sum() == 0, "missing values in price data"
    assert (prices["low"] <= prices["high"]).all(), "low above high"
    assert prices.groupby("date")["symbol"].count().eq(len(TICKERS)).all(), \
        "some stock is missing on some day"

    prices.to_csv(OUT, index=False)
    print(f"Saved {len(prices)} rows ({prices['date'].min()} to {prices['date'].max()}) to {OUT}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "data/raw/all_stocks_5yr.csv")
