# Concepts

Read this top to bottom once, then use the code map to jump into the code. Numbers come from the committed data set (seed 7), except the matching comparison, which averages 5 seeds.

## 1. What "post-trade" means

When two brokers agree a trade on the exchange, nothing has moved yet. The buyer does not have the shares and the seller does not have the money. Post-trade is everything that happens between the agreement and the actual exchange of shares for cash:

1. Capture: each side records the trade in its system and reports it.
2. Matching (also called confirmation or affirmation): both sides' records are compared to make sure they agree.
3. Clearing: working out who owes what to whom. This is where netting happens, usually through a central counterparty.
4. Settlement: shares move from seller to buyer and cash moves from buyer to seller.
5. Reconciliation: checking that every party's records agree with each other after the fact.

In this project we are the clearing house. Six brokers (P01 to P06) trade with each other and send us their reports.

Real-world names you can mention: in India, NSE Clearing (formerly NSCCL) is the CCP and NSDL/CDSL are the depositories. In the US, NSCC is the CCP and DTC is the depository; both are part of DTCC.

## 2. Settlement cycle: T+1

T is the trade date. T+1 means the trade settles one business day later. India moved to T+1 in 2023, and the US moved from T+2 to T+1 in May 2024. A shorter cycle means less time when a counterparty could default before settling, so less risk, but less time to fix breaks. That is why automated matching matters more under T+1.

In the code: `settlement_dates()` in `generate.py` maps each trade date to the next trading day.

## 3. How the data is made

Prices are real (Kaggle S&P 500 data). Trades are simulated with `numpy.random.default_rng(seed)`. A fixed seed means the same "random" trades every run, which makes results reproducible and tests stable.

For each day, 120 trades are created. Each picks a random stock, two different brokers, a quantity in lots of 100 shares, and a price between that day's real low and high. 70% of prices are in whole cents (one fill). The other 30% have four decimals, as an average price over several fills would.

Then the generator writes the buyer's report and the seller's report and damages about 6% of trades on purpose, recording what it did in `labels.csv`. Those labels are how we measure the engine. The engine itself never sees them.

## 4. Trade capture (`capture.py`)

Before matching, every report is checked. A report that fails any check is rejected with a reason:

| Check | Example that fails |
|---|---|
| missing_field | counterparty is empty |
| unknown_participant | counterparty P09 does not exist |
| self_trade | P01 trading with P01 |
| unknown_symbol | stock XYZQ |
| bad_side | side is HOLD |
| bad_quantity | 0, negative, or not a multiple of 100 |
| price_out_of_range | price 10x the day's high (fat finger) |
| bad_settle_date | settles before the trade date |

The price check allows 5% outside the day's range. A small disagreement between two brokers is a matching problem, not bad data, so it should pass capture and be caught by matching. A 10x price is clearly a typing error, so capture stops it.

Result: all 44 invalid reports rejected, 0 valid reports rejected.

How it is coded: each check builds a True/False column over all rows at once (vectorised pandas), and `flag()` records the first failed reason per row.

## 5. Matching (`matching.py`)

The buyer's report and the seller's report have different report ids and no shared trade id. We have to pair them by what they say.

First, `to_sides()` rewrites both into the same shape. A BUY report from P01 against P02 and a SELL report from P02 against P01 both become buyer=P01, seller=P02. Then a pandas `merge` (a SQL join) finds candidate pairs.

Three approaches, built in this order:

Exact match joins on every field. It is simple but fragile: when P05 rounds 170.5713 to 170.57 the trade looks broken. It raised about 335 false alarms per run of 3,600 trades (precision 0.41, average of 5 seeds).

Tolerance match joins on buyer, seller, stock, date, quantity and settlement date, then accepts price differences up to one cent. Rounding stops causing breaks. Precision and recall both 1.00. Its weakness is that it only says "unmatched", not why.

Two-stage match (the one used) runs the tolerance match first. Then for leftover reports it looks for a counterpart with the same buyer, seller, stock and day that differs in exactly one field, pairs them, and names the field: QTY_BREAK, PRICE_BREAK or SETTLE_DATE_BREAK. Anything still alone is a DUPLICATE (identical to a report already matched) or MISSING_COUNTERPART. It named the right break type for all 226 broken trades, and for 99.3% in the busy stress test.

One-to-one pairing (`one_to_one()`): a merge can pair one buy report with several sell reports when two trades look alike. We sort candidates by how well they agree and greedily keep the best pair, never reusing a report. That is a greedy assignment; an exact alternative would be the Hungarian algorithm, which is unnecessary when ties are this rare.

Why test a "busy" scenario: at 120 trades a day, two trades rarely share buyer, seller, stock and day, so every approach looks perfect. At 1,200 trades a day look-alikes are common, and the two-stage approach sometimes pairs a broken report with the wrong look-alike (about 1 trade in 9,000). Testing where an approach fails is more useful than reporting a perfect score.

