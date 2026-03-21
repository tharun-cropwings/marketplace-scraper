"""Pipeline step: merge canonical + enrichment data and prepare for backend sync.

Implements the plan's key rules:
  1. DGCA registry is truth. Canonical fields are never overwritten by enrichment.
  2. Enrichment adds courses, fees, facilities, contact, gallery, etc.
  3. Merged records carry ``last_scraped_at`` timestamps for staleness tracking.
  4. Manual admin edits (source: admin) are preserved if they exist.

Usage::

    python -m pipeline.sync_to_backend --config configs/training.yaml [--output merged.json] [--diff]
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from marketplace_scraper.config import get_data_dir, load_config
from pipeline.diff_engine import diff_records, flag_stale_records, load_previous_scrape, print_diff_summary
from pipeline.payload_builder import build_ingest_payload, save_ingest_payload


# ---------------------------------------------------------------------------
# Canonical fields that enrichment must never overwrite
# ---------------------------------------------------------------------------

CANONICAL_FIELDS = frozenset({
    "dgca_approval_number",
    "name",
    "approval_status",
    "approval_date",
    "valid_until",
    "registry",
    "organization_type",
})


def load_rpto_payloads(data_dir: Path) -> list[dict[str, Any]]:
    """Load all training RPTO JSON payloads from the data directory."""
    payloads: list[dict[str, Any]] = []
    for path in sorted(data_dir.glob("*_rpto.json")):
        with open(path, "r", encoding="utf-8") as handle:
            data = json.load(handle)
        payloads.append({"file": str(path), **data})
    return payloads


def _canonical_key(record: dict[str, Any]) -> str:
    """Stable matching key: approval number or normalized name."""
    approval = (record.get("dgca_approval_number") or "").strip().upper()
    if approval:
        return f"approval:{approval}"
    return f"name:{(record.get('name') or '').strip().lower()}"


def _normalize_course_keys(course: dict[str, Any]) -> dict[str, Any]:
    """Normalize course dict keys to match the Pydantic CourseOffering schema.

    Handles legacy/raw keys from earlier scraper versions:
      - 'category' → 'dgca_category' (if not already present)
      - 'duration' → 'duration_text' (if not already present)
    """
    normalized = dict(course)

    # category → dgca_category
    if "category" in normalized and "dgca_category" not in normalized:
        raw_cat = normalized.pop("category", "")
        # Only map if it looks like a DGCA category
        cat_map = {"nano": "nano", "micro": "micro", "small": "small", "medium": "medium", "large": "large"}
        normalized["dgca_category"] = cat_map.get(str(raw_cat).lower().strip())

    # duration → duration_text
    if "duration" in normalized and "duration_text" not in normalized:
        normalized["duration_text"] = normalized.pop("duration", "")

    return normalized


def merge_records(
    canonical_records: list[dict[str, Any]],
    enrichment_records: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Merge enrichment data into canonical records.

    - Canonical fields are never overwritten.
    - Enrichment fields (courses, facilities, contact, etc.) are merged in.
    - If an enrichment record has no matching canonical record, it is skipped
      (per plan rule: if not in DGCA registry, it doesn't exist in our system).
    """
    canonical_by_key: dict[str, dict[str, Any]] = {}
    # Also index by normalized name for fuzzy matching
    canonical_by_name: dict[str, str] = {}

    for rec in canonical_records:
        key = _canonical_key(rec)
        canonical_by_key[key] = dict(rec)  # copy
        name_norm = (rec.get("name") or "").strip().lower()
        if name_norm:
            canonical_by_name[name_norm] = key

    matched_count = 0
    unmatched_enrichments: list[str] = []

    for erec in enrichment_records:
        ekey = _canonical_key(erec)
        ename_norm = (erec.get("name") or "").strip().lower()

        # Try exact key match, then fuzzy name match
        target_key = None
        if ekey in canonical_by_key:
            target_key = ekey
        elif ename_norm in canonical_by_name:
            target_key = canonical_by_name[ename_norm]
        else:
            # Try substring matching for common variations
            for cname, ckey in canonical_by_name.items():
                if ename_norm in cname or cname in ename_norm:
                    target_key = ckey
                    break

        if target_key is None:
            unmatched_enrichments.append(erec.get("name", "?"))
            continue

        matched_count += 1
        canonical = canonical_by_key[target_key]

        # Merge enrichment fields (never overwrite canonical)
        for field, value in erec.items():
            if field in CANONICAL_FIELDS:
                continue
            if field in ("raw", "source", "source_url", "data_source"):
                continue  # metadata stays from canonical

            # For list fields, extend rather than replace
            if isinstance(value, list) and value:
                existing = canonical.get(field, [])
                if isinstance(existing, list):
                    # Deduplicate
                    existing_set = {json.dumps(x, sort_keys=True) if isinstance(x, dict) else str(x) for x in existing}
                    for item in value:
                        item_key = json.dumps(item, sort_keys=True) if isinstance(item, dict) else str(item)
                        if item_key not in existing_set:
                            existing.append(item)
                            existing_set.add(item_key)
                    canonical[field] = existing
                else:
                    canonical[field] = value
            # For dict fields, deep merge
            elif isinstance(value, dict) and value:
                existing = canonical.get(field)
                if isinstance(existing, dict):
                    for k, v in value.items():
                        if v and not existing.get(k):
                            existing[k] = v
                else:
                    canonical[field] = value
            # For scalar fields, fill if empty
            elif value and not canonical.get(field):
                canonical[field] = value

        # Update enrichment timestamp
        canonical["last_enriched_at"] = erec.get("last_scraped_at") or datetime.now(timezone.utc).isoformat()
        canonical["enrichment_sources"] = list(set(
            canonical.get("enrichment_sources", []) + [erec.get("source", "")]
        ))

    if unmatched_enrichments:
        print(f"  ⚠ {len(unmatched_enrichments)} enrichment records had no canonical match:")
        for name in unmatched_enrichments[:5]:
            print(f"    - {name}")

    print(f"  ✅ Merged {matched_count} enrichment records into canonical data")

    # Normalize course keys across all merged records
    merged_list = list(canonical_by_key.values())
    for rec in merged_list:
        if "courses" in rec and isinstance(rec["courses"], list):
            rec["courses"] = [_normalize_course_keys(c) for c in rec["courses"]]

    return merged_list


