"""Trade capture: validate incoming trade reports before anything else uses them.

A report is rejected if it fails any check. Rejected reports never reach
matching; in a real clearing house they go back to the broker to fix.

Checks
------
  missing_field        a required field is empty
  unknown_participant  reporter or counterparty is not a known member
  self_trade           reporter and counterparty are the same
  unknown_symbol       the stock is not in our reference data
  bad_side             side is not BUY or SELL
  bad_quantity         quantity is not a positive multiple of the lot size
  price_out_of_range   price is far outside that day's low-high range
  bad_settle_date      settlement date is not after the trade date

Price check: we allow 5% either side of the day's range. A real price
disagreement between two brokers (say 1%) passes capture and is caught later
by matching. A fat-finger price (10x) is stopped here.
"""

import pandas as pd

LOT_SIZE = 100
PRICE_BAND = 0.05
REQUIRED = ["report_id", "reporter", "counterparty", "side", "symbol",
            "quantity", "price", "trade_date", "settle_date"]


def validate_reports(reports: pd.DataFrame, prices: pd.DataFrame,
                     participants: list) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Split reports into (accepted, rejected). Rejected rows get a 'reason' column."""
    df = reports.copy()
    reasons = pd.Series("", index=df.index)

    def flag(mask: pd.Series, reason: str) -> None:
        # Keep only the first failed check per report, which keeps reasons readable.
        reasons[mask & reasons.eq("")] = reason

    flag(df[REQUIRED].isna().any(axis=1), "missing_field")
    flag(~df["reporter"].isin(participants) | ~df["counterparty"].isin(participants),
         "unknown_participant")
    flag(df["reporter"].eq(df["counterparty"]), "self_trade")
    flag(~df["symbol"].isin(prices["symbol"].unique()), "unknown_symbol")
    flag(~df["side"].isin(["BUY", "SELL"]), "bad_side")
    qty = pd.to_numeric(df["quantity"], errors="coerce")
    flag(qty.isna() | (qty <= 0) | (qty % LOT_SIZE != 0), "bad_quantity")

    day_range = prices[["date", "symbol", "low", "high"]].rename(columns={"date": "trade_date"})
    with_range = df[["trade_date", "symbol", "price"]].merge(day_range, how="left",
                                                             on=["trade_date", "symbol"])
    with_range.index = df.index
    outside = (with_range["price"] < with_range["low"] * (1 - PRICE_BAND)) | \
              (with_range["price"] > with_range["high"] * (1 + PRICE_BAND))
    flag(outside, "price_out_of_range")

    trade_date = pd.to_datetime(df["trade_date"], errors="coerce")
    settle_date = pd.to_datetime(df["settle_date"], errors="coerce")
    flag(trade_date.isna() | settle_date.isna() | (settle_date <= trade_date), "bad_settle_date")

    rejected = df[reasons.ne("")].assign(reason=reasons[reasons.ne("")])
    accepted = df[reasons.eq("")]
    return accepted.reset_index(drop=True), rejected.reset_index(drop=True)
