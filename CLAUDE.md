- Always remmeber MCP server code is baked into the Docker image, not mounted. We
  need to rebuild the Docker image to pick up the changes.

## VERITY Framework (Patent: Verity_patent.docx)

VERITY is Bluware's patented system for validated, auditable, reproducible subsurface data interpretation. Patent title: "System and Method for Validated Subsurface Data Interpretation Using Multi-Tier AI Inference and Provenance Tracking."

### Core Architecture — 9 Components

1. **Metadata Extraction & Indexing Layer** — Extracts structured metadata from VDS/SEG-Y into Elasticsearch. Enables metadata-first inference: answer questions from metadata before touching raw traces.

2. **Local Inference Engine** — Quantized models (1B-70B) running locally via browser WebGPU/WASM, Ollama, llama.cpp, or Docker. Handles validation, screening, QC. Seismic data never leaves local environment.

3. **Cloud Inference Layer** — Cloud LLM (Claude) for complex geological interpretation requiring multi-step reasoning.

4. **Cloud-Burst Compute Layer** — Serverless GPU compute (Modal, AWS Batch) for HPC workloads: FWI, RTM, spectral decomposition, attribute generation.

5. **Domain-Specific Inference Router** — Progressive data access state machine:
   - State 1: Metadata-only (local, no trace data)
   - State 2: Targeted data access (specific traces via MCP/OpenVDS)
   - State 3: Volume-scale computation (cloud-burst HPC)
   - Transitions governed by query complexity, connectivity, validation outcomes, conflict factor K.

6. **Anti-Hallucination Validation Engine** — 50+ geophysical domain rules with structured definitions:
   - Each rule: Rule ID, Category, Trigger Condition, Enforcement Tier (CRITICAL/WARNING/PASS), Remediation Action, DS Mass Impact
   - CRITICAL violations block output → auto-remediation loop: identify missing evidence → execute tool call → regenerate → re-validate (max 2 retries)
   - Categories: Provenance, Geological Naming, Units, Interpretation Logic, Data Consistency, Spatial Validity, Temporal Consistency

7. **Activity Model Lineage Tracker** — Platform-agnostic provenance system. Every system operation logged as Activity Instance:
   - Instance ID, Template Reference, Parent Activity, Compute Tier, Input/Output References, Validation Result, Timestamps
   - Produces computationally active DAG (not passive audit log)
   - DAG enables: uncertainty propagation, staleness detection, conflict factor feedback, replay
   - Maps to OSDU Work Product Components when OSDU available, but operates standalone
   - Key distinction from OSDU WPC: carries DS mass functions, supports forward traversal, captures AI reasoning provenance

8. **Dempster-Shafer Confidence Scoring** — Evidence-based confidence with uncertainty propagation:
   - Mass functions: m(H) belief, m(¬H) disbelief, m(Θ) ignorance. Must sum to 1.0.
   - Dempster combination: m_combined(A) = [1/(1-K)] × Σ m₁(B)·m₂(C) for B∩C=A
   - Conflict factor K: low (<0.15) agree, moderate (0.15-0.35) flag, high (≥0.35) suspend
   - Sequential propagation: m_downstream(H) = m_operation(H) × Bel_upstream
   - Chain decay: Bel_final = Bel_computed × α^n (α = 0.98-0.99)
   - Output: Belief-Plausibility interval [Bel, Pl], ignorance gap (Pl-Bel), conflict K
   - Ignorance gap = value of additional data acquisition

9. **Context-Adaptive Calibration** — 80-dimensional metadata feature vector per survey:
   - Acquisition signature (dims 1-15), Statistical signature (16-40), Geological context (41-60), Processing provenance (61-80)
   - Geophysically-weighted distance: d(x,y) = sqrt((x-y)ᵀ W(c)(x-y)) where W(c) conditioned on task
   - Analogue retrieval modifies: validation rule tiers, DS mass functions, conflict K thresholds
   - Self-improving: interpretation outcomes feed back to refine weight matrix W(c)
   - Cold-start: identity W (equal weights), fully functional, converges after 10-20 interpretations

