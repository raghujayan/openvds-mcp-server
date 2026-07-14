# Plan: OSDU Activity Tab — 7 Demo-Ready Improvements

## Context

The OSDU Activity tab in the LineagePanel currently shows a flat list of sync records. For a demo audience, it reads like a debug log — no summary, no story, no actionable state. These 7 improvements make the tab tell a compliance/provenance story at a glance, with progressive detail on drill-down.

## Implementation Chunks

Work is split into 4 independent chunks. Each is shippable and testable on its own.

---

### Chunk 1: Frontend-only cosmetic fixes (Items 3, 4, 7)

Zero backend changes. Highest visual impact per line of code.

#### Item 3 — Evidence group plain-language names

**File:** `mcp-ui-client/frontend/src/components/OSDUActivityTab.tsx`

- Add `EVIDENCE_GROUP_NAMES` constant (mirror `_EVIDENCE_GROUP_PLAIN_NAMES` from `verity/core/ui_mapping.py:71-78`)
- In `OSDURecordCard` expanded view (line ~340), replace `{node.evidence_group}` with mapped name
- Fallback: `node.evidence_group?.replace('_', ' ')` for unmapped groups

#### Item 4 — Deep link to OSDU

**File:** `mcp-ui-client/frontend/src/components/OSDUActivityTab.tsx`

