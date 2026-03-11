"""Generic REST API scraper with configurable endpoints and field mapping."""

import re
import time
import random
from typing import Optional

from marketplace_scraper.base import BaseScraper
from marketplace_scraper.utils import parse_price


class ApiScraper(BaseScraper):
    """
    Generic REST API scraper.
    Supports configurable list + detail endpoints with field mapping.
    Generalized from the SVAD scraper pattern.
    """

    def scrape(self) -> list[dict]:
        endpoints = self.site_config.get("api_endpoints", {})
        list_url = endpoints.get("list", "")
        detail_url = endpoints.get("detail", "")
        detail_method = endpoints.get("detail_method", "POST")
        detail_id_field = endpoints.get("detail_id_field", "id")
        field_map = self.site_config.get("field_map", {})

        if not list_url:
            print("  ERROR: No list endpoint configured")
            return []

        # Step 1: Get all products from list API
        listing = self._api_list(list_url)
        print(f"  Found {len(listing)} products via API")

        # Step 2: Get detail for each product (if detail endpoint configured)
        products = []
        for i, item in enumerate(listing):
            name_field = field_map.get("name", "productname")
            name = item.get(name_field, "").strip()
            print(f"  [{i + 1}/{len(listing)}] {name[:50]}")
            product = self._parse_item(item, field_map)
            if detail_url:
                product = self._enrich_with_detail(product, item, detail_url,
                                                    detail_method, detail_id_field, field_map)
            if product and product.get("name"):
                products.append(product)

        return products

    def _api_list(self, url: str) -> list[dict]:
        """GET list endpoint — returns list of products."""
        resp = self.get(url)
        if resp:
            try:
                data = resp.json()
                if isinstance(data, list):
                    return data
                if isinstance(data, dict):
                    # Try common response wrappers
                    for key in ("products", "data", "items", "results"):
                        if key in data and isinstance(data[key], list):
                            return data[key]
            except Exception:
                pass
        return []

    def _parse_item(self, item: dict, field_map: dict) -> dict:
        """Parse a product from listing data using field mapping."""
        name_field = field_map.get("name", "productname")
        price_field = field_map.get("price", "price")
        image_field = field_map.get("image", "full_image")
        category_field = field_map.get("category", "category")
        id_field = field_map.get("id", "productID")
        old_price_field = field_map.get("old_price", "oldprice")
        discount_field = field_map.get("discount", "discount")

        name = item.get(name_field, "").strip()
        raw_cat = item.get(category_field, "").strip()
        norm_cat = re.sub(r"\s+", " ", raw_cat).strip().upper()

        product = {
            "source": self.base_url.replace("https://", "").replace("http://", ""),
            "url": self._build_product_url(item, field_map),
            "name": name,
            "brand": self.brand(name),
            "price": parse_price(item.get(price_field, "0")),
            "source_category": raw_cat,
            "cw_category": self.classify(name, "", raw_cat),
            "images": [],
            "in_stock": True,
        }

        # Image from listing
        img = item.get(image_field, "")
        if img:
            product["images"].append(img)

        # MRP / discount
        old_price = parse_price(item.get(old_price_field, "0"))
        if old_price > product["price"]:
            product["mrp"] = old_price
            product["discount_pct"] = round((1 - product["price"] / old_price) * 100)

        disc_str = item.get(discount_field, "")
        if disc_str and not product.get("discount_pct"):
            disc_val = parse_price(str(disc_str).strip())
            if disc_val > 0:
                product["discount_pct"] = disc_val

        return product

    def _build_product_url(self, item: dict, field_map: dict) -> str:
        """Build product URL from template or item data."""
        url_template = self.site_config.get("product_url_template", "")
        if url_template:
            name_field = field_map.get("name", "productname")
            id_field = field_map.get("id", "productID")
            return url_template.format(
                base_url=self.base_url,
                name=item.get(name_field, "").lower().replace(" ", "-"),
                id=item.get(id_field, 0),
            )
        return self.base_url

    def _enrich_with_detail(self, product: dict, item: dict, detail_url: str,
                             method: str, id_field: str, field_map: dict) -> dict:
        """Enrich product with data from detail API."""
        pid = item.get(field_map.get("id", "productID"), 0)

        try:
            time.sleep(random.uniform(0.1, 0.3))
            if method.upper() == "POST":
                resp = self.session.post(
                    detail_url, json={id_field: pid}, timeout=15,
                    headers={"Content-Type": "application/json"}
                )
            else:
                resp = self.session.get(f"{detail_url}/{pid}", timeout=15)

            if resp and resp.status_code == 200:
                detail = resp.json()
                if isinstance(detail, list) and detail:
                    detail = detail[0]
                if isinstance(detail, dict):
                    self._apply_detail_fields(product, detail)
        except Exception as e:
            print(f"    WARN: Detail API failed for {pid}: {e}")

        return product

    def _apply_detail_fields(self, product: dict, detail: dict):
        """Apply detail fields to product."""
        detail_fields = self.site_config.get("detail_fields", {
            "description": "description",
            "model": "model",
            "weight": "weight",
            "color": "color",
            "status": "status",
            "features": "features",
            "specifications": "Specifications",
            "whats_in_box": "box",
            "dimensions": "dimentations",
            "image": "image",
            "sku": "new_productID",
        })

        for product_key, detail_key in detail_fields.items():
            val = detail.get(detail_key, "")
            if not val:
                # Try lowercase variant
                val = detail.get(detail_key.lower(), "")
            if not val:
                continue

            val = str(val).strip()

            if product_key == "description":
                product["description"] = val[:500]
            elif product_key == "status":
                product["in_stock"] = val.upper() == "IN STOCK"
            elif product_key == "features":
                features = [f.strip() for f in val.replace("#", "\n").split("\n")
                           if f.strip() and len(f.strip()) > 5]
                product["features"] = features[:10]
            elif product_key == "specifications":
                specs = [s.strip() for s in val.replace("#", "\n").split("\n")
                        if s.strip() and len(s.strip()) > 5]
                product["specifications"] = specs[:10]
            elif product_key == "whats_in_box":
                box_items = [b.strip() for b in val.split("\n") if b.strip()]
                product["whats_in_box"] = box_items
            elif product_key == "image":
                if val not in product.get("images", []):
                    product.setdefault("images", []).insert(0, val)
            else:
                product[product_key] = val
