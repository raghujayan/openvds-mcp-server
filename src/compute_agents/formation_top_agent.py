"""
Formation Top Compute Agent - Multi-Curve Formation Top Confirmation

For each formation top pick, checks multiple log curves for character changes
(gradient spikes) at the pick depth. Returns the number of confirming curves
and which ones confirm, feeding into VERITY's formation_top_mass().

Algorithm:
For each formation top (name + MD):
  1. For each log curve, extract values in ±window_m around the pick depth
  2. Compute first derivative (gradient) of log curve in that window
  3. If max |gradient| > gradient_threshold_sigma * curve_std → confirms
  4. Count confirming curves
"""

import logging
from typing import Any, Dict, List, Optional

import numpy as np

from .base import BaseComputeAgent

logger = logging.getLogger("formation-top-agent")


class FormationTopAgent(BaseComputeAgent):
    """Confirm formation top picks using multi-curve gradient analysis."""

    def confirm_formation_tops(
        self,
        formation_tops: List[Dict[str, Any]],
        log_curves: Dict[str, List[float]],
        depth_key: str = "DEPTH",
        window_m: float = 5.0,
        gradient_threshold_sigma: float = 2.0,
        pick_method: str = "manual",
    ) -> List[Dict[str, Any]]:
        """Confirm formation tops against multiple log curves.

        Args:
            formation_tops: List of {"name": str, "md": float} dicts.
            log_curves: Dict with depth_key and curve columns, e.g.
                        {"DEPTH": [...], "GR": [...], "RHOB": [...]}.
            depth_key: Name of the depth column in log_curves.
            window_m: Half-window in meters around pick depth for gradient check.
            gradient_threshold_sigma: Gradient must exceed this many σ of the
                                     curve's overall gradient to confirm.
            pick_method: "manual" or "auto" — used in mass function.

        Returns:
            List of dicts, one per formation top, with:
            - name, md, num_confirming_curves, pick_method,
              confirming_curves, total_curves_checked
        """
        if depth_key not in log_curves:
            logger.warning(f"Depth key '{depth_key}' not found in log_curves")
            return [
                {
                    "name": top["name"],
                    "md": top["md"],
                    "num_confirming_curves": 0,
                    "pick_method": pick_method,
                    "confirming_curves": [],
                    "total_curves_checked": 0,
                }
                for top in formation_tops
            ]

        depth = np.asarray(log_curves[depth_key], dtype=np.float64)

        # Identify curve columns (everything except depth)
        curve_names = [k for k in log_curves if k != depth_key]

        results = []
        for top in formation_tops:
            top_name = top["name"]
            top_md = float(top["md"])

            confirming = []
            checked = 0

            for curve_name in curve_names:
                values = np.asarray(log_curves[curve_name], dtype=np.float64)

                is_confirming = self._check_curve_at_depth(
                    depth, values, top_md, window_m, gradient_threshold_sigma
                )
                checked += 1

                if is_confirming:
                    confirming.append(curve_name)

            results.append({
                "name": top_name,
                "md": top_md,
                "num_confirming_curves": len(confirming),
                "pick_method": pick_method,
                "confirming_curves": confirming,
                "total_curves_checked": checked,
            })

        return results

    def _check_curve_at_depth(
        self,
        depth: np.ndarray,
        values: np.ndarray,
        pick_md: float,
        window_m: float,
        threshold_sigma: float,
    ) -> bool:
        """Check if a single curve shows a character change at the pick depth.

        Args:
            depth: Depth array (meters).
            values: Curve values at each depth.
            pick_md: Pick measured depth (meters).
            window_m: Half-window around pick.
            threshold_sigma: Number of σ for gradient to exceed.

        Returns:
            True if the curve confirms the formation top at this depth.
        """
        # Find samples within the window
        mask = (depth >= pick_md - window_m) & (depth <= pick_md + window_m)
        window_indices = np.where(mask)[0]

        if len(window_indices) < 3:
            # Not enough samples in window — can't evaluate
            return False

        window_values = values[window_indices]

        # Remove NaN values
        valid = ~np.isnan(window_values)
        if valid.sum() < 3:
            return False
        window_values = window_values[valid]

        # Compute gradient (first derivative) within the window
        gradient = np.diff(window_values)
        if len(gradient) == 0:
            return False

        max_abs_gradient = float(np.max(np.abs(gradient)))

        # Compare against the curve's overall gradient as baseline
        # Use the full curve to compute the standard deviation of gradients
        full_gradient = np.diff(values[~np.isnan(values)])
        if len(full_gradient) < 10:
            return False

        gradient_std = float(np.std(full_gradient))

        if gradient_std < 1e-12:
            # Constant curve — any nonzero gradient would be anomalous,
            # but a constant curve can't confirm anything
            return False

        # Confirm if the local gradient spike exceeds threshold
        return max_abs_gradient > threshold_sigma * gradient_std
