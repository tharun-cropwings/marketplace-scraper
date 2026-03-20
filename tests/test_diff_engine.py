"""Unit tests for pipeline.diff_engine — change detection between scrape runs."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from pipeline.diff_engine import (
    diff_records,
    flag_stale_records,
)


class TestDiffRecords:
    def test_all_new(self):
        new = [{"name": "A"}, {"name": "B"}]
        old = []
        result = diff_records(new, old)
        assert len(result["new"]) == 2
        assert len(result["updated"]) == 0
        assert len(result["unchanged"]) == 0
        assert len(result["stale"]) == 0

    def test_all_unchanged(self):
        records = [
            {"name": "A", "city": "Hyderabad"},
            {"name": "B", "city": "Mumbai"},
        ]
        result = diff_records(records, records)
        assert len(result["unchanged"]) == 2
        assert len(result["new"]) == 0

    def test_updated_detected(self):
        old = [{"name": "A", "city": "Hyderabad"}]
        new = [{"name": "A", "city": "Mumbai"}]
        result = diff_records(new, old)
        assert len(result["updated"]) == 1
        assert "_diff" in result["updated"][0]
        assert "city" in result["updated"][0]["_diff"]

    def test_stale_detected(self):
        old = [{"name": "A"}, {"name": "B"}]
        new = [{"name": "A"}]
        result = diff_records(new, old)
        assert len(result["stale"]) == 1
        assert result["stale"][0]["name"] == "B"

    def test_match_by_approval_number(self):
        old = [{"dgca_approval_number": "RPTO-001", "name": "Old Name", "city": "X"}]
        new = [{"dgca_approval_number": "RPTO-001", "name": "Old Name", "city": "Y"}]
        result = diff_records(new, old)
        assert len(result["updated"]) == 1

    def test_metadata_fields_ignored(self):
        old = [{"name": "A", "last_scraped_at": "2026-01-01T00:00:00Z"}]
        new = [{"name": "A", "last_scraped_at": "2026-03-21T00:00:00Z"}]
        result = diff_records(new, old)
        assert len(result["unchanged"]) == 1


class TestFlagStale:
    def test_recent_not_flagged(self):
        now = datetime.now(timezone.utc)
        records = [{"name": "A", "last_scraped_at": now.isoformat()}]
        flagged = flag_stale_records(records)
        assert not flagged[0].get("_stale")

    def test_old_flagged(self):
        old_ts = (datetime.now(timezone.utc) - timedelta(days=45)).isoformat()
        records = [{"name": "A", "last_scraped_at": old_ts}]
        flagged = flag_stale_records(records)
        assert flagged[0]["_stale"] is True
        assert flagged[0]["_days_since_scrape"] >= 44

    def test_no_timestamp_not_flagged(self):
        records = [{"name": "A"}]
        flagged = flag_stale_records(records)
        assert not flagged[0].get("_stale")
