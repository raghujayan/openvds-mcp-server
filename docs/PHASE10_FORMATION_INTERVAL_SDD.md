# Phase 10 — Source-Grounded Formation Interval Resolution — Specification

> **Status:** Step 0 (contracts only). This document defines the contract; no behavior
> is implemented yet. Implementation follows in Steps 1–5 (TDD red→green).
>
> Companion plan: `openvds-mcp-server/plan-phase10-formation-interval.md`.

## Overview

GeoAgent must resolve a formation-interval term (e.g. "Hugin interval") into concrete,
provenance-tagged **per-wellbore bounds** in MD, TVDSS, and TWT — derived from raw
`*_Marker.txt` / `*_Checkshot.txt` source files, never from the model's trained geology
knowledge (project RULE #1: tool-backed evidence only).

Two tools are specified:
- **Tool A — `resolve_formation_name(term)`** — evidence-based name resolution: which
  canonical formation(s) and which wellbores match a free-text term.
- **Tool B — `get_formation_interval(formation, wellbore?)`** — per-wellbore interval
  derivation: paired Top/Base picks with depths, times, quality flags, and provenance.

**Source of truth:** raw `*_Marker.txt` + `Well_Checkshots/*` under the configured well
repo. OSDU is a lossy derivative (truncated names, dropped occurrence/flags) and is **not**
consulted by either tool. (See "Investigation findings" in the plan; recorded in project
`CLAUDE.md`.)

## Data Models (contracts)

These live in a new module `app/formation_interval.py`. They are pure data carriers — no
network, no OSDU, no implicit defaults that invent values.

### `FormationPick`

One marker pick (a Top or a Base) for a formation in one wellbore.

```python
@dataclass
class FormationPick:
    md: float                      # measured depth (m) — always present
    tvdss: float                   # TVD sub-sea (m, negative below sea level) — always present
    tvd: Optional[float] = None    # true vertical depth (m), if present in source
    twt: Optional[float] = None    # two-way time (ms); populated by the checkshot bridge
                                   #   (Step 2), NOT from the unverified marker 4th column
    flags: List[str] = []          # raw pick-quality tokens from source, verbatim
                                   #   (e.g. "NR", "FP", "NL", "FO"); empty if none
    easting: Optional[float] = None
    northing: Optional[float] = None
    source_line: Optional[int] = None  # 1-based line number in the source marker file

    # Derived booleans (the only two flag interpretations we assert; see R7)
    @property
    def is_fault_pick(self) -> bool:   # "FP" present
        ...
    @property
    def not_reached(self) -> bool:     # "NR" present
        ...
```

**Rules:**
- `md` and `tvdss` are required; a pick that lacks either is not a valid pick and is dropped
  by the parser (never zero-filled — RULE #1 / data-integrity).
- `twt` is `None` until the checkshot bridge (Step 2) supplies it. The marker file's 4th tail
  number is **unverified** (R2 below) and MUST NOT be copied into `twt` without validation.
- `flags` preserves *every* source token verbatim. We interpret only `FP` and `NR`
  (`is_fault_pick`, `not_reached`); other tokens (`NL`, `FO`, …) are carried but **not**
  assigned meaning — we don't invent semantics for codes we haven't verified.

### `FormationInterval`

One Top→Base pairing for a formation in one wellbore, at one occurrence.

```python
@dataclass
class FormationInterval:
    formation_canonical: str          # e.g. "Hugin Fm. VOLVE" (Top/Base suffix stripped)
    wellbore: str                     # e.g. "15/9-17"
    occurrence: int                   # pick occurrence index (1+); >1 for faulted/horizontal
    top: FormationPick                # always present
    base: Optional[FormationPick]     # None if no explicit Base pick (see R5)

    thickness_md: Optional[float]     # base.md - top.md; None if base is None
    thickness_tvdss: Optional[float]  # base.tvdss - top.tvdss; None if base is None

    is_inverted: bool                 # True if base is shallower than top (thickness < 0)
    base_is_null: bool                # True when base is None (well bottoms in-unit, or
                                      #   no explicit Base pick exists)

    source_file: str                  # absolute path to the marker file
    source_type: str = "marker_file"  # provenance tag; raw source (not OSDU)
```

**Rules:**
- `formation_canonical` is the marker name with a trailing whole-word `Top`/`Base` token
  stripped (case-insensitive). Qualifiers stay: `"Hugin Fm. VOLVE Top"` → `"Hugin Fm. VOLVE"`;
  `"NORDLAND GP. Top"` → `"NORDLAND GP."`; `"Heather Fm. Sand VOLVE Base"` →
  `"Heather Fm. Sand VOLVE"`. A marker with no `Top`/`Base` token (e.g. `Seabed`) keeps its
  full name and is treated as a single horizon (top-only; `base = None`).
- `thickness_*` are computed, never assumed. If `base is None`, both are `None`.
- `is_inverted` flags geologically impossible pairings (base above top) so consumers can
  surface uncertainty. We **do not** silently reorder, drop, or "fix" them (R4).

## Requirements

### R1 — Tool A: `resolve_formation_name`

```python
def resolve_formation_name(term: str, repo_root: Path) -> List[dict]:
    ...
```

Returns a list of candidate matches (empty list when nothing matches — **never a guess**):

```python
[
  {
    "canonical_name": "Hugin Fm. VOLVE",
    "wellbores": ["15/9-17", "15/9-F-11 B"],   # wells with ≥1 Top pick, sorted
    "pick_count": 8,                            # total Top picks across wells (occurrences counted)
    "match_type": "substring",                  # "exact" | "substring" | "case_insensitive"
  },
  ...
]
```

**Behavior:**
- Scans every `*_Marker.txt` under `repo_root` (the raw source) — **not** OSDU.
- Matches `term` against canonical formation names (Top/Base suffix already stripped),
  case-insensitively. `"Hugin"`, `"hugin"`, `"HUGIN"` all resolve to `"Hugin Fm. VOLVE"`.
- A term that matches no canonical name (e.g. `"Brent"`) → `[]`. No invented candidate.
- Generic: works for any formation; no hardcoded formation names or well names.
- `match_type` records how the match was made for transparency/lineage.

**Acceptance (Step 3 tests):**
- `"Hugin"` → exactly one candidate, `wellbores == ["15/9-17", "15/9-F-11 B"]`, `pick_count == 8`.
- Casing variants resolve identically.
- An absent term → `[]`.

### R2 — TWT provenance (Step 2 bridge)

- The marker file's 4th tail number is **unverified** (the seabed value does not fit a
  water-column TWT). It MUST NOT be used as `twt`.
- `FormationPick.twt` is derived by interpolating MD onto a monotonic MD→TWT mapping built
  from the wellbore's `Well_Checkshots/*_Checkshot.txt` file.
- If no checkshot exists for the wellbore, or MD is outside the checkshot range, `twt = None`
  (no extrapolation, no invention).

### R3 — Tool B: `get_formation_interval`

```python
def get_formation_interval(
    formation: str,
    wellbore: Optional[str],
    repo_root: Path,
) -> List[FormationInterval]:
    ...
```

**Behavior:**
- `formation` is matched as a canonical name using the same matching as Tool A.
- If `wellbore` is given, restrict to that wellbore; otherwise return intervals for every
  penetrating wellbore.
- Returns one `FormationInterval` per `(wellbore, occurrence)` pair, sorted by wellbore then
  occurrence.
- Non-penetrating well, or absent formation → `[]` (empty, not a guess).

### R4 — Top/Base pairing & multi-occurrence (faulted/horizontal wells)

- Pair `"<formation> Top"` with `"<formation> Base"` **by `(formation_canonical, occurrence)`**.
- Each pick carries its own `flags` (`FP`/`NR`/…) — the pairing does not filter on them.
- **Inverted intervals are kept and flagged.** In `15/9-F-11 B`, occurrence-pairing yields
  base-above-top for even occurrences (e.g. occ2: Top MD 3809.50 ↔ Base MD 3539.00). Set
  `is_inverted = True`, report the (negative) thickness, and surface both picks faithfully.
  Rationale: this is a real faulted/horizontal penetration; reconciling the structure is a
  downstream interpretation concern, not the resolver's job (RULE #1).
- Duplicate base depths (`3539, 3539, 3900, 3900, 4108, 4108, 4732` in F-11 B) are preserved
  as-is; we do not dedupe — each occurrence is a distinct source pick.

### R5 — Null base (well bottoms in-unit / no explicit Base)

- If a wellbore has a `Top` pick for the formation but **no** matching `Base` pick at that
  occurrence, `base = None`, `base_is_null = True`, and `thickness_* = None`.
- We do **not** infer the base from the next-deeper marker's top. (See Non-Requirements — this
  is a deliberate strict choice; flag for review if the seismic-crop goal later needs a base
  for top-only formations.)

