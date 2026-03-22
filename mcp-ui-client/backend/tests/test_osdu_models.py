"""
Tests for OSDU Pydantic model contracts.

Verifies data shapes, serialization, validation rules, and helper methods.
"""

import pytest
from app.models.osdu import (
    OSDUSettings,
    OSDUTokenResponse,
    OSDUAuthConfig,
    OSDUAcl,
    OSDULegal,
    OSDUAncestry,
    OSDURecordBase,
    OSDUSearchRequest,
    OSDUSearchResponse,
    OSDUStorageResponse,
    SeismicSurvey,
    SeismicDataset,
    ActivityGranularity,
    ActivityParameter,
    ActivityRecord,
    LineageNode,
    LineageDAG,
    OSDUError,
)


# =============================================================================
# OSDUSettings
# =============================================================================

class TestOSDUSettings:
    def test_defaults(self):
        s = OSDUSettings()
        # With ADME profile as default, url resolves from profile
        assert s.url == "https://bluwareadme.energy.azure.com"
        assert s.data_partition_id == "opendes"
        assert s.sdms_base_path == "/seistore-svc/api/v3"

    def test_custom_values(self, osdu_config):
        s = OSDUSettings(
            url=osdu_config["base_url"],
            tenant_id=osdu_config["tenant_id"],
            client_id=osdu_config["client_id"],
            data_partition_id=osdu_config["data_partition_id"],
        )
        assert s.url == "https://bluwareadme.energy.azure.com"
        assert s.tenant_id == "242f3933-0d14-45d1-96f9-105765b32e6f"

    def test_serialization_roundtrip(self, osdu_config):
        s = OSDUSettings(url=osdu_config["base_url"], tenant_id=osdu_config["tenant_id"])
        data = s.model_dump()
        s2 = OSDUSettings(**data)
        assert s == s2


# =============================================================================
# OSDUAuthConfig
# =============================================================================

class TestOSDUAuthConfig:
    def test_effective_token_url_computed(self):
        cfg = OSDUAuthConfig(
            tenant_id="test-tenant",
            client_id="test-client",
            client_secret="test-secret",
        )
        assert cfg.effective_token_url == "https://login.microsoftonline.com/test-tenant/oauth2/token"

    def test_explicit_token_url_preferred(self):
        cfg = OSDUAuthConfig(
            tenant_id="test-tenant",
            client_id="test-client",
            client_secret="test-secret",
            token_url="https://custom-auth.example.com/token",
        )
        assert cfg.effective_token_url == "https://custom-auth.example.com/token"

    def test_effective_resource_defaults_to_client_id(self):
        cfg = OSDUAuthConfig(
            tenant_id="t", client_id="my-client", client_secret="s"
        )
        assert cfg.effective_resource == "my-client"

    def test_explicit_resource(self):
        cfg = OSDUAuthConfig(
            tenant_id="t", client_id="c", client_secret="s",
            resource="custom-resource",
        )
        assert cfg.effective_resource == "custom-resource"


# =============================================================================
# OSDUTokenResponse
# =============================================================================

class TestOSDUTokenResponse:
    def test_parse_azure_response(self, fake_token_response):
        token = OSDUTokenResponse(**fake_token_response)
        assert token.token_type == "Bearer"
        assert token.expires_in == 86399
        assert token.access_token.startswith("eyJ")

    def test_optional_refresh_token(self):
        token = OSDUTokenResponse(expires_in=3600, access_token="abc")
        assert token.refresh_token is None


# =============================================================================
# OSDU Record Base
# =============================================================================

class TestOSDURecordBase:
    def test_minimal_record(self):
        record = OSDURecordBase(
            kind="osdu:wks:master-data--Test:1.0.0",
            acl=OSDUAcl(
                viewers=["data.default.viewers@opendes.dataservices.energy"],
                owners=["data.default.owners@opendes.dataservices.energy"],
            ),
            legal=OSDULegal(
                legaltags=["opendes-public"],
                otherRelevantDataCountries=["US"],
            ),
        )
        assert record.id is None  # auto-generated on create
        assert record.ancestry.parents == []

    def test_record_with_ancestry(self):
        record = OSDURecordBase(
            kind="osdu:wks:work-product-component--Activity:1.2.0",
            acl=OSDUAcl(viewers=["v"], owners=["o"]),
            legal=OSDULegal(legaltags=["tag"], otherRelevantDataCountries=["US"]),
            ancestry=OSDUAncestry(parents=["opendes:record:parent-1:1"]),
        )
        assert len(record.ancestry.parents) == 1


# =============================================================================
# Search
# =============================================================================

class TestOSDUSearchRequest:
    def test_defaults(self):
        req = OSDUSearchRequest(kind="osdu:wks:master-data--SeismicAcquisitionSurvey:1.2.0")
        assert req.query == "*"
        assert req.offset == 0
        assert req.limit == 100
        assert req.trackTotalCount is True

    def test_with_spatial_filter(self):
        from app.models.osdu import OSDUSpatialFilter, OSDUSpatialBoundingBox
        req = OSDUSearchRequest(
            kind="osdu:wks:master-data--SeismicAcquisitionSurvey:1.2.0",
            query='data.Name: "Volve"',
            spatialFilter=OSDUSpatialFilter(
                byBoundingBox=OSDUSpatialBoundingBox(
                    topLeft={"latitude": 59.5, "longitude": 1.5},
                    bottomRight={"latitude": 58.5, "longitude": 2.5},
                )
            ),
        )
        assert req.spatialFilter is not None
        assert req.spatialFilter.byBoundingBox.topLeft["latitude"] == 59.5

    def test_serialization_excludes_none(self):
        req = OSDUSearchRequest(kind="osdu:wks:test:1.0.0")
        data = req.model_dump(exclude_none=True)
        assert "spatialFilter" not in data
        assert "sort" not in data


