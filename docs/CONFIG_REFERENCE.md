# Config Reference

Full YAML config schema reference.

## Top-Level Fields

| Field | Type | Required | Description |
|-------|------|----------|-------------|
| `project` | string | ✅ | Project name (used for data directory) |
| `data_dir` | string | ❌ | Output directory (default: `data/{project}`) |
| `seeder` | string | ❌ | Python path to seeder class |
| `database` | object | ❌ | Database connection config |
| `categories` | object | ❌ | Category classification rules |
| `lead_based_categories` | list | ❌ | Categories treated as lead-based |
| `parent_categories` | object | ❌ | Parent category mapping |
| `tables` | object | ❌ | Custom table names for MSSQL seeder |
| `sites` | object | ✅ | Site configurations |

## `database`

```yaml
database:
  server: host.database.windows.net
  database: my-database
  user: admin
  password: secret
  port: 1433          # default: 1433
  tds_version: "7.3"  # default: "7.3"
```

## `categories`

```yaml
categories:
  default: Uncategorized  # fallback category
  keywords:
    - keywords: ["keyword1", "keyword2"]
      category: Category Name
    # Order matters — first match wins
```

## `sites.{name}` — Common Fields

| Field | Type | Default | Description |
|-------|------|---------|-------------|
| `type` | string | — | `woocommerce_api`, `woocommerce_sitemap`, `api`, `zoho`, `static`, `custom` |
| `base_url` | string | — | Site base URL |
| `delay` | [float, float] | [0.3, 0.5] | Random delay range between requests (seconds) |
| `workers` | int | 1 | Concurrent workers for page scraping |
| `known_brands` | list[str] | [] | Brand names to extract from product names |
| `default_brand` | string | "Generic" | Fallback brand |
| `category_map` | object | {} | Source category → target category mapping |
| `seller` | object | — | Seller info for DB seeding |

## `sites.{name}` — Type-Specific Fields

### `woocommerce_api`

| Field | Default | Description |
|-------|---------|-------------|
| `api_url` | `{base_url}/wp-json/wc/store/v1/products` | WC Store API URL |
| `skip_categories` | [] | Category names to skip during mapping |

### `woocommerce_sitemap`

| Field | Default | Description |
|-------|---------|-------------|
| `sitemap_url` | `{base_url}/product-sitemap.xml` | Sitemap URL |
| `sitemap_url_filter` | None | Only include URLs containing this string |

### `api`

| Field | Description |
|-------|-------------|
| `api_endpoints.list` | GET endpoint returning product list |
| `api_endpoints.detail` | Detail endpoint (POST or GET) |
| `api_endpoints.detail_method` | `POST` or `GET` (default: POST) |
| `api_endpoints.detail_id_field` | ID field name for detail request |
| `field_map` | Maps standard fields to API field names |
| `product_url_template` | URL template: `{base_url}/store/{name}/{id}` |
| `detail_fields` | Maps product fields to detail API response fields |

### `zoho`

| Field | Default | Description |
|-------|---------|-------------|
| `sitemap_url` | `{base_url}/sitemap.xml` | Sitemap URL |
| `product_path` | `/products/` | URL path segment for product pages |
| `selectors.price` | `.theme-product-price` | CSS selector for price |
| `selectors.mrp` | `.theme-product-old-price` | CSS selector for MRP |

### `static`

| Field | Description |
|-------|-------------|
| `lead_based` | Mark all products as inquiry-only |
| `products` | List of product dicts with `name`, `brand`, `category`, `description` |

### `custom`

| Field | Description |
|-------|-------------|
| `scraper_class` | Python import path to custom scraper class |

## `seller`

```yaml
seller:
  firstName: John
  lastName: Doe
  phone: "+911234567890"
  tradeName: My Store
  legalName: My Store Pvt Ltd
  gstin: XXXXXXXXXXXX
  regNumber: XXXXXXXXXXXX
  address:
    line1: "123 Main St"
    city: Mumbai
    state: Maharashtra
    pincode: "400001"
```
