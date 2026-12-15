"""Streamlit dashboard for the post-trade engine.

Run:  streamlit run app.py
"""

import sys

import pandas as pd
import streamlit as st

sys.path.insert(0, "src")
from ptengine.engine import run_engine  # noqa: E402
from ptengine.generate import PARTICIPANTS, SEED, generate_all  # noqa: E402
from ptengine.netting import bilateral, gross, multilateral, summarize  # noqa: E402

st.set_page_config(page_title="Post-trade engine", layout="wide")


@st.cache_data
def load_prices() -> pd.DataFrame:
    return pd.read_csv("data/prices.csv")


@st.cache_data(show_spinner="Generating trades and running the engine...")
def simulate(seed: int, break_scale: float) -> tuple[dict, dict]:
    prices = load_prices()
    data = generate_all(prices, seed=seed, break_scale=break_scale)
    out = run_engine(prices, data["reports"], data["opening_securities"], data["opening_cash"])
    return data, out


# ---------------- sidebar ----------------
st.sidebar.header("Simulation")
seed = st.sidebar.number_input("Random seed", value=SEED, step=1)
break_scale = st.sidebar.slider("Break rate multiplier", 0.0, 5.0, 1.0, 0.5,
                                help="1.0 means about 6% of trades get an injected problem")
st.sidebar.caption("Prices: Kaggle S&P 500 data, 20 stocks, Dec 2017 to Feb 2018. "
                   "Trades: simulated with a seeded random generator.")
st.sidebar.dataframe(PARTICIPANTS, hide_index=True)

data, out = simulate(int(seed), float(break_scale))
legs = out["settlement_legs"]
results = out["match_results"]

st.title("Post-trade clearing and settlement engine")
st.write("Capture → matching → netting → settlement → reconciliation, run day by day "
         "for 30 trading days with a central counterparty (CCP).")

c = st.columns(6)
c[0].metric("Trades executed", f"{len(data['trades']):,}")
c[1].metric("Reports received", f"{len(data['reports']):,}")
c[2].metric("Rejected at capture", len(out["rejected"]))
c[3].metric("Matched trades", f"{len(out['matched_trades']):,}")
c[4].metric("Failed settlement legs", int((legs["status"] == "FAILED").sum()))
c[5].metric("Checks passed", f"{int(out['checks']['passed'].sum())}/{len(out['checks'])}")

tabs = st.tabs(["1. Capture", "2. Matching", "3. Netting", "4. Settlement", "5. Reconciliation"])

# ---------------- capture ----------------
with tabs[0]:
    st.subheader("Trade capture")
    st.write("Every report is validated before matching. Rejected reports go back to the broker.")
    left, right = st.columns([1, 2])
    left.dataframe(out["rejected"]["reason"].value_counts().rename("reports"))
    right.dataframe(out["rejected"], hide_index=True, height=300)

# ---------------- matching ----------------
with tabs[1]:
    st.subheader("Trade matching")
    st.write("Buyer and seller reports are paired on their economic details "
             "(price tolerance one cent). Unpaired or disagreeing reports become breaks.")
    left, right = st.columns([1, 2])
    left.dataframe(results["status"].value_counts().rename("count"))
    kind = right.selectbox("Show", sorted(results["status"].unique()),
                           index=sorted(results["status"].unique()).index("PRICE_BREAK")
                           if "PRICE_BREAK" in results["status"].values else 0)
    right.dataframe(results[results["status"] == kind], hide_index=True, height=300)
    with st.expander("Why two-stage matching? (comparison of three approaches)"):
        st.markdown(open("reports/matching_comparison.md").read())

# ---------------- netting ----------------
dates = sorted(out["matched_trades"]["settle_date"].unique())
with tabs[2]:
    st.subheader("Netting")
    day = st.selectbox("Settlement date", dates, key="net_day")
    day_trades = out["matched_trades"][out["matched_trades"]["settle_date"] == day]
    closes = load_prices().query("date == @day_trades.trade_date.iloc[0]").set_index("symbol")["close"]
    rows = []
    for name, fn in [("gross", gross), ("bilateral", bilateral), ("multilateral (CCP)", multilateral)]:
        s = summarize(fn(day_trades), closes)
        rows.append({"method": name, **s})
    table = pd.DataFrame(rows).set_index("method")
    st.dataframe(table.style.format({"shares_value_delivered": "${:,.0f}", "cash_paid": "${:,.0f}"}))
    st.bar_chart(table[["instructions"]])
    st.write("Multilateral instructions for this day:")
    st.dataframe(multilateral(day_trades), hide_index=True, height=250)

# ---------------- settlement ----------------
with tabs[3]:
    st.subheader("Settlement (delivery versus payment)")
    st.line_chart(out["daily_summary"].set_index("settle_date")[["failed_legs"]])
    st.line_chart(out["daily_summary"].set_index("settle_date")[["ccp_exposure"]])
    day = st.selectbox("Settlement date", dates, key="settle_day")
    st.dataframe(legs[legs["settle_date"] == day], hide_index=True, height=300)
    st.write("Closing holdings")
    st.dataframe(out["closing_securities"].pivot(index="symbol", columns="participant",
                                                 values="quantity"))

# ---------------- reconciliation ----------------
with tabs[4]:
    st.subheader("Reconciliation against the depository")
    breaks = out["recon_breaks"]
    st.write(f"{len(breaks)} position breaks found over {len(dates)} days.")
    st.dataframe(breaks, hide_index=True, height=250)
    st.subheader("Consistency checks")
    st.dataframe(out["checks"], hide_index=True)
