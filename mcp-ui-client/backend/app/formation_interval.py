"""
Source-grounded formation interval resolution — Phase 10.

Resolves formation-interval terms (e.g. "Hugin interval") into concrete, provenance-tagged
per-wellbore bounds from raw Volve well files (`*_Marker.txt` / `Well_Checkshots/*`). These
files are the source of truth; OSDU is a lossy derivative and is never consulted here
(see project CLAUDE.md, RULE #1, and docs/PHASE10_FORMATION_INTERVAL_SDD.md).

Step 2 (this module, so far): the checkshot MD->TWT bridge. TWT is derived from checkshots,
never from the unverified marker 4th column, and is never extrapolated beyond the checkshot's
own MD range.
"""

import logging
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional

import numpy as np

from .well_data_parser import (
    CheckshotEntry,
    FormationMarker,
    parse_checkshots,
    parse_formation_markers,
)

logger = logging.getLogger("formation-interval")

# Trailing boundary token that distinguishes a Top pick from a Base pick.
_BOUNDARY_RE = re.compile(r"\s+(Top|Base)$", re.IGNORECASE)


def canonical_formation_name(marker_name: str) -> str:
    """Strip a trailing whole-word 'Top'/'Base' boundary token from a marker name.

    Qualifiers stay: "Hugin Fm. VOLVE Top" -> "Hugin Fm. VOLVE";
    "NORDLAND GP. Top" -> "NORDLAND GP."; a bare horizon ("Seabed") is unchanged.
    """
    return _BOUNDARY_RE.sub("", marker_name).strip()


def _is_base_pick(marker_name: str) -> bool:
    """True if the marker name is a '... Base' boundary pick."""
    return marker_name.strip().lower().endswith(" base")


# =============================================================================
# Contracts (see docs/PHASE10_FORMATION_INTERVAL_SDD.md)
# =============================================================================

@dataclass
class FormationPick:
    """One marker pick (a Top or a Base) for a formation in one wellbore."""
    md: float                              # measured depth (m)
    tvdss: float                           # TVD sub-sea (m, negative below sea level)
    tvd: Optional[float] = None
    twt: Optional[float] = None            # from checkshot bridge; None if unavailable
    flags: List[str] = field(default_factory=list)  # raw tokens, verbatim (NR/FP/NL/FO)
    easting: Optional[float] = None
    northing: Optional[float] = None
    source_line: Optional[int] = None      # 1-based line number in the marker file

    @property
    def is_fault_pick(self) -> bool:
        return any(f.upper() == "FP" for f in self.flags)

    @property
    def not_reached(self) -> bool:
        return any(f.upper() == "NR" for f in self.flags)

    def to_dict(self) -> Dict:
        return {
            "md": self.md,
            "tvdss": self.tvdss,
            "tvd": self.tvd,
            "twt": self.twt,
            "flags": list(self.flags),
            "easting": self.easting,
            "northing": self.northing,
            "source_line": self.source_line,
            "is_fault_pick": self.is_fault_pick,
            "not_reached": self.not_reached,
        }


@dataclass
class FormationInterval:
    """One Top->Base pairing for a formation in one wellbore at one occurrence."""
    formation_canonical: str
    wellbore: str
    occurrence: int
    top: FormationPick
    base: Optional[FormationPick]
    thickness_md: Optional[float]
    thickness_tvdss: Optional[float]
    is_inverted: bool
    base_is_null: bool
    source_file: str
    source_type: str = "marker_file"

    def to_dict(self) -> Dict:
        return {
            "formation_canonical": self.formation_canonical,
            "wellbore": self.wellbore,
            "occurrence": self.occurrence,
            "top": self.top.to_dict(),
            "base": self.base.to_dict() if self.base is not None else None,
            "thickness_md": self.thickness_md,
            "thickness_tvdss": self.thickness_tvdss,
            "is_inverted": self.is_inverted,
            "base_is_null": self.base_is_null,
            "source_file": self.source_file,
            "source_type": self.source_type,
        }


