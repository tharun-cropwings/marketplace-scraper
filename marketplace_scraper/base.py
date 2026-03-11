"""Base scraper ABC with HTTP helpers, retry logic, and polite delays."""

import json
import random
import time
import requests
from abc import ABC, abstractmethod
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional
from bs4 import BeautifulSoup

from marketplace_scraper.utils import classify_category, extract_brand


USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
)


class BaseScraper(ABC):
    """Base class for all site scrapers."""

    def __init__(self, site_name: str, site_config: dict, global_config: dict):
        self.site_name = site_name
        self.site_config = site_config
        self.global_config = global_config
        self.base_url = site_config.get("base_url", "")
        self.delay_range = tuple(site_config.get("delay", [0.3, 0.5]))
        self.max_workers = site_config.get("workers", 1)
        self.category_map = site_config.get("category_map", {})
        self.known_brands = site_config.get("known_brands", [])
        self.default_brand = site_config.get("default_brand", "Generic")

        # Categories config from global
        self.categories_config = global_config.get("categories", {})
        self.category_keywords = self.categories_config.get("keywords", [])
        self.default_category = self.categories_config.get("default", "Uncategorized")

        self.session = requests.Session()
        self.session.headers.update({"User-Agent": USER_AGENT})
        self._request_count = 0

    def get(self, url: str, timeout: int = 20, retries: int = 3) -> Optional[requests.Response]:
        """GET with polite delay, retry on 429, and error handling."""
        if self._request_count > 0:
            time.sleep(random.uniform(*self.delay_range))
        self._request_count += 1

        for attempt in range(retries):
            try:
                resp = self.session.get(url, timeout=timeout)
                if resp.status_code == 429:
                    wait = (attempt + 1) * 3 + random.uniform(1, 3)
                    print(f"    429 rate limited, waiting {wait:.0f}s (attempt {attempt + 1}/{retries})")
                    time.sleep(wait)
                    continue
                resp.raise_for_status()
                return resp
            except requests.RequestException as e:
                if attempt < retries - 1:
                    time.sleep((attempt + 1) * 2)
                    continue
                print(f"    WARN: Failed {url}: {e}")
                return None
        return None

    def post(self, url: str, json_data: dict = None, timeout: int = 15,
             retries: int = 3) -> Optional[requests.Response]:
        """POST with retry logic."""
        if self._request_count > 0:
            time.sleep(random.uniform(*self.delay_range))
        self._request_count += 1

        for attempt in range(retries):
            try:
                resp = self.session.post(
                    url, json=json_data, timeout=timeout,
                    headers={"Content-Type": "application/json"}
                )
                if resp.status_code == 429:
                    wait = (attempt + 1) * 3 + random.uniform(1, 3)
                    print(f"    429 rate limited, waiting {wait:.0f}s (attempt {attempt + 1}/{retries})")
                    time.sleep(wait)
                    continue
                resp.raise_for_status()
                return resp
            except requests.RequestException as e:
                if attempt < retries - 1:
                    time.sleep((attempt + 1) * 2)
                    continue
                print(f"    WARN: POST failed {url}: {e}")
                return None
        return None

    def soup(self, url: str, parser: str = "lxml") -> Optional[BeautifulSoup]:
        """GET and parse as BeautifulSoup."""
        resp = self.get(url)
        if resp:
            return BeautifulSoup(resp.text, parser)
        return None

    def classify(self, name: str, description: str = "", source_category: str = "") -> str:
        """Classify product using site category_map first, then global keywords."""
        # Try site-specific category map first
        if source_category and self.category_map:
            norm = source_category.strip().lower()
            for key, cw_cat in self.category_map.items():
                if key.lower() in norm:
                    return cw_cat

        # Fall back to global keyword classification
        return classify_category(
            name, description, source_category,
            self.category_keywords, self.default_category
        )

    def brand(self, name: str) -> str:
        """Extract brand from product name."""
        return extract_brand(name, self.known_brands, self.default_brand)

    @abstractmethod
    def scrape(self) -> list[dict]:
        """Scrape all products. Returns list of product dicts."""
        ...

    def save(self, products: list[dict], data_dir: Path):
        """Save products to JSON file."""
        filepath = data_dir / f"{self.site_name}_products.json"
        with open(filepath, "w", encoding="utf-8") as f:
            json.dump({
                "source": self.base_url,
                "scraper": self.site_name,
                "scraped_at": datetime.now(timezone.utc).isoformat(),
                "total_products": len(products),
                "products": products,
            }, f, indent=2, ensure_ascii=False)
        print(f"  💾 Saved {len(products)} products → {filepath}")

    def run(self, data_dir: Path) -> list[dict]:
        """Scrape and save."""
        print(f"\n{'═' * 60}")
        print(f"  SCRAPING: {self.site_name} ({self.base_url})")
        print(f"{'═' * 60}")
        products = self.scrape()
        self.save(products, data_dir)
        return products
