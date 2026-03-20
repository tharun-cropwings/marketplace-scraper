"""Unit tests for training data models (rpto + backend_contract)."""

from __future__ import annotations

import json
from datetime import date, datetime, timezone

import pytest

from models.rpto import (
    ApprovalStatus,
    ContactInfo,
    CourseFee,
    CourseOffering,
    CourseType,
    DataSource,
    DgcaCategory,
    FleetInfo,
    LocationDetails,
    RptoRecord,
    SyncPayload,
)
from models.backend_contract import (
    AddressPayload,
    CoursePayload,
    CourseTypeBackend,
    DataSourceBackend,
    DgcaCategoryBackend,
    IngestBatchPayload,
    TrainingCenterPayload,
    TrainingCenterStatus,
)


# ---------------------------------------------------------------------------
# RptoRecord
# ---------------------------------------------------------------------------

class TestRptoRecord:
    def test_minimal_record(self):
        rec = RptoRecord(source="test", name="Test RPTO")
        assert rec.name == "Test RPTO"
        assert rec.data_source == DataSource.SCRAPER
        assert rec.approval_status == ApprovalStatus.APPROVED
        assert rec.country == "India"

    def test_to_record_stamps_time(self):
        rec = RptoRecord(source="test", name="Test RPTO")
        data = rec.to_record()
        assert "last_scraped_at" in data
        assert data["name"] == "Test RPTO"

    def test_canonical_key_prefers_approval_number(self):
        rec = RptoRecord(
            source="dgca",
            name="Some RPTO",
            dgca_approval_number="RPTO-001",
        )
        assert rec.canonical_key == "RPTO-001"

    def test_canonical_key_falls_back_to_name(self):
        rec = RptoRecord(source="dgca", name="Some RPTO")
        assert rec.canonical_key == "some rpto"

    def test_course_offering(self):
        course = CourseOffering(
            name="RPC Small Category",
            dgca_category=DgcaCategory.SMALL,
            course_type=CourseType.INITIAL_TRAINING,
            duration_days=5,
            fees=[CourseFee(label="Training Fee", amount_inr=25000)],
        )
        assert course.dgca_category == DgcaCategory.SMALL
        assert course.fees[0].amount_inr == 25000

    def test_full_record_serialization(self):
        rec = RptoRecord(
            source="test",
            name="Full RPTO",
            dgca_approval_number="RPTO-FULL-001",
            approval_status=ApprovalStatus.ACTIVE,
            city="Hyderabad",
            state="Telangana",
            location=LocationDetails(city="Hyderabad", state="Telangana"),
            contact=ContactInfo(phone="+91-1234567890", email="test@rpto.in"),
            courses=[
                CourseOffering(
                    name="RPC",
                    dgca_category=DgcaCategory.SMALL,
                    course_type=CourseType.INITIAL_TRAINING,
                )
            ],
            facilities=["Simulator", "Hostel"],
            fleet=FleetInfo(drone_models=["DJI Agras T30"], total_count=5),
        )
        data = rec.to_record()
        assert data["dgca_approval_number"] == "RPTO-FULL-001"
        assert len(data["courses"]) == 1
        assert len(data["facilities"]) == 2

    def test_sync_payload(self):
        payload = SyncPayload(
            project="training",
            source="test",
            total_records=1,
            canonical_records=[{"name": "Test"}],
        )
        assert payload.project == "training"
        assert payload.total_records == 1


# ---------------------------------------------------------------------------
# Backend contract models
# ---------------------------------------------------------------------------

class TestBackendContract:
    def test_training_center_payload_minimal(self):
        center = TrainingCenterPayload(official_name="Test Center")
        assert center.official_name == "Test Center"
        assert center.status == TrainingCenterStatus.ACTIVE
        assert center.data_source == DataSourceBackend.DGCA_REGISTRY

    def test_training_center_status_normalization(self):
        center = TrainingCenterPayload(official_name="X", status="approved")
        assert center.status == TrainingCenterStatus.ACTIVE

        center2 = TrainingCenterPayload(official_name="X", status="suspended")
        assert center2.status == TrainingCenterStatus.SUSPENDED

    def test_course_payload(self):
        course = CoursePayload(
            name="RPC Small",
            dgca_category=DgcaCategoryBackend.SMALL,
            course_type=CourseTypeBackend.INITIAL_TRAINING,
            duration_days=5,
            fee_amount=25000.0,
        )
        assert course.fee_currency == "INR"
        assert course.is_active is True

    def test_ingest_batch_payload(self):
        centers = [
            TrainingCenterPayload(
                official_name="Center A",
                dgca_approval_number="RPTO-A",
            ),
            TrainingCenterPayload(
                official_name="Center B",
                dgca_approval_number="RPTO-B",
            ),
        ]
        batch = IngestBatchPayload(training_centers=centers, total_records=2)
        assert batch.total_records == 2
        assert batch.project == "training"

    def test_ingest_batch_json_serializable(self):
        center = TrainingCenterPayload(
            official_name="Test",
            dgca_approval_number="RPTO-001",
            approval_date=date(2024, 1, 15),
            address=AddressPayload(city="Hyderabad", state="Telangana"),
            courses=[
                CoursePayload(
                    name="RPC",
                    dgca_category=DgcaCategoryBackend.SMALL,
                    fee_amount=25000.0,
                ),
            ],
        )
        batch = IngestBatchPayload(training_centers=[center])
        data = batch.model_dump(mode="json")
        # Should not raise
        json_str = json.dumps(data, default=str)
        assert '"RPTO-001"' in json_str
