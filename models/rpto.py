"""Pydantic models for Remote Pilot Training Organisation (RPTO) data.

These models align with the CropWings Pilot Training Plan § 3-4:
  - DGCA registry is the CANONICAL source (approval number, official name, status).
  - Enrichment data (courses, fees, facilities) comes from RPTO websites.
  - Enrichment never overrides canonical fields.
"""

from __future__ import annotations

from datetime import date, datetime, timezone
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field, HttpUrl


# ---------------------------------------------------------------------------
# Enums matching the plan's domain language
# ---------------------------------------------------------------------------

class DgcaCategory(str, Enum):
    """DGCA drone weight categories."""
    NANO = "nano"
    MICRO = "micro"
    SMALL = "small"
    MEDIUM = "medium"
    LARGE = "large"


class CourseType(str, Enum):
    """Types of training courses an RPTO may offer."""
    INITIAL_TRAINING = "initial_training"
    TYPE_RATING = "type_rating"
    INSTRUCTOR_RATING = "instructor_rating"
    REFRESHER = "refresher"
    AGRICULTURE = "agriculture"
    CINEMATOGRAPHY = "cinematography"
    MAPPING = "mapping"
    MAINTENANCE = "maintenance"
    OTHER = "other"


class ApprovalStatus(str, Enum):
    """DGCA approval lifecycle."""
    ACTIVE = "active"
    APPROVED = "approved"
    SUSPENDED = "suspended"
    EXPIRED = "expired"
    UNKNOWN = "unknown"


class DataSource(str, Enum):
    """Origin of a data field or record."""
    DGCA_REGISTRY = "dgca_registry"
    SCRAPER = "scraper"
    ADMIN = "admin"


# ---------------------------------------------------------------------------
# Sub-models
# ---------------------------------------------------------------------------

class CourseFee(BaseModel):
    """Represents a fee item extracted from an RPTO website."""

    label: str
    amount_inr: int | None = None  # parsed rupee amount when possible
    amount_text: str = ""  # raw text fallback
    notes: str = ""


class CourseOffering(BaseModel):
    """Represents a training course offered by an RPTO."""

    name: str
    dgca_category: DgcaCategory | None = None
    course_type: CourseType = CourseType.OTHER
    duration_days: int | None = None
    duration_text: str = ""  # human-readable fallback
    theory_hours: int | None = None
    practical_hours: int | None = None
    simulator_hours: int | None = None
    description: str = ""
    fees: list[CourseFee] = Field(default_factory=list)
    prerequisites: list[str] = Field(default_factory=list)
    includes_exam_prep: bool = False
    is_active: bool = True


class LocationDetails(BaseModel):
    """Normalized address and location details for an RPTO."""

    address: str = ""
    city: str = ""
    state: str = ""
    pin: str = ""
    country: str = "India"
    latitude: float | None = None
    longitude: float | None = None


class ContactInfo(BaseModel):
    """Contact details for an RPTO."""

    phone: str = ""
    email: str = ""
    whatsapp: str = ""


class FleetInfo(BaseModel):
    """Drone fleet details for training."""

    drone_models: list[str] = Field(default_factory=list)
    total_count: int | None = None
    notes: str = ""


# ---------------------------------------------------------------------------
# Core RPTO record
# ---------------------------------------------------------------------------

class RptoRecord(BaseModel):
    """Canonical + enrichment RPTO record used by the training pipeline.

    Canonical fields (from DGCA registry — never overwritten by enrichment):
      - dgca_approval_number
      - name (official_name)
      - approval_status
      - approval_date
      - valid_until

    Enrichment fields (from RPTO websites or admin):
      - display_name, courses, facilities, fleet, placement, photos, etc.
    """

    # Source metadata
    source: str  # scraper name, e.g. "dgca_registry", "pavaman"
    source_url: str = ""
    data_source: DataSource = DataSource.SCRAPER

    # Canonical (DGCA registry)
    registry: str = "DGCA"
    dgca_approval_number: str = ""  # unique canonical identifier
    name: str  # official name from DGCA
    display_name: str = ""  # marketing / friendly name (enrichment)
    approval_status: ApprovalStatus = ApprovalStatus.APPROVED
    organization_type: str = "RPTO"
    approval_date: date | None = None
    valid_until: date | None = None

    # Location
    address: str = ""
    city: str = ""
    state: str = ""
    pin: str = ""
    country: str = "India"
    location: LocationDetails | None = None

    # Contact
    website: HttpUrl | str | None = None
    contact: ContactInfo = Field(default_factory=ContactInfo)

    # Enrichment: courses, facilities, fleet
    courses: list[CourseOffering] = Field(default_factory=list)
    facilities: list[str] = Field(default_factory=list)
    fleet: FleetInfo = Field(default_factory=FleetInfo)
    placement_stats: dict[str, Any] = Field(default_factory=dict)
    gallery_urls: list[str] = Field(default_factory=list)

    # Metadata
    last_scraped_at: datetime | None = None
    is_verified_by_admin: bool = False
    notes: str = ""
    raw: dict[str, Any] = Field(default_factory=dict)

    def to_record(self) -> dict[str, Any]:
        """Return a JSON-serializable dict for scraper outputs."""
        data = self.model_dump(mode="json", exclude_none=True)
        # Always stamp scrape time on serialization
        if "last_scraped_at" not in data or not data["last_scraped_at"]:
            data["last_scraped_at"] = datetime.now(timezone.utc).isoformat()
        return data

    @property
    def canonical_key(self) -> str:
        """Return a stable key for matching across sources.

        Prefers dgca_approval_number; falls back to normalized name.
        """
        if self.dgca_approval_number:
            return self.dgca_approval_number.strip().upper()
        return self.name.strip().lower()


# ---------------------------------------------------------------------------
# Sync payload wrapper
# ---------------------------------------------------------------------------

class SyncPayload(BaseModel):
    """Wrapper for sending RPTO data to the backend."""

    project: str = "training"
    source: str = ""
    total_records: int = 0
    canonical_records: list[dict[str, Any]] = Field(default_factory=list)
    enrichment_records: list[dict[str, Any]] = Field(default_factory=list)
    sync_timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
