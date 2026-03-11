# Writing Custom Scrapers

For sites that don't fit the built-in types, subclass `BaseScraper`.

## 1. Create your scraper

```python
# my_scrapers/shopify_scraper.py
from marketplace_scraper.base import BaseScraper

class ShopifyScraper(BaseScraper):
    def scrape(self) -> list[dict]:
        # Your custom scraping logic
        products = []
        # Use self.get(), self.soup(), self.classify(), self.brand()
        resp = self.get(f"{self.base_url}/products.json")
        if resp:
            for item in resp.json().get("products", []):
                products.append({
                    "source": self.base_url,
                    "url": f"{self.base_url}/products/{item['handle']}",
                    "name": item["title"],
                    "brand": self.brand(item["title"]),
                    "price": int(float(item["variants"][0]["price"]) * 100),
                    "cw_category": self.classify(item["title"]),
                    "images": [img["src"] for img in item.get("images", [])],
                    "in_stock": item["variants"][0]["available"],
                })
        return products
```

## 2. Reference in config

```yaml
sites:
  my-shopify-store:
    type: custom
    scraper_class: my_scrapers.shopify_scraper.ShopifyScraper
    base_url: https://my-shopify-store.com
    delay: [1.0, 2.0]
```

## Available helpers from BaseScraper

| Method | Description |
|--------|-------------|
| `self.get(url)` | GET with retry, 429 handling, polite delays |
| `self.post(url, json_data)` | POST with retry |
| `self.soup(url)` | GET + BeautifulSoup parse |
| `self.classify(name, desc, cat)` | Category classification |
| `self.brand(name)` | Brand extraction |
| `self.site_config` | Site YAML config dict |
| `self.global_config` | Full YAML config dict |
| `self.category_map` | Site category map |
| `self.delay_range` | Configured delay tuple |
