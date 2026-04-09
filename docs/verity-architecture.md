# VERITY Framework — Full Architecture Reference

Patent: US Provisional No. 64/002778 (filed March 11, 2026, CMG Ltd. via PCK IP Toronto, attorney Andrew Currier).
Title: "System and Method for Validated Subsurface Data Interpretation Using Multi-Tier AI Inference and Provenance Tracking."
Specification: 552 paragraphs, 5 independent + 6 dependent claims.

## Core Architecture — 9 Components

### 1. Metadata Extraction & Indexing Layer

Extracts structured metadata from VDS/SEG-Y into Elasticsearch. Enables metadata-first inference: answer questions from metadata before touching raw traces.

### 2. Local Inference Engine

Quantized models (1B-70B) running locally via browser WebGPU/WASM, Ollama, llama.cpp, or Docker. Handles validation, screening, QC. Seismic data never leaves local environment.

### 3. Cloud Inference Layer

Cloud LLM (Claude) for complex geological interpretation requiring multi-step reasoning.

### 4. Cloud-Burst Compute Layer

Serverless GPU compute (Modal, AWS Batch) for HPC workloads: FWI, RTM, spectral decomposition, attribute generation.

### 5. Domain-Specific Inference Router

Progressive data access state machine with three named states:

- **State 1: Metadata-only** — Local, no trace data accessed
- **State 2: Targeted data access** — Specific traces via MCP/OpenVDS
- **State 3: Volume-scale computation** — Cloud-burst HPC

Transitions governed by: query complexity, connectivity, validation outcomes, conflict factor K.

### 6. Anti-Hallucination Validation Engine

50+ geophysical domain rules with structured definitions.

**Rule structure:**
- Rule ID, Category, Trigger Condition, Enforcement Tier (CRITICAL/WARNING/PASS), Remediation Action, DS Mass Impact

**Enforcement:**
- CRITICAL violations block output
- Auto-remediation loop: identify missing evidence → execute tool call → regenerate → re-validate (max 2 retries)
- Auto-remediation uses Claude with a NEW prompt and constraints (not self-grading — ADR-004)

**Rule categories (7):**
1. Provenance
2. Geological Naming
3. Units
4. Interpretation Logic
5. Data Consistency
6. Spatial Validity
7. Temporal Consistency

### 7. Activity Model Lineage Tracker

Platform-agnostic provenance system. Every system operation logged as an Activity Instance.

**Activity Instance fields:**
- Instance ID, Template Reference, Parent Activity, Compute Tier, Input/Output References, Validation Result, Timestamps

**DAG properties:**
- Computationally active (not passive audit log)
- Enables: uncertainty propagation, staleness detection, conflict factor feedback, replay
- Maps to OSDU Work Product Components when OSDU is available, but operates standalone

**Key distinction from OSDU WPC:**
- Carries DS mass functions
- Supports forward traversal
- Captures AI reasoning provenance

### 8. Dempster-Shafer Confidence Scoring

Evidence-based confidence with uncertainty propagation.

**Mass functions:**
- m(H) belief, m(¬H) disbelief, m(Θ) ignorance. Must sum to 1.0.

**Dempster combination rule:**
- m_combined(A) = [1/(1-K)] × Σ m₁(B)·m₂(C) for B∩C=A

**Conflict factor K thresholds:**
- Low (<0.15): agree
- Moderate (0.15-0.35): flag
- High (≥0.35): suspend

**Sequential propagation:**
- m_downstream(H) = m_operation(H) × Bel_upstream

**Chain decay:**
- Bel_final = Bel_computed × α^n (α = 0.98-0.99)

**Output:** Belief-Plausibility interval [Bel, Pl], ignorance gap (Pl-Bel), conflict K.
Ignorance gap = value of additional data acquisition.

### 9. Context-Adaptive Calibration

80-dimensional metadata feature vector per survey:
- Acquisition signature (dims 1-15)
- Statistical signature (dims 16-40)
- Geological context (dims 41-60)
- Processing provenance (dims 61-80)

**Distance metric:**
- Geophysically-weighted: d(x,y) = sqrt((x-y)ᵀ W(c)(x-y)) where W(c) conditioned on task

**Analogue retrieval modifies:** validation rule tiers, DS mass functions, conflict K thresholds.

**Self-improving:** Interpretation outcomes feed back to refine weight matrix W(c).

**Cold-start:** Identity W (equal weights), fully functional, converges after 10-20 interpretations.

## Lineage-Aware Re-interpretation

- Change events from data sources (new well, reprocessed survey)
- Forward BFS traversal of DAG to find stale Activity Instances
- Materiality score: M = Δ_source × S(template, change_type) × λ^hops
- Priority: P = M × D(downstream_count) × Bel_current
- Re-execute in topological sort order (Kahn's algorithm)
- Delta report: ΔBel, ΔK, claim diffs, validation status changes
- Original activities preserved as superseded (versioned history)

## Key Patent Claims

1. **Validated interpretation pipeline:** metadata query → analogue retrieval → progressive routing → local compute → cloud interpretation → validation → auto-remediation → DS confidence → delivery with Bel/Pl → lineage recording
2. **Uncertainty propagation** through DAG with DS mass functions
3. **Forward traversal staleness detection** with materiality M = Δ × S × λ^hops
4. **Anti-hallucination:** CRITICAL rules → auto-remediation → re-validation → increased m(Θ) for remediated instances
5. **Progressive data access state machine** (metadata → targeted → volume-scale)

## Implementation Notes

- Activity Instances are platform-agnostic — work standalone, map to OSDU optionally
- SeismicCop (existing) maps to Tier 1 validation rules
- No AI self-validation (ADR-004) — all validation is deterministic rules + DS math
- Auto-remediation legitimately uses Claude (new prompt with constraints, not self-grading)
- Remediated activities carry higher m(Θ) than non-remediated (residual uncertainty from initial failure)
- DS propagation is an independent patent claim
- Development plan: 4 phases over 16 weeks, spec-driven TDD using Volve dataset (Equinor open data)
- Local model for development: Qwen3 30B-A3B via Ollama
