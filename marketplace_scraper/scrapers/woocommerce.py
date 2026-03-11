"""WooCommerce scrapers — API mode and Sitemap+scrape mode."""

import re
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Optional
from bs4 import BeautifulSoup

from marketplace_scraper.base import BaseScraper
from marketplace_scraper.utils import parse_price


class WooCommerceApiScraper(BaseScraper):
    """
    WooCommerce Store API scraper.
    Uses /wp-json/wc/store/v1/products for structured JSON (no page scraping needed).
    """

    def scrape(self) -> list[dict]:
        api_url = self.site_config.get("api_url", f"{self.base_url}/wp-json/wc/store/v1/products")
        all_api_products = []
        page = 1

        while True:
            print(f"  Fetching API page {page}...")
            resp = self.get(f"{api_url}?per_page=100&page={page}")
            if not resp:
                break
            try:
                data = resp.json()
            except Exception:
                break
            if not data:
                break
            all_api_products.extend(data)
            total_pages = int(resp.headers.get("X-WP-TotalPages", 1))
            if page >= total_pages:
                break
            page += 1

        print(f"  Got {len(all_api_products)} products from API")

        products = []
        for i, item in enumerate(all_api_products):
            product = self._parse_api_product(item)
            if product and product.get("name"):
                products.append(product)
            if (i + 1) % 50 == 0:
                print(f"  Parsed {i + 1}/{len(all_api_products)}")

        print(f"  Parsed {len(products)} valid products")
        return products

    def _parse_api_product(self, item: dict) -> Optional[dict]:
        """Convert a WC Store API product object to our format."""
        name = item.get("name", "").strip()
        if not name:
            return None

        product = {
            "source": self.base_url.replace("https://", "").replace("http://", ""),
            "url": item.get("permalink", self.base_url),
            "name": name,
            "sku": item.get("sku", ""),
            "in_stock": item.get("is_in_stock", False),
        }

        # Prices (WC Store API returns string values)
        prices = item.get("prices", {})
        price = int(prices.get("price", "0") or "0")
        regular = int(prices.get("regular_price", "0") or "0")

        if regular > price and price > 0:
            product["mrp"] = regular
            product["price"] = price
            product["discount_pct"] = round((1 - price / regular) * 100)
        elif price > 0:
            product["price"] = price
        elif regular > 0:
            product["price"] = regular

        # Description (HTML → plain text)
        desc_html = item.get("description", "") or item.get("short_description", "")
        if desc_html:
            desc_soup = BeautifulSoup(desc_html, "lxml")
            desc = desc_soup.get_text(separator=" ", strip=True)[:500]
            if len(desc) > 20:
                product["description"] = desc

        # Images
        images = []
        for img in item.get("images", []):
            src = img.get("src", "")
            if src:
                images.append(src)
        product["images"] = images[:6]

        # Categories
        cats = item.get("categories", [])
        source_cats = [c.get("name", "") for c in cats if c.get("name")]
        product["source_category"] = ", ".join(source_cats) if source_cats else ""

        # Map category — skip generic top-level categories
        skip_cats = set(self.site_config.get("skip_categories", ["parts", "segments", "shop"]))
        for cat in cats:
            cat_name = cat.get("name", "").strip().lower()
            if cat_name in skip_cats or not cat_name:
                continue
            for key, cw_cat in self.category_map.items():
                if key.lower() in cat_name:
                    product["cw_category"] = cw_cat
                    break
            if "cw_category" in product:
                break

        if "cw_category" not in product:
            for cat in cats:
                cat_name = cat.get("name", "").strip().lower()
                if cat_name in self.category_map:
                    product["cw_category"] = self.category_map[cat_name]
                    break

        if "cw_category" not in product:
            product["cw_category"] = self.classify(
                name, product.get("description", ""), product.get("source_category", "")
            )

        # Brand
        product["brand"] = self.brand(name)

        # Brands from API
        brands = item.get("brands", [])
        if brands and product["brand"] == self.default_brand:
            product["brand"] = brands[0].get("name", self.default_brand)

        return product


