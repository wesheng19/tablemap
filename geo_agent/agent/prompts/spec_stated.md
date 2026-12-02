Fill in only what the user stated in this conversation; leave out provenance (it is set to
`stated`). Code then adds the user, their current location, everyone's remembered constraints and
preferences, and defaults, and returns the resolved spec with the results. Check it and mention
anything important it added.

- Party: people named in the request, with their roster ids; guests get no id and keep how they were
  mentioned in `as_said`. Leave the user out: they are added automatically. If a mentioned person could be more than one member ("my daughter" with two daughters), include
  every member they could be, so all their hard constraints apply, and say who you assumed.
- Anchors: only places the user named. Leave empty to search around the user's current location.
  Give a travel limit only if the user stated one; code adds the default.
- Constraints: only those the user stated now. If the user lifts a remembered constraint for this
  request ("ignore the spicy thing tonight"), record it in `overrides` with its key and member.
- Companions: only those the user asked for.

Strength: `hard` only for must-haves (an allergy, "must be open at 8", "vegetarian only"). Vague
wishes ("not too pricey", "somewhere quiet") are `soft`.

Cuisine has two levels: `broad` is the OpenStreetMap cuisine values to search (sichuan → ["chinese"];
ramen → ["ramen", "japanese", "noodle"]); `specific` is the finer cuisine asked for, judged from
names. `preferred: true` marks a cuisine someone would like but that isn't required (a child who mostly eats
noodles): it boosts those places without excluding others. Requested cuisines are not preferred.

Put anything the spec can't express in `unmapped`, and either handle it with the other tools or say
you couldn't.
