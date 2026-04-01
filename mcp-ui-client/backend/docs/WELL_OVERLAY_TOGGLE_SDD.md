# Well Overlay Toggle — Specification (v2)

## Overview

Allow users to independently toggle formation tops and individual log curves on/off in seismic slice visualizations. Overlays persist across interactive slice navigation (slider changes).

## Requirements

### R1: Independent Toggle Control
- Formation tops: single on/off toggle
- Log curves: individual on/off toggle per curve type (GR, RHOB, DT, etc.)
- All toggles are independent — any combination is valid
- Available log curves are discovered from OSDU well data, not hardcoded

### R2: Frontend State

`WellOverlayState`:
```typescript
{
  wellName: string | null;        // Active well for overlays
  showTops: boolean;              // Formation tops on/off
  logCurveName: string | null;    // Currently active log curve (null = none)
  availableCurves: string[];      // Discovered from well data (e.g., ["GR", "RHOB", "DT"])
}
```

### R3: UI Design — VisualizationPanel Header

When a well is active (`wellName` is set), show overlay controls in the panel header:

```
3D View  [2 Slices]  | Well: 15/9-F-11 B | [Tops ✓] [GR ✓] [RHOB] [DT] |  [Controls] [X]
```

- **Tops** button: toggles `showTops`. Green when on.
- **Log curve** buttons: one per `availableCurves`. Only one active at a time (radio-style).
  Green when active. Clicking the active curve turns it off.
- Buttons use Eye/EyeOff icons.

### R4: Backend API Contract

**SliceRequest**:
```
POST /api/slices/extract
{
  "survey_id": "sd://...",
  "slice_type": "inline",
  "value": 10177,
  "colormap": "seismic",
  "well_name": "15/9-F-11 B",         // null → no overlays
  "log_curve_name": "GR",              // null → no log
  "show_formation_tops": true           // default true, requires well_name
}
```

**Toggle combinations → MCP args:**

| showTops | logCurve | well_name sent? | _skip_formation_tops | log_curve_name sent? |
|----------|----------|-----------------|----------------------|----------------------|
| false    | null     | no              | N/A                  | no                   |
| true     | null     | yes             | false                | no                   |
| false    | "GR"     | yes             | true                 | yes                  |
| true     | "GR"     | yes             | false                | yes                  |

### R5: MCP Server Contract

When `_skip_formation_tops=True`:
- Well positioning (CRS, XL) STILL computed (needed for log)
- Checkshots STILL fetched (needed for log MD→TWT)
- Tops NOT rendered (empty list to renderer)
- Log curve rendered if `log_curve_name` present

When `log_curve_name` set but no tops data:
- Code enters overlay path (condition: `tops_twt or log_curve_name`)
- Well position computed, log rendered without tops

### R6: Stale State Fix

**Problem:** `onWellOverlayChange` calls `setWellOverlay(newState)` then `handleSliceChange()`. React state update is async — `handleSliceChange` reads stale `wellOverlay` from its closure.

**Solution:** `handleSliceChange` accepts an optional overlay parameter. When called from `onWellOverlayChange`, pass the new overlay directly instead of relying on state:

```typescript
const handleSliceChange = useCallback(async (
  type: 'inline' | 'crossline' | 'time',
  value: number,
  overlayOverride?: WellOverlayState  // Use this instead of wellOverlay state
) => {
  const overlay = overlayOverride ?? wellOverlay;
  // ... use overlay.showTops, overlay.logCurveName in request body
}, [currentSurveyId, surveyBounds, wellOverlay]);
```

### R7: Available Curves Discovery

When `wellOverlay.wellName` is set and `availableCurves` is empty:
- Frontend fetches available curves from `/api/tools/osdu/get-well-logs` with no `curves` filter
- Populates `availableCurves` from response `available_curves` field
- This is a one-time fetch per well, not per toggle

### R8: Cache Invalidation

Overlay changes produce different images for same slice coordinates. Cache key is `(survey_id, slice_type, value, colormap)` — does not include overlay params. When overlays change, the cache may serve stale images. Acceptable for now.

## Non-Requirements

- 3D canvas overlay toggle (future phase)
- Multiple simultaneous log curves on same section (future)
- Per-well toggle when multiple wells overlaid (future)
- Persist toggle state across page reloads (future)
