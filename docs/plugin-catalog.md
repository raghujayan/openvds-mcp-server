# Plugin Catalog & Workflow Templates — Full Reference

Source files: `scaleout_catalog.py`, `workflow_templates.py`

## Plugin Categories

| Category | Plugins |
|----------|---------|
| **Attributes** | Coherence (Energy Ratio, Semblance, Similarity), Curvature (6 types), Orientation (Dip/Azimuth), Amplitude (Envelope, RMS), Phase/Frequency |
| **Filters** | BandpassFilter, AGC, StructureOrientedFilter, MedianFilter, GaussianFilter |
| **Spectral** | SpectralDecomposition, AmplitudePhaseSpectrum |
| **Data Sources** | VDSRemotePlugin, VDSImportPlugin |
| **Shapes** | TriangleSurfaceShapePlugin, PolylineSetShapePlugin, PointSetShapePlugin |

## Goal Mappings (9 Use Cases)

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

## Workflow Templates (10 Pre-Built)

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

## Claude Tools (13 Total)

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

## Helper Functions

- `to_full_vds_url(path_or_url)` — Convert relative path to full URL
- `extract_vds_path_from_url(url)` — Extract path from full URL
- `get_scaleout_tool_definitions()` — Get tool schemas for Claude

## Catalog Functions

- `suggest_plugins_for_goal(goal)` — AI-powered suggestion
- `find_plugins_by_use_case(use_case)` / `find_plugins_by_keyword(keyword)`
- `get_plugins_by_category(category)`

## Template Functions

- `get_workflow_templates()` / `get_template_by_id(template_id)`
- `get_templates_by_keyword(keyword)`
- `get_template_categories()` — Templates grouped by category
