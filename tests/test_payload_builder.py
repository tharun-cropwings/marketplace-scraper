"""Unit tests for pipeline.payload_builder — transforms merged records to backend payloads."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest

from pipeline.payload_builder import (
    build_ingest_payload,
    transform_course,
    transform_training_center,
)
from models.backend_contract import (
    CourseTypeBackend,
    DataSourceBackend,
    DgcaCategoryBackend,
    TrainingCenterStatus,
)


# ---------------------------------------------------------------------------
# Course transformation
# ---------------------------------------------------------------------------

class TestTransformCourse:
    def test_pydantic_serialized_shape(self):
        """CourseOffering-serialized dict (standard pipeline shape)."""
        raw = {
            "name": "Remote Pilot Certificate (RPC)",
            "dgca_category": "small",
            "course_type": "initial_training",
            "duration_days": 5,
            "fees": [{"label": "Training Fee", "amount_inr": 25000}],
        }
        payload = transform_course(raw)
        assert payload.name == "Remote Pilot Certificate (RPC)"
        assert payload.dgca_category == DgcaCategoryBackend.SMALL
        assert payload.course_type == CourseTypeBackend.INITIAL_TRAINING
        assert payload.duration_days == 5
        assert payload.fee_amount == 25000.0

    def test_raw_enrichment_shape(self):
        """Legacy raw dict with 'category' / 'duration' keys."""
        raw = {
            "name": "Agriculture Drone Training",
            "category": "small",
            "duration": "5 days",
        }
        payload = transform_course(raw)
        assert payload.name == "Agriculture Drone Training"
        assert payload.duration_days == 5

    def test_agriculture_maps_to_initial_training(self):
        raw = {"name": "Agri Drone", "course_type": "agriculture"}
        payload = transform_course(raw)
        assert payload.course_type == CourseTypeBackend.INITIAL_TRAINING

    def test_unknown_category_yields_none(self):
        raw = {"name": "Mystery Course", "dgca_category": "xlarge"}
        payload = transform_course(raw)
        assert payload.dgca_category is None

    def test_duration_weeks(self):
        raw = {"name": "Long Course", "duration_text": "2 weeks"}
        payload = transform_course(raw)
        assert payload.duration_days == 14

    def test_duration_months(self):
        raw = {"name": "Extended Course", "duration_text": "3 months"}
        payload = transform_course(raw)
        assert payload.duration_days == 90

    def test_no_fees(self):
        raw = {"name": "Free Course"}
        payload = transform_course(raw)
        assert payload.fee_amount is None


# ---------------------------------------------------------------------------
# Training center transformation
# ---------------------------------------------------------------------------

class TestTransformTrainingCenter:
    SAMPLE_RECORD = {
        "name": "Test RPTO",
        "dgca_approval_number": "RPTO-TEST-001",
        "approval_status": "active",
        "data_source": "dgca_registry",
        "city": "Hyderabad",
        "state": "Telangana",
        "address": "123 Test St, Hyderabad",
        "location": {
            "city": "Hyderabad",
            "state": "Telangana",
            "address": "123 Test St, Hyderabad",
            "latitude": 17.385,
            "longitude": 78.4867,
        },
        "contact": {"phone": "+91-9876543210", "email": "test@rpto.in"},
        "website": "https://test-rpto.in",
        "facilities": ["Simulator", "Hostel"],
        "fleet": {"drone_models": ["DJI Agras T30"], "total_count": 5},
        "courses": [
            {
                "name": "RPC Small",
                "dgca_category": "small",
                "course_type": "initial_training",
                "duration_days": 5,
                "fees": [{"label": "Fee", "amount_inr": 25000}],
            }
        ],
        "last_scraped_at": "2026-03-21T04:10:00+00:00",
    }

    def test_basic_transform(self):
        payload = transform_training_center(self.SAMPLE_RECORD)
        assert payload.official_name == "Test RPTO"
        assert payload.dgca_approval_number == "RPTO-TEST-001"
        assert payload.status == TrainingCenterStatus.ACTIVE
        assert payload.data_source == DataSourceBackend.DGCA_REGISTRY

    def test_address_mapping(self):
        payload = transform_training_center(self.SAMPLE_RECORD)
        assert payload.address.city == "Hyderabad"
        assert payload.address.state == "Telangana"

    def test_location_mapping(self):
        payload = transform_training_center(self.SAMPLE_RECORD)
        assert payload.location.latitude == 17.385
        assert payload.location.longitude == 78.4867

    def test_contact_mapping(self):
        payload = transform_training_center(self.SAMPLE_RECORD)
        assert payload.contact_phone == "+91-9876543210"
        assert payload.contact_email == "test@rpto.in"

    def test_courses_transformed(self):
        payload = transform_training_center(self.SAMPLE_RECORD)
        assert len(payload.courses) == 1
        assert payload.courses[0].name == "RPC Small"
        assert payload.courses[0].fee_amount == 25000.0

    def test_facilities(self):
        payload = transform_training_center(self.SAMPLE_RECORD)
        assert "Simulator" in payload.facilities
        assert "Hostel" in payload.facilities

    def test_fleet_info(self):
        payload = transform_training_center(self.SAMPLE_RECORD)
        assert "DJI Agras T30" in payload.fleet_info.drone_models
        assert payload.fleet_info.total_count == 5

    def test_status_approved_maps_to_active(self):
        record = {**self.SAMPLE_RECORD, "approval_status": "approved"}
        payload = transform_training_center(record)
        assert payload.status == TrainingCenterStatus.ACTIVE

    def test_status_suspended(self):
        record = {**self.SAMPLE_RECORD, "approval_status": "suspended"}
        payload = transform_training_center(record)
        assert payload.status == TrainingCenterStatus.SUSPENDED

    def test_minimal_record(self):
        record = {"name": "Bare Minimum RPTO"}
        payload = transform_training_center(record)
        assert payload.official_name == "Bare Minimum RPTO"
        assert payload.courses == []


# ---------------------------------------------------------------------------
# Batch builder
# ---------------------------------------------------------------------------

class TestBuildIngestPayload:
    def test_basic_batch(self):
        records = [
            {"name": "RPTO A", "dgca_approval_number": "A-001"},
            {"name": "RPTO B", "dgca_approval_number": "B-001"},
        ]
        payload, quarantined = build_ingest_payload(records)
        assert payload.total_records == 2
        assert len(quarantined) == 0
        assert payload.project == "training"
        assert payload.batch_id.startswith("scraper-")

    def test_quarantine_on_error(self):
        records = [
            {"name": "Good RPTO"},
            None,  # will cause a transform error
        ]
        payload, quarantined = build_ingest_payload(records)
        assert payload.total_records == 1
        assert len(quarantined) == 1

    def test_json_serializable(self):
        records = [
            {
                "name": "Serializable RPTO",
                "dgca_approval_number": "SER-001",
                "approval_date": "2024-01-15",
                "courses": [{"name": "RPC", "dgca_category": "small"}],
            }
        ]
        payload, _ = build_ingest_payload(records)
        data = payload.model_dump(mode="json")
        json_str = json.dumps(data, default=str)
        assert "SER-001" in json_str


# ---------------------------------------------------------------------------
# Fixture validation
# ---------------------------------------------------------------------------

class TestFixture:
    def test_sample_fixture_loads(self):
        fixture_path = Path(__file__).parent / "fixtures" / "sample_ingest_payload.json"
        if not fixture_path.exists():
            pytest.skip("Sample fixture not found")
        with open(fixture_path) as f:
            data = json.load(f)
        assert data["project"] == "training"
        assert len(data["training_centers"]) > 0
