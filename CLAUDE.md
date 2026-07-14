# GeoAgent / VERITY — Project CLAUDE.md

## RULE #1 — Tool-Backed Evidence Only (MANDATORY)

Claude MUST NOT make interpretive claims (fault presence, anomaly characterization, formation identification, etc.) unless MCP compute tools have provided the quantitative values that support that claim. If the required compute tool does not exist, Claude must say so — never substitute visual interpretation of an image for a missing computation. This is the core VERITY principle: **all evidence flows through tools → mass functions → DS combination → lineage**. The interpretation node is a **validation gate** (disbelief-only, transparent when rules pass) — it never generates positive belief. Only tool-backed evidence produces belief.

When building new features: **always check whether the required compute tools exist before implementing the feature.** If tools are missing, flag it immediately — do not proceed with a feature that would force Claude to "eyeball" results. Create the compute tools first.

**Well-data source of truth (decided 2026-05-28, Phase 10):** for formation markers and
checkshots, the raw `*_Marker.txt` / `Well_Checkshots/*` files under the Volve well repo are
authoritative. OSDU `WellboreMarkerSet` records are a **lossy derivative** — they drop
`occurrence` and FP/NR flags, store only name + MD, and inherit the marker-parser truncation
bug (so a `MarkerName:Hugin*` search silently misses `15/9-17`). Formation-interval resolution
reads raw files, not OSDU; OSDU is at most a secondary cross-check. Spec:
`docs/PHASE10_FORMATION_INTERVAL_SDD.md`.

## RULE #2 — Real Data System Tests (MANDATORY)

Any change that touches seismic compute tools, MCP tool registration, mass function routing, or the chat interceptor **must** include a system-level test against real seismic data via OSDU/SDMS. Never rely solely on mocked tool results or synthetic numpy arrays for final validation. The system test must exercise the full pipeline: MCP tool call → compute agent → real VDS data → tool result → interceptor → mass function → non-passthrough belief.

**Primary test survey:** `sd://opendes/converter/VolveCompressedWithCRS` (North Sea Volve field, has CRS metadata).
**SDMS endpoint:** `https://bluwareadme.energy.azure.com/seistore-svc/api/v3`, partition `opendes`.

Mark system tests with `@pytest.mark.system` so they can be run selectively (they require OSDU connectivity and auth).

## RULE #3 — Demo Scenario Regression Tests (MANDATORY)

Any change that touches mass functions, DS combination logic, the chat interceptor, or the validation pipeline **must** pass the demo scenario regression tests in `verity/tests/test_demo_scenarios.py`. These tests verify structural properties (monotonic confidence, conflict detection, anti-hallucination blocking, correlated source discounting) AND baseline values computed from the real pipeline.

**Baselines are computed, not invented.** Run `python3 -m verity.tests.compute_demo_baselines` to recompute baselines after intentional changes. Update the `_S*_BASELINES` dicts in `test_demo_scenarios.py` with the new values. Never hand-pick thresholds to make tests pass — the baselines must come from the computation script.

## Test Levels and When to Run

| Level | Marker | Command | When to run |
|-------|--------|---------|-------------|
| **Unit** | (none) | `pytest verity/tests/ tests/test_well_tie_agent.py` | Every change — pure math, algorithms, enforcement logic. < 1s. |
| **Integration** | (none) | `pytest mcp-ui-client/backend/tests/` | Every change — API endpoints with mocked OSDU. < 1s. |
| **System** | `@pytest.mark.system` | `pytest -m system` | Before merge, after any tool/pipeline/DDMS change. Hits real OSDU. ~13s. |
| **Eval** | `@pytest.mark.eval` | `pytest -m eval` | Pre-demo, pre-release, after chat handler or validation changes. Claude in the loop. ~8 min, ~$1-3. |

**When the user says "run eval tests"**: run BOTH system AND eval levels (`pytest -m "system or eval"`).

**Proactively suggest running system+eval tests when:**
- Any change to the chat handler, validation wrapper, or chat interceptor
- Any change to mass functions, DS combination, or rule engine
- Any change to MCP tool definitions or compute agents
- Before a demo or release
- After fixing a bug found by an eval test

**Key test files:**
- `verity/tests/test_demo_scenarios.py` — unit-level DS math (20 tests, 0.05s)
- `tests/test_well_tie_agent.py` — well tie algorithm (15 tests)
- `tests/test_well_tie_system.py` — full pipeline with real OSDU data (9 tests, @system)
- `tests/test_demo_scenarios_eval.py` — Claude-in-the-loop demo scenarios (5 tests, @eval)
- `mcp-ui-client/backend/tests/test_chat_validation.py` — enforcement blocking + remediation (9 tests)
- `mcp-ui-client/backend/tests/test_osdu_tools.py` — OSDU API with mocks (24 tests)

## Gotchas

