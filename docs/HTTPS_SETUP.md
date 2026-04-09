# Serving GeoAgent at https://bluware-geoagent.dev

## Overview

This document describes how to serve the GeoAgent application at `https://bluware-geoagent.dev` instead of `localhost:3000`. The approach adds a thin HTTPS reverse proxy (Caddy) in front of the existing stack — no changes to how the backend or frontend run internally.

## Architecture

```
                                  +------------------+
Browser ──HTTPS──> Caddy (:443) ──┤ /api/* , /ws     ├──> FastAPI (localhost:8000)
                  bluware-        │                  │
                  geoagent.dev    │ /* (everything   ├──> Vite Dev Server (localhost:3000)
                                  │   else)          │
                                  +------------------+
```

Caddy terminates TLS and reverse-proxies to the existing services. The backend and frontend continue to run on their current ports unchanged.

## Prerequisites

```bash
# 1. Install mkcert (creates locally-trusted SSL certificates)
brew install mkcert
mkcert -install   # one-time: installs the local CA into macOS keychain

# 2. Install Caddy (reverse proxy with auto-TLS)
brew install caddy
```

## Step 1: DNS — Point the domain to localhost

Add to `/etc/hosts`:

```
127.0.0.1   bluware-geoagent.dev
```

This makes the domain resolve to your local machine. For team access on the LAN, use the machine's IP instead (e.g., `10.7.4.116 bluware-geoagent.dev`) and distribute this hosts entry to team members, or set up a local DNS record.

## Step 2: Generate SSL Certificate

```bash
cd ~/code/openvds-mcp-server
mkdir -p certs
mkcert -cert-file certs/bluware-geoagent.dev.pem \
       -key-file certs/bluware-geoagent.dev-key.pem \
       bluware-geoagent.dev
```

This creates a certificate trusted by your macOS keychain. Chrome, Safari, and Firefox will show a green lock with no warnings.

**Note:** These certs are local-only. For team members on other machines, each person needs to run `mkcert -install` and regenerate, or share the root CA (see `mkcert -CAROOT`).

## Step 3: Create the Caddyfile

Create `Caddyfile` in the project root:

```caddy
bluware-geoagent.dev {
    tls certs/bluware-geoagent.dev.pem certs/bluware-geoagent.dev-key.pem

    # API and WebSocket requests → FastAPI backend
    handle /api/* {
        reverse_proxy localhost:8000
    }
    handle /ws {
        reverse_proxy localhost:8000 {
            # WebSocket upgrade
            header_up Connection {>Connection}
            header_up Upgrade {>Upgrade}
        }
    }

    # SSE (Server-Sent Events) — disable buffering for streaming
    handle /api/chat/*/stream {
        reverse_proxy localhost:8000 {
            flush_interval -1
        }
    }

    # Everything else → Vite frontend dev server
    handle {
        reverse_proxy localhost:3000
    }
}
```

## Step 4: Update Environment Configuration

### Backend `.env` (`mcp-ui-client/backend/.env`)

Change:
```
CORS_ORIGINS=http://localhost:3000,http://localhost:5173
```
To:
```
CORS_ORIGINS=https://bluware-geoagent.dev,http://localhost:3000,http://localhost:5173
```

Keep the localhost entries so direct-port access still works during development.

### Frontend `.env` (`mcp-ui-client/frontend/.env`)

Change:
```
VITE_API_URL=http://localhost:8000
```
To:
```
VITE_API_URL=https://bluware-geoagent.dev
```

### Backend CORS (`mcp-ui-client/backend/app/main.py`)

The CORS middleware currently allows `["*"]`. For HTTPS to work properly with credentials, update to read from the environment:

```python
import os

cors_origins = os.getenv("CORS_ORIGINS", "http://localhost:3000").split(",")

app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in cors_origins],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
```

## Step 5: Update `start-all.sh`

Add Caddy startup after the existing services. Insert before the final status message:

```bash
# Start Caddy reverse proxy for HTTPS
echo -e "${GREEN}Starting Caddy reverse proxy (https://bluware-geoagent.dev)...${NC}"
caddy stop 2>/dev/null || true
caddy start --config Caddyfile --adapter caddyfile
echo -e "${GREEN}Caddy running — access at https://bluware-geoagent.dev${NC}"
```

Add Caddy cleanup to any shutdown/cleanup function:

```bash
caddy stop 2>/dev/null || true
```

## Step 6: Verify

```bash
# Start the full stack
./start-all.sh

# Open in browser
open https://bluware-geoagent.dev
```

Expected:
- Green lock in browser (trusted local cert)
- Chat UI loads at `https://bluware-geoagent.dev`
- API calls route to backend via `/api/*`
- SSE streaming works for chat responses
- VERITY panel loads correctly

## Troubleshooting

### Certificate not trusted
```bash
mkcert -install   # re-install the local CA
# Restart browser after installing
```

### Port 443 already in use
```bash
sudo lsof -i :443   # find what's using it
caddy stop           # stop any existing Caddy
```

### CORS errors in browser console
Check that `CORS_ORIGINS` in `backend/.env` includes `https://bluware-geoagent.dev` (with `https`, not `http`).

### SSE streaming not working
Ensure the Caddyfile has `flush_interval -1` for the streaming endpoint. Without this, Caddy buffers the SSE response.

### WebSocket connection failed
Ensure the `/ws` handler in Caddyfile passes upgrade headers. Caddy handles this automatically in most cases, but explicit headers may be needed for some configurations.

## What Doesn't Change

- Backend still binds to `localhost:8000` (uvicorn)
- Frontend dev server still runs on `localhost:3000` (Vite)
- Docker MCP server unchanged (internal Docker networking)
- Elasticsearch still on `localhost:9200`
- All internal service-to-service communication stays on localhost
- Direct port access (`localhost:3000`, `localhost:8000`) still works

## For Production / Team Deployment

For deploying beyond a single developer machine:

1. **Real DNS**: Create an A record for `bluware-geoagent.dev` pointing to the server IP
2. **Real certificates**: Use Let's Encrypt (Caddy handles this automatically if the domain is publicly resolvable — just remove the `tls` line and Caddy auto-provisions)
3. **Build frontend**: Run `npm run build` and serve static files from Caddy/Nginx instead of proxying to Vite dev server
4. **Firewall**: Open port 443 only, keep 3000/8000 internal
5. **Docker Compose**: Add Caddy as a service in `docker-compose.yml` with the certs mounted as volumes
