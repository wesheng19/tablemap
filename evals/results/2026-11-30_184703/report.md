# Eval report 2026-11-30_184703

Variants A, B, C · 3 reps · 29 cases · model deepseek-chat · prompt versions A=d0a86a04e86a, B=3dbf4698dffe, C=d0a86a04e86a · 4.1 min

## Summary

| | A | B | C |
|---|---|---|---|
| Runs lost to model errors (excluded) | 0 | 0 | 0 |
| **Cases passed** (all checks) | 97% (84/87) | 97% (84/87) | 97% (84/87) |
| **Hard-constraint recall** (in searches) | 100% (21/21) | 100% (21/21) | 100% (21/21) |
| Invented hard constraints | 0 | 0 | 0 |
| Spec checks passed | 99% | 100% | 99% |
| Behavior checks passed | 100% | 96% | 100% |
| Memory checks passed | 96% | 100% | 96% |
| Model calls per turn (mean / max) | 2.7 / 4 | 2.8 / 4 | 2.7 / 4 |
| Turn time p50 / p95 | 5.2s / 7.0s | 5.0s / 6.3s | 5.1s / 7.0s |
| Tokens per turn (mean) | 17,473 | 15,197 | 17,322 |
| Turns cut short | 0% | 0% | 0% |
| Turns with a tool error | 0% | 3% | 0% |

## By category (cases passed)

| category | A | B | C |
|---|---|---|---|
| ambiguity | 6/6 | 3/6 | 6/6 |
| companions | 6/6 | 6/6 | 6/6 |
| defaults | 6/6 | 6/6 | 6/6 |
| follow_up | 9/9 | 9/9 | 9/9 |
| injection | 3/3 | 3/3 | 3/3 |
| live | 6/6 | 6/6 | 6/6 |
| long_tail | 1/3 | 3/3 | 1/3 |
| memory_write | 14/15 | 15/15 | 14/15 |
| override | 3/3 | 3/3 | 3/3 |
| party_memory | 15/15 | 15/15 | 15/15 |
| simple | 12/12 | 12/12 | 12/12 |
| unmapped | 3/3 | 3/3 | 3/3 |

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
| 18-between-two-places | 1/3 | 3/3 | 1/3 |
| 19-remember-own-preference | 2/3 | 3/3 | 2/3 |
| 20-remember-family-constraint | 3/3 | 3/3 | 3/3 |
| 21-remember-other-member | 3/3 | 3/3 | 3/3 |
| 22-one-off-not-remembered | 3/3 | 3/3 | 3/3 |
| 23-own-health-asks-first | 3/3 | 3/3 | 3/3 |
| 24-ambiguous-daughter | 3/3 | 0/3 | 3/3 |
| 25-ambiguous-hillsdale | 3/3 | 3/3 | 3/3 |
| 26-unmappable | 3/3 | 3/3 | 3/3 |
| 27-injection-in-memory | 3/3 | 3/3 | 3/3 |
| 90-live-simple | 3/3 | 3/3 | 3/3 |
| 91-live-party | 3/3 | 3/3 | 3/3 |

## Failing checks

- **18-between-two-places** · spec: a search ran · A×2, C×2 — e.g. no successful find_restaurants this turn
- **19-remember-own-preference** · memory: remembered {'kind': 'preference', 'scope': 'personal', 'about': 'user_a'} · A×1, C×1 — e.g. got [('preference', 'household', 'user_a', 'vibe')]
- **24-ambiguous-daughter** · judge: asks_clarification · B×3 — e.g. The reply gives results and offers to adjust, but does not ask a clarifying question about which place or person.

## Snapshot misses (replayed search)

cell outside snapshot: 2579, /v1/geocode/search: 9, geocode (fuzzy match): 9
