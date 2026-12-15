# 🏦 Post-Trade Clearing & Settlement Engine

**End-to-end Python engine that models the post-trade lifecycle of equity trades, from trade capture and matching through netting, settlement and reconciliation**


## 📘 Overview

**Post-Trade Clearing & Settlement Engine** follows equity trades after they are executed on the exchange and takes them all the way to settlement.

The engine plays the role of a clearing house with a central counterparty (CCP) between six brokers. Every day it receives a report of each trade from the buyer and from the seller, validates them, matches the two sides, nets everyone's obligations, settles shares against cash, and reconciles the final holdings with the depository. It runs day by day over 30 trading days and checks its own data for breaks at every stage.

A full explanation of every concept is in [CONCEPTS.md](CONCEPTS.md).


## 🎯 Problem Statement

When two brokers agree a trade, nothing has moved yet. Before shares and cash change hands, both sides' records must agree, obligations must be worked out, and the transfers must happen on the settlement date. Under today's T+1 settlement cycle there is only one business day to do all of this.

Doing it by hand fails in predictable ways:

* The two sides' reports disagree on quantity, price or settlement date, and nobody notices until settlement.
* Thousands of trades mean thousands of separate transfers, which ties up cash and shares.
* A broker who cannot deliver blocks everyone else.
* Records held by different parties drift apart.

The engine addresses this by:

* Validating every trade report before it is used.
* Matching buyer and seller reports automatically and naming exactly what is wrong when they disagree.
* Netting obligations through a CCP so far fewer transfers are needed.
* Settling delivery versus payment, with failed deliveries rolled to the next day.
* Reconciling positions against the depository and running automated consistency checks.


## 💡 Objective

The goal is to build a clear, testable model of how a clearing house processes trades, and to measure each stage. Every design choice (how to match, how to net) was made by building more than one version and comparing them on numbers.


## ⚙️ Technology Stack

| Category | Tool / Platform |
| --- | --- |
| Language | **Python** |
| Data processing | **pandas** |
| Simulation | **NumPy** (seeded random generator) |
| Dashboard | **Streamlit** |
| Testing | **pytest** |
| Version control | **Git / GitHub** |
| Price data | **Kaggle: S&P 500 stock data** |


## 🏗️ Architecture

```mermaid
flowchart TB
    subgraph DATA["Data layer"]
        K[(Kaggle S&P 500<br/>prices.csv)]
        GEN["generate.py<br/>seeded NumPy simulator"]
        REP[(reports.csv<br/>buyer + seller reports)]
        LAB[(labels.csv<br/>ground truth, for scoring only)]
        BAL[(opening_securities.csv<br/>opening_cash.csv)]
        K --> GEN --> REP
        GEN --> LAB
        GEN --> BAL
    end

    subgraph ENGINE["Engine: src/ptengine (pandas)"]
        CAP["capture.py<br/>validate reports"]
        MAT["matching.py<br/>two-stage matching"]
        NET["netting.py<br/>multilateral via CCP"]
        SET["settlement.py<br/>DvP, fails, roll forward"]
        REC["reconciliation.py<br/>depository recon + checks"]
        RUN["engine.py<br/>runs each settlement date in order"]
        RUN --- CAP --> MAT --> NET --> SET --> REC
    end

    subgraph OUT["Interfaces and outputs"]
        CLI["run_engine.py<br/>CSV outputs"]
        UI["app.py<br/>Streamlit dashboard"]
        EXP["experiments/<br/>matching and netting comparisons"]
        TST["tests/<br/>pytest"]
    end

    REP --> CAP
    BAL --> SET
    K --> CAP
    LAB --> EXP
    RUN --> CLI
    RUN --> UI
    ENGINE --> EXP
    ENGINE --> TST
```

The engine is a set of plain Python modules, one per lifecycle stage, each taking and returning pandas DataFrames. `engine.py` calls them in order for every settlement date and carries holdings and failed legs from one day to the next. The labels are used only by the experiments to score the engine; the engine never sees them.


## 📂 Dataset

