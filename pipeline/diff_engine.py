"""Diff engine for detecting changes between RPTO scrape runs.

Compares a new scrape against the last saved output and returns:
  - new records (not seen before)
  - updated records (canonical key exists but fields changed)
  - unchanged records (identical to last run)
  - stale records (existed in previous run but not in new scrape)

Staleness is flagged when ``last_scraped_at`` is >30 days old.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

STALE_THRESHOLD_DAYS = 30


def _canonical_key(record: dict[str, Any]) -> str:
    """Derive a stable matching key from a record.

    Prefers ``dgca_approval_number``; falls back to normalized name.
    """
    approval = (record.get("dgca_approval_number") or "").strip().upper()
    if approval:
        return f"approval:{approval}"
    name = (record.get("name") or "").strip().lower()
    return f"name:{name}"


def _shallow_diff(old: dict[str, Any], new: dict[str, Any]) -> dict[str, Any]:
    """Return a dict of fields that differ between old and new.

    Skips metadata fields (raw, last_scraped_at, source, source_url) since
    those are expected to change every run.
    """
    skip_keys = {"raw", "last_scraped_at", "source", "source_url", "data_source"}
    changes: dict[str, Any] = {}
    all_keys = set(old.keys()) | set(new.keys())
    for key in all_keys:
        if key in skip_keys:
            continue
        old_val = old.get(key)
        new_val = new.get(key)
        if old_val != new_val:
            changes[key] = {"old": old_val, "new": new_val}
    return changes


def diff_records(
    new_records: list[dict[str, Any]],
    old_records: list[dict[str, Any]],
) -> dict[str, list[dict[str, Any]]]:
    """Compare new scrape against previous scrape.

    Returns::

        {
            "new": [...],       # records not in old
            "updated": [...],   # records with changed fields
            "unchanged": [...], # identical records
            "stale": [...],     # in old but not in new
        }
    """
    old_by_key: dict[str, dict[str, Any]] = {}
    for rec in old_records:
        key = _canonical_key(rec)
        old_by_key[key] = rec

    new_by_key: dict[str, dict[str, Any]] = {}
    result: dict[str, list[dict[str, Any]]] = {
        "new": [],
        "updated": [],
        "unchanged": [],
        "stale": [],
    }

    for rec in new_records:
        key = _canonical_key(rec)
        new_by_key[key] = rec

        if key not in old_by_key:
            result["new"].append(rec)
        else:
            changes = _shallow_diff(old_by_key[key], rec)
            if changes:
                rec_with_diff = {**rec, "_diff": changes}
                result["updated"].append(rec_with_diff)
            else:
                result["unchanged"].append(rec)

    # Stale = in old but missing from new
    for key, rec in old_by_key.items():
        if key not in new_by_key:
            result["stale"].append(rec)

    return result


def flag_stale_records(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Add ``_stale: true`` flag to records whose ``last_scraped_at`` is old."""
    threshold = datetime.now(timezone.utc) - timedelta(days=STALE_THRESHOLD_DAYS)
    flagged = []
    for rec in records:
        scraped_at_str = rec.get("last_scraped_at")
        if scraped_at_str:
            try:
                scraped_at = datetime.fromisoformat(scraped_at_str)
                if scraped_at.tzinfo is None:
                    scraped_at = scraped_at.replace(tzinfo=timezone.utc)
                if scraped_at < threshold:
                    rec = {**rec, "_stale": True, "_days_since_scrape": (datetime.now(timezone.utc) - scraped_at).days}
            except (ValueError, TypeError):
                pass
        flagged.append(rec)
    return flagged


def load_previous_scrape(filepath: Path) -> list[dict[str, Any]]:
    """Load records from a previous scrape JSON file."""
    if not filepath.exists():
        return []
    with open(filepath, "r", encoding="utf-8") as f:
        data = json.load(f)
    return data.get("records", [])


def diff_from_files(
    new_file: Path, old_file: Path
) -> dict[str, list[dict[str, Any]]]:
    """Convenience: diff two scrape output JSON files."""
    new_records = load_previous_scrape(new_file)
    old_records = load_previous_scrape(old_file)
    return diff_records(new_records, old_records)


def print_diff_summary(diff_result: dict[str, list[dict[str, Any]]]) -> None:
    """Print a human-readable summary of a diff result."""
    print(f"\n{'─' * 50}")
    print(f"  Diff Summary")
    print(f"{'─' * 50}")
    print(f"  New:       {len(diff_result['new'])}")
    print(f"  Updated:   {len(diff_result['updated'])}")
    print(f"  Unchanged: {len(diff_result['unchanged'])}")
    print(f"  Stale:     {len(diff_result['stale'])}")
    print(f"{'─' * 50}")

    for rec in diff_result["updated"]:
        name = rec.get("name", "?")
        changes = rec.get("_diff", {})
        changed_fields = ", ".join(changes.keys())
        print(f"  ↻ {name}: changed [{changed_fields}]")

    for rec in diff_result["new"]:
        print(f"  ✚ {rec.get('name', '?')}")

    for rec in diff_result["stale"]:
        print(f"  ⚠ STALE: {rec.get('name', '?')}")