def build_backend_payload(config_path: str | Path, run_diff: bool = False) -> dict[str, Any]:
    """Build a merged backend-sync payload from scraper outputs.

    1. Load all *_rpto.json files from data_dir
    2. Separate canonical (dgca_registry) from enrichment records
    3. Merge enrichment into canonical
    4. Optionally diff against previous run
    5. Flag stale records
    """
    config = load_config(config_path)
    data_dir = get_data_dir(config)
    payloads = load_rpto_payloads(data_dir)

    canonical_records: list[dict[str, Any]] = []
    enrichment_records: list[dict[str, Any]] = []

    for payload in payloads:
        records = payload.get("records", [])
        data_source = payload.get("data_source", payload.get("scraper", ""))
        if data_source == "dgca_registry" or "dgca" in data_source.lower():
            canonical_records.extend(records)
        else:
            enrichment_records.extend(records)

    print(f"\n  📊 Loaded {len(canonical_records)} canonical + {len(enrichment_records)} enrichment records")

    # Merge
    merged = merge_records(canonical_records, enrichment_records)

    # Flag stale
    merged = flag_stale_records(merged)
    stale_count = sum(1 for r in merged if r.get("_stale"))
    if stale_count:
        print(f"  ⚠ {stale_count} records flagged as stale (>{30} days)")

    # Diff against previous merged output if requested
    diff_result = None
    merged_file = data_dir / "merged_rpto.json"
    if run_diff and merged_file.exists():
        old_records = load_previous_scrape(merged_file)
        diff_result = diff_records(merged, old_records)
        print_diff_summary(diff_result)

    result = {
        "project": config["project"],
        "backend": config.get("backend", {}),
        "data_dir": str(data_dir),
        "merged_at": datetime.now(timezone.utc).isoformat(),
        "total_canonical": len(canonical_records),
        "total_enrichment": len(enrichment_records),
        "total_merged": len(merged),
        "total_stale": stale_count,
        "records": merged,
    }

    if diff_result:
        result["diff_summary"] = {
            "new": len(diff_result["new"]),
            "updated": len(diff_result["updated"]),
            "unchanged": len(diff_result["unchanged"]),
            "stale": len(diff_result["stale"]),
        }

    # Build backend-ready ingest payload
    ingest_payload, quarantined = build_ingest_payload(merged, project=config["project"])
    result["ingest_payload"] = ingest_payload
    result["ingest_quarantined"] = quarantined
    if quarantined:
        print(f"  ⚠ {len(quarantined)} records quarantined during ingest payload build")

    return result


