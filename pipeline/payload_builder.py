"""Transform merged RPTO records into backend-ingestible payloads.

Bridges the gap between the scraper's ``RptoRecord`` output shape and the
backend ``ScraperIngestService`` contract (``models.backend_contract``).

Key responsibilities:
  1. Map scraper enums → backend PascalCase enums
  2. Normalize course shapes (handle both Pydantic-serialized and raw dicts)
  3. Build structured address/location/fleet payloads
  4. Emit a ready-to-POST ``IngestBatchPayload``
  5. Validate every record; quarantine records that fail validation
"""

from __future__ import annotations

import re
import uuid
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

from models.backend_contract import (
    AddressPayload,
    CourseBatchPayload,
    CoursePayload,
    CourseTypeBackend,
    DataSourceBackend,
    DgcaCategoryBackend,
    FleetInfoPayload,
    IngestBatchPayload,
    LocationPayload,
    PlacementStatsPayload,
    TrainingCenterPayload,
    TrainingCenterStatus,
)


# ---------------------------------------------------------------------------
# Enum mapping: scraper → backend
# ---------------------------------------------------------------------------

_DGCA_CATEGORY_MAP: dict[str, DgcaCategoryBackend] = {
    "nano": DgcaCategoryBackend.NANO,
    "micro": DgcaCategoryBackend.MICRO,
    "small": DgcaCategoryBackend.SMALL,
    "medium": DgcaCategoryBackend.MEDIUM,
    "large": DgcaCategoryBackend.LARGE,
}

_COURSE_TYPE_MAP: dict[str, CourseTypeBackend] = {
    "initial_training": CourseTypeBackend.INITIAL_TRAINING,
    "type_rating": CourseTypeBackend.TYPE_RATING,
    "instructor_rating": CourseTypeBackend.INSTRUCTOR_RATING,
    "refresher": CourseTypeBackend.REFRESHER,
    # Mapped variants
    "agriculture": CourseTypeBackend.INITIAL_TRAINING,
    "cinematography": CourseTypeBackend.INITIAL_TRAINING,
    "mapping": CourseTypeBackend.INITIAL_TRAINING,
    "maintenance": CourseTypeBackend.INITIAL_TRAINING,
    "other": CourseTypeBackend.INITIAL_TRAINING,
}

_STATUS_MAP: dict[str, TrainingCenterStatus] = {
    "active": TrainingCenterStatus.ACTIVE,
    "approved": TrainingCenterStatus.ACTIVE,
    "suspended": TrainingCenterStatus.SUSPENDED,
    "expired": TrainingCenterStatus.EXPIRED,
    "unknown": TrainingCenterStatus.ACTIVE,
}

_DATA_SOURCE_MAP: dict[str, DataSourceBackend] = {
    "dgca_registry": DataSourceBackend.DGCA_REGISTRY,
    "scraper": DataSourceBackend.SCRAPER,
    "admin": DataSourceBackend.ADMIN,
}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _parse_date(val: Any) -> date | None:
    """Best-effort date parsing."""
    if val is None:
        return None
    if isinstance(val, date):
        return val
    try:
        return date.fromisoformat(str(val)[:10])
    except (ValueError, TypeError):
        return None


def _parse_datetime(val: Any) -> datetime | None:
    """Best-effort datetime parsing."""
    if val is None:
        return None
    if isinstance(val, datetime):
        return val
    try:
        return datetime.fromisoformat(str(val))
    except (ValueError, TypeError):
        return None


def _parse_duration_days(duration_text: str) -> int | None:
    """Try to extract number of days from a duration string."""
    if not duration_text:
        return None
    match = re.search(r"(\d+)\s*(?:day|days)", duration_text, re.IGNORECASE)
    if match:
        return int(match.group(1))
    match = re.search(r"(\d+)\s*(?:week|weeks)", duration_text, re.IGNORECASE)
    if match:
        return int(match.group(1)) * 7
    match = re.search(r"(\d+)\s*(?:month|months)", duration_text, re.IGNORECASE)
    if match:
        return int(match.group(1)) * 30
    return None


def _extract_fee_amount(course_raw: dict[str, Any]) -> float | None:
    """Extract a single fee amount from a course record."""
    fees = course_raw.get("fees", [])
    if not fees:
        return None
    for fee in fees:
        if isinstance(fee, dict):
            amt = fee.get("amount_inr") or fee.get("amount")
            if amt is not None:
                return float(amt)
    return None


# ---------------------------------------------------------------------------
# Course transformation
# ---------------------------------------------------------------------------

def transform_course(course_raw: dict[str, Any]) -> CoursePayload:
    """Transform a single scraper course dict → backend ``CoursePayload``.

    Handles two shapes:
      1. Pydantic-serialized CourseOffering (uses ``dgca_category``, ``course_type``)
      2. Raw enrichment dict (uses ``category``, ``duration``)
    """
    name = course_raw.get("name", "Unknown Course")

    # DGCA category — try both field names
    raw_cat = course_raw.get("dgca_category") or course_raw.get("category") or ""
    dgca_category = _DGCA_CATEGORY_MAP.get(str(raw_cat).lower().strip())

    # Course type — try both field names
    raw_type = course_raw.get("course_type") or ""
    course_type = _COURSE_TYPE_MAP.get(
        str(raw_type).lower().strip(),
        CourseTypeBackend.INITIAL_TRAINING,
    )

    # Duration
    duration_days = course_raw.get("duration_days")
    if duration_days is None:
        duration_text = course_raw.get("duration_text") or course_raw.get("duration") or ""
        duration_days = _parse_duration_days(duration_text)

    fee_amount = _extract_fee_amount(course_raw)

    return CoursePayload(
        name=name,
        dgca_category=dgca_category,
        course_type=course_type,
        duration_days=duration_days,
        theory_hours=course_raw.get("theory_hours"),
        practical_hours=course_raw.get("practical_hours"),
        simulator_hours=course_raw.get("simulator_hours"),
        fee_amount=fee_amount,
        fee_currency="INR",
        prerequisites=course_raw.get("prerequisites", []),
        includes_exam_prep=course_raw.get("includes_exam_prep", False),
        is_active=course_raw.get("is_active", True),
        data_source=DataSourceBackend.SCRAPER,
        last_scraped_at=_parse_datetime(course_raw.get("last_scraped_at")),
    )


