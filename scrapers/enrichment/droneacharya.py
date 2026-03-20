"""Enrichment scraper for DroneAcharya Aerial Innovations Pvt. Ltd.

Website: https://droneacharya.com
Based in Nashik, Maharashtra — publicly listed RPTO company.
"""

from __future__ import annotations

import re
from typing import Any

from scrapers.enrichment.base_rpto_scraper import BaseRptoEnrichmentScraper


class DroneAcharyaRptoScraper(BaseRptoEnrichmentScraper):
    """Scrape course, fee, and facility details from DroneAcharya."""

    def extract_details(self, soup) -> dict[str, Any]:
        page_text = soup.get_text("\n", strip=True)
        lowered = page_text.lower()

        courses = self._discover_courses(lowered, page_text)
        fees = self.extract_fees_from_text(page_text)
        facilities = self.detect_facilities(lowered)

        # DroneAcharya-specific
        if "nse" in lowered or "listed" in lowered or "stock" in lowered:
            facilities.append("NSE-listed company")
        if "government" in lowered:
            facilities.append("Government project experience")

        # Gallery images
        gallery = []
        for img in soup.find_all("img", src=True):
            src = img["src"]
            if any(kw in src.lower() for kw in ("gallery", "training", "drone", "campus")):
                if src.startswith("http"):
                    gallery.append(src)

        email, phone = self._extract_contact(page_text)
        contact = self.build_contact(phone=phone, email=email)

        return self.build_record(
            source=self.site_name,
            source_url=self.base_url,
            name="DroneAcharya Aerial Innovations Pvt. Ltd.",
            display_name="DroneAcharya",
            website=self.site_config.get("website", "https://droneacharya.com"),
            address="Plot no. 452&452A, Road: Bhosala Military School, Samarth Nagar, Nashik - 422005",
            city="Nashik",
            state="Maharashtra",
            pin="422005",
            location=self.build_location(
                address="Plot no. 452&452A, Road: Bhosala Military School, Samarth Nagar, Nashik - 422005",
                city="Nashik",
                state="Maharashtra",
                pin="422005",
            ),
            contact=contact,
            courses=courses,
            facilities=facilities,
            gallery_urls=gallery[:10],
            notes="NSE-listed RPTO based in Nashik, Maharashtra. Multiple training programs.",
            raw={"page_length": len(page_text)},
        )

    def _discover_courses(self, lowered: str, page_text: str):
        course_keywords = {
            "remote pilot": "Remote Pilot Certificate (RPC)",
            "agriculture": "Agriculture Drone Pilot Training",
            "survey": "Drone Survey & Mapping",
            "cinematography": "Aerial Cinematography",
            "instructor": "Instructor Training",
            "maintenance": "Drone Maintenance Training",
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
                        description=f"Extracted from DroneAcharya website.",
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
