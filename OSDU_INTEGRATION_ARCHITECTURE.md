# OSDU Integration into GeoAgent — Architectural Assessment

**Author:** Raghu Menon / Architecture Review
**Date:** March 2026
**Status:** Planning
**Branch:** TBD (from `main`)

---

## Table of Contents

1. [Executive Summary](#1-executive-summary)
2. [Strategic Split: Platform vs Governance](#2-strategic-split-platform-vs-governance)
3. [Scope Definition](#3-scope-definition)
4. [Current GeoAgent Architecture](#4-current-geoagent-architecture)
5. [OSDU Services & API Contracts](#5-osdu-services--api-contracts)
6. [Part 1: OSDU Platform Integration](#6-part-1-osdu-platform-integration)
7. [Part 2: VERITY Governance Layer](#7-part-2-verity-governance-layer)
8. [Validation Architecture — The Self-Grading Problem](#8-validation-architecture--the-self-grading-problem)
9. [Risk Assessment](#9-risk-assessment)
10. [Dependencies & Prerequisites](#10-dependencies--prerequisites)
11. [Combined Timeline](#11-combined-timeline)
12. [Architectural Decision Record](#12-architectural-decision-record)

---

## 1. Executive Summary

This document assesses the effort to integrate OSDU (Open Subsurface Data Universe) as the backing data store into GeoAgent, followed by implementing the VERITY governance framework on top. The work is split into two distinct parts:

- **Part 1 — OSDU Platform Integration (34-45 days / ~7-9 weeks):** GeoAgent becomes OSDU-native for seismic data with activity tracking and lineage. Core services: Authentication, Search, Storage, Seismic DDMS, Activity Model.

- **Part 2 — VERITY Governance Layer (25-32 days / ~5-7 weeks):** Deterministic validation engine, Dempster-Shafer confidence scoring, auto-remediation, and lineage DAG visualization. Built entirely on top of Part 1.

**Total estimated effort: 59-77 days (~12-16 weeks) for a single senior developer.**

The reference implementation is the VERITY OSDU F2F Demo Script (`VERITY_OSDU_F2F_Demo_Script.docx`), a 20-minute live demo of OSDU-native AI governance for a Volve Seismic QC workflow.

---

## 2. Strategic Split: Platform vs Governance

The integration is split into two independent deliverables to avoid tangled dependencies:

```
Part 1: OSDU Platform Layer               Part 2: VERITY Governance Layer
(Data access + Activity tracking)          (Validation + Confidence + Remediation)

+----------------------------------+       +----------------------------------+
| OSDU Auth (Azure AD / ADME)      |       | VERITY Validation Rules          |
| Search Service (survey discovery)|       | (reference-data in OSDU)         |
| Storage Service (record CRUD)    |       |                                  |
| Seismic DDMS (sd:// via OpenVDS) |  <--  | Deterministic Rule Engine        |
| Activity Model (create/link/qry) |  dep  | (spaCy + regex, no AI self-eval) |
| Schema Service (register tmpl)   |       |                                  |
| Settings UI + connection mgmt    |       | Dempster-Shafer Confidence       |
+----------------------------------+       | Auto-Remediation Pipeline        |
                                           | Data Access State Machine        |
 Delivers standalone value:                | Lineage DAG Visualization        |
 GeoAgent is OSDU-native                   | Confidence Badges on Responses   |
                                           +----------------------------------+

                                            Delivers governance differentiator:
                                            Every AI operation is auditable
```

**Rationale:** Part 1 delivers standalone value — GeoAgent can discover, access, and process OSDU seismic data with full activity tracking. Part 2 adds the VERITY governance differentiator without being blocked on platform plumbing. This also allows parallel development if resources permit.

---

## 3. Scope Definition

### Part 1 — OSDU Platform Integration

| Domain | In Scope |
|--------|----------|
| **Authentication** | Azure AD (ADME M23) — client_credentials + auth_code grant |
| **Core Services** | Search Service, Storage Service, Schema Service |
| **Seismic Data** | Seismic DDMS (SDMS) via OpenVDS `sd://` protocol, SeismicAcquisitionSurvey metadata, Seismic3DInterpretation datasets |
| **Activity Model** | `work-product-component--Activity:1.2.0` records, ActivityTemplates, parent-child lineage via ancestry |
| **Configuration** | Settings UI, connection management, VDS profile activation |

### Part 2 — VERITY Governance Layer

| Domain | In Scope |
|--------|----------|
| **Validation Rules** | `reference-data--VERITYValidationRule:1.0.0` in OSDU, deterministic rule engine |
| **Confidence Scoring** | Dempster-Shafer mass functions, belief-plausibility intervals |
| **VERITY Extensions** | `verity:DempsterShafer`, `verity:ValidationResult`, `verity:DataAccessState`, `verity:RemediationChain` on Activity records |
| **Auto-Remediation** | Re-prompt pipeline with specific fix constraints |
| **State Machine** | Progressive data access (METADATA_ONLY -> TARGETED_ACCESS) |
| **Frontend** | Lineage DAG panel, confidence badges, side-by-side comparison |

### Explicitly Out of Scope (Both Parts)

- Well DDMS / Wellbore data (future phase)
- Reservoir DDMS, Well Delivery DDMS
- File Service / bulk file ingestion
- Notification Service / pub-sub
- OSDU Workflow orchestration service
- Entitlements management UI
- Multi-partition support
- AWS EDI support (deferred — Azure ADME M23 first)

---

## 4. Current GeoAgent Architecture

### System Overview

```
Frontend (React 18 + TypeScript + Vite)
    |
    | HTTP/SSE/WebSocket
    v
Backend (FastAPI + Python 3.x)
    |
    +-- Claude Client (Anthropic API, streaming + thinking)
    +-- MCP Client (JSON-RPC stdio -> Docker container)
    |       |
    |       +-- OpenVDS MCP Server (seismic data access)
    |       +-- VDSCopy (cloud upload)
    |       +-- Elasticsearch (survey geo-index)
    |
    +-- ScaleOut Client (workflow management)
    +-- DataHub Client (cloud data providers)
    +-- Settings Store (JSON persistence)
    +-- Validation Wrapper (SeismicCop)
    +-- Job Tracker (async background jobs)
```

### Backend Module Inventory

| Module | Purpose | OSDU Integration Point |
|--------|---------|----------------------|
| `main.py` | FastAPI app, route registration, ScaleOut proxy | Add OSDU router, health endpoint |
| `claude_client.py` | Anthropic API (streaming + thinking) | No changes needed |
| `mcp_client.py` | MCP stdio bridge to Docker/OpenVDS | Pass OSDU auth tokens as env vars for `sd://` |
| `scaleout_client.py` | HTTP client for ScaleOut Launcher | No changes needed |
| `datahub_client.py` | HTTP client for DataHub | `osdu` provider type already recognized but unimplemented |
| `settings_store.py` | JSON config persistence | Add `osdu` namespace |
| `validation_wrapper.py` | SeismicCop response validation | Part 2: VERITY layers on top |
| `job_tracker.py` | In-memory async job tracking | Reuse for OSDU async operations |
| `api/chat.py` | Chat endpoint with tool dispatch | Add `osdu_*` tool prefix routing |
| `api/scaleout_tools.py` | ScaleOut Claude tools (13 tools) | No changes needed |
| `api/datahub_tools.py` | DataHub Claude tools (9 tools) | No changes needed |
| `api/settings.py` | Settings API + DataHub auth | Add OSDU auth endpoints |

### Frontend Component Inventory

| Component | Purpose | OSDU Integration Point |
|-----------|---------|----------------------|
| `ChatPage.tsx` | Main page, all state management | Add `'osdu-lineage'` to `RightPanelView` |
| `SettingsModal.tsx` | DataHub + ScaleOut config tabs | Add OSDU tab |
| `VDSProfileSelector.tsx` | VDS source dropdown | OSDU profile activation |
| `SurveyMap.tsx` | Survey geo-location map | Display OSDU surveys |
| `SystemStatusPanel.tsx` | Service health dashboard | Add OSDU status card |
| `ScaleOutPanel.tsx` | ScaleOut iframe panel | No changes needed |
| `VisualizationPanel.tsx` | 3D seismic viewer | Works as-is with OSDU data |

### Existing OSDU Touchpoints

The codebase already has OSDU stubs:

1. **`vds-profiles.json`** — `osdu` profile exists (`enabled: false`, `path: ""`)
2. **`datahub_client.py:DataProvider.type`** — Recognizes `osdu` as a provider type but `get_data_provider_url()` falls through to empty string
3. **`STARTUP_GUIDE.md`** — Lists OSDU as "Cloud integration (coming soon)"

---

## 5. OSDU Services & API Contracts

### 5.1 Authentication (Azure ADME M23)

**Token Endpoint:** `https://login.microsoftonline.com/<tenant-id>/oauth2/token`

**Client Credentials Flow (service-to-service):**
```http
POST /oauth2/token HTTP/1.1
Host: login.microsoftonline.com/<tenant-id>
Content-Type: application/x-www-form-urlencoded

grant_type=client_credentials
&scope=<client-id>.default
&client_id=<client-id>
&client_secret=<client-secret>
&resource=<client-id>
```

**Response:**
```json
{
  "token_type": "Bearer",
  "expires_in": 86399,
  "access_token": "eyJ0eXAiOiJKV1Q..."
}
```

**Authorization Code Flow (user-interactive):**
1. Redirect to `https://login.microsoftonline.com/<tenant-id>/oauth2/v2.0/authorize`
2. User authenticates via Microsoft SSO
3. Exchange authorization code for tokens at `/oauth2/v2.0/token`
4. Returns `access_token` + `refresh_token`

**Required Headers (all OSDU API calls):**
```
Authorization: Bearer <access_token>
Data-Partition-Id: <partition_id>
Content-Type: application/json
```

### 5.2 Search Service

**Endpoint:** `POST /api/search/v2/query`

**Request:**
```json
{
  "kind": "osdu:wks:master-data--SeismicAcquisitionSurvey:1.2.0",
  "query": "data.Name: \"Volve\"",
  "offset": 0,
  "limit": 100,
  "returnedFields": ["id", "kind", "data.Name", "data.SpatialLocation"],
  "spatialFilter": {
    "field": "data.Location.Wgs84Coordinates",
    "byBoundingBox": {
      "topLeft": {"latitude": 59.5, "longitude": 1.5},
      "bottomRight": {"latitude": 58.5, "longitude": 2.5}
    }
  }
}
```

**Response:**
```json
{
  "results": [
    {
      "kind": "osdu:wks:master-data--SeismicAcquisitionSurvey:1.2.0",
      "id": "opendes:master-data--SeismicAcquisitionSurvey:volve-st0202",
      "data": {
        "Name": "Volve ST0202",
        "SpatialLocation": { ... }
      }
    }
  ],
  "totalCount": 1
}
```

**Key constraints:**
- `offset + limit` cannot exceed 10,000
- Default limit: 10, max: 1000
- For deep scroll: use `POST /api/search/v2/query_with_cursor` (cursor expires after 1 min)
- Indexing latency: ~30 seconds after ingestion
- Query syntax: Lucene-based (AND/OR/NOT, wildcards, ranges, nested arrays)

### 5.3 Storage Service

**Create/Update:** `PUT /api/storage/v2/records`

```json
[
  {
    "id": "opendes:work-product-component--Activity:unique-uuid",
    "kind": "osdu:wks:work-product-component--Activity:1.2.0",
    "acl": {
      "viewers": ["data.default.viewers@opendes.dataservices.energy"],
      "owners": ["data.default.owners@opendes.dataservices.energy"]
    },
    "legal": {
      "legaltags": ["opendes-public-usa-dataset"],
      "otherRelevantDataCountries": ["US"]
    },
    "ancestry": {
      "parents": ["opendes:work-product-component--Activity:parent-id:1"]
    },
    "data": { ... }
  }
]
```

**Other Operations:**
| Endpoint | Method | Purpose |
|----------|--------|---------|
| `/api/storage/v2/records/{id}` | GET | Retrieve latest version |
| `/api/storage/v2/records/{id}` | PATCH | Partial update (merge-patch+json) |
| `/api/storage/v2/records/{id}:delete` | DELETE | Logical delete (reversible) |
| `/api/storage/v2/records` | PATCH | Batch metadata updates (max 500) |

**Key fields:** `id`, `kind`, `acl` (required), `legal` (required), `ancestry` (lineage), `data` (domain payload).

### 5.4 Seismic DDMS (SDMS)

**Base path:** `/seistore-svc/api/v3`

**Key Endpoints:**
| Endpoint | Method | Purpose |
|----------|--------|---------|
| `/seistore-svc/api/v3/svcstatus` | GET | Health check |
| `/seistore-svc/api/v3/tenant/{partition}` | POST | Register tenant (once) |
| `/seistore-svc/api/v3/subproject/tenant/{partition}` | GET | List subprojects |
| `/seistore-svc/api/v3/dataset/tenant/{p}/subproject/{sp}/dataset/{name}` | GET | Get dataset metadata |

**OpenVDS Integration:**

Data access via `sd://` protocol in OpenVDS:
```
sd://<tenant>/<subproject>/<path>/<dataset>
```

OpenVDS Connection String:
```
SdAuthorityUrl=https://<base>/seistore-svc/api/v3;SdApiKey=<key>;SdToken=<token>
```

**This is the primary data access path.** REST endpoints are used for metadata discovery; actual trace/volume data goes through OpenVDS `sd://` URLs.

### 5.5 Activity Model

**Kind:** `osdu:wks:work-product-component--Activity:1.2.0`

**Record Structure:**
```json
{
  "id": "opendes:work-product-component--Activity:unique-uuid",
  "kind": "osdu:wks:work-product-component--Activity:1.2.0",
  "acl": { ... },
  "legal": { ... },
  "ancestry": {
    "parents": ["opendes:work-product-component--Activity:parent-uuid:1"]
  },
  "data": {
    "Name": "Seismic Metadata Query",
    "Description": "AI agent queried Volve survey metadata via OSDU Search",
    "ActivityTemplateID": "opendes:master-data--ActivityTemplate:AIOperation:1.0.0",
    "ParentActivityID": "opendes:work-product-component--Activity:session-root",
    "PriorActivityIDs": ["opendes:work-product-component--Activity:prev-step"],
    "Parameters": [
      {
        "Title": "Input Query",
        "Index": 0,
        "StringParameter": "Show me Volve survey metadata",
        "ParameterKindID": "osdu:reference-data--ParameterKind:input"
      },
      {
        "Title": "Output Record",
        "Index": 1,
        "DataObjectParameter": { "record_id": "..." },
        "ParameterKindID": "osdu:reference-data--ParameterKind:output"
      }
    ],
    "Source": "GeoAgent",
    "SoftwareSpecifications": [
      { "Name": "GeoAgent", "Version": "1.0" },
      { "Name": "Claude", "Version": "claude-sonnet-4-5-20250929" }
    ]
  }
}
```

**Lineage is tracked through two mechanisms:**
1. **Record ancestry:** `ancestry.parents` array linking child records to parent record IDs
2. **Activity chaining:** `ParentActivityID` (hierarchy) and `PriorActivityIDs` (sequence)

### 5.6 Schema Service

**Endpoint:** `GET/POST /api/schema-service/v1/schema`

Used to register custom schemas:
- `master-data--ActivityTemplate:AIOperation:1.0.0` (Part 1)
- `reference-data--VERITYValidationRule:1.0.0` (Part 2)
- VERITY extension property schemas (Part 2)

---

## 6. Part 1: OSDU Platform Integration

### Architecture — Target State

```
                    ┌───────────────────────────────┐
                    │        GeoAgent Frontend       │
                    │                                │
                    │  SettingsModal (+ OSDU tab)    │
                    │  SurveyMap (OSDU surveys)      │
                    │  VDSProfileSelector (sd://)    │
                    │  SystemStatus (OSDU health)    │
                    └──────────────┬─────────────────┘
                                   │
                    ┌──────────────▼─────────────────┐
                    │       FastAPI Backend           │
                    │                                 │
                    │  ┌───────────┐  ┌────────────┐ │
                    │  │ OSDU      │  │ OSDU       │ │
                    │  │ Client    │  │ Activity   │ │
                    │  │           │  │ Manager    │ │
                    │  │ .search() │  │            │ │
                    │  │ .store()  │  │ .create()  │ │
                    │  │ .sdms()   │  │ .link()    │ │
                    │  └─────┬─────┘  │ .query()   │ │
                    │        │        └──────┬─────┘ │
                    │  ┌─────▼─────┐         │       │
                    │  │ OSDU Auth │         │       │
                    │  │ (AzureAD) │         │       │
                    │  └─────┬─────┘         │       │
                    │        │               │       │
                    │  ┌─────▼───────────────▼─────┐ │
                    │  │     OSDU Tools (Claude)    │ │
                    │  │                            │ │
                    │  │  osdu_search_seismic       │ │
                    │  │  osdu_list_datasets        │ │
                    │  │  osdu_get_metadata         │ │
                    │  │  osdu_log_activity         │ │
                    │  │  osdu_get_lineage          │ │
                    │  └────────────────────────────┘ │
                    │                                 │
                    │  ┌────────────────────────────┐ │
                    │  │  MCP Client (existing)     │ │
                    │  │  + OSDU env vars for sd:// │ │
                    │  └──────────┬─────────────────┘ │
                    └─────────────┼───────────────────┘
                                  │
                    ┌─────────────▼───────────────────┐
                    │  Docker: OpenVDS MCP Server      │
                    │                                  │
                    │  env: SD_AUTHORITY_URL=...        │
                    │       SD_TOKEN=<refreshed>       │
                    │                                  │
                    │  Handles: sd://<tenant>/<sub>/... │
                    └──────────┬───────────────────────┘
                               │
                    ┌──────────▼───────────────────────┐
                    │    Azure ADME (OSDU Instance)     │
                    │                                   │
                    │  Search Service     Storage Svc   │
                    │  Seismic DDMS       Schema Svc    │
                    └───────────────────────────────────┘
```

### New Files (Part 1)

| File | Purpose | Est. Lines |
|------|---------|-----------|
| `backend/app/osdu_auth.py` | Token provider abstraction + Azure AD impl | 150-200 |
| `backend/app/osdu_client.py` | Core async HTTP client (Search + Storage + SDMS) | 400-500 |
| `backend/app/osdu_activity.py` | Activity record creation, linking, querying | 300-400 |
| `backend/app/api/osdu_tools.py` | Claude tool definitions + dispatch | 400-500 |
| `frontend/src/components/OSDUSettingsTab.tsx` | OSDU settings tab content | 200-250 |

### Modified Files (Part 1)

| File | Change |
|------|--------|
| `backend/app/settings_store.py` | Add `OSDUSettings` model, `osdu` namespace in JSON |
| `backend/app/main.py` | Register OSDU router, add health endpoint |
| `backend/app/api/chat.py` | Add `osdu_*` tool prefix routing |
| `backend/app/api/settings.py` | Add OSDU auth endpoints (token exchange, test connection) |
| `backend/app/mcp_client.py` | Pass OSDU env vars to Docker container on `sd://` profile |
| `backend/vds-profiles.json` | Populate OSDU profile (enabled, connection params) |
| `backend/geoagent-settings.json` | Add `osdu` config section |
| `frontend/src/components/SettingsModal.tsx` | Add third tab for OSDU |
| `frontend/src/components/VDSProfileSelector.tsx` | Handle OSDU profile display |
| `frontend/src/components/SystemStatusPanel.tsx` | Add OSDU health card |
| `frontend/src/components/SurveyMap.tsx` | OSDU source badge on surveys |

### Phase-by-Phase Breakdown

#### Phase 1: Foundation — Client & Auth (8-10 days)

| # | Task | Est. | Complexity | Details |
|---|------|------|------------|---------|
| 1.1 | `osdu_auth.py` — Azure AD token provider | 3d | Medium | `AzureADTokenProvider` with `client_credentials` and `auth_code` grant. Token caching with TTL. Auto-refresh on 401. Follows existing DataHub SSO pattern in `settings.py:_datahub_tokens`. |
| 1.2 | `osdu_client.py` — Core async HTTP client | 3d | Medium | httpx-based async client. Partition header injection. Retry with exponential backoff. Error classification (401 -> refresh, 403 -> permission, 404 -> not found, 5xx -> retry). Wraps Search + Storage + Schema. Singleton pattern matching `scaleout_client.py`. |
| 1.3 | `settings_store.py` — OSDU config namespace | 1d | Low | Add `OSDUSettings` Pydantic model: `url`, `partition_id`, `tenant_id`, `client_id`, `auth_type` (azure_ad/manual_token). Extend `GeoAgentSettings`. Persist in `geoagent-settings.json`. |
| 1.4 | `SettingsModal.tsx` — OSDU tab | 2d | Low-Med | Third tab: OSDU URL, partition ID, Azure AD client ID / tenant ID / client secret fields, auth method dropdown, "Test Connection" button. Follow existing DataHub tab pattern. |
| 1.5 | Integration tests — auth + client | 1d | Medium | Mock OSDU endpoints with `httpx` mock transport. Test 401 refresh flow. Test partition header injection. Test retry behavior. |

#### Phase 2: Seismic Data via OSDU (10-14 days)

| # | Task | Est. | Complexity | Details |
|---|------|------|------------|---------|
| 2.1 | Search Service — seismic survey discovery | 2d | Medium | `osdu_client.search_seismic_surveys(name, spatial_filter)`. Query kind `master-data--SeismicAcquisitionSurvey:1.2.0`. Map OSDU response to existing `VDSSurvey` shape for frontend compatibility. Handle pagination (offset/limit, max 10k). |
| 2.2 | Seismic DDMS — dataset listing + metadata | 3d | Med-High | Different URL pattern (`/seistore-svc/api/v3/`). Tenant registration check (POST once). Subproject enumeration. Dataset listing with metadata. Must handle the fact that SDMS API structure differs from other OSDU services. |
| 2.3 | OpenVDS `sd://` in Docker container | 4d | **HIGH** | **Critical path.** Three sub-tasks: (a) Verify OpenVDS SDK version in Docker image supports `SdAuthorityUrl` connection strings. (b) Modify MCP client to pass `SD_AUTHORITY_URL`, `SD_API_KEY`, `SD_TOKEN` as env vars to `docker exec`. (c) Modify `openvds_mcp_server.py` to accept `sd://` URLs alongside local paths. (d) Handle token refresh inside container (token has ~24h TTL, but long sessions need re-injection). **Requires Docker image rebuild.** |
| 2.4 | VDS Profile — activate OSDU profile | 2d | Medium | `vds-profiles.json` OSDU stub -> functional. On profile switch to OSDU: construct `sd://` base path from settings, pass OSDU connection env vars to Docker via `mcp_client.py`, verify connectivity. |
| 2.5 | Claude tools — seismic tools | 2d | Low-Med | Three tools: `osdu_search_seismic` (search surveys), `osdu_list_datasets` (list VDS in subproject), `osdu_get_metadata` (get survey/dataset details). Tool definitions + dispatch in `chat.py` following `scaleout_tools.py` pattern. |
| 2.6 | Frontend — OSDU survey display | 1d | Low | `SurveyMap` already renders `VDSSurvey[]`. Ensure OSDU surveys produce identical shape. Add visual badge distinguishing OSDU-sourced vs local surveys. |

#### Phase 3: Activity Model & Lineage (10-13 days)

| # | Task | Est. | Complexity | Details |
|---|------|------|------------|---------|
| 3.1 | Schema registration — AI Activity Template | 2d | Medium | Register `master-data--ActivityTemplate:AIOperation:1.0.0` with OSDU Schema Service. Define parameter signatures: InferenceTier, ModelIdentifier, ModelVersion, InputQuery, OutputRecords. This is a one-time setup per OSDU instance but needs tooling to automate. |
| 3.2 | `osdu_activity.py` — Activity record builder | 3d | Med-High | Build compliant `Activity:1.2.0` records. Handle: ACL construction (need viewer/owner groups from settings), legal tag assignment, ancestry linking, parameter serialization (DataObject, String, Integer types). Provide builder pattern: `ActivityBuilder().with_template(id).with_input(record).with_parent(activity_id).build()`. |
| 3.3 | Activity logging hooks in chat pipeline | 3d | Med-High | Instrument the tool dispatch loop in `chat.py`. **Configurable granularity per interaction:** `off` (no logging), `summary` (one Activity per conversation turn), `full` (one Activity per tool call, matching demo's ~9 nodes per query). Fire-and-forget async writes via `asyncio.create_task()` with error swallowing — must not degrade chat streaming performance. |
| 3.4 | Lineage query — walk ancestry chain | 2d | Medium | Recursive traversal of `ancestry.parents` + `PriorActivityIDs`. Build structured DAG (nodes + edges). Pagination-aware (a deep lineage chain may span many records). Return format compatible with future frontend DAG visualization. |
| 3.5 | Claude tools — activity tools | 2d | Low-Med | Two tools: `osdu_log_activity` (explicitly log an activity with custom parameters), `osdu_get_lineage` (retrieve lineage DAG for a record/activity). |

#### Phase 4: Robustness (6-8 days)

| # | Task | Est. | Complexity | Details |
|---|------|------|------------|---------|
| 4.1 | Token lifecycle — multi-service coordination | 2d | Medium | Search, Storage, and SDMS all need valid tokens simultaneously. Centralize token refresh in `osdu_auth.py`. Handle race conditions (multiple concurrent requests triggering refresh). Token pre-refresh at 80% TTL to avoid mid-request expiry. |
| 4.2 | Error handling + graceful degradation | 2d | Medium | Circuit breaker pattern for OSDU services. If OSDU is down: serve cached survey metadata, disable activity logging gracefully, show clear status in SystemStatusPanel. Timeout management (OSDU Search can be slow). |
| 4.3 | Docker image update for `sd://` | 1d | Medium | Verify OpenVDS SDK version supports `SdAuthorityUrl`. If not, upgrade SDK in Dockerfile. Rebuild and test. **This is a potential blocker — investigate early.** |
| 4.4 | System status — OSDU health | 0.5d | Low | Add OSDU to `SystemStatusPanel`. Ping Search Service health endpoint. Show connection state, partition ID, auth status. |
| 4.5 | E2E testing with live ADME | 2d | Med-High | Against the Azure ADME instance with Volve data. Full flow: settings config -> survey search -> dataset listing -> trace access via `sd://` -> activity logging -> lineage query. |

### Part 1 Effort Summary

| Phase | Days | Key Deliverable |
|-------|------|----------------|
| Phase 1: Foundation | 8-10 | OSDU client + auth + settings UI |
| Phase 2: Seismic Data | 10-14 | Survey discovery + VDS access via `sd://` |
| Phase 3: Activity Model | 10-13 | Activity logging + lineage tracking |
| Phase 4: Robustness | 6-8 | Production-grade error handling + E2E |
| **Total Part 1** | **34-45** | **GeoAgent is OSDU-native** |

---

## 7. Part 2: VERITY Governance Layer

**Prerequisite:** Part 1 complete. OSDU client operational, Activities being logged, seismic data accessible via `sd://`.

### Architecture

```
Claude's AI Interpretation (text output)
        |
        v
+-----------------------------------------------+
|  Tier 1: Deterministic Rule Engine             |
|  (No AI -- pure pattern matching + state)      |
|                                                |
|  - Formation name extraction (spaCy NER        |
|    or regex against OSDU reference data)        |
|  - Evidence trail check (was well DDMS          |
|    called? check Activity log)                  |
|  - Polarity convention presence check           |
|  - Unit consistency check (ft vs m)             |
|  - CRS reference check                         |
|                                                |
|  Input: text + activity_log + osdu_records     |
|  Output: PASS/FAIL per rule + violation IDs    |
+----------------------+------------------------+
                       |
                       v
+-----------------------------------------------+
|  Tier 2: Ground Truth Cross-Reference          |
|  (No AI -- OSDU query verification)            |
|                                                |
|  - Does cited formation exist in OSDU          |
|    reference data for this basin/field?         |
|  - Does cited depth range match OSDU           |
|    well log formation tops?                     |
|  - Does cited survey name match OSDU           |
|    SeismicAcquisitionSurvey records?            |
|                                                |
|  Input: extracted claims + OSDU Search API     |
|  Output: VERIFIED/UNVERIFIED per claim         |
+----------------------+------------------------+
                       |
                       v
+-----------------------------------------------+
|  Tier 3: Dempster-Shafer Confidence Engine     |
|  (Pure math -- no AI)                          |
|                                                |
|  - Combine evidence from Tier 1 + Tier 2      |
|  - Compute mass functions m(H), m(!H), m(T)   |
|  - Calculate Belief, Plausibility, K            |
|  - Flag high ignorance gap (m(T) > 0.3)        |
|                                                |
|  Input: validation results as evidence         |
|  Output: DS confidence interval                |
+-----------------------------------------------+
```

### Why No AI Self-Validation

A critical architectural decision: the validation engine does **not** use Claude to validate its own output. This avoids circular reasoning ("drinking its own Kool-Aid").

The three VERITY rule types from the demo script are all verifiable without AI judgment:

| Rule | What It Checks | Verification Method |
|------|---------------|-------------------|
| **VR-C02**: Formation name without well tie | Did the AI name a formation AND was well data actually accessed? | **Deterministic.** (1) NER/regex extracts formation names from text. (2) Check Activity log — was Wellbore DDMS tool called? Boolean. |
| **VR-C04**: Geological inference without qualification | Does text contain unhedged geological claims? | **Pattern matching.** Geological term + assertive verb ("is", "shows") without hedging ("may", "suggests", "consistent with"). spaCy + regex covers ~85%. |
| **VR-W04**: No polarity convention specified | When discussing reflectors, is polarity mentioned? | **Fully deterministic.** If text contains "peak"/"trough"/"reflector" -> check for "SEG normal"/"reverse"/"zero-phase". |

Each check has a ground truth source that is NOT Claude:
- OSDU records (formations, wells, surveys)
- Activity log (what tools were actually called)
- The text itself (structural properties, not semantic quality)

**Auto-remediation does use Claude** — but legitimately. It's a new prompt with new constraints ("Your answer referenced X but no well data confirms it. Either verify via well data or state it's unverified."), producing a new interpretation that goes through validation again. The Activity model captures this as a separate lineage node.

### How VERITY Layers on Existing SeismicCop

```
Existing SeismicCop (unchanged)
    |
    +-- CRS consistency checks              -> Maps to Tier 1
    +-- Survey bounds verification           -> Maps to Tier 1
    +-- Statistics accuracy                  -> Maps to Tier 2

New VERITY Validator (additive)
    |
    +-- Formation citation tracking          -> Tier 1 + Tier 2 (OSDU cross-ref)
    +-- Evidence trail verification          -> Tier 1 (Activity log)
    +-- Qualification language check          -> Tier 1 (spaCy/regex)
    +-- Polarity convention check             -> Tier 1 (regex)
    +-- DS Confidence computation             -> Tier 3 (math)
    +-- VERITY extensions on Activity records -> Storage Service write
```

### Phase-by-Phase Breakdown

| # | Task | Est. | Details |
|---|------|------|---------|
| V1 | Validation rule schema + OSDU reference data | 3d | Register `reference-data--VERITYValidationRule:1.0.0` with Schema Service. Create rule records (VR-C02, VR-C04, VR-W04, etc.) in OSDU Storage. Build rule loader with TTL cache. |
| V2 | Deterministic rule engine (Tier 1) | 4d | spaCy NER for formation/geological term extraction. Regex patterns for assertive vs hedged language. Evidence trail checker (query Activity log). Polarity convention detector. Unit consistency checker. |
| V3 | OSDU ground truth cross-reference (Tier 2) | 3d | Cross-reference extracted claims against OSDU Search. Formation names vs reference data. Survey names vs SeismicAcquisitionSurvey records. Depth ranges vs well formation tops (when available). |
| V4 | Dempster-Shafer confidence engine (Tier 3) | 2d | Implement DS mass function combination. Compute m(H), m(not-H), m(Theta), Belief, Plausibility, conflict factor K, ignorance gap. Edge case handling for high-K scenarios. |
| V5 | VERITY extension properties on Activity records | 2d | Add `verity:DempsterShafer`, `verity:ValidationResult`, `verity:DataAccessState`, `verity:RemediationChain` to Activity records. Register extension schemas with OSDU Schema Service. |
| V6 | Auto-remediation pipeline | 3d | On validation failure: build remediation prompt with specific constraints. Re-invoke Claude. Track as new Activity node linked to original. Loop: Interpretation -> Validation -> Remediation -> Re-interpretation -> Re-validation. Max 2 remediation cycles. |
| V7 | Data access state machine | 2d | Progressive access states: `METADATA_ONLY` -> `TARGETED_ACCESS` -> `FULL_VOLUME`. Track transitions in Activity records. Gate data access based on current state (start with metadata only, escalate to traces only when needed). |
| V8 | Lineage DAG panel (frontend) | 3d | New `LineagePanel.tsx` as right-panel option. DAG visualization with nodes (Activity records) and edges (parent-child). Clickable nodes showing Activity details, DS confidence, validation results. Library: `reactflow` or custom SVG. |
| V9 | Confidence badge on AI responses | 1d | Inline DS belief/plausibility display below Claude's response. Color-coded: green (>70% belief), yellow (40-70%), red (<40%). Ignorance gap indicator. |
| V10 | Integration with existing SeismicCop | 1d | Wire VERITY validator into `ValidationWrapper`. SeismicCop runs first (structural checks), VERITY runs second (governance checks). Combined report in validation footer. |
| V11 | E2E testing — full demo flow | 3d | Execute complete VERITY demo script: metadata query -> state transition -> AI interpretation -> validation -> remediation -> confidence scoring -> lineage DAG. Against live ADME with Volve data. |

### Part 2 Effort Summary

| Phase | Days |
|-------|------|
| V1-V2: Rule engine + schema | 7 |
| V3-V4: Cross-reference + DS confidence | 5 |
| V5-V7: Extensions + remediation + state machine | 7 |
| V8-V9: Frontend (lineage + confidence) | 4 |
| V10-V11: Integration + E2E | 4 |
| **Total Part 2** | **25-32** |

---

## 8. Validation Architecture — The Self-Grading Problem

### Problem Statement

Using Claude to validate its own interpretation output creates circular reasoning. If Claude hallucinated a formation name, it will likely "validate" that same hallucination when asked to review its own work.

### Solution: Three-Tier Deterministic Validation

Every validation check has a **ground truth source external to Claude**:

| Validation Check | Ground Truth Source | Method |
|-----------------|-------------------|--------|
| Formation cited without evidence | OSDU Activity log (was Well DDMS called?) | Boolean state check |
| Formation name validity | OSDU reference-data (does formation exist for this basin?) | Search API query |
| Unqualified geological inference | Text structure (assertive verb + geological term) | spaCy dependency parsing + regex |
| Missing polarity convention | Text content (reflector discussion without polarity) | Keyword regex |
| Depth/range accuracy | OSDU dataset metadata (survey bounds) | Numeric comparison |
| CRS consistency | VDS metadata (EPSG code) | Existing SeismicCop check |

### Accuracy by Approach

| Approach | Accuracy | Latency | Self-Grading? | Recommended |
|----------|----------|---------|---------------|-------------|
| Regex patterns | ~70% | <1ms | No | For simple rules (VR-W04) |
| spaCy dependency parsing | ~85% | ~50ms | No | For linguistic rules (VR-C04) |
| Small local model (Qwen3 30B) | ~92% | ~2s | No (different model) | Future escalation if needed |
| Claude self-validates | ~95% | ~3s + API cost | **Yes** | **Not recommended** |

**Recommendation:** Start with regex + spaCy (covers all demo rules at 85%+ accuracy). The demo has controlled inputs so 85% is sufficient. If higher accuracy is needed later, Qwen3 30B (already in the demo script as "local tier") validates a different model's output — no circular reasoning.

### Remediation Is Not Self-Grading

Auto-remediation (Step 4 of the VERITY demo) legitimately uses Claude because it's not self-assessment — it's a **new prompt with new constraints**:

> "Your answer referenced the Ty Formation but no well data was accessed to confirm this. Either (a) access well F-11 formation tops to verify, or (b) explicitly state the formation identification is unverified."

This produces a **new interpretation** that goes through the validation engine again. The Activity model captures this as separate lineage nodes: `Interpretation_001 -> Validation_001 -> Remediation -> Interpretation_002 -> Validation_002`.

---

## 9. Risk Assessment

### High Risks

| Risk | Impact | Likelihood | Mitigation |
|------|--------|-----------|------------|
| **OpenVDS `sd://` protocol not supported in current Docker image** | Blocker for all seismic data access via OSDU. Phase 2.3 would need complete rearchitecting (HTTP proxy instead of native VDS). | Medium | **Investigate in Week 1.** Run `VDSCopy --help` in container to check for `sd://` support. Check OpenVDS SDK version. If unsupported, upgrade SDK in Dockerfile before any other work. |
| **OSDU instance data readiness** | Can't develop or test without Volve seismic ingested as VDS in OSDU SDMS. | Medium | Confirm Volve data is ingested in ADME instance before starting Phase 2. Have a fallback dataset identified. |
| **ADME M23 API compatibility** | Some Activity Model features or Schema Service behaviors may differ from M24+ documentation. | Low-Med | Test against actual M23 instance early. Have schema registration scripts ready to adapt. |

### Medium Risks

| Risk | Impact | Likelihood | Mitigation |
|------|--------|-----------|------------|
| **Token refresh in Docker container** | Long chat sessions may hit token expiry for `sd://` connections inside the container. | Medium | Implement token re-injection on each MCP tool call. Or: short-lived token + refresh before each `docker exec`. |
| **Chat performance degradation from Activity logging** | Writing Activity records on every tool call adds latency to the streaming chat loop. | Medium | Fire-and-forget async writes. Configurable granularity (off/summary/full). Batch writes where possible. |
| **SDMS API inconsistencies across deployments** | SDMS uses different URL patterns and may behave differently on Azure vs AWS. | Low-Med | Abstract SDMS behind its own method set in `osdu_client.py`. Test against target ADME deployment specifically. |
| **spaCy model size in Docker** | spaCy English models (`en_core_web_sm` ~12MB, `en_core_web_trf` ~400MB) add to image size. | Low | Use `en_core_web_sm` for Part 2. Sufficient for dependency parsing of geological text. |

### Low Risks

| Risk | Impact | Likelihood | Mitigation |
|------|--------|-----------|------------|
| Frontend integration | Additive changes only. New tab, new panel, new badges. | Low | Standard React patterns already established in codebase. |
| Settings persistence | Well-established pattern in `settings_store.py`. | Low | Copy DataHub/ScaleOut pattern exactly. |
| Claude tool integration | Tool dispatch is prefix-based, well-documented. | Low | Follow `scaleout_tools.py` pattern. |

---

## 10. Dependencies & Prerequisites

### Before Development Starts

| # | Prerequisite | Needed By | Status |
|---|-------------|-----------|--------|
| 1 | **OSDU ADME instance access** — URL, data partition ID | Phase 1.1 | TBD |
| 2 | **Azure AD credentials** — tenant_id, client_id, client_secret | Phase 1.1 | TBD |
| 3 | **Volve seismic data ingested** — VDS format in Seismic DDMS | Phase 2.1 | TBD |
| 4 | **ADME milestone version confirmed** — M23 Activity schema support | Phase 3.1 | TBD |
| 5 | **OpenVDS SDK version check** — `sd://` support in Docker image | Phase 2.3 | **Investigate Week 1** |
| 6 | **Legal tags created** — at least one in OSDU instance | Phase 3.2 | TBD |
| 7 | **ACL groups configured** — service principal in `users.datalake.editors` | Phase 3.2 | TBD |
| 8 | **OSDU endpoints and auth context** — to be provided by Raghu | Phase 1.1 | Pending |

### External Dependencies

| Dependency | Used By | Notes |
|-----------|---------|-------|
| Azure AD (login.microsoftonline.com) | Auth | Standard Microsoft identity platform |
| OSDU ADME instance | All OSDU operations | Must be reachable from dev machine / deployment |
| OpenVDS SDK with SDMS support | Phase 2.3 | May need Docker image rebuild |
| spaCy English model | Part 2: VERITY | `pip install spacy && python -m spacy download en_core_web_sm` |

---

## 11. Combined Timeline

```
PART 1: OSDU PLATFORM INTEGRATION
==================================

Week 1-2    Phase 1: Foundation
            [1.1] Azure AD token provider
            [1.2] Core OSDU HTTP client
            [1.3] Settings store extension
            *** PARALLEL: Investigate OpenVDS sd:// support (2.3 risk) ***

Week 3      Phase 1 contd + Phase 2 start
            [1.4] Settings UI - OSDU tab
            [1.5] Integration tests
            [2.1] Search Service - seismic survey discovery

Week 4-5    Phase 2: Seismic Data
            [2.2] Seismic DDMS - dataset listing
            [2.3] OpenVDS sd:// in Docker container  <<< CRITICAL PATH
            [2.4] VDS Profile activation

Week 6      Phase 2 contd + Phase 3 start
            [2.5] Claude tools - seismic
            [2.6] Frontend - OSDU surveys
            [3.1] Schema registration - AI Activity Template

Week 7-8    Phase 3: Activity Model & Lineage
            [3.2] Activity record builder
            [3.3] Activity logging hooks in chat pipeline
            [3.4] Lineage query

Week 9      Phase 3 contd + Phase 4
            [3.5] Claude tools - activity
            [4.1] Token lifecycle management
            [4.2] Error handling + graceful degradation
            [4.3] Docker image update
            [4.4] System status - OSDU health
            [4.5] E2E testing with live ADME

            --- PART 1 COMPLETE: GeoAgent is OSDU-native ---


PART 2: VERITY GOVERNANCE LAYER
================================

Week 10     [V1] Validation rule schema + OSDU reference data
            [V2] Deterministic rule engine (spaCy + regex)

Week 11     [V2] Rule engine contd
            [V3] OSDU ground truth cross-reference
            [V4] Dempster-Shafer confidence engine

Week 12     [V5] VERITY extension properties on Activity records
            [V6] Auto-remediation pipeline

Week 13     [V7] Data access state machine
            [V8] Lineage DAG panel (frontend)

Week 14     [V9] Confidence badge on responses
            [V10] Integration with SeismicCop
            [V11] E2E testing - full demo flow

            --- PART 2 COMPLETE: VERITY governance operational ---


TOTAL: ~14-16 weeks (single developer)
       ~9-11 weeks (two developers, parallelized)
```

### Parallelization Strategy (2 Developers)

| Developer | Focus | Weeks |
|-----------|-------|-------|
| **Backend Dev** | Phases 1, 2.1-2.4, 3.1-3.5, 4.1-4.3, 4.5, V1-V7, V10-V11 | 9-11 |
| **Frontend + Tools Dev** | Phases 1.4, 2.5-2.6, 4.4, V8-V9, integration testing | 5-7 |

---

## 12. Architectural Decision Record

| # | Decision | Rationale | Date |
|---|----------|-----------|------|
| ADR-001 | **Azure ADME M23 first**, AWS EDI later | Matches target deployment. Avoids dual-auth complexity upfront. EDI support can be added by implementing `AWSCognitoTokenProvider` in `osdu_auth.py`. | Mar 2026 |
| ADR-002 | **OpenVDS `sd://` for data access**, REST for metadata | Leverages existing OpenVDS investment. Native VDS streaming is faster than REST-based trace retrieval. REST endpoints for metadata discovery (survey search, dataset listing) where `sd://` doesn't apply. | Mar 2026 |
| ADR-003 | **Activity logging granularity is configurable per interaction** | Options: `off`, `summary` (one Activity per turn), `full` (one per tool call). Allows users to control overhead. Default: `summary`. Demo mode: `full`. | Mar 2026 |
| ADR-004 | **No AI self-validation** — deterministic rule engine only | Claude validating its own output is circular reasoning. VERITY rules check structural/evidentiary properties against OSDU ground truth. spaCy + regex for NLP rules (~85% accuracy). Qwen3 30B as future escalation path if needed. | Mar 2026 |
| ADR-005 | **Register custom schemas with OSDU Schema Service** | No shortcuts for demo. VERITY schemas (ActivityTemplate, ValidationRule, extension properties) registered formally. Enables OSDU-native queries and ensures compliance with OSDU governance model. | Mar 2026 |
| ADR-006 | **Split into Part 1 (Platform) and Part 2 (Governance)** | Clean separation of concerns. Part 1 delivers standalone value (OSDU-native seismic access). Part 2 builds on stable platform layer. Enables parallel development. | Mar 2026 |

---

## Appendix A: VERITY Demo Script Mapping

How each demo step maps to the implementation:

| Demo Step | Duration | Part 1 Tasks | Part 2 Tasks |
|-----------|----------|-------------|-------------|
| 1. Metadata Query via OSDU Search | 3 min | 2.1, 2.5 (search + tools) | V5 (Activity with low DS confidence) |
| 2. State Transition to Targeted Access | 4 min | 2.3, 2.4 (sd:// + VDS profile) | V7 (state machine) |
| 3. AI Interpretation + Validation | 4 min | 3.3 (Activity logging) | V1, V2, V3 (rule engine) |
| 4. Auto-Remediation via OSDU | 3 min | 3.2, 3.3 (Activity chaining) | V6 (remediation pipeline) |
| 5. Confidence Scoring | 3 min | — | V4, V5 (DS engine + extensions) |
| 6. OSDU Lineage Visualization | 3 min | 3.4 (lineage query) | V8 (DAG panel) |

## Appendix B: OSDU Kind References

Kinds used in this integration:

| Kind | Service | Purpose |
|------|---------|---------|
| `osdu:wks:master-data--SeismicAcquisitionSurvey:1.2.0` | Search | Discover seismic surveys |
| `osdu:wks:work-product-component--SeismicTraceData:1.1.0` | Search | Discover seismic datasets |
| `osdu:wks:work-product-component--Activity:1.2.0` | Storage | Log AI operations |
| `osdu:wks:master-data--ActivityTemplate:1.0.0` | Storage | Define AI operation templates |
| `osdu:wks:reference-data--VERITYValidationRule:1.0.0` | Storage | Store validation rules (Part 2) |
| `osdu:wks:reference-data--ParameterKind:1.0.0` | Search | Parameter type reference |
| `osdu:wks:reference-data--ExistenceKind:1.0.0` | Search | Record lifecycle state |

## Appendix C: File Inventory

### New Files

| File | Part | Purpose |
|------|------|---------|
| `backend/app/osdu_auth.py` | 1 | Token provider (Azure AD) |
| `backend/app/osdu_client.py` | 1 | Core OSDU HTTP client |
| `backend/app/osdu_activity.py` | 1 | Activity record management |
| `backend/app/api/osdu_tools.py` | 1 | Claude tool definitions |
| `frontend/src/components/OSDUSettingsTab.tsx` | 1 | OSDU settings UI |
| `backend/app/osdu_validation.py` | 2 | VERITY validation engine |
| `frontend/src/components/LineagePanel.tsx` | 2 | DAG visualization |
| `frontend/src/components/ConfidenceBadge.tsx` | 2 | DS confidence display |

### Modified Files

| File | Part | Change |
|------|------|--------|
| `backend/app/settings_store.py` | 1 | Add OSDUSettings namespace |
| `backend/app/main.py` | 1 | Register OSDU router |
| `backend/app/api/chat.py` | 1 | Add osdu_* tool dispatch |
| `backend/app/api/settings.py` | 1 | Add OSDU auth endpoints |
| `backend/app/mcp_client.py` | 1 | Pass OSDU env vars to Docker |
| `backend/vds-profiles.json` | 1 | Populate OSDU profile |
| `backend/geoagent-settings.json` | 1 | Add osdu config section |
| `frontend/src/components/SettingsModal.tsx` | 1 | Add OSDU tab |
| `frontend/src/components/VDSProfileSelector.tsx` | 1 | OSDU profile handling |
| `frontend/src/components/SystemStatusPanel.tsx` | 1 | OSDU health card |
| `frontend/src/components/SurveyMap.tsx` | 1 | OSDU source badge |
| `frontend/src/pages/ChatPage.tsx` | 2 | Add lineage panel toggle |
| `backend/app/validation_wrapper.py` | 2 | Wire VERITY on top of SeismicCop |