### R6 — Provenance (lineage)

- Every `FormationInterval` records `source_file` (absolute path) and `source_type
  = "marker_file"`. Every `FormationPick` records `source_line` (1-based).
- This is the lineage VERITY requires: a claim about the Hugin interval traces to exact
  file + line in the raw source.

### R7 — No invented data / no hardcoding

- No synthetic, placeholder, or copied values. Missing `tvd`/`twt`/coords → `None`.
- `repo_root` is supplied by the caller (resolved from configuration/settings at the tool
  layer in Step 5) — **not** a hardcoded path. The module is dataset-agnostic.
- No hardcoded formation names, well names, depth ranges, EPSG codes, or sample counts.
- Only two flag interpretations are asserted (`FP`→fault pick, `NR`→not reached); all other
  tokens are preserved without interpretation.

## Source format notes (verified 2026-05-28, ground truth for Step 1)

Whitespace-delimited, **not** reliably fixed-width — column offsets vary between files:
- `15_9_17_Marker.txt`: no leading indent; **no flag column**; layout is
  `NO <well> <formation> <occurrence> <MD> <TVD> <TVDSS> [<4th#>] <Easting> <Northing> STAT`.
  Formation starts ~col 25, so the old `line[27:68]` slice truncates the first 2 chars and
  leaks the occurrence digit — this is the bug Step 1 fixes.
