"""
Survey Resolver — Single source of truth for survey identifier resolution.

Cleanly classifies any survey identifier into one of three types:
- cloud: sd://, s3://, azure:// URLs → open via VDSConnectionResolver
- local_path: absolute file paths → open via openvds.open(path)
- catalog: survey names/IDs → look up in Elasticsearch, then open

Replaces the overlapping fuzzy-match strategies previously scattered
across _get_vds_handle (7 strategies) and get_survey_metadata (5 strategies).

Rules:
- Cloud URLs NEVER touch Elasticsearch
- Handle cache checked FIRST for all types
- Classification is deterministic — same input always returns same type
"""

import logging
from typing import Optional

logger = logging.getLogger("survey-resolver")

# URL schemes that indicate cloud sources
_CLOUD_SCHEMES = ("sd://", "s3://", "azure://", "azureSAS://")


class SurveyResolver:
    """Classifies and resolves survey identifiers."""

    def __init__(self, es_client=None):
        self.es_client = es_client

    def classify(self, survey_id: str) -> str:
        """Classify a survey identifier.

        Args:
            survey_id: Any survey identifier — URL, path, or name.

        Returns:
            "cloud" | "local_path" | "catalog"
        """
        survey_id = survey_id.strip()

        # Cloud URLs — always cloud, never ES
        if any(survey_id.startswith(scheme) for scheme in _CLOUD_SCHEMES):
            return "cloud"

        # Absolute paths — local file
        if survey_id.startswith("/") or survey_id.startswith("\\"):
            return "local_path"

        # Everything else is a catalog name/ID
        return "catalog"

    def is_cloud(self, survey_id: str) -> bool:
        """Convenience check for cloud URLs."""
        return self.classify(survey_id) == "cloud"
