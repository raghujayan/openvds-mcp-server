# Phase 3: Wells on Map — Specification

## Overview

Display well locations as interactive markers on the SurveyMap canvas alongside seismic survey outlines. Clicking a well shows a popup with metadata and available data. Enables spatial context for interpretation.

## Requirements

### R1: Backend Endpoint

**`GET /api/wells/geo`**

Returns all wells with coordinates from OSDU. Mirrors the existing `/api/surveys/geo` pattern.

```json
{
  "wells": [
    {
      "id": "opendes:master-data--Well:volve-15-9-f-11-b",
      "name": "15/9-F-11 B",
      "lat": 58.4423,
      "lon": 1.8971
    }
  ],
  "count": 17
}
```

- Wells without coordinates: included with `lat: null, lon: null`
- Coordinates: WGS84 from OSDU — never hardcoded
- Reuses `_extract_well_coordinates()` from `osdu_tools.py`

### R2: Frontend Well Markers

`SurveyMap.tsx` gains:
- `wells: WellMarker[]` state, fetched from `GET /api/wells/geo`
- Diamond-shaped markers (distinct from circular survey markers)
- Different color from surveys (e.g., cyan for wells, orange for surveys)
- Wells with null coordinates are filtered from rendering (not from data)
- Toggle button: "Wells" on/off in legend/controls
- Wells rendered at z-index above surveys

### R3: Well Popup

Clicking a well marker shows a popup containing:
- Well name
- Coordinates (lat, lon)
- "Extract Trace" button (dispatches to Phase 4 API)
- "Close" button

### R4: Map Integration with ChatPage

`ChatPage.tsx` receives well selection events from SurveyMap:
- `onWellSelect(wellName: string)` callback
- Optionally pre-populates chat input with well-related query

### R5: No Hardcoded Data

- No hardcoded well positions, names, or field centers
- No placeholder/fallback coordinates
- Coordinates sourced exclusively from OSDU via the backend endpoint
- Wells without coordinates in OSDU show as `lat: null, lon: null` — not rendered

## Non-Requirements

- Well trajectory path on map (future — requires directional survey data)
- Well-to-survey proximity highlighting (future)
- Filtering wells by field or data availability (future)
