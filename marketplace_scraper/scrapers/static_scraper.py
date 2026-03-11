"""Static scraper — products defined in config, for React SPAs or sites without scrapeable pages."""

from marketplace_scraper.base import BaseScraper


class StaticScraper(BaseScraper):
    """
    Static product scraper.
    Products are defined directly in the YAML config.
    Used for React SPAs or sites without individual product pages.
    """

    def scrape(self) -> list[dict]:
        config_products = self.site_config.get("products", [])
        lead_based = self.site_config.get("lead_based", False)
        source = self.base_url.replace("https://", "").replace("http://", "")

        products = []
        for p in config_products:
            product = {
                "source": source,
                "url": p.get("url", self.base_url),
                "name": p.get("name", ""),
                "brand": p.get("brand", self.default_brand),
                "cw_category": p.get("category", self.default_category),
                "description": p.get("description", ""),
                "images": p.get("images", []),
                "in_stock": p.get("in_stock", True),
            }
            if lead_based:
                product["lead_based"] = True
            if p.get("price"):
                product["price"] = p["price"]
            products.append(product)

        print(f"  Extracted {len(products)} products from config" +
              (" (LeadBased)" if lead_based else ""))
        return products
