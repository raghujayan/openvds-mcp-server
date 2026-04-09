"""
SNR Compute Agent - Signal-to-Noise Ratio Estimation

Computes windowed SNR from seismic data:
  SNR_dB = 20 * log10(RMS_signal / RMS_noise)

Inputs:
  - signal window: sub-volume around the target (user-specified or from prior extraction)
  - noise window: sub-volume from a quiet zone (user-specified or auto-picked from edges)

Output: snr_db (float) — feeds directly into VERITY's snr_mass(snr_db).

Returns ONLY numerical results, no interpretation.
"""

import logging
import time
from typing import Any, Dict, Optional, Tuple

import numpy as np

from .base import BaseComputeAgent

try:
    import openvds
    HAS_OPENVDS = True
except ImportError:
    HAS_OPENVDS = False

logger = logging.getLogger("snr-compute-agent")

# Cap to avoid inf when noise is zero
_SNR_CAP_DB = 60.0
# Floor to avoid -inf when signal is zero
_SNR_FLOOR_DB = -60.0


class SNRComputeAgent(BaseComputeAgent):
    """Windowed signal-to-noise ratio estimation from seismic data.

    Inherits from BaseComputeAgent for proper VDS null value handling.
    """

    def __init__(self, vds_client=None):
        super().__init__(vds_client)

    def compute_snr_from_data(
        self,
        signal_data: np.ndarray,
        noise_data: np.ndarray,
    ) -> Dict[str, Any]:
        """Compute SNR from pre-extracted signal and noise arrays.

        This is the pure-computation method, testable without VDS.

        Args:
            signal_data: 1D or flattened array of signal samples
            noise_data: 1D or flattened array of noise samples

        Returns:
            Dict with snr_db, signal_rms, noise_rms, sample counts
        """
        start_time = time.time()

        # Flatten and clean
        signal_flat = signal_data.flatten().astype(np.float64)
        noise_flat = noise_data.flatten().astype(np.float64)

        # Remove NaN/Inf
        signal_clean = signal_flat[np.isfinite(signal_flat)]
        noise_clean = noise_flat[np.isfinite(noise_flat)]

        if len(signal_clean) == 0 or len(noise_clean) == 0:
            return {
                "snr_db": _SNR_FLOOR_DB,
                "signal_rms": 0.0,
                "noise_rms": 0.0,
                "signal_sample_count": len(signal_clean),
                "noise_sample_count": len(noise_clean),
                "execution_time_ms": (time.time() - start_time) * 1000,
            }

        signal_rms = float(np.sqrt(np.mean(signal_clean ** 2)))
        noise_rms = float(np.sqrt(np.mean(noise_clean ** 2)))

        # Compute SNR in dB with capping
        if noise_rms < 1e-30:
            snr_db = _SNR_CAP_DB
        elif signal_rms < 1e-30:
            snr_db = _SNR_FLOOR_DB
        else:
            snr_db = 20.0 * np.log10(signal_rms / noise_rms)
            snr_db = float(np.clip(snr_db, _SNR_FLOOR_DB, _SNR_CAP_DB))

        execution_time_ms = (time.time() - start_time) * 1000

        return {
            "snr_db": snr_db,
            "signal_rms": signal_rms,
            "noise_rms": noise_rms,
            "signal_sample_count": len(signal_clean),
            "noise_sample_count": len(noise_clean),
            "execution_time_ms": execution_time_ms,
        }

    def compute_snr(
        self,
        survey_id: str,
        signal_inline_range: Tuple[int, int],
        signal_crossline_range: Tuple[int, int],
        signal_sample_range: Tuple[int, int],
        noise_inline_range: Optional[Tuple[int, int]] = None,
        noise_crossline_range: Optional[Tuple[int, int]] = None,
        noise_sample_range: Optional[Tuple[int, int]] = None,
    ) -> Dict[str, Any]:
        """Compute SNR from VDS data using signal and noise windows.

        If noise window is not specified, auto-picks from the first/last 10%
        of the sample range (typically the shallowest section where signal is weakest).

        Args:
            survey_id: Survey identifier
            signal_inline_range: (min, max) inline coordinates for signal window
            signal_crossline_range: (min, max) crossline coordinates for signal window
            signal_sample_range: (min, max) sample indices for signal window
            noise_inline_range: (min, max) inline coordinates for noise (auto if None)
            noise_crossline_range: (min, max) crossline coordinates for noise (auto if None)
            noise_sample_range: (min, max) sample indices for noise (auto if None)

        Returns:
            Dict with snr_db, signal/noise RMS, sample counts, window definitions
        """
        if not self.vds_client:
            raise ValueError("VDS client not initialized")

        logger.info(
            f"Computing SNR for {survey_id}: "
            f"signal IL {signal_inline_range}, XL {signal_crossline_range}, "
            f"S {signal_sample_range}"
        )

        handle = self.vds_client._get_vds_handle(survey_id)
        layout = openvds.getLayout(handle)
        manager = openvds.getAccessManager(handle)
        no_value = self.get_vds_no_value(survey_id)

        # Axis descriptors for coordinate conversion
        inline_axis = layout.getAxisDescriptor(2)
        crossline_axis = layout.getAxisDescriptor(1)
        num_samples_total = layout.getDimensionNumSamples(0)

        # Convert signal window coordinates to indices
        sig_il_min = round(inline_axis.coordinateToSampleIndex(signal_inline_range[0]))
        sig_il_max = round(inline_axis.coordinateToSampleIndex(signal_inline_range[1]))
        sig_xl_min = round(crossline_axis.coordinateToSampleIndex(signal_crossline_range[0]))
        sig_xl_max = round(crossline_axis.coordinateToSampleIndex(signal_crossline_range[1]))
        sig_s_min, sig_s_max = signal_sample_range

        # Validate sample range BEFORE clamping — reject if out of bounds
        num_il_total = layout.getDimensionNumSamples(2)
        num_xl_total = layout.getDimensionNumSamples(1)
        if sig_s_min >= num_samples_total or sig_s_max > num_samples_total:
            return {
                "error": f"Signal sample range [{sig_s_min}, {sig_s_max}] exceeds actual data "
                         f"(0 to {num_samples_total} samples). Note: survey metadata 'sample_range' "
                         f"reports TWT/depth coordinates, not array indices. "
                         f"Use sample indices 0-{num_samples_total - 1}.",
                "actual_dimensions": {
                    "num_samples": num_samples_total,
                    "num_inlines": num_il_total,
                    "num_crosslines": num_xl_total,
                },
                "snr_db": None,
            }

        # Clamp signal indices (minor edge adjustments only)
        sig_il_min = max(0, min(sig_il_min, num_il_total - 1))
        sig_il_max = max(sig_il_min + 1, min(sig_il_max + 1, num_il_total))
        sig_xl_min = max(0, min(sig_xl_min, num_xl_total - 1))
        sig_xl_max = max(sig_xl_min + 1, min(sig_xl_max + 1, num_xl_total))
        sig_s_min = max(0, min(sig_s_min, num_samples_total - 1))
        sig_s_max = max(sig_s_min + 1, min(sig_s_max, num_samples_total))

        # Auto-pick noise window if not specified
        if noise_inline_range is None or noise_crossline_range is None or noise_sample_range is None:
            # Use same inline/crossline as signal, but top 10% of sample range
            noise_il_min, noise_il_max = sig_il_min, sig_il_max
            noise_xl_min, noise_xl_max = sig_xl_min, sig_xl_max
            top_samples = max(int(num_samples_total * 0.1), 10)
            noise_s_min, noise_s_max = 0, top_samples
            logger.info(f"Auto-picked noise window: samples [0, {top_samples}]")
        else:
            noise_il_min = round(inline_axis.coordinateToSampleIndex(noise_inline_range[0]))
            noise_il_max = round(inline_axis.coordinateToSampleIndex(noise_inline_range[1]))
            noise_xl_min = round(crossline_axis.coordinateToSampleIndex(noise_crossline_range[0]))
            noise_xl_max = round(crossline_axis.coordinateToSampleIndex(noise_crossline_range[1]))
            noise_s_min, noise_s_max = noise_sample_range

            # Validate noise sample range
            if noise_s_min >= num_samples_total or noise_s_max > num_samples_total:
                return {
                    "error": f"Noise sample range [{noise_s_min}, {noise_s_max}] exceeds actual data "
                             f"(0 to {num_samples_total} samples). Use sample indices 0-{num_samples_total - 1}.",
                    "actual_dimensions": {
                        "num_samples": num_samples_total,
                        "num_inlines": num_il_total,
                        "num_crosslines": num_xl_total,
                    },
                    "snr_db": None,
                }

            # Clamp noise indices (minor edge adjustments only)
            noise_il_min = max(0, min(noise_il_min, num_il_total - 1))
            noise_il_max = max(noise_il_min + 1, min(noise_il_max + 1, num_il_total))
            noise_xl_min = max(0, min(noise_xl_min, num_xl_total - 1))
            noise_xl_max = max(noise_xl_min + 1, min(noise_xl_max + 1, num_xl_total))
            noise_s_min = max(0, min(noise_s_min, num_samples_total - 1))
            noise_s_max = max(noise_s_min + 1, min(noise_s_max, num_samples_total))

        # Extract signal data
        signal_data = self._extract_subvolume(
            manager, sig_il_min, sig_il_max, sig_xl_min, sig_xl_max, sig_s_min, sig_s_max
        )

        # Extract noise data
        noise_data = self._extract_subvolume(
            manager, noise_il_min, noise_il_max, noise_xl_min, noise_xl_max, noise_s_min, noise_s_max
        )

        # Clean samples
        signal_flat = signal_data.flatten()
        noise_flat = noise_data.flatten()

        signal_clean, sig_quality = self.clean_samples(signal_flat, no_value=no_value, filter_extreme=True)
        noise_clean, noise_quality = self.clean_samples(noise_flat, no_value=no_value, filter_extreme=True)

        # Compute SNR
        result = self.compute_snr_from_data(signal_clean, noise_clean)

        # Add window definitions and data quality
        result["signal_window"] = {
            "inline_range": list(signal_inline_range),
            "crossline_range": list(signal_crossline_range),
            "sample_range": [int(sig_s_min), int(sig_s_max)],
        }
        result["noise_window"] = {
            "inline_range": [int(noise_il_min), int(noise_il_max)],
            "crossline_range": [int(noise_xl_min), int(noise_xl_max)],
            "sample_range": [int(noise_s_min), int(noise_s_max)],
            "auto_picked": noise_inline_range is None,
        }
        result["data_quality"] = {
            "signal_clean_ratio": sig_quality["clean_ratio"],
            "noise_clean_ratio": noise_quality["clean_ratio"],
        }
        result["actual_dimensions"] = {
            "num_samples": num_samples_total,
            "num_inlines": num_il_total,
            "num_crosslines": num_xl_total,
        }

        return result

    def _extract_subvolume(
        self,
        manager,
        il_min: int, il_max: int,
        xl_min: int, xl_max: int,
        s_min: int, s_max: int,
    ) -> np.ndarray:
        """Extract a sub-volume from VDS using the access manager."""
        num_il = il_max - il_min
        num_xl = xl_max - xl_min
        num_s = s_max - s_min

        volume = np.empty((num_il, num_xl, num_s), dtype=np.float32)

        for il_offset in range(num_il):
            il_idx = il_min + il_offset
            buffer = np.empty((num_xl, num_s), dtype=np.float32)

            voxel_min = (s_min, xl_min, il_idx)
            voxel_max = (s_max, xl_max, il_idx + 1)

            request = manager.requestVolumeSubset(
                data_out=buffer,
                dimensionsND=openvds.DimensionsND.Dimensions_012,
                min=voxel_min,
                max=voxel_max,
                lod=0,
                channel=0,
            )
            request.waitForCompletion()
            volume[il_offset, :, :] = buffer

        return volume
