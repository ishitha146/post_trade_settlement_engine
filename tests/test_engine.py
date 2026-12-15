"""Unit tests. Each test builds a tiny example you can check by hand.

Run:  pytest
"""

import sys

import numpy as np
import pandas as pd

sys.path.insert(0, "src")
from ptengine.capture import validate_reports  # noqa: E402
from ptengine.engine import run_engine  # noqa: E402
from ptengine.matching import match_exact, match_tolerance, match_two_stage  # noqa: E402
from ptengine.netting import bilateral, gross, multilateral  # noqa: E402
from ptengine.reconciliation import reconcile_positions, simulate_depository_statement  # noqa: E402
from ptengine.settlement import roll_forward, settle_day  # noqa: E402

PRICES = pd.DataFrame({"date": ["2018-01-02"], "symbol": ["AAPL"], "open": [170.0],
                       "high": [172.0], "low": [169.0], "close": [171.0], "volume": [1]})
PARTIES = ["P01", "P02"]


def report(rid, reporter, cpty, side, qty=100, price=170.5, settle="2018-01-03", symbol="AAPL"):
    return {"report_id": rid, "reporter": reporter, "counterparty": cpty, "side": side,
            "symbol": symbol, "quantity": qty, "price": price,
            "trade_date": "2018-01-02", "settle_date": settle}


def pair(**sell_changes):
    """A buy report from P01 and the matching sell report from P02."""
    buy = report("B1", "P01", "P02", "BUY")
    sell = report("S1", "P02", "P01", "SELL")
    sell.update(sell_changes)
    return pd.DataFrame([buy, sell])


def statuses(results):
    return sorted(results["status"])


# ---------------- capture ----------------
def test_capture_accepts_good_reports():
    accepted, rejected = validate_reports(pair(), PRICES, PARTIES)
    assert len(accepted) == 2 and rejected.empty


def test_capture_rejects_each_kind_of_bad_data():
    bad = pd.DataFrame([
        report("R1", "P01", None, "BUY"),
        report("R2", "P01", "P09", "BUY"),
        report("R3", "P01", "P01", "BUY"),
        report("R4", "P01", "P02", "BUY", symbol="XYZQ"),
        report("R5", "P01", "P02", "HOLD"),
        report("R6", "P01", "P02", "BUY", qty=150),
        report("R7", "P01", "P02", "BUY", price=1705.0),
        report("R8", "P01", "P02", "BUY", settle="2018-01-01"),
    ])
    _, rejected = validate_reports(bad, PRICES, PARTIES)
    assert list(rejected["reason"]) == [
        "missing_field", "unknown_participant", "self_trade", "unknown_symbol",
        "bad_side", "bad_quantity", "price_out_of_range", "bad_settle_date"]


# ---------------- matching ----------------
def test_rounding_difference_breaks_exact_but_not_tolerance():
    reports = pair(price=170.5)
    reports.loc[0, "price"] = 170.5013
    assert "UNMATCHED" in statuses(match_exact(reports))
    assert statuses(match_tolerance(reports)) == ["MATCHED"]


def test_two_stage_names_the_broken_field():
    assert statuses(match_two_stage(pair(quantity=200))) == ["QTY_BREAK"]
    assert statuses(match_two_stage(pair(price=172.0))) == ["PRICE_BREAK"]
    assert statuses(match_two_stage(pair(settle_date="2018-01-04"))) == ["SETTLE_DATE_BREAK"]


def test_two_stage_finds_missing_and_duplicate_reports():
    only_buy = pair().iloc[[0]]
    assert statuses(match_two_stage(only_buy)) == ["MISSING_COUNTERPART"]
    with_copy = pd.concat([pair(), pair().iloc[[1]].assign(report_id="S2")])
    assert statuses(match_two_stage(with_copy)) == ["DUPLICATE", "MATCHED"]


# ---------------- netting ----------------
TRIANGLE = pd.DataFrame({"buyer": ["A", "B", "C"], "seller": ["B", "C", "A"],
                         "symbol": ["X", "X", "X"], "quantity": [100, 100, 100],
                         "price": [10.0, 10.0, 10.0]})


def test_gross_has_two_instructions_per_trade():
    assert len(gross(TRIANGLE)) == 6


def test_bilateral_nets_opposite_trades_between_a_pair():
    two_way = pd.DataFrame({"buyer": ["A", "B"], "seller": ["B", "A"], "symbol": ["X", "X"],
                            "quantity": [300, 100], "price": [10.0, 10.0]})
    net = bilateral(two_way)
    shares = net[net["asset"] == "X"].iloc[0]
    assert (shares["payer"], shares["receiver"], shares["amount"]) == ("B", "A", 200)


def test_multilateral_cancels_a_circle_of_trades():
    # A buys from B, B buys from C, C buys from A: everyone is flat.
    assert multilateral(TRIANGLE).empty


# ---------------- settlement ----------------
def test_settlement_fails_a_leg_without_enough_shares_and_moves_nothing():
    legs = pd.DataFrame({"participant": ["A", "B"], "symbol": ["X", "X"],
                         "net_qty": [-300, 300], "net_cash": [3000.0, -3000.0]})
    sec = pd.DataFrame({"participant": ["A", "B"], "symbol": ["X", "X"], "quantity": [100, 0]})
    cash = pd.DataFrame({"participant": ["A", "B"], "cash": [0.0, 5000.0]})
    out, sec_after, cash_after = settle_day("2018-01-03", legs, sec, cash)
    status = dict(zip(out["participant"], out["status"]))
    assert status == {"A": "FAILED", "B": "SETTLED"}  # CCP still delivers to B
    assert sec_after.set_index("participant").loc["A", "quantity"] == 100
    assert cash_after.set_index("participant").loc["A", "cash"] == 0.0


def test_failed_leg_rolls_into_next_day():
    failed = pd.DataFrame({"participant": ["A"], "symbol": ["X"], "net_qty": [-300], "net_cash": [3000.0]})
    nxt = pd.DataFrame({"participant": ["A"], "symbol": ["X"], "net_qty": [100], "net_cash": [-1000.0]})
    rolled = roll_forward(failed, nxt).iloc[0]
    assert (rolled["net_qty"], rolled["net_cash"]) == (-200, 2000.0)


# ---------------- reconciliation ----------------
def test_reconciliation_finds_every_injected_break():
    books = pd.DataFrame({"participant": ["A"] * 10, "symbol": list("ABCDEFGHIJ"),
                          "quantity": [1000] * 10})
    stmt, injected = simulate_depository_statement(books, np.random.default_rng(0))
    breaks = reconcile_positions(books, stmt)
    assert sorted(breaks["break_type"]) == sorted(injected["injected"])


# ---------------- whole engine ----------------
def test_full_run_passes_all_consistency_checks():
    g = "data/generated/"
    out = run_engine(pd.read_csv("data/prices.csv"), pd.read_csv(g + "reports.csv"),
                     pd.read_csv(g + "opening_securities.csv"), pd.read_csv(g + "opening_cash.csv"))
    assert out["checks"]["passed"].all(), out["checks"]
