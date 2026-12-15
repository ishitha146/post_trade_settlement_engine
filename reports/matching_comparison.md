# Matching approaches compared

Each scenario is averaged over 5 seeds. A trade is flagged if any of its reports is not in a matched pair.


## Normal scenario (break rates x1, 120 trades a day)

| approach     |   flagged |   true_breaks |   false_alarms |   missed |   precision |   recall |    f1 |   seconds |
|:-------------|----------:|--------------:|---------------:|---------:|------------:|---------:|------:|----------:|
| 1. exact     |       563 |           228 |            335 |        0 |       0.405 |        1 | 0.576 |     0.047 |
| 2. tolerance |       228 |           228 |              0 |        0 |       1     |        1 | 1     |     0.055 |
| 3. two-stage |       228 |           228 |              0 |        0 |       1     |        1 | 1     |     0.126 |


Version 3 names the correct break type for 100.0% of broken trades.


## Stress scenario (break rates x4, 120 trades a day)

| approach     |   flagged |   true_breaks |   false_alarms |   missed |   precision |   recall |    f1 |   seconds |
|:-------------|----------:|--------------:|---------------:|---------:|------------:|---------:|------:|----------:|
| 1. exact     |    1145.8 |         879.6 |          266.2 |        0 |       0.768 |        1 | 0.868 |     0.045 |
| 2. tolerance |     879.6 |         879.6 |            0   |        0 |       1     |        1 | 1     |     0.051 |
| 3. two-stage |     879.6 |         879.6 |            0   |        0 |       1     |        1 | 1     |     0.129 |


Version 3 names the correct break type for 100.0% of broken trades.


## Busy scenario (break rates x4, 1200 trades a day)

| approach     |   flagged |   true_breaks |   false_alarms |   missed |   precision |   recall |    f1 |   seconds |
|:-------------|----------:|--------------:|---------------:|---------:|------------:|---------:|------:|----------:|
| 1. exact     |   11663.8 |        8945.8 |         2718.4 |      0.4 |       0.767 |        1 | 0.868 |     0.329 |
| 2. tolerance |    8945.8 |        8945.8 |            1.2 |      1.2 |       1     |        1 | 1     |     0.386 |
| 3. two-stage |    8945.8 |        8945.8 |            1.2 |      1.2 |       1     |        1 | 1     |     1.148 |


Version 3 names the correct break type for 99.3% of broken trades.


## Version 3 on the committed data set

Injected break (rows) vs status given by version 3 (columns):

| break_type   |   DUPLICATE |   MISSING_COUNTERPART |   PRICE_BREAK |   QTY_BREAK |   SETTLE_DATE_BREAK |
|:-------------|------------:|----------------------:|--------------:|------------:|--------------------:|
| duplicate    |          20 |                     0 |             0 |           0 |                   0 |
| invalid      |           0 |                    44 |             0 |           0 |                   0 |
| missing      |           0 |                    30 |             0 |           0 |                   0 |
| price        |           0 |                     0 |            58 |           0 |                   0 |
| qty          |           0 |                     0 |             0 |          54 |                   0 |
| settle_date  |           0 |                     0 |             0 |           0 |                  20 |
