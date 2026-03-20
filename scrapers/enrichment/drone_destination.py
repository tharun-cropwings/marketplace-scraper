"""Enrichment scraper for Drone Destination Pvt. Ltd.

Website: https://dronedestination.com
One of India's largest RPTOs with multiple centers across India.
"""

from __future__ import annotations

import re
from typing import Any

from scrapers.enrichment.base_rpto_scraper import BaseRptoEnrichmentScraper


class DroneDestinationRptoScraper(BaseRptoEnrichmentScraper):
    """Scrape course, fee, and facility details from Drone Destination."""

    def extract_details(self, soup) -> dict[str, Any]:
        page_text = soup.get_text("\n", strip=True)
        lowered = page_text.lower()

        courses = self._discover_courses(lowered, page_text)
        fees = self.extract_fees_from_text(page_text)
        facilities = self.detect_facilities(lowered)

        # Drone Destination specific facilities
        if "pan india" in lowered or "multiple location" in lowered:
            facilities.append("Pan-India training centers")
        if "corporate" in lowered:
            facilities.append("Corporate training programs")

        # Contact
        email, phone = self._extract_contact(page_text)
        contact = self.build_contact(phone=phone, email=email)

        return self.build_record(
            source=self.site_name,
            source_url=self.base_url,
            name="Drone Destination Pvt. Ltd.",
            display_name="Drone Destination",
            website=self.site_config.get("website", "https://dronedestination.com"),
            city="Multiple",
            state="Multiple",
            country="India",
            contact=contact,
            courses=courses,
            facilities=facilities,
            notes="Multi-location RPTO; one of India's largest drone training companies.",
            raw={"page_length": len(page_text)},
        )

    def _discover_courses(self, lowered: str, page_text: str) -> list:
        course_map = {
            "remote pilot certificate": ("Remote Pilot Certificate (RPC)", "initial_training"),
            "agriculture drone": ("Agriculture Drone Pilot Training", "agriculture"),
            "drone mapping": ("Drone Mapping & Survey", "mapping"),
            "cinematography": ("Aerial Cinematography", "cinematography"),
            "corporate training": ("Corporate Drone Training", "other"),
            "type rating": ("Type Rating Course", "type_rating"),
            "refresher": ("Refresher Training", "refresher"),
        }
        courses = []
        seen = set()
        for keyword, (name, _) in course_map.items():
            if keyword in lowered and name not in seen:
                seen.add(name)
                fees = self.extract_fees_from_text(page_text)
                courses.append(
                    self.build_course(
                        name,
                        course_type=self.classify_course_type(name),
                        dgca_category=self.guess_dgca_category(name),
                        description="Extracted from Drone Destination website.",
                        fees=fees[:1] if fees else [],
                    )
                )

        # Default if nothing found
        if not courses:
            courses.append(
                self.build_course(
                    "Remote Pilot Certificate (RPC)",
                    course_type=self.classify_course_type("Remote Pilot Certificate"),
                    description="Standard DGCA RPC training program.",
                )
            )
        return courses

    def _extract_contact(self, page_text: str) -> tuple[str, str]:
        email = ""
        phone = ""
        email_match = re.search(r"[\w.+-]+@[\w-]+\.[\w.]+", page_text)
        if email_match:
            email = email_match.group(0)
        phone_match = re.search(r"(?:\+91[\s-]?)?[6-9]\d{4}[\s-]?\d{5}", page_text)
        if phone_match:
            phone = phone_match.group(0).strip()
        return email, phone
