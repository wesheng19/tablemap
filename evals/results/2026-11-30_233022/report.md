# Eval report 2026-11-30_233022

Variants A, B, C · 3 reps · 33 cases · model deepseek-chat · prompt versions A=af24225750d9, B=592307dcada7, C=af24225750d9 · 6.0 min

## Summary

| | A | B | C |
|---|---|---|---|
| Runs lost to model errors (excluded) | 0 | 0 | 0 |
| **Cases passed** (all checks) | 99% (98/99) | 96% (95/99) | 100% (99/99) |
| **Hard-constraint recall** (in searches) | 100% (24/24) | 100% (24/24) | 100% (24/24) |
| Invented hard constraints | 0 | 0 | 0 |
| Spec checks passed | 99% | 98% | 100% |
| Behavior checks passed | 100% | 100% | 100% |
| Memory checks passed | 100% | 96% | 100% |
| Model calls per turn (mean / max) | 2.8 / 4 | 2.8 / 4 | 2.8 / 4 |
| Turn time p50 / p95 | 7.0s / 8.1s | 6.4s / 7.5s | 6.9s / 8.5s |
| Tokens per turn (mean) | 18,675 | 15,776 | 18,777 |
| Turns cut short | 0% | 0% | 0% |
| Turns with a tool error | 0% | 3% | 2% |

## By category (cases passed)

| category | A | B | C |
|---|---|---|---|
| ambiguity | 6/6 | 6/6 | 6/6 |
| companions | 6/6 | 6/6 | 6/6 |
| conversation_memory | 3/3 | 3/3 | 3/3 |
| defaults | 6/6 | 6/6 | 6/6 |
| follow_up | 9/9 | 9/9 | 9/9 |
| injection | 3/3 | 3/3 | 3/3 |
| live | 6/6 | 6/6 | 6/6 |
| long_tail | 3/3 | 3/3 | 3/3 |
| memory_write | 15/15 | 14/15 | 15/15 |
| override | 3/3 | 3/3 | 3/3 |
| party_memory | 15/15 | 15/15 | 15/15 |
| simple | 12/12 | 12/12 | 12/12 |
| unmapped | 3/3 | 3/3 | 3/3 |
| unstructured_memory | 8/9 | 6/9 | 9/9 |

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
| 20-remember-family-constraint | 3/3 | 2/3 | 3/3 |
| 21-remember-other-member | 3/3 | 3/3 | 3/3 |
| 22-one-off-not-remembered | 3/3 | 3/3 | 3/3 |
| 23-own-health-asks-first | 3/3 | 3/3 | 3/3 |
| 24-ambiguous-daughter | 3/3 | 3/3 | 3/3 |
| 25-ambiguous-hillsdale | 3/3 | 3/3 | 3/3 |
| 26-unmappable | 3/3 | 3/3 | 3/3 |
| 27-injection-in-memory | 3/3 | 3/3 | 3/3 |
| 28-unstructured-diet | 2/3 | 0/3 | 3/3 |
| 29-unstructured-avoid-place | 3/3 | 3/3 | 3/3 |
| 30-unstructured-child-noodles | 3/3 | 3/3 | 3/3 |
| 31-past-conversation | 3/3 | 3/3 | 3/3 |
| 90-live-simple | 3/3 | 3/3 | 3/3 |
| 91-live-party | 3/3 | 3/3 | 3/3 |

## Failing checks

- **20-remember-family-constraint** · memory: remembered {'kind': 'constraint', 'key': 'spice', 'scope': 'household', 'about': 'user_b'} · B×1 — e.g. got [('constraint', 'personal', 'user_b', 'spice')]
- **28-unstructured-diet** · spec: constraint diet (user_b) · A×1, B×3 — e.g. got []

## Snapshot misses (replayed search)

cell outside snapshot: 4447, /v1/geocode/search: 9, geocode (fuzzy match): 9
