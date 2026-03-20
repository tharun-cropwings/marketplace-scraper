"""Enrichment scraper for Flytech Aviation Academy.

Website: varies (typically uses social media / basic web presence).
DGCA-approved RPTO.
"""

from __future__ import annotations

import re
from typing import Any

from scrapers.enrichment.base_rpto_scraper import BaseRptoEnrichmentScraper


class FlytechRptoScraper(BaseRptoEnrichmentScraper):
    """Scrape course and facility details from Flytech Aviation Academy."""

    def extract_details(self, soup) -> dict[str, Any]:
        page_text = soup.get_text("\n", strip=True)
        lowered = page_text.lower()

        courses = self._discover_courses(lowered, page_text)
        facilities = self.detect_facilities(lowered)

        email, phone = "", ""
        email_match = re.search(r"[\w.+-]+@[\w-]+\.[\w.]+", page_text)
        if email_match:
            email = email_match.group(0)
        phone_match = re.search(r"(?:\+91[\s-]?)?[6-9]\d{4}[\s-]?\d{5}", page_text)
        if phone_match:
            phone = phone_match.group(0).strip()

        contact = self.build_contact(phone=phone, email=email)
        city = self.site_config.get("city", "")
        state = self.site_config.get("state", "")

        return self.build_record(
            source=self.site_name,
            source_url=self.base_url,
            name="Flytech Aviation Academy",
            display_name="Flytech Aviation",
            website=self.site_config.get("website", self.base_url),
            city=city,
            state=state,
            location=self.build_location(city=city, state=state),
            contact=contact,
            courses=courses,
            facilities=facilities,
            notes="DGCA-approved RPTO offering various drone training programs.",
            raw={"page_length": len(page_text)},
        )

    def _discover_courses(self, lowered: str, page_text: str):
        course_keywords = {
            "remote pilot": "Remote Pilot Certificate (RPC)",
            "agriculture": "Agriculture Drone Pilot Training",
            "mapping": "Drone Mapping",
            "survey": "Drone Survey",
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
                        description="Extracted from Flytech Aviation Academy website.",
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