class CheckshotTWT:
    """Monotonic MD -> TWT mapping built from a wellbore's checkshot knots.

    Linear interpolation within the checkshot's MD range; returns None outside that range
    (no extrapolation) and None when there are fewer than two distinct MD knots.
    """

    def __init__(self, md: np.ndarray, twt: np.ndarray):
        self._md = md
        self._twt = twt

    @classmethod
    def from_entries(cls, entries: List[CheckshotEntry]) -> "CheckshotTWT":
        """Build from parsed checkshot entries.

        Uses only entries with a non-null TWT. Sorts by MD and collapses duplicate-MD
        knots (e.g. two formations picked at the same depth) by averaging their TWT, so
        the MD axis is strictly increasing for interpolation.
        """
        pairs = [
            (float(e.md), float(e.twt))
            for e in entries
            if e.twt is not None and e.md is not None
        ]
        if len(pairs) < 2:
            return cls(np.array([]), np.array([]))

        md_arr = np.array([p[0] for p in pairs], dtype=np.float64)
        twt_arr = np.array([p[1] for p in pairs], dtype=np.float64)

        order = np.argsort(md_arr)
        md_arr = md_arr[order]
        twt_arr = twt_arr[order]

        # Collapse duplicate MD knots by averaging TWT (np.interp needs increasing xp).
        unique_md, inverse = np.unique(md_arr, return_inverse=True)
        if len(unique_md) != len(md_arr):
            summed = np.zeros(len(unique_md))
            counts = np.zeros(len(unique_md))
            np.add.at(summed, inverse, twt_arr)
            np.add.at(counts, inverse, 1.0)
            twt_arr = summed / counts
            md_arr = unique_md

        if len(md_arr) < 2:
            return cls(np.array([]), np.array([]))

        return cls(md_arr, twt_arr)

    def twt_at(self, md: float) -> Optional[float]:
        """Interpolated two-way time (ms) at the given measured depth, or None.

        Returns None if there are <2 knots or md is outside the checkshot MD range.
        """
        if self._md.size < 2:
            return None
        if md < self._md[0] or md > self._md[-1]:
            return None
        return float(np.interp(md, self._md, self._twt))


def build_md_to_twt(checkshot_path: Path) -> CheckshotTWT:
    """Parse a checkshot file and build its MD->TWT mapping."""
    entries = parse_checkshots(checkshot_path)
    return CheckshotTWT.from_entries(entries)


# =============================================================================
# Tool A — Name resolution
# =============================================================================

def _load_all_markers(repo_root: Path) -> List[FormationMarker]:
    """Parse every *_Marker.txt under repo_root (raw source of truth, not OSDU)."""
    markers: List[FormationMarker] = []
    for f in sorted(Path(repo_root).glob("*_Marker.txt")):
        markers.extend(parse_formation_markers(f))
    return markers


def _match_type(term: str, canonical: str) -> Optional[str]:
    """Classify how `term` matches `canonical`, or None if it doesn't.

    "exact" (identical), "case_insensitive" (equal ignoring case), or "substring".
    """
    if term == canonical:
        return "exact"
    if term.lower() == canonical.lower():
        return "case_insensitive"
    if term.lower() in canonical.lower():
        return "substring"
    return None


def resolve_formation_name(term: str, repo_root: Path) -> List[Dict]:
    """Tool A: resolve a free-text formation term to canonical formation candidate(s).

    Evidence-based: scans the raw marker files and returns only canonical names actually
    present. Returns [] for a term with no source match (never a guess). Generic — works
    for any formation in the repo.

    Returns a list of dicts, sorted by descending pick_count then name:
        {canonical_name, wellbores (sorted), pick_count (Top picks, occurrences counted),
         match_type}
    """
    term = (term or "").strip()
    if not term:
        return []

    markers = _load_all_markers(repo_root)

    # Group Top picks (a Base row is not a separate formation occurrence) by canonical name.
    wellbores: Dict[str, set] = {}
    pick_count: Dict[str, int] = {}
    best_match: Dict[str, str] = {}

    for m in markers:
        if _is_base_pick(m.formation_name):
            continue
        canonical = canonical_formation_name(m.formation_name)
        mt = _match_type(term, canonical)
        if mt is None:
            continue
        wellbores.setdefault(canonical, set()).add(m.well_name)
        pick_count[canonical] = pick_count.get(canonical, 0) + 1
        # Keep the strongest match type seen for this canonical.
        rank = {"exact": 3, "case_insensitive": 2, "substring": 1}
        if canonical not in best_match or rank[mt] > rank[best_match[canonical]]:
            best_match[canonical] = mt

    results = [
        {
            "canonical_name": canonical,
            "wellbores": sorted(wellbores[canonical]),
            "pick_count": pick_count[canonical],
            "match_type": best_match[canonical],
        }
        for canonical in wellbores
    ]
    results.sort(key=lambda r: (-r["pick_count"], r["canonical_name"]))
    return results


