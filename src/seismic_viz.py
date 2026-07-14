"""
Seismic Visualization Module

Generates seismic images with proper colormaps and annotations
for display in Claude via MCP ImageContent
"""

import io
import base64
import numpy as np
import matplotlib
matplotlib.use('Agg')  # Non-interactive backend
import matplotlib.pyplot as plt
from matplotlib.colors import LinearSegmentedColormap
import logging
from typing import Optional, Tuple, Dict, Any, List
from PIL import Image

logger = logging.getLogger("seismic-viz")


def convert_md_to_twt(
    md: float,
    checkshots: List[Dict[str, float]],
) -> Optional[float]:
    """Convert measured depth to two-way time using checkshot data.

    Uses linear interpolation between checkshot points.
    Extrapolates below deepest checkshot using last interval velocity.

    Args:
        md: Measured depth in meters
        checkshots: List of {"md": float, "twt": float} pairs, sorted by MD

    Returns:
        Two-way time in ms, or None if conversion impossible
    """
    if not checkshots or md < 0:
        return None

    # Sort by MD
    cs = sorted(checkshots, key=lambda x: x["md"])

    # Exact match
    for c in cs:
        if abs(c["md"] - md) < 0.01:
            return c["twt"]

    # Interpolation
    for i in range(len(cs) - 1):
        if cs[i]["md"] <= md <= cs[i + 1]["md"]:
            frac = (md - cs[i]["md"]) / (cs[i + 1]["md"] - cs[i]["md"])
            return cs[i]["twt"] + frac * (cs[i + 1]["twt"] - cs[i]["twt"])

    # Extrapolation below deepest checkshot
    if md > cs[-1]["md"] and len(cs) >= 2:
        # Use velocity from last interval
        last_dmd = cs[-1]["md"] - cs[-2]["md"]
        last_dtwt = cs[-1]["twt"] - cs[-2]["twt"]
        if last_dmd > 0:
            velocity = last_dmd / last_dtwt  # m per ms
            extra_md = md - cs[-1]["md"]
            return cs[-1]["twt"] + extra_md / velocity

    # Above shallowest checkshot
    if md < cs[0]["md"] and len(cs) >= 2:
        frac = md / cs[0]["md"] if cs[0]["md"] > 0 else 0
        return cs[0]["twt"] * frac

    return None


class SeismicColorMaps:
    """Standard seismic colormaps"""

    @staticmethod
    def seismic():
        """Red-White-Blue seismic colormap (classic)"""
        colors = ['#0000FF', '#FFFFFF', '#FF0000']  # Blue-White-Red
        return LinearSegmentedColormap.from_list('seismic', colors)

    @staticmethod
    def seismic_gray():
        """Grayscale for amplitude display"""
        return 'gray'

    @staticmethod
    def seismic_petrel():
        """Petrel-style colormap"""
        colors = [
            '#000080',  # Dark blue
            '#0000FF',  # Blue
            '#00FFFF',  # Cyan
            '#FFFFFF',  # White
            '#FFFF00',  # Yellow
            '#FF0000',  # Red
            '#800000'   # Dark red
        ]
        return LinearSegmentedColormap.from_list('petrel', colors)


def compute_trace_log_correlation(
    trace_amplitudes: np.ndarray,
    trace_twt: np.ndarray,
    log_twt: List[float],
    log_values: List[float],
    curve_name: str,
) -> Dict[str, Any]:
    """Compute correlation between seismic trace and well log curve.

    Resamples the log to the seismic TWT grid via linear interpolation,
    then computes Pearson correlation over the overlapping window.

    For sonic curves (DT/DTS), computes reflection coefficient series first
    since seismic measures reflectivity, not slowness.

    Args:
        trace_amplitudes: 1D seismic trace values
        trace_twt: TWT axis for the trace (from VDS axis descriptor)
        log_twt: TWT values for each log sample (from checkshot conversion)
        log_values: Log curve values at each TWT
        curve_name: Curve mnemonic (determines correlation method)

    Returns:
        Dict with correlation_coefficient, p_value, n_samples, method, etc.
    """
    empty_result = {
        "correlation_coefficient": None,
        "p_value": None,
        "n_samples": 0,
        "twt_window": [0, 0],
        "method": "direct",
        "curve_name": curve_name,
        "interpretation": "insufficient data",
    }

    if len(log_twt) < 2 or len(log_values) < 2:
        return empty_result

    # Clean NaN/None from log data
    clean_twt = []
    clean_vals = []
    for t, v in zip(log_twt, log_values):
        if t is None or v is None:
            continue
        try:
            tf = float(t)
            vf = float(v)
            if np.isnan(tf) or np.isnan(vf):
                continue
            clean_twt.append(tf)
            clean_vals.append(vf)
        except (TypeError, ValueError):
            continue

    if len(clean_twt) < 2:
        return empty_result

    log_twt_arr = np.array(clean_twt)
    log_val_arr = np.array(clean_vals)

    # Find overlapping TWT window
    overlap_start = max(trace_twt[0], log_twt_arr[0])
    overlap_end = min(trace_twt[-1], log_twt_arr[-1])

    if overlap_end <= overlap_start:
        return empty_result

    # Mask seismic trace to overlap window
    trace_mask = (trace_twt >= overlap_start) & (trace_twt <= overlap_end)
    trace_twt_overlap = trace_twt[trace_mask]
    trace_amp_overlap = trace_amplitudes[trace_mask]

    if len(trace_twt_overlap) < 3:
        return empty_result

    # Resample log to seismic TWT grid via linear interpolation
    log_resampled = np.interp(trace_twt_overlap, log_twt_arr, log_val_arr)

    # Method selection based on curve type
    upper_name = curve_name.upper()
    rc_curves = {'DT', 'DTS'}

    if upper_name in rc_curves:
        # Sonic: compute reflection coefficient series
        # Impedance proxy: Z = 1e6 / DT (velocity = 1e6/DT in m/s when DT in us/m)
        safe_dt = np.clip(log_resampled, 1.0, None)  # avoid division by zero
        impedance = 1e6 / safe_dt
        # RC = (Z[i+1] - Z[i]) / (Z[i+1] + Z[i])
        rc = np.diff(impedance) / (impedance[:-1] + impedance[1:] + 1e-10)
        # Trim trace to match RC length (one shorter due to diff)
        compare_trace = trace_amp_overlap[:-1]
        compare_log = rc
        method = "reflection_coefficient"
    else:
        compare_trace = trace_amp_overlap
        compare_log = log_resampled
        method = "direct"

    # Remove any remaining NaN
    valid = np.isfinite(compare_trace) & np.isfinite(compare_log)
    compare_trace = compare_trace[valid]
    compare_log = compare_log[valid]

    n_samples = len(compare_trace)
    if n_samples < 3:
        result = empty_result.copy()
        result["n_samples"] = n_samples
        result["method"] = method
        return result

    # Pearson correlation
    from scipy import stats
    r, p = stats.pearsonr(compare_trace, compare_log)

    # Interpretation
    abs_r = abs(r)
    if abs_r >= 0.7:
        strength = "strong"
    elif abs_r >= 0.4:
        strength = "moderate"
    elif abs_r >= 0.2:
        strength = "weak"
    else:
        strength = "negligible"
    sign = "positive" if r >= 0 else "negative"

    return {
        "correlation_coefficient": round(float(r), 4),
        "p_value": float(p),
        "n_samples": n_samples,
        "twt_window": [float(overlap_start), float(overlap_end)],
        "method": method,
        "curve_name": curve_name,
        "interpretation": f"{strength} {sign}",
    }


