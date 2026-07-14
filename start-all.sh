#!/bin/bash

set -e

# Colors for output
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
NC='\033[0m' # No Color

# GeoAgent operator identity (shown in VERITY Activity provenance)
export GEOAGENT_OPERATOR="Raghu Menon"

# Phase 10: raw Volve well-marker directory (source of truth for formation-interval
# resolution; the formation_* tools read this. Code stays generic — path is config here).
export GEOAGENT_WELL_MARKERS_DIR="/Volumes/FATSO/VDS/Equinor/Volve/Fault_Well_Repo/Wells/Well_Markers"

# Parse arguments
RESET_MODE=false
REBUILD_MODE=false
for arg in "$@"; do
    case "$arg" in
        --reset)  RESET_MODE=true ;;
        --rebuild) REBUILD_MODE=true ;;
    esac
done

if [ "$RESET_MODE" = true ]; then
    echo -e "${YELLOW}========================================${NC}"
    echo -e "${YELLOW}RESET MODE: Complete clean restart${NC}"
    echo -e "${YELLOW}========================================${NC}"
elif [ "$REBUILD_MODE" = true ]; then
    echo -e "${YELLOW}========================================${NC}"
    echo -e "${YELLOW}REBUILD MODE: Rebuild Docker image${NC}"
    echo -e "${YELLOW}========================================${NC}"
else
    echo -e "${GREEN}========================================${NC}"
    echo -e "${GREEN}Starting VDS Explorer Stack${NC}"
    echo -e "${GREEN}========================================${NC}"
fi