def post_to_backend(
    config: dict[str, Any],
    ingest_payload: Any,
    *,
    dry_run: bool = False,
) -> "SyncResult":
    """POST the ingest payload to the CropWings backend (or stub).

    Uses ``pipeline.backend_client.BackendClient`` which supports:
      - ``stub``:  save to disk only (default, safe for dev)
      - ``api``:   POST to ``/api/training/ingest`` with Bearer auth + retry
      - ``graphql``: reserved for future HotChocolate mutation support

    Configure via ``configs/training.yaml`` → ``backend:`` section, or via env vars:
      - ``CW_BACKEND_API_URL`` — full base URL (e.g. https://cropwings-api.azurewebsites.net)
      - ``CW_SCRAPER_API_KEY`` — Bearer token for auth

    Returns a ``SyncResult`` with success/failure details.
    """
    from pipeline.backend_client import BackendClient

    client = BackendClient.from_config(config, dry_run=dry_run)
    result = client.send(ingest_payload)

    if result.success:
        print(f"  ✅ Backend sync: {result}")
    else:
        print(f"  ❌ Backend sync failed: {result}")

    return result


def main() -> None:
    """CLI entry point for the backend sync pipeline."""
    parser = argparse.ArgumentParser(description="Merge & prepare RPTO data for backend sync")
    parser.add_argument("--config", "-c", required=True, help="Path to training YAML config")
    parser.add_argument("--output", "-o", help="Output file path (default: data_dir/merged_rpto.json)")
    parser.add_argument("--diff", action="store_true", help="Show diff against previous merged output")
    parser.add_argument("--post", action="store_true", help="POST ingest payload to backend (requires backend.mode=api + env vars)")
    parser.add_argument("--dry-run", action="store_true", help="Build & save payload without actually POSTing")
    args = parser.parse_args()

    config = load_config(args.config)
    payload = build_backend_payload(args.config, run_diff=args.diff)

    # Save merged output
    output_path = Path(args.output) if args.output else Path(payload["data_dir"]) / "merged_rpto.json"
    output_path.parent.mkdir(parents=True, exist_ok=True)

    # Save in the standard format
    save_data = {
        "source": "merged",
        "scraper": "sync_pipeline",
        "record_type": "rpto",
        "merged_at": payload["merged_at"],
        "total_records": payload["total_merged"],
        "records": payload["records"],
    }
    output_path.write_text(json.dumps(save_data, indent=2, ensure_ascii=False), encoding="utf-8")

    print(f"\n  💾 Merged payload saved → {output_path}")
    print(f"  📊 {payload['total_merged']} records ({payload['total_canonical']} canonical + {payload['total_enrichment']} enrichment)")

    # Save backend ingest payload
    ingest_payload = payload.get("ingest_payload")
    if ingest_payload:
        ingest_path = Path(payload["data_dir"]) / "backend_ingest_payload.json"
        save_ingest_payload(ingest_payload, ingest_path)

    # POST to backend if requested
    if (args.post or args.dry_run) and ingest_payload:
        post_to_backend(config, ingest_payload, dry_run=args.dry_run)
    elif args.post and not ingest_payload:
        print("  ⚠ No ingest payload to POST — merge may have produced 0 records.")


if __name__ == "__main__":
    main()
