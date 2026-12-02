# Eval report 2026-11-30_190527

Variants A, B, C · 3 reps · 3 cases · model deepseek-chat · prompt versions A=d0a86a04e86a, B=3dbf4698dffe, C=d0a86a04e86a · 0.5 min

## Summary

| | A | B | C |
|---|---|---|---|
| Runs lost to model errors (excluded) | 0 | 0 | 0 |
| **Cases passed** (all checks) | 67% (6/9) | 33% (3/9) | 67% (6/9) |
| **Hard-constraint recall** (in searches) | – (0/0) | – (0/0) | – (0/0) |
| Invented hard constraints | 0 | 0 | 0 |
| Spec checks passed | 100% | 67% | 100% |
| Behavior checks passed | 50% | 50% | 50% |
| Memory checks passed | – | – | – |
| Model calls per turn (mean / max) | 3.0 / 3 | 3.0 / 3 | 3.0 / 3 |
| Turn time p50 / p95 | 6.2s / 6.8s | 5.5s / 6.3s | 5.8s / 6.4s |
| Tokens per turn (mean) | 19,600 | 16,166 | 19,605 |
| Turns cut short | 0% | 0% | 0% |
| Turns with a tool error | 0% | 0% | 0% |

## By category (cases passed)

| category | A | B | C |
|---|---|---|---|
| unstructured_memory | 6/9 | 3/9 | 6/9 |

## By case (runs passed)

| case | A | B | C |
|---|---|---|---|
| 28-unstructured-diet | 3/3 | 0/3 | 3/3 |
| 29-unstructured-avoid-place | 3/3 | 3/3 | 3/3 |
| 30-unstructured-child-noodles | 0/3 | 0/3 | 0/3 |

## Failing checks

- **28-unstructured-diet** · spec: constraint diet (user_b) · B×3 — e.g. got []
- **30-unstructured-child-noodles** · behavior: a pick named like ['noodle'] · A×3, B×3, C×3 — e.g. picked ['Ipoh Garden', 'Royal Feast', 'Le Petite Camille', 'Zhen Wei Guan', 'Mom’s Tofu House']