# =============================================================================
# Tool B — Interval derivation
# =============================================================================

def _checkshot_for(marker_file: Path) -> Path:
    """Locate the sibling checkshot file for a marker file in the Volve repo layout
    (Well_Markers/<stem>_Marker.txt -> Well_Checkshots/<stem>_Checkshot.txt)."""
    name = marker_file.name.replace("_Marker.txt", "_Checkshot.txt")
    return marker_file.parent.parent / "Well_Checkshots" / name


def _pick_from_marker(m: FormationMarker, twt_fn: Optional[CheckshotTWT]) -> FormationPick:
    """Build a FormationPick from a parsed marker, deriving TWT from the checkshot bridge."""
    return FormationPick(
        md=m.md,
        tvdss=m.tvdss,
        tvd=m.tvd,
        twt=twt_fn.twt_at(m.md) if twt_fn is not None else None,
        flags=list(m.flags),
        easting=m.easting,
        northing=m.northing,
        source_line=m.source_line,
    )


def get_formation_interval(
    formation: str,
    wellbore: Optional[str],
    repo_root: Path,
) -> List[FormationInterval]:
    """Tool B: derive per-wellbore formation intervals from raw marker files.

    Pairs '<formation> Top' with '<formation> Base' by (canonical name, occurrence). MD and
    TVDSS come from the markers; TWT from the wellbore's checkshot (spec R2). Inverted pairs
    (base shallower than top) are kept and flagged (R4). Base is None when no explicit Base
    pick exists at that occurrence (R5). Returns [] for non-penetrating wells / absent
    formations — never a guess.

    Args:
        formation: free-text formation term (matched canonically, as in resolve_formation_name)
        wellbore: restrict to this wellbore name, or None for all penetrating wells
        repo_root: directory holding the raw *_Marker.txt files (source of truth)
    """
    formation = (formation or "").strip()
    if not formation:
        return []

    intervals: List[FormationInterval] = []

    for marker_file in sorted(Path(repo_root).glob("*_Marker.txt")):
        markers = parse_formation_markers(marker_file)
        if not markers:
            continue

        well = markers[0].well_name
        if wellbore and well.strip().lower() != wellbore.strip().lower():
            continue

        # Markers whose canonical name matches the requested formation.
        matched = [m for m in markers
                   if _match_type(formation, canonical_formation_name(m.formation_name))]
        if not matched:
            continue

        twt_fn: Optional[CheckshotTWT] = None
        cs = _checkshot_for(marker_file)
        if cs.exists():
            twt_fn = build_md_to_twt(cs)

        # Group Top / Base picks by (canonical, occurrence).
        tops: Dict[tuple, FormationMarker] = {}
        bases: Dict[tuple, FormationMarker] = {}
        for m in matched:
            canonical = canonical_formation_name(m.formation_name)
            key = (canonical, m.occurrence)
            (bases if _is_base_pick(m.formation_name) else tops)[key] = m

        for key in sorted(tops, key=lambda k: (k[0], k[1])):
            canonical, occ = key
            top_m = tops[key]
            base_m = bases.get(key)

            top_pick = _pick_from_marker(top_m, twt_fn)
            base_pick = _pick_from_marker(base_m, twt_fn) if base_m is not None else None

            thickness_md = (base_pick.md - top_pick.md) if base_pick else None
            thickness_tvdss = (base_pick.tvdss - top_pick.tvdss) if base_pick else None
            is_inverted = base_pick is not None and base_pick.md < top_pick.md

            intervals.append(FormationInterval(
                formation_canonical=canonical,
                wellbore=well,
                occurrence=occ,
                top=top_pick,
                base=base_pick,
                thickness_md=thickness_md,
                thickness_tvdss=thickness_tvdss,
                is_inverted=is_inverted,
                base_is_null=base_pick is None,
                source_file=str(marker_file),
            ))

    intervals.sort(key=lambda iv: (iv.wellbore, iv.occurrence))
    return intervals
