# Post-trade clearing and settlement engine

A Python engine that follows equity trades from execution to settlement: trade capture, matching, netting, settlement and reconciliation. It plays the role of a clearing house with a central counterparty (CCP) between six brokers, runs day by day over 30 trading days, and checks its own data for breaks at every stage.

Built with Python, pandas, NumPy and Streamlit. No database or backend.

For a plain explanation of every concept, see [CONCEPTS.md](CONCEPTS.md).

## The lifecycle

```
trade reports ─► capture ─► matching ─► netting ─► settlement ─► reconciliation
 (buyer and      validate    pair buy    net per     DvP with     compare with
  seller send    fields      and sell    participant CCP, fails   depository,
  their own                  reports,    and stock   roll to the  run data
  report)                    name breaks via CCP     next day     consistency checks
```

## Data

Prices are real: the Kaggle dataset [S&P 500 stock data](https://www.kaggle.com/datasets/camnugent/sandp500) (daily open, high, low, close for about 500 US stocks, 2013 to 2018). `scripts/prepare_prices.py` keeps 20 heavily traded stocks over the last 30 trading days (26 Dec 2017 to 7 Feb 2018).

Trades are simulated, because real broker-to-broker trade reports are not public. `src/ptengine/generate.py` uses NumPy's random generator with a fixed seed to create 120 trades a day between six made-up brokers, priced inside each stock's real high-low range for that day. It then writes the buyer's and seller's report for each trade and injects problems on purpose, each one labelled so the engine can be scored:

| Injected problem | Share of trades | What it looks like |
|---|---|---|
| quantity break | 1.5% | one side reports a lot more or less |
| price break | 1.5% | one side's price is 0.5% to 2% off |
| settlement date break | 0.7% | one side reports T+2 instead of T+1 |
| missing report | 1.0% | one side never reports |
| duplicate report | 0.5% | one side reports twice |
| invalid report | 1.0% | bad data such as a 10x price or unknown stock |

There is also one harmless difference that must not be flagged. Broker P05 rounds average prices to two decimals (170.57 where the other side says 170.5713).

No generative AI is used anywhere in the data or the engine.

## Results

Trade capture rejects all 44 invalid reports and no valid ones.

Matching: three approaches were built and compared (full tables in [reports/matching_comparison.md](reports/matching_comparison.md)). Exact matching flags about 335 clean trades per run as breaks (average of 5 seeds), because of the rounding difference. Tolerance matching (one cent) removes those false alarms. Two-stage matching also reports which field disagrees, which is what an operations team needs to fix a break, so it is the one the engine uses.

| Approach | Precision | Recall | Names the break type |
|---|---|---|---|
| exact | 0.41 | 1.00 | no |
| tolerance (one cent) | 1.00 | 1.00 | no |
| two-stage | 1.00 | 1.00 | yes, 100% normal volume, 99.3% at 10x volume |

At ten times the volume with four times the break rate, the tolerance and two-stage approaches each mis-pair about 1 trade in 9,000, because two trades between the same brokers in the same stock on the same day can look alike.

Netting: three methods compared on the same 3,394 matched trades ([reports/netting_comparison.md](reports/netting_comparison.md)).

| Method | Instructions | Cash payments | Value participants must deliver |
|---|---|---|---|
| gross | 6,788 | 3,394 | $1,275m |
| bilateral | 3,291 | 449 | $839m (34% less) |
| multilateral through a CCP | 3,216 | 180 | $520m (59% less) |

Settlement: 3,066 settlement legs over 30 days. 50 fail, all from broker P06, which starts short of three stocks. Its fails roll forward each day and the CCP covers about $2m of exposure.

Reconciliation finds all 90 breaks injected into the simulated depository statements, and all 7 consistency checks pass.

## Run it

```bash
pip install -r requirements.txt
python run_engine.py                  # full run, outputs go to output/
streamlit run app.py                  # dashboard
pytest                                # 12 unit tests
python experiments/compare_matching.py
python experiments/compare_netting.py
```

To rebuild the data from scratch, download `all_stocks_5yr.csv` from Kaggle into `data/raw/`, then:

```bash
python scripts/prepare_prices.py
python scripts/generate_data.py
```

## Project layout

```
src/ptengine/
  generate.py        simulated trades, reports, labels, opening balances
  capture.py         report validation
  matching.py        exact, tolerance and two-stage matching
  netting.py         gross, bilateral and multilateral netting
  settlement.py      DvP settlement, fails, roll forward, CCP exposure
  reconciliation.py  depository reconciliation and consistency checks
  engine.py          runs all steps day by day
experiments/         the matching and netting comparisons
reports/             results of the comparisons
tests/               unit tests
app.py               Streamlit dashboard
run_engine.py        command line run
```
