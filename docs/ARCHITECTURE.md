# OpenVDS MCP Server - Architecture Overview

## System Purpose

The OpenVDS MCP Server is a **Model Context Protocol (MCP) server** that enables AI-assisted access to Bluware OpenVDS seismic and volumetric geophysical data. It bridges large-scale seismic datasets with AI systems like Claude, featuring a robust **anti-hallucination architecture** that ensures all data claims are grounded in actual computed values.

---

## High-Level Architecture Diagram

```
┌─────────────────────────────────────────────────────────────────────────────────┐
│                              CLIENT LAYER                                        │
├─────────────────────────────────────────────────────────────────────────────────┤
│                                                                                  │
│   ┌──────────────────────┐              ┌──────────────────────────────────┐    │
│   │   Claude Desktop     │              │         Web UI (React)           │    │
│   │   (Native Client)    │              │    ┌────────────────────────┐    │    │
│   │                      │              │    │ ChatPage               │    │    │
│   │  ┌────────────────┐  │              │    │ VDSProfileSelector     │    │    │
│   │  │ MCP Config     │  │              │    │ SystemStatusPanel      │    │    │
│   │  │ (stdio)        │  │              │    │ ValidationReports      │    │    │
│   │  └────────────────┘  │              │    └────────────────────────┘    │    │
│   └──────────┬───────────┘              └───────────────┬──────────────────┘    │
│              │                                          │                        │
│         stdio transport                            HTTP/SSE                      │
│              │                                          │                        │
└──────────────┼──────────────────────────────────────────┼────────────────────────┘
               │                                          │
               │                                          ▼
               │                          ┌───────────────────────────────────┐
               │                          │     FastAPI Backend (8000)        │
               │                          │  ┌─────────────────────────────┐  │
               │                          │  │ /api/chat/stream            │  │
               │                          │  │ /api/surveys                │  │
               │                          │  │ /api/extract/*              │  │
               │                          │  │ /api/validate/*             │  │
               │                          │  │ /api/agents/*               │  │
               │                          │  └─────────────────────────────┘  │
               │                          │              │                    │
               │                          │     ┌────────┴────────┐           │
               │                          │     │ Claude Client   │           │
               │                          │     │ (Anthropic API) │           │
               │                          │     └────────┬────────┘           │
               │                          └──────────────┼────────────────────┘
               │                                         │ stdio
               ▼                                         ▼
┌─────────────────────────────────────────────────────────────────────────────────┐
│                           MCP SERVER LAYER                                       │
├─────────────────────────────────────────────────────────────────────────────────┤
│                                                                                  │
│   ┌─────────────────────────────────────────────────────────────────────────┐   │
│   │                    OpenVDS MCP Server (openvds_mcp_server.py)           │   │
│   │                                                                          │   │
│   │   ┌─────────────────────────────────────────────────────────────────┐   │   │
│   │   │                         MCP TOOLS                                │   │   │
│   │   │  ┌──────────────┐ ┌───────────────┐ ┌──────────────────────┐    │   │   │
│   │   │  │get_survey_   │ │extract_inline │ │ extract_volume_      │    │   │   │
│   │   │  │info          │ │extract_xline  │ │ subset               │    │   │   │
│   │   │  │              │ │extract_time   │ │                      │    │   │   │
│   │   │  │list_surveys  │ │               │ │ compare_surveys      │    │   │   │
│   │   │  └──────────────┘ └───────────────┘ └──────────────────────┘    │   │   │
│   │   │  ┌──────────────┐ ┌───────────────┐ ┌──────────────────────┐    │   │   │
│   │   │  │compute_      │ │detect_        │ │ analyze_window       │    │   │   │
│   │   │  │global_stats  │ │outliers       │ │                      │    │   │   │
│   │   │  └──────────────┘ └───────────────┘ └──────────────────────┘    │   │   │
│   │   └─────────────────────────────────────────────────────────────────┘   │   │
│   │                                    │                                     │   │
│   │                                    ▼                                     │   │
│   │   ┌─────────────────────────────────────────────────────────────────┐   │   │
│   │   │              ANTI-HALLUCINATION LAYER (3-Tier Validation)       │   │   │
│   │   │                                                                  │   │   │
│   │   │   ┌─────────────────┐  ┌─────────────────┐  ┌────────────────┐  │   │   │
│   │   │   │  Seismic Cop    │  │ Data Integrity  │  │  Validation    │  │   │   │
│   │   │   │  (Meta-Agent)   │  │ Agent           │  │  Rules Engine  │  │   │   │
│   │   │   │                 │  │                 │  │                │  │   │   │
│   │   │   │ • Visual obs    │  │ • Truth verify  │  │ • CRS checks   │  │   │   │
│   │   │   │ • Geo interp    │  │ • Provenance    │  │ • Grid geom    │  │   │   │
│   │   │   │ • Quant claims  │  │ • Coord bounds  │  │ • Domain rules │  │   │   │
│   │   │   │ • Uncertainty   │  │                 │  │                │  │   │   │
│   │   │   └─────────────────┘  └─────────────────┘  └────────────────┘  │   │   │
│   │   └─────────────────────────────────────────────────────────────────┘   │   │
│   │                                    │                                     │   │
│   │                                    ▼                                     │   │
│   │   ┌─────────────────────────────────────────────────────────────────┐   │   │
│   │   │                      COMPUTE AGENTS (Phase 1)                    │   │   │
│   │   │                    Returns REAL DATA, not hypotheses             │   │   │
│   │   │                                                                  │   │   │
│   │   │   ┌─────────────────┐  ┌─────────────────┐  ┌────────────────┐  │   │   │
│   │   │   │ GlobalSampler   │  │ OutlierDetector │  │ WindowExtractor│  │   │   │
│   │   │   │ Agent           │  │ Agent           │  │ Agent          │  │   │   │
│   │   │   │                 │  │                 │  │                │  │   │   │
│   │   │   │ • Decimation    │  │ • Z-score       │  │ • Sub-volume   │  │   │   │
│   │   │   │   sampling      │  │   anomaly       │  │   extraction   │  │   │   │
│   │   │   │ • Histograms    │  │ • Spatial       │  │ • Local vs     │  │   │   │
│   │   │   │ • Percentiles   │  │   clustering    │  │   global stats │  │   │   │
│   │   │   │ • RMS profiles  │  │ • Coordinates   │  │                │  │   │   │
│   │   │   └─────────────────┘  └─────────────────┘  └────────────────┘  │   │   │
│   │   │                              │                                   │   │   │
│   │   │                     Results cached per survey_id                 │   │   │
│   │   └─────────────────────────────────────────────────────────────────┘   │   │
│   │                                    │                                     │   │
│   └────────────────────────────────────┼─────────────────────────────────────┘   │
│                                        │                                         │
└────────────────────────────────────────┼─────────────────────────────────────────┘
                                         │
                                         ▼
┌─────────────────────────────────────────────────────────────────────────────────┐
│                           DATA ACCESS LAYER                                      │
├─────────────────────────────────────────────────────────────────────────────────┤
│                                                                                  │
│   ┌────────────────────────────────────────────────────────────────────────┐    │
│   │                        VDS Client (vds_client.py)                       │    │
│   │                                                                         │    │
│   │   ┌──────────────────┐  ┌──────────────────┐  ┌───────────────────┐    │    │
│   │   │ OpenVDS SDK      │  │ Query Cache      │  │ Mount Health      │    │    │
│   │   │ Integration      │  │                  │  │ Checker           │    │    │
│   │   │                  │  │ • Performance    │  │                   │    │    │
│   │   │ • openvds.open() │  │   optimization   │  │ • VPN awareness   │    │    │
│   │   │ • Slice extract  │  │ • Frequent query │  │ • NFS monitoring  │    │    │
│   │   │ • Metadata read  │  │   caching        │  │ • Health checks   │    │    │
│   │   └──────────────────┘  └──────────────────┘  └───────────────────┘    │    │
│   │              │                    │                     │               │    │
│   └──────────────┼────────────────────┼─────────────────────┼───────────────┘    │
│                  │                    │                     │                    │
└──────────────────┼────────────────────┼─────────────────────┼────────────────────┘
                   │                    │                     │
                   ▼                    ▼                     ▼
┌─────────────────────────────────────────────────────────────────────────────────┐
│                          EXTERNAL SERVICES                                       │
├─────────────────────────────────────────────────────────────────────────────────┤
│                                                                                  │
│   ┌────────────────┐  ┌────────────────┐  ┌────────────────┐  ┌──────────────┐  │
│   │   VDS Files    │  │ Elasticsearch  │  │ Bluware        │  │  Anthropic   │  │
│   │   /vds-data    │  │ (Metadata)     │  │ License Server │  │  Claude API  │  │
│   │                │  │                │  │                │  │              │  │
│   │ • Seismic      │  │ • Pre-indexed  │  │ • 5053@license │  │ • claude-    │  │
│   │   volumes      │  │   metadata     │  │   .cloud       │  │   sonnet-4   │  │
│   │ • OpenVDS      │  │ • Fast queries │  │   .bluware.com │  │ • Tool use   │  │
│   │   format       │  │ • 100s surveys │  │ • SDK license  │  │ • Streaming  │  │
│   └────────────────┘  └────────────────┘  └────────────────┘  └──────────────┘  │
│                                                                                  │
└─────────────────────────────────────────────────────────────────────────────────┘
```

