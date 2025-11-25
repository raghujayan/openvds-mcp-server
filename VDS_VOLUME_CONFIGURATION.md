# VDS Volume Configuration Guide

## TL;DR: Completely Dynamic ✅

**Nothing is baked into Docker!** You can point your VDS data to:
- ✅ Your SSD "FATSO"
- ✅ Shared NFS/SMB drive via VPN
- ✅ Any local directory
- ✅ Multiple locations simultaneously

---

## Current Configuration

### 1. Docker Compose (docker-compose.yml)
**Location**: Line 8
```yaml
volumes:
  - /Volumes/Hue/Datasets/VDS:/vds-data:ro
    ↑                           ↑
    HOST PATH                   CONTAINER PATH
    (changeable)                (fixed)
```

### 2. Backend MCP Client
**Default**: Uses Docker with dynamic mounting
**Location**: [mcp-ui-client/backend/app/mcp_client.py](mcp-ui-client/backend/app/mcp_client.py#L402-413)

```python
# Backend spawns containers per request
# Volume is passed via environment or command args
server_path = os.getenv("MCP_SERVER_PATH", "docker")
server_args = os.getenv("MCP_SERVER_ARGS", "run,--rm,-i,...")
```

---

## How to Change VDS Location

### Method 1: Edit docker-compose.yml (Recommended)

```yaml
# Edit docker-compose.yml
services:
  openvds-mcp:
    volumes:
      - /Volumes/FATSO/Seismic:/vds-data:ro  # Your SSD
      # OR
      - /Volumes/CompanyNAS/Seismic:/vds-data:ro  # VPN mount
      # OR
      - /Users/raghu/vds-data:/vds-data:ro  # Local
```

Then restart:
```bash
docker-compose down
docker-compose up -d
```

### Method 2: Environment Variable Override

Create `.env` file:
```bash
# .env
VDS_HOST_PATH=/Volumes/FATSO/Seismic
```

Update `docker-compose.yml`:
```yaml
volumes:
  - ${VDS_HOST_PATH}:/vds-data:ro
```

### Method 3: Backend Environment Variables

For the backend MCP client, set:
```bash
export MCP_SERVER_ARGS="run,--rm,-i,--network,vds-shared-network,-v,/Volumes/FATSO:/vds-data:ro,-e,VDS_DATA_PATH=/vds-data,openvds-mcp-server:latest,python3,src/openvds_mcp_server.py"
```

Or create `mcp-ui-client/backend/.env`:
```bash
MCP_SERVER_PATH=docker
MCP_SERVER_ARGS=run,--rm,-i,--network,vds-shared-network,-v,/Volumes/FATSO/VDS:/vds-data:ro,-e,VDS_DATA_PATH=/vds-data,openvds-mcp-server:latest,python3,src/openvds_mcp_server.py
```

### Method 4: Multiple VDS Locations

You can mount **multiple volumes** for different datasets:

```yaml
# docker-compose.yml
volumes:
  - /Volumes/FATSO/FastData:/local-fast:ro
  - /Volumes/CompanyNAS/Archive:/shared-archive:ro
  - /Volumes/ProjectDrive/Current:/project-data:ro

environment:
  # Colon-separated paths
  - VDS_DATA_PATH=/local-fast:/shared-archive:/project-data
```

Or comma-separated (both work):
```yaml
environment:
  - VDS_DATA_PATH=/local-fast,/shared-archive,/project-data
```

---

## Example Configurations

### FATSO SSD (Fast Local)
```yaml
# docker-compose.yml
services:
  openvds-mcp:
    volumes:
      - /Volumes/FATSO/Seismic/VDS:/vds-data:ro
    environment:
      - VDS_DATA_PATH=/vds-data
```

**Pros**:
- ✅ Fast (SSD speed)
- ✅ Always available (no VPN needed)
- ✅ Low latency

**Cons**:
- ❌ Limited by SSD capacity
- ❌ Must copy data to FATSO first

### Company NAS via VPN
```yaml
# docker-compose.yml
services:
  openvds-mcp:
    volumes:
      - /Volumes/CompanyNAS/Seismic:/vds-data:ro
    environment:
      - VDS_DATA_PATH=/vds-data
      # Enable mount health checking (detects VPN disconnect)
      - MOUNT_HEALTH_CHECK_ENABLED=true
      - MOUNT_HEALTH_CHECK_TIMEOUT=10
      - MOUNT_HEALTH_CHECK_RETRIES=3
```

**Pros**:
- ✅ Access all company data
- ✅ No local storage needed
- ✅ Centralized updates

**Cons**:
- ❌ Requires VPN connection
- ❌ Slower (network speed)
- ⚠️ **Mount health checker warns if VPN drops!**

### Hybrid: Local + Network
```yaml
# docker-compose.yml
services:
  openvds-mcp:
    volumes:
      - /Volumes/FATSO/Hot:/local-hot:ro          # Fast local cache
      - /Volumes/CompanyNAS:/shared-cold:ro        # Full archive
    environment:
      - VDS_DATA_PATH=/local-hot:/shared-cold
      - MOUNT_HEALTH_CHECK_ENABLED=true
```

The system searches in order:
1. `/local-hot` first (fast)
2. `/shared-cold` if not found (fallback)

---

## Testing New VDS Location

### Step 1: Update Configuration
```bash
# Edit docker-compose.yml
vim docker-compose.yml

# Change line 8 to your new path
volumes:
  - /Volumes/FATSO/VDS:/vds-data:ro
```

### Step 2: Restart Services
```bash
docker-compose down
docker-compose up -d
```

### Step 3: Verify Mount
```bash
# Check if VDS files are accessible
docker exec openvds-mcp-server ls -la /vds-data

# Should show your VDS files
# If empty or error, the mount failed
```

### Step 4: Re-Index (If Changed Location)
```bash
# Crawl new VDS location to update Elasticsearch
docker-compose run openvds-mcp python3 /app/vds-metadata-crawler/crawler.py
```

### Step 5: Test in UI
```
User Query: "What surveys are available?"

Expected: Should show surveys from new location
```

---

## Mount Health Checking (VPN-Aware)

The system has **built-in mount health checking** for VPN/NFS scenarios:

**[src/mount_health.py](src/mount_health.py)**
```python
# Checks on startup:
# 1. Does path exist?
# 2. Is it readable?
# 3. Is NFS mount stale? (after VPN disconnect)
# 4. Can list files?

# If mount is unhealthy:
# - Logs warning
# - Gracefully degrades (doesn't crash)
# - Shows clear error messages
```

**Configuration**:
```yaml
environment:
  - MOUNT_HEALTH_CHECK_ENABLED=true
  - MOUNT_HEALTH_CHECK_TIMEOUT=10      # Seconds
  - MOUNT_HEALTH_CHECK_RETRIES=3       # Attempts
```

**Behavior**:
- ✅ Detects VPN disconnect (stale NFS mount)
- ✅ Logs clear warnings
- ✅ Continues running (doesn't crash server)
- ❌ Tool calls fail gracefully with "mount unavailable" errors

---

## Common Scenarios

### Scenario 1: Working from Office (VPN Connected)
```yaml
volumes:
  - /Volumes/CompanyNAS:/vds-data:ro
```
✅ Works perfectly (VPN active)

### Scenario 2: Working from Home (VPN Disconnected)
Same config, but VPN drops:
```
⚠️ WARNING: Mount /vds-data: STALE - NFS mount is stale
   Remediation: Reconnect VPN and restart Docker
```

### Scenario 3: Switching Between Datasets
**Morning** (working on fast local data):
```bash
# Use FATSO SSD
docker-compose down
# Edit docker-compose.yml to point to FATSO
docker-compose up -d
```

**Afternoon** (need access to full archive):
```bash
# Switch to NAS
docker-compose down
# Edit docker-compose.yml to point to NAS
docker-compose up -d
```

### Scenario 4: Running from Different Machines
**Laptop** (limited storage):
```yaml
volumes:
  - /Volumes/CompanyNAS:/vds-data:ro  # Network only
```

**Workstation** (big local disk):
```yaml
volumes:
  - /mnt/data/vds-full:/vds-data:ro  # Local copy
```

---

## Backend Docker Run Command

The backend spawns containers **per request** with the current volume configuration.

You can see the actual command in logs:
```bash
tail -f /tmp/backend_with_validation.log | grep "Starting MCP server"
```

Example output:
```
Starting MCP server: docker run --rm -i --network vds-shared-network
  -v /Volumes/Hue/Datasets/VDS:/vds-data:ro
  -e VDS_DATA_PATH=/vds-data
  -e ES_ENABLED=true
  -e ES_URL=http://vds-shared-elasticsearch:9200
  openvds-mcp-server:latest python3 src/openvds_mcp_server.py
```

The `-v` flag is **dynamic** - comes from your configuration!

---

## Troubleshooting

### Issue: "No surveys found"
**Cause**: VDS path not mounted or wrong path
**Fix**:
```bash
# Check mount
docker exec openvds-mcp-server ls /vds-data

# Should see .vds files
# If empty, fix volume mapping
```

### Issue: "Permission denied"
**Cause**: Docker can't read the host directory
**Fix**:
```bash
# Check host permissions
ls -la /Volumes/FATSO/VDS

# Should show readable files
# If not, fix macOS permissions or use :ro flag
```

### Issue: "Mount is stale" (VPN)
**Cause**: VPN disconnected, NFS mount is stale
**Fix**:
```bash
# 1. Reconnect VPN
# 2. Unmount and remount
sudo umount /Volumes/CompanyNAS
# Reconnect in Finder

# 3. Restart Docker
docker-compose restart
```

### Issue: "Slow performance"
**Cause**: Using network mount instead of local
**Solution**:
```bash
# Copy hot datasets to local SSD
rsync -av /Volumes/CompanyNAS/ImportantSurvey/ /Volumes/FATSO/VDS/

# Update docker-compose.yml to use local path
volumes:
  - /Volumes/FATSO/VDS:/vds-data:ro
```

---

## Summary

✅ **VDS path is 100% configurable**
- Change docker-compose.yml volume mapping
- Point to SSD, NAS, local, or multiple locations
- No Docker rebuild needed (just restart)

✅ **Built-in mount health checking**
- Detects VPN disconnects
- Warns on stale NFS mounts
- Graceful degradation

✅ **Backend uses dynamic mounting**
- Spawns containers per request
- Inherits volume configuration
- No hardcoded paths

✅ **Easy to switch between locations**
- Edit one line in docker-compose.yml
- Restart containers
- Re-index if needed

**Nothing is baked into Docker!** 🎉