class WooCommerceSitemapScraper(BaseScraper):
    """
    WooCommerce sitemap + page scraper.
    Parses product-sitemap.xml for URLs and images, then scrapes individual product pages.
    """

    def scrape(self) -> list[dict]:
        product_map = self._parse_sitemap()
        print(f"  Found {len(product_map)} products in sitemap")

        products = []
        total = len(product_map)
        done = [0]
        items = list(product_map.items())

        def _fetch_one(item):
            url, sitemap_images = item
            product = self._scrape_product(url, sitemap_images)
            done[0] += 1
            slug = url.rstrip("/").split("/")[-1][:60]
            print(f"  [{done[0]}/{total}] {slug}")
            return product

        workers = self.max_workers
        if workers > 1:
            with ThreadPoolExecutor(max_workers=workers) as pool:
                futures = {pool.submit(_fetch_one, item): item for item in items}
                for future in as_completed(futures):
                    try:
                        product = future.result()
                        if product and product.get("name"):
                            products.append(product)
                    except Exception as e:
                        print(f"    WARN: {e}")
        else:
            for item in items:
                try:
                    product = _fetch_one(item)
                    if product and product.get("name"):
                        products.append(product)
                except Exception as e:
                    print(f"    WARN: {e}")

        return products

    def _parse_sitemap(self) -> dict:
        """Parse product-sitemap.xml for URLs and images."""
        sitemap_url = self.site_config.get(
            "sitemap_url", f"{self.base_url}/product-sitemap.xml"
        )
        resp = self.get(sitemap_url)
        if not resp:
            return {}

        ns = {
            "sm": "http://www.sitemaps.org/schemas/sitemap/0.9",
            "image": "http://www.google.com/schemas/sitemap-image/1.1",
        }
        try:
            root = ET.fromstring(resp.text)
        except ET.ParseError:
            print("    WARN: Failed to parse sitemap XML")
            return {}

        product_map = {}
        url_filter = self.site_config.get("sitemap_url_filter", None)

        for url_el in root.findall("sm:url", ns):
            loc = url_el.find("sm:loc", ns)
            if loc is None:
                continue
            product_url = loc.text.strip()

            # Optional URL filter (e.g., only /product/ URLs)
            if url_filter and url_filter not in product_url:
                continue

            images = []
            for img_el in url_el.findall("image:image/image:loc", ns):
                if img_el.text:
                    images.append(img_el.text.strip())
            product_map[product_url] = images

        return product_map

    def _scrape_product(self, url: str, sitemap_images: list[str]) -> Optional[dict]:
        """Scrape a single WooCommerce product page."""
        soup = self.soup(url)
        if not soup:
            return None

        source = self.base_url.replace("https://", "").replace("http://", "")
        product = {"source": source, "url": url}

        # Title
        h1 = soup.find("h1")
        if h1:
            product["name"] = h1.get_text(strip=True)
        else:
            slug = url.rstrip("/").split("/")[-1]
            product["name"] = slug.replace("-", " ").title()

        # Prices — handle del/ins for MRP vs sale
        del_el = soup.select_one(".price del .woocommerce-Price-amount")
        ins_el = soup.select_one(".price ins .woocommerce-Price-amount")
        if del_el and ins_el:
            mrp = parse_price(del_el.get_text(strip=True))
            sale = parse_price(ins_el.get_text(strip=True))
            if mrp > sale and sale > 0:
                product["mrp"] = mrp
                product["price"] = sale
                product["discount_pct"] = round((1 - sale / mrp) * 100)
            else:
                product["price"] = sale if sale > 0 else mrp
        else:
            price_amounts = soup.select(".woocommerce-Price-amount")
            if len(price_amounts) >= 2:
                mrp = parse_price(price_amounts[0].get_text(strip=True))
                sale = parse_price(price_amounts[1].get_text(strip=True))
                if mrp > sale and sale > 0:
                    product["mrp"] = mrp
                    product["price"] = sale
                    product["discount_pct"] = round((1 - sale / mrp) * 100)
                elif sale > mrp and mrp > 0:
                    product["mrp"] = sale
                    product["price"] = mrp
                    product["discount_pct"] = round((1 - mrp / sale) * 100)
                else:
                    product["price"] = mrp if mrp > 0 else sale
            elif len(price_amounts) >= 1:
                product["price"] = parse_price(price_amounts[0].get_text(strip=True))

        # Category from breadcrumbs
        breadcrumbs = soup.select(".woocommerce-breadcrumb a, .breadcrumb a, [class*=breadcrumb] a")
        for bc in breadcrumbs:
            bc_text = bc.get_text(strip=True).lower()
            if bc_text in ("home", "shop", ""):
                continue
            product["source_category"] = bc.get_text(strip=True)
            for key, cw_cat in self.category_map.items():
                if key.lower() in bc_text:
                    product["cw_category"] = cw_cat
                    break
            break

        if "cw_category" not in product:
            product["cw_category"] = self.classify(
                product.get("name", ""),
                product.get("description", ""),
                product.get("source_category", ""),
            )

        # Images from sitemap
        product["images"] = sitemap_images
        if not product["images"]:
            imgs = set()
            for img in soup.find_all("img"):
                src = img.get("src", "") or img.get("data-src", "")
                if src and "wp-content/uploads" in src:
                    imgs.add(src)
            product["images"] = list(imgs)[:6]

        # Description
        og_desc = soup.find("meta", property="og:description")
        if og_desc:
            desc = og_desc.get("content", "").strip()
            if len(desc) > 20:
                product["description"] = desc[:500]

        if not product.get("description"):
            meta_desc = soup.find("meta", attrs={"name": "description"})
            if meta_desc:
                desc = meta_desc.get("content", "").strip()
                if len(desc) > 20:
                    product["description"] = desc[:500]

        if not product.get("description") or len(product.get("description", "")) < 30:
            content = soup.select_one(
                ".woocommerce-product-details__short-description, .entry-content, .product-description"
            )
            if content:
                desc = content.get_text(strip=True)[:500]
                if len(desc) > 30:
                    product["description"] = desc

        # Brand
        product["brand"] = self.brand(product.get("name", ""))

        # Stock status
        stock_el = soup.select_one(".stock, .in-stock, .out-of-stock")
        if stock_el:
            classes = stock_el.get("class", []) or []
            product["in_stock"] = "in-stock" in classes or \
                                   "in stock" in stock_el.get_text(strip=True).lower()
        else:
            cart_btn = soup.select_one(".single_add_to_cart_button, .add_to_cart_button")
            product["in_stock"] = cart_btn is not None

        # SKU
        sku_el = soup.select_one(".sku")
        if sku_el:
            product["sku"] = sku_el.get_text(strip=True)

        return product