# ---------------------------------------------------------------------------
# Training center transformation
# ---------------------------------------------------------------------------

def transform_training_center(record: dict[str, Any]) -> TrainingCenterPayload:
    """Transform a merged RPTO record → backend ``TrainingCenterPayload``."""

    # Status
    raw_status = record.get("approval_status", "approved")
    status = _STATUS_MAP.get(str(raw_status).lower().strip(), TrainingCenterStatus.ACTIVE)

    # Data source
    raw_ds = record.get("data_source", "scraper")
    data_source = _DATA_SOURCE_MAP.get(str(raw_ds).lower().strip(), DataSourceBackend.SCRAPER)

    # Address
    loc = record.get("location") or {}
    address = AddressPayload(
        full_address=loc.get("address") or record.get("address", ""),
        city=loc.get("city") or record.get("city", ""),
        state=loc.get("state") or record.get("state", ""),
        pin=loc.get("pin") or record.get("pin", ""),
        country=loc.get("country") or record.get("country", "India"),
    )

    # Spatial location
    location = LocationPayload(
        latitude=loc.get("latitude"),
        longitude=loc.get("longitude"),
    )

    # Fleet
    fleet_raw = record.get("fleet") or {}
    fleet_info = FleetInfoPayload(
        drone_models=fleet_raw.get("drone_models", []),
        total_count=fleet_raw.get("total_count"),
        notes=fleet_raw.get("notes", ""),
    )

    # Placement stats
    placement_raw = record.get("placement_stats") or {}
    placement_stats = None
    if placement_raw:
        placement_stats = PlacementStatsPayload(
            placement_percentage=placement_raw.get("placement_percentage"),
            top_employers=placement_raw.get("top_employers", []),
            notes=placement_raw.get("notes", ""),
        )

    # Contact
    contact_raw = record.get("contact") or {}
    contact_phone = contact_raw.get("phone") or ""
    contact_email = contact_raw.get("email") or ""

    # Courses
    courses_raw = record.get("courses", [])
    courses = [transform_course(c) for c in courses_raw]

    # Website
    website_url = record.get("website")
    if isinstance(website_url, dict):
        website_url = None  # Handle Pydantic HttpUrl serialization edge case
    website_url = str(website_url) if website_url else None

    return TrainingCenterPayload(
        dgca_approval_number=record.get("dgca_approval_number", ""),
        official_name=record.get("name", ""),
        status=status,
        approval_date=_parse_date(record.get("approval_date")),
        valid_until=_parse_date(record.get("valid_until")),
        display_name=record.get("display_name") or None,
        description=record.get("notes") or None,
        gallery_urls=record.get("gallery_urls", []),
        address=address,
        location=location,
        contact_phone=contact_phone,
        contact_email=contact_email,
        website_url=website_url,
        facilities=record.get("facilities", []),
        fleet_info=fleet_info,
        placement_stats=placement_stats,
        courses=courses,
        data_source=data_source,
        last_scraped_at=_parse_datetime(record.get("last_scraped_at")),
        is_verified_by_admin=record.get("is_verified_by_admin", False),
    )


# ---------------------------------------------------------------------------
# Batch builder
# ---------------------------------------------------------------------------

def build_ingest_payload(
    merged_records: list[dict[str, Any]],
    *,
    project: str = "training",
    source: str = "marketplace-scraper",
) -> tuple[IngestBatchPayload, list[dict[str, Any]]]:
    """Build a backend ingest batch from merged scraper records.

    Returns:
        (payload, quarantined): The valid ingest payload and a list of records
        that failed transformation with error details attached.
    """
    centers: list[TrainingCenterPayload] = []
    quarantined: list[dict[str, Any]] = []

    for record in merged_records:
        if not record or not isinstance(record, dict):
            quarantined.append({
                "record_name": "?",
                "error": "Invalid record (None or non-dict)",
                "record": record,
            })
            continue
        try:
            center = transform_training_center(record)
            centers.append(center)
        except Exception as exc:
            quarantined.append({
                "record_name": record.get("name", "?"),
                "error": str(exc),
                "record": record,
            })

    batch_id = f"scraper-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S')}-{uuid.uuid4().hex[:8]}"

    payload = IngestBatchPayload(
        project=project,
        source=source,
        batch_id=batch_id,
        sync_timestamp=datetime.now(timezone.utc),
        total_records=len(centers),
        training_centers=centers,
    )

    return payload, quarantined


def save_ingest_payload(payload: IngestBatchPayload, output_path: Path) -> None:
    """Serialize and save the ingest payload to disk."""
    import json

    output_path.parent.mkdir(parents=True, exist_ok=True)
    data = payload.model_dump(mode="json", exclude_none=True)
    output_path.write_text(
        json.dumps(data, indent=2, ensure_ascii=False, default=str),
        encoding="utf-8",
    )
    print(f"  💾 Backend ingest payload → {output_path}")
    print(f"     {payload.total_records} training centers, batch {payload.batch_id}")
