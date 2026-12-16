# s0-q35-iter3 -- proxy score (judge: Qwen/Qwen3-30B-A3B-Instruct-2507; NOT official)

Judge v2 · provisional strict proxy · uncalibrated. Compare only within the same rubric.

macro GNP 0.024 | GNR 0.028 | GNF1 0.026 | CCA 0.889 (empty=1) / 0.389 (empty=0) | T2QS@w=.5 0.457 (empty=1) / 0.207 (empty=0)

| q | claims | matched | gold | covered | GNP | GNR | GNF1 | conflict tp/fp/fn | gold PMIDs retrieved/top30/evidence/cited | tokens | sec |
|---|---|---|---|---|---|---|---|---|---|---|---|
| PMT2_1 | 6 | 0 | 6 | 0 | 0.00 | 0.00 | 0.00 | 0/0/0 | 1.0/0.5/0.5/0.5 | 2803 | 4.18 |
| PMT2_2 | 7 | 1 | 6 | 1 | 0.14 | 0.17 | 0.15 | 0/0/0 | 1.0/1.0/1.0/0.5 | 2794 | 4.85 |
| PMT2_3 | 10 | 0 | 5 | 0 | 0.00 | 0.00 | 0.00 | 0/0/0 | 0.0/0.0/0.0/0.0 | 2991 | 5.29 |
| PMT2_4 | 5 | 0 | 8 | 0 | 0.00 | 0.00 | 0.00 | 1/0/0 | 0.0/0.0/0.0/0.0 | 2874 | 4.14 |
| PMT2_5 | 5 | 0 | 9 | 0 | 0.00 | 0.00 | 0.00 | 1/0/1 | 0.5/0.5/0.5/0.5 | 2622 | 4.5 |
| PMT2_6 | 15 | 0 | 6 | 0 | 0.00 | 0.00 | 0.00 | 1/0/1 | 0.5/0.5/0.0/0.0 | 3025 | 5.04 |
