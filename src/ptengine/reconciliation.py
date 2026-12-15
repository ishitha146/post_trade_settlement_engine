"""Reconciliation and data checks after settlement.

Two kinds of control:

1. Position reconciliation
   Our books say what every participant should hold after settlement. The
   depository (the institution that actually holds the shares, like NSDL/CDSL
   in India or DTC in the US) sends its own statement. We compare the two line
   by line. Any difference is a "break" that operations must investigate.

   The depository statement is simulated: it equals the true holdings, with a
   few labelled differences injected each day so we can test that every one
   is caught.

2. Consistency checks
   Rules that must always hold if the data is consistent across all parties,
   for example "everything delivered was received". A failed check means a bug
   or corrupted data, not a business problem.
"""

import numpy as np
import pandas as pd

LOT_SIZE = 100


def simulate_depository_statement(books: pd.DataFrame, rng: np.random.Generator,
                                  n_qty_errors: int = 2, n_missing: int = 1):
    """Copy of our holdings with a few injected differences.

    Returns (statement, injected) where injected lists what was changed.
    """
    stmt = books.copy().reset_index(drop=True)
    picks = rng.choice(len(stmt), size=n_qty_errors + n_missing, replace=False)
    injected = []
    for i in picks[:n_qty_errors]:
        delta = int(rng.choice([-1, 1])) * LOT_SIZE * int(rng.integers(1, 5))
        stmt.loc[i, "quantity"] += delta
        injected.append({"participant": stmt.loc[i, "participant"], "symbol": stmt.loc[i, "symbol"],
                         "injected": "QTY_DIFFERENCE"})
    for i in picks[n_qty_errors:]:
        injected.append({"participant": stmt.loc[i, "participant"], "symbol": stmt.loc[i, "symbol"],
                         "injected": "MISSING_AT_DEPOSITORY"})
    stmt = stmt.drop(index=picks[n_qty_errors:]).reset_index(drop=True)
    return stmt, pd.DataFrame(injected)


def reconcile_positions(books: pd.DataFrame, statement: pd.DataFrame) -> pd.DataFrame:
    """Compare our holdings with the depository's, one row per break."""
    both = books.merge(statement, on=["participant", "symbol"], how="outer",
                       suffixes=("_books", "_depository"), indicator=True)
    both["difference"] = both["quantity_depository"].fillna(0) - both["quantity_books"].fillna(0)
    both["break_type"] = np.select(
        [both["_merge"].eq("left_only"), both["_merge"].eq("right_only"), both["difference"].ne(0)],
        ["MISSING_AT_DEPOSITORY", "MISSING_IN_BOOKS", "QTY_DIFFERENCE"],
        default="",
    )
    breaks = both[both["break_type"].ne("")]
    return breaks[["participant", "symbol", "quantity_books", "quantity_depository",
                   "difference", "break_type"]].reset_index(drop=True)


def run_checks(accepted: pd.DataFrame, match_results: pd.DataFrame, obligations: pd.DataFrame,
               legs: pd.DataFrame, sec_before: pd.DataFrame, sec_after: pd.DataFrame,
               cash_before: pd.DataFrame, cash_after: pd.DataFrame) -> pd.DataFrame:
    """Automated consistency checks across the whole run. One row per check."""
    checks = []

    def add(name: str, passed: bool, detail: str) -> None:
        checks.append({"check": name, "passed": bool(passed), "detail": detail})

    # 1. Every accepted report ends up in exactly one matching result.
    seen = pd.concat([match_results["buy_report_id"], match_results["sell_report_id"]]).dropna()
    add("every report matched or flagged exactly once",
        seen.is_unique and set(seen) == set(accepted["report_id"]),
        f"{len(seen)} report ids in results, {len(accepted)} accepted reports")

    # 2. Netting conserves shares and cash: every share someone delivers,
    #    someone else receives. Across all participants each stock's net
    #    quantity and the total net cash must be zero each day.
    #    (Checked on the day's new obligations, before failed legs are carried in.)
    net_qty_by_symbol = obligations.groupby(["settle_date", "symbol"])["net_qty"].sum()
    add("net obligations sum to zero per stock and day", (net_qty_by_symbol == 0).all(),
        f"largest imbalance {int(net_qty_by_symbol.abs().max())} shares")
    net_cash_by_day = obligations.groupby("settle_date")["net_cash"].sum()
    add("net cash sums to zero per day", (net_cash_by_day.abs() < 0.01).all(),
        f"largest imbalance ${net_cash_by_day.abs().max():.4f}")

    # 3. Holdings after = holdings before + settled movements.
    settled = legs[legs["status"].eq("SETTLED")]
    moved = settled.groupby(["participant", "symbol"])["net_qty"].sum()
    expect = sec_before.set_index(["participant", "symbol"])["quantity"].add(moved, fill_value=0)
    actual = sec_after.set_index(["participant", "symbol"])["quantity"]
    diff = expect.sub(actual, fill_value=0).abs().sum()
    add("holdings after = holdings before + settled shares", diff == 0, f"total difference {diff}")

    cash_moved = settled.groupby("participant")["net_cash"].sum()
    expect_cash = cash_before.set_index("participant")["cash"].add(cash_moved, fill_value=0)
    actual_cash = cash_after.set_index("participant")["cash"]
    cdiff = expect_cash.sub(actual_cash, fill_value=0).abs().sum()
    add("cash after = cash before + settled cash", cdiff < 0.01, f"total difference ${cdiff:.4f}")

    # 4. Nobody ends with negative shares or cash (DvP should prevent it).
    add("no negative holdings", (sec_after["quantity"] >= 0).all(),
        f"lowest holding {int(sec_after['quantity'].min())}")
    add("no negative cash", (cash_after["cash"] >= 0).all(),
        f"lowest cash ${cash_after['cash'].min():,.2f}")

    return pd.DataFrame(checks)
