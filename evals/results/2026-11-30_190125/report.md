# Eval report 2026-11-30_190125

Variants A, B, C · 3 reps · 3 cases · model deepseek-chat · prompt versions A=d0a86a04e86a, B=3dbf4698dffe, C=d0a86a04e86a · 0.4 min

## Summary

| | A | B | C |
|---|---|---|---|
| Runs lost to model errors (excluded) | 0 | 0 | 0 |
| **Cases passed** (all checks) | 33% (3/9) | 33% (3/9) | 33% (3/9) |
| **Hard-constraint recall** (in searches) | – (0/0) | – (0/0) | – (0/0) |
| Invented hard constraints | 0 | 0 | 0 |
| Spec checks passed | 67% | 67% | 67% |
| Behavior checks passed | 50% | 50% | 50% |
| Memory checks passed | – | – | – |
| Model calls per turn (mean / max) | 3.0 / 3 | 3.0 / 3 | 3.0 / 3 |
| Turn time p50 / p95 | 5.4s / 5.6s | 4.7s / 5.1s | 5.6s / 5.7s |
| Tokens per turn (mean) | 18,817 | 15,861 | 18,843 |
| Turns cut short | 0% | 0% | 0% |
| Turns with a tool error | 0% | 0% | 0% |

## By category (cases passed)

| category | A | B | C |
|---|---|---|---|
| unstructured_memory | 3/9 | 3/9 | 3/9 |

## By case (runs passed)

| case | A | B | C |
|---|---|---|---|
| 28-unstructured-diet | 0/3 | 0/3 | 0/3 |
| 29-unstructured-avoid-place | 3/3 | 3/3 | 3/3 |
| 30-unstructured-child-noodles | 0/3 | 0/3 | 0/3 |

## Failing checks

- **28-unstructured-diet** · spec: constraint diet (user_b) · A×3, B×3, C×3 — e.g. got []
- **30-unstructured-child-noodles** · behavior: a pick named like ['noodle'] · A×3, B×3, C×3 — e.g. picked ['Royal Feast', 'Ipoh Garden', 'Mom’s Tofu House', 'Le Petite Camille', 'Cafe Orchid']