- `osdu_url` is already in the API response and TypeScript type (`chat.ts:251`) — just never rendered
- After the OSDU Record ID line (line ~303), add "Open in OSDU" link when `node.osdu_url && node.sync_status === 'synced'`
- Add `ExternalLink` to lucide-react imports
- Link opens in new tab, `onClick` stops event propagation (so card doesn't toggle)

#### Item 7 — Mass function plain-language display

**File:** `mcp-ui-client/frontend/src/components/OSDUActivityTab.tsx`

- Replace the technical `Support=0.650 Doubt=0.050 Uncertainty=0.300` block (lines 382-394)
- New display: three-segment horizontal bar (green=m_h, red=m_not_h, gray=m_theta) + percentage labels
- Text: `"65% confident · 5% against · 30% undetermined"`
- Wrap in Tooltip showing raw values for power users: `"m(H)=0.650, m(¬H)=0.050, m(Θ)=0.300"`
- Reuse the bar pattern from `ConfidenceRangeBar` in LineagePanel.tsx (stacked div widths)

**Verification:** Manual — expand a card, check all three items render correctly.

---

### Chunk 2: Summary stats + sync progress bar (Items 1, 2)

Frontend-only. Restructures the tab header to tell the sync story at a glance.

#### Item 1 — Summary stats section

**File:** `mcp-ui-client/frontend/src/components/OSDUActivityTab.tsx`

- New `ActivitySummary` component, placed above the filter bar
- Four stat cards in a flex row (replicate `SummaryCard` pattern from LineagePanel.tsx:525-543 locally — it's not exported):

| Card | Value | Color | Subtext |
|------|-------|-------|---------|
| Records | `data.nodes.length` | `#58a6ff` | "activity records" |
| Synced | `syncedCount` | `#22c55e` | "written to AWS EDI" |
| Failed | `failedCount` | `#ef4444` | Only shown if > 0 |
| Evidence | `toolCount` | `#a855f7` | `"{aiCount} AI, {scoreCount} scoring"` |

#### Item 2 — Sync progress bar

**File:** `mcp-ui-client/frontend/src/components/OSDUActivityTab.tsx`

- New `SyncProgressBar` component below the summary cards
- Single horizontal bar with three proportional segments: green (synced), amber (pending), red (failed)
- Text below: `"15 of 23 synced to AWS EDI"` or `"Sync disabled"` when `!data.sync_enabled`
- **Remove the old sync status header block** (lines 496-522) — its content moves into the summary section

**Verification:** Manual — check counts match filter counts, bar segments are proportional, zero segments don't render.

---

### Chunk 3: Sync error details (Item 5)

Small backend + frontend change.

#### Backend — expose sync_error field

**File:** `mcp-ui-client/backend/app/validation_wrapper.py`

In `get_osdu_activity_data()`, around line 597 where `sync_status = "failed"`:

```python
sync_error = None
# ... in the failure branch:
sync_error = self._verity_interceptor.get_sync_failure(node.id)
```

Add `"sync_error": sync_error` to the node dict (alongside existing `"sync_status"`).

#### Frontend type update

**File:** `mcp-ui-client/frontend/src/types/chat.ts`

Add to `OSDUActivityNode`:
```typescript
sync_error?: string | null;
```

#### Frontend display

**File:** `mcp-ui-client/frontend/src/components/OSDUActivityTab.tsx`

In `OSDURecordCard`, when `sync_status === 'failed' && sync_error`:
- Show error text below the sync badge in red
- Render inside the always-visible area (not just expanded), so failed records surface the error immediately

**Backend test:**

**File:** `mcp-ui-client/backend/tests/test_osdu_activity_sync.py` (new file or extend existing)

- Mock `ChatInterceptor._sync_failures` with an error message
- Assert `get_osdu_activity_data()` returns `sync_error` for the failed node
- Assert non-failed nodes have `sync_error: None`

**Verification:** Run backend tests. Manual — trigger a sync failure (bad OSDU URL), verify error shows in the tab.

---

### Chunk 4: Manual re-sync + disabled CTA (Item 6)

New endpoints + interactive UI. Most involved chunk.

#### Backend — retry single node endpoint

**File:** `mcp-ui-client/backend/app/api/chat.py`

New endpoint after the existing `get_osdu_activities`:

```python
@router.post("/{conversation_id}/osdu-activities/{verity_id}/retry")
async def retry_sync_node(conversation_id: str, verity_id: str):
```

Implementation:
1. Get `ValidationWrapper` → `_verity_interceptor`
2. Get DAG for session, find node by `verity_id` (404 if not found)
3. Check `_sync_adapter is not None` (400 if sync disabled)
4. Clear failure: `del interceptor._sync_failures[verity_id]` (if present)
5. Call `sync_adapter.sync_node(node)` synchronously (demo — immediate feedback)
6. On success: return `{ "status": "synced", "osdu_record_id": id }`
7. On failure: record in `_sync_failures`, return `{ "status": "failed", "error": str(e) }`

#### Backend — sync all endpoint

**File:** `mcp-ui-client/backend/app/api/chat.py`

```python
@router.post("/{conversation_id}/osdu-activities/sync-all")
async def sync_all_nodes(conversation_id: str):
```

Implementation:
1. Get DAG, iterate all nodes
2. Skip nodes that already have an OSDU ID (`sync_adapter.get_osdu_id(node.id)`)
3. Attempt `sync_node()` for each, collect results
4. Return `{ "synced": N, "failed": N, "skipped": N }`

#### Frontend — Retry button per failed card

**File:** `mcp-ui-client/frontend/src/components/OSDUActivityTab.tsx`

- `OSDURecordCard` gets new props: `conversationId: string`, `onRefresh: () => void`
- When `sync_status === 'failed'`, show a "Retry" button next to the error
- Button calls `POST /api/chat/{conversationId}/osdu-activities/{verity_id}/retry`
- Shows spinner during request, then triggers `onRefresh()`

#### Frontend — Sync All button

- Add "Sync All" button in the summary section (next to the Refresh button)
- Calls `POST /api/chat/{conversationId}/osdu-activities/sync-all`
- Spinner during request, then refresh

#### Frontend — Disabled state CTA

- When `!data.sync_enabled`, the progress bar area shows:
  `"Activity sync is disabled — enable it in Settings to write provenance records to AWS EDI"`
- "Settings" is a styled link/button (not a route change — just opens the settings modal or explains the toggle)

#### Backend tests

**File:** `mcp-ui-client/backend/tests/test_osdu_resync.py` (new)

- `test_retry_returns_400_when_sync_disabled` — no sync adapter → 400
- `test_retry_returns_404_for_unknown_node` — bad verity_id → 404
- `test_retry_success` — mock adapter returns ID → 200 + synced
- `test_retry_failure` — mock adapter raises → 200 + failed + error
- `test_sync_all_skips_already_synced` — nodes with OSDU IDs skipped
- `test_sync_all_returns_counts` — correct synced/failed/skipped counts

**Verification:** Run backend tests. Manual — fail a sync, see error + retry button, click retry, verify state updates.

---

## Implementation Order

```
Chunk 1 (Items 3,4,7) ──┐
                         ├── Chunk 3 (Item 5) ── Chunk 4 (Item 6)
Chunk 2 (Items 1,2) ────┘
```

Chunks 1 and 2 are independent and can be done in parallel.
Chunk 3 must land before Chunk 4 (retry button sits next to error message).

## Files Modified

| File | Chunks | Changes |
|------|--------|---------|
| `mcp-ui-client/frontend/src/components/OSDUActivityTab.tsx` | 1,2,3,4 | All 7 improvements render here |
| `mcp-ui-client/frontend/src/types/chat.ts` | 3 | Add `sync_error` field |
| `mcp-ui-client/backend/app/validation_wrapper.py` | 3 | Expose `sync_error` from failure tracking |
| `mcp-ui-client/backend/app/api/chat.py` | 4 | New retry + sync-all endpoints |
| `mcp-ui-client/backend/tests/test_osdu_resync.py` | 4 | New test file for resync endpoints |

## Verification

1. **Unit tests:** `pytest mcp-ui-client/backend/tests/ -x -q` (all existing + new resync tests)
2. **TypeScript:** `cd mcp-ui-client/frontend && npx tsc --noEmit` (no new errors)
3. **Manual QA:** Start system with `./start-all.sh`, open a conversation with VERITY data, check OSDU tab:
   - Summary cards show correct counts
   - Progress bar segments match
   - Expanded cards show plain-language evidence groups
   - Synced records have "Open in OSDU" link
   - Mass function shows percentage bar
   - Failed records show error + retry button
   - "Sync All" button works
