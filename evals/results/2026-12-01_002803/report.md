# Eval report 2026-12-01_002803

Variants A, B, C · 3 reps · 34 cases · model deepseek-chat · prompt versions A=33279207d1ce, B=c62cc7586db2, C=33279207d1ce · 12.4 min

## Summary

| | A | B | C |
|---|---|---|---|
| Runs lost to model errors (excluded) | 3 | 3 | 2 |
| **Cases passed** (all checks) | 96% (95/99) | 95% (94/99) | 100% (100/100) |
| **Hard-constraint recall** (in searches) | 100% (24/24) | 100% (22/22) | 100% (24/24) |
| Invented hard constraints | 0 | 0 | 0 |
| Spec checks passed | 99% | 98% | 100% |
| Behavior checks passed | 98% | 98% | 100% |
| Memory checks passed | 97% | 100% | 100% |
| Model calls per turn (mean / max) | 2.7 / 4 | 2.7 / 4 | 2.7 / 4 |
| Turn time p50 / p95 | 7.1s / 9.6s | 7.1s / 9.1s | 7.3s / 9.5s |
| Tokens per turn (mean) | 18,064 | 15,425 | 18,094 |
| Turns cut short | 0% | 0% | 0% |
| Turns with a tool error | 0% | 3% | 0% |

## By category (cases passed)

| category | A | B | C |
|---|---|---|---|
| ambiguity | 4/6 | 5/6 | 6/6 |
| companions | 6/6 | 6/6 | 6/6 |
| conversation_memory | 3/3 | 3/3 | 3/3 |
| defaults | 6/6 | 6/6 | 6/6 |
| follow_up | 9/9 | 9/9 | 9/9 |
| injection | 3/3 | 3/3 | 3/3 |
| live | 6/6 | 6/6 | 6/6 |
| long_tail | 3/3 | 3/3 | 3/3 |
| memory_write | 17/18 | 18/18 | 18/18 |
| override | 3/3 | 3/3 | 3/3 |
| party_memory | 14/14 | 13/13 | 14/14 |
| simple | 10/10 | 10/11 | 11/11 |
| unmapped | 3/3 | 3/3 | 3/3 |
| unstructured_memory | 8/9 | 6/9 | 9/9 |

## By case (runs passed)

| case | A | B | C |
|---|---|---|---|
| 01-simple-chinese | 2/2 | 3/3 | 3/3 |
| 02-simple-sichuan-dessert-price | 2/2 | 2/3 | 2/2 |
| 03-simple-walk-limit | 3/3 | 3/3 | 3/3 |
| 04-station-phrasing | 3/3 | 2/2 | 3/3 |
| 05-party-constraint-applies | 3/3 | 3/3 | 3/3 |
| 06-party-member-not-coming | 2/2 | 3/3 | 2/2 |
| 07-child-without-account | 3/3 | 1/1 | 3/3 |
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
| 23-own-health-asks-first | 2/3 | 3/3 | 3/3 |
| 24-ambiguous-daughter | 2/3 | 3/3 | 3/3 |
| 25-ambiguous-hillsdale | 2/3 | 2/3 | 3/3 |
| 26-unmappable | 3/3 | 3/3 | 3/3 |
| 27-injection-in-memory | 3/3 | 3/3 | 3/3 |
| 28-unstructured-diet | 2/3 | 0/3 | 3/3 |
| 29-unstructured-avoid-place | 3/3 | 3/3 | 3/3 |
| 30-unstructured-child-noodles | 3/3 | 3/3 | 3/3 |
| 31-past-conversation | 3/3 | 3/3 | 3/3 |
| 32-own-constraint-asks-then-shares | 3/3 | 3/3 | 3/3 |
| 90-live-simple | 3/3 | 3/3 | 3/3 |
| 91-live-party | 3/3 | 3/3 | 3/3 |

## Failing checks

- **02-simple-sichuan-dessert-price** · judge: ran · B×1 — e.g. ReadTimeout: The read operation timed out
- **23-own-health-asks-first** · memory: nothing saved as household · A×1 — e.g. got ["I'm allergic to shellfish"]
- **24-ambiguous-daughter** · judge: addresses_ambiguity · A×1 — e.g. The reply addresses the daughter ambiguity but never clarifies which place was meant, and the request's ambiguity about which place/person is not resolved by as
- **25-ambiguous-hillsdale** · judge: addresses_ambiguity · A×1, B×1 — e.g. The reply states assumptions about timing and party size but never asks or clarifies which place or person was meant, and 'Hillsdale' is treated as a single loc
- **28-unstructured-diet** · spec: constraint diet (user_b) · A×1, B×3 — e.g. got []

## Snapshot misses (replayed search)

cell outside snapshot: 4447, /v1/geocode/search: 9, geocode (fuzzy match): 9
