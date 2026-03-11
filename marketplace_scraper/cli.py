"""CLI entry point for marketplace-scraper."""

import argparse
import importlib
import json
import sys
from pathlib import Path

from marketplace_scraper.config import load_config, get_data_dir, ConfigError
from marketplace_scraper.scrapers import get_scraper


def load_seeder(config: dict):
    """Dynamically load the seeder class from config."""
    seeder_path = config.get("seeder", "")
    if not seeder_path:
        return None

    module_path, class_name = seeder_path.rsplit(".", 1)
    mod = importlib.import_module(module_path)
    cls = getattr(mod, class_name)
    return cls(config)


def load_existing_json(data_dir: Path, site_name: str) -> list[dict]:
    """Load previously scraped JSON file."""
    filepath = data_dir / f"{site_name}_products.json"
    if filepath.exists():
        with open(filepath, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data.get("products", [])
    return []


def main():
    parser = argparse.ArgumentParser(
        prog="marketplace-scraper",
        description="Config-driven multi-site product scraper framework",
    )
    parser.add_argument("--config", "-c", required=True, help="Path to YAML config file")
    parser.add_argument("--scrape-only", action="store_true", help="Only scrape, don't seed DB")
    parser.add_argument("--seed-only", action="store_true", help="Only seed DB from existing JSON")
    parser.add_argument("--site", "-s", help="Scrape a specific site only")
    parser.add_argument("--list-sites", action="store_true", help="List configured sites and exit")

    args = parser.parse_args()

    try:
        config = load_config(args.config)
    except ConfigError as e:
        print(f"Config error: {e}")
        sys.exit(1)

    data_dir = get_data_dir(config)
    sites_config = config.get("sites", {})

    if args.list_sites:
        print(f"Project: {config['project']}")
        print(f"Sites:")
        for name, cfg in sites_config.items():
            print(f"  {name}: type={cfg['type']}, url={cfg.get('base_url', 'N/A')}")
        return

    # Determine which sites to process
    if args.site:
        if args.site not in sites_config:
            print(f"Unknown site: {args.site}")
            print(f"Available: {', '.join(sites_config.keys())}")
            sys.exit(1)
        site_names = [args.site]
    else:
        site_names = list(sites_config.keys())

    all_products = {}

    if args.seed_only:
        print("\n══ Loading from existing JSON files ══")
        for site_name in site_names:
            products = load_existing_json(data_dir, site_name)
            if products:
                all_products[site_name] = products
                print(f"  {site_name}: {len(products)} products loaded")
            else:
                print(f"  {site_name}: no JSON file found, skipping")
    else:
        # Scrape
        for site_name in site_names:
            site_cfg = sites_config[site_name]
            scraper = get_scraper(site_name, site_cfg, config)
            products = scraper.run(data_dir)
            all_products[site_name] = products

    # Print summary
    print("\n" + "═" * 60)
    print("  SCRAPING SUMMARY")
    print("═" * 60)
    total = 0
    for site_name, products in all_products.items():
        cats = {}
        for p in products:
            cat = p.get("cw_category", "Unknown")
            cats[cat] = cats.get(cat, 0) + 1
        print(f"\n  {site_name}: {len(products)} products")
        for cat, count in sorted(cats.items(), key=lambda x: -x[1]):
            print(f"    {cat}: {count}")
        total += len(products)
    print(f"\n  TOTAL: {total} products across {len(all_products)} sites")

    # Seed DB
    if not args.scrape_only and all_products:
        seeder = load_seeder(config)
        if seeder:
            seeder.seed(all_products)
        else:
            print("\n  No seeder configured, skipping DB seed.")

    print("\n" + "═" * 60)
    print("  DONE")
    print("═" * 60)


if __name__ == "__main__":
    main()
