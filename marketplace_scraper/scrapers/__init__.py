"""Scraper registry — maps type strings to scraper classes."""

from marketplace_scraper.scrapers.woocommerce import WooCommerceApiScraper, WooCommerceSitemapScraper
from marketplace_scraper.scrapers.api_scraper import ApiScraper
from marketplace_scraper.scrapers.zoho_commerce import ZohoCommerceScraper
from marketplace_scraper.scrapers.static_scraper import StaticScraper
from marketplace_scraper.scrapers.member_directory import MemberDirectoryApiScraper, PlaywrightScraper

SCRAPER_REGISTRY = {
    "woocommerce_api": WooCommerceApiScraper,
    "woocommerce_sitemap": WooCommerceSitemapScraper,
    "api": ApiScraper,
    "zoho": ZohoCommerceScraper,
    "static": StaticScraper,
    "member_directory_api": MemberDirectoryApiScraper,
    "playwright": PlaywrightScraper,
}


def get_scraper(site_name: str, site_config: dict, global_config: dict):
    """Instantiate the right scraper based on site type."""
    site_type = site_config.get("type", "")
    if site_type == "custom":
        # Import custom scraper class from config
        import importlib
        module_path, class_name = site_config["scraper_class"].rsplit(".", 1)
        mod = importlib.import_module(module_path)
        cls = getattr(mod, class_name)
        return cls(site_name, site_config, global_config)

    cls = SCRAPER_REGISTRY.get(site_type)
    if not cls:
        raise ValueError(f"Unknown scraper type: {site_type}")
    return cls(site_name, site_config, global_config)