- MCP server `src/` is mounted RO into Docker (`./src:/app/src:ro`). Code changes are live on disk but the running Python process has old code in memory — restart the stack via `./start-all.sh` to reload. Use `./start-all.sh --rebuild` only when dependencies change (requirements.txt, Dockerfile).
- VDS tolerance: Tol=1 ≈ 8-bit. TrueLossless (not "TrueLossless**e**"). Higher tolerance narrows preserved frequency band like a bandpass filter.
- No AI self-validation (ADR-004) — all validation is deterministic rules + DS math. Auto-remediation uses Claude with a *new* prompt and constraints, not self-grading.
- Remediated Activity Instances carry higher m(Θ) than non-remediated (residual uncertainty from initial failure).
- SeismicCop (existing codebase) maps to Tier 1 validation rules in VERITY.
- ScaleOut branch: `IntegrateScaleOut`. API spec: `scaleout.json` (OpenAPI 3.1.0, v4.1.0).
- ScaleOut deployment: `https://aws-tanmoy-hackathon.cloud.bluware.com/`, Basic Auth (`scaleout`/`thebest`).

## VERITY Framework — Quick Reference

Patent: US Provisional No. 64/002778 (filed March 11, 2026). Full spec: `Verity_patent.docx`.
Title: "System and Method for Validated Subsurface Data Interpretation Using Multi-Tier AI Inference and Provenance Tracking."

**9 Components** (full detail: `docs/verity-architecture.md`):

1. Metadata Extraction & Indexing (Elasticsearch)
2. Local Inference Engine (WebGPU/WASM, Ollama, llama.cpp, Docker)
3. Cloud Inference Layer (Claude)
4. Cloud-Burst Compute (Modal, AWS Batch — FWI, RTM, spectral decomp)
5. Domain-Specific Inference Router — progressive data access state machine:
   - Metadata-only → Targeted traces (MCP/OpenVDS) → Volume-scale HPC
   - Transitions: query complexity, connectivity, validation outcomes, conflict K
6. Anti-Hallucination Validation Engine — 50+ rules, 7 categories, CRITICAL blocks output, max 2 auto-remediation retries
7. Activity Model Lineage Tracker — platform-agnostic DAG (not passive audit log), maps to OSDU WPC optionally
8. Dempster-Shafer Confidence — m(H)+m(¬H)+m(Θ)=1.0, conflict K≥0.35 suspends, ignorance gap = value of additional data
9. Context-Adaptive Calibration — 80-dim feature vector, W(c) weight matrix, identity at cold start, converges after 10-20 interpretations

**Key patent claims** (5 independent + 6 dependent):
- Validated interpretation pipeline: metadata → analogue → routing → compute → validation → remediation → DS confidence → lineage
- DS uncertainty propagation through DAG
- Forward BFS staleness detection with materiality M = Δ × S × λ^hops
- Anti-hallucination with auto-remediation and increased m(Θ) for remediated instances
- Progressive data access state machine as independent claim

## Reference Docs (read on demand)

| Doc | Contents |
|-----|----------|
| `docs/verity-architecture.md` | Full 9-component architecture, DS math, lineage re-interpretation, patent claims, implementation notes |
| `docs/scaleout-reference.md` | ScaleOut API endpoints, key concepts, deployment, existing workflows, integration flows |
| `docs/datahub-reference.md` | DataHub integration, settings API, SSO login flow, architecture diagram |
| `docs/plugin-catalog.md` | Plugin categories, 9 goal mappings, 10 workflow templates, suggestion functions |
| `docs/backend-services.md` | ScaleOutClient, DataHubClient, JobTracker, VDSCopyRunner, VDSObjectStoreManager, SettingsStore — all key methods |

## Key Files

| Area | Files |
|------|-------|
| ScaleOut tools | `api/scaleout_tools.py` (13 Claude tools), `scaleout_catalog.py`, `workflow_templates.py` |
| Backend clients | `scaleout_client.py`, `datahub_client.py`, `job_tracker.py`, `vdscopy_runner.py` |
| Settings | `settings_store.py`, `geoagent-settings.json` |
| Frontend | `ScaleOutPanel.tsx`, `ChatPage.tsx`, `SettingsModal.tsx` |
| Backend routes | `main.py` (proxy endpoints), `api/settings.py` |

## Domain Boundaries

Treat these as **separate implementation phases** — never mix in the same context window:
- **VERITY validation engine** (DS math, validation rules, Activity Instances)
- **ScaleOut integration** (workflow API, plugin management, VDS processing)
- **DataHub integration** (SSO, data providers, cloud storage)
- **Frontend** (React/TSX components, panels, settings UI)
- **MCP server** (tool definitions, Docker image)

## Path Translation (VDS local mounts)

- `/Volumes/FATSO/VDS` → `/mnt/fatso`
- `/Volumes/Hue/Datasets/VDS` → `/mnt/hue`
