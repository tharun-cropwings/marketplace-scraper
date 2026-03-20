"""Enrichment scraper for AVI Drones Tech Solutions Pvt. Ltd.

Website: https://avidrones.in
Based in Hyderabad, Telangana — local RPTO in the CropWings home market.
"""

from __future__ import annotations

import re
from typing import Any

from scrapers.enrichment.base_rpto_scraper import BaseRptoEnrichmentScraper


class AviDronesRptoScraper(BaseRptoEnrichmentScraper):
    """Scrape course, fee, and facility details from AVI Drones."""

    def extract_details(self, soup) -> dict[str, Any]:
        page_text = soup.get_text("\n", strip=True)
        lowered = page_text.lower()

        courses = self._discover_courses(lowered, page_text)
        facilities = self.detect_facilities(lowered)
        fees = self.extract_fees_from_text(page_text)

        email, phone = "", ""
        email_match = re.search(r"[\w.+-]+@[\w-]+\.[\w.]+", page_text)
        if email_match:
            email = email_match.group(0)
        phone_match = re.search(r"(?:\+91[\s-]?)?[6-9]\d{4}[\s-]?\d{5}", page_text)
        if phone_match:
            phone = phone_match.group(0).strip()

        contact = self.build_contact(phone=phone, email=email)

        return self.build_record(
            source=self.site_name,
            source_url=self.base_url,
            name="AVI Drones Tech Solutions Pvt. Ltd.",
            display_name="AVI Drones",
            website=self.site_config.get("website", "https://avidrones.in"),
            address="Survey No 125, Koheda Village, Abdullapurmet Revenue Mandal, Rangareddy District, Turkayamjal Municipality - 501511",
            city="Hyderabad",
            state="Telangana",
            pin="501511",
            location=self.build_location(
                address="Survey No 125, Koheda Village, Abdullapurmet Revenue Mandal, Rangareddy District, Turkayamjal Municipality - 501511",
                city="Hyderabad",
                state="Telangana",
                pin="501511",
            ),
            contact=contact,
            courses=courses,
            facilities=facilities,
            notes="Hyderabad-based RPTO in the CropWings home market.",
            raw={"page_length": len(page_text)},
        )

    def _discover_courses(self, lowered: str, page_text: str):
        course_keywords = {
            "remote pilot": "Remote Pilot Certificate (RPC)",
            "agriculture": "Agriculture Drone Training",
            "survey": "Drone Survey & Mapping",
            "photography": "Aerial Photography",
        }
        courses = []
        seen = set()
        for keyword, label in course_keywords.items():
            if keyword in lowered and label not in seen:
                seen.add(label)
                courses.append(
                    self.build_course(
                        label,
                        course_type=self.classify_course_type(label),
                        dgca_category=self.guess_dgca_category(label),
                        description="Extracted from AVI Drones website.",
                    )
                )
        if not courses:
            courses.append(
                self.build_course(
                    "Remote Pilot Certificate (RPC)",
                    course_type=self.classify_course_type("Remote Pilot Certificate"),
                    description="Standard DGCA RPC training.",
                )
            )
        return courses
