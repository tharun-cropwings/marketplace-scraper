"""Validation & sanity-check for the training pipeline.

Runs a battery of checks on:
  1. Merged RPTO records (shape, completeness, staleness)
  2. Backend ingest payload (contract conformance)
  3. Cross-record consistency (duplicates, canonical coverage)

Usage::

    python -m pipeline.validate_training                              # full validation
    python -m pipeline.validate_training --config configs/training.yaml
    python -m pipeline.validate_training --strict                     # non-zero exit on warnings
    python -m pipeline.validate_training --emit-payload               # also write ingest payload
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from models.backend_contract import (
    CoursePayload,
    IngestBatchPayload,
    TrainingCenterPayload,
)
from pipeline.payload_builder import (
    build_ingest_payload,
    save_ingest_payload,
    transform_course,
    transform_training_center,
)


# ---------------------------------------------------------------------------
# Report structures
# ---------------------------------------------------------------------------

class ValidationReport:
    """Accumulates validation results."""

    def __init__(self) -> None:
        self.errors: list[str] = []
        self.warnings: list[str] = []
        self.info: list[str] = []
        self.stats: dict[str, Any] = {}

    def error(self, msg: str) -> None:
        self.errors.append(msg)

    def warn(self, msg: str) -> None:
        self.warnings.append(msg)

    def note(self, msg: str) -> None:
        self.info.append(msg)

    @property
    def ok(self) -> bool:
        return len(self.errors) == 0

    def print_summary(self) -> None:
        print("\n" + "═" * 60)
        print("  🔍 Training Pipeline — Validation Report")
        print("═" * 60)

        if self.stats:
            print("\n  📊 Stats")
            for k, v in self.stats.items():
                print(f"     {k}: {v}")

        if self.info:
            print(f"\n  ℹ️  Info ({len(self.info)})")
            for msg in self.info:
                print(f"     {msg}")

        if self.warnings:
            print(f"\n  ⚠️  Warnings ({len(self.warnings)})")
            for msg in self.warnings:
                print(f"     {msg}")

        if self.errors:
            print(f"\n  ❌ Errors ({len(self.errors)})")
            for msg in self.errors:
                print(f"     {msg}")

        print("\n" + "─" * 60)
        if self.ok:
            status = "✅ PASS" if not self.warnings else "✅ PASS (with warnings)"
            print(f"  {status}")
        else:
            print(f"  ❌ FAIL — {len(self.errors)} errors")
        print("─" * 60 + "\n")


# ---------------------------------------------------------------------------
# Check: merged records shape & completeness
# ---------------------------------------------------------------------------

REQUIRED_MERGED_FIELDS = {"name", "data_source", "last_scraped_at"}
DESIRED_MERGED_FIELDS = {"city", "state", "address"}

def check_merged_records(records: list[dict[str, Any]], report: ValidationReport) -> None:
    """Validate merged RPTO records for shape and completeness."""

    report.stats["total_merged_records"] = len(records)

    if not records:
        report.error("No merged records found")
        return

    missing_name = 0
    missing_city = 0
    missing_state = 0
    missing_approval = 0
    empty_courses = 0
    empty_facilities = 0
    empty_contact = 0
    stale_count = 0
    states = Counter()
    data_sources = Counter()

    now = datetime.now(timezone.utc)
    stale_threshold = now - timedelta(days=30)

    for rec in records:
        name = rec.get("name", "").strip()
        if not name:
            missing_name += 1
            report.error("Record with empty name found")
            continue

        if not rec.get("dgca_approval_number"):
            missing_approval += 1

        if not rec.get("city"):
            missing_city += 1
        if not rec.get("state"):
            missing_state += 1
        else:
            states[rec["state"]] += 1

        if not rec.get("courses"):
            empty_courses += 1
        if not rec.get("facilities"):
            empty_facilities += 1

        contact = rec.get("contact") or {}
        if not contact.get("phone") and not contact.get("email"):
            empty_contact += 1

        data_sources[rec.get("data_source", "?")] += 1

        scraped_at = rec.get("last_scraped_at")
        if scraped_at:
            try:
                ts = datetime.fromisoformat(str(scraped_at))
                if ts.tzinfo is None:
                    ts = ts.replace(tzinfo=timezone.utc)
                if ts < stale_threshold:
                    stale_count += 1
            except (ValueError, TypeError):
                report.warn(f"Unparseable last_scraped_at for '{name}': {scraped_at}")

    report.stats["records_by_state"] = dict(states.most_common(10))
    report.stats["records_by_source"] = dict(data_sources)
    report.stats["missing_approval_number"] = missing_approval
    report.stats["missing_city"] = missing_city
    report.stats["missing_contact"] = empty_contact
    report.stats["without_courses"] = empty_courses
    report.stats["without_facilities"] = empty_facilities
    report.stats["stale_records"] = stale_count

    if missing_name:
        report.error(f"{missing_name} records have empty names")
    if missing_approval > len(records) * 0.5:
        report.warn(f"{missing_approval}/{len(records)} records missing dgca_approval_number (>50%)")
    if empty_courses > len(records) * 0.8:
        report.warn(f"{empty_courses}/{len(records)} records have no courses (>80%)")
    if stale_count > 0:
        report.warn(f"{stale_count} records are stale (>30 days old)")

    report.note(f"States covered: {len(states)}")
    report.note(f"Records with courses: {len(records) - empty_courses}/{len(records)}")
    report.note(f"Records with facilities: {len(records) - empty_facilities}/{len(records)}")


# ---------------------------------------------------------------------------
# Check: course shapes
# ---------------------------------------------------------------------------

def check_course_shapes(records: list[dict[str, Any]], report: ValidationReport) -> None:
    """Validate course sub-records for backend contract conformance."""

    total_courses = 0
    raw_shape_courses = 0  # courses using old-style 'category'/'duration' keys
    valid_pydantic_courses = 0
    transform_errors = 0

    for rec in records:
        for course_raw in rec.get("courses", []):
            total_courses += 1

            # Detect raw vs Pydantic-serialized shape
            has_old_keys = "category" in course_raw or "duration" in course_raw
            has_new_keys = "dgca_category" in course_raw or "course_type" in course_raw
            if has_old_keys and not has_new_keys:
                raw_shape_courses += 1

            # Try transformation
            try:
                payload = transform_course(course_raw)
                valid_pydantic_courses += 1
            except Exception as exc:
                transform_errors += 1
                report.error(f"Course transform failed for '{course_raw.get('name', '?')}': {exc}")

    report.stats["total_courses"] = total_courses
    report.stats["courses_with_raw_shape"] = raw_shape_courses
    report.stats["courses_transform_ok"] = valid_pydantic_courses
    report.stats["courses_transform_errors"] = transform_errors

    if total_courses == 0:
        report.warn("No courses found across all records")
    if raw_shape_courses > 0:
        report.note(f"{raw_shape_courses}/{total_courses} courses have raw shape (category/duration) — payload_builder handles this")
    if transform_errors:
        report.error(f"{transform_errors} courses failed transformation")
    else:
        report.note(f"All {valid_pydantic_courses} courses transform cleanly to backend shape")


# ---------------------------------------------------------------------------
# Check: backend ingest payload
# ---------------------------------------------------------------------------

def check_ingest_payload(records: list[dict[str, Any]], report: ValidationReport) -> tuple[IngestBatchPayload | None, list[dict[str, Any]]]:
    """Build and validate the full backend ingest payload."""

    payload, quarantined = build_ingest_payload(records)

    report.stats["ingest_payload_centers"] = payload.total_records
    report.stats["ingest_quarantined"] = len(quarantined)

    if quarantined:
        report.error(f"{len(quarantined)} records quarantined during ingest build:")
        for q in quarantined[:5]:
            report.error(f"  - {q['record_name']}: {q['error']}")

    # Validate each center payload
    centers_ok = 0
    for center in payload.training_centers:
        issues = _validate_center_payload(center)
        if issues:
            for issue in issues:
                report.warn(f"Center '{center.official_name}': {issue}")
        else:
            centers_ok += 1

    report.stats["ingest_centers_clean"] = centers_ok
    report.note(f"{centers_ok}/{payload.total_records} centers pass payload validation")

    # Validate JSON serializability
    try:
        payload.model_dump(mode="json")
        report.note("Ingest payload JSON-serializable ✓")
    except Exception as exc:
        report.error(f"Ingest payload is NOT JSON-serializable: {exc}")

    return payload, quarantined


def _validate_center_payload(center: TrainingCenterPayload) -> list[str]:
    """Return issues found in a single center payload."""
    issues = []
    if not center.official_name:
        issues.append("missing official_name")
    if not center.address.city and not center.address.state:
        issues.append("missing both city and state in address")
    if not center.dgca_approval_number:
        issues.append("missing dgca_approval_number")
    # Courses
    for c in center.courses:
        if not c.name:
            issues.append(f"course with empty name")
    return issues


# ---------------------------------------------------------------------------
# Check: cross-record consistency
# ---------------------------------------------------------------------------

def check_cross_record(records: list[dict[str, Any]], report: ValidationReport) -> None:
    """Check for duplicates, orphans, and consistency issues."""

    keys_seen: dict[str, list[str]] = {}
    names_seen: dict[str, int] = {}

    for rec in records:
        name = rec.get("name", "?")
        approval = (rec.get("dgca_approval_number") or "").strip().upper()

        # Duplicate approval numbers
        if approval:
            keys_seen.setdefault(approval, []).append(name)

        # Duplicate names (normalized)
        name_norm = name.strip().lower()
        names_seen[name_norm] = names_seen.get(name_norm, 0) + 1

    dup_approvals = {k: v for k, v in keys_seen.items() if len(v) > 1}
    dup_names = {k: v for k, v in names_seen.items() if v > 1}

    if dup_approvals:
        report.error(f"Duplicate approval numbers: {dict(dup_approvals)}")
    if dup_names:
        report.warn(f"Duplicate names (may be legitimate): {dict(dup_names)}")

    report.stats["unique_approval_numbers"] = len(keys_seen)
    report.stats["unique_names"] = len(names_seen)


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def load_merged_records(config_path: str) -> tuple[list[dict[str, Any]], Path]:
    """Load merged RPTO records from the data directory."""
    from marketplace_scraper.config import get_data_dir, load_config
    config = load_config(config_path)
    data_dir = get_data_dir(config)
    merged_file = data_dir / "merged_rpto.json"

    if not merged_file.exists():
        print(f"  ❌ Merged file not found: {merged_file}")
        print(f"     Run the pipeline first: python -m pipeline.training_pipeline")
        sys.exit(1)

    with open(merged_file, "r", encoding="utf-8") as f:
        data = json.load(f)

    return data.get("records", []), data_dir


def main() -> None:
    parser = argparse.ArgumentParser(description="Validate training pipeline output & backend ingest contract")
    parser.add_argument("--config", "-c", default="configs/training.yaml", help="Config YAML path")
    parser.add_argument("--strict", action="store_true", help="Exit non-zero on warnings too")
    parser.add_argument("--emit-payload", action="store_true", help="Save backend ingest payload to disk")
    parser.add_argument("--verbose", "-v", action="store_true", help="Show detailed per-record output")
    args = parser.parse_args()

    records, data_dir = load_merged_records(args.config)
    report = ValidationReport()

    # Run all checks
    print("\n  1/4  Checking merged record shapes...")
    check_merged_records(records, report)

    print("  2/4  Checking course shapes & transformation...")
    check_course_shapes(records, report)

    print("  3/4  Building & validating backend ingest payload...")
    payload, quarantined = check_ingest_payload(records, report)

    print("  4/4  Checking cross-record consistency...")
    check_cross_record(records, report)

    # Optionally save ingest payload
    if args.emit_payload and payload:
        ingest_path = data_dir / "backend_ingest_payload.json"
        save_ingest_payload(payload, ingest_path)

    # Print report
    report.print_summary()

    # Optionally print verbose per-center dump
    if args.verbose and payload:
        print("\n  📋 Sample backend payload (first center):\n")
        sample = payload.training_centers[0].model_dump(mode="json", exclude_none=True)
        print(json.dumps(sample, indent=2))

    # Exit code
    if not report.ok:
        sys.exit(1)
    if args.strict and report.warnings:
        sys.exit(1)
    sys.exit(0)


if __name__ == "__main__":
    main()
