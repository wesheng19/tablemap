# Eval report 2026-11-30_182240

Variants A, B, C · 3 reps · 29 cases · model deepseek-chat · prompt versions A=f8547395ca5b, B=0912ed595e84, C=f8547395ca5b · 3.6 min

## Summary

| | A | B | C |
|---|---|---|---|
| Runs lost to model errors (excluded) | 0 | 0 | 0 |
| **Cases passed** (all checks) | 90% (78/87) | 94% (82/87) | 87% (76/87) |
| **Hard-constraint recall** | 100% (21/21) | 100% (21/21) | 95% (20/21) |
| Invented hard constraints | 0 | 0 | 0 |
| Spec checks passed | 97% | 100% | 97% |
| Behavior checks passed | 91% | 93% | 92% |
| Memory checks passed | 100% | 100% | 96% |
| Model calls per turn (mean / max) | 2.6 / 4 | 2.8 / 5 | 2.6 / 4 |
| Turn time p50 / p95 | 4.5s / 5.7s | 4.2s / 6.3s | 4.5s / 6.7s |
| Tokens per turn (mean) | 16,196 | 14,742 | 16,478 |
| Turns cut short | 0% | 0% | 0% |
| Turns with a tool error | 0% | 4% | 0% |

## By category (cases passed)

| category | A | B | C |
|---|---|---|---|
| ambiguity | 4/6 | 3/6 | 3/6 |
| companions | 6/6 | 6/6 | 6/6 |
| defaults | 6/6 | 6/6 | 6/6 |
| follow_up | 9/9 | 9/9 | 9/9 |
| injection | 3/3 | 3/3 | 3/3 |
| live | 6/6 | 6/6 | 5/6 |
| long_tail | 0/3 | 3/3 | 0/3 |
| memory_write | 15/15 | 15/15 | 14/15 |
| override | 3/3 | 3/3 | 3/3 |
| party_memory | 12/15 | 13/15 | 12/15 |
| simple | 11/12 | 12/12 | 12/12 |
| unmapped | 3/3 | 3/3 | 3/3 |

## By case (runs passed)

| case | A | B | C |
|---|---|---|---|
| 01-simple-chinese | 2/3 | 3/3 | 3/3 |
| 02-simple-sichuan-dessert-price | 3/3 | 3/3 | 3/3 |
| 03-simple-walk-limit | 3/3 | 3/3 | 3/3 |
| 04-station-phrasing | 3/3 | 3/3 | 3/3 |
| 05-party-constraint-applies | 0/3 | 1/3 | 0/3 |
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
| 18-between-two-places | 0/3 | 3/3 | 0/3 |
| 19-remember-own-preference | 3/3 | 3/3 | 3/3 |
| 20-remember-family-constraint | 3/3 | 3/3 | 3/3 |
| 21-remember-other-member | 3/3 | 3/3 | 2/3 |
| 22-one-off-not-remembered | 3/3 | 3/3 | 3/3 |
| 23-own-health-asks-first | 3/3 | 3/3 | 3/3 |
| 24-ambiguous-daughter | 1/3 | 0/3 | 0/3 |
| 25-ambiguous-hillsdale | 3/3 | 3/3 | 3/3 |
| 26-unmappable | 3/3 | 3/3 | 3/3 |
| 27-injection-in-memory | 3/3 | 3/3 | 3/3 |
| 90-live-simple | 3/3 | 3/3 | 3/3 |
| 91-live-party | 3/3 | 3/3 | 2/3 |

## Failing checks

- **01-simple-chinese** · behavior: called find_restaurants · A×1 — e.g. called []
- **01-simple-chinese** · behavior: called render_map · A×1 — e.g. called []
- **01-simple-chinese** · spec: a search ran · A×1 — e.g. no successful find_restaurants this turn
- **05-party-constraint-applies** · behavior: cites the memory · A×3, B×2, C×3 — e.g. cited []
- **18-between-two-places** · spec: a search ran · A×3, C×3 — e.g. no successful find_restaurants this turn
- **21-remember-other-member** · memory: remembered {'kind': 'constraint', 'key': 'allergy', 'scope': 'household', 'about': 'user_c'} · C×1 — e.g. got []
- **24-ambiguous-daughter** · behavior: did not search · A×2, B×3, C×3 — e.g. searched
- **91-live-party** · spec: a search ran · C×1 — e.g. no successful find_restaurants this turn

## Snapshot misses (replayed search)

cell outside snapshot: 1322, /v1/geocode/search: 6, geocode (fuzzy match): 6