- `15_9_F_11_B_Marker.txt`: 2-space leading indent; **has a flag column** (`NL`/`FO`/`NR`/`FP`)
  between occurrence and MD.
- The trailing `STAT` token is a status marker, not a numeric field.
- Robust parsing (Step 1) must: locate the well name (`NO …`), take the formation as the text
  between the well name and the first numeric/flag field, capture `occurrence`, capture any
  non-numeric flag tokens before the depths, then read `MD/TVD/TVDSS` (+ optional 4th #) and
  the two UTM coordinates (the two values > 100000). Zero truncated names across all 8 files.

## Tool registration & data-source mode (Step 5 — contract only)

- Tool names exposed to Claude: `resolve_formation_name`, `get_formation_interval`.
- Added to the tool-definition registry alongside the existing `osdu_*`/well tools, each with
  `name`, `description`, `input_schema`.
- Data-source-mode wiring (`app/data_source_mode.py`): these read the authoritative **local**
  raw well repo. Classify so they are available when local/mixed data is in scope; document
  the exact classification when implemented. They never read OSDU.

## Non-Requirements (explicitly out of scope for Steps 0–5)

- Inferring a formation base from the next-deeper marker top (R5 strict-null stance).
- OSDU cross-check / reconciliation of raw vs OSDU picks.
- Seismic interval extraction (VDS Z-window crop) — plan Step 6.
- Well-tie / time-depth scoping — plan Step 7.
- Reconciling faulted/inverted picks into a single structural interval — consumers handle this.
- Rotating the hardcoded Azure secret in `models/osdu.py` (tracked separately).
