# Backend Core Services — Full Reference

## ScaleOutClient (`scaleout_client.py`)

Full async HTTP client for ScaleOut Launcher API with authentication.

**Key Methods:**
- `list_plugins()` / `get_plugin_details(internal_name)` — Plugin discovery
- `list_workflows()` / `get_workflow(id)` / `create_workflow(name)` / `delete_workflow(id)`
- `add_plugin_to_workflow()` / `update_plugin_instance()` / `delete_plugin_instance()`
- `connect_plugins()` / `disconnect_plugins()` — DAG management
- `get_plugin_signed_url()` — Secure data access
- `add_remote_vds()` — Helper to add Remote VDS plugin
- `create_processing_chain()` — Build connected plugin sequence

**Singleton:** `get_scaleout_client()` returns cached instance.

## DataHubClient (`datahub_client.py`)

Async client for DataHub API to access cloud data providers.

**Key Methods:**
- `list_data_providers()` — Get accessible S3/Azure storage locations
- `list_vds_datasets(dp_id, path)` — List VDS datasets (identified by VolumeDataLayout.json)
- `get_vds_url(dp_id, vds_path)` — Get full URL for VDS
- `get_credentials(dp_id)` — Get access credentials
- `test_connection()` — Verify connectivity

**Singleton:** `get_datahub_client()` / `reset_datahub_client()` after settings change.

## JobTracker (`job_tracker.py`)

In-memory job tracking for background operations (VDSCopy uploads).

**States:** `PENDING` → `RUNNING` → `COMPLETED` / `FAILED` / `CANCELLED`

**Key Methods:**
- `create_job(job_type, params)` → returns job_id
- `start_job(job_id)` / `update_progress(job_id, progress, message)`
- `complete_job(job_id, result)` / `fail_job(job_id, error)`
- `get_status(job_id)` / `list_jobs(status, job_type)`

## VDSCopyRunner (`vdscopy_runner.py`)

Orchestrates VDSCopy tool in Docker container for cloud uploads.

**Key Methods:**
- `copy_to_object_store(source_path, dest_url, progress_callback)` — Run upload with progress
- `check_vdscopy_available()` — Verify VDSCopy in container

## VDSObjectStoreManager (`vds_object_store.py`)

Manages VDS availability in cloud object stores.

**Key Methods:**
- `check_exists(survey_id)` — Check if VDS exists in cloud
- `get_object_store_url(survey_id)` — Get cloud URL
- `start_upload(survey_id, source_path, dest_url)` — Start VDSCopy job
- `ensure_available(survey_id)` — Upload if needed and wait

## SettingsStore (`settings_store.py`)

JSON-based settings persistence.

**File:** `mcp-ui-client/backend/geoagent-settings.json`

**Key Methods:**
- `get_datahub_url()` / `set_datahub_url(url)`
- `get_scaleout_url()` / `get_scaleout_auth()` — Returns (username, password) tuple
- `get_scaleout_data_provider_id()` / `get_scaleout_data_provider_url()`
- `update_all(settings_dict)` — Bulk update
