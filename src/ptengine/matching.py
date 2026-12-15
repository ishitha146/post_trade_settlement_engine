"""Trade matching: pair each buyer report with the seller report for the same trade.

The two reports share no id, so we match on economic details. Three versions
are here so they can be compared (see experiments/compare_matching.py):

  match_exact      every field must be identical
  match_tolerance  same keys and quantity, price within one cent
  match_two_stage  tolerance match first, then pair leftovers on a looser key
                   and say exactly which field disagrees  <- used by the engine

All three return the same shape: one row per matched pair or leftover report,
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


# ---------------------------------------------------------------------------
# Version 3: two-stage match with break classification
# ---------------------------------------------------------------------------
def _differences(row: pd.Series) -> list[str]:
    diffs = []
    if row["quantity_buy"] != row["quantity_sell"]:
        diffs.append("QTY_BREAK")
    if abs(row["price_buy"] - row["price_sell"]) > PRICE_TOLERANCE + 1e-9:
        diffs.append("PRICE_BREAK")
    if row["settle_date_buy"] != row["settle_date_sell"]:
        diffs.append("SETTLE_DATE_BREAK")
    return diffs


def match_two_stage(reports: pd.DataFrame) -> pd.DataFrame:
    """Stage 1: tolerance match, as in version 2.

    Stage 2: for reports still unpaired, look for a counterpart that agrees on
    who traded, which stock and which day, and differs in at most one field.
    Such a pair is almost certainly the same trade with an error in one report,
    so we pair it and name the field that disagrees.

    Anything still alone is either a duplicate (an identical copy of a report
    already matched) or is missing its counterpart.
    """
    buys, sells = to_sides(reports)

    # Stage 1
    matched = _tolerance_pairs(buys, sells)
    out = [matched[["buy_report_id", "sell_report_id"]].assign(status="MATCHED", detail="")]

    # Stage 2
    left_b = buys[~buys["report_id"].isin(matched["buy_report_id"])]
    left_s = sells[~sells["report_id"].isin(matched["sell_report_id"])]
    cand = _join(left_b, left_s, KEYS)
    if len(cand):
        cand["diffs"] = cand.apply(_differences, axis=1)
        cand["n_diffs"] = cand["diffs"].str.len()
        cand = cand[cand["n_diffs"] == 1]
        # Among one-field breaks prefer the closest quantity, then price.
        cand["score"] = (cand["quantity_buy"] - cand["quantity_sell"]).abs() + \
                        (cand["price_buy"] - cand["price_sell"]).abs()
        broken = one_to_one(cand, score_col="score")
        out.append(pd.DataFrame({
            "buy_report_id": broken["buy_report_id"],
            "sell_report_id": broken["sell_report_id"],
            "status": broken["diffs"].str[0],
            "detail": broken.apply(_break_detail, axis=1),
        }))
        left_b = left_b[~left_b["report_id"].isin(broken["buy_report_id"])]
        left_s = left_s[~left_s["report_id"].isin(broken["sell_report_id"])]

    # Leftovers: duplicate or missing counterpart
    for side, left, all_side, id_col in [("BUY", left_b, buys, "buy_report_id"),
                                         ("SELL", left_s, sells, "sell_report_id")]:
        matched_ids = set(matched[id_col])
        twins = all_side[all_side["report_id"].isin(matched_ids)]
        fields = KEYS + ["quantity", "price", "settle_date"]
        is_dup = left[fields].merge(twins[fields].drop_duplicates(), how="left",
                                    on=fields, indicator=True)["_merge"].eq("both").to_numpy()
        status = pd.Series("MISSING_COUNTERPART", index=left.index).mask(is_dup, "DUPLICATE")
        frame = pd.DataFrame({"buy_report_id": None, "sell_report_id": None,
                              "status": status, "detail": f"{side} report has no counterpart"})
        frame[id_col] = left["report_id"]
        frame.loc[status.eq("DUPLICATE").to_numpy(), "detail"] = "identical to a report already matched"
        out.append(frame)

    return pd.concat(out, ignore_index=True)


def _break_detail(row: pd.Series) -> str:
    kind = row["diffs"][0]
    if kind == "QTY_BREAK":
        return f"buyer says {row['quantity_buy']}, seller says {row['quantity_sell']}"
    if kind == "PRICE_BREAK":
        return f"buyer says {row['price_buy']}, seller says {row['price_sell']}"
    return f"buyer says {row['settle_date_buy']}, seller says {row['settle_date_sell']}"


def matched_trades(results: pd.DataFrame, reports: pd.DataFrame) -> pd.DataFrame:
    """Turn MATCHED pairs into a clean trade list for netting and settlement.

    The buyer's price is used. Within tolerance the two prices differ by at
    most a cent, and in practice the clearing house would use one agreed value.
    """
    buys, _ = to_sides(reports)
    ok = results[results["status"].eq("MATCHED")]
    trades = ok.merge(buys, left_on="buy_report_id", right_on="report_id")
    trades = trades[["buy_report_id", "sell_report_id", "buyer", "seller", "symbol",
                     "quantity", "price", "trade_date", "settle_date"]]
    trades.insert(0, "match_id", [f"M{i:05d}" for i in range(1, len(trades) + 1)])
    return trades
