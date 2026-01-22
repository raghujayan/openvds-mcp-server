- Always remmeber MCP server code is baked into the Docker image, not mounted. We
  need to rebuild the Docker image to pick up the changes.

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