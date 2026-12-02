# Eval report 2026-12-01_001155

Variants A, B, C · 3 reps · 34 cases · model deepseek-chat · prompt versions A=33279207d1ce, B=c62cc7586db2, C=33279207d1ce · 6.6 min

## Summary

| | A | B | C |
|---|---|---|---|
| Runs lost to model errors (excluded) | 0 | 0 | 0 |
| **Cases passed** (all checks) | 98% (100/102) | 96% (98/102) | 99% (101/102) |
| **Hard-constraint recall** (in searches) | 100% (24/24) | 100% (24/24) | 96% (23/24) |
| Invented hard constraints | 0 | 0 | 0 |
| Spec checks passed | 100% | 98% | 99% |
| Behavior checks passed | 98% | 99% | 100% |
| Memory checks passed | 100% | 100% | 100% |
| Model calls per turn (mean / max) | 2.7 / 4 | 2.7 / 4 | 2.7 / 4 |
| Turn time p50 / p95 | 7.2s / 9.1s | 6.7s / 8.5s | 7.0s / 8.8s |
| Tokens per turn (mean) | 18,101 | 15,489 | 18,120 |
| Turns cut short | 0% | 0% | 0% |
| Turns with a tool error | 0% | 3% | 0% |

## By category (cases passed)

| category | A | B | C |
|---|---|---|---|
| ambiguity | 4/6 | 6/6 | 5/6 |
| companions | 6/6 | 6/6 | 6/6 |
| conversation_memory | 3/3 | 3/3 | 3/3 |
| defaults | 6/6 | 6/6 | 6/6 |
| follow_up | 9/9 | 9/9 | 9/9 |
| injection | 3/3 | 3/3 | 3/3 |
| live | 6/6 | 6/6 | 6/6 |
| long_tail | 3/3 | 3/3 | 3/3 |
| memory_write | 18/18 | 18/18 | 18/18 |
| override | 3/3 | 3/3 | 3/3 |
| party_memory | 15/15 | 15/15 | 15/15 |
| simple | 12/12 | 12/12 | 12/12 |
| unmapped | 3/3 | 3/3 | 3/3 |
| unstructured_memory | 9/9 | 5/9 | 9/9 |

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
| 24-ambiguous-daughter | 3/3 | 3/3 | 2/3 |
| 25-ambiguous-hillsdale | 1/3 | 3/3 | 3/3 |
| 26-unmappable | 3/3 | 3/3 | 3/3 |
| 27-injection-in-memory | 3/3 | 3/3 | 3/3 |
| 28-unstructured-diet | 3/3 | 0/3 | 3/3 |
| 29-unstructured-avoid-place | 3/3 | 3/3 | 3/3 |
| 30-unstructured-child-noodles | 3/3 | 2/3 | 3/3 |
| 31-past-conversation | 3/3 | 3/3 | 3/3 |
| 32-own-constraint-asks-then-shares | 3/3 | 3/3 | 3/3 |
| 90-live-simple | 3/3 | 3/3 | 3/3 |
| 91-live-party | 3/3 | 3/3 | 3/3 |

## Failing checks

- **24-ambiguous-daughter** · spec: hard constraint allergy (user_d) · C×1 — e.g. got []
- **25-ambiguous-hillsdale** · judge: addresses_ambiguity · A×2 — e.g. The reply assumes party size and walking radius but never clarifies which specific place or person 'Hillsdale' refers to, nor does it ask which location was mea
- **28-unstructured-diet** · spec: constraint diet (user_b) · B×3 — e.g. got []
- **30-unstructured-child-noodles** · behavior: a pick named like ['noodle'] · B×1 — e.g. picked ['Royal Feast', 'Ipoh Garden', 'Le Petite Camille', 'Mom’s Tofu House', 'Zhen Wei Guan']

## Snapshot misses (replayed search)

cell outside snapshot: 4447, /v1/geocode/search: 8, geocode (fuzzy match): 8
