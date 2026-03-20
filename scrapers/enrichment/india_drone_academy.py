"""Enrichment scraper for India Drone Academy (Drone Academy Pvt Ltd).

Website: https://indiadroneacademy.com
Based in Hyderabad, Telangana.
"""

from __future__ import annotations

import re
from typing import Any

from scrapers.enrichment.base_rpto_scraper import BaseRptoEnrichmentScraper


class IndiaDroneAcademyRptoScraper(BaseRptoEnrichmentScraper):
    """Scrape course, fee, and facility details from India Drone Academy."""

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
            name="India Drone Academy (DRONE ACADEMY PVT LTD)",
            display_name="India Drone Academy",
            website=self.site_config.get("website", "https://indiadroneacademy.com"),
            address="5A/6B, H. NO. 7-34/4-A, White Waters, Timberlake Colony, Shaikpet, Tolichowki Road, Hyderabad - 500008",
            city="Hyderabad",
            state="Telangana",
            pin="500008",
            location=self.build_location(
                address="5A/6B, H. NO. 7-34/4-A, White Waters, Timberlake Colony, Shaikpet, Tolichowki Road, Hyderabad - 500008",
                city="Hyderabad",
                state="Telangana",
                pin="500008",
            ),
            contact=contact,
            courses=courses,
            facilities=facilities,
            notes="Hyderabad-based RPTO with DGCA-approved training programs.",
            raw={"page_length": len(page_text)},
        )

    def _discover_courses(self, lowered: str, page_text: str):
        course_keywords = {
            "remote pilot": "Remote Pilot Certificate (RPC)",
            "agriculture": "Agriculture Drone Pilot Training",
            "cinematography": "Aerial Cinematography",
            "survey": "Drone Survey & Mapping",
            "photography": "Aerial Photography",
            "industrial": "Industrial Drone Applications",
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
                        description="Extracted from India Drone Academy website.",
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
