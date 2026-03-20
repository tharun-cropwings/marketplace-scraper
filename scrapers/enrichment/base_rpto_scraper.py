"""Abstract base scraper for enriching individual RPTO websites.

Each RPTO has its own website with inconsistent structure, so we need
per-site scrapers.  This base class provides:

  - Standard interface: ``extract_details(soup) → dict``
  - Helper builders for courses, locations, contacts
  - Consistent save format matching the registry scraper output
  - Shared extraction utilities (fee parsing, facility detection, etc.)

Per the plan:
  - Enrichment scrapers produce ``data_source = scraper``
  - They must NEVER set ``dgca_approval_number`` or override ``approval_status``
  - They ADD courses, facilities, fleet info, gallery URLs, contact details
"""

from __future__ import annotations

import json
import re
from abc import ABC, abstractmethod
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from marketplace_scraper.base import BaseScraper
from models.rpto import (
    ContactInfo,
    CourseFee,
    CourseOffering,
    CourseType,
    DataSource,
    DgcaCategory,
    FleetInfo,
    LocationDetails,
    RptoRecord,
)


class BaseRptoEnrichmentScraper(BaseScraper, ABC):
    """Base class for RPTO website enrichment scrapers."""

    # ------------------------------------------------------------------
    # Builder helpers
    # ------------------------------------------------------------------

    def build_record(self, **kwargs: Any) -> dict[str, Any]:
        """Build a normalized RPTO enrichment record."""
        kwargs.setdefault("data_source", DataSource.SCRAPER)
        kwargs.setdefault("last_scraped_at", datetime.now(timezone.utc))
        record = RptoRecord(**kwargs)
        return record.to_record()

    def build_location(self, **kwargs: Any) -> LocationDetails:
        """Construct a location object."""
        return LocationDetails(**kwargs)

    def build_contact(self, **kwargs: Any) -> ContactInfo:
        """Construct a contact info object."""
        return ContactInfo(**kwargs)

    def build_fleet(self, **kwargs: Any) -> FleetInfo:
        """Construct fleet info."""
        return FleetInfo(**kwargs)

    def build_course(
        self,
        name: str,
        *,
        dgca_category: DgcaCategory | None = None,
        course_type: CourseType = CourseType.OTHER,
        duration_days: int | None = None,
        duration_text: str = "",
        description: str = "",
        fees: list[dict[str, Any]] | None = None,
        prerequisites: list[str] | None = None,
        includes_exam_prep: bool = False,
    ) -> CourseOffering:
        """Construct a course object from parsed site data."""
        fee_models = [CourseFee(**fee) for fee in (fees or [])]
        return CourseOffering(
            name=name,
            dgca_category=dgca_category,
            course_type=course_type,
            duration_days=duration_days,
            duration_text=duration_text,
            description=description,
            fees=fee_models,
            prerequisites=prerequisites or [],
            includes_exam_prep=includes_exam_prep,
        )

    # ------------------------------------------------------------------
    # Shared extraction utilities
    # ------------------------------------------------------------------

    @staticmethod
    def parse_inr_amount(text: str) -> int | None:
        """Try to parse an INR amount from text like '₹25,000' or 'Rs. 30000'."""
        match = re.search(r"(?:₹|Rs\.?|INR)\s*([\d,\s]+)", text, re.IGNORECASE)
        if match:
            digits = re.sub(r"[^\d]", "", match.group(1))
            if digits and len(digits) >= 4:
                return int(digits)
        return None

    @staticmethod
    def extract_fees_from_text(page_text: str) -> list[dict[str, Any]]:
        """Extract fee mentions from page text."""
        fee_matches = re.findall(
            r"(?:₹|Rs\.?|INR)\s*[\d,\s]{3,}", page_text, flags=re.IGNORECASE
        )
        seen: set[str] = set()
        fees: list[dict[str, Any]] = []
        for fee_text in fee_matches:
            cleaned = re.sub(r"\s+", " ", fee_text).strip()
            digits = re.sub(r"\D", "", cleaned)
            if len(digits) < 4 or cleaned in seen:
                continue
            seen.add(cleaned)
            amount = int(digits) if digits else None
            fees.append({
                "label": "Quoted fee",
                "amount_text": cleaned,
                "amount_inr": amount,
            })
        return fees

    @staticmethod
    def detect_facilities(lowered_text: str) -> list[str]:
        """Detect common training facilities from page text."""
        facilities_map = {
            "simulator": "Simulator",
            "airstrip": "Airstrip",
            "hostel": "Hostel",
            "accommodation": "Accommodation",
            "hands-on": "Hands-on flying practice",
            "ac classroom": "AC Classrooms",
            "air-conditioned": "AC Classrooms",
            "expert instructor": "Expert instructors",
            "certified drone": "Certified training drones",
            "career support": "Career support",
            "placement": "Placement assistance",
            "real-world": "Real-world training scenarios",
            "field training": "Field training",
            "cafeteria": "Cafeteria",
            "library": "Library",
            "transport": "Transport facility",
            "parking": "Parking",
            "medical": "Medical facility",
        }
        facilities: list[str] = []
        for needle, label in facilities_map.items():
            if needle in lowered_text and label not in facilities:
                facilities.append(label)
        return facilities

    @staticmethod
    def classify_course_type(name: str) -> CourseType:
        """Guess course type from course name."""
        lower = name.lower()
        if any(kw in lower for kw in ("agriculture", "agri", "crop", "spray")):
            return CourseType.AGRICULTURE
        if any(kw in lower for kw in ("cinema", "photo", "video", "aerial")):
            return CourseType.CINEMATOGRAPHY
        if any(kw in lower for kw in ("mapping", "survey", "lidar")):
            return CourseType.MAPPING
        if any(kw in lower for kw in ("maintenance", "technician", "repair")):
            return CourseType.MAINTENANCE
        if any(kw in lower for kw in ("instructor", "trainer")):
            return CourseType.INSTRUCTOR_RATING
        if any(kw in lower for kw in ("refresher", "renewal")):
            return CourseType.REFRESHER
        if any(kw in lower for kw in ("type rating",)):
            return CourseType.TYPE_RATING
        if any(kw in lower for kw in ("remote pilot", "rpc", "initial", "basic")):
            return CourseType.INITIAL_TRAINING
        return CourseType.OTHER

    @staticmethod
    def guess_dgca_category(text: str) -> DgcaCategory | None:
        """Guess DGCA drone category from text."""
        lower = text.lower()
        if "small" in lower:
            return DgcaCategory.SMALL
        if "medium" in lower:
            return DgcaCategory.MEDIUM
        if "large" in lower:
            return DgcaCategory.LARGE
        if "micro" in lower:
            return DgcaCategory.MICRO
        if "nano" in lower:
            return DgcaCategory.NANO
        return None

    # ------------------------------------------------------------------
    # Core interface
    # ------------------------------------------------------------------

    @abstractmethod
    def extract_details(self, soup) -> dict[str, Any]:
        """Extract RPTO-specific structured details from page HTML.

        Must return a dict suitable for ``build_record(**details)``.
        """
        ...

    def scrape(self) -> list[dict[str, Any]]:
        """Fetch the configured RPTO page and return a single normalized record."""
        soup = self.soup(self.base_url)
        if not soup:
            print(f"  ⚠ Failed to load RPTO page: {self.base_url}")
            return []
        result = self.extract_details(soup)
        if result:
            return [result]
        return []

    def save(self, products: list[dict], data_dir: Path):
        """Save enrichment outputs in the standard training RPTO format."""
        filepath = data_dir / f"{self.site_name}_rpto.json"
        payload = {
            "source": self.base_url,
            "scraper": self.site_name,
            "record_type": "rpto",
            "data_source": "scraper",
            "scraped_at": datetime.now(timezone.utc).isoformat(),
            "total_records": len(products),
            "records": products,
        }
        filepath.parent.mkdir(parents=True, exist_ok=True)
        with open(filepath, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, indent=2, ensure_ascii=False)
        print(f"  💾 Saved {len(products)} enrichment records → {filepath}")
