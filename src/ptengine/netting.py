"""Netting: turn many trades into fewer settlement instructions.

Every trade creates two obligations: the seller must deliver shares and the
buyer must pay cash. Netting adds up obligations so that fewer, smaller
transfers have to happen. Three methods, compared in experiments/compare_netting.py:

  gross         no netting: every trade settles on its own
  bilateral     net per pair of participants (A and B settle the difference)
  multilateral  a central counterparty (CCP) steps in between every buyer and
                seller, so each participant settles one net amount per stock
                and one net cash amount, with the CCP  <- used by the engine

Each function returns settlement instructions with the columns
  payer, receiver, asset, amount
where asset is a stock symbol (amount in shares) or "CASH" (amount in dollars).
"""

import pandas as pd

CCP = "CCP"
INSTRUCTION_COLUMNS = ["payer", "receiver", "asset", "amount"]


def gross(trades: pd.DataFrame) -> pd.DataFrame:
    """One share delivery and one cash payment per trade."""
    shares = pd.DataFrame({"payer": trades["seller"], "receiver": trades["buyer"],
                           "asset": trades["symbol"], "amount": trades["quantity"]})
    cash = pd.DataFrame({"payer": trades["buyer"], "receiver": trades["seller"],
                         "asset": "CASH", "amount": trades["quantity"] * trades["price"]})
    return pd.concat([shares, cash], ignore_index=True)[INSTRUCTION_COLUMNS]


def bilateral(trades: pd.DataFrame) -> pd.DataFrame:
    """Net obligations between each pair of participants.

    For a pair (A, B) we add up shares that went from A to B and subtract
    shares that went from B to A. Only the difference moves. Cash is netted
    across all stocks for the pair.
    """
    g = gross(trades)
    # Write every instruction from the point of view of the alphabetically
    # first party, so A->B and B->A land in the same row with opposite signs.
    first = g[["payer", "receiver"]].min(axis=1)
    second = g[["payer", "receiver"]].max(axis=1)
    sign = g["payer"].eq(first).map({True: 1, False: -1})
    g = g.assign(a=first, b=second, signed=g["amount"] * sign)
    net = g.groupby(["a", "b", "asset"], as_index=False)["signed"].sum()
    net = net[net["signed"].abs() > 1e-6]
    return pd.DataFrame({
        "payer": net["a"].where(net["signed"] > 0, net["b"]),
        "receiver": net["b"].where(net["signed"] > 0, net["a"]),
        "asset": net["asset"],
        "amount": net["signed"].abs(),
    }).reset_index(drop=True)


def net_positions(trades: pd.DataFrame) -> pd.DataFrame:
    """Each participant's net shares and net cash per stock against the CCP.

    net_qty  > 0 means the participant receives shares, < 0 means it delivers.
    net_cash > 0 means it receives cash, < 0 means it pays.
    """
    value = trades["quantity"] * trades["price"]
    buys = pd.DataFrame({"participant": trades["buyer"], "symbol": trades["symbol"],
                         "net_qty": trades["quantity"], "net_cash": -value})
    sells = pd.DataFrame({"participant": trades["seller"], "symbol": trades["symbol"],
                          "net_qty": -trades["quantity"], "net_cash": value})
    pos = pd.concat([buys, sells]).groupby(["participant", "symbol"], as_index=False).sum()
    return pos


def multilateral(trades: pd.DataFrame) -> pd.DataFrame:
    """Settle everything against a central counterparty (CCP).

    Each participant ends up with at most one delivery or receipt per stock and
    one cash payment or receipt in total, all with the CCP.
    """
    pos = net_positions(trades)
    shares = pos[pos["net_qty"] != 0]
    share_ins = pd.DataFrame({
        "payer": shares["participant"].where(shares["net_qty"] < 0, CCP),
        "receiver": shares["participant"].where(shares["net_qty"] > 0, CCP),
        "asset": shares["symbol"],
        "amount": shares["net_qty"].abs(),
    })
    cash = pos.groupby("participant", as_index=False)["net_cash"].sum()
    cash = cash[cash["net_cash"].abs() > 1e-6]
    cash_ins = pd.DataFrame({
        "payer": cash["participant"].where(cash["net_cash"] < 0, CCP),
        "receiver": cash["participant"].where(cash["net_cash"] > 0, CCP),
        "asset": "CASH",
        "amount": cash["net_cash"].abs(),
    })
    return pd.concat([share_ins, cash_ins], ignore_index=True)[INSTRUCTION_COLUMNS]


def summarize(instructions: pd.DataFrame, closes: pd.Series) -> dict:
    """Count instructions and the value participants must deliver.

    closes maps symbol -> closing price, used to value share deliveries.

    Value is counted on the paying side only, and only when the payer is a
    participant. Under multilateral netting the same shares also go from the
    CCP to the buyer; counting both legs would double count them. What matters
    for a participant is how many shares and how much cash it must find, which
    is its liquidity need.
    """
    from_members = instructions[instructions["payer"] != CCP]
    is_cash = from_members["asset"].eq("CASH")
    share_value = (from_members.loc[~is_cash, "amount"] *
                   from_members.loc[~is_cash, "asset"].map(closes)).sum()
    return {
        "instructions": len(instructions),
        "share_deliveries": int((~instructions["asset"].eq("CASH")).sum()),
        "cash_payments": int(instructions["asset"].eq("CASH").sum()),
        "shares_value_delivered": float(share_value),
        "cash_paid": float(from_members.loc[is_cash, "amount"].sum()),
    }
