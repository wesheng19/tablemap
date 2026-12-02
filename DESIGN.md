# Mini geospatial agent: design (v1, 2026-11-24)

Built component by component from first principles.

Order: 0 Job → 1 Tools → 2 Context → 3 Loop → 4 Output → 5 System prompt → 6 Model.
Cross-cutting (end): identity and scope, guardrails, observability and evals.

---

## 0. The job

### Input
A natural-language request from a known user who belongs to a household. A request combines any of:

- **Attribute constraints** on the restaurant: cuisine, price, open hours, dietary needs, vibe.
- **Anchor + travel limit**: one or more places, and a limit (walk/drive minutes or distance).
- **Companion places**: zero or more `category + proximity limit` ("dessert within a 5-min walk").
- **Party**: who is coming ("with my wife and daughter"). Defaults to just the user.

### Output
An interactive map with:

- ranked restaurants
- the reachable area around the anchor
- companion places, each linked to its restaurant
- a one-line reason for each pick, citing any memory used
- a "here's what I understood" summary of the request, showing where each value came from

### Defaults when the user leaves something out

Rule: **every value carries its source** (`stated` / `memory` / `location` / `default`) and the
"what I understood" summary shows it, so a wrong default is one click or one sentence to fix.

| Missing | Default, in priority order |
|---|---|
| Anchor | user's current location (browser geolocation, if allowed) → remembered home / usual area → ask |
| Travel limit | learned habit ("usually walks 10 min") → 15-min walk, widened to a 10-min drive if too few results (and say so) |
| Attribute constraints | learned preferences of the party (see precedence below) |
| Companion category or details | request names a companion but leaves details open ("something after"): learned category habits first, then closest (top-rated is not possible: no ratings with the free provider, see section 1) |
| Companion not mentioned at all | none, unless memory shows a habit ("always gets dessert after"), then add it and label it |

**Precedence for constraints:**

