#!/bin/bash
# Smart start script that auto-detects which VDS volumes are available
# and starts the container with only the available mounts

set -e

echo "=== OpenVDS MCP Server Smart Start ==="
echo "Detecting available VDS data mounts..."

VOLUME_ARGS=""
ACTIVE_SOURCE=""

# Check FATSO (local SSD)
if [ -d "/Volumes/FATSO/VDS" ] && [ "$(ls -A /Volumes/FATSO/VDS 2>/dev/null)" ]; then
    echo "✅ FATSO mount available at /Volumes/FATSO/VDS"
    VOLUME_ARGS="$VOLUME_ARGS -v /Volumes/FATSO/VDS:/mnt/fatso:ro"
    export FATSO_VDS_PATH="/Volumes/FATSO/VDS"
    ACTIVE_SOURCE="${ACTIVE_SOURCE:-fatso}"
else
    echo "⚠️  FATSO mount not available - skipping"
fi

# Check Hue (NAS - requires VPN)
if [ -d "/Volumes/Hue/Datasets/VDS" ] && [ "$(ls -A /Volumes/Hue/Datasets/VDS 2>/dev/null)" ]; then
    echo "✅ Hue mount available at /Volumes/Hue/Datasets/VDS"
    VOLUME_ARGS="$VOLUME_ARGS -v /Volumes/Hue/Datasets/VDS:/mnt/hue:ro"
    export HUE_VDS_PATH="/Volumes/Hue/Datasets/VDS"
    ACTIVE_SOURCE="${ACTIVE_SOURCE:-hue}"
else
    echo "⚠️  Hue mount not available (check VPN) - skipping"
fi

# Check direct /vds-data mount (alternative setup)
if [ -d "/vds-data" ] && [ "$(ls -A /vds-data 2>/dev/null)" ]; then
    echo "✅ Direct mount available at /vds-data"
    VOLUME_ARGS="$VOLUME_ARGS -v /vds-data:/vds-data:ro"
    ACTIVE_SOURCE="${ACTIVE_SOURCE:-vds-data}"
fi

if [ -z "$VOLUME_ARGS" ]; then
    echo ""
    echo "❌ ERROR: No VDS data volumes are available!"
    echo "Please mount at least one of:"
    echo "  - /Volumes/FATSO/VDS (local SSD)"
    echo "  - /Volumes/Hue/Datasets/VDS (NAS - requires VPN)"
    echo "  - /vds-data (custom mount)"
    exit 1
fi

echo ""
echo "Using active source: $ACTIVE_SOURCE"
echo "Volume mounts:$VOLUME_ARGS"
echo ""

# Stop existing container if running
echo "Stopping any existing container..."
docker rm -f openvds-mcp-server 2>/dev/null || true

# Build image if needed (AMD64 for OpenVDS compatibility)
echo "Building image (AMD64 for OpenVDS)..."
docker build --platform linux/amd64 -t openvds-mcp-server:latest . 2>&1 | tail -5

# Start container with detected mounts
# Use --platform linux/amd64 to run with Rosetta emulation
echo ""
echo "Starting container with available mounts (AMD64 emulation)..."
docker run -d \
    --platform linux/amd64 \
    --name openvds-mcp-server \
    -v "$(pwd)/src:/app/src:ro" \
    $VOLUME_ARGS \
    -e ACTIVE_VDS_SOURCE=$ACTIVE_SOURCE \
    -e LOG_LEVEL=INFO \
    -e ES_ENABLED=true \
    -e ES_URL=http://host.docker.internal:9200 \
    -e ES_INDEX=vds-metadata \
    -e MOUNT_HEALTH_CHECK_ENABLED=true \
    -e HUE_LICENSE_FILE=5053@license.cloud.bluware.com \
    openvds-mcp-server:latest \
    tail -f /dev/null

echo ""
echo "✅ Container started successfully!"
echo "Active VDS source: $ACTIVE_SOURCE"
echo ""
echo "To run the MCP server:"
echo "  docker exec -it openvds-mcp-server python3 src/openvds_mcp_server.py"
echo ""
echo "To switch profiles:"
echo "  docker exec -e ACTIVE_VDS_SOURCE=hue openvds-mcp-server python3 src/openvds_mcp_server.py"
