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
                val_min = np.nanmin(val_arr)
                val_max = np.nanmax(val_arr)
                val_range = val_max - val_min if val_max > val_min else 1.0

                # Map curve values to crossline offset from well position
                normalized = (val_arr - val_min) / val_range  # 0 to 1
                xl_positions = well_xl - display_width + normalized * (2 * display_width)

                # GR convention: sand (low) = yellow, shale (high) = gray
                # Threshold at midpoint of the curve range
                threshold_xl = well_xl  # midpoint = well position

                # Fill sand side (low values, left of well) yellow
                ax.fill_betweenx(
                    twt_arr, well_xl, xl_positions,
                    where=(xl_positions < threshold_xl),
                    facecolor='#FFD700', alpha=0.5, zorder=4,
                    interpolate=True,
                )

                # Fill shale side (high values, right of well) gray
                ax.fill_betweenx(
                    twt_arr, well_xl, xl_positions,
                    where=(xl_positions >= threshold_xl),
                    facecolor='#808080', alpha=0.5, zorder=4,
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


# Global visualizer instance
_visualizer: Optional[SeismicVisualizer] = None


def get_visualizer() -> SeismicVisualizer:
    """Get global visualizer instance"""
    global _visualizer
    if _visualizer is None:
        _visualizer = SeismicVisualizer()
    return _visualizer
