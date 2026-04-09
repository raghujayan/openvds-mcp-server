# DataHub Integration — Full Reference

DataHub is a data catalog and storage management service that provides access to VDS data providers.

## Configuration

All settings are configurable via the Settings modal (gear icon in header):

- **DataHub URL**: `https://datahub-qa-uat-1-1-31.azure.bluware.com` (default)
- **ScaleOut URL**: `https://aws-tanmoy-hackathon.cloud.bluware.com` (default)
- **VDS Data Provider**: Configurable through DataHub integration

Settings are persisted in `mcp-ui-client/backend/geoagent-settings.json`.

## Settings API Endpoints

| Endpoint | Method | Purpose |
|----------|--------|---------|
| `/api/settings` | GET | Get all GeoAgent settings |
| `/api/settings` | PUT | Update settings |
| `/api/settings/datahub/providers` | GET | List DataHub data providers |
| `/api/settings/datahub/test` | POST | Test DataHub connection |
| `/api/settings/datahub/vds/{provider_id}` | GET | List VDS datasets in a provider |

## DataHub API Endpoints (via Backend Client)

| Endpoint | Method | Purpose |
|----------|--------|---------|
| `/data-providers` | GET | List all data providers accessible to user |
| `/request-data-list` | GET | List data items (VDS) from a data provider |
| `/dp-creds` | POST | Get credentials for a data provider |

## ScaleOut Tools with DataHub Integration

Claude tools added for DataHub integration:

- `scaleout_list_data_providers` — List cloud storage locations (AWS S3, Azure containers)
- `scaleout_list_vds_datasets` — List VDS datasets in a data provider
- `scaleout_upload_vds` — Upload VDS from local storage to cloud via VDSCopy

## Architecture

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

## Files

| File | Purpose |
|------|---------|
| `backend/app/datahub_client.py` | Async client for DataHub API |
| `backend/app/settings_store.py` | JSON-based settings persistence |
| `backend/app/api/settings.py` | Settings API router |
| `backend/geoagent-settings.json` | Persisted settings file |
| `frontend/src/components/SettingsModal.tsx` | Settings UI modal |

## SSO Login Flow

```
1. SettingsModal → DataHub Tab → Click "Login with SSO"
2. /api/settings/datahub/login → redirects to DataHub OAuth
3. Microsoft SSO → DataHub → callback to /api/settings/datahub/callback
4. Token stored in _datahub_tokens dict
5. /api/settings/datahub/providers → lists accessible providers
```

## URL Formats (Cloud Object Stores)

- **Azure**: `azureSAS://account.blob.core.windows.net/container/vds?sas_token`
- **S3**: `s3://bucket/vds?region=us-east-1`
