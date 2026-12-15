"""Settlement: actually move shares and cash on the settlement date.

Input is each participant's net obligation per stock with the CCP, from
multilateral netting. We call one (participant, stock) obligation a "leg".
A leg has a share part (deliver or receive) and a cash part (pay or receive).

Rules
-----
Delivery versus payment (DvP): a leg settles only if both parts can happen.
If a participant does not hold enough shares to deliver, or does not have
enough cash to pay, the whole leg fails and nothing moves for it.

CCP guarantee: the other side of every leg is the CCP, so one participant's
failure does not stop anyone else from settling. The CCP covers the gap and
carries the failed amount as its exposure until the failing participant
settles.

Fails roll forward: a failed leg is added to the participant's obligations
on the next settlement date, as happens in real markets.

Order: delivery legs go first, then receipt legs. Shares and cash received
from deliveries are then available for payments later the same day.
"""

import pandas as pd

LEG_COLUMNS = ["settle_date", "participant", "symbol", "net_qty", "net_cash"]


def settle_day(settle_date: str, legs: pd.DataFrame, securities: pd.DataFrame,
               cash: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Settle one day's legs.

    legs        participant, symbol, net_qty, net_cash
    securities  participant, symbol, quantity   (holdings before settlement)
    cash        participant, cash               (balances before settlement)

    Returns (legs with a status column, securities after, cash after).
    """
    holdings = {(p, s): q for p, s, q in securities[["participant", "symbol", "quantity"]].itertuples(index=False)}
    balance = dict(zip(cash["participant"], cash["cash"]))

    # Deliveries first, then receipts; inside each group a fixed order keeps runs repeatable.
    legs = legs.assign(is_receipt=legs["net_qty"] > 0).sort_values(["is_receipt", "participant", "symbol"])
    statuses, reasons = [], []
    for p, s, qty, amount in legs[["participant", "symbol", "net_qty", "net_cash"]].itertuples(index=False):
        held = holdings.get((p, s), 0)
        if qty < 0 and held < -qty:
            statuses.append("FAILED")
            reasons.append(f"holds {held} shares, must deliver {-qty}")
            continue
        if amount < 0 and balance.get(p, 0.0) < -amount:
            statuses.append("FAILED")
            reasons.append(f"has ${balance.get(p, 0.0):,.2f}, must pay ${-amount:,.2f}")
            continue
        holdings[(p, s)] = held + qty
        balance[p] = balance.get(p, 0.0) + amount
        statuses.append("SETTLED")
        reasons.append("")

    legs = legs.drop(columns="is_receipt").assign(settle_date=settle_date, status=statuses, reason=reasons)
    sec_after = pd.DataFrame([(p, s, q) for (p, s), q in holdings.items()],
                             columns=["participant", "symbol", "quantity"])
    cash_after = pd.DataFrame(list(balance.items()), columns=["participant", "cash"])
    return legs.sort_values(["participant", "symbol"]).reset_index(drop=True), sec_after, cash_after


def roll_forward(failed: pd.DataFrame, next_legs: pd.DataFrame) -> pd.DataFrame:
    """Add yesterday's failed legs to the next day's legs for the same participant and stock."""
    if failed.empty:
        return next_legs
    carried = failed[["participant", "symbol", "net_qty", "net_cash"]]
    both = pd.concat([next_legs[["participant", "symbol", "net_qty", "net_cash"]], carried])
    return both.groupby(["participant", "symbol"], as_index=False).sum()


def ccp_exposure(failed: pd.DataFrame, closes: pd.Series) -> float:
    """Value of shares the CCP is still owed because of failed deliveries."""
    owed = failed[failed["net_qty"] < 0]
    return float((-owed["net_qty"] * owed["symbol"].map(closes)).sum())
