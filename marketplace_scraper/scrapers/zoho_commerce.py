"""Zoho Commerce scraper — sitemap + concurrent HTML page scraping."""

import re
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Optional

from marketplace_scraper.base import BaseScraper
from marketplace_scraper.utils import parse_price, extract_brand


class ZohoCommerceScraper(BaseScraper):
    """
    Zoho Commerce scraper.
    Collects product URLs from sitemap + homepage, then scrapes pages concurrently.
    """

    def scrape(self) -> list[dict]:
        product_urls = self._collect_product_urls()
        print(f"  Found {len(product_urls)} product URLs")

        products = []
        total = len(product_urls)
        done = [0]

        def _fetch_one(url):
            product = self._scrape_product(url)
            done[0] += 1
            slug = url.split("/products/")[-1].split("/")[0][:50] if "/products/" in url else url[-50:]
            print(f"  [{done[0]}/{total}] {slug}")
            return product

        workers = self.max_workers
        if workers > 1:
            with ThreadPoolExecutor(max_workers=workers) as pool:
                futures = {pool.submit(_fetch_one, url): url for url in product_urls}
                for future in as_completed(futures):
                    try:
                        product = future.result()
                        if product and product.get("name"):
                            products.append(product)
                    except Exception as e:
                        print(f"    WARN: {e}")
        else:
            for url in product_urls:
                try:
                    product = _fetch_one(url)
                    if product and product.get("name"):
                        products.append(product)
                except Exception as e:
                    print(f"    WARN: {e}")

        return products

    def _collect_product_urls(self) -> list[str]:
        """Collect product URLs from sitemap and homepage."""
        urls = set()
        product_path = self.site_config.get("product_path", "/products/")

        # From sitemap
        sitemap_url = self.site_config.get("sitemap_url", f"{self.base_url}/sitemap.xml")
        resp = self.get(sitemap_url)
        if resp:
            try:
                root = ET.fromstring(resp.text)
                ns = {"sm": "http://www.sitemaps.org/schemas/sitemap/0.9"}
                for loc in root.findall("sm:url/sm:loc", ns):
                    text = loc.text.strip() if loc.text else ""
                    if product_path in text:
                        urls.add(text)
            except ET.ParseError:
                for match in re.findall(
                    rf"<loc>({re.escape(self.base_url)}{re.escape(product_path)}[^<]+)</loc>",
                    resp.text
                ):
                    urls.add(match)

        # From homepage
        soup = self.soup(self.base_url)
        if soup:
            pattern = re.compile(rf"{re.escape(product_path)}.+/\d+")
            for a in soup.find_all("a", href=pattern):
                href = a.get("href", "")
                if not href.startswith("http"):
                    href = self.base_url + href
                urls.add(href)

        return sorted(urls)

    def _scrape_product(self, url: str) -> Optional[dict]:
        """Scrape a single Zoho Commerce product page."""
        soup = self.soup(url)
        if not soup:
            return None

        source = self.base_url.replace("https://", "").replace("http://", "")
        product = {"source": source, "url": url}

        # Selectors from config (with defaults for Zoho Commerce)
        selectors = self.site_config.get("selectors", {})
        price_sel = selectors.get("price", ".theme-product-price")
        mrp_sel = selectors.get("mrp", ".theme-product-old-price")

        # Title
        h1 = soup.find("h1")
        if h1:
            product["name"] = h1.get_text(strip=True)
        else:
            og_title = soup.find("meta", property="og:title")
            if og_title:
                product["name"] = og_title.get("content", "").strip()

        if not product.get("name"):
            return None

        # Prices
        sale_el = soup.select_one(price_sel)
        mrp_el = soup.select_one(mrp_sel)
        if sale_el:
            product["price"] = parse_price(sale_el.get_text(strip=True))
        if mrp_el:
            product["mrp"] = parse_price(mrp_el.get_text(strip=True))
            if product.get("price") and product["mrp"] > product["price"]:
                product["discount_pct"] = round((1 - product["price"] / product["mrp"]) * 100)

        if not product.get("price"):
            price_area = soup.select_one("[class*=price]")
            if price_area:
                price_match = re.search(r"₹[\d,]+\.?\d*", price_area.get_text(strip=True))
                if price_match:
                    product["price"] = parse_price(price_match.group(0))

        # Images
        images = []
        og_image = soup.find("meta", property="og:image")
        if og_image:
            src = og_image.get("content", "")
            if src:
                images.append(src)

        for img in soup.find_all("img"):
            src = img.get("src", "")
            if src and "product-images" in src:
                if not src.startswith("http"):
                    src = self.base_url + src
                src = re.sub(r"/\d+x\d+$", "/1100x1100", src)
                if src not in images:
                    images.append(src)
        product["images"] = images[:6]

        # Description
        og_desc = soup.find("meta", property="og:description")
        if og_desc:
            desc = og_desc.get("content", "").strip()
            if len(desc) > 20:
                product["description"] = desc[:500]

        if not product.get("description") or len(product.get("description", "")) < 30:
            content = soup.select_one(".product-description, .tab-content, .description")
            if content:
                desc = content.get_text(strip=True)[:500]
                if len(desc) > 30:
                    product["description"] = desc

        if not product.get("description"):
            text = soup.get_text(separator="\n", strip=True)
            features_match = re.search(
                r"Features:\s*\n([\s\S]*?)(?:Technical Details|Additional Details|$)", text
            )
            if features_match:
                product["description"] = features_match.group(1).strip()[:500]

        # Category from URL
        category_match = re.search(r"/categories/([^/]+)/", url)
        if category_match:
            cat_slug = category_match.group(1)
            for key, cw_cat in self.category_map.items():
                if key in cat_slug:
                    product["cw_category"] = cw_cat
                    break

        if "cw_category" not in product:
            product["cw_category"] = self.classify(
                product.get("name", ""),
                product.get("description", ""),
            )

        # Brand
        product["brand"] = self.brand(product.get("name", ""))

        # Stock
        product["in_stock"] = True

        return product