class TestOSDUSearchResponse:
    def test_parse_response(self, sample_search_response):
        resp = OSDUSearchResponse(**sample_search_response)
        assert resp.totalCount == 1
        assert len(resp.results) == 1
        assert resp.results[0]["data"]["Name"] == "Volve ST0202"

    def test_empty_response(self):
        resp = OSDUSearchResponse()
        assert resp.totalCount == 0
        assert resp.results == []


# =============================================================================
# Seismic Survey
# =============================================================================

class TestSeismicSurvey:
    def test_from_osdu_record(self, sample_seismic_survey):
        survey = SeismicSurvey.from_osdu_record(sample_seismic_survey)
        assert survey.id == "opendes:master-data--SeismicAcquisitionSurvey:volve-st0202"
        assert survey.name == "Volve ST0202"
        assert survey.source == "osdu"
        assert survey.latitude is not None
        assert survey.longitude is not None

    def test_centroid_computation(self, sample_seismic_survey):
        survey = SeismicSurvey.from_osdu_record(sample_seismic_survey)
        # Centroid of [[1.8,58.3],[2.1,58.3],[2.1,58.5],[1.8,58.5],[1.8,58.3]]
        assert abs(survey.longitude - 1.92) < 0.1  # avg of 1.8, 2.1, 2.1, 1.8, 1.8
        assert abs(survey.latitude - 58.38) < 0.1

    def test_missing_geo_data(self):
        record = {"id": "test:id", "data": {"Name": "NoGeo"}}
        survey = SeismicSurvey.from_osdu_record(record)
        assert survey.latitude is None
        assert survey.longitude is None
        assert survey.name == "NoGeo"


class TestSeismicDataset:
    def test_basic_creation(self):
        ds = SeismicDataset(
            name="parihaka3d.vds",
            subproject="seismic-surveys",
            path="surveys/parihaka3d.vds",
            sd_url="sd://opendes/seismic-surveys/surveys/parihaka3d.vds",
        )
        assert ds.sd_url.startswith("sd://")


# =============================================================================
# Activity Model
# =============================================================================

class TestActivityGranularity:
    def test_enum_values(self):
        assert ActivityGranularity.OFF == "off"
        assert ActivityGranularity.SUMMARY == "summary"
        assert ActivityGranularity.FULL == "full"


class TestActivityRecord:
    def test_to_osdu_data_minimal(self):
        activity = ActivityRecord(name="Test Operation")
        data = activity.to_osdu_data()
        assert data["Name"] == "Test Operation"
        assert data["Source"] == "GeoAgent"
        assert "Description" not in data  # None fields excluded

    def test_to_osdu_data_full(self):
        activity = ActivityRecord(
            name="Seismic QC",
            description="Metadata query for Volve",
            activity_template_id="opendes:master-data--ActivityTemplate:AIOperation:1.0.0",
            parent_activity_id="opendes:activity:root",
            prior_activity_ids=["opendes:activity:prev-step"],
            parameters=[
                ActivityParameter(
                    Title="User Query",
                    Index=0,
                    StringParameter="Show Volve metadata",
                    ParameterKindID="osdu:reference-data--ParameterKind:input",
                )
            ],
            software_specs=[{"Name": "GeoAgent", "Version": "1.0"}],
        )
        data = activity.to_osdu_data()
        assert data["ActivityTemplateID"] == "opendes:master-data--ActivityTemplate:AIOperation:1.0.0"
        assert data["ParentActivityID"] == "opendes:activity:root"
        assert len(data["PriorActivityIDs"]) == 1
        assert len(data["Parameters"]) == 1
        assert data["Parameters"][0]["Title"] == "User Query"
        assert data["SoftwareSpecifications"][0]["Name"] == "GeoAgent"


# =============================================================================
# Lineage
# =============================================================================

class TestLineageDAG:
    def test_empty_dag(self):
        dag = LineageDAG(root_id="root")
        assert dag.depth == 0

    def test_linear_chain_depth(self):
        dag = LineageDAG(
            root_id="a1",
            nodes=[
                LineageNode(activity_id="a1", name="Root", parent_ids=[], child_ids=["a2"]),
                LineageNode(activity_id="a2", name="Step 1", parent_ids=["a1"], child_ids=["a3"]),
                LineageNode(activity_id="a3", name="Step 2", parent_ids=["a2"], child_ids=[]),
            ],
        )
        assert dag.depth == 2  # a3 -> a2 -> a1 = depth 2

    def test_branching_dag_depth(self):
        dag = LineageDAG(
            root_id="root",
            nodes=[
                LineageNode(activity_id="root", name="Root", parent_ids=[]),
                LineageNode(activity_id="b1", name="Branch 1", parent_ids=["root"]),
                LineageNode(activity_id="b2", name="Branch 2", parent_ids=["root"]),
                LineageNode(activity_id="b1c", name="Branch 1 Child", parent_ids=["b1"]),
            ],
        )
        assert dag.depth == 2  # b1c -> b1 -> root


# =============================================================================
# Error
# =============================================================================

class TestOSDUError:
    def test_creation(self):
        err = OSDUError(code=403, reason="Forbidden", message="Access denied to partition")
        assert err.code == 403
