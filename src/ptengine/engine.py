"""Run the full post-trade lifecycle.

  capture -> matching -> netting -> settlement -> reconciliation and checks

Each settlement date is processed in order, so failed legs from one day are
carried into the next and holdings roll forward from day to day.
"""

import numpy as np
import pandas as pd

from .capture import validate_reports
from .generate import PARTICIPANTS
from .matching import match_two_stage, matched_trades
from .netting import multilateral, net_positions, summarize
from .reconciliation import reconcile_positions, run_checks, simulate_depository_statement
from .settlement import ccp_exposure, roll_forward, settle_day

RECON_SEED = 11


def run_engine(prices: pd.DataFrame, reports: pd.DataFrame,
               opening_securities: pd.DataFrame, opening_cash: pd.DataFrame) -> dict:
    participants = PARTICIPANTS["participant"].tolist()

    # 1. Trade capture
    accepted, rejected = validate_reports(reports, prices, participants)

    # 2. Matching
    match_results = match_two_stage(accepted)
    trades = matched_trades(match_results, accepted)

    # 3-5. Netting, settlement and reconciliation, one settlement date at a time
    rng = np.random.default_rng(RECON_SEED)
    securities, cash = opening_securities.copy(), opening_cash.copy()
    failed = pd.DataFrame(columns=["participant", "symbol", "net_qty", "net_cash"])
    all_obligations, all_legs, recon, injected, daily = [], [], [], [], []

    for settle_date, day_trades in trades.groupby("settle_date"):
        trade_date = day_trades["trade_date"].iloc[0]
        closes = prices[prices["date"] == trade_date].set_index("symbol")["close"]

        obligations = net_positions(day_trades).assign(settle_date=settle_date)
        all_obligations.append(obligations)
        legs = roll_forward(failed, obligations)
        legs = legs[(legs["net_qty"] != 0) | (legs["net_cash"].abs() > 1e-6)]

        day_legs, securities, cash = settle_day(settle_date, legs, securities, cash)
        all_legs.append(day_legs)
        failed = day_legs[day_legs["status"].eq("FAILED")]

        statement, wrong = simulate_depository_statement(securities, rng)
        recon.append(reconcile_positions(securities, statement).assign(settle_date=settle_date))
        injected.append(wrong.assign(settle_date=settle_date))

        net = summarize(multilateral(day_trades), closes)
        daily.append({
            "settle_date": settle_date,
            "trades": len(day_trades),
            "gross_value": float((day_trades["quantity"] * day_trades["price"]).sum()),
            "instructions": net["instructions"],
            "legs": len(day_legs),
            "failed_legs": len(failed),
            "ccp_exposure": ccp_exposure(failed, closes),
        })

    all_obligations = pd.concat(all_obligations, ignore_index=True)
    all_legs = pd.concat(all_legs, ignore_index=True)
    checks = run_checks(accepted, match_results, all_obligations, all_legs,
                        opening_securities, securities, opening_cash, cash)

    return {
        "accepted": accepted,
        "rejected": rejected,
        "match_results": match_results,
        "matched_trades": trades,
        "obligations": all_obligations,
        "settlement_legs": all_legs,
        "closing_securities": securities,
        "closing_cash": cash,
        "recon_breaks": pd.concat(recon, ignore_index=True),
        "recon_injected": pd.concat(injected, ignore_index=True),
        "daily_summary": pd.DataFrame(daily),
        "checks": checks,
    }
