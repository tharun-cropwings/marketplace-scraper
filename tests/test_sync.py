"""Unit tests for pipeline.sync_to_backend — merge logic and canonical field protection."""

from __future__ import annotations

from pipeline.sync_to_backend import merge_records, CANONICAL_FIELDS


class TestMergeRecords:
    def test_enrichment_fills_empty_fields(self):
        canonical = [
            {
                "dgca_approval_number": "RPTO-001",
                "name": "Test RPTO",
                "approval_status": "active",
                "city": "Hyderabad",
                "state": "Telangana",
            }
        ]
        enrichment = [
            {
                "name": "Test RPTO",
                "source": "enrichment",
                "display_name": "Test Aviation",
                "facilities": ["Simulator"],
                "contact": {"phone": "+91-12345"},
                "courses": [{"name": "RPC"}],
            }
        ]
        merged = merge_records(canonical, enrichment)
        assert len(merged) == 1
        rec = merged[0]
        assert rec["display_name"] == "Test Aviation"
        assert "Simulator" in rec["facilities"]
        assert len(rec["courses"]) == 1

    def test_canonical_fields_never_overwritten(self):
        canonical = [
            {
                "dgca_approval_number": "RPTO-001",
                "name": "Official Name",
                "approval_status": "active",
            }
        ]
        enrichment = [
            {
                "name": "Official Name",
                "dgca_approval_number": "FAKE-999",
                "approval_status": "expired",
                "display_name": "Friendly Name",
            }
        ]
        merged = merge_records(canonical, enrichment)
        rec = merged[0]
        # Canonical fields must be unchanged
        assert rec["dgca_approval_number"] == "RPTO-001"
        assert rec["name"] == "Official Name"
        assert rec["approval_status"] == "active"
        # Enrichment field should be merged
        assert rec["display_name"] == "Friendly Name"

    def test_unmatched_enrichment_skipped(self):
        canonical = [{"name": "Alpha Center"}]
        enrichment = [{"name": "Zeta Center", "display_name": "Ghost"}]
        merged = merge_records(canonical, enrichment)
        assert len(merged) == 1
        assert merged[0]["name"] == "Alpha Center"
        assert not merged[0].get("display_name")

    def test_list_fields_deduplicated(self):
        canonical = [
            {
                "name": "Test RPTO",
                "facilities": ["Simulator"],
            }
        ]
        enrichment = [
            {
                "name": "Test RPTO",
                "source": "enrichment",
                "facilities": ["Simulator", "Hostel"],
            }
        ]
        merged = merge_records(canonical, enrichment)
        facilities = merged[0]["facilities"]
        assert "Simulator" in facilities
        assert "Hostel" in facilities
        assert facilities.count("Simulator") == 1  # no duplicates

    def test_dict_fields_deep_merged(self):
        canonical = [
            {
                "name": "Test RPTO",
                "contact": {"phone": "+91-111"},
            }
        ]
        enrichment = [
            {
                "name": "Test RPTO",
                "source": "enrichment",
                "contact": {"email": "a@b.com"},
            }
        ]
        merged = merge_records(canonical, enrichment)
        contact = merged[0]["contact"]
        assert contact["phone"] == "+91-111"
        assert contact["email"] == "a@b.com"

    def test_canonical_fields_set_is_correct(self):
        expected = {
            "dgca_approval_number", "name", "approval_status",
            "approval_date", "valid_until", "registry", "organization_type",
        }
        assert CANONICAL_FIELDS == expected
