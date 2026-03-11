# Adding a New Scraping Source

## For Supported Site Types (No Code Required)

### 1. Identify the site type

| Site Type | When to Use |
|-----------|------------|
| `woocommerce_api` | WooCommerce with Store API enabled |
| `woocommerce_sitemap` | WooCommerce without API (scrape pages) |
| `api` | Custom REST API with list/detail endpoints |
| `zoho` | Zoho Commerce sites |
| `static` | React SPAs or sites without scrapeable pages |

### 2. Add a YAML block

Add to the `sites:` section of your config:

```yaml
sites:
  my-new-site:
    type: woocommerce_api
    base_url: https://new-store.com
    api_url: https://new-store.com/wp-json/wc/store/v1/products
    delay: [1.0, 2.0]
    known_brands: ["BrandA", "BrandB"]
    default_brand: New Store
    category_map:
      motors: Motors
      batteries: Battery
    seller:
      firstName: John
      lastName: Doe
      phone: "+911234567890"
      tradeName: New Store
      legalName: New Store Pvt Ltd
      gstin: "XXXXXXXXXXXX"
      regNumber: "XXXXXXXXXXXX"
      address:
        line1: "123 Main St"
        city: Mumbai
        state: Maharashtra
        pincode: "400001"
```

### 3. Test it

```bash
python -m marketplace_scraper --config your-config.yaml --scrape-only --site my-new-site
```

### 4. Check the output

Look at `data/{project}/my-new-site_products.json` to verify products and categories.

## Tips

- **Finding the API**: Try `https://site.com/wp-json/wc/store/v1/products` for WooCommerce sites
- **Sitemap URLs**: Usually `https://site.com/product-sitemap.xml` or `https://site.com/sitemap.xml`
- **Delays**: Start conservative (1-2s), reduce if the site handles it well
- **Category mapping**: Inspect source categories in the JSON output, then add mappings
