"""VERITY core data models.

All dataclasses for the VERITY validation engine. Pure Python, zero external deps.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, List, Literal, Optional


# ---------------------------------------------------------------------------
# Mass Function
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class MassFunction:
    """Dempster-Shafer mass function. Invariant: m_h + m_not_h + m_theta == 1.0."""

    m_h: float
    m_not_h: float
    m_theta: float

    def __post_init__(self):
        for name, val in [("m_h", self.m_h), ("m_not_h", self.m_not_h), ("m_theta", self.m_theta)]:
            if val < 0:
                raise ValueError(f"Mass values cannot be negative: {name}={val}")
            if val > 1.0:
                raise ValueError(f"Mass value exceeds 1.0: {name}={val}")
        total = self.m_h + self.m_not_h + self.m_theta
        if abs(total - 1.0) > 1e-9:
            raise ValueError(
                f"Mass values must sum to 1.0, got {total:.12f} "
                f"(m_h={self.m_h}, m_not_h={self.m_not_h}, m_theta={self.m_theta})"
            )

    def to_dict(self) -> Dict[str, float]:
        return {"m_h": self.m_h, "m_not_h": self.m_not_h, "m_theta": self.m_theta}

    @classmethod
    def from_dict(cls, d: Dict[str, float]) -> MassFunction:
        return cls(m_h=d["m_h"], m_not_h=d["m_not_h"], m_theta=d["m_theta"])


# ---------------------------------------------------------------------------
# Threshold Configs (DD-2: operator-configurable)
# ---------------------------------------------------------------------------

@dataclass
class SeismicExtractionThresholds:
    dynamic_range_excellent_db: float = 40
    dynamic_range_good_db: float = 25
    dynamic_range_fair_db: float = 15
    belief_cap: float = 0.7

    def to_dict(self) -> dict:
        return self.__dict__.copy()

    @classmethod
    def from_dict(cls, d: dict) -> SeismicExtractionThresholds:
        defaults = cls()
        return cls(**{k: d.get(k, getattr(defaults, k)) for k in defaults.__dict__})


@dataclass
class AmplitudeAnalysisThresholds:
    sigma_strong: float = 3.0
    sigma_notable: float = 2.0
    sigma_marginal: float = 1.0

    def to_dict(self) -> dict:
        return self.__dict__.copy()

    @classmethod
    def from_dict(cls, d: dict) -> AmplitudeAnalysisThresholds:
        defaults = cls()
        return cls(**{k: d.get(k, getattr(defaults, k)) for k in defaults.__dict__})


@dataclass
class SNRThresholds:
    excellent_db: float = 20
    good_db: float = 10
    marginal_db: float = 5

    def to_dict(self) -> dict:
        return self.__dict__.copy()

    @classmethod
    def from_dict(cls, d: dict) -> SNRThresholds:
        defaults = cls()
        return cls(**{k: d.get(k, getattr(defaults, k)) for k in defaults.__dict__})


@dataclass
class LateralContinuityThresholds:
    ratio_strong: float = 0.8
    correlation_strong: float = 0.7

    def to_dict(self) -> dict:
        return self.__dict__.copy()

    @classmethod
    def from_dict(cls, d: dict) -> LateralContinuityThresholds:
        defaults = cls()
        return cls(**{k: d.get(k, getattr(defaults, k)) for k in defaults.__dict__})


@dataclass
class CoherenceThresholds:
    drop_strong: float = 0.4
    trace_count_min: int = 5
    drop_moderate: float = 0.2

    def to_dict(self) -> dict:
        return self.__dict__.copy()

    @classmethod
    def from_dict(cls, d: dict) -> CoherenceThresholds:
        defaults = cls()
        return cls(**{k: d.get(k, getattr(defaults, k)) for k in defaults.__dict__})


@dataclass
class WellLogThresholds:
    null_ratio_acceptable: float = 0.05
    correlation_strong: float = 0.85
    correlation_moderate: float = 0.6
    confirming_curves_strong: int = 3
    confirming_curves_moderate: int = 2

    def to_dict(self) -> dict:
        return self.__dict__.copy()

    @classmethod
    def from_dict(cls, d: dict) -> WellLogThresholds:
        defaults = cls()
        return cls(**{k: d.get(k, getattr(defaults, k)) for k in defaults.__dict__})


@dataclass
class SpectralDecompThresholds:
    bandwidth_excellent_hz: float = 30
    bandwidth_good_hz: float = 15
    bandwidth_fair_hz: float = 8
    belief_cap: float = 0.65

    def to_dict(self) -> dict:
        return self.__dict__.copy()

    @classmethod
    def from_dict(cls, d: dict) -> SpectralDecompThresholds:
        defaults = cls()
        return cls(**{k: d.get(k, getattr(defaults, k)) for k in defaults.__dict__})


@dataclass
class RMSAmplitudeThresholds:
    dynamic_range_strong_db: float = 25
    dynamic_range_moderate_db: float = 15
    anomaly_ratio_significant: float = 0.1
    belief_cap: float = 0.65

    def to_dict(self) -> dict:
        return self.__dict__.copy()

    @classmethod
    def from_dict(cls, d: dict) -> RMSAmplitudeThresholds:
        defaults = cls()
        return cls(**{k: d.get(k, getattr(defaults, k)) for k in defaults.__dict__})


@dataclass
class InstantaneousThresholds:
    phase_stability_strong: float = 0.8
    phase_stability_moderate: float = 0.5
    frequency_bandwidth_good_hz: float = 20
    belief_cap: float = 0.60

    def to_dict(self) -> dict:
        return self.__dict__.copy()

    @classmethod
    def from_dict(cls, d: dict) -> InstantaneousThresholds:
        defaults = cls()
        return cls(**{k: d.get(k, getattr(defaults, k)) for k in defaults.__dict__})


@dataclass
class HorizonThresholds:
    # Residual = |tracked horizon TWT at well − seed/tie TWT|, in ms.
    residual_tight_ms: float = 4.0     # within ~one seismic sample → strong consistency
    residual_loose_ms: float = 12.0    # tolerable misalignment
    coverage_good: float = 0.8         # fraction of section successfully tracked
    coverage_fair: float = 0.5
    belief_cap: float = 0.70

    def to_dict(self) -> dict:
        return self.__dict__.copy()

    @classmethod
    def from_dict(cls, d: dict) -> HorizonThresholds:
        defaults = cls()
        return cls(**{k: d.get(k, getattr(defaults, k)) for k in defaults.__dict__})


@dataclass
class InterpretationThresholds:
    # Interpretation is a validation gate, not an evidence source.
    # It produces disbelief (m_not_h) when validation fails,
    # and is transparent (passthrough) when validation passes.
    max_disbelief: float = 0.50              # m(¬H) when all rules fail
    remediation_disbelief_boost: float = 0.10  # additional m(¬H) for remediated responses
    # Legacy fields for backward compatibility with serialized configs
    base_cap: float = 0.5
    remediation_penalty: float = 0.85

    def to_dict(self) -> dict:
        return self.__dict__.copy()

    @classmethod
    def from_dict(cls, d: dict) -> InterpretationThresholds:
        defaults = cls()
        return cls(**{k: d.get(k, getattr(defaults, k)) for k in defaults.__dict__})


@dataclass
class ChainDecayConfig:
    alpha: float = 0.99

    def to_dict(self) -> dict:
        return self.__dict__.copy()

    @classmethod
    def from_dict(cls, d: dict) -> ChainDecayConfig:
        defaults = cls()
        return cls(**{k: d.get(k, getattr(defaults, k)) for k in defaults.__dict__})


# ---------------------------------------------------------------------------
# Source Independence (SDD Section 5.8)
# ---------------------------------------------------------------------------

VALID_EVIDENCE_GROUPS = frozenset({
    "seismic_view", "seismic_attribute", "well_data",
    "well_tie", "interpretation", "external",
})

# Default within-group discount factors
_DEFAULT_WITHIN_GROUP_DISCOUNTS: Dict[str, float] = {
    "seismic_view": 0.5,
    "seismic_attribute": 0.3,
    "well_data": 0.6,
    "well_tie": 0.4,
    "interpretation": 0.2,
    "external": 0.9,
}

# Default cross-group discount factors (unordered pair → discount)
_DEFAULT_CROSS_GROUP_DISCOUNTS: Dict[str, float] = {
    "seismic_attribute|seismic_view": 0.4,
    "seismic_view|well_data": 0.9,
    "seismic_view|well_tie": 0.7,
    "well_data|well_tie": 0.5,
    "external|interpretation": 0.95,
    "external|seismic_attribute": 0.95,
    "external|seismic_view": 0.95,
    "external|well_data": 0.95,
    "external|well_tie": 0.95,
}


def _make_cross_key(group_a: str, group_b: str) -> str:
    """Canonical key for an unordered pair of evidence groups."""
    return "|".join(sorted([group_a, group_b]))


@dataclass
class IndependenceConfig:
    """Discount factors for source independence (SDD Section 5.8.3).

    within_group: discount when combining sources from the SAME evidence group.
    cross_group: discount when combining sources from DIFFERENT evidence groups.
    default_cross_discount: fallback for group pairs not explicitly listed.
    """

    within_group: Dict[str, float] = field(default_factory=lambda: dict(_DEFAULT_WITHIN_GROUP_DISCOUNTS))
    cross_group: Dict[str, float] = field(default_factory=lambda: dict(_DEFAULT_CROSS_GROUP_DISCOUNTS))
    default_cross_discount: float = 0.85

    def get_discount(self, group_a: str, group_b: str) -> float:
        """Get the discount factor for combining two sources."""
        if group_a == group_b:
            return self.within_group.get(group_a, 0.5)
        key = _make_cross_key(group_a, group_b)
        return self.cross_group.get(key, self.default_cross_discount)

    def to_dict(self) -> dict:
        return {
            "within_group": dict(self.within_group),
            "cross_group": dict(self.cross_group),
            "default_cross_discount": self.default_cross_discount,
        }

    @classmethod
    def from_dict(cls, d: dict) -> IndependenceConfig:
        defaults = cls()
        return cls(
            within_group={**defaults.within_group, **d.get("within_group", {})},
            cross_group={**defaults.cross_group, **d.get("cross_group", {})},
            default_cross_discount=d.get("default_cross_discount", defaults.default_cross_discount),
        )


@dataclass
class ThresholdConfig:
    """All VERITY thresholds. SDD values are defaults; operators override via Settings UI."""

    seismic_extraction: SeismicExtractionThresholds = field(default_factory=SeismicExtractionThresholds)
    amplitude_analysis: AmplitudeAnalysisThresholds = field(default_factory=AmplitudeAnalysisThresholds)
    snr: SNRThresholds = field(default_factory=SNRThresholds)
    lateral_continuity: LateralContinuityThresholds = field(default_factory=LateralContinuityThresholds)
    coherence: CoherenceThresholds = field(default_factory=CoherenceThresholds)
    spectral_decomp: SpectralDecompThresholds = field(default_factory=SpectralDecompThresholds)
    rms_amplitude: RMSAmplitudeThresholds = field(default_factory=RMSAmplitudeThresholds)
    instantaneous: InstantaneousThresholds = field(default_factory=InstantaneousThresholds)
    well_log: WellLogThresholds = field(default_factory=WellLogThresholds)
    horizon: HorizonThresholds = field(default_factory=HorizonThresholds)
    interpretation: InterpretationThresholds = field(default_factory=InterpretationThresholds)
    chain_decay: ChainDecayConfig = field(default_factory=ChainDecayConfig)
    independence: IndependenceConfig = field(default_factory=IndependenceConfig)

    def to_dict(self) -> dict:
        return {
            "seismic_extraction": self.seismic_extraction.to_dict(),
            "amplitude_analysis": self.amplitude_analysis.to_dict(),
            "snr": self.snr.to_dict(),
            "lateral_continuity": self.lateral_continuity.to_dict(),
            "coherence": self.coherence.to_dict(),
            "spectral_decomp": self.spectral_decomp.to_dict(),
            "rms_amplitude": self.rms_amplitude.to_dict(),
            "instantaneous": self.instantaneous.to_dict(),
            "well_log": self.well_log.to_dict(),
            "horizon": self.horizon.to_dict(),
            "interpretation": self.interpretation.to_dict(),
            "chain_decay": self.chain_decay.to_dict(),
            "independence": self.independence.to_dict(),
        }

    _CATEGORY_CLASSES = {
        "seismic_extraction": SeismicExtractionThresholds,
        "amplitude_analysis": AmplitudeAnalysisThresholds,
        "snr": SNRThresholds,
        "lateral_continuity": LateralContinuityThresholds,
        "coherence": CoherenceThresholds,
        "spectral_decomp": SpectralDecompThresholds,
        "rms_amplitude": RMSAmplitudeThresholds,
        "instantaneous": InstantaneousThresholds,
        "well_log": WellLogThresholds,
        "horizon": HorizonThresholds,
        "interpretation": InterpretationThresholds,
        "chain_decay": ChainDecayConfig,
        "independence": IndependenceConfig,
    }

    @classmethod
    def from_dict(cls, d: dict) -> ThresholdConfig:
        kwargs = {}
        for key, klass in cls._CATEGORY_CLASSES.items():
            if key in d:
                kwargs[key] = klass.from_dict(d[key])
        return cls(**kwargs)


# ---------------------------------------------------------------------------
# Data References
# ---------------------------------------------------------------------------

_VALID_REF_TYPES = frozenset({
    "survey", "inline", "crossline", "timeslice",
    "statistics", "interpretation", "well_log", "formation_top",
})


@dataclass
class DataRef:
    ref_type: str
    uri: str
    parameters: Dict[str, Any]

    def __post_init__(self):
        if self.ref_type not in _VALID_REF_TYPES:
            raise ValueError(
                f"Invalid ref_type '{self.ref_type}'. Must be one of: {sorted(_VALID_REF_TYPES)}"
            )

    def to_dict(self) -> dict:
        return {"ref_type": self.ref_type, "uri": self.uri, "parameters": self.parameters}

    @classmethod
    def from_dict(cls, d: dict) -> DataRef:
        return cls(ref_type=d["ref_type"], uri=d["uri"], parameters=d.get("parameters", {}))


# ---------------------------------------------------------------------------
# Validation Models
# ---------------------------------------------------------------------------

_VALID_ENFORCEMENT_TIERS = frozenset({"CRITICAL", "WARNING", "PASS"})


@dataclass
class ValidationRule:
    rule_id: str
    category: str
    trigger_condition: str
    enforcement_tier: str
    remediation_action: str
    ds_mass_impact: str
    # Authoritative source for this rule — turns the rule from a GeoAgent
    # invention into a compliance-grounded check. Format: "<Body> <Doc> §<Ref>"
    # e.g. "IOGP Report 373-07 §8.2" or "SEG Polarity Convention".
    source: str = ""
    source_url: Optional[str] = None
    # Human-readable name for UI display (falls back to rule_id if empty).
    name: str = ""
    # Default enabled state — whether this rule runs in a fresh installation.
    # User can override via settings. MVP rules are True; expanded-library
    # rules default to False so the operator opts in consciously.
    default_enabled: bool = True

    def __post_init__(self):
        if self.enforcement_tier not in _VALID_ENFORCEMENT_TIERS:
            raise ValueError(
                f"Invalid enforcement_tier '{self.enforcement_tier}'. "
                f"Must be one of: {sorted(_VALID_ENFORCEMENT_TIERS)}"
            )


@dataclass
class RuleOutcome:
    rule_id: str
    passed: bool
    message: str
    enforcement_tier: str
    source: str = ""
    source_url: Optional[str] = None

    def to_dict(self) -> dict:
        return {
            "rule_id": self.rule_id,
            "passed": self.passed,
            "message": self.message,
            "enforcement_tier": self.enforcement_tier,
            "source": self.source,
            "source_url": self.source_url,
        }

    @classmethod
    def from_dict(cls, d: dict) -> RuleOutcome:
        return cls(
            rule_id=d["rule_id"],
            passed=d["passed"],
            message=d["message"],
            enforcement_tier=d["enforcement_tier"],
            source=d.get("source", ""),
            source_url=d.get("source_url"),
        )


@dataclass
class ValidationResult:
    rules_evaluated: List[RuleOutcome]
    remediation_attempted: bool
    remediation_succeeded: bool

    @property
    def overall_tier(self) -> str:
        """Worst tier among failed rules. All pass → "PASS"."""
        has_critical = any(
            not r.passed and r.enforcement_tier == "CRITICAL"
            for r in self.rules_evaluated
        )
        if has_critical:
            return "CRITICAL"
        has_warning = any(
            not r.passed and r.enforcement_tier == "WARNING"
            for r in self.rules_evaluated
        )
        if has_warning:
            return "WARNING"
        return "PASS"

    def to_dict(self) -> dict:
        return {
            "rules_evaluated": [r.to_dict() for r in self.rules_evaluated],
            "remediation_attempted": self.remediation_attempted,
            "remediation_succeeded": self.remediation_succeeded,
            "overall_tier": self.overall_tier,
        }

    @classmethod
    def from_dict(cls, d: dict) -> ValidationResult:
        return cls(
            rules_evaluated=[RuleOutcome.from_dict(r) for r in d.get("rules_evaluated", [])],
            remediation_attempted=d["remediation_attempted"],
            remediation_succeeded=d["remediation_succeeded"],
        )


# ---------------------------------------------------------------------------
# Activity Instance (DAG Node)
# ---------------------------------------------------------------------------

_VALID_COMPUTE_TIERS = frozenset({"local", "cloud", "hpc"})
_VALID_STATUSES = frozenset({"completed", "remediated", "superseded"})


@dataclass
class ActivityInstance:
    id: str
    template_id: str
    name: str
    compute_tier: str
    parent_ids: List[str]
    input_refs: List[DataRef]
    output_refs: List[DataRef]
    parameters: Dict[str, Any]
    validation: ValidationResult
    mass: MassFunction
    timestamp_start: datetime
    session_id: str
    evidence_group: str = "seismic_view"
    timestamp_end: Optional[datetime] = None
    status: str = "completed"
    conflict_k: float = 0.0

    def __post_init__(self):
        if self.compute_tier not in _VALID_COMPUTE_TIERS:
            raise ValueError(
                f"Invalid compute_tier '{self.compute_tier}'. "
                f"Must be one of: {sorted(_VALID_COMPUTE_TIERS)}"
            )
        if self.status not in _VALID_STATUSES:
            raise ValueError(
                f"Invalid status '{self.status}'. "
                f"Must be one of: {sorted(_VALID_STATUSES)}"
            )
        if self.evidence_group not in VALID_EVIDENCE_GROUPS:
            raise ValueError(
                f"Invalid evidence_group '{self.evidence_group}'. "
                f"Must be one of: {sorted(VALID_EVIDENCE_GROUPS)}"
            )

    @property
    def belief(self) -> float:
        return self.mass.m_h

    @property
    def plausibility(self) -> float:
        return 1.0 - self.mass.m_not_h

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "template_id": self.template_id,
            "name": self.name,
            "compute_tier": self.compute_tier,
            "parent_ids": self.parent_ids,
            "input_refs": [r.to_dict() for r in self.input_refs],
            "output_refs": [r.to_dict() for r in self.output_refs],
            "parameters": self.parameters,
            "validation": self.validation.to_dict(),
            "mass": self.mass.to_dict(),
            "belief": self.belief,
            "plausibility": self.plausibility,
            "conflict_k": self.conflict_k,
            "evidence_group": self.evidence_group,
            "status": self.status,
            "timestamp_start": self.timestamp_start.isoformat(),
            "timestamp_end": self.timestamp_end.isoformat() if self.timestamp_end else None,
            "session_id": self.session_id,
        }

    @classmethod
    def from_dict(cls, d: dict) -> ActivityInstance:
        ts_end = d.get("timestamp_end")
        return cls(
            id=d["id"],
            template_id=d["template_id"],
            name=d["name"],
            compute_tier=d["compute_tier"],
            parent_ids=d.get("parent_ids", []),
            input_refs=[DataRef.from_dict(r) for r in d.get("input_refs", [])],
            output_refs=[DataRef.from_dict(r) for r in d.get("output_refs", [])],
            parameters=d.get("parameters", {}),
            validation=ValidationResult.from_dict(d["validation"]),
            mass=MassFunction.from_dict(d["mass"]),
            timestamp_start=datetime.fromisoformat(d["timestamp_start"]),
            session_id=d["session_id"],
            evidence_group=d.get("evidence_group", "seismic_view"),
            timestamp_end=datetime.fromisoformat(ts_end) if ts_end else None,
            status=d.get("status", "completed"),
            conflict_k=d.get("conflict_k", 0.0),
        )

    def to_summary_dict(self) -> dict:
        """Lightweight representation for graph traversal and lineage panel rendering."""
        return {
            "id": self.id,
            "template_id": self.template_id,
            "name": self.name,
            "parent_ids": self.parent_ids,
            "belief": self.belief,
            "plausibility": self.plausibility,
            "conflict_k": self.conflict_k,
            "evidence_group": self.evidence_group,
            "status": self.status,
            "session_id": self.session_id,
        }
