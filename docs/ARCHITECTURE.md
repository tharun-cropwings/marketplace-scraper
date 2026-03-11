# Architecture

## System Design

```
┌─────────────┐     ┌──────────────┐     ┌─────────────┐
│  YAML Config │────▶│  CLI Engine   │────▶│  JSON Output │
└─────────────┘     └──────┬───────┘     └─────────────┘
                           │
                    ┌──────┴───────┐
                    │              │
              ┌─────▼────┐  ┌─────▼────┐
              │ Scrapers  │  │  Seeder   │
              └─────┬────┘  └──────────┘
                    │
        ┌───────────┼───────────┐───────────┐
        ▼           ▼           ▼           ▼
  WooCommerce   REST API    Zoho       Static
  (API/Sitemap)             Commerce
```

## Class Hierarchy

```
BaseScraper (ABC)
├── WooCommerceApiScraper      # /wp-json/wc/store/v1/products
├── WooCommerceSitemapScraper  # product-sitemap.xml + page scraping
├── ApiScraper                 # Generic REST API (list + detail endpoints)
├── ZohoCommerceScraper        # sitemap.xml + Zoho product pages
└── StaticScraper              # Products defined in YAML config

BaseSeeder (ABC)
└── MssqlSeeder                # MSSQL with configurable table names
```

## Data Flow

1. **Config Loading**: YAML config → validated dict
2. **Scraping**: For each site, instantiate the correct scraper based on `type`
3. **Product Normalization**: Each scraper returns `list[dict]` with standard fields
4. **JSON Output**: Products saved to `data/{project}/{site}_products.json`
5. **DB Seeding** (optional): Seeder reads products and inserts into database

## Standard Product Dict

Every scraper returns products with these fields:

| Field | Type | Required | Description |
|-------|------|----------|-------------|
| `source` | str | ✅ | Source domain |
| `url` | str | ✅ | Product page URL |
| `name` | str | ✅ | Product name |
| `brand` | str | ✅ | Brand name |
| `price` | int | ❌ | Price in smallest currency unit |
| `mrp` | int | ❌ | Original/MRP price |
| `discount_pct` | int | ❌ | Discount percentage |
| `cw_category` | str | ✅ | Mapped category name |
| `source_category` | str | ❌ | Original category from source |
| `description` | str | ❌ | Product description (max 500 chars) |
| `images` | list[str] | ✅ | Image URLs |
| `in_stock` | bool | ✅ | Stock availability |
| `lead_based` | bool | ❌ | Inquiry-only product |
| `sku` | str | ❌ | SKU/product code |
| `features` | list[str] | ❌ | Feature list |
| `specifications` | list[str] | ❌ | Spec list |

## Concurrency

- Each site can configure `workers` for concurrent page scraping
- `ThreadPoolExecutor` is used for I/O-bound HTTP requests
- Polite delays are applied per-request, not per-worker
