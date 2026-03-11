# Marketplace Scraper

Config-driven multi-site product scraper framework. Scrape products from WooCommerce, REST APIs, Zoho Commerce, and static sites — all driven by YAML config. No code changes needed to add new sites.

## Features

- **YAML-driven** — add a new site by adding a config block
- **5 built-in scraper types** — WooCommerce API, WooCommerce Sitemap, REST API, Zoho Commerce, Static
- **Pluggable seeders** — seed scraped data into any database
- **Concurrent scraping** — configurable workers per site (ThreadPoolExecutor)
- **Polite scraping** — configurable delays, retry with exponential backoff on 429
- **JSON output** — all scraped data saved locally before any DB operations
- **Category classification** — keyword-based rules with per-site category mapping
- **Brand extraction** — configurable known brands list per site
- **Custom scrapers** — subclass `BaseScraper` for unsupported site types

## Quick Start

```bash
# Clone
git clone https://github.com/tharun-cropwings/marketplace-scraper.git
cd marketplace-scraper

# Setup
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# Scrape
python -m marketplace_scraper --config configs/example.yaml --scrape-only
```

## Configuration

All configuration lives in YAML files. See [docs/CONFIG_REFERENCE.md](docs/CONFIG_REFERENCE.md) for the full schema.

```yaml
project: my-project
data_dir: data/my-project

categories:
  default: General
  keywords:
    - keywords: ["motor", "brushless"]
      category: Motors

sites:
  my-store:
    type: woocommerce_api
    base_url: https://my-store.com
    delay: [1.0, 2.0]
    category_map:
      motors: Motors
```

## Supported Site Types

| Type | Description | Example |
|------|-------------|---------|
| `woocommerce_api` | WooCommerce Store API (`/wp-json/wc/store/v1/products`) | Fast, structured JSON |
| `woocommerce_sitemap` | WooCommerce sitemap + page scraping | Fallback when API unavailable |
| `api` | Generic REST API with list + detail endpoints | Custom APIs (e.g., SVAD) |
| `zoho` | Zoho Commerce (sitemap + HTML scraping) | UAV Marketplace |
| `static` | Products defined in YAML | React SPAs, inquiry-only sites |
| `custom` | Your own scraper subclass | Anything else |

## CLI Reference

```bash
# Scrape all sites
python -m marketplace_scraper --config configs/my-project.yaml

# Scrape only (no DB seed)
python -m marketplace_scraper --config configs/my-project.yaml --scrape-only

# Scrape one site
python -m marketplace_scraper --config configs/my-project.yaml --scrape-only --site my-store

# Seed DB from existing JSON
python -m marketplace_scraper --config configs/my-project.yaml --seed-only

# List configured sites
python -m marketplace_scraper --config configs/my-project.yaml --list-sites
```

## Adding a New Site

Add a block to the `sites:` section of your config — no code changes needed for supported types. See [docs/ADDING_SITES.md](docs/ADDING_SITES.md).

## Adding a New Project

Copy `configs/example.yaml`, customize categories and sites. See [docs/ADDING_PROJECTS.md](docs/ADDING_PROJECTS.md).

## Project Structure

```
marketplace-scraper/
├── marketplace_scraper/        # Main package
│   ├── __init__.py
│   ├── __main__.py
│   ├── base.py                 # BaseScraper ABC + HTTP helpers
│   ├── cli.py                  # CLI entry point
│   ├── config.py               # YAML config loader
│   ├── utils.py                # parse_price, classify_category, brand extraction
│   ├── scrapers/
│   │   ├── woocommerce.py      # WooCommerceApiScraper, WooCommerceSitemapScraper
│   │   ├── api_scraper.py      # ApiScraper (generic REST API)
│   │   ├── zoho_commerce.py    # ZohoCommerceScraper
│   │   └── static_scraper.py   # StaticScraper
│   └── seeders/
│       ├── base_seeder.py      # BaseSeeder ABC
│       └── mssql_seeder.py     # MSSQL seeder (configurable tables)
├── configs/                    # Example configs
│   ├── cropwings.yaml          # Full working config
│   ├── example.yaml            # Minimal example
│   ├── openmarket.yaml         # Stub
│   └── intellibyld.yaml        # Stub
├── docs/                       # Documentation
│   ├── ARCHITECTURE.md
│   ├── ADDING_SITES.md
│   ├── ADDING_PROJECTS.md
│   ├── CUSTOM_SCRAPERS.md
│   ├── CUSTOM_SEEDERS.md
│   └── CONFIG_REFERENCE.md
├── pyproject.toml
├── requirements.txt
└── README.md
```

## Examples

### Scrape a WooCommerce site

```yaml
# config.yaml
project: demo
sites:
  drone-store:
    type: woocommerce_api
    base_url: https://skykart.in
    api_url: https://skykart.in/wp-json/wc/store/v1/products
    delay: [1.0, 2.0]
    known_brands: ["DJI", "Hobbywing", "T-Motor"]
    default_brand: Skykart
```

```bash
python -m marketplace_scraper -c config.yaml --scrape-only --site drone-store
# Output: data/demo/drone-store_products.json
```

### Seed to MSSQL

```yaml
project: my-project
seeder: marketplace_scraper.seeders.mssql_seeder.MssqlSeeder
database:
  server: my-server.database.windows.net
  database: my-db
  user: admin
  password: secret
sites:
  # ...
```

```bash
# Scrape + seed
python -m marketplace_scraper -c config.yaml

# Or seed from existing JSON
python -m marketplace_scraper -c config.yaml --seed-only
```

## Contributing

1. Fork the repo
2. Create a feature branch
3. For new scraper types, add to `marketplace_scraper/scrapers/` and register in `__init__.py`
4. For new seeders, add to `marketplace_scraper/seeders/`
5. Update docs if adding new config options
6. Submit a PR

## License

MIT
