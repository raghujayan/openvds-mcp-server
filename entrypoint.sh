#!/bin/bash
# Entrypoint script that handles optional volume mounts
# Container starts successfully if at least one VDS mount is available

echo "=== OpenVDS MCP Server Startup ==="
echo "Checking available VDS mounts..."

MOUNTS_AVAILABLE=0
AVAILABLE_SOURCES=""

# Check each potential mount point (returns 0 if available, but doesn't exit on failure)
check_mount() {
    local mount_path=$1
    local source_name=$2
    
    if [ -d "$mount_path" ] && [ "$(ls -A $mount_path 2>/dev/null)" ]; then
        echo "✅ $source_name mount available at $mount_path"
        MOUNTS_AVAILABLE=$((MOUNTS_AVAILABLE + 1))
        AVAILABLE_SOURCES="$AVAILABLE_SOURCES $source_name"
    else
        echo "⚠️  $source_name mount not available at $mount_path (empty or missing)"
        # Create empty directory so code doesn't crash on missing path
        mkdir -p "$mount_path" 2>/dev/null || true
    fi
}

# Check multi-mount setup (/mnt/fatso, /mnt/hue)
check_mount "/mnt/fatso" "fatso"
check_mount "/mnt/hue" "hue"

# Check direct mount setup (/vds-data)
check_mount "/vds-data" "vds-data"

echo ""
echo "=== Mount Summary ==="
echo "Available mounts: $MOUNTS_AVAILABLE"
echo "Sources:$AVAILABLE_SOURCES"

if [ $MOUNTS_AVAILABLE -eq 0 ]; then
    echo ""
    echo "⚠️  WARNING: No VDS data mounts are available!"
    echo "Please ensure at least one of these is mounted:"
    echo "  - /mnt/fatso (FATSO local SSD)"
    echo "  - /mnt/hue (Hue NAS - requires VPN)"
    echo "  - /vds-data (direct mount)"
    echo ""
    echo "Container will continue but VDS operations will fail."
fi

echo ""
echo "Active VDS source: ${ACTIVE_VDS_SOURCE:-not set}"
echo "Elasticsearch: ${ES_URL:-not configured}"
echo ""

# Execute the main command
exec "$@"
