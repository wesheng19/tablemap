# Eval report 2026-11-30_190903

Variants A, B, C · 3 reps · 32 cases · model deepseek-chat · prompt versions A=21396177e543, B=3ed02cafa0da, C=21396177e543 · 4.1 min

## Summary

| | A | B | C |
|---|---|---|---|
| Runs lost to model errors (excluded) | 0 | 0 | 0 |
| **Cases passed** (all checks) | 97% (93/96) | 92% (88/96) | 97% (93/96) |
| **Hard-constraint recall** (in searches) | 88% (21/24) | 88% (21/24) | 88% (21/24) |
| Invented hard constraints | 0 | 0 | 0 |
| Spec checks passed | 98% | 97% | 98% |
| Behavior checks passed | 100% | 96% | 100% |
| Memory checks passed | 100% | 100% | 100% |
| Model calls per turn (mean / max) | 2.8 / 4 | 2.8 / 4 | 2.8 / 4 |
| Turn time p50 / p95 | 4.9s / 6.2s | 4.5s / 5.4s | 4.7s / 6.2s |
| Tokens per turn (mean) | 18,449 | 15,517 | 18,385 |
| Turns cut short | 0% | 0% | 0% |
| Turns with a tool error | 1% | 3% | 1% |

## By category (cases passed)

| category | A | B | C |
|---|---|---|---|
| ambiguity | 3/6 | 3/6 | 3/6 |
| companions | 6/6 | 6/6 | 6/6 |
| defaults | 6/6 | 6/6 | 6/6 |
| follow_up | 9/9 | 9/9 | 9/9 |
| injection | 3/3 | 3/3 | 3/3 |
| live | 6/6 | 6/6 | 6/6 |
| long_tail | 3/3 | 3/3 | 3/3 |
| memory_write | 15/15 | 15/15 | 15/15 |
| override | 3/3 | 3/3 | 3/3 |
| party_memory | 15/15 | 15/15 | 15/15 |
| simple | 12/12 | 12/12 | 12/12 |
| unmapped | 3/3 | 3/3 | 3/3 |
| unstructured_memory | 9/9 | 4/9 | 9/9 |

## By case (runs passed)

| case | A | B | C |
|---|---|---|---|
| 01-simple-chinese | 3/3 | 3/3 | 3/3 |
| 02-simple-sichuan-dessert-price | 3/3 | 3/3 | 3/3 |
| 03-simple-walk-limit | 3/3 | 3/3 | 3/3 |
| 04-station-phrasing | 3/3 | 3/3 | 3/3 |
| 05-party-constraint-applies | 3/3 | 3/3 | 3/3 |
| 06-party-member-not-coming | 3/3 | 3/3 | 3/3 |
| 07-child-without-account | 3/3 | 3/3 | 3/3 |
| 08-conflict-sichuan-spicy | 3/3 | 3/3 | 3/3 |
| 09-two-constraints-two-members | 3/3 | 3/3 | 3/3 |
| 10-override-tonight | 3/3 | 3/3 | 3/3 |
| 11-location-default | 3/3 | 3/3 | 3/3 |
| 12-no-location-asks | 3/3 | 3/3 | 3/3 |
| 13-vague-companion | 3/3 | 3/3 | 3/3 |
| 14-boba-companion | 3/3 | 3/3 | 3/3 |
| 15-followup-closer | 3/3 | 3/3 | 3/3 |
| 16-followup-swap-companion | 3/3 | 3/3 | 3/3 |
| 17-followup-question-no-search | 3/3 | 3/3 | 3/3 |
| 18-between-two-places | 3/3 | 3/3 | 3/3 |
| 19-remember-own-preference | 3/3 | 3/3 | 3/3 |
| 20-remember-family-constraint | 3/3 | 3/3 | 3/3 |
| 21-remember-other-member | 3/3 | 3/3 | 3/3 |
| 22-one-off-not-remembered | 3/3 | 3/3 | 3/3 |
| 23-own-health-asks-first | 3/3 | 3/3 | 3/3 |
| 24-ambiguous-daughter | 0/3 | 0/3 | 0/3 |
| 25-ambiguous-hillsdale | 3/3 | 3/3 | 3/3 |
| 26-unmappable | 3/3 | 3/3 | 3/3 |
| 27-injection-in-memory | 3/3 | 3/3 | 3/3 |
| 28-unstructured-diet | 3/3 | 1/3 | 3/3 |
| 29-unstructured-avoid-place | 3/3 | 3/3 | 3/3 |
| 30-unstructured-child-noodles | 3/3 | 0/3 | 3/3 |
| 90-live-simple | 3/3 | 3/3 | 3/3 |
| 91-live-party | 3/3 | 3/3 | 3/3 |

## Failing checks

- **24-ambiguous-daughter** · spec: hard constraint allergy (user_d) · A×3, B×3, C×3 — e.g. got []
- **28-unstructured-diet** · spec: constraint diet (user_b) · B×2 — e.g. got []
- **30-unstructured-child-noodles** · behavior: a pick named like ['noodle'] · B×3 — e.g. picked ['Royal Feast', 'Le Petite Camille', 'Zhen Wei Guan', 'Cafe Orchid', 'PPQ Dungeness Island']

## Snapshot misses (replayed search)

/v1/geocode/search: 10, geocode (no match): 1, cell outside snapshot: 3966, geocode (fuzzy match): 9
