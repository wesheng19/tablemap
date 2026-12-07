# TableMap: restaurants for the whole household

A prototype geospatial agent. Ask for a restaurant in plain language ("Sichuan near Millbrae
Caltrain with dessert nearby, not too pricey") and get an interactive map: ranked picks, the area
you can reach, dessert or boba spots next to each pick, and a reason for every choice.

It learns preferences over time with [Supermemory](https://supermemory.ai), and shares them within a
household: if one person says "I can't handle spicy food", the agent applies it the next time anyone
plans dinner with them, and says why ("because Christina can't handle spicy food").

> **Demo:** _TODO: video link / screenshots._

## What it does

- **Natural language → map.** Cuisine, a place to be near, a travel limit (walk, bike, drive),
  places to find nearby (dessert, boba, bakery, bar…), constraints (open at, diet, allergy, spice,
  accessibility…), and who is coming.
- **Shows what it understood.** Every value is tagged with where it came from: *stated*, *memory*
  (and whose), *location*, or *default*. A wrong guess is visible and easy to correct.
- **Learns, privately by default.** Preferences are personal unless they're about the group ("we",
  "our family") or about another member. Shared facts appear as a "Shared with family" chip with
  **Undo**. A must-have about yourself (an allergy, a diet, no spicy food) is shared only after the
  agent asks, unless you say it's for the family.
- **Plans for the group.** Hard constraints of everyone in the party are applied in code (an
  allergy is never left to the model's memory). Soft preferences shape the ranking.
- **Honest about the data.** Free map data has no ratings and rarely has prices, diet or spice
  information. Every check carries a verdict (pass / likely / unknown / unlikely / fail), places
  ruled out are listed with the reason, and the agent says "likely" or "unknown" instead of guessing.
- **Follow-ups:** "anything closer?", "boba instead", "which is closest to the station?".
- **Voice (optional):** talk instead of typing, and hear a short answer ("Top pick: Royal Feast, about
  6 minutes walk away. Lady Bubble Tea is close by for bubble tea. 2 more on the map."). The mic stops
  by itself when you pause; **Hands-free** listens again after each reply. ElevenLabs Scribe and
  Flash TTS on the free plan; the agent itself is unchanged (a transcript is sent like typed text).
- **Accounts and households:** sign-up and sign-in, invite codes to join a household (an invite can
  say who it's for, "my wife", and both sides of the relationship are set on joining), members
  without an account (a child), and what you call each person ("my wife", "our daughter").

## Quick start

Requires Python 3.12+ and [uv](https://docs.astral.sh/uv/).

```bash
uv sync
cp .env.example .env          # fill in the keys (all have free tiers)
uv run python -m scripts.seed_demo                 # demo accounts: jay, christina (DEMO_PASSWORD)
uv run uvicorn geo_agent.web.server:app --reload   # open http://localhost:8000
```

To see shared memory: sign in as `christina` and say "I can't handle spicy food, keep it in mind for
family dinners". Then, in a private window, sign in as `jay` and ask for "Sichuan near Millbrae
Caltrain with Christina".

To start from nothing instead (sign-up and invite live): `uv run python -m scripts.reset_demo`
clears accounts and their memory (after a backup). Then sign up as Jay, create an invite "for my
wife" in **Household**, and sign up as Christina with that code: both sides of the relationship
are set when she joins.

Other entry points:

```bash
uv run pytest                                      # 94 tests, no network
uv run python -m scripts.probe_elevenlabs          # check the voice key (optional)
uv run python -m geo_agent.agent.cli --username jay --at 37.6003,-122.3867   # chat in the terminal
uv run python -m evals.run                         # evals (see below)
```

## Architecture

![Architecture: browser, FastAPI server with the agent loop, and Supermemory, DeepSeek and Geoapify](docs/architecture.svg)

The agent is built from six components (full reasoning in [DESIGN.md](DESIGN.md)):

| Component | Here |
|---|---|
| **Model** | DeepSeek (`deepseek-chat`), behind a small provider interface (`AGENT_PROVIDER`) |
| **Tools** | `find_restaurants(spec)` for the common path; `geocode`, `search_places`, `travel_time`, `place_details` for the long tail; `render_map`; `remember` |
| **Context** | System prompt + household roster (fixed, cacheable); per turn: time, location, recalled memory, working state |
| **Loop** | Recall → model ↔ tools → plain-text reply; limits on calls and time; memory written after replying |
| **Output** | Streamed progress, reply, map payload, memory chips, one feedback row per search |
| **System prompt** | `geo_agent/agent/prompts/`, versioned; every trace records its hash |

One turn:

```
Browser ── POST /api/chat ──► harness (server-sent events: progress…, then result)
  1. Always, in parallel: recall memory (Supermemory) · household roster (SQLite) · name the location
  2. Model ↔ tools (DeepSeek):
       find_restaurants(spec)
         build_spec ─ merge memory, location, defaults (variant A/B/C)
         geocode → reachable area (isochrone) → food places (cached by area)
         → cuisine + hard-constraint filter → nearby dessert/boba (local spatial join) → score
       render_map(picks, reasons citing memory ids)   ─ only places from the search; citations verified
       remember(fact, scope)                           ─ working state now, Supermemory at end of turn
  3. Plain-text reply → UI.  Afterwards, in the background: write memories, save the conversation.
```

### The key choice: a structured spec for the common path, tools for the long tail

Most requests fit one structured `ResolvedSpec` (who, where, cuisine, constraints, companions). The
model turns language into that spec; deterministic code does the geospatial work in one tool call.
That is fast (one search instead of a dozen model round trips), testable, and shows the user exactly
what was understood. Requests the spec can't express go to smaller tools ("between my office and
home" → geocode both, two anchors), and anything still left over is put in an explicit `unmapped`
field so it is surfaced instead of silently dropped.

How much of request → spec is done by the model vs. code is kept open behind one interface, so it
can be measured:

| Variant | Model | Code | Trade-off |
|---|---|---|---|
| A | Everything, including merging memory | Validates | Simplest; a hard constraint can be dropped |
| B | Only what the user said | Adds the user, location, defaults, every party member's hard constraints | Guaranteed; fuzzy preferences are harder |
| C (default) | Everything | Re-adds any remembered hard constraint the model dropped, and records it | A's flexibility, B's guarantee |

### Memory design (Supermemory)

- **Namespaces:** `person_<id>` (private) and `household_<id>` (shared). A request can only search
  one namespace, so recall queries both and merges.
- **Hard constraints are structured documents**, one per fact (id `constraint:<member>:<key>`,
  metadata `{kind, member, key, value}`), read with Supermemory's **metadata list**, not semantic
  search: exact, never ranked away. Saying it again updates the same document; Undo deletes it.
- **Soft notes** (preferences, facts, visits, feedback) are listed the same way, most recent 40:
  a note like "Jordan stopped eating meat" shares no words with "dinner with my wife", so
  search alone missed it (found by the evals). Search is kept for past conversations.
- **Recall loads the whole household's constraints** and keeps the party's after parsing (households
  are small; the party isn't known until the request is read).
- **Timing, measured:** a new document is listed by metadata in ~1 s and searchable in ~10 s, but
  Supermemory's extracted memories and profiles took minutes or more. So facts from the current
  chat are read from the session's working state, never from Supermemory, and are written at the
  end of each turn so other family members see them quickly.
- **Identity stays local:** the roster (who is who, what each person calls the others) is in SQLite,
  because memory is tagged by member id and identity must never depend on fuzzy search.

### Data

Free plan only (no keys were provided): [Geoapify](https://www.geoapify.com) for geocoding,
isochrones, places and travel times, on OpenStreetMap data. Trade-offs, measured around Millbrae
Caltrain: cuisine tags on 96% of restaurants but only broad ("chinese", never "sichuan"); opening
hours 64%; diet tags 0%; prices 0%; no ratings. So cuisine has two levels (a broad tag code filters
on, a specific cuisine judged from names), spice is judged from names ("Laka Spicy", "Hunan"), and
anything that can't be checked is shown as unknown. Places are cached per ~1 km grid cell for a week:
one request fetches every food category in a cell, so a different request in the same area costs no
API calls.

## Evals

`evals/` measures the agent with the model as the only variable: search is replayed from a recorded
snapshot of real Geoapify data (Millbrae, Burlingame, Hillsdale), so runs are repeatable. 31
scenarios (plus 2 live smoke tests) across simple requests, household memory, overrides, defaults,
companions, follow-ups, long-tail requests, memory writes, free-text memory, past conversations,
ambiguity, unmappable requests and prompt injection; 3 runs per case per variant.

Graded in layers: **spec** (party, anchors, cuisine, constraints; headline metric: hard-constraint
recall, which must be 100%), **behavior** (right tools, asks when ambiguous, cites memory, no
excluded place picked), **memory** (right fact, scope and member; one-off wishes not remembered),
plus a small LLM-judged rubric for reply honesty, and cost (model calls, latency, tokens).

> **Results:** _TODO: baseline run (A/B/C) — pending; the model API was unreachable when the eval
> suite was finished._

Found so far: recording the snapshot showed that "Millbrae Caltrain Station, Millbrae, CA" resolved
to the *Caltrans* maintenance station 2.6 km away. Geocode results are now ranked by how well the
name matches the query's distinctive words; recorded phrasings resolving within 400 m of the
intended place went from 12/14 to 13/14.

## Security and privacy

- Sign-in with scrypt-hashed passwords and a signed, HttpOnly session cookie; identity never comes
  from a request body. After repeated failed sign-ins, that account is paused for a few minutes.
- Personal memory is never read for another user; chats are bound to their user.
- Memory and map data are passed to the model as data, never as instructions (eval case for
  injection).
- `render_map` only accepts places from the search; memory citations are verified.
- Keys live in `.env` and are never logged.

See the guardrails table in [DESIGN.md](DESIGN.md#guardrails).

## Project layout

```
geo_agent/
  spec.py          ResolvedSpec: the interface between understanding and searching
  agent/           loop, prompt (+ prompts/), tools, build_spec, executors, provider, traces, CLI
  context/         roster, Supermemory client, session state, per-turn context
  search/          find_restaurants, checks (hours, constraints, cuisine, companions)
  geo/             Geoapify client with SQLite cache, geometry
  auth/            accounts, households, invites, sessions
  web/             FastAPI server, chat API (SSE), map payload, voice (ElevenLabs), static UI (Leaflet)
evals/             cases/, snapshot replay, graders, judge, runner, results/
scripts/           probes, smoke tests, demo seed
tests/             unit and API tests (no network)
```

## Limitations and next steps

- **No ratings or prices** (free data). Next: a ratings source (e.g. Google Places with a paid key),
  then rank on it.
- **Parks** as nearby places aren't supported (adding them to the place query reduced results).
- **Overlapping markers** when picks share a block; cluster or offset them.
- **Spice and similar checks** are judged from names; next: an LLM step over menus or reviews.
- **Production:** traces are local files (needs a store, retention and redaction); chat sessions live
  in server memory; no per-user rate limits; one fixed time zone (Pacific). The design notes the
  path for each.
- **Memory controls:** a page to see and delete everything remembered, beyond per-chip Undo.
