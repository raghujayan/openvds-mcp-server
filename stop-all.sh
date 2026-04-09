#!/bin/bash

# Colors for output
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
NC='\033[0m' # No Color

# Parse arguments
STOP_DOCKER=false
if [ "$1" == "--docker" ] || [ "$1" == "-d" ]; then
    STOP_DOCKER=true
fi

echo -e "${YELLOW}========================================${NC}"
echo -e "${YELLOW}Stopping VDS Explorer Stack${NC}"
echo -e "${YELLOW}========================================${NC}"

# Stop Caddy reverse proxy
echo -e "\n${YELLOW}Stopping Caddy reverse proxy...${NC}"
if command -v caddy &>/dev/null; then
    caddy stop 2>/dev/null && echo -e "${GREEN}✓ Caddy stopped${NC}" || echo -e "${YELLOW}Caddy not running${NC}"
else
    echo -e "${YELLOW}Caddy not installed${NC}"
fi

# Stop frontend (port 3000)
echo -e "\n${YELLOW}Stopping frontend server...${NC}"
if lsof -ti:3000 >/dev/null 2>&1; then
    lsof -ti:3000 | xargs kill -9
    echo -e "${GREEN}✓ Frontend stopped${NC}"
else
    echo -e "${YELLOW}Frontend not running${NC}"
fi

# Stop backend (port 8000)
echo -e "\n${YELLOW}Stopping backend server...${NC}"
if lsof -ti:8000 >/dev/null 2>&1; then
    lsof -ti:8000 | xargs kill -9
    echo -e "${GREEN}✓ Backend stopped${NC}"
else
    echo -e "${YELLOW}Backend not running${NC}"
fi

# Stop any running MCP containers
echo -e "\n${YELLOW}Stopping OpenVDS MCP containers...${NC}"
MCP_CONTAINERS=$(docker ps -q --filter "ancestor=openvds-mcp-server:latest" 2>/dev/null)
if [ ! -z "$MCP_CONTAINERS" ]; then
    echo "$MCP_CONTAINERS" | xargs docker stop
    echo -e "${GREEN}✓ MCP containers stopped${NC}"
else
    echo -e "${YELLOW}No MCP containers running${NC}"
fi

# Stop Docker compose services
echo -e "\n${YELLOW}Stopping Docker Compose services...${NC}"
cd "$(dirname "$0")"
docker-compose down 2>/dev/null
echo -e "${GREEN}✓ Docker services stopped${NC}"

# Clean up any orphaned containers
echo -e "\n${YELLOW}Cleaning up orphaned containers...${NC}"
ORPHANED=$(docker ps -a -q --filter "name=openvds-mcp-server" --filter "status=exited" 2>/dev/null)
if [ ! -z "$ORPHANED" ]; then
    echo "$ORPHANED" | xargs docker rm
    echo -e "${GREEN}✓ Orphaned containers removed${NC}"
else
    echo -e "${YELLOW}No orphaned containers${NC}"
fi

# Stop Docker Desktop if requested
if [ "$STOP_DOCKER" = true ]; then
    echo -e "\n${YELLOW}Stopping Docker Desktop...${NC}"
    
    # Gracefully quit Docker Desktop
    osascript -e 'quit app "Docker"' 2>/dev/null
    sleep 2
    
    # Force kill any remaining Docker processes
    echo -e "${YELLOW}Force killing Docker processes...${NC}"
    pkill -9 -f "Docker Desktop" 2>/dev/null
    pkill -9 -f "com.docker" 2>/dev/null
    sleep 2
    
    # Clean up stale sockets to prevent restart issues
    echo -e "${YELLOW}Cleaning up Docker sockets...${NC}"
    rm -f ~/.docker/run/docker.sock 2>/dev/null
    rm -f ~/.docker/run/*.sock 2>/dev/null
    rm -f ~/Library/Containers/com.docker.docker/Data/*.sock 2>/dev/null
    
    echo -e "${GREEN}✓ Docker Desktop stopped and sockets cleaned${NC}"
fi

echo -e "\n${GREEN}========================================${NC}"
echo -e "${GREEN}All services stopped!${NC}"
echo -e "${GREEN}========================================${NC}"

if [ "$STOP_DOCKER" = false ]; then
    echo -e "\n${YELLOW}Tip: Use './stop-all.sh --docker' to also stop Docker Desktop${NC}"
fi