## 6. Netting (`netting.py`)

Every matched trade creates two obligations: the seller delivers shares, the buyer pays cash. Netting combines obligations so less has to move.

Gross: nothing is combined. 3,394 trades mean 3,394 share deliveries and 3,394 cash payments.

Bilateral: each pair of brokers nets between themselves. If A sells B 300 shares and B sells A 100, only 200 move. Cash is netted per pair across all stocks.

Multilateral through a CCP (the one used): the CCP becomes the buyer to every seller and the seller to every buyer (this legal step is called novation). Each broker then has one net position per stock and one net cash amount, all against the CCP. Example: A buys from B, B buys from C, C buys from A, all 100 shares at $10. Gross needs 6 transfers; multilateral needs none, because everyone ends flat. That case is in the unit tests.

| Method | Instructions | Cash payments | Value participants must deliver |
|---|---|---|---|
| gross | 6,788 | 3,394 | $1,275m |
| bilateral | 3,291 | 449 | $839m |
| multilateral | 3,216 | 180 | $520m |

Cash payments fall to 180 because each of the 6 brokers makes at most one cash payment a day for 30 days. Value is counted on the paying side only. Under the CCP the same shares also travel from the CCP to the buyer, and counting both legs would double count them. That was a bug in my first version of the comparison, which made multilateral look worse than gross.

The CCP also removes counterparty risk: if one broker defaults, the others still settle with the CCP, which uses margin and a default fund to cover losses (margin is not modelled here).

## 7. Settlement (`settlement.py`)

Each (participant, stock) net obligation is a "leg" with a share part and a cash part.

Delivery versus payment (DvP): a leg settles only if both parts can happen. If a participant cannot deliver the shares, it does not receive the cash, and nothing moves for that leg. DvP removes principal risk, the risk of handing over shares and never being paid.

CCP guarantee: the other side of every leg is the CCP, so when P06 fails to deliver BAC, the brokers who bought BAC still receive it from the CCP. The CCP carries the gap as exposure (about $2m here).

Fails roll forward: a failed leg is added to the next day's obligation for the same participant and stock (`roll_forward()`). P06 starts with only 500 shares of four stocks; 50 of 3,066 legs fail, all P06's. In real markets a fail that lasts too long leads to a buy-in: the CCP buys the shares in the market and charges the failing broker. That is not modelled and is a natural next step.

Order: delivery legs settle before receipt legs, so shares or cash received early can fund later payments the same day.

## 8. Reconciliation and checks (`reconciliation.py`)

Position reconciliation compares our books (what each broker should hold) with the depository's statement (what it actually holds) line by line, using an outer join. Three break types: QTY_DIFFERENCE, MISSING_AT_DEPOSITORY and MISSING_IN_BOOKS. The depository statement is simulated with 3 labelled differences a day; all 90 were found.

Consistency checks are rules that must hold if the data is consistent across all parties:

1. Every accepted report appears in exactly one matching result.
2. Net share obligations sum to zero per stock per day (every share delivered is received).
3. Net cash sums to zero per day.
4. Holdings after settlement = holdings before + settled movements.
5. Cash after = cash before + settled cash.
6. No negative holdings.
7. No negative cash.

A failed reconciliation line is a business problem for operations. A failed consistency check means a bug or corrupted data.

## 9. Python and pandas ideas used

| Idea | Where |
|---|---|
| `merge` as a SQL join (inner for matching, outer for reconciliation) | matching.py, reconciliation.py |
| `groupby().sum()` for netting | netting.py |
| Boolean masks instead of loops for validation | capture.py |
| `np.select` to label rows by several conditions | reconciliation.py |
| Seeded random generator for reproducible data | generate.py |
| Greedy one-to-one assignment | matching.py `one_to_one` |
| Plain loop where order matters (settlement uses up holdings leg by leg) | settlement.py |
| `st.cache_data` so the dashboard recomputes only when inputs change | app.py |
| pytest unit tests with tiny hand-checkable examples | tests/test_engine.py |

## 10. Code map

| Concept | File | Function |
|---|---|---|
| T+1 dates | generate.py | `settlement_dates` |
| Trade and report generation | generate.py | `generate_trades`, `generate_reports` |
| Validation | capture.py | `validate_reports` |
| Exact / tolerance / two-stage matching | matching.py | `match_exact`, `match_tolerance`, `match_two_stage` |
| Gross / bilateral / multilateral netting | netting.py | `gross`, `bilateral`, `multilateral` |
| DvP settlement | settlement.py | `settle_day` |
| Fails | settlement.py | `roll_forward`, `ccp_exposure` |
| Reconciliation | reconciliation.py | `reconcile_positions` |
| Consistency checks | reconciliation.py | `run_checks` |
| Whole lifecycle | engine.py | `run_engine` |
