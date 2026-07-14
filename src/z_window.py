"""
Z-window domain guard — Phase 10, Step 6.

Maps a formation interval (TWT and/or TVDSS bounds) onto a VDS's vertical (Z / sample) axis,
expressed in the axis's OWN native units, with the domain (time vs depth) and the depth-sign
convention DERIVED from the VDS metadata — never hardcoded or guessed.

The guard refuses to produce a window when the interval's domain does not match the VDS
(e.g. feeding depth metres into a time-domain seismic volume). Silently cropping the wrong
domain would yield a wrong-but-plausible result, which the project's data-integrity rules
forbid. Pure logic — no OpenVDS dependency, so it is unit-testable without a VDS.
"""

from typing import Any, Dict, Optional, Tuple

_TIME_UNITS = {"ms", "msec", "s", "sec"}
_DEPTH_UNITS = {"m", "meter", "metre", "ft", "feet"}
_TIME_NAME_HINTS = ("time", "twt")
_DEPTH_NAME_HINTS = ("depth", "tvd", "tvdss", "md")


def _detect_domain(sample_axis_name: str, sample_unit: str) -> Optional[str]:
    """Return 'time', 'depth', or None — using the unit first, then the axis name."""
    unit = (sample_unit or "").strip().lower()
    name = (sample_axis_name or "").strip().lower()
    if unit in _TIME_UNITS:
        return "time"
    if unit in _DEPTH_UNITS:
        return "depth"
    if any(h in name for h in _TIME_NAME_HINTS):
        return "time"
    if any(h in name for h in _DEPTH_NAME_HINTS):
        return "depth"
    return None


def _overlaps(lo: float, hi: float, alo: float, ahi: float) -> bool:
    return not (hi < alo or lo > ahi)


def resolve_z_window_for_axis(
    sample_axis_name: str,
    sample_unit: str,
    axis_min: float,
    axis_max: float,
    twt_bounds: Optional[Tuple[float, float]] = None,
    tvdss_bounds: Optional[Tuple[float, float]] = None,
) -> Dict[str, Any]:
    """Resolve a formation interval to a VDS Z-window in the axis's native units.

    Args:
        sample_axis_name: VDS sample-axis name (e.g. "Time", "Depth"), from metadata.
        sample_unit: VDS sample-axis unit (e.g. "ms", "m"), from metadata.
        axis_min, axis_max: sample-axis coordinate extent (native units), from metadata.
        twt_bounds: (top, base) two-way time in ms (from the checkshot bridge), or None.
        tvdss_bounds: (top, base) TVD sub-sea in m (negative below datum), or None.

    Returns on success:
        {domain, z_min, z_max, z_unit, requested:[lo,hi], clamped:bool, convention}
    On failure:
        {error: <reason>}
    """
    domain = _detect_domain(sample_axis_name, sample_unit)
    if domain is None:
        return {"error": (
            f"Cannot determine VDS Z-axis domain from name='{sample_axis_name}' "
            f"unit='{sample_unit}'. Cannot safely map a formation interval."
        )}

    alo, ahi = sorted((float(axis_min), float(axis_max)))

    if domain == "time":
        if twt_bounds is None:
            return {"error": (
                f"VDS is time-domain (unit='{sample_unit}') but no TWT bounds were supplied. "
                "The formation interval needs checkshot-derived TWT to scope a time-domain VDS."
            )}
        lo, hi = sorted((float(twt_bounds[0]), float(twt_bounds[1])))
        convention = "as-is"
    else:  # depth
        if tvdss_bounds is None:
            return {"error": (
                f"VDS is depth-domain (unit='{sample_unit}') but no TVDSS bounds were supplied."
            )}
        lo, hi = sorted((float(tvdss_bounds[0]), float(tvdss_bounds[1])))
        convention = "as-is"
        # TVDSS is negative-down; a positive-down depth axis needs a sign flip. Decide by
        # which convention actually overlaps the axis range (derived, not assumed).
        if not _overlaps(lo, hi, alo, ahi):
            flo, fhi = sorted((-lo, -hi))
            if _overlaps(flo, fhi, alo, ahi):
                lo, hi, convention = flo, fhi, "sign-flipped"

    requested = [lo, hi]

    if not _overlaps(lo, hi, alo, ahi):
        return {"error": (
            f"Formation interval {requested} does not overlap the survey Z range "
            f"[{alo}, {ahi}] {sample_unit} (domain={domain}). Refusing to crop."
        )}

    z_min = max(lo, alo)
    z_max = min(hi, ahi)
    clamped = (z_min != lo) or (z_max != hi)

    return {
        "domain": domain,
        "z_min": z_min,
        "z_max": z_max,
        "z_unit": sample_unit,
        "requested": requested,
        "clamped": clamped,
        "convention": convention,
    }
