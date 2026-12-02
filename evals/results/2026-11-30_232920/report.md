# Eval report 2026-11-30_232920

Variants A, B, C · 3 reps · 1 cases · model deepseek-chat · prompt versions A=af24225750d9, B=592307dcada7, C=af24225750d9 · 0.2 min

## Summary

| | A | B | C |
|---|---|---|---|
| Runs lost to model errors (excluded) | 0 | 0 | 0 |
| **Cases passed** (all checks) | 100% (3/3) | 100% (3/3) | 100% (3/3) |
| **Hard-constraint recall** (in searches) | – (0/0) | – (0/0) | – (0/0) |
| Invented hard constraints | 0 | 0 | 0 |
| Spec checks passed | – | – | – |
| Behavior checks passed | 100% | 100% | 100% |
| Memory checks passed | – | – | – |
| Model calls per turn (mean / max) | 3.3 / 4 | 3.0 / 3 | 3.0 / 3 |
| Turn time p50 / p95 | 7.9s / 7.9s | 7.5s / 7.5s | 6.4s / 6.4s |
| Tokens per turn (mean) | 22,232 | 17,069 | 20,143 |
| Turns cut short | 0% | 0% | 0% |
| Turns with a tool error | 33% | 0% | 0% |

## By category (cases passed)

| category | A | B | C |
|---|---|---|---|
| conversation_memory | 3/3 | 3/3 | 3/3 |

## By case (runs passed)

| case | A | B | C |
|---|---|---|---|
| 31-past-conversation | 3/3 | 3/3 | 3/3 |

## Failing checks

None.
