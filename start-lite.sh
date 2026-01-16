#!/bin/bash

set -e

# Colors for output
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
NC='\033[0m' # No Color

echo -e "${GREEN}========================================${NC}"
echo -e "${GREEN}Starting VDS Explorer Stack (Lite Mode)${NC}"
echo -e "${GREEN}========================================${NC}"
echo -e "${YELLOW}Note: Running without Docker/Elasticsearch.${NC}"
echo -e "${YELLOW}Some features like metadata search might be limited.${NC}"

# Get absolute path to project root
PROJECT_ROOT="$(cd "$(dirname "$0")" && pwd)"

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
    echo -e "${YELLOW}Installing/Updating dependencies...${NC}"
    # Install backend dependencies
    pip install -r requirements.txt
    # Install MCP server dependencies (from root)
    pip install -r "${PROJECT_ROOT}/requirements.txt"

    # Kill any existing backend process
    lsof -ti:8000 | xargs kill -9 2>/dev/null || true

    # Start backend in background
    echo -e "${YELLOW}Starting FastAPI server on port 8000...${NC}"
    # Use standard environment variables for lite mode
    export ES_ENABLED=false
    export MOUNT_HEALTH_CHECK_ENABLED=false
    # Set MCP server path for local execution
    export MCP_SERVER_PATH="${PROJECT_ROOT}/src/openvds_mcp_server.py"
    chmod +x "${PROJECT_ROOT}/src/openvds_mcp_server.py"
    
    nohup python -m uvicorn app.main:app --reload --port 8000 --host 0.0.0.0 > /tmp/backend.log 2>&1 &
    BACKEND_PID=$!

    # Wait a bit and check if it's running
    sleep 3
    if ps -p $BACKEND_PID > /dev/null; then
        echo -e "${GREEN}✓ Backend server started (PID: $BACKEND_PID)${NC}"
        echo -e "${GREEN}  API: http://localhost:8000${NC}"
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

# Function to show status
show_status() {
    echo -e "\n${GREEN}========================================${NC}"
    echo -e "${GREEN}All Services Started!${NC}"
    echo -e "${GREEN}========================================${NC}"
    echo -e "\n${YELLOW}Service Status:${NC}"
    echo -e "  ${GREEN}✓${NC} Backend API: http://localhost:8000"
    echo -e "  ${GREEN}✓${NC} Frontend UI: http://localhost:3000"

    echo -e "\n${YELLOW}Logs:${NC}"
    echo -e "  Backend:  tail -f /tmp/backend.log"
    echo -e "  Frontend: tail -f /tmp/frontend.log"

    echo -e "\n${YELLOW}To stop all services:${NC}"
    echo -e "  lsof -ti:8000 | xargs kill -9"
    echo -e "  lsof -ti:3000 | xargs kill -9"

    echo -e "\n${GREEN}Opening browser...${NC}"
    sleep 2
    open http://localhost:3000
}

# Main execution
main() {
    start_backend
    start_frontend
    show_status
}

# Run main function
main
