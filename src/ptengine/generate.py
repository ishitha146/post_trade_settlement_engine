"""Simulate trades and the two trade reports for each one.

Market prices are real (Kaggle S&P 500 data). The trades are simulated with
NumPy's random generator and a fixed seed, so every run gives the same data.
No generative AI is used.

Setup
-----
Six brokers trade with each other. We play the clearing house, so for every
trade we receive two reports: one from the buyer and one from the seller.
Each report has its own report id and no shared trade id, which is how it
works in practice: the clearing house must match the two sides by their
economic details (who, what, how many, at what price, when).

Problems we inject on purpose (and label, so we can score the engine)
----------------------------------------------------------------------
Real breaks, which the engine should flag:
  qty          one side reports a different quantity
  price        one side reports a price more than a cent away
  settle_date  one side reports the wrong settlement date
  missing      one side never sends its report
  duplicate    one side sends the same report twice
  invalid      one side sends a report with bad data (caught at capture)

Harmless differences, which the engine should NOT flag:
  Broker P05's system rounds average prices to 2 decimals, so it may report
  170.57 where the other side reports 170.5713.
"""

import numpy as np
import pandas as pd

SEED = 7
TRADES_PER_DAY = 120
LOT_SIZE = 100

PARTICIPANTS = pd.DataFrame({
    "participant": ["P01", "P02", "P03", "P04", "P05", "P06"],
    "name": ["Alder Securities", "Birch Capital", "Cedar Brokers",
             "Delta Markets", "Elm Trading", "Fern Investments"],
})
ROUNDING_PARTICIPANT = "P05"

# Share of trades that get each kind of injected break.
BREAK_RATES = {
    "qty": 0.015,
    "price": 0.015,
    "settle_date": 0.007,
    "missing": 0.010,
    "duplicate": 0.005,
    "invalid": 0.010,
}

REPORT_COLUMNS = ["report_id", "reporter", "counterparty", "side", "symbol",
                  "quantity", "price", "trade_date", "settle_date"]


def settlement_dates(trade_dates: list) -> dict:
    """Map each trade date to its settlement date under T+1.

    T+1 means the trade settles one business day after the trade date.
    It has been the rule in the US since May 2024 and in India since 2023.
    """
    trade_dates = sorted(pd.to_datetime(trade_dates))
    out = {}
    for i, d in enumerate(trade_dates):
        if i + 1 < len(trade_dates):
            out[d.strftime("%Y-%m-%d")] = trade_dates[i + 1].strftime("%Y-%m-%d")
        else:
            out[d.strftime("%Y-%m-%d")] = (d + pd.offsets.BDay(1)).strftime("%Y-%m-%d")
    return out


def generate_trades(prices: pd.DataFrame, rng: np.random.Generator,
                    trades_per_day: int = TRADES_PER_DAY) -> pd.DataFrame:
    """Create the true trades: what actually happened on the exchange."""
    settle_map = settlement_dates(prices["date"].unique())
    parties = PARTICIPANTS["participant"].to_numpy()
    rows = []
    for date, day in prices.groupby("date"):
        day = day.set_index("symbol")
        symbols = rng.choice(day.index.to_numpy(), size=trades_per_day)
        for symbol in symbols:
            buyer, seller = rng.choice(parties, size=2, replace=False)
            low, high = day.loc[symbol, "low"], day.loc[symbol, "high"]
            price = rng.uniform(low, high)
            # 70% are single fills priced in cents, 30% are average prices
            # over several fills, which carry 4 decimals.
            price = round(price, 2) if rng.random() < 0.7 else round(price, 4)
            rows.append({
                "symbol": symbol,
                "buyer": buyer,
                "seller": seller,
                "quantity": int(rng.integers(1, 51)) * LOT_SIZE,
                "price": price,
                "trade_date": date,
                "settle_date": settle_map[date],
            })
    trades = pd.DataFrame(rows)
    trades.insert(0, "trade_id", [f"T{i:05d}" for i in range(1, len(trades) + 1)])
    return trades


def _report(trade: pd.Series, side: str) -> dict:
    """One side's report of a trade, before any errors."""
    me, other = (trade["buyer"], trade["seller"]) if side == "BUY" else (trade["seller"], trade["buyer"])
    price = trade["price"]
    if me == ROUNDING_PARTICIPANT:
        price = round(price, 2)
    return {"reporter": me, "counterparty": other, "side": side,
            "symbol": trade["symbol"], "quantity": trade["quantity"], "price": price,
            "trade_date": trade["trade_date"], "settle_date": trade["settle_date"],
            "trade_id": trade["trade_id"]}