---

## Component Interaction Flow

```
                                    User Query
                                        │
                                        ▼
                    ┌───────────────────────────────────────┐
                    │         1. Client Interface           │
                    │   (Claude Desktop or React Web UI)    │
                    └───────────────────┬───────────────────┘
                                        │
                    ┌───────────────────▼───────────────────┐
                    │      2. MCP Server receives request   │
                    │         Registers available tools     │
                    └───────────────────┬───────────────────┘
                                        │
                    ┌───────────────────▼───────────────────┐
                    │      3. Claude selects & calls tool   │
                    │    (e.g., compute_global_statistics)  │
                    └───────────────────┬───────────────────┘
                                        │
                    ┌───────────────────▼───────────────────┐
                    │    4. Compute Agent executes on VDS   │
                    │      Returns ACTUAL computed data     │
                    └───────────────────┬───────────────────┘
                                        │
                    ┌───────────────────▼───────────────────┐
                    │   5. Anti-Hallucination Validation    │
                    │    Seismic Cop verifies all claims    │
                    └───────────────────┬───────────────────┘
                                        │
                    ┌───────────────────▼───────────────────┐
                    │   6. Validated Response to Client     │
                    │     With provenance & uncertainty     │
                    └───────────────────────────────────────┘
```

---

## Deployment Architecture

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                          Docker Compose Deployment                           │
├─────────────────────────────────────────────────────────────────────────────┤
│                                                                              │
│   ┌─────────────────────────────────────────────────────────────────────┐   │
│   │                         vds-network (bridge)                         │   │
│   │                                                                      │   │
│   │   ┌───────────────┐    ┌───────────────┐    ┌───────────────────┐   │   │
│   │   │   Frontend    │    │   Backend     │    │   MCP Server      │   │   │
│   │   │   (nginx)     │    │   (FastAPI)   │    │   (Python)        │   │   │
│   │   │               │    │               │    │                   │   │   │
│   │   │   Port: 3000  │───▶│   Port: 8000  │───▶│   stdio transport │   │   │
│   │   │               │    │               │    │                   │   │   │
│   │   │   React SPA   │    │   REST API    │    │   OpenVDS SDK     │   │   │
│   │   └───────────────┘    └───────────────┘    └───────────────────┘   │   │
│   │                                                       │              │   │
│   └───────────────────────────────────────────────────────┼──────────────┘   │
│                                                           │                  │
│                                           ┌───────────────┴───────────────┐  │
│                                           │      Volume Mounts            │  │
│                                           │  /vds-data (seismic volumes)  │  │
│                                           │  /app/src (source code)       │  │
│                                           └───────────────────────────────┘  │
│                                                                              │
└─────────────────────────────────────────────────────────────────────────────┘
                    │                    │                    │
                    ▼                    ▼                    ▼
            ┌───────────────┐    ┌───────────────┐    ┌───────────────┐
            │ Elasticsearch │    │ VDS Storage   │    │ License Server│
            │ :9200         │    │ NFS/Local     │    │ Bluware Cloud │
            └───────────────┘    └───────────────┘    └───────────────┘
