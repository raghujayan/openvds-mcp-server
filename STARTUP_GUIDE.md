# VDS Explorer - Startup Guide

## Quick Start

### Normal Startup
```bash
./start-all.sh
```

This will:
- ✓ Check if Docker is running (start if needed)
- ✓ Start Elasticsearch and Kibana (docker-compose)
- ✓ Build OpenVDS MCP Docker image (if needed)
- ✓ Start Backend API server (port 8000)
- ✓ Start Frontend UI server (port 3000)
- ✓ Open browser at http://localhost:3000

### Complete Reset & Restart
```bash
./start-all.sh --reset
```

Use this when:
- Switching between VDS data sources (FATSO ↔ NFS)
- Docker has stale mount caches
- You need a completely clean state

This will:
- ✓ Stop all running services
- ✓ Stop all MCP containers
- ✓ Clean up orphaned containers
- ✓ Restart Docker Desktop (clears mount cache)
- ✓ Start everything fresh

### Stop All Services
```bash
./stop-all.sh
```

This will:
- ✓ Stop Frontend (port 3000)
- ✓ Stop Backend (port 8000)
- ✓ Stop MCP containers
- ✓ Stop Docker Compose services (Elasticsearch, Kibana)
- ✓ Clean up orphaned containers

## Service Endpoints

Once started, access:

| Service | URL |
|---------|-----|
| **Frontend UI** | http://localhost:3000 |
| **Backend API** | http://localhost:8000 |
| **API Docs** | http://localhost:8000/docs |
| **Elasticsearch** | http://localhost:9200 |
| **Kibana** | http://localhost:5601 |

## Logs

Monitor logs in real-time:

```bash
# Backend logs
tail -f /tmp/backend.log

# Frontend logs
tail -f /tmp/frontend.log

# Docker services
docker-compose logs -f
```

## Troubleshooting

### Issue: "Failed to switch to FATSO profile"
**Solution:** Run `./start-all.sh --reset` to clear Docker's mount cache

### Issue: "Port 3000 already in use"
**Solution:** Run `./stop-all.sh` then `./start-all.sh`

### Issue: "Docker not responding"
**Solution:**
1. Quit Docker Desktop manually
2. Run `./start-all.sh --reset`

### Issue: "Elasticsearch not starting"
**Solution:**
```bash
./stop-all.sh
docker system prune -f  # Clean up Docker resources
./start-all.sh
```

### Issue: "Frontend shows blank page"
**Solution:**
```bash
cd mcp-ui-client/frontend
npm install  # Reinstall dependencies
cd ../..
./start-all.sh
```

## Development Workflow

### Daily Startup
```bash
./start-all.sh
```

### After VDS Profile Switch
```bash
./start-all.sh --reset
```

### End of Day
```bash
./stop-all.sh
```

## Architecture

```
┌─────────────────────────────────────────────────────┐
│  Frontend (React + Vite)                            │
│  http://localhost:3000                              │
└──────────────────┬──────────────────────────────────┘
                   │
                   ▼
┌─────────────────────────────────────────────────────┐
│  Backend (FastAPI)                                  │
│  http://localhost:8000                              │
└──────────────────┬──────────────────────────────────┘
                   │
                   ▼
┌─────────────────────────────────────────────────────┐
│  OpenVDS MCP Server (Docker)                        │
│  - Reads VDS files from mounted volume              │
│  - Provides seismic data extraction tools           │
│  - Connects to Elasticsearch for metadata          │
└──────────────────┬──────────────────────────────────┘
                   │
      ┌────────────┴────────────┐
      ▼                         ▼
┌──────────────┐     ┌──────────────────┐
│Elasticsearch │     │ VDS Data Volume  │
│:9200         │     │ /Volumes/...     │
└──────────────┘     └──────────────────┘
```

## Features

### VDS Profile Switching
Switch between data sources using the dropdown in the UI:
- 💾 **Corporate Store (FATSO)** - Fast local SSD
- 🌐 **Interpretation Group** - Shared NAS (requires VPN)
- ☁️ **OSDU** - Cloud integration (coming soon)

### Bluware ScaleOut
Configure compute distribution:
- 💻 **Local Compute** - Run agents in Docker
- ☁️ **AWS EKS** - Scale on AWS Kubernetes
- ⛅ **Azure AKS** - Scale on Azure Kubernetes

## Requirements

- macOS (tested on macOS Sonoma)
- Docker Desktop installed
- Python 3.13+
- Node.js 18+
- 16GB RAM minimum
- VDS data mounted at `/Volumes/FATSO/VDS` or `/Volumes/Hue/Datasets/VDS`

## Initial Setup

First time only:

```bash
# Install backend dependencies
cd mcp-ui-client/backend
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
cd ../..

# Install frontend dependencies
cd mcp-ui-client/frontend
npm install
cd ../..

# Build Docker image
docker-compose build openvds-mcp

# Start everything
./start-all.sh
```

## License

HUE_LICENSE_FILE=5053@license.cloud.bluware.com
