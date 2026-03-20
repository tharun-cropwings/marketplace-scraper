"""Enrichment scraper for Pavaman Aviation's RPTO training page."""

from __future__ import annotations

import re
from typing import Any

from scrapers.enrichment.base_rpto_scraper import BaseRptoEnrichmentScraper


class PavamanRptoScraper(BaseRptoEnrichmentScraper):
    """Scrape course, fee, facility, and location details from Pavaman Aviation.

    Website: https://www.pavaman.in/rpto-training/
    DGCA-approved RPTO based in Hyderabad, Telangana.
    """

    COURSE_KEYWORDS: dict[str, str] = {
        "remote pilot": "Remote Pilot Certificate (RPC)",
        "agriculture": "Agriculture Drone Pilot Training",
        "cinematography": "Drone Cinematography Training",
        "maintenance technician": "Drone Maintenance Technician Training",
        "technician": "Drone Maintenance Technician Training",
        "mapping": "Mapping and Survey Applications",
        "aerial photography": "Aerial Photography Applications",
    }

    def extract_details(self, soup) -> dict[str, Any]:
        page_text = soup.get_text("\n", strip=True)
        lowered = page_text.lower()

        # Discover courses
        discovered_courses: list[str] = []
        for keyword, label in self.COURSE_KEYWORDS.items():
            if keyword in lowered and label not in discovered_courses:
                discovered_courses.append(label)

        duration_text = "5-day certified drone pilot training" if "5-day certified" in lowered else ""
        fees = self.extract_fees_from_text(page_text)
        facilities = self.detect_facilities(lowered)
        location = self._extract_location(page_text)

        courses = [
            self.build_course(
                course_name,
                course_type=self.classify_course_type(course_name),
                dgca_category=self.guess_dgca_category(course_name),
                duration_text=duration_text,
                description="Extracted from Pavaman Aviation RPTO training page.",
                fees=fees,
            )
            for course_name in discovered_courses
        ]

        # Extract contact info
        email = ""
        phone = ""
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
            name=self.site_config.get("display_name", "Pavaman Aviation Pvt Ltd"),
            display_name="Pavaman Aviation",
            website=self.site_config.get("website", "https://www.pavaman.in"),
            address=location.address,
            city=location.city,
            state=location.state,
            pin=location.pin,
            location=location,
            contact=contact,
            courses=courses,
            facilities=facilities,
            notes="DGCA-approved RPTO offering hands-on flying, simulator practice, and RPC certification.",
            raw={"matched_courses": discovered_courses},
        )

    def _extract_location(self, page_text: str) -> "LocationDetails":
        city = self.site_config.get("city", "Hyderabad")
        state = self.site_config.get("state", "Telangana")
        pin = self.site_config.get("pin", "")
        address = self.site_config.get("address", "Hyderabad, Telangana")

        match = re.search(
            r"headquartered in\s+([A-Za-z\s]+),\s*([A-Za-z\s]+)",
            page_text,
            flags=re.IGNORECASE,
        )
        if match:
            city = match.group(1).strip().title()
            state = match.group(2).strip().title()
            address = f"{city}, {state}"

        return self.build_location(address=address, city=city, state=state, pin=pin)