def convert_log_to_twt(
    depths: List[float],
    values: List[float],
    checkshots: List[Dict[str, float]],
    twt_range: Optional[Tuple[float, float]] = None,
) -> Tuple[List[float], List[float]]:
    """Convert a log curve from measured depth to TWT.

    Filters out NaN values, depths that can't be converted,
    and optionally restricts to a TWT display range.

    Args:
        depths: MD values for each log sample
        values: Curve values at each depth
        checkshots: MD/TWT pairs for depth-to-time conversion
        twt_range: Optional (min_twt, max_twt) to filter to seismic display window

    Returns:
        (twt_values, filtered_curve_values) — parallel lists
    """
    if not checkshots or not depths:
        return [], []

    twt_out = []
    val_out = []
    for md, val in zip(depths, values):
        if val is None:
            continue
        try:
            val = float(val)
            if np.isnan(val):
                continue
        except (TypeError, ValueError):
            continue
        twt = convert_md_to_twt(md, checkshots)
        if twt is None:
            continue
        # Filter to seismic display range if provided
        if twt_range and (twt < twt_range[0] or twt > twt_range[1]):
            continue
        twt_out.append(twt)
        val_out.append(val)

    return twt_out, val_out


class SeismicVisualizer:
    """Generate seismic images for MCP display"""

    def __init__(self, dpi: int = 100, figsize: Tuple[int, int] = (10, 8)):
        self.dpi = dpi
        self.figsize = figsize
        self.colormaps = SeismicColorMaps()

    def create_inline_image(
        self,
        data: np.ndarray,
        inline_number: int,
        crossline_range: Tuple[int, int],
        sample_range: Tuple[int, int],
        colormap: str = 'seismic',
        title: Optional[str] = None,
        clip_percentile: float = 99.0
    ) -> bytes:
        """
        Create inline seismic image

        Args:
            data: 2D array [crosslines, samples]
            inline_number: Inline number for title
            crossline_range: (min, max) crossline numbers
            sample_range: (min, max) sample values (time/depth)
            colormap: 'seismic', 'gray', or 'petrel'
            title: Optional custom title
            clip_percentile: Percentile for amplitude clipping

        Returns:
            PNG image as bytes
        """
        fig, ax = plt.subplots(figsize=self.figsize, dpi=self.dpi)

        # Get colormap
        cmap = self._get_colormap(colormap)

        # Calculate amplitude clipping
        vmin, vmax = self._calculate_clip_range(data, clip_percentile)

        # Display image
        extent = [
            crossline_range[0], crossline_range[1],  # X-axis
            sample_range[1], sample_range[0]  # Y-axis (reversed for depth/time)
        ]

        im = ax.imshow(
            data.T,  # Transpose for proper orientation
            aspect='auto',
            cmap=cmap,
            extent=extent,
            vmin=vmin,
            vmax=vmax,
            interpolation='bilinear'
        )

        # Labels and title
        ax.set_xlabel('Crossline', fontsize=12, fontweight='bold')
        ax.set_ylabel('TWT (ms)', fontsize=12, fontweight='bold')

        if title:
            ax.set_title(title, fontsize=14, fontweight='bold')
        else:
            ax.set_title(f'Inline {inline_number}', fontsize=14, fontweight='bold')

        # Add colorbar
        cbar = plt.colorbar(im, ax=ax, label='Amplitude')
        cbar.ax.tick_params(labelsize=10)

        # Add grid
        ax.grid(True, alpha=0.3, linestyle='--', linewidth=0.5)

        # Add statistics text
        stats_text = f'Min: {data.min():.2f}\nMax: {data.max():.2f}\nMean: {data.mean():.2f}'
        ax.text(
            0.02, 0.98, stats_text,
            transform=ax.transAxes,
            fontsize=9,
            verticalalignment='top',
            bbox=dict(boxstyle='round', facecolor='wheat', alpha=0.5)
        )

        plt.tight_layout()

        # Convert to PNG bytes
        img_bytes = self._fig_to_bytes(fig)
        plt.close(fig)

        return img_bytes

    def create_inline_image_with_overlays(
        self,
        data: np.ndarray,
        inline_number: int,
        crossline_range: Tuple[int, int],
        sample_range: Tuple[int, int],
        formation_tops: Optional[List[Dict[str, Any]]] = None,
        log_curve: Optional[Dict[str, Any]] = None,
        colormap: str = 'seismic',
        title: Optional[str] = None,
        clip_percentile: float = 99.0,
    ) -> bytes:
        """Create inline seismic image with optional formation top overlays.

        Args:
            data: 2D array [crosslines, samples]
            inline_number: Inline number for title
            crossline_range: (min, max) crossline numbers
            sample_range: (min, max) sample values (time/depth)
            formation_tops: List of {"name": str, "twt_ms": float} dicts
            colormap: 'seismic', 'gray', or 'petrel'
            title: Optional custom title
            clip_percentile: Percentile for amplitude clipping

        Returns:
            PNG image as bytes
        """
        fig, ax = plt.subplots(figsize=self.figsize, dpi=self.dpi)

        cmap = self._get_colormap(colormap)
        vmin, vmax = self._calculate_clip_range(data, clip_percentile)

        extent = [
            crossline_range[0], crossline_range[1],
            sample_range[1], sample_range[0],
        ]

        im = ax.imshow(
            data.T, aspect='auto', cmap=cmap, extent=extent,
            vmin=vmin, vmax=vmax, interpolation='bilinear',
        )

        ax.set_xlabel('Crossline', fontsize=12, fontweight='bold')
        ax.set_ylabel('TWT (ms)', fontsize=12, fontweight='bold')

        if title:
            ax.set_title(title, fontsize=14, fontweight='bold')
        else:
            ax.set_title(f'Inline {inline_number}', fontsize=14, fontweight='bold')

        cbar = plt.colorbar(im, ax=ax, label='Amplitude')
        cbar.ax.tick_params(labelsize=10)
        ax.grid(True, alpha=0.3, linestyle='--', linewidth=0.5)

        stats_text = f'Min: {data.min():.2f}\nMax: {data.max():.2f}\nMean: {data.mean():.2f}'
        ax.text(0.02, 0.98, stats_text, transform=ax.transAxes, fontsize=9,
                verticalalignment='top',
                bbox=dict(boxstyle='round', facecolor='wheat', alpha=0.5))

        # Draw well trajectory with formation top tick marks at the well's
        # REAL crossline position (computed from CRS). This is a point measurement
        # display — not horizon lines across the section.
        if formation_tops:
            # Filter to major formations
            seen = set()
            major_tops = []
            skip_keywords = ["Base", "Sand VOLVE"]
            for top in formation_tops:
                twt = top.get("twt_ms")
                name = top.get("name", "")
                if twt is None or not name:
                    continue
                if not (sample_range[0] <= twt <= sample_range[1]):
                    continue
                base = name.split(".")[0] if "." in name else name.split(" Top")[0]
                if base in seen or any(kw in name for kw in skip_keywords):
                    continue
                seen.add(base)
                short_name = name.replace(" Top", "").replace(" GP", " Gp").strip()
                major_tops.append({"name": short_name, "twt_ms": twt})

            major_tops.sort(key=lambda t: t["twt_ms"])
            if len(major_tops) > 12:
                major_tops = major_tops[:12]

            if major_tops:
                xl_span = crossline_range[1] - crossline_range[0]
                time_span = sample_range[1] - sample_range[0]

                # Determine well crossline position
                # well_crossline is passed as part of formation_tops metadata
                # If not available, place at right margin with a note
                well_xl = formation_tops[0].get("_well_crossline")
                if well_xl is not None and crossline_range[0] <= well_xl <= crossline_range[1]:
                    track_x = well_xl
                    well_label = formation_tops[0].get("_well_name", "Well")
                else:
                    # No valid crossline — position at right margin
                    track_x = crossline_range[1] - xl_span * 0.02
                    well_label = formation_tops[0].get("_well_name", "Well") + " (approx.)"

                # Vertical well trajectory line
                ax.plot(
                    [track_x, track_x],
                    [sample_range[0], sample_range[1]],
                    color='#00FF00', linewidth=2.0, alpha=0.7, zorder=5,
                )

                # Well name label at top
                ax.text(
                    track_x, sample_range[0] + time_span * 0.01,
                    well_label,
                    fontsize=8, color='#00FF00', fontweight='bold',
                    ha='center', va='top', zorder=7,
                    bbox=dict(boxstyle='round,pad=0.25', facecolor='black', alpha=0.9,
                              edgecolor='#00FF00', linewidth=0.8),
                )

                # Stagger label positions to avoid overlap
                min_gap = time_span * 0.032
                label_ys = []
                for top in major_tops:
                    y = top["twt_ms"]
                    if label_ys and (y - label_ys[-1]) < min_gap:
                        y = label_ys[-1] + min_gap
                    label_ys.append(y)

                # Labels to the right of well if well is left of center, else left
                labels_right = track_x < (crossline_range[0] + crossline_range[1]) / 2

                for i, top in enumerate(major_tops):
                    twt = top["twt_ms"]
                    label_y = label_ys[i]
                    tick_half = xl_span * 0.012

                    # Horizontal tick mark at formation depth
                    ax.plot(
                        [track_x - tick_half, track_x + tick_half],
                        [twt, twt],
                        color='#00FF00', linewidth=1.8, alpha=1.0, zorder=6,
                    )

                    # Leader line and label
                    label_offset = xl_span * 0.02
                    if labels_right:
                        label_x = track_x + label_offset
                        ha = 'left'
                        leader_end = track_x + tick_half + xl_span * 0.005
                    else:
                        label_x = track_x - label_offset
                        ha = 'right'
                        leader_end = track_x - tick_half - xl_span * 0.005

                    if abs(label_y - twt) > 1:
                        ax.plot(
                            [leader_end, label_x],
                            [twt, label_y],
                            color='#00FF00', linewidth=0.4, alpha=0.4, zorder=5,
                        )

                    ax.text(
                        label_x, label_y, top["name"],
                        fontsize=6.5, color='#00FF00', fontweight='bold',
                        ha=ha, va='center', zorder=7,
                        bbox=dict(boxstyle='round,pad=0.2', facecolor='black',
                                  alpha=0.85, edgecolor='#00FF00', linewidth=0.5),
                    )

        # Draw log curve as filled wiggle at the well's crossline position
        if log_curve and log_curve.get("twt_values") and log_curve.get("curve_values"):
            twt_arr = np.array(log_curve["twt_values"])
            val_arr = np.array(log_curve["curve_values"])

            if len(twt_arr) > 0 and len(val_arr) > 0:
                well_xl = log_curve.get("well_crossline")
                curve_name = log_curve.get("name", "Log")

                if well_xl is None:
                    well_xl = crossline_range[1] - (crossline_range[1] - crossline_range[0]) * 0.02

                xl_span = crossline_range[1] - crossline_range[0]

                # Normalize curve values to crossline units for display width
                # The curve occupies ~8% of the crossline range on each side
                display_width = xl_span * 0.08
                upper_name = curve_name.upper()

                # Resistivity curves need logarithmic scaling (values span orders of magnitude)
                log_scale_curves = {'ILD', 'ILM', 'LLD', 'LLS', 'MSFL', 'RT', 'RXO',
                                    'AT10', 'AT60', 'AT90', 'AIT', 'RACEHM', 'RACELM',
                                    'RPCEHM', 'RPCELM', 'RD', 'RM'}
                if upper_name in log_scale_curves:
                    # Log10 scaling — clamp to positive values
                    safe_vals = np.clip(val_arr, 0.01, None)
                    val_arr_scaled = np.log10(safe_vals)
                else:
                    val_arr_scaled = val_arr

                # Use robust percentile clipping (2nd/98th) to avoid outlier-driven display
                p2 = np.nanpercentile(val_arr_scaled, 2)
                p98 = np.nanpercentile(val_arr_scaled, 98)
                val_range = p98 - p2 if p98 > p2 else 1.0

                # Map curve values to crossline offset from well position
                normalized = np.clip((val_arr_scaled - p2) / val_range, 0, 1)
                xl_positions = well_xl - display_width + normalized * (2 * display_width)

                # Curve-specific fill colors
                # GR: sand (low) = yellow, shale (high) = gray
                # SP: negative = sand, positive = shale (same convention)
                # Porosity curves (NPHI, PHIE): high = porous (blue), low = tight (brown)
                # Resistivity (ILD, LLD, RT, etc.): high = hydrocarbon (red), low = water (blue)
                # Density (RHOB): low = light (yellow), high = dense (brown)
                # Sonic (DT, DTS): high = slow/porous (blue), low = fast/tight (brown)
                # Caliper (CALI, BS): just show as line, no fill convention
                threshold_xl = well_xl  # midpoint = well position

                if upper_name in ('GR', 'SP', 'VSH'):
                    color_low, color_high = '#FFD700', '#808080'  # sand, shale
                elif upper_name in ('NPHI', 'PHIE'):
                    color_low, color_high = '#8B4513', '#4169E1'  # tight, porous
                elif upper_name in ('ILD', 'ILM', 'LLD', 'LLS', 'MSFL', 'RT', 'RXO', 'AT10', 'AT60', 'AT90', 'AIT'):
                    color_low, color_high = '#4169E1', '#FF4500'  # water, hydrocarbon
                elif upper_name in ('RHOB', 'DRHO'):
                    color_low, color_high = '#FFD700', '#8B4513'  # light, dense
                elif upper_name in ('DT', 'DTS'):
                    color_low, color_high = '#8B4513', '#4169E1'  # fast, slow/porous
                elif upper_name == 'PEF':
                    color_low, color_high = '#90EE90', '#8B008B'  # low PEF, high PEF
                else:
                    color_low, color_high = '#87CEEB', '#FF8C00'  # generic: light blue, dark orange

                ax.fill_betweenx(
                    twt_arr, well_xl, xl_positions,
                    where=(xl_positions < threshold_xl),
                    facecolor=color_low, alpha=0.5, zorder=4,
                    interpolate=True,
                )
                ax.fill_betweenx(
                    twt_arr, well_xl, xl_positions,
                    where=(xl_positions >= threshold_xl),
                    facecolor=color_high, alpha=0.5, zorder=4,
                    interpolate=True,
                )

                # Draw the curve line itself
                ax.plot(xl_positions, twt_arr, color='black', linewidth=0.5, alpha=0.7, zorder=5)

                # Curve name label at the top
                ax.text(
                    well_xl, sample_range[0] + (sample_range[1] - sample_range[0]) * 0.04,
                    curve_name,
                    fontsize=6, color='white', fontweight='bold',
                    ha='center', va='top', zorder=7,
                    bbox=dict(boxstyle='round,pad=0.15', facecolor='black', alpha=0.7),
                )

        plt.tight_layout()
        img_bytes = self._fig_to_bytes(fig)
        plt.close(fig)
        return img_bytes

    def create_crossline_image(
        self,
        data: np.ndarray,
        crossline_number: int,
        inline_range: Tuple[int, int],
        sample_range: Tuple[int, int],
        colormap: str = 'seismic',
        title: Optional[str] = None,
        clip_percentile: float = 99.0
    ) -> bytes:
        """
        Create crossline seismic image

        Args:
            data: 2D array [inlines, samples]
            crossline_number: Crossline number for title
            inline_range: (min, max) inline numbers
            sample_range: (min, max) sample values
            colormap: 'seismic', 'gray', or 'petrel'
            title: Optional custom title
            clip_percentile: Percentile for amplitude clipping

        Returns:
            PNG image as bytes
        """
        fig, ax = plt.subplots(figsize=self.figsize, dpi=self.dpi)

        # Get colormap
        cmap = self._get_colormap(colormap)

        # Calculate amplitude clipping
        vmin, vmax = self._calculate_clip_range(data, clip_percentile)

        # Display image
        extent = [
            inline_range[0], inline_range[1],
            sample_range[1], sample_range[0]
        ]

        im = ax.imshow(
            data.T,
            aspect='auto',
            cmap=cmap,
            extent=extent,
            vmin=vmin,
            vmax=vmax,
            interpolation='bilinear'
        )

        # Labels and title
        ax.set_xlabel('Inline', fontsize=12, fontweight='bold')
        ax.set_ylabel('TWT (ms)', fontsize=12, fontweight='bold')

        if title:
            ax.set_title(title, fontsize=14, fontweight='bold')
        else:
            ax.set_title(f'Crossline {crossline_number}', fontsize=14, fontweight='bold')

        # Add colorbar
        cbar = plt.colorbar(im, ax=ax, label='Amplitude')
        cbar.ax.tick_params(labelsize=10)

        # Add grid
        ax.grid(True, alpha=0.3, linestyle='--', linewidth=0.5)

        # Add statistics
        stats_text = f'Min: {data.min():.2f}\nMax: {data.max():.2f}\nMean: {data.mean():.2f}'
        ax.text(
            0.02, 0.98, stats_text,
            transform=ax.transAxes,
            fontsize=9,
            verticalalignment='top',
            bbox=dict(boxstyle='round', facecolor='wheat', alpha=0.5)
        )

        plt.tight_layout()

        # Convert to PNG bytes
        img_bytes = self._fig_to_bytes(fig)
        plt.close(fig)

        return img_bytes

    def create_timeslice_image(
        self,
        data: np.ndarray,
        time_value: int,
        inline_range: Tuple[int, int],
        crossline_range: Tuple[int, int],
        colormap: str = 'seismic',
        title: Optional[str] = None,
        clip_percentile: float = 99.0
    ) -> bytes:
        """
        Create time/depth slice (map view) image

        Args:
            data: 2D array [inlines, crosslines]
            time_value: Time/depth value for title
            inline_range: (min, max) inline numbers
            crossline_range: (min, max) crossline numbers
            colormap: 'seismic', 'gray', or 'petrel'
            title: Optional custom title
            clip_percentile: Percentile for amplitude clipping

        Returns:
            PNG image as bytes
        """
        # Adaptive downsampling for large images
        max_pixels = 800 * 600  # Max ~480k pixels
        current_pixels = data.shape[0] * data.shape[1]

        if current_pixels > max_pixels:
            # Downsample to reduce size
            downsample_factor = int(np.sqrt(current_pixels / max_pixels)) + 1
            logger.info(f"Downsampling timeslice by factor {downsample_factor} ({current_pixels} -> ~{current_pixels//downsample_factor**2} pixels)")
            data = data[::downsample_factor, ::downsample_factor]

        # Use lower DPI for timeslices
        dpi = 72  # Reduce from 100 to 72 for timeslices

        fig, ax = plt.subplots(figsize=self.figsize, dpi=dpi)

        # Get colormap
        cmap = self._get_colormap(colormap)

        # Calculate amplitude clipping
        vmin, vmax = self._calculate_clip_range(data, clip_percentile)

        # Display image
        extent = [
            crossline_range[0], crossline_range[1],
            inline_range[0], inline_range[1]
        ]

        im = ax.imshow(
            data,
            aspect='auto',
            cmap=cmap,
            extent=extent,
            origin='lower',
            vmin=vmin,
            vmax=vmax,
            interpolation='bilinear'
        )

        # Labels and title
        ax.set_xlabel('Crossline', fontsize=12, fontweight='bold')
        ax.set_ylabel('Inline', fontsize=12, fontweight='bold')

        if title:
            ax.set_title(title, fontsize=14, fontweight='bold')
        else:
            ax.set_title(f'Time/Depth Slice @ {time_value}', fontsize=14, fontweight='bold')

        # Add colorbar
        cbar = plt.colorbar(im, ax=ax, label='Amplitude')
        cbar.ax.tick_params(labelsize=10)

        # Add grid
        ax.grid(True, alpha=0.3, linestyle='--', linewidth=0.5)

        # Add statistics
        stats_text = f'Min: {data.min():.2f}\nMax: {data.max():.2f}\nMean: {data.mean():.2f}'
        ax.text(
            0.02, 0.98, stats_text,
            transform=ax.transAxes,
            fontsize=9,
            verticalalignment='top',
            bbox=dict(boxstyle='round', facecolor='wheat', alpha=0.5)
        )

        plt.tight_layout()

        # Convert to PNG bytes with custom DPI
        buf = io.BytesIO()
        fig.savefig(buf, format='png', bbox_inches='tight', dpi=dpi)
        buf.seek(0)
        img_bytes = buf.read()
        buf.close()
        plt.close(fig)

        return img_bytes

    def _get_colormap(self, colormap: str):
        """Get colormap object"""
        if colormap == 'seismic':
            return self.colormaps.seismic()
        elif colormap == 'gray':
            return self.colormaps.seismic_gray()
        elif colormap == 'petrel':
            return self.colormaps.seismic_petrel()
        else:
            logger.warning(f"Unknown colormap '{colormap}', using 'seismic'")
            return self.colormaps.seismic()

    def _calculate_clip_range(
        self,
        data: np.ndarray,
        percentile: float
    ) -> Tuple[float, float]:
        """Calculate amplitude clipping range based on percentile"""
        # Remove NaN values for percentile calculation
        valid_data = data[~np.isnan(data)]

        if len(valid_data) == 0:
            return 0.0, 1.0

        # Symmetric clipping around zero
        abs_max = np.percentile(np.abs(valid_data), percentile)
        return -abs_max, abs_max

    def _fig_to_bytes(self, fig) -> bytes:
        """Convert matplotlib figure to PNG bytes"""
        buf = io.BytesIO()
        fig.savefig(buf, format='png', bbox_inches='tight', dpi=self.dpi)
        buf.seek(0)
        img_bytes = buf.read()
        buf.close()
        return img_bytes

    def compress_image(
        self,
        img_bytes: bytes,
        max_size_kb: int = 800
    ) -> bytes:
        """
        Compress image if larger than max_size_kb

        Keeps image under MCP 1MB limit while maintaining quality.
        Uses JPEG for better compression if PNG optimization isn't enough.
        """
        size_kb = len(img_bytes) / 1024

        if size_kb <= max_size_kb:
            return img_bytes

        logger.info(f"Compressing image from {size_kb:.1f} KB to ~{max_size_kb} KB")

        # Open image
        img = Image.open(io.BytesIO(img_bytes))

        # Try PNG optimization first
        buf = io.BytesIO()
        img.save(buf, format='PNG', optimize=True, compress_level=9)
        buf.seek(0)
        compressed_bytes = buf.read()
        buf.close()

        new_size_kb = len(compressed_bytes) / 1024

        # If still too large, convert to JPEG
        if new_size_kb > max_size_kb:
            logger.info(f"PNG optimization insufficient ({new_size_kb:.1f} KB), converting to JPEG")

            # Convert to RGB (JPEG doesn't support RGBA)
            if img.mode == 'RGBA':
                rgb_img = Image.new('RGB', img.size, (255, 255, 255))
                rgb_img.paste(img, mask=img.split()[3])  # Use alpha as mask
                img = rgb_img

            # Calculate JPEG quality
            quality = int(85 * (max_size_kb / new_size_kb))
            quality = max(60, min(95, quality))

            buf = io.BytesIO()
            img.save(buf, format='JPEG', quality=quality, optimize=True)
            buf.seek(0)
            compressed_bytes = buf.read()
            buf.close()

            new_size_kb = len(compressed_bytes) / 1024
            logger.info(f"JPEG compressed to {new_size_kb:.1f} KB (quality={quality})")

        else:
            logger.info(f"PNG optimized to {new_size_kb:.1f} KB")

        return compressed_bytes


    def create_trace_comparison_image(
        self,
        trace_amplitudes: np.ndarray,
        sample_start: float,
        sample_end: float,
        sample_interval: float,
        well_name: str,
        sample_unit: str = "ms",
        log_curves: Optional[Dict[str, Dict]] = None,
        formation_tops: Optional[List[Dict]] = None,
        correlations: Optional[Dict[str, Dict]] = None,
        colormap: str = "seismic",
    ) -> bytes:
        """Create a side-by-side trace comparison image.

        Panels:
        - Left: Seismic wiggle trace with fill (positive=red, negative=blue)
        - Middle (optional): One panel per log curve in TWT
        - Formation tops as horizontal tick marks across all panels

        Args:
            trace_amplitudes: 1D seismic trace values
            sample_start: First sample coordinate (from VDS)
            sample_end: Last sample coordinate (from VDS)
            sample_interval: Sample spacing (from VDS)
            well_name: Well name for title
            sample_unit: "ms" or "m" (from VDS)
            log_curves: Dict of {curve_name: {"twt_values": [...], "curve_values": [...]}}
            formation_tops: List of {"name": str, "twt_ms": float}
            colormap: Color scheme name
        """
        num_panels = 1 + (len(log_curves) if log_curves else 0)
        fig_width = 3 + 2.5 * num_panels
        fig, axes = plt.subplots(
            1, num_panels,
            sharey=True,
            figsize=(min(fig_width, 14), 10),
            gridspec_kw={"wspace": 0.05},
        )
        if num_panels == 1:
            axes = [axes]

        # Time/depth axis for seismic trace — derived from VDS metadata
        num_samples = len(trace_amplitudes)
        twt_axis = np.linspace(sample_start, sample_end, num_samples)

        # Y-axis label — use proper abbreviation
        y_label = "TWT (ms)" if sample_unit == "ms" else "Depth (m)" if sample_unit == "m" else sample_unit.upper()

        # --- Panel 1: Seismic wiggle trace ---
        ax0 = axes[0]
        amp = trace_amplitudes
        # Normalize for display
        amp_abs_max = np.nanmax(np.abs(amp))
        amp_max = amp_abs_max if amp_abs_max > 0 else 1.0
        amp_norm = amp / amp_max

        ax0.fill_betweenx(twt_axis, 0, amp_norm, where=(amp_norm > 0),
                          facecolor='#FF4444', alpha=0.6)
        ax0.fill_betweenx(twt_axis, 0, amp_norm, where=(amp_norm < 0),
                          facecolor='#4444FF', alpha=0.6)
        ax0.plot(amp_norm, twt_axis, color='black', linewidth=0.5)
        ax0.axvline(0, color='gray', linewidth=0.3, linestyle='--')
        ax0.set_xlim(-1.3, 1.3)
        ax0.set_ylim(sample_end, sample_start)  # Inverted (deeper = lower)
        ax0.set_ylabel(y_label)
        ax0.set_title("Seismic Trace", fontsize=9, fontweight='bold')
        ax0.set_xlabel("Amplitude")
        ax0.tick_params(labelsize=7)

        # --- Log curve panels ---
        if log_curves:
            for i, (curve_name, curve_data) in enumerate(log_curves.items()):
                ax = axes[1 + i]
                twt_vals = np.array(curve_data.get("twt_values", []))
                curve_vals = np.array(curve_data.get("curve_values", []))

                if len(twt_vals) > 0 and len(curve_vals) > 0:
                    # Subsample to figure pixel height — more points than vertical
                    # pixels just overlap without adding visual information
                    fig_height_px = int(fig.get_figheight() * fig.dpi)
                    if len(twt_vals) > fig_height_px:
                        step = max(1, len(twt_vals) // fig_height_px)
                        twt_vals = twt_vals[::step]
                        curve_vals = curve_vals[::step]

                    ax.plot(curve_vals, twt_vals, color='black', linewidth=0.6)

                    # Curve-specific fill
                    upper = curve_name.upper()
                    if upper in ('GR', 'SP', 'VSH'):
                        val_mid = (np.nanmin(curve_vals) + np.nanmax(curve_vals)) / 2
                        ax.fill_betweenx(twt_vals, val_mid, curve_vals,
                                         where=(curve_vals < val_mid),
                                         facecolor='#FFD700', alpha=0.4)
                        ax.fill_betweenx(twt_vals, val_mid, curve_vals,
                                         where=(curve_vals >= val_mid),
                                         facecolor='#808080', alpha=0.4)
                    elif upper in ('ILD', 'ILM', 'LLD', 'LLS', 'RT', 'RXO', 'RD', 'RM'):
                        safe = np.clip(curve_vals, 0.01, None)
                        ax.clear()
                        ax.semilogx(safe, twt_vals, color='black', linewidth=0.6)
                    else:
                        val_mid = (np.nanmin(curve_vals) + np.nanmax(curve_vals)) / 2
                        ax.fill_betweenx(twt_vals, val_mid, curve_vals,
                                         facecolor='#87CEEB', alpha=0.3)

                ax.set_ylim(sample_end, sample_start)

                # Title with correlation if available
                corr_info = (correlations or {}).get(curve_name)
                if corr_info and corr_info.get("correlation_coefficient") is not None:
                    r_val = corr_info["correlation_coefficient"]
                    interp = corr_info["interpretation"]
                    # Color: green for strong, yellow for moderate, red for weak/negligible
                    abs_r = abs(r_val)
                    r_color = '#22c55e' if abs_r >= 0.6 else '#eab308' if abs_r >= 0.3 else '#ef4444'
                    ax.set_title(f"{curve_name}  r={r_val:.2f}", fontsize=9, fontweight='bold')
                    ax.set_xlabel(f"{interp} ({corr_info['method']})", fontsize=7, color=r_color)
                else:
                    ax.set_title(curve_name, fontsize=9, fontweight='bold')

                ax.tick_params(labelsize=7)

        # --- Formation tops across all panels ---
        if formation_tops:
            # Sort by TWT for stagger computation
            sorted_tops = sorted(formation_tops, key=lambda t: t.get("twt_ms", 0))

            # Stagger labels to avoid overlap — alternate left/right offset
            min_spacing = (sample_end - sample_start) * 0.02  # 2% of display range
            prev_twt = -9999.0

            for idx, top in enumerate(sorted_tops):
                twt = top.get("twt_ms")
                name = top.get("name", "")
                if twt is None:
                    continue

                for ax in axes:
                    ax.axhline(twt, color='#00FF00', linewidth=0.6, alpha=0.5, zorder=3)

                # Stagger: if too close to previous, offset horizontally
                x_base = axes[0].get_xlim()[0] + 0.05
                va = 'bottom'
                if twt - prev_twt < min_spacing and prev_twt > -9999:
                    # Offset to the right to avoid overlap
                    x_base = axes[0].get_xlim()[0] + 0.5
                    va = 'top'

                axes[0].text(
                    x_base, twt, name,
                    fontsize=5, color='#00FF00', fontweight='bold',
                    va=va, ha='left', zorder=4,
                    bbox=dict(boxstyle='round,pad=0.1', facecolor='black', alpha=0.7),
                )
                prev_twt = twt

        fig.suptitle(f"Well: {well_name}", fontsize=11, fontweight='bold')
        plt.tight_layout()
        img_bytes = self._fig_to_bytes(fig)
        plt.close(fig)
        return img_bytes

    def create_well_tie_image(
        self,
        synthetic_trace,
        seismic_trace,
        twt_range,
        well_name: str,
        correlation_coefficient: float,
        time_shift_ms: float,
        wavelet_freq_hz: float = 25.0,
        formation_tops: Optional[List[Dict]] = None,
    ) -> bytes:
        """Render a well-to-seismic tie: synthetic vs. real seismic wiggle, aligned.

        Visualizes the arrays the well-tie agent already produced (RULE #1 — no new
        data). Two panels share an inverted TWT axis; formation tops (if supplied)
        overlay both as green lines.

        Args:
            synthetic_trace: Synthetic seismogram amplitudes (from log reflectivity).
            seismic_trace: Real extracted seismic trace amplitudes.
            twt_range: (start_ms, end_ms) of the tie window.
            well_name: Well name for the title.
            correlation_coefficient: Normalized cross-correlation r.
            time_shift_ms: Optimal time shift from the tie.
            wavelet_freq_hz: Ricker wavelet dominant frequency (annotation only).
            formation_tops: Optional [{"name": str, "twt_ms": float}] overlays.

        Returns:
            PNG bytes.

        Raises:
            ValueError: if either trace is empty or shorter than 5 samples.

        Spec: docs/PHASE_WELLTIE_IMAGE_SDD.md
        """
        synthetic = np.asarray(synthetic_trace, dtype=np.float64)
        seismic = np.asarray(seismic_trace, dtype=np.float64)

        # Defensive: trim to the shorter length, reject degenerate input.
        n = min(len(synthetic), len(seismic))
        if n < 5:
            raise ValueError(
                f"Cannot render well-tie image: traces too short "
                f"(synthetic={len(synthetic)}, seismic={len(seismic)})"
            )
        synthetic = synthetic[:n]
        seismic = seismic[:n]

        start_ms, end_ms = float(twt_range[0]), float(twt_range[1])
        twt_axis = np.linspace(start_ms, end_ms, n)

        fig, axes = plt.subplots(
            1, 2, sharey=True, figsize=(7, 10),
            gridspec_kw={"wspace": 0.08},
        )

        for ax, amp, title in (
            (axes[0], synthetic, "Synthetic"),
            (axes[1], seismic, "Seismic"),
        ):
            abs_max = np.nanmax(np.abs(amp))
            amp_norm = amp / (abs_max if abs_max > 0 else 1.0)
            ax.fill_betweenx(twt_axis, 0, amp_norm, where=(amp_norm > 0),
                             facecolor='#FF4444', alpha=0.6)
            ax.fill_betweenx(twt_axis, 0, amp_norm, where=(amp_norm < 0),
                             facecolor='#4444FF', alpha=0.6)
            ax.plot(amp_norm, twt_axis, color='black', linewidth=0.5)
            ax.axvline(0, color='gray', linewidth=0.3, linestyle='--')
            ax.set_xlim(-1.3, 1.3)
            ax.set_ylim(end_ms, start_ms)  # inverted: deeper = lower
            ax.set_title(title, fontsize=9, fontweight='bold')
            ax.set_xlabel("Amplitude")
            ax.tick_params(labelsize=7)
        axes[0].set_ylabel("TWT (ms)")

        # Formation tops across both panels
        if formation_tops:
            for top in sorted(formation_tops, key=lambda t: t.get("twt_ms", 0)):
                twt = top.get("twt_ms")
                if twt is None:
                    continue
                for ax in axes:
                    ax.axhline(twt, color='#00FF00', linewidth=0.6, alpha=0.5, zorder=3)
                axes[0].text(
                    axes[0].get_xlim()[0] + 0.05, twt, top.get("name", ""),
                    fontsize=5, color='#00FF00', fontweight='bold',
                    va='bottom', ha='left', zorder=4,
                    bbox=dict(boxstyle='round,pad=0.1', facecolor='black', alpha=0.7),
                )

        fig.suptitle(
            f"Well-to-Seismic Tie: {well_name}   "
            f"r={correlation_coefficient:.2f}   "
            f"Δt={time_shift_ms:.1f} ms   "
            f"({wavelet_freq_hz:.0f} Hz Ricker)",
            fontsize=11, fontweight='bold',
        )
        plt.tight_layout()
        img_bytes = self._fig_to_bytes(fig)
        plt.close(fig)
        return img_bytes

    def create_horizon_section_image(
        self,
        data: np.ndarray,
        crossline_range: Tuple[int, int],
        sample_range: Tuple[int, int],
        horizon_twt: List[Optional[float]],
        well_crossline: int,
        seed_twt_ms: float,
        residual_ms: float,
        coverage: float,
        polarity: str,
        formation_name: str,
        well_name: str,
        colormap: str = "seismic",
        clip_percentile: float = 99.0,
    ) -> bytes:
        """Render a seismic section with the auto-tracked horizon overlaid.

        Args:
            data: 2D section [n_traces, n_samples] of real amplitudes.
            crossline_range: (min, max) crossline numbers for the x-axis.
            sample_range: (min_ms, max_ms) TWT for the y-axis.
            horizon_twt: per-trace tracked TWT (None for gaps — drawn as breaks).
            well_crossline: crossline number of the seed well (marked).
            seed_twt_ms: real marker TWT at the well (seed point).
            residual_ms: |horizon TWT at well − seed TWT| (validation residual).
            coverage: fraction of the section tracked.
            polarity: "peak" or "trough".
            formation_name: seed formation name.
            well_name: seed well name.

        Returns:
            PNG bytes.

        Spec: docs/PHASE_HORIZON_AUTOTRACK_SDD.md
        """
        data = np.asarray(data, dtype=np.float64)
        n_traces = data.shape[0]

        fig, ax = plt.subplots(figsize=self.figsize, dpi=self.dpi)
        cmap = self._get_colormap(colormap)
        vmin, vmax = self._calculate_clip_range(data, clip_percentile)
        extent = [crossline_range[0], crossline_range[1], sample_range[1], sample_range[0]]
        ax.imshow(data.T, aspect='auto', cmap=cmap, extent=extent,
                  vmin=vmin, vmax=vmax, interpolation='bilinear')

        # Map trace index → crossline number, draw horizon (gaps as NaN breaks).
        xl_axis = np.linspace(crossline_range[0], crossline_range[1], n_traces)
        hz = np.array([np.nan if v is None else float(v) for v in horizon_twt])
        ax.plot(xl_axis, hz, color='#00FF00', linewidth=1.6, label='Tracked horizon')

        # Mark the well crossline and the seed point.
        ax.axvline(well_crossline, color='yellow', linewidth=0.8, linestyle='--', alpha=0.8)
        ax.plot([well_crossline], [seed_twt_ms], marker='o', markersize=7,
                markeredgecolor='black', markerfacecolor='yellow', zorder=5,
                label=f'Seed: {formation_name} @ {well_name}')

        ax.set_xlabel('Crossline', fontsize=12, fontweight='bold')
        ax.set_ylabel('TWT (ms)', fontsize=12, fontweight='bold')
        ax.set_title(
            f'Horizon Validation — {formation_name}\n'
            f'residual={residual_ms:.1f} ms   coverage={coverage*100:.0f}%   '
            f'polarity={polarity}',
            fontsize=13, fontweight='bold',
        )
        ax.legend(loc='upper right', fontsize=8, framealpha=0.7)
        ax.grid(True, alpha=0.3, linestyle='--', linewidth=0.5)

        plt.tight_layout()
        img_bytes = self._fig_to_bytes(fig)
        plt.close(fig)
        return img_bytes


# Global visualizer instance
_visualizer: Optional[SeismicVisualizer] = None


def get_visualizer() -> SeismicVisualizer:
    """Get global visualizer instance"""
    global _visualizer
    if _visualizer is None:
        _visualizer = SeismicVisualizer()
    return _visualizer