### Lineage-Aware Re-interpretation (Component 9 from patent)

- Change events from data sources (new well, reprocessed survey)
- Forward BFS traversal of DAG to find stale Activity Instances
- Materiality score: M = Δ_source × S(template, change_type) × λ^hops
- Priority: P = M × D(downstream_count) × Bel_current
- Re-execute in topological sort order (Kahn's algorithm)
- Delta report: ΔBel, ΔK, claim diffs, validation status changes
- Original activities preserved as superseded (versioned history)

### Key Patent Claims

1. Validated interpretation: metadata query → analogue retrieval → progressive routing → local compute → cloud interpretation → validation → auto-remediation → DS confidence → delivery with Bel/Pl → lineage recording
2. Uncertainty propagation through DAG with DS mass functions
3. Forward traversal staleness detection with materiality M = Δ × S × λ^hops
4. Anti-hallucination: CRITICAL rules → auto-remediation → re-validation → increased m(Θ) for remediated instances
5. Progressive data access state machine (metadata → targeted → volume-scale)

### Implementation Notes

- Activity Instances are platform-agnostic — work standalone, map to OSDU optionally
- SeismicCop (existing) maps to Tier 1 validation rules
- No AI self-validation (ADR-004) — all validation is deterministic rules + DS math
- Auto-remediation legitimately uses Claude (new prompt with constraints, not self-grading)
- Remediated activities carry higher m(Θ) than non-remediated (residual uncertainty from initial failure)

## ScaleOut Integration (Branch: IntegrateScaleOut)

ScaleOut Launcher is a seismic data processing workflow management system. The API spec is in `scaleout.json` (OpenAPI 3.1.0, version 4.1.0).

### ScaleOut API Endpoints Summary

#### Plugins API (`/api/v1/plugins`)
- `GET /api/v1/plugins` - List available processing plugins
- `GET /api/v1/plugins/{internalName}` - Get plugin details by internal name

#### Workflows API (`/api/v1/workflows`)
- `GET /api/v1/workflows` - List all workflows (use `showInternal=true` for internal workflows)
- `POST /api/v1/workflows` - Create new workflow or fork from existing
- `GET /api/v1/workflows/{workflowID}` - Get workflow state
- `PATCH /api/v1/workflows/{workflowID}` - Update workflow name
- `DELETE /api/v1/workflows/{workflowID}` - Delete workflow

#### Plugin Instances (`/api/v1/workflows/{workflowID}/plugins`)
- `POST /api/v1/workflows/{workflowID}/plugins` - Add plugin instance to workflow
- `GET /api/v1/workflows/{workflowID}/plugins/{scopedID}` - Get plugin instance info
- `PATCH /api/v1/workflows/{workflowID}/plugins/{scopedID}` - Update plugin instance
- `DELETE /api/v1/workflows/{workflowID}/plugins/{scopedID}` - Remove plugin instance
- `GET /api/v1/workflows/{workflowID}/plugins/{scopedID}/url` - Get signed URL for plugin
- `GET /api/v1/workflows/{workflowID}/plugins/{scopedID}/metadata` - Get plugin metadata
- `PATCH /api/v1/workflows/{workflowID}/plugins/{scopedID}/metadata` - Update plugin metadata
- `PATCH /api/v1/workflows/{workflowID}/plugins/{scopedID}/basevdsparameters` - Update VDS params (e.g., compression)

#### Connections API (`/api/v1/workflows/{workflowID}/connections`)
- `POST /api/v1/workflows/{workflowID}/connections` - Connect plugin output to input
- `DELETE /api/v1/workflows/{workflowID}/connections` - Disconnect plugins

#### Signer API (`/api/v1/signer`)
- `GET /api/v1/signer` - Get signer info
- `POST /api/v1/signer` - Generate temporary signature for a ScopedID

#### Compute VDS Data API (`/api/v1/compute/vdsdata/{workflowID}/{scopedID}/...`)
- `GET .../VDSInformation` - Get VDS metadata
- `GET .../VolumeDataLayout` - Get volume data layout
- `GET .../LayerStatus` - Get layer status

#### Compute Shape Data API (`/api/v1/compute/shapedata/{workflowID}/{scopedID}/...`)
- `GET .../ShapeDataLayout` - Get shape data layout
- `GET .../ShapeRolePropertyDataLayout` - Get shape role property data layout
- `GET .../PropertyPropertyDataLayout` - Get property data layout

#### V2 APIs (`/api/v2/workflows/{workflowID}/...`)
- `POST /api/v2/.../plugins` - Add plugin instance (v2)
- `DELETE /api/v2/.../plugins` - Delete plugin instances (v2 - batch)
- `POST /api/v2/.../connections` - Connect plugins (v2)
- `DELETE /api/v2/.../connections` - Disconnect plugins (v2)

### Key Concepts
- **Workflow**: A processing pipeline containing connected plugin instances
- **Plugin**: A processing algorithm/operation (e.g., seismic attribute computation)
- **ScopedID**: Hex identifier for a plugin instance within a workflow (pattern: `^[0-9A-F]+$`)
- **WorkflowID**: Unique identifier for a workflow
- **WorkflowRevision**: Version number of the workflow state

### Integration Notes
- ScaleOut manages seismic processing workflows with VDS (Volume Data Store) data
- Plugins are connected in a DAG (Directed Acyclic Graph) to form processing pipelines
- Signed URLs are used for secure data access with configurable timeouts

### ScaleOut Deployment
- **URL**: https://aws-tanmoy-hackathon.cloud.bluware.com/
- **Auth**: Basic Auth (username: `scaleout`, password: `thebest`)
- **Example curl**: `curl -u "scaleout:thebest" "https://aws-tanmoy-hackathon.cloud.bluware.com/api/v1/workflows"`

### Existing Workflows on Deployment
1. **bonaventure_hackathon** (ID: `696a692fec9feb3d00dd6b7a`)
   - Remote VDS → Energy Ratio Coherence + Amplitude-Phase Spectrum

2. **parihaka** (ID: `696a6e4cec9feb3d00dd6b7d`)
   - Remote VDS (Parihaka3D) → Spectral Decomposition, Bandpass, AGC, Amplitude-Phase Spectrum

### Common Plugin Types
- `VDSFilterPlugin` - Seismic attribute computation (AGC, Bandpass, Coherence, etc.)
- `VDSRemotePlugin` - Connect to remote VDS data sources
- `VDSImportPlugin` - Import data (e.g., SEG-Y)
- `*ShapePlugin` - Shape operations (TriangleSurface, PolylineSet, PointSet, etc.)
- `*PropertyPlugin` - Property computations on shapes

### GeoAgent UI Integration
ScaleOut is integrated into the Bluware GeoAgent UI as a panel option alongside Map and 3D Viewer.

**Files Modified:**
- `mcp-ui-client/frontend/src/components/ScaleOutPanel.tsx` - Panel showing workflows/plugins list
- `mcp-ui-client/frontend/src/pages/ChatPage.tsx` - Added toggle button and panel rendering
- `mcp-ui-client/backend/app/main.py` - Added proxy endpoints for ScaleOut API

**Backend Reverse Proxy:**
- `GET/POST/etc /scaleout/{path}` - Full reverse proxy for entire ScaleOut UI
  - Handles authentication automatically
  - Injects `<base>` tag for relative URL resolution
  - Strips X-Frame-Options to allow iframe embedding
- `GET /api/scaleout/workflows` - List all workflows (API)
- `GET /api/scaleout/plugins` - List all plugins (API)

**UI Location:** Header toggle buttons: `Map | 3D | ScaleOut`

**Behavior:**
- Click "ScaleOut" button to open the workflow builder panel on the right
- Panel embeds the full ScaleOut UI via iframe (served through backend proxy)
- Full workflow management: create, edit, delete workflows
- Access to all 82+ seismic processing plugins
- Only one panel (Map, 3D, or ScaleOut) can be open at a time
- Panel is resizable via drag splitter
- Supports fullscreen mode and external link to ScaleOut main UI

## DataHub Integration

DataHub is a data catalog and storage management service that provides access to VDS data providers.

### Configuration

All settings are configurable via the Settings modal (gear icon in header):
- **DataHub URL**: `https://datahub-qa-uat-1-1-31.azure.bluware.com` (default)
- **ScaleOut URL**: `https://aws-tanmoy-hackathon.cloud.bluware.com` (default)
- **VDS Data Provider**: Configurable through DataHub integration

Settings are persisted in `mcp-ui-client/backend/geoagent-settings.json`.

### Settings API Endpoints

| Endpoint | Method | Purpose |
|----------|--------|---------|
| `/api/settings` | GET | Get all GeoAgent settings |
| `/api/settings` | PUT | Update settings |
| `/api/settings/datahub/providers` | GET | List DataHub data providers |
| `/api/settings/datahub/test` | POST | Test DataHub connection |
| `/api/settings/datahub/vds/{provider_id}` | GET | List VDS datasets in a provider |

### DataHub API Endpoints (via Backend Client)

| Endpoint | Method | Purpose |
|----------|--------|---------|
| `/data-providers` | GET | List all data providers accessible to user |
| `/request-data-list` | GET | List data items (VDS) from a data provider |
| `/dp-creds` | POST | Get credentials for a data provider |

### ScaleOut Tools with DataHub Integration

New Claude tools added for DataHub integration:
- `scaleout_list_data_providers` - List cloud storage locations (AWS S3, Azure containers)
- `scaleout_list_vds_datasets` - List VDS datasets in a data provider
- `scaleout_upload_vds` - Upload VDS from local storage to cloud via VDSCopy

### Architecture

```
Settings UI (gear icon)
    │
    ├── DataHub URL configuration
    └── Default data provider selection
           │
           ▼
Backend DataHub Client (datahub_client.py)
    │
    ├── List data providers
    ├── List VDS datasets
    └── Get credentials for VDSCopy
           │
           ▼
ScaleOut Tools (scaleout_tools.py)
    │
    ├── scaleout_list_data_providers
    ├── scaleout_list_vds_datasets
    ├── scaleout_upload_vds
    └── scaleout_create_workflow (uses configured VDS base URL)
```

### Files

| File | Purpose |
|------|---------|
| `backend/app/datahub_client.py` | Async client for DataHub API |
| `backend/app/settings_store.py` | JSON-based settings persistence |
| `backend/app/api/settings.py` | Settings API router |
| `backend/geoagent-settings.json` | Persisted settings file |
| `frontend/src/components/SettingsModal.tsx` | Settings UI modal |

## Backend Core Services

### ScaleOutClient (`scaleout_client.py`)
Full async HTTP client for ScaleOut Launcher API with authentication.

**Key Methods:**
- `list_plugins()` / `get_plugin_details(internal_name)` - Plugin discovery
- `list_workflows()` / `get_workflow(id)` / `create_workflow(name)` / `delete_workflow(id)`
- `add_plugin_to_workflow()` / `update_plugin_instance()` / `delete_plugin_instance()`
- `connect_plugins()` / `disconnect_plugins()` - DAG management
- `get_plugin_signed_url()` - Secure data access
- `add_remote_vds()` - Helper to add Remote VDS plugin
- `create_processing_chain()` - Build connected plugin sequence

**Singleton:** `get_scaleout_client()` returns cached instance

### DataHubClient (`datahub_client.py`)
Async client for DataHub API to access cloud data providers.

**Key Methods:**
- `list_data_providers()` - Get accessible S3/Azure storage locations
- `list_vds_datasets(dp_id, path)` - List VDS datasets (identified by VolumeDataLayout.json)
- `get_vds_url(dp_id, vds_path)` - Get full URL for VDS
- `get_credentials(dp_id)` - Get access credentials
- `test_connection()` - Verify connectivity

**Singleton:** `get_datahub_client()` / `reset_datahub_client()` after settings change

### JobTracker (`job_tracker.py`)
In-memory job tracking for background operations (VDSCopy uploads).

**States:** `PENDING` → `RUNNING` → `COMPLETED` / `FAILED` / `CANCELLED`

**Key Methods:**
- `create_job(job_type, params)` → returns job_id
- `start_job(job_id)` / `update_progress(job_id, progress, message)`
- `complete_job(job_id, result)` / `fail_job(job_id, error)`
- `get_status(job_id)` / `list_jobs(status, job_type)`

### VDSCopyRunner (`vdscopy_runner.py`)
Orchestrates VDSCopy tool in Docker container for cloud uploads.

**Key Methods:**
- `copy_to_object_store(source_path, dest_url, progress_callback)` - Run upload with progress
- `check_vdscopy_available()` - Verify VDSCopy in container

**Path Translation:**
- `/Volumes/FATSO/VDS` → `/mnt/fatso`
- `/Volumes/Hue/Datasets/VDS` → `/mnt/hue`

### VDSObjectStoreManager (`vds_object_store.py`)
Manages VDS availability in cloud object stores.

**Key Methods:**
- `check_exists(survey_id)` - Check if VDS exists in cloud
- `get_object_store_url(survey_id)` - Get cloud URL
- `start_upload(survey_id, source_path, dest_url)` - Start VDSCopy job
- `ensure_available(survey_id)` - Upload if needed and wait

**URL Formats:**
- Azure: `azureSAS://account.blob.core.windows.net/container/vds?sas_token`
- S3: `s3://bucket/vds?region=us-east-1`

### SettingsStore (`settings_store.py`)
JSON-based settings persistence.

**File:** `mcp-ui-client/backend/geoagent-settings.json`

**Key Methods:**
- `get_datahub_url()` / `set_datahub_url(url)`
- `get_scaleout_url()` / `get_scaleout_auth()` - Returns (username, password) tuple
- `get_scaleout_data_provider_id()` / `get_scaleout_data_provider_url()`
- `update_all(settings_dict)` - Bulk update

## Claude Tools (13 total)

Defined in `api/scaleout_tools.py`, exposed via `/api/tools/scaleout/*` endpoints:

| Tool | Purpose |
|------|---------|
| `scaleout_list_plugins` | List 82+ plugins with category/keyword filtering |
| `scaleout_list_workflows` | List existing workflows |
| `scaleout_get_workflow` | Get workflow details (plugins + connections) |
| `scaleout_suggest_workflow` | Get plugin suggestions for analysis goal |
| `scaleout_list_available_vds` | List VDS datasets available for workflows |
| `scaleout_create_workflow` | Create workflow with optional template |
| `scaleout_add_plugin` | Add processing plugin to workflow |
| `scaleout_configure_vds_input` | Add GeoAgent VDS to workflow |
| `scaleout_job_status` | Check background job progress |
| `scaleout_list_templates` | List workflow templates |
| `scaleout_list_data_providers` | List cloud storage locations |
| `scaleout_list_vds_datasets` | List VDS datasets in provider |
| `scaleout_upload_vds` | Upload VDS to cloud storage |

**Helper Functions:**
- `to_full_vds_url(path_or_url)` - Convert relative path to full URL
- `extract_vds_path_from_url(url)` - Extract path from full URL
- `get_scaleout_tool_definitions()` - Get tool schemas for Claude

## Plugin Catalog (`scaleout_catalog.py`)

Categorizes 50+ plugins with intelligent workflow suggestions.

### Plugin Categories

| Category | Plugins |
|----------|---------|
| **Attributes** | Coherence (Energy Ratio, Semblance, Similarity), Curvature (6 types), Orientation (Dip/Azimuth), Amplitude (Envelope, RMS), Phase/Frequency |
| **Filters** | BandpassFilter, AGC, StructureOrientedFilter, MedianFilter, GaussianFilter |
| **Spectral** | SpectralDecomposition, AmplitudePhaseSpectrum |
| **Data Sources** | VDSRemotePlugin, VDSImportPlugin |
| **Shapes** | TriangleSurfaceShapePlugin, PolylineSetShapePlugin, PointSetShapePlugin |

### Goal Mappings (9 use cases)

| Goal | Suggested Plugins |
|------|-------------------|
| Fault detection | Coherence + Variance + Similarity |
| Amplitude analysis | Bandpass + Envelope |
| Bright spot detection | Envelope + Instantaneous Frequency |
| Spectral decomposition | Spectral at multiple frequencies |
| Structural enhancement | Dip/Azimuth + Structure-oriented filter |
| Curvature analysis | Multiple curvature attributes |
| Phase analysis | Instantaneous Phase |
| Noise reduction | Structure-oriented filter |

**Key Functions:**
- `suggest_plugins_for_goal(goal)` - AI-powered suggestion
- `find_plugins_by_use_case(use_case)` / `find_plugins_by_keyword(keyword)`
- `get_plugins_by_category(category)`

## Workflow Templates (`workflow_templates.py`)

10 pre-built templates for common seismic analysis:

| Template ID | Name | Plugins |
|-------------|------|---------|
| `fault_detection` | Fault Detection | Energy Ratio Coherence |
| `amplitude_analysis` | Amplitude Analysis | Bandpass → Envelope |
| `spectral_decomposition` | Spectral Decomposition | CWT at multiple frequencies |
| `structural_enhancement` | Structural Enhancement | Plane-Wave Destruction |
| `coherence_analysis` | Coherence Analysis | Semblance Coherence |
| `agc_normalization` | AGC Normalization | Automatic Gain Control |
| `phase_analysis` | Phase Analysis | Cosine of Instantaneous Phase |
| `frequency_analysis` | Frequency Analysis | Dominant Frequency |
| `amplitude_phase_spectrum` | Amplitude-Phase Spectrum | Full spectral analysis |
| `envelope` | Envelope | Instantaneous Amplitude |

**Key Functions:**
- `get_workflow_templates()` / `get_template_by_id(template_id)`
- `get_templates_by_keyword(keyword)`
- `get_template_categories()` - Templates grouped by category

## Integration Flows

### Create Workflow with Remote VDS
```
1. User configures ScaleOut URL via Settings
2. Claude calls scaleout_list_available_vds → extracts VDS URLs from workflows
3. Claude calls scaleout_create_workflow(name, template_id, vds_url)
4. Backend: create_workflow() → add_remote_vds() → create_processing_chain()
5. Workflow created with connected plugins ready for processing
```

### Upload Local VDS to Cloud
```
1. Claude calls scaleout_upload_vds(source_path, data_provider_id)
2. VDSObjectStoreManager.start_upload() → creates job
3. VDSCopyRunner runs VDSCopy in Docker container
4. JobTracker tracks progress: 0% → 50% → 100%
5. Returns cloud URL for use in ScaleOut workflows
```

### DataHub SSO Login
```
1. SettingsModal → DataHub Tab → Click "Login with SSO"
2. /api/settings/datahub/login → redirects to DataHub OAuth
3. Microsoft SSO → DataHub → callback to /api/settings/datahub/callback
4. Token stored in _datahub_tokens dict
5. /api/settings/datahub/providers → lists accessible providers
```