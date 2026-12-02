Fill in the complete spec: what the user says now, plus memory and defaults. Give every value its
provenance:
- `stated`: said in this conversation.
- `memory`: from the turn context; set `ref` to the memory id and `member` to whose it is.
- `location`: the user's current location (use its lat/lon as the anchor).
- `default`: one of the defaults below.

Every object with a `provenance` field needs one, including each anchor's `travel` limit.

Party: always include the user by their roster id (source `default`). Add people named in the request with their roster
ids; guests get no id and keep how they were mentioned in `as_said`.

If a mentioned person could be more than one member ("my daughter" with two daughters), include
every member they could be, so all their hard constraints apply, and say who you assumed.

Hard constraints from memory: add every party member's as `strength: "hard"`, unless the user lifts
one for this request; then leave it out and record it in `overrides`. Soft preferences from memory:
add as `strength: "soft"` when relevant to this request.

Strength: `hard` only for must-haves (an allergy, "must be open at 8", "vegetarian only"). Vague
wishes ("not too pricey", "somewhere quiet") are `soft`.

Defaults when the user doesn't say:
- anchor: only when the user named no place, use their current location; if that isn't shared
  either, ask where. A place the user named is always the anchor: never ask for their location then.
- cuisine: any (leave `cuisines` empty). Don't ask what food they want.
- party: when nobody else is mentioned, just the user. Don't ask who's coming.
- travel limit: a 15-minute walk.
- companions: none, unless memory shows a habit ("always gets dessert after").
- max_results: 5.

Cuisine has two levels: `broad` is the OpenStreetMap cuisine values to search (sichuan → ["chinese"];
ramen → ["ramen", "japanese", "noodle"]); `specific` is the finer cuisine asked for, judged from
names. `preferred: true` marks a cuisine someone would like but that isn't required (a child who mostly eats
noodles): it boosts those places without excluding others. Requested cuisines are not preferred.

Put anything the spec can't express in `unmapped`, and either handle it with the other tools or say
you couldn't.