# Function to clean up Docker sockets (prevents 500 errors on restart)
cleanup_docker_sockets() {
    echo -e "${YELLOW}Cleaning up stale Docker sockets...${NC}"
    rm -f ~/.docker/run/docker.sock 2>/dev/null
    rm -f ~/.docker/run/*.sock 2>/dev/null
    rm -f ~/Library/Containers/com.docker.docker/Data/*.sock 2>/dev/null
}

# Function to restart Docker (clears stale mounts)
restart_docker() {
    echo -e "\n${YELLOW}Restarting Docker to clear cache...${NC}"
    osascript -e 'quit app "Docker"' 2>/dev/null || true
    pkill -9 -f "Docker Desktop" 2>/dev/null || true
    pkill -9 -f "com.docker" 2>/dev/null || true
    sleep 3
    
    # Clean up sockets before restart
    cleanup_docker_sockets
    
    open -a Docker

    # Wait for Docker to be ready (max 90 seconds)
    for i in {1..30}; do
        if docker info >/dev/null 2>&1; then
            echo -e "${GREEN}✓ Docker restarted and ready!${NC}"
            return 0
        fi
        echo "Waiting for Docker... ($i/30)"
        sleep 3
    done

    echo -e "${RED}✗ Docker failed to start${NC}"
    exit 1
}

# Get absolute path to project root
PROJECT_ROOT="$(cd "$(dirname "$0")" && pwd)"

# Function to check if Docker is running
check_docker() {
    echo -e "\n${YELLOW}Checking Docker...${NC}"

    # If reset mode, always restart Docker
    if [ "$RESET_MODE" = true ]; then
        restart_docker
        return 0
    fi

    if ! docker info >/dev/null 2>&1; then
        echo -e "${YELLOW}Docker not running. Starting Docker Desktop...${NC}"
        
        # Clean up any stale sockets before starting
        cleanup_docker_sockets
        
        open -a Docker

        # Wait for Docker to be ready (max 60 seconds)
        for i in {1..30}; do
            if docker info >/dev/null 2>&1; then
                echo -e "${GREEN}✓ Docker is ready!${NC}"
                return 0
            fi
            echo "Waiting for Docker... ($i/30)"
            sleep 2
        done

        echo -e "${RED}✗ Docker failed to start${NC}"
        exit 1
    else
        echo -e "${GREEN}✓ Docker is already running${NC}"
    fi
}

# Function to start docker-compose services
start_docker_services() {
    echo -e "\n${YELLOW}Starting Docker services...${NC}"

    # Start shared Elasticsearch (defined in separate project)
    SHARED_ES_DIR="${HOME}/code/vds-shared-elasticsearch"
    if [ -d "${SHARED_ES_DIR}" ]; then
        echo -e "${YELLOW}Starting shared Elasticsearch from ${SHARED_ES_DIR}...${NC}"
        cd "${SHARED_ES_DIR}"
        docker-compose up -d
    else
        echo -e "${YELLOW}Shared ES directory not found, trying to start existing containers...${NC}"
        docker start vds-shared-elasticsearch vds-shared-kibana 2>/dev/null || true
    fi

    cd "${PROJECT_ROOT}"

    # Detect available VDS mounts and start MCP container with smart mount detection
    echo -e "${YELLOW}Detecting available VDS data mounts...${NC}"

    VOLUME_ARGS=""
    HUE_AVAILABLE=false

    # Check FATSO (local SSD) - required/default
    if [ -d "/Volumes/FATSO/VDS" ] && [ "$(ls -A /Volumes/FATSO/VDS 2>/dev/null)" ]; then
        echo -e "  ${GREEN}✓${NC} FATSO mount available at /Volumes/FATSO/VDS"
        VOLUME_ARGS="$VOLUME_ARGS -v /Volumes/FATSO/VDS:/mnt/fatso:ro"
    else
        echo -e "  ${RED}✗${NC} FATSO mount NOT available - some features may not work"
    fi

    # Check Hue (NAS - requires VPN) - optional
    if [ -d "/Volumes/Hue/Datasets/VDS" ] && [ "$(ls -A /Volumes/Hue/Datasets/VDS 2>/dev/null)" ]; then
        echo -e "  ${GREEN}✓${NC} Hue mount available at /Volumes/Hue/Datasets/VDS"
        VOLUME_ARGS="$VOLUME_ARGS -v /Volumes/Hue/Datasets/VDS:/mnt/hue:ro"
        HUE_AVAILABLE=true
    else
        echo -e "  ${YELLOW}!${NC} Hue mount NOT available (VPN required) - skipping"
        echo -e "    ${YELLOW}→ Connect VPN to access Interpretation Group data${NC}"
    fi

    # Stop ALL containers running from the MCP image — prevents rogue containers
    # from manual docker run commands or failed restarts
    ROGUE_CONTAINERS=$(docker ps -a --filter "ancestor=openvds-mcp-server:latest" --format "{{.Names}}" 2>/dev/null)
    if [ -n "$ROGUE_CONTAINERS" ]; then
        echo -e "${YELLOW}Stopping MCP containers: ${ROGUE_CONTAINERS//$'\n'/, }${NC}"
        echo "$ROGUE_CONTAINERS" | xargs -I{} docker rm -f {} 2>/dev/null || true
    fi

    # Build MCP image (rebuild if --rebuild flag, or if image doesn't exist)
    if [ "$REBUILD_MODE" = true ] || ! docker images | grep -q openvds-mcp-server; then
        echo -e "${YELLOW}Building OpenVDS MCP server image...${NC}"
        cd "${PROJECT_ROOT}"
        docker build --platform linux/amd64 -t openvds-mcp-server:latest . 2>&1 | tail -5
        echo -e "${GREEN}✓ Image rebuilt${NC}"
    else
        echo -e "${GREEN}✓ OpenVDS MCP image exists (use --rebuild to force rebuild)${NC}"
    fi

    # Start MCP container with detected mounts
    echo -e "${YELLOW}Starting MCP container with available mounts...${NC}"
    docker run -d \
        --name openvds-mcp-server \
        -v "$(pwd)/src:/app/src:ro" \
        $VOLUME_ARGS \
        -e ACTIVE_VDS_SOURCE=fatso \
        -e LOG_LEVEL=INFO \
        -e ES_ENABLED=true \
        -e ES_URL=http://host.docker.internal:9200 \
        -e ES_INDEX=vds-metadata \
        -e MOUNT_HEALTH_CHECK_ENABLED=true \
        -e HUE_LICENSE_FILE=5053@license.cloud.bluware.com \
        openvds-mcp-server:latest \
        tail -f /dev/null

    echo -e "${GREEN}✓ OpenVDS MCP container started${NC}"
    if [ "$HUE_AVAILABLE" = false ]; then
        echo -e "  ${YELLOW}Note: Hue/NAS data unavailable - connect VPN for full access${NC}"
    fi

    # Wait for Elasticsearch to be healthy
    echo -e "${YELLOW}Waiting for Elasticsearch to be healthy...${NC}"
    for i in {1..30}; do
        if curl -s http://localhost:9200/_cluster/health >/dev/null 2>&1; then
            echo -e "${GREEN}✓ Elasticsearch is ready!${NC}"
            break
        fi
        echo "Waiting for Elasticsearch... ($i/30)"
        sleep 2
    done

    # Check Kibana
    if docker ps | grep -q vds-shared-kibana; then
        echo -e "${GREEN}✓ Kibana is running on http://localhost:5601${NC}"
    fi
}

# Function to build OpenVDS MCP Docker image if needed
build_mcp_image() {
    echo -e "\n${YELLOW}Checking OpenVDS MCP Docker image...${NC}"
    if [ "$REBUILD_MODE" = true ] || ! docker images | grep -q openvds-mcp-server; then
        echo -e "${YELLOW}Building OpenVDS MCP server image...${NC}"
        cd "${PROJECT_ROOT}"
        docker build --platform linux/amd64 -t openvds-mcp-server:latest . 2>&1 | tail -5
        echo -e "${GREEN}✓ OpenVDS MCP image built${NC}"
    else
        echo -e "${GREEN}✓ OpenVDS MCP image exists (use --rebuild to force)${NC}"
    fi
}

# Function to start backend server
start_backend() {
    echo -e "\n${YELLOW}Starting Backend Server...${NC}"
    cd "${PROJECT_ROOT}/mcp-ui-client/backend"

    # Check if venv exists
    if [ ! -d "venv" ]; then
        echo -e "${YELLOW}Creating virtual environment...${NC}"
        python3 -m venv venv
    fi

    # Activate venv and install dependencies
    source venv/bin/activate

    # Check if dependencies are installed
    if ! pip list | grep -q fastapi; then
        echo -e "${YELLOW}Installing backend dependencies...${NC}"
        pip install -r requirements.txt
    fi

    # Kill any existing backend process
    lsof -ti:8000 | xargs kill -9 2>/dev/null || true

    # Start backend in background
    echo -e "${YELLOW}Starting FastAPI server on port 8000...${NC}"
    
    # Configure MCP Client to use Docker container with multi-mount support
    # ACTIVE_VDS_SOURCE selects which mount to use: fatso or hue
    # Container has both mounts: /mnt/fatso and /mnt/hue
    export MCP_SERVER_PATH="docker"
    export MCP_SERVER_ARGS="exec,-i,-e,ACTIVE_VDS_SOURCE=fatso,-e,ES_ENABLED=true,-e,ES_URL=http://host.docker.internal:9200,-e,ES_INDEX=vds-metadata,-e,HUE_LICENSE_FILE=5053@license.cloud.bluware.com,openvds-mcp-server,python3,src/openvds_mcp_server.py"
    
    # Use venv Python — system Python lacks pandas/pyarrow needed by osdu_get_well_logs
    BACKEND_DIR="${PROJECT_ROOT}/mcp-ui-client/backend"
    if [ -f "$BACKEND_DIR/venv/bin/python3" ]; then
        "$BACKEND_DIR/venv/bin/python3" -m uvicorn app.main:app --reload --port 8000 --host 0.0.0.0 2>&1 | tee /tmp/backend.log &
    else
        echo -e "${YELLOW}⚠ venv not found at $BACKEND_DIR/venv — falling back to system python${NC}"
        python3 -m uvicorn app.main:app --reload --port 8000 --host 0.0.0.0 2>&1 | tee /tmp/backend.log &
    fi
    BACKEND_PID=$!

    # Wait a bit and check if it's running
    sleep 3
    if ps -p $BACKEND_PID > /dev/null; then
        echo -e "${GREEN}✓ Backend server started (PID: $BACKEND_PID)${NC}"
        echo -e "${GREEN}  API: http://localhost:5000${NC}"
        echo -e "${GREEN}  Logs: tail -f /tmp/backend.log${NC}"
    else
        echo -e "${RED}✗ Backend failed to start. Check logs: tail -f /tmp/backend.log${NC}"
        exit 1
    fi
}

# Function to start frontend server
start_frontend() {
    echo -e "\n${YELLOW}Starting Frontend Server...${NC}"
    cd "${PROJECT_ROOT}/mcp-ui-client/frontend"

    # Check if node_modules exists
    if [ ! -d "node_modules" ]; then
        echo -e "${YELLOW}Installing frontend dependencies...${NC}"
        npm install
    fi

    # Kill any existing frontend process
    lsof -ti:3000 | xargs kill -9 2>/dev/null || true

    # Start frontend in background
    echo -e "${YELLOW}Starting Vite dev server on port 3000...${NC}"
    nohup npm run dev > /tmp/frontend.log 2>&1 &
    FRONTEND_PID=$!

    # Wait a bit and check if it's running
    sleep 5
    if ps -p $FRONTEND_PID > /dev/null; then
        echo -e "${GREEN}✓ Frontend server started (PID: $FRONTEND_PID)${NC}"
        echo -e "${GREEN}  UI: http://localhost:3000${NC}"
        echo -e "${GREEN}  Logs: tail -f /tmp/frontend.log${NC}"
    else
        echo -e "${RED}✗ Frontend failed to start. Check logs: tail -f /tmp/frontend.log${NC}"
        exit 1
    fi
}

# Function to start Caddy reverse proxy for HTTPS
start_caddy() {
    echo -e "\n${YELLOW}Starting Caddy reverse proxy (https://bluware-geoagent.dev)...${NC}"
    cd "${PROJECT_ROOT}"

    # Check prerequisites
    if ! command -v caddy &>/dev/null; then
        echo -e "${YELLOW}! Caddy not installed — skipping HTTPS proxy (install: brew install caddy)${NC}"
        return 0
    fi
    if [ ! -f certs/bluware-geoagent.dev.pem ]; then
        echo -e "${YELLOW}! SSL certs not found in certs/ — skipping HTTPS proxy${NC}"
        echo -e "${YELLOW}  Generate with: mkdir -p certs && mkcert -cert-file certs/bluware-geoagent.dev.pem -key-file certs/bluware-geoagent.dev-key.pem bluware-geoagent.dev${NC}"
        return 0
    fi

    caddy stop 2>/dev/null || true
    caddy start --config Caddyfile --adapter caddyfile
    echo -e "${GREEN}✓ Caddy running — https://bluware-geoagent.dev${NC}"
}

# Function to show status
show_status() {
    echo -e "\n${GREEN}========================================${NC}"
    echo -e "${GREEN}All Services Started!${NC}"
    echo -e "${GREEN}========================================${NC}"
    echo -e "\n${YELLOW}Service Status:${NC}"
    echo -e "  ${GREEN}✓${NC} Elasticsearch: http://localhost:9200"
    echo -e "  ${GREEN}✓${NC} Kibana: http://localhost:5601"
    echo -e "  ${GREEN}✓${NC} Backend API: http://localhost:8000"
    echo -e "  ${GREEN}✓${NC} Frontend UI: http://localhost:3000"
    if command -v caddy &>/dev/null && caddy list-modules >/dev/null 2>&1; then
        echo -e "  ${GREEN}✓${NC} HTTPS Proxy: https://bluware-geoagent.dev"
    fi

    echo -e "\n${YELLOW}Logs:${NC}"
    echo -e "  Backend:  tail -f /tmp/backend.log"
    echo -e "  Frontend: tail -f /tmp/frontend.log"

    echo -e "\n${YELLOW}Commands:${NC}"
    echo -e "  Stop all:        ./stop-all.sh"
    echo -e "  Restart:         ./start-all.sh"
    echo -e "  Rebuild image:   ./start-all.sh --rebuild"
    echo -e "                   (Rebuilds Docker image after src/ changes outside mount)"
    echo -e "  Complete reset:  ./start-all.sh --reset"
    echo -e "                   (Stops all services, restarts Docker to clear cache)"

    echo -e "\n${GREEN}Opening browser...${NC}"
    sleep 2
    open https://bluware-geoagent.dev 2>/dev/null || open http://localhost:3000
}

# Main execution
main() {
    # If reset mode, stop everything first
    if [ "$RESET_MODE" = true ]; then
        echo -e "\n${YELLOW}Stopping all existing services...${NC}"
        caddy stop 2>/dev/null || true
        ./stop-all.sh || true
        echo -e "${GREEN}✓ All services stopped${NC}"
        sleep 2
    fi

    check_docker
    start_docker_services  # Now includes MCP container with smart mount detection
    start_backend
    start_frontend
    start_caddy
    show_status
}

# Run main function
main
