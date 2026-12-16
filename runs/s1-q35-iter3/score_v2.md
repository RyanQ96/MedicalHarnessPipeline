# s1-q35-iter3 -- proxy score (judge: Qwen/Qwen3-30B-A3B-Instruct-2507; NOT official)

Judge v2 · provisional strict proxy · uncalibrated. Compare only within the same rubric.

macro GNP 0.033 | GNR 0.028 | GNF1 0.030 | CCA 0.889 (empty=1) / 0.389 (empty=0) | T2QS@w=.5 0.460 (empty=1) / 0.210 (empty=0)

| q | claims | matched | gold | covered | GNP | GNR | GNF1 | conflict tp/fp/fn | gold PMIDs retrieved/top30/evidence/cited | tokens | sec |
|---|---|---|---|---|---|---|---|---|---|---|---|
| PMT2_1 | 8 | 0 | 6 | 0 | 0.00 | 0.00 | 0.00 | 0/0/0 | 1.0/0.5/0.5/0.5 | 7609 | 7.87 |
| PMT2_2 | 5 | 1 | 6 | 1 | 0.20 | 0.17 | 0.18 | 0/0/0 | 1.0/1.0/1.0/0.5 | 7567 | 9.46 |
| PMT2_3 | 6 | 0 | 5 | 0 | 0.00 | 0.00 | 0.00 | 0/0/0 | 0.0/0.0/0.0/0.0 | 8248 | 9.57 |
| PMT2_4 | 7 | 0 | 8 | 0 | 0.00 | 0.00 | 0.00 | 1/0/0 | 0.0/0.0/0.0/0.0 | 8200 | 8.49 |
| PMT2_5 | 5 | 0 | 9 | 0 | 0.00 | 0.00 | 0.00 | 1/0/1 | 0.5/0.5/0.5/0.5 | 7194 | 8.4 |
| PMT2_6 | 7 | 0 | 6 | 0 | 0.00 | 0.00 | 0.00 | 1/0/1 | 0.5/0.5/0.0/0.0 | 8304 | 8.53 |