def _make_invalid(report: dict, rng: np.random.Generator) -> str:
    """Corrupt a report in a way trade capture should catch. Returns the problem."""
    problem = rng.choice(["no_counterparty", "bad_quantity", "fat_finger_price",
                          "unknown_symbol", "settle_before_trade"])
    if problem == "no_counterparty":
        report["counterparty"] = None
    elif problem == "bad_quantity":
        report["quantity"] = int(rng.choice([0, -report["quantity"]]))
    elif problem == "fat_finger_price":
        report["price"] = round(report["price"] * 10, 4)
    elif problem == "unknown_symbol":
        report["symbol"] = "XYZQ"
    else:
        report["settle_date"] = (pd.Timestamp(report["trade_date"]) - pd.offsets.BDay(1)).strftime("%Y-%m-%d")
    return str(problem)


def generate_reports(trades: pd.DataFrame, rng: np.random.Generator, break_scale: float = 1.0):
    """Create buyer and seller reports with labelled breaks.

    Returns (reports, labels):
      reports  what the clearing house receives (no trade_id, no labels)
      labels   ground truth per trade, used only to score the engine

    break_scale multiplies every break rate (used for stress tests).
    """
    kinds = list(BREAK_RATES)
    probs = np.array(list(BREAK_RATES.values())) * break_scale
    reports, labels = [], []

    for _, trade in trades.iterrows():
        buy, sell = _report(trade, "BUY"), _report(trade, "SELL")
        r = rng.random()
        cut = np.cumsum(probs)
        break_type = kinds[int(np.searchsorted(cut, r))] if r < cut[-1] else "none"
        detail = ""

        # Pick which side's report gets the problem.
        bad = buy if rng.random() < 0.5 else sell
        if break_type == "qty":
            bad["quantity"] += int(rng.choice([-1, 1])) * LOT_SIZE
            if bad["quantity"] <= 0:
                bad["quantity"] = 2 * LOT_SIZE
        elif break_type == "price":
            bad["price"] = round(bad["price"] * (1 + rng.choice([-1, 1]) * rng.uniform(0.005, 0.02)), 4)
        elif break_type == "settle_date":
            bad["settle_date"] = (pd.Timestamp(bad["settle_date"]) + pd.offsets.BDay(1)).strftime("%Y-%m-%d")
        elif break_type == "invalid":
            detail = _make_invalid(bad, rng)

        side_reports = [buy, sell]
        if break_type == "missing":
            side_reports.remove(bad)
        elif break_type == "duplicate":
            side_reports.append(dict(bad))

        reports.extend(side_reports)
        labels.append({"trade_id": trade["trade_id"], "break_type": break_type,
                       "bad_side": bad["side"] if break_type != "none" else "",
                       "detail": detail})

    reports = pd.DataFrame(reports)
    # Shuffle so the report order says nothing about which reports belong together.
    reports = reports.sample(frac=1, random_state=int(rng.integers(1_000_000))).reset_index(drop=True)
    reports.insert(0, "report_id", [f"R{i:05d}" for i in range(1, len(reports) + 1)])

    truth = reports[["report_id", "trade_id"]]
    reports = reports[REPORT_COLUMNS]
    return reports, pd.DataFrame(labels), truth


def generate_opening_balances(trades: pd.DataFrame, rng: np.random.Generator):
    """Starting securities and cash for each participant.

    Most participants hold plenty. P06 holds very little of a few stocks, so
    some of its deliveries will fail at settlement, as happens in real markets.
    """
    symbols = sorted(trades["symbol"].unique())
    rows = []
    for p in PARTICIPANTS["participant"]:
        for s in symbols:
            qty = int(rng.integers(1000, 2000)) * LOT_SIZE
            if p == "P06" and s in symbols[:4]:
                qty = 5 * LOT_SIZE
            rows.append({"participant": p, "symbol": s, "quantity": qty})
    securities = pd.DataFrame(rows)
    cash = pd.DataFrame({"participant": PARTICIPANTS["participant"],
                         "cash": [50_000_000.0] * len(PARTICIPANTS)})
    return securities, cash


def generate_all(prices: pd.DataFrame, seed: int = SEED, break_scale: float = 1.0,
                 trades_per_day: int = TRADES_PER_DAY) -> dict:
    """Run every generator with one seeded random source."""
    rng = np.random.default_rng(seed)
    trades = generate_trades(prices, rng, trades_per_day)
    reports, labels, truth = generate_reports(trades, rng, break_scale)
    securities, cash = generate_opening_balances(trades, rng)
    return {"trades": trades, "reports": reports, "labels": labels, "truth": truth,
            "opening_securities": securities, "opening_cash": cash}
