"""Trade matching: pair each buyer report with the seller report for the same trade.

The two reports share no id, so we match on economic details. Two versions
are here so they can be compared (see experiments/compare_matching.py):

  match_exact      every field must be identical
  match_tolerance  same keys and quantity, price within one cent

Both return the same shape: one row per matched pair or leftover report,
with columns buy_report_id, sell_report_id, status, detail.
"""

import pandas as pd

PRICE_TOLERANCE = 0.01  # one cent

# Fields that identify a trade. Quantity and price are compared separately.
KEYS = ["buyer", "seller", "symbol", "trade_date"]


def to_sides(reports: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Rewrite reports as buyer/seller rows and split into buys and sells.

    A BUY report from P01 against P04 and a SELL report from P04 against P01
    both become buyer=P01, seller=P04, so they can be joined directly.
    """
    df = reports.copy()
    is_buy = df["side"].eq("BUY")
    df["buyer"] = df["reporter"].where(is_buy, df["counterparty"])
    df["seller"] = df["counterparty"].where(is_buy, df["reporter"])
    cols = ["report_id", "buyer", "seller", "symbol", "quantity", "price",
            "trade_date", "settle_date"]
    return df.loc[is_buy, cols].copy(), df.loc[~is_buy, cols].copy()


def one_to_one(candidates: pd.DataFrame, score_col: str | None = None) -> pd.DataFrame:
    """Keep each buy and each sell report in at most one pair.

    candidates has one row per possible (buy, sell) pair. If several sells fit
    the same buy, we keep the best-scoring pair first (lower score is better)
    and skip any pair whose buy or sell is already taken. This greedy rule is
    simple and works well because real candidates are rare.
    """
    if score_col:
        candidates = candidates.sort_values([score_col, "buy_report_id", "sell_report_id"])
    used_buys, used_sells, keep = set(), set(), []
    for idx, b, s in zip(candidates.index, candidates["buy_report_id"], candidates["sell_report_id"]):
        if b not in used_buys and s not in used_sells:
            used_buys.add(b)
            used_sells.add(s)
            keep.append(idx)
    return candidates.loc[keep]


def _join(buys: pd.DataFrame, sells: pd.DataFrame, on: list) -> pd.DataFrame:
    """All candidate pairs that agree on the given columns."""
    return buys.merge(sells, on=on, suffixes=("_buy", "_sell")).rename(
        columns={"report_id_buy": "buy_report_id", "report_id_sell": "sell_report_id"})


def _leftovers(buys, sells, pairs) -> pd.DataFrame:
    left_b = buys[~buys["report_id"].isin(pairs["buy_report_id"])]
    left_s = sells[~sells["report_id"].isin(pairs["sell_report_id"])]
    return pd.concat([
        pd.DataFrame({"buy_report_id": left_b["report_id"], "sell_report_id": None}),
        pd.DataFrame({"buy_report_id": None, "sell_report_id": left_s["report_id"]}),
    ], ignore_index=True)


# ---------------------------------------------------------------------------
# Version 1: exact match
# ---------------------------------------------------------------------------
def match_exact(reports: pd.DataFrame) -> pd.DataFrame:
    """Both reports must agree on every field, including price to the last decimal."""
    buys, sells = to_sides(reports)
    on = KEYS + ["quantity", "price", "settle_date"]
    pairs = one_to_one(_join(buys, sells, on))
    out = pairs[["buy_report_id", "sell_report_id"]].assign(status="MATCHED", detail="")
    rest = _leftovers(buys, sells, pairs).assign(status="UNMATCHED", detail="")
    return pd.concat([out, rest], ignore_index=True)


# ---------------------------------------------------------------------------
# Version 2: tolerance match
# ---------------------------------------------------------------------------
def _tolerance_pairs(buys: pd.DataFrame, sells: pd.DataFrame) -> pd.DataFrame:
    cand = _join(buys, sells, KEYS + ["quantity", "settle_date"])
    cand["price_diff"] = (cand["price_buy"] - cand["price_sell"]).abs()
    cand = cand[cand["price_diff"] <= PRICE_TOLERANCE + 1e-9]
    return one_to_one(cand, score_col="price_diff")


def match_tolerance(reports: pd.DataFrame) -> pd.DataFrame:
    """Same keys, quantity and settlement date; price may differ by up to one cent.

    The tolerance absorbs harmless rounding (170.5713 vs 170.57).
    """
    buys, sells = to_sides(reports)
    pairs = _tolerance_pairs(buys, sells)
    out = pairs[["buy_report_id", "sell_report_id"]].assign(status="MATCHED", detail="")
    rest = _leftovers(buys, sells, pairs).assign(status="UNMATCHED", detail="")
    return pd.concat([out, rest], ignore_index=True)
