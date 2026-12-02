# Eval report 2026-12-01_001014

Variants A, B, C · 3 reps · 6 cases · model deepseek-chat · prompt versions A=33279207d1ce, B=c62cc7586db2, C=33279207d1ce · 0.9 min

## Summary

| | A | B | C |
|---|---|---|---|
| Runs lost to model errors (excluded) | 0 | 0 | 0 |
| **Cases passed** (all checks) | 100% (18/18) | 100% (18/18) | 100% (18/18) |
| **Hard-constraint recall** (in searches) | – (0/0) | – (0/0) | – (0/0) |
| Invented hard constraints | 0 | 0 | 0 |
| Spec checks passed | – | – | – |
| Behavior checks passed | 100% | 100% | 100% |
| Memory checks passed | 100% | 100% | 100% |
| Model calls per turn (mean / max) | 1.9 / 3 | 2.0 / 3 | 2.0 / 3 |
| Turn time p50 / p95 | 3.9s / 6.2s | 4.2s / 6.6s | 4.0s / 6.5s |
| Tokens per turn (mean) | 11,184 | 9,628 | 11,470 |
| Turns cut short | 0% | 0% | 0% |
| Turns with a tool error | 0% | 0% | 0% |

## By category (cases passed)

| category | A | B | C |
|---|---|---|---|
| memory_write | 18/18 | 18/18 | 18/18 |

## By case (runs passed)

| case | A | B | C |
|---|---|---|---|
| 19-remember-own-preference | 3/3 | 3/3 | 3/3 |
| 20-remember-family-constraint | 3/3 | 3/3 | 3/3 |
| 21-remember-other-member | 3/3 | 3/3 | 3/3 |
| 22-one-off-not-remembered | 3/3 | 3/3 | 3/3 |
| 23-own-health-asks-first | 3/3 | 3/3 | 3/3 |
| 32-own-constraint-asks-then-shares | 3/3 | 3/3 | 3/3 |

## Failing checks

None.
