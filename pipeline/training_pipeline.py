"""End-to-end training pipeline runner.

Orchestrates:
  1. Scrape DGCA registry (canonical source)
  2. Scrape RPTO enrichment sites (course/fee/facility data)
  3. Merge enrichment into canonical records
  4. Diff against previous run
  5. Output merged payload for backend sync

Usage::

    python -m pipeline.training_pipeline                            # full run
    python -m pipeline.training_pipeline --registry-only            # just DGCA
    python -m pipeline.training_pipeline --enrichment-only          # just RPTO sites
    python -m pipeline.training_pipeline --merge-only               # just merge existing data
    python -m pipeline.training_pipeline --config configs/training.yaml
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from marketplace_scraper.config import get_data_dir, load_config
from marketplace_scraper.scrapers import get_scraper
from pipeline.sync_to_backend import build_backend_payload


DEFAULT_CONFIG = "configs/training.yaml"


def run_scrape(config: dict, sites: list[str] | None = None) -> dict[str, list]:
    """Run scrapers for specified sites (or all)."""
    data_dir = get_data_dir(config)
    sites_config = config.get("sites", {})
    target_sites = sites or list(sites_config.keys())

    all_results = {}
    for site_name in target_sites:
        if site_name not in sites_config:
            print(f"  ⚠ Unknown site: {site_name}, skipping")
            continue
        site_cfg = sites_config[site_name]
        try:
            scraper = get_scraper(site_name, site_cfg, config)
            products = scraper.run(data_dir)
            all_results[site_name] = products
        except Exception as e:
            print(f"  ❌ Scraper {site_name} failed: {e}")
            all_results[site_name] = []

    return all_results


def main() -> None:
    parser = argparse.ArgumentParser(description="CropWings Training Pipeline — end-to-end RPTO data ingestion")
    parser.add_argument("--config", "-c", default=DEFAULT_CONFIG, help="Training config YAML path")
    parser.add_argument("--registry-only", action="store_true", help="Only scrape DGCA registry")
    parser.add_argument("--enrichment-only", action="store_true", help="Only scrape RPTO enrichment sites")
    parser.add_argument("--merge-only", action="store_true", help="Only merge existing data (no scraping)")
    parser.add_argument("--diff", action="store_true", help="Show diff against previous merged output")
    parser.add_argument("--site", "-s", help="Scrape a specific site only")
    parser.add_argument("--post", action="store_true", help="POST ingest payload to backend after pipeline completes")
    parser.add_argument("--dry-run", action="store_true", help="Build & save payload without POSTing (validates the path)")
    args = parser.parse_args()

    config = load_config(args.config)

    print("\n" + "═" * 60)
    print("  🛩  CropWings Training Pipeline")
    print("═" * 60)

    if not args.merge_only:
        # Determine which sites to scrape
        if args.site:
            sites = [args.site]
        elif args.registry_only:
            sites = ["dgca_registry"]
        elif args.enrichment_only:
            sites_config = config.get("sites", {})
            sites = [s for s in sites_config if s != "dgca_registry"]
        else:
            sites = None  # all

        results = run_scrape(config, sites)

        # Summary
        print("\n" + "─" * 50)
        print("  Scrape Summary")
        print("─" * 50)
        total = 0
        for site_name, products in results.items():
            print(f"  {site_name}: {len(products)} records")
            total += len(products)
        print(f"  TOTAL: {total} records from {len(results)} sites")

    # Merge + sync
    print("\n" + "─" * 50)
    print("  Merge & Sync")
    print("─" * 50)

    import json
    from pipeline.payload_builder import save_ingest_payload

    payload = build_backend_payload(args.config, run_diff=args.diff)

    # Save merged output
    data_dir = get_data_dir(config)
    output_path = data_dir / "merged_rpto.json"
    save_data = {
        "source": "merged",
        "scraper": "training_pipeline",
        "record_type": "rpto",
        "merged_at": payload["merged_at"],
        "total_records": payload["total_merged"],
        "records": payload["records"],
    }
    output_path.write_text(json.dumps(save_data, indent=2, ensure_ascii=False), encoding="utf-8")

    print(f"\n  💾 Merged output → {output_path}")
    print(f"  📊 {payload['total_merged']} merged records")
    if payload.get("total_stale"):
        print(f"  ⚠ {payload['total_stale']} stale records (>30 days)")

    # Save backend ingest payload
    ingest_payload = payload.get("ingest_payload")
    if ingest_payload:
        ingest_path = data_dir / "backend_ingest_payload.json"
        save_ingest_payload(ingest_payload, ingest_path)
        quarantined = payload.get("ingest_quarantined", [])
        if quarantined:
            print(f"  ⚠ {len(quarantined)} records quarantined (see logs)")

    # POST to backend if requested
    if (args.post or args.dry_run) and ingest_payload:
        from pipeline.sync_to_backend import post_to_backend
        print("\n" + "─" * 50)
        print("  Backend Sync")
        print("─" * 50)
        post_to_backend(config, ingest_payload, dry_run=args.dry_run)

    print("\n" + "═" * 60)
    print("  ✅ Pipeline complete")
    print("═" * 60)


if __name__ == "__main__":
    main()