Prices are real: the Kaggle dataset [S&P 500 stock data](https://www.kaggle.com/datasets/camnugent/sandp500), daily open, high, low and close for about 500 US stocks from 2013 to 2018. The project uses 20 heavily traded stocks over the last 30 trading days (26 Dec 2017 to 7 Feb 2018).

Trades are simulated, because real broker-to-broker trade reports are not public. NumPy's random generator with a fixed seed creates 120 trades a day between six brokers, priced inside each stock's real high-low range for that day. The generator then writes the buyer's and the seller's report for each trade and injects problems on purpose, labelled so the engine can be scored:

| Injected problem | Share of trades | Example |
| --- | --- | --- |
| Quantity break | 1.5% | one side reports a lot more or less |
| Price break | 1.5% | one side's price is 0.5% to 2% off |
| Settlement date break | 0.7% | one side reports T+2 instead of T+1 |
| Missing report | 1.0% | one side never reports |
| Duplicate report | 0.5% | one side reports twice |
| Invalid report | 1.0% | a 10x price, an unknown stock, a negative quantity |

One harmless difference must not be flagged: broker P05 rounds average prices to two decimals (170.57 where the other side says 170.5713).

No generative AI is used in the data or the engine.


## 🔁 Workflow Explanation

The engine runs the steps below for every settlement date, in order.


### **1️ generate data**

`scripts/generate_data.py` creates the trades, the buyer and seller reports, the labels and each broker's opening holdings of shares and cash. The same seed always gives the same data.


### **2️ trade capture**

`capture.py` validates every report. A report is rejected if a field is missing, a participant or stock is unknown, a broker trades with itself, the side is not BUY or SELL, the quantity is not a positive multiple of 100, the price is far outside the day's range, or the settlement date is not after the trade date. Rejected reports go back to the broker and never reach matching.


### **3️ trade matching**

`matching.py` pairs each buyer report with the seller report for the same trade. The reports share no id, so they are matched on buyer, seller, stock and trade date, then compared on quantity, price (one cent tolerance) and settlement date. Reports that cannot be fully matched get a status: QTY_BREAK, PRICE_BREAK, SETTLE_DATE_BREAK, DUPLICATE or MISSING_COUNTERPART.


### **4️ netting**

`netting.py` adds up each broker's matched trades per stock against the CCP. Each broker ends up with one net share delivery or receipt per stock and one net cash payment or receipt for the day.


### **5️ settlement**

`settlement.py` settles each net obligation delivery versus payment: shares move only if cash moves. If a broker does not hold enough shares, that obligation fails, nothing moves for it, and it rolls into the next day. The CCP still delivers to the other side and carries the gap as exposure.


### **6️ reconciliation**

`reconciliation.py` compares the engine's closing holdings with the depository's statement line by line and reports every difference. The depository statement is simulated with a few labelled differences each day.


### **7️ consistency checks**

Seven automated rules that must hold if the data is consistent across all parties, for example "every report appears in exactly one matching result" and "net obligations sum to zero per stock per day".


### **8️ dashboard**

`app.py` shows every stage in Streamlit. You can change the random seed and the break rate and watch every number update.


## 🔁 Flow Diagram

```mermaid
flowchart LR
    A[Buyer and seller<br/>trade reports] --> B[Trade capture<br/>validate]
    B -->|rejected| R[Back to broker]
    B --> C[Matching<br/>two-stage]
    C -->|breaks| O[Operations queue]
    C --> D[Netting<br/>via CCP]
    D --> E[Settlement<br/>DvP]
    E -->|failed legs| E2[Roll to next day]
    E --> F[Reconciliation<br/>vs depository]
    F --> G[Consistency checks]
```


## 🧠 How the Engine Makes Decisions

Matching and netting were each built three ways and compared before choosing one.

Matching ([full comparison](reports/matching_comparison.md)):

| Approach | Precision | Recall | Names the break type |
| --- | --- | --- | --- |
| Exact match on every field | 0.41 | 1.00 | No |
| Tolerance match (one cent) | 1.00 | 1.00 | No |
| **Two-stage match (used)** | **1.00** | **1.00** | **Yes** |

Exact matching flags about 335 clean trades per run because of P05's rounding. The tolerance version removes those false alarms. The two-stage version keeps that accuracy and also says which field disagrees, which is what operations needs to fix a break. In a stress test with ten times the volume and four times the break rate it still names the right break type 99.3% of the time.

Netting ([full comparison](reports/netting_comparison.md)):

| Method | Instructions | Cash payments | Value brokers must deliver |
| --- | --- | --- | --- |
| Gross (no netting) | 6,788 | 3,394 | $1,275m |
| Bilateral (per pair of brokers) | 3,291 | 449 | $839m |
| **Multilateral through a CCP (used)** | **3,216** | **180** | **$520m** |


## 📊 Results

* Trade capture rejects all 44 invalid reports and no valid ones.
* Matching pairs 3,394 trades and classifies all 226 broken trades correctly.
* Multilateral netting cuts the value brokers must deliver by 59% and cash payments from 3,394 to 180.
* 50 of 3,066 settlement legs fail (1.6%), all from broker P06, which starts short of three stocks. The CCP covers about $2m of exposure.
* Reconciliation finds all 90 differences injected into the depository statements.
* All 7 consistency checks and all 12 unit tests pass.


## ⚙️ **Setup Steps**

1. **Install Python 3.10 or later.**

2. **Clone the repository:**

   ```bash
   git clone https://github.com/ishitha146/post_trade_settlement_engine.git
   cd post_trade_settlement_engine
   ```

3. **Install the libraries:**

   ```bash
   pip install -r requirements.txt
   ```

The price slice and generated data are already in `data/`, so nothing else is needed. To rebuild them from the original Kaggle file, download `all_stocks_5yr.csv` into `data/raw/` and run `python scripts/prepare_prices.py` and then `python scripts/generate_data.py`.

---

## 🚀 **How to Use**

1. **Run the full engine:**

   ```bash
   python run_engine.py
   ```

   It prints a summary and saves every output table to `output/`.

2. **Open the dashboard:**

   ```bash
   streamlit run app.py
   ```

3. **Run the tests:**

   ```bash
   pytest
   ```

4. **Rerun the comparisons:**

   ```bash
   python experiments/compare_matching.py
   python experiments/compare_netting.py
   ```


## 📤 Output

`run_engine.py` writes these tables to `output/`:

* `rejected.csv`: reports rejected at capture, with the reason
* `match_results.csv`: every matched pair or break, with its status
* `matched_trades.csv`: clean trades passed on to netting
* `obligations.csv`: each broker's net position per stock and day
* `settlement_legs.csv`: every settlement leg with SETTLED or FAILED and the reason
* `closing_securities.csv` and `closing_cash.csv`: holdings after the last day
* `recon_breaks.csv`: differences found against the depository
* `daily_summary.csv`: trades, instructions, fails and CCP exposure per day
* `checks.csv`: the consistency checks and whether each passed


## 🧩 Workflow Summary

| Step | Function |
| --- | --- |
| Data generation | Real prices, simulated trades and reports with labelled breaks |
| Trade capture | Validates each report and rejects bad data |
| Matching | Pairs buyer and seller reports and classifies breaks |
| Netting | Nets obligations per broker and stock through a CCP |
| Settlement | Delivery versus payment, fails roll to the next day |
| Reconciliation | Compares holdings with the depository |
| Consistency checks | Automated rules that must always hold |


## 🔒 Error Handling & Stability

* **Bad input data:** rejected at capture with a reason, never passed on.
* **Disagreeing reports:** kept out of settlement and listed with the field that disagrees.
* **Duplicate reports:** detected and excluded, so a trade is never settled twice.
* **Settlement fails:** one broker's fail does not stop anyone else; the failed leg rolls forward.
* **Data drift:** consistency checks run on every full run and fail loudly if shares or cash are not conserved.
* **Reproducibility:** a fixed random seed gives the same data and results on every run.


## 📈 Future Enhancements

* **Buy-ins:** after a fail lasts several days, the CCP buys the shares in the market and charges the failing broker.
* **Partial settlement:** deliver the shares a broker does have instead of failing the whole leg.
* **Margin:** model the collateral a CCP collects to cover its exposure.
* **Real trade feeds:** replace simulated trades with a sandbox market data or FIX feed.


## 🏁 Conclusion

**Post-Trade Clearing & Settlement Engine** models the path a trade takes from execution to settlement, the way a clearing house handles it. Each stage is measured: matching against labelled breaks, netting by how much less has to move, settlement by its fail rate, and reconciliation by how many planted differences it finds. Building several versions of matching and netting and comparing them on numbers made the final design choices easy to explain.