```

---

## Anti-Hallucination Architecture (Key Innovation)

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                    THREE-TIER VALIDATION ARCHITECTURE                        │
├─────────────────────────────────────────────────────────────────────────────┤
│                                                                              │
│   TIER 1: Compute Agents (Prevention)                                        │
│   ────────────────────────────────────                                       │
│   • Agents return ONLY actual computed values                                │
│   • No hypothetical or estimated data allowed                                │
│   • Results cached per survey_id for consistency                             │
│                                                                              │
│   ┌─────────────────┐  ┌─────────────────┐  ┌─────────────────┐             │
│   │ GlobalSampler   │  │ OutlierDetector │  │ WindowExtractor │             │
│   │ (5-10 sec)      │  │ (5-15 sec)      │  │ (1-5 sec)       │             │
│   └─────────────────┘  └─────────────────┘  └─────────────────┘             │
│                                                                              │
├──────────────────────────────────────────────────────────────────────────────┤
│                                                                              │
│   TIER 2: Data Integrity Agent (Verification)                                │
│   ────────────────────────────────────────────                               │
│   • Validates all values against actual VDS data                             │
│   • Verifies coordinates within survey bounds                                │
│   • Tracks provenance for every claim                                        │
│                                                                              │
├──────────────────────────────────────────────────────────────────────────────┤
│                                                                              │
│   TIER 3: Seismic Cop (Enforcement)                                          │
│   ────────────────────────────────────                                       │
│   9 Validation Rule Categories:                                              │
│                                                                              │
│   ┌─────────────────────────────────────────────────────────────────────┐   │
│   │ 1. Visual Observations      │ Allowed without tools (image-based)  │   │
│   │ 2. Geological Interpretations│ Requires provenance citation        │   │
│   │ 3. Quantitative Claims      │ MUST come from compute agents        │   │
│   │ 4. Data Quality Assessments │ Requires actual computation          │   │
│   │ 5. Spatial Coordinates      │ Must be validated within bounds      │   │
│   │ 6. Comparative Statements   │ Requires evidence from both sources  │   │
│   │ 7. Statistical Consistency  │ Auto-checked (mean, std, percentiles)│   │
│   │ 8. Uncertainty Language     │ Required for all interpretations     │   │
│   │ 9. Reservoir Claims         │ Highest scrutiny level               │   │
│   └─────────────────────────────────────────────────────────────────────┘   │
│                                                                              │
└─────────────────────────────────────────────────────────────────────────────┘
```

---

## Technology Stack

| Layer | Technology | Purpose |
|-------|------------|---------|
| **Frontend** | React 18, TypeScript, Vite, Tailwind | Web UI |
| **Backend** | FastAPI, Python 3.10+, Uvicorn | REST API |
| **MCP Server** | Python, MCP SDK | AI Tool Server |
| **Data Access** | OpenVDS SDK 3.4.6 | Seismic Data |
| **Metadata** | Elasticsearch 8.11 | Fast Queries |
| **Compute** | NumPy, SciPy | Statistical Analysis |
| **Visualization** | Matplotlib, Pillow | Seismic Images |
| **AI** | Anthropic Claude API | Language Model |
| **Deployment** | Docker, Docker Compose | Containerization |

---

## Key Features

1. **Natural Language Data Discovery** - Query surveys using plain English
2. **Intelligent Data Extraction** - AI-assisted slice and volume extraction
3. **Anti-Hallucination Validation** - 3-tier validation ensures data accuracy
4. **VDS Profile Switching** - Dynamic data source selection
5. **Real-time Streaming** - SSE for progressive response display
6. **Metadata Caching** - Elasticsearch for instant survey lookups
7. **Mount Health Monitoring** - VPN/NFS awareness for reliability
