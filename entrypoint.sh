#!/bin/bash
# Entrypoint script that handles optional volume mounts
# Container starts successfully if at least one VDS mount is available
# ALL output goes to stderr to avoid corrupting JSON-RPC on stdout

echo "=== OpenVDS MCP Server Startup ===" >&2
echo "Checking available VDS mounts..." >&2

MOUNTS_AVAILABLE=0
AVAILABLE_SOURCES=""

# Check each potential mount point (returns 0 if available, but doesn't exit on failure)
check_mount() {
    local mount_path=$1
    local source_name=$2

    if [ -d "$mount_path" ] && [ "$(ls -A $mount_path 2>/dev/null)" ]; then
        echo "✅ $source_name mount available at $mount_path" >&2
        MOUNTS_AVAILABLE=$((MOUNTS_AVAILABLE + 1))
        AVAILABLE_SOURCES="$AVAILABLE_SOURCES $source_name"
    else
        echo "⚠️  $source_name mount not available at $mount_path (empty or missing)" >&2
        # Create empty directory so code doesn't crash on missing path
        mkdir -p "$mount_path" 2>/dev/null || true
    fi
}

# Check multi-mount setup (/mnt/fatso, /mnt/hue)
check_mount "/mnt/fatso" "fatso"
check_mount "/mnt/hue" "hue"

# Check direct mount setup (/vds-data)
check_mount "/vds-data" "vds-data"

echo "" >&2
echo "=== Mount Summary ===" >&2
echo "Available mounts: $MOUNTS_AVAILABLE" >&2
echo "Sources:$AVAILABLE_SOURCES" >&2

if [ $MOUNTS_AVAILABLE -eq 0 ]; then
    echo "" >&2
    echo "⚠️  WARNING: No VDS data mounts are available!" >&2
    echo "Please ensure at least one of these is mounted:" >&2
    echo "  - /mnt/fatso (FATSO local SSD)" >&2
    echo "  - /mnt/hue (Hue NAS - requires VPN)" >&2
    echo "  - /vds-data (direct mount)" >&2
    echo "" >&2
    echo "Container will continue but VDS operations will fail." >&2
fi

echo "" >&2
echo "Active VDS source: ${ACTIVE_VDS_SOURCE:-not set}" >&2
echo "Elasticsearch: ${ES_URL:-not configured}" >&2
echo "" >&2

# Execute the main command
exec "$@"
