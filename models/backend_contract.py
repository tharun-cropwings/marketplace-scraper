"""Backend ingest contract models — exact payload shapes expected by cw-app.

These Pydantic models mirror the .NET entity schemas defined in
``CropWings_Pilot_Training_Plan.md § 4`` and the backend checklist § 4.1.

The ``ScraperIngestService`` in cw-app expects payloads matching these shapes.
Scraper output is transformed into these via ``pipeline.payload_builder``.

Canonical fields come from the DGCA registry and are NEVER overwritten by
enrichment scrapers.  Enrichment fields (courses, facilities, fleet, etc.)
are additive.
"""

from __future__ import annotations

from datetime import date, datetime, timezone
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field, field_validator


# ---------------------------------------------------------------------------
# Enums — exact mirror of CropWings/Database/Entities/Enum/TrainingEnums.cs
# ---------------------------------------------------------------------------

class TrainingCenterStatus(str, Enum):
    ACTIVE = "Active"
    SUSPENDED = "Suspended"
    EXPIRED = "Expired"


class DgcaCategoryBackend(str, Enum):
    NANO = "Nano"
    MICRO = "Micro"
    SMALL = "Small"
    MEDIUM = "Medium"
    LARGE = "Large"


class CourseTypeBackend(str, Enum):
    INITIAL_TRAINING = "InitialTraining"
    TYPE_RATING = "TypeRating"
    INSTRUCTOR_RATING = "InstructorRating"
    REFRESHER = "Refresher"


class BatchStatusBackend(str, Enum):
    UPCOMING = "Upcoming"
    IN_PROGRESS = "InProgress"
    COMPLETED = "Completed"
    CANCELLED = "Cancelled"


class DataSourceBackend(str, Enum):
    DGCA_REGISTRY = "DgcaRegistry"
    SCRAPER = "Scraper"
    ADMIN = "Admin"


# ---------------------------------------------------------------------------
# Sub-models for structured JSON columns in the backend
# ---------------------------------------------------------------------------

class AddressPayload(BaseModel):
    """Structured address matching the backend ``Address`` column."""
    full_address: str = ""
    city: str = ""
    state: str = ""
    pin: str = ""
    country: str = "India"


class LocationPayload(BaseModel):
    """Spatial point for the backend ``Location`` column (NetTopologySuite)."""
    latitude: float | None = None
    longitude: float | None = None


class FleetInfoPayload(BaseModel):
    """Fleet info JSON column."""
    drone_models: list[str] = Field(default_factory=list)
    total_count: int | None = None
    notes: str = ""


class PlacementStatsPayload(BaseModel):
    """Placement stats JSON column."""
    placement_percentage: float | None = None
    top_employers: list[str] = Field(default_factory=list)
    notes: str = ""


# ---------------------------------------------------------------------------
# Course payload — maps to backend ``Course`` entity
# ---------------------------------------------------------------------------

class CoursePayload(BaseModel):
    """Payload for upserting a ``Course`` in the backend.

    Backend entity: ``CropWings/Database/Entities/Training/Course.cs``
    Mutation: ``upsertCourse(input: UpsertCourseInput!)``
    """
    name: str
    dgca_category: DgcaCategoryBackend | None = None
    course_type: CourseTypeBackend = CourseTypeBackend.INITIAL_TRAINING
    duration_days: int | None = None
    theory_hours: int | None = None
    practical_hours: int | None = None
    simulator_hours: int | None = None
    fee_amount: float | None = None
    fee_currency: str = "INR"
    prerequisites: list[str] = Field(default_factory=list)
    syllabus_outline: dict[str, Any] | None = None
    includes_exam_prep: bool = False
    is_active: bool = True
    data_source: DataSourceBackend = DataSourceBackend.SCRAPER
    last_scraped_at: datetime | None = None


class CourseBatchPayload(BaseModel):
    """Payload for upserting a ``CourseBatch`` in the backend.

    Backend entity: ``CropWings/Database/Entities/Training/CourseBatch.cs``
    """
    batch_code: str = ""
    start_date: date | None = None
    end_date: date | None = None
    max_seats: int | None = None
    available_seats: int | None = None
    registration_deadline: date | None = None
    status: BatchStatusBackend = BatchStatusBackend.UPCOMING
    enquiry_url: str | None = None


# ---------------------------------------------------------------------------
# TrainingCenter payload — maps to backend ``TrainingCenter`` entity
# ---------------------------------------------------------------------------

class TrainingCenterPayload(BaseModel):
    """Payload for upserting a ``TrainingCenter`` in the backend.

    Backend entity: ``CropWings/Database/Entities/Training/TrainingCenter.cs``
    Mutation: ``upsertTrainingCenter(input: UpsertTrainingCenterInput!)``

    The scraper pipeline emits one of these per RPTO record.  The backend
    ``ScraperIngestService`` matches by ``dgca_approval_number`` (or
    ``official_name`` as fallback) and applies upsert logic.
    """

    # ── Canonical (DGCA registry — never overwritten by enrichment) ──
    dgca_approval_number: str = ""
    official_name: str
    status: TrainingCenterStatus = TrainingCenterStatus.ACTIVE
    approval_date: date | None = None
    valid_until: date | None = None

    # ── Display / enrichment ──
    display_name: str | None = None
    description: str | None = None
    logo_url: str | None = None
    cover_image_url: str | None = None
    gallery_urls: list[str] = Field(default_factory=list)

    # ── Location ──
    address: AddressPayload = Field(default_factory=AddressPayload)
    location: LocationPayload = Field(default_factory=LocationPayload)

    # ── Contact ──
    contact_phone: str | None = None
    contact_email: str | None = None
    website_url: str | None = None

    # ── Enrichment: facilities, fleet, placement ──
    facilities: list[str] = Field(default_factory=list)
    fleet_info: FleetInfoPayload = Field(default_factory=FleetInfoPayload)
    placement_stats: PlacementStatsPayload | None = None

    # ── Courses (nested) ──
    courses: list[CoursePayload] = Field(default_factory=list)

    # ── Metadata ──
    data_source: DataSourceBackend = DataSourceBackend.DGCA_REGISTRY
    last_scraped_at: datetime | None = None
    is_verified_by_admin: bool = False

    @field_validator("status", mode="before")
    @classmethod
    def normalize_status(cls, v: Any) -> TrainingCenterStatus:
        if isinstance(v, TrainingCenterStatus):
            return v
        mapping = {
            "active": TrainingCenterStatus.ACTIVE,
            "approved": TrainingCenterStatus.ACTIVE,
            "suspended": TrainingCenterStatus.SUSPENDED,
            "expired": TrainingCenterStatus.EXPIRED,
        }
        return mapping.get(str(v).lower().strip(), TrainingCenterStatus.ACTIVE)


# ---------------------------------------------------------------------------
# Top-level ingest batch payload
# ---------------------------------------------------------------------------

class IngestBatchPayload(BaseModel):
    """Top-level payload POSTed to ``/api/training/ingest``.

    The backend ``ScraperIngestService`` expects this shape on bulk sync.
    """
    project: str = "training"
    source: str = "marketplace-scraper"
    batch_id: str = ""  # unique per pipeline run for idempotency
    sync_timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    total_records: int = 0
    training_centers: list[TrainingCenterPayload] = Field(default_factory=list)

    @field_validator("total_records", mode="before")
    @classmethod
    def compute_total(cls, v: Any, info: Any) -> int:
        # Allow explicit override, otherwise computed from training_centers
        if v and int(v) > 0:
            return int(v)
        centers = info.data.get("training_centers", [])
        return len(centers) if centers else 0
