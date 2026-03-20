"""DGCA RPTO registry scraper with SPA fetch + local seed fallback.

The DGCA registry at digitalsky.dgca.gov.in is the **canonical** source for
Remote Pilot Training Organisation data.  If the live page isn't parseable
(SPA, format change, downtime), we fall back to a curated local seed file.

Output records carry ``data_source = dgca_registry``.  Enrichment scrapers
must never overwrite canonical fields produced here.
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from marketplace_scraper.base import BaseScraper
from models.rpto import ApprovalStatus, DataSource, LocationDetails, RptoRecord


class DgcaRegistryScraper(BaseScraper):
    """Scrape DGCA RPTO listings, falling back to curated local seed data."""

    DEFAULT_REGISTRY_URL = "https://digitalsky.dgca.gov.in/training-organizations"

    def scrape(self) -> list[dict[str, Any]]:
        registry_url = self.site_config.get("registry_url", self.DEFAULT_REGISTRY_URL)
        seed_path = self._resolve_seed_path(
            self.site_config.get("seed_file", "data/training/dgca_rpto_seed.json")
        )

        records = self._fetch_registry_records(registry_url)
        if not records:
            print(f"  ⚠ Live registry unavailable — falling back to seed file: {seed_path}")
            records = self._load_seed_records(seed_path)

        normalized = [self._normalize_record(item, registry_url) for item in records]
        normalized = [item for item in normalized if item]
        print(f"  ✅ Parsed {len(normalized)} RPTO records from DGCA registry")
        return normalized

    def save(self, products: list[dict], data_dir: Path):
        """Save normalized RPTO records to a training-specific JSON file."""
        filepath = data_dir / f"{self.site_name}_rpto.json"
        payload = {
            "source": self.base_url or self.site_config.get("registry_url", self.DEFAULT_REGISTRY_URL),
            "scraper": self.site_name,
            "record_type": "rpto",
            "data_source": "dgca_registry",
            "scraped_at": datetime.now(timezone.utc).isoformat(),
            "total_records": len(products),
            "records": products,
        }
        filepath.parent.mkdir(parents=True, exist_ok=True)
        with open(filepath, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, indent=2, ensure_ascii=False)
        print(f"  💾 Saved {len(products)} RPTO records → {filepath}")

    # ------------------------------------------------------------------
    # Live registry fetching
    # ------------------------------------------------------------------

    def _fetch_registry_records(self, registry_url: str) -> list[dict[str, Any]]:
        print(f"  🌐 Fetching DGCA RPTO registry: {registry_url}")
        response = self.get(registry_url, timeout=25, retries=2)
        if not response:
            return []

        text = response.text.strip()
        if not text:
            return []

        # Try JSON API response first
        if "application/json" in response.headers.get("content-type", ""):
            payload = response.json()
            if isinstance(payload, list):
                return payload
            if isinstance(payload, dict):
                for key in ("data", "results", "items", "records", "organizations"):
                    if isinstance(payload.get(key), list):
                        return payload[key]
            return []

        # Try SPA / Next.js embedded JSON
        script_records = self._extract_json_like_records(text)
        if script_records:
            return script_records

        if "training" in text.lower() and "digitalsky" in text.lower():
            print("  ⚠ Registry page loaded but no structured RPTO data found in HTML")
        return []

    def _extract_json_like_records(self, html: str) -> list[dict[str, Any]]:
        patterns = [
            r'__NEXT_DATA__"\s*type="application/json">(.*?)</script>',
            r'<script[^>]*id="__NEXT_DATA__"[^>]*>(.*?)</script>',
        ]
        for pattern in patterns:
            match = re.search(pattern, html, flags=re.DOTALL | re.IGNORECASE)
            if not match:
                continue
            try:
                payload = json.loads(match.group(1))
            except json.JSONDecodeError:
                continue
            arrays = self._find_candidate_arrays(payload)
            if arrays:
                return arrays[0]
        return []

    def _find_candidate_arrays(self, obj: Any) -> list[list[dict[str, Any]]]:
        candidates: list[list[dict[str, Any]]] = []
        if isinstance(obj, list) and obj and all(isinstance(item, dict) for item in obj):
            joined_keys = " ".join(sorted({key.lower() for item in obj for key in item.keys()}))
            if any(token in joined_keys for token in ("name", "address", "city", "state")):
                candidates.append(obj)
        elif isinstance(obj, dict):
            for value in obj.values():
                candidates.extend(self._find_candidate_arrays(value))
        return candidates

    # ------------------------------------------------------------------
    # Seed file loading
    # ------------------------------------------------------------------

    def _load_seed_records(self, seed_path: Path) -> list[dict[str, Any]]:
        if not seed_path.exists():
            print(f"  ❌ Seed file not found: {seed_path}")
            return []
        with open(seed_path, "r", encoding="utf-8") as handle:
            payload = json.load(handle)
        if not isinstance(payload, list):
            print("  ❌ Seed payload must be a JSON array of RPTO objects")
            return []
        print(f"  📁 Loaded {len(payload)} records from seed file")
        return payload

    # ------------------------------------------------------------------
    # Record normalization
    # ------------------------------------------------------------------

    def _normalize_record(self, item: dict[str, Any], source_url: str) -> dict[str, Any] | None:
        name = (
            item.get("name")
            or item.get("organization_name")
            or item.get("rpto_name")
            or ""
        ).strip()
        if not name:
            return None

        # Canonical fields
        approval_number = (
            item.get("dgca_approval_number")
            or item.get("approval_number")
            or item.get("rpto_number")
            or ""
        ).strip()

        approval_status_raw = (item.get("approval_status") or item.get("status") or "approved").strip().lower()
        status_map = {
            "active": ApprovalStatus.ACTIVE,
            "approved": ApprovalStatus.APPROVED,
            "suspended": ApprovalStatus.SUSPENDED,
            "expired": ApprovalStatus.EXPIRED,
        }
        approval_status = status_map.get(approval_status_raw, ApprovalStatus.APPROVED)

        # Location
        address = (item.get("address") or item.get("full_address") or "").strip()
        city = (item.get("city") or item.get("district") or "").strip()
        state = (item.get("state") or item.get("province") or "").strip()
        pin = str(item.get("pin") or item.get("pincode") or item.get("postal_code") or "").strip()
        website = (item.get("website") or item.get("url") or "").strip() or None

        # Contact
        contact_email = (item.get("email") or item.get("contact_email") or "").strip()
        contact_phone = (item.get("phone") or item.get("contact_phone") or "").strip()

        location = LocationDetails(address=address, city=city, state=state, pin=pin)

        from models.rpto import ContactInfo
        contact = ContactInfo(phone=contact_phone, email=contact_email)

        record = RptoRecord(
            source=self.site_name,
            source_url=source_url,
            data_source=DataSource.DGCA_REGISTRY,
            dgca_approval_number=approval_number,
            name=name,
            website=website,
            approval_status=approval_status,
            address=address,
            city=city,
            state=state,
            pin=pin,
            location=location,
            contact=contact,
            notes=(
                "Canonical DGCA-approved RPTO. "
                "Enrichment from RPTO website scrapers supplements this record."
            ),
            raw=item,
        )
        return record.to_record()

    def _resolve_seed_path(self, path_str: str) -> Path:
        path = Path(path_str)
        if path.is_absolute():
            return path
        return Path.cwd() / path