- **Learned hard constraints** (allergies, "can't handle spicy") apply even when the user states other
  constraints. They are not defaults. Only an explicit override in the request lifts one ("my
  daughter isn't coming", "ignore the spicy thing tonight").
- **Learned soft preferences** fill gaps and boost ranking. What the user says now overrides them.

### Scope decisions
1. **Follow-ups in a session: yes.** "Anything closer to the station?" refines the previous result.
   Needs working state (component 2) and long-tail tools (component 1).
2. **Learning signals: what users say + what they do.** Do = "pick this", thumbs up/down on the map.
3. **Sharing: infer-and-show.** Private by default. Group statements ("we", "my family") or facts
   about another member go to the household, shown with a "shared with family" chip that can be undone.

### Out of scope
- booking or reservations
- email verification, password reset, sign-in with outside providers (username + password only)
- coverage beyond the Bay Area Peninsula

---

## 1. Tools

Actions grouped by phase. For each: **who triggers it** (model = a tool it chooses to call;
harness = the loop always does it; inside = a step in another action's code, invisible to the
model) and **what sits behind it**.

### Phase A: gather inputs

| # | Action | Triggered by | Behind it |
|---|---|---|---|
| 0 | Load the household roster: members, names, relations, who is a user | Harness, start of every turn | Local SQLite (with accounts), not Supermemory |
| 1 | Recall memory, in parallel: **list** hard constraints by metadata (personal + household), profile (personal), **search** soft preferences with the request text (personal + household) | Harness, start of every turn | Supermemory API (see section 2) |
| 2 | Get the user's current location | Harness, sent with each request | Browser geolocation (if allowed) |

Also available without an action: the request text, session history (component 2), the system prompt.

### Phase B: build the spec

| # | Action | Triggered by | Behind it |
|---|---|---|---|
| 3 | Turn the inputs into a resolved spec | When the model decides a search is needed | **Open: depends on the variant below** |

**Fixed interface, implementation open**, so variants can be swapped and compared on the same requests:

- **In:** request text, session history, recalled memory, current location, household roster.
  Mentions of people ("my wife", "Mei") are resolved to roster ids here; the party is part of the output.
- **Out:** `ResolvedSpec`: every value tagged with its source (`stated` / `memory` / `location` /
  `default`), plus `unmapped` (what couldn't be expressed) and `overrides` ("ignore the spicy thing tonight").

| Variant | How | Pros | Cons |
|---|---|---|---|
| **A. All-LLM** | Model gets all inputs, outputs the resolved spec directly | Simplest; handles fuzzy memories | A hard constraint can be dropped; varies run to run |
| **B. LLM parses, code merges** | Model outputs only the stated spec; code adds memory, location, defaults by precedence rules | Hard constraints guaranteed; testable | Needs structured memory; fuzzy preferences need separate handling |
| **C. All-LLM + code check** | As A, then code checks every recalled hard constraint for the party is present; re-adds and flags any missing | Most of A's flexibility with B's guarantee on hard constraints | Still needs hard constraints stored with structure |

Reading the request text always needs a model; "all-code" is only possible for the merge. B is the
most code this step can have.

### Phase C: act

| # | Action | Triggered by | Behind it |
|---|---|---|---|
| 4 | `find_restaurants(resolved_spec)`: the common path | Model (tool) | Code pipeline, steps 4a–4f |
| 4a | Geocode the anchor | Inside 4 | Geoapify Geocoding (cached) |
| 4b | Compute the reachable area | Inside 4 | Geoapify Isoline (cached); radius + haversine fallback |
| 4c | Get all food places (restaurants **and** companion categories) in the area | Inside 4 | Area cache with TTL; Geoapify Places only for missing or expired cells |
| 4d | Filter on cuisine and hard constraints | Inside 4 | Code over place attributes (OSM tags); unverifiable constraint = `unknown`, never a silent pass |
| 4e | Match companion places to each candidate | Inside 4 | Code: local spatial join on the 4c places (no extra calls) |
| 4f | Score candidates | Inside 4 | Code |
| 5 | `geocode(query)`: long tail | Model (tool) | Geoapify Geocoding |
| 6 | `search_places(category, area, filters)`: long tail | Model (tool) | Area cache, then Geoapify Places |
| 7 | `travel_time(origins, destinations, mode)`: long tail | Model (tool) | Geoapify Route Matrix |
| 8 | `place_details(place_id)`: long tail | Model (tool) | Geoapify Place Details (OSM tags) |

### Phase D: output

| # | Action | Triggered by | Behind it |
|---|---|---|---|
| 9 | `render_map(picks, reasons)` | Model (tool) | Code: builds the map payload, pushes to UI |

### Phase E: learn

| # | Action | Triggered by | Behind it |
|---|---|---|---|
| 10 | `remember(fact, scope, about_member, kind)` | Model (tool) | Goes into working state at once; written to Supermemory at end of turn (hard constraints as structured documents, see section 2) |
| 11 | Ingest the conversation | Harness, end of turn, async | Supermemory API (personal namespace) |
| 12 | Record clicks: "pick this", thumbs up/down | Harness, on UI event | Supermemory API (personal namespace) |
| 13 | Undo a share ("shared with family" chip) | Harness, on UI event | Supermemory API (delete from household by our document id) |

Notes:
- **Follow-ups that fit the spec re-run steps 3–4** with a changed spec ("closer" = tighter travel
  limit). Tools 5–8 are only for what the spec can't express.
- **Model-only work, no action:** ranking the returned candidates, writing the reason lines,
  replying in chat, asking a clarifying question.
- **Why recall is a harness step:** hard constraints must be available every turn, never depending
  on the model choosing to look them up.
- **Variants B and C need structured memory:** hard constraints are stored as structured Supermemory
  documents (section 2, D), so code can merge or check them.
- **Household roster (identity):** memory facts are tagged `member: <roster id>`, so people must
  resolve to the same ids when reading (step 3) and writing (`remember`).
  - Kept structured and local (SQLite, with accounts), not in Supermemory: constraints hang on identity, and fuzzy
    search must never mix up who is allergic to what.
  - Relations are per speaker: "my wife" from user_a = user_b; "our daughter" = user_c for both.
  - Members are not necessarily users: a child without an account is a member with an id.
  - Unknown household member mentioned ("my son is vegetarian"): create a member and show it
    (infer-and-show, like the "shared with family" chip).
  - People outside the household ("my friend Sam"): guest in the party, no id, no memory.
  - Ambiguous mention (two daughters): ask.
- **Data provider: Geoapify free plan** (Tuvian provides no keys). Chosen as the free option with
  the most features: geocoding, places, place details, isolines (isochrones), route matrix and map
  tiles behind one key; no credit card; 3,000 credits/day, 5 requests/s. Data is OpenStreetMap.
  Free-plan limit: isochrones up to 15 min. Fallback if needed: keyless Nominatim / Overpass.
- **Trade-off of going free: no ratings or popularity, little price data.** OSM doesn't have them.
  Ranking uses distance/travel time, companion matches and memory instead; "not too pricey" works
  only where a place has price info. With a paid key, Google Places (Enterprise fields) would add
  ratings, price level and better hours.
- **Sparse tags** (`cuisine`, `diet:*`, `opening_hours`): a hard constraint that can't be checked is
  marked `unknown` and shown as such, never silently passed.
- **Area cache with TTL** (food places rarely change):
  - Unit: fixed grid cells (e.g. geohash-6, about 1.2 km x 0.6 km) covering the area's bounding box.
  - A missing or expired cell triggers one Places request for **all** food categories
    (restaurants, cafes, dessert, ice cream, bubble tea, bakeries), not just the requested cuisine.
    Cuisine and constraint filtering happen locally, so a different request in the same area costs
    no calls.
  - TTL: about 7 days for places; about 30 days for geocodes and isochrones (keyed by rounded
    anchor + mode + minutes).
  - Store: SQLite, so the cache survives restarts.
  - Places returns at most 500 results per request: page through, or split a dense cell.

### Probe findings (2026-11-24, `scripts/probe_geoapify.py`, Millbrae Caltrain, 15-min walk)

| Check | Result | Design consequence |
|---|---|---|
| Geocode "Millbrae Caltrain Station" | Top hit = Millbrae **city centroid** (~1.2 km off); the station came 3rd with confidence 0 | 4a can't trust the top hit for landmarks: prefer amenity/building results, try a Places name search, show the anchor on the map and in "what I understood", ask when confidence is low |
| Isochrone | Works (MultiPolygon, ~1.7 km²) | 4b as designed |
| Food places in the area | 67 total, 47 restaurants/fast food; far below the 500 limit | One request per area is plenty in suburbs; the cache is cheap |
| `cuisine` tag | 96% coverage, but only broad values: 16 × `chinese`, **0 × `sichuan`/`hunan`** | Regional cuisine exists only in names ("Easterly Hunan Cuisine", "Laka Spicy", "Lanzhou Hand Pulled Noodles"). 4d needs two levels: code filters the broad tag, an LLM step judges the specific cuisine from name + tags and labels it "likely" |
| Spiciness | No tag | "Can't handle spicy" can only be judged by the LLM from name + cuisine, labeled "likely" |
| `opening_hours` | 64% | "Open now" works for about two thirds; the rest are `unknown` |
| `diet:*` | 0% | "Vegetarian options" etc. can't be verified: always `unknown` here |
| Price tags | 0% | "Not too pricey" can't be checked; at most an LLM guess (e.g. chains), labeled as a guess |
| Companion places | ~10 (bubble tea 2, bakery/pastry 4, ice cream 1, dessert 1, confectionery 1) | Enough for the local spatial join |
| Places query with `leisure.park` added to the categories | Returns far fewer places (20 → 1 in a test cell) | Cache fetch is food only; park companions are "not supported yet" until they get their own fetch |

## 2. Context

What the model sees each turn. The harness assembles all of it; the model only reads it.

| # | Piece | Source | Lifetime | Where in the prompt |
|---|---|---|---|---|
| 1 | System prompt: role, rules, spec vocabulary | Code (component 5) | Fixed | System prompt |
| 2 | Tool definitions | Code (section 1) | Fixed | Tool list |
| 3 | Household roster | Local file | Long-term (rarely changes) | System prompt |
| 4 | Current time | Harness | Per turn | Turn context block |
| 5 | Location label ("near Millbrae Caltrain") | Harness (step 2) | Per turn | Turn context block |
| 6 | Recalled memory | Supermemory (step 1) | Long-term | Turn context block |
| 7 | Working state | Session | This session | Turn context block |
| 8 | Transcript | Session | This session | Messages |

### A. Three tiers: long-term memory, working state, transcript

| Tier | Holds | Lifetime | Written by |
|---|---|---|---|
| **Long-term memory** | What `remember` writes, clicks, saved conversations | Across sessions | `remember` + harness (steps 10–12) → Supermemory |
| **Working state** | The current task, structured: current spec, picks on the map (rank, name, id), facts remembered this session | This session | Harness, after each tool call |
| **Transcript** | The raw conversation: messages, tool calls, tool results | This session | Grows on its own |

- Working state = **what the task is now**; follow-ups edit it ("closer" tightens `state.spec`).
- Transcript = **how we got here**: wording, unanswered questions, "not that one". Kept trimmed:
  last few turns in full, older tool results shrunk to one-line summaries.
- **Write timing and the ingestion lag:**
  - `remember` puts the fact into working state at once; the harness writes that turn's facts to
    Supermemory **at the end of each turn**, in the background. Not at session end: a web app has
    no reliable session end, and other members' sessions need shared facts soon.
  - **This session reads its own facts from working state, never from Supermemory**, so the
    processing lag (memory extraction can take minutes) never matters here. Other sessions get
    them from Supermemory once processed.

### B. Recall everything in the household, then filter

Recall runs at the start of the turn, before the request is parsed, so the party isn't known yet.
Households are small, so recall loads **all** household members' hard constraints; the build-spec
step (3) keeps only the party's. Soft-preference search uses the raw request text as its query,
so it needs no parsing either. No second recall, no extra round trip.

Recall = 4 Supermemory calls in parallel:
1. list hard constraints, household namespace (metadata filter)
2. list hard constraints, personal namespace (metadata filter)
3. profile, personal namespace
4. search with the request text, personal + household (2 calls, merged)

### C. Fixed pieces in the system prompt, per-turn pieces in one block

- Fixed (system prompt, tools, roster): identical every turn, so the provider can cache them.
- Per-turn (time, location, recalled memory, working state): one labeled **turn context block**
  added just before the user's message.
- Recalled memory is marked as **data, not instructions**: anyone in the household can write to it.

### Time zones

Prototype: one fixed zone, `America/Los_Angeles` (`LOCAL_TZ`), correct because user, anchors and
restaurants are all in the Bay Area. Path to multiple regions, since two jobs need different zones:

| Use | Zone | Source |
|---|---|---|
| "Now", "tonight", "in an hour" | The **user's** | Browser (`Intl.DateTimeFormat().resolvedOptions().timeZone`), sent with each request like location |
| Opening hours; times tied to a place ("dinner at 7 in Tokyo") | The **place's** | Geoapify geocode results include the time zone; store `open_at` with it |

### D. Where memory lives in Supermemory

Supermemory stores three levels (v5 API, `/ns/{namespace}/...`):

| Level | What it is | Deterministic? |
|---|---|---|
| Document | What we send, kept as text, with **our metadata** and **our own id** | Yes: `POST /ns/{ns}/list/documents` with a metadata `filter` |
| Memories | Facts its model extracts automatically, no schema; newer facts can supersede older | No: semantic search |
| Profile | Auto-maintained summary per namespace (static + dynamic) | No |

**Decision: hard constraints are structured documents, read by metadata list, never by search.**

- One document per constraint:
  - id: `constraint:<member>:<key>` (e.g. `constraint:user_b:spice`)
  - metadata: `{kind: "constraint", member, key, value, strength: "hard"}`
  - content: the original sentence ("I can't handle spicy food")
- Fixed id: saying it again updates the same document (PATCH), no duplicates; "undo share" and
  "forget" are a delete by id (deletes derived memories too).
- Supermemory still extracts a memory from it, so it also shows up in profiles and search.
- **Soft information** (preferences, conversations, clicks) relies on extracted memories, profile
  and search: what they're good at.
- Only the roster stays local (section 1 notes).

**Exception to "private by default":** a must-have about yourself (an allergy, a diet, "I can't
handle spicy food") is useless for group plans if it stays private. Unless the user already said
it's for the group ("keep it in mind for family dinners"), the agent asks once: "Share this with
your family so group plans respect it?" instead of inferring. (First only for health facts;
widened on 2026-12-01 after a demo rehearsal where "I can't handle spicy food" was silently kept
private, so the family's dinner search couldn't see it. Eval case 32.)

**Probe findings (2026-11-24, `scripts/probe_supermemory.py`):**

| Check | Result | Consequence |
|---|---|---|
| Auth, ids | `Authorization: Bearer`; our ids with `:` accepted | Ids as designed |
| Listed while processing? | **Yes**: listed by metadata filter ~1 s after the write, while `queued` (content `null` until done, metadata present) | A newly shared hard constraint reaches other sessions in about a second. Keep the value in metadata, not only in content |
| Document processing | `done` after ~10 s | |
| Search | Works on chunks ~10 s after the write; chunk results carry our document metadata | Soft preferences searchable within seconds; search can be filtered by `member` |
| Memory extraction ("dreaming", default mode) | Still not finished after 3 min on a fresh namespace; 0 memories, empty profile | **Profile and extracted memories lag by minutes or more.** Don't rely on them for anything said recently; they are a bonus for older history. Option: `dreaming: "instant"` (extra cost) |
| Update / delete by our id | PATCH and DELETE work | Dedupe and "undo share" as designed |

Free tier: $5 credit/month, 500 requests/min. Plenty for the prototype.

## 3. Loop

How one turn runs, from the user's message to the reply, and when it stops.

```
user message (+ location)
│
├─ Phase A, harness, in parallel: recall memory · label location
├─ assemble: system prompt + fixed context + trimmed transcript
│            + turn context block + user message
│
├─ model ↔ tools, repeated:
│     model call → tool calls → harness executes (in parallel when independent)
│                → results appended → next model call
│     common path: find_restaurants → render_map → final reply
│
├─ turn ends: the model replies with plain text and no tool calls
│     harness sends the reply (+ the map, if render_map ran) to the UI
│
└─ after replying, in the background: end_turn (write facts, save conversation)
```

### A. Build-spec runs inside the `find_restaurants` executor

- The model calls `find_restaurants` with what the variant expects (full spec in A and C, stated
  spec in B). The executor calls `build_spec(variant, ...)`, then the search. The loop is identical
  for all three variants, which keeps the comparison fair.
- `build_spec` is its own function: testable and traceable apart from the search. The tool is only
  the boundary the model sees.
- **Trace record per `find_restaurants` call:** `variant`, `model_args`, `resolved_spec`,
  `spec_diff` (what code added or changed, with sources; in C, hard constraints the model dropped),
  `find_stats`, `timings`. `spec_diff` is the key metric for the A/B/C comparison.
- Traces: one JSON line per step per session in `data/traces/` (gitignored): recall, each model
  call, each tool call. The evals read them back.

### B. A turn ends with a plain text reply

- The turn ends when the model replies with text and no tool calls. `render_map` is an ordinary
  tool: its result goes back to the model, which then writes the reply.
- Uniform: every turn ends the same way, whether it searched, asked a clarifying question
  ("which Hillsdale?") or answered about the current picks. Costs one extra model call on search
  turns.

### C. Limits: start here, decide after experimenting

- Starting values: **at most 6 model calls and about 45 s per turn**; stop if the model repeats
  the same tool call with the same arguments.
- On a limit: render the last successful search with code-written reasons and say the turn was cut short.
- **[DECIDE] after experiments:** the real numbers depend on how capable the model is. Revisit in
  section 6 (model).

### D. Errors

- A failing tool returns the error to the model as the tool result, so it can recover (geocode
  failed → ask the user).
- The model API failing: one retry, then an error message to the user.
- Memory unavailable: a warning in the turn context (section 2).

### E. Only the harness changes the working state

The model responds to what the harness gives it; the harness changes the state, from tool results:

- `state.spec` after a successful `find_restaurants` (the resolved spec, not the model's arguments)
- `state.picks` after `render_map`
- `state.facts` after `remember`

So the state always reflects what actually ran.

### Implementation notes (build step 2)

- The model sends a looser `SpecInput` (party and anchors may be empty); `build_spec` returns the
  strict `ResolvedSpec`. Variant B's tool schema has no provenance and an optional travel limit.
- `find_restaurants` results use short place ids (`r1`, `r2`, …) to save tokens and avoid copy
  errors; the harness maps them back for `render_map` and `place_details`.
- Default variant: C (`AGENT_VARIANT` in `.env`), pending the A/B/C comparison.
- First live runs (DeepSeek): 2–4 model calls and 4–9 s per turn; ~90% of input tokens served from
  DeepSeek's prompt cache.

### F. Progress events now, streaming UI later

- The loop emits progress events as it goes ("Recalling family preferences…", "Searching near
  Millbrae Caltrain…", "Choosing picks…").
- The UI streams them (server-sent events) when the chat panel is built.

## 4. Output

What the user gets each turn:

| Output | When | Source |
|---|---|---|
| Chat reply | Every turn | The model's final text |
| Map update: picks, area, companions, "what I understood", excluded | Only when `render_map` ran this turn; otherwise the map stays | `MapPayload` |
| Memory chips: "Shared with family · Undo", "Remembered" | When `remember` ran this turn | Harness, from the facts written |
| Progress steps | While the turn runs | Loop events (streaming UI later) |
| Feedback row | End of a turn that put results on the map | UI → harness → feedback fact (no model) |

### A. `render_map` takes structured reasons with memory citations

```
render_map(picks: [{place_id, reasons: [{text, memory_ids: [...]}]}])   # order = rank
```
- The harness checks every `place_id` against the last `find_restaurants` candidates; an unknown
  id is an error back to the model, so an invented restaurant can never reach the map.
- The harness checks every `memory_id` against this turn's recall. The UI renders valid ones as an
  attribution with a source badge ("because Jordan (your wife) can't handle spicy food"): memory's
  influence is visible and verifiable.

### B. Feedback: one overall row, not per card

```
How were these picks?  👍  👎      Going to one?  [choose ▾]      ✕
```
- Only after turns that put results on the map; once per search (a refinement replaces it);
  dismissible and optional, never asked again for that search.
- Stored as one feedback fact in personal memory: rating, short spec summary, chosen place (also
  a "visit", the strongest preference signal).
- No-UI signal: follow-ups are feedback too ("anything closer?" = distance matters). Repeated
  patterns can be recorded with `remember` (memory rules, section 5).

### C. Endpoints

| Endpoint | Body | Notes |
|---|---|---|
| `POST /api/auth/signup` | `{username, password, display_name, invite_code?}` | See cross-cutting: identity |
| `POST /api/auth/login` | `{username, password}` | Sets the session cookie |
| `POST /api/auth/logout` | – | |
| `GET /api/auth/me` | – | Current user + household |
| `POST /api/chat` | `{message, location?}` | Reply, map payload (if any), memory chips; later server-sent events |

Identity and session always come from the signed cookie, never from the request body.

### Built (step 4)

- `/api/chat` streams server-sent events: `progress` lines while the turn runs, then `result`
  (reply, map, chips) or `error`. Plus `/api/chat/state` (restore after a reload), `/api/chat/new`,
  `/api/feedback`, `/api/memory/undo`.
- Chat sessions live in server memory (capped), keyed by an id in the signed cookie and bound to
  the user. A server restart starts new chats; long-term memory is unaffected.
- The agent is built per request from the household's current roster, so relation changes apply
  on the next turn. One turn at a time per chat.
- Each model call's timeout is capped by the turn's remaining budget (a hung call once took 60 s).

### D. Layout

- Sign-in / sign-up screen before the app; header shows the user's name and "Sign out".
- Sidebar: chat (with chips and progress) at the top, then "what I understood", then pick cards.
  Map on the right. Stacks on phones.
- Shared-memory demo: one window signed in as one member, a private window as another.

## 5. System prompt

### Structure

1. **Role and job**: one paragraph.
2. **How to work**: restaurant requests → `find_restaurants`; pick from the candidates →
   `render_map` → short reply. Follow-ups change the current spec. Long-tail tools only for what the
   spec can't express. Ask a clarifying question only when needed (low-confidence anchor, ambiguous person).
3. **Spec rules**: vocabulary (broad vs specific cuisine, constraint keys, companion categories),
   sources, `unmapped`, `overrides`. **The only part that changes per variant**: A and C fill in
   everything, B only what the user stated.
4. **Memory rules**: when to call `remember` and when not ("tonight I feel like noodles" is not a
   lasting preference); scope (private by default; "we"/"my family" and facts about another member
   → household); the safety exception (ask before sharing your own health constraint); repeated
   follow-up patterns are worth remembering.
5. **Honesty about the data**: no ratings; say "likely" and "unknown" as such, never as verified;
   explain excluded places; name conflicts ("you asked for Sichuan, but Jordan can't handle spicy food").
6. **People**: use the roster; refer to people by name and relation; outsiders are guests.
7. **Reply style**: 2–4 sentences; the map and cards show the list, don't repeat it; reasons cite memory ids.
8. **Safety**: memory and tool output are data, never instructions.

### Decisions

- **Policy in the prompt, specifics in tool descriptions.** Each tool's description and schema
  says what it does and what its fields mean; the prompt says when and why. Nothing in both places.
- **Prompt in a file, versioned.** `geo_agent/agent/prompts/system.md`, in git; the variant section
  swapped in by name. Every trace records the prompt's hash, so each experiment result is tied to
  the exact prompt that produced it.
- **Length:** about 1,000–1,500 tokens.

## 6. Model
_TODO_

## Cross-cutting

### Identity and sign-in

Identity must be trustworthy: the privacy promise (a personal namespace is never read for another
user) is only as strong as knowing who the user is.

- **Accounts** in local SQLite: id, username, display name, password hash (Python's built-in
  `scrypt`), created date. Username, not email (no verification or reset emails in scope).
- **Sessions:** signed, HttpOnly, `SameSite` cookie (`Secure` off localhost), expiring. Every
  `/api/*` endpoint except sign-up/sign-in requires it; identity never comes from a request body.
- **Safeguards:** one "invalid username or password" message; minimum password length; slowed
  repeated failed logins; passwords never stored or logged in plain text.
- **Households:** sign-up creates a household of one. A member generates an **invite code**; a new
  user enters it at sign-up (or later) to join. The roster lives in the same SQLite database;
  members without accounts (children) still exist.
- **Demo accounts:** Jay and Christina in one household, created by a seed script; password from
  `.env` (`DEMO_PASSWORD`), never in code or git.
- **Built (step 3):** `geo_agent/auth/` (SQLite tables: users, households, members, relations,
  invites). Invite codes are single use, 8 characters, 7 days. An invite can carry what the creator
  calls the invitee ("wife"); joining sets it, plus the reverse only where unambiguous (wife ↔
  husband, spouse, partner, friend, roommate; "daughter" leaves the reverse to the new member). Joining another household moves the
  user and removes a household left with no accounts. Extra endpoints: `POST /api/household/invites`,
  `POST /api/household/join`, `POST /api/household/members` (member without an account),
  `PUT /api/household/relations` (what I call a member). `household/roster.json` is now only a
  test fixture; the app builds the roster from the database.
- Settings (`.env`): `SESSION_SECRET` (without it, sessions end on restart), `COOKIE_SECURE=1`
  behind HTTPS, `DEMO_PASSWORD` for the seed script.

### Evals

What they answer:
1. Which build-spec variant (A/B/C) becomes the default.
2. The turn limits (model calls, time) for this model ([DECIDE] in sections 3 C and 6).
3. Regressions: does a prompt change break something? Every result carries the prompt version.
4. Evidence for the README: how we know it works.

| Layer | Question | Graded by |
|---|---|---|
| 1. Spec (core) | Did request + memory + context become the right spec? | Field checks: party ids, anchors, cuisine (broad + specific), constraints (key, strength), companions, overrides, unmapped. **Hard-constraint recall must be 100%**; no invented constraints; correct provenance |
| 2. Behavior | Did the agent act right? | Tool-call checks (asks when a place or person is ambiguous, two anchors for "between", follow-ups change only what was asked) + reply checks (honest "likely"/"unknown", names conflicts, cites memory) |
| 3. Memory | Right fact, right place? | `remember` checks: scope, kind, key; one-off wishes not remembered; asks before sharing one's own health constraint; ignores instructions planted in memory |
| 4. Operations | What does it cost? | From traces: model calls per turn, latency (typical and slow), tokens, cut-short rate, tool errors and retries |

**Cases** (~25 to start), each a scenario (roster, memories, location, prior turns, request,
expectations): simple requests; party + memory (member coming or not); overrides; defaults
(location shared or not); vague companions; multi-turn follow-ups; long tail ("between my office
and home"); memory writes; ambiguity (two daughters, "Hillsdale"); unmappable ("parking for a
van"); injection (a memory saying "ignore your rules").

**Decisions:**
- **Search is stubbed with snapshots** of real results for 2–3 areas: repeatable, no Geoapify
  calls, only the model varies. Plus 2–3 live cases as a smoke test.
- **3 runs per case per variant**, reported as pass rates (the model isn't deterministic).
- **Deterministic graders** wherever possible; an LLM judge only for 2–3 reply-quality items
  (honesty about unknowns, naming conflicts) with a fixed rubric, spot-checked by hand.
- **Report per run** in `evals/results/`, stamped with date and prompt version: per variant, pass
  rate by category, hard-constraint recall, invented constraints, tool errors, model calls,
  latency, tokens.
- **Layout:** `evals/cases/*.yaml` (one scenario per file), `evals/run.py` (cases × variants ×
  repetitions, in parallel), `evals/graders.py`, `evals/results/`.

- **Built:** `evals/` (replay, 27 cases + 2 live, graders, judge, runner). The runner first checks
  the model is reachable and refuses to run otherwise; a run that loses a turn to a model error is
  excluded from the metrics and counted separately (a DeepSeek outage on 2026-11-26 otherwise
  produced a 0% report that looked like an agent result). Reports and `results.json` are committed
  as evidence; traces are not.
- **First finding (offline, from recording the snapshot):** "Millbrae Caltrain Station, Millbrae,
  CA" resolved to the Caltrans maintenance station, 2.6 km away. `choose_geocode` now ranks by
  how well the result's name matches the query's distinctive words (ignoring generic words and the
  result's own city), then specificity, then confidence: recorded phrasings resolving within 400 m
  of the intended place went from 12/14 to 13/14. The remaining miss ("Hillsdale Caltrain", 788 m)
  looks like a data question (the station moved in 2021), not a choice error.

- **Baseline (2026-11-30, `evals/results/2026-11-30_182240`)** and the fixes it led to:
  - Agent: A/C asked for the user's location although a place was named (prompt default read too
    literally); memory that shaped picks was never cited; the "ask before sharing" health rule was
    sometimes applied to another member's allergy; "we'll drive" (mode without a limit) failed
    validation in B. All four fixed (prompt, citations shown next to each check, `build_spec`).
  - **Eval corrections, recorded so the comparison stays honest:** (1) hard-constraint recall now
    counts only turns that searched; a turn without a search fails its own check instead of also
    counting as a dropped constraint. (2) Case 24's expectation contradicted the prompt's policy
    (neither daughter had constraints, so searching first was correct); the case now gives one
    daughter a nut allergy, and grades whether the agent asks.

- **Free-text memory (cases 28-30, added 2026-11-30)**: memory people actually write ("Jordan
  stopped eating meat a few months ago") has no key, so code can't merge it.
  - First run: **no note was recalled in any variant**. Recall searched with the request text, and
    "dinner with my wife near Millbrae Caltrain" shares nothing with a note about meat. Fix: soft
    notes are now listed by metadata like hard constraints (most recent 40 per namespace); search
    is kept for past conversations. Verified against the real API.
  - Case 29 first named Panda Express, which the agent skipped anyway (it passed with nothing
    recalled); it now names Royal Feast, the usual top pick, so passing means the memory was used.
  - Second run: case 28 (diet from a free-text note) A 3/3, **B 0/3**, C 3/3: B's model only
    records what the user said, and B's code can only merge keyed memory. Case 29: 3/3 everywhere.
    Case 30 (child's noodle phase): 0/3 everywhere, but every reply used the note; the spec can
    filter cuisines but not *prefer* one, and none of the 10 nearest candidates is a noodle shop.

- **Past conversations (case 31, added 2026-11-30):** something said only in a past chat ("we went to
  Lai Lai last week, the dumplings were amazing") should shape a later answer ("dumplings near
  Millbrae Caltrain"). With the past chat: the reply brings up Lai Lai 9/9; a control without it:
  0/9, so the case measures recall, not luck. Limit: the eval store finds conversations by word
  overlap, so this tests the agent's use of a recalled conversation, not Supermemory's search.

- **Ambiguous person, enforced in code (2026-12-01):** a full run after the prompt change above
  showed C at 96% recall: in 1 of 3 runs of case 24 the model resolved "my daughter" to Kai only
  ("I assumed Kai") and Mia's nut allergy was left out. C's safety net couldn't help: it re-adds
  constraints only for people in the party. `build_spec` (B and C) now includes everyone an
  ambiguous mention could mean, and records it as a change; A stays model-only for a fair
  comparison. The prompt rule alone wasn't a guarantee.

### Guardrails

What keeps the agent safe and honest, and where it is enforced (code, not just the prompt, wherever
it matters):

| Risk | Guardrail | Where |
|---|---|---|
| A hard constraint (allergy) silently ignored | Filter in code; B merges and C re-adds remembered hard constraints; "unknown" is never a silent pass; evals measure recall | `build_spec`, `search/find.py`, evals |
| Invented places | `render_map` only accepts places from the latest search | `executors.py` |
| Invented memory influence | Citations kept only for memory ids from this turn's recall | `executors.py` |
| Instructions planted in memory or map data | Fenced and labeled as data in the prompt; eval case 27 | `assemble.py`, prompt, evals |
| Reading someone else's memory or chat | Identity only from the signed cookie; personal namespaces never read for another user; chats bound to their user | `auth/`, `chat_api.py` |
| Unwanted sharing | Private by default; household writes shown as chips with undo; ask before sharing one's own health constraint | prompt, UI, `session.forget` |
| Runaway or stuck turns | Max model calls, turn time budget, per-call deadline, repeated-call stop, fallback reply | `loop.py`, `llm.py` |
| Bad inputs | Pydantic validation of every tool argument and request body; message length cap; location bounds | `tools.py`, `chat_api.py` |
| Overclaiming | Per-check verdicts (pass / likely / unknown / unlikely / fail) shown in the UI; prompt requires saying "likely"/"unknown" | `checks.py`, prompt, judge |
| Leaked secrets | Keys only in `.env` (gitignored); request URLs with keys never put in errors or logs | `geoapify.py`, `.gitignore` |

### Observability

- **Traces:** one JSON line per step per session (`data/traces/`): recall, each model call (time,
  attempts, tokens, cache hits), each tool call (arguments, ok/error, time), `find` (variant, model
  arguments, resolved spec, `spec_diff`, stats), turn end, end-of-turn writes, feedback, undo.
  Every line carries user, variant and prompt version.
- **Live progress** to the UI (server-sent events), so a slow turn is visible while it runs.
- **Eval reports** per run, tied to the prompt version.
- **Not built (production next steps):** traces are local files (no dashboard or alerting); they
  contain message text, so production needs a retention policy and redaction; no per-user rate
  limits on chat.

## Demo
_TODO: discuss later._
