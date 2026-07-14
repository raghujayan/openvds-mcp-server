# Plan: In-App OSDU Search for VERITY Records

## Goal

Let a user query OSDU Search directly from inside GeoAgent — one-click demo of *"provenance is in the OSDU platform, not trapped in our app"* — without leaving the app for Postman or curl.

## Approach

Thin backend proxy over `OSDUClient.search()` (already exists), plus a small frontend UI section in the existing OSDU Activity tab. Preset queries for the common narratives; optional custom query for power users.

## Chunks

---

### Chunk A — Backend search proxy endpoint (foundation)

Must land first. Frontend depends on it.

**File:** `mcp-ui-client/backend/app/api/osdu_tools.py` (existing router at `/api/tools/osdu`)

Add:

```
POST /api/tools/osdu/search
Body: { query: str, kind?: str, limit?: int, offset?: int,
        returnedFields?: list[str], sort?: {field, order} }
Response: { results: list[dict], totalCount: int }
```

Implementation:
1. Resolve OSDU client via `get_activity_manager()` (same auth path the sync adapter uses).
2. Build body with defaults: `kind = "*:*:work-product-component--Activity:*"`, `limit = 25`, `offset = 0`.
3. Call `client.search(body)`.
4. Return `{ results, totalCount }`.
5. 400 if ActivityManager unavailable (OSDU not configured).

**Tests:** `mcp-ui-client/backend/tests/test_osdu_search.py` (new file)
- `test_search_returns_results_from_osdu_client` — mock client returns 2 results → endpoint returns same
- `test_search_applies_defaults_when_kind_omitted`
- `test_search_400_when_osdu_not_configured`
- `test_search_propagates_osdu_error` — mock raises → endpoint returns 502 with detail

---

### Chunk B — Frontend session ID header + preset search buttons

**File:** `mcp-ui-client/frontend/src/components/OSDUActivityTab.tsx`

Changes:
1. Add a copyable **Session ID** line in the header below "AWS EDI Activity Sync" — small monospace chip with existing `CopyButton`. Value: `conversationId`.
2. Add a **"Search OSDU"** section between the progress bar and the filter row, collapsed by default. When expanded, shows preset buttons:
   - *"All VERITY records (this tenant)"* → `data.Source:"GeoAgent/VERITY"`
   - *"This session"* → `data.Parameters.StringParameter:"<conversationId>"`
   - *"Critical validation failures"* → `data.Parameters.StringParameter:"CRITICAL"`
   - *"Interpretations only"* → `data.ActivityTemplateID:"*VERITY:interpretation*"`
3. Clicking a preset calls `POST /api/tools/osdu/search`, shows a spinner, renders results below as compact rows: `[OSDU ID] [Name] [CreateTime] [View]`.
4. `[View]` opens the existing `RecordViewerModal` — zero new rendering code.
5. Error state: red inline message if 400/502.

**No new component file** — keep it inside `OSDUActivityTab.tsx` for cohesion. Roughly 120 LOC.

**Type update:** `mcp-ui-client/frontend/src/types/chat.ts` add `OSDUSearchResult` interface (id, name, createTime, raw).

---

### Chunk C — Custom query input (power-user escape hatch)

Optional, only if time permits. Adds a text input for arbitrary OSDU Search query syntax, same POST endpoint. Guard rails:
- 120-char soft limit with warning
- Client-side sanity check: query string non-empty
- Results styled identically to preset results

Skip if demo is tomorrow; wire later.

---

### Chunk D — "Copy OSDU Search Query" action

For the Postman-demo fallback. Each preset button gets a small clipboard icon that copies the raw query string (without running it) so the presenter can paste into Postman if they prefer.

~10 LOC. Do alongside Chunk B.

---

## File Inventory

| File | Chunk | Change |
|------|-------|--------|
| `mcp-ui-client/backend/app/api/osdu_tools.py` | A | New `/search` endpoint |
| `mcp-ui-client/backend/tests/test_osdu_search.py` | A | New — 4 tests |
| `mcp-ui-client/frontend/src/components/OSDUActivityTab.tsx` | B, D | Session ID chip, search section, presets, copy-query |
| `mcp-ui-client/frontend/src/types/chat.ts` | B | `OSDUSearchResult` type |

No changes to: VERITY core, ChatInterceptor, mass functions, DAG, validation, SQLite store, lineage rendering.

## Test Strategy

- **Red/Green TDD for Chunk A:** write 4 backend tests first, confirm RED, implement, confirm GREEN.
- **Frontend:** `npx tsc --noEmit` passes (no new errors). Manual QA only — no component test framework in this repo.
- **System test:** after merging, run one preset against real ADME to confirm auth and indexing actually work end-to-end. If search returns empty for the session-ID preset, that's the signal that OSDU indexed our `Parameters[]` write — we verify the earlier Option-2 change actually did its job.

## Risk / Unknowns

1. **Indexing latency:** OSDU may take seconds to minutes to index freshly-written records. Mitigation: demo uses a session run ≥1 min before the search, or we add a *"Refresh"* button on the search section.
2. **Rate limits:** ADME likely has per-user search rate limits. Presets are one-click, not paginated, so unlikely to hit. Worth noting for QA.
3. **Empty results for fresh data:** same as #1. Could add a subtle hint *"Records sync asynchronously; if empty, retry in a few seconds."*

## Estimated Effort

- Chunk A: 1 hour (endpoint + 4 tests)
- Chunk B: 2 hours (UI + preset wiring)
- Chunk C: 1 hour (optional)
- Chunk D: 15 min

Total for A+B+D: ~3.5 hours. C is deferrable.

## Rollout

1. Land Chunk A, run backend tests, restart backend.
2. Land Chunk B + D, restart frontend (Vite HMR handles it).
3. Run one preset manually against ADME — confirm results come back.
4. Add a line to the demo README: *"Step 6: In the OSDU tab, click 'Search OSDU' → 'This session' → audience sees records queried live from ADME, not our DB."*
