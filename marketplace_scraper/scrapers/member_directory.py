"""Member directory scrapers — SGBC API and Playwright-based (for Cloudflare sites)."""

import csv
import json
import time
import re
from pathlib import Path
from typing import Optional

from marketplace_scraper.base import BaseScraper


class MemberDirectoryApiScraper(BaseScraper):
    """
    Scraper for member directory REST APIs (e.g., SGBC).
    Fetches member data via a POST/GET endpoint and maps fields.

    Config:
        type: member_directory_api
        base_url: https://web.sgbc.online/public/memberdirectory
        api_endpoints:
          list: https://api.sgbc.online/memberships_v1/membership
          method: POST                    # GET or POST
          params: {action: getPublicMemberDirectory}  # query params
        api_headers:
          Authorization: allow
          x-api-key: YOUR_KEY
        api_body:                         # POST body
          itemsPerPage: 1000
          page: 1
          type: All
        response_path: data               # JSON path to member array
        field_map:
          company_name: name
          website: website
          country: country
    """

    def scrape(self) -> list[dict]:
        endpoints = self.site_config.get("api_endpoints", {})
        list_url = endpoints.get("list", "")
        method = endpoints.get("method", "POST").upper()
        params = endpoints.get("params", {})
        headers = self.site_config.get("api_headers", {})
        body = self.site_config.get("api_body", {})
        response_path = self.site_config.get("response_path", "data")
        field_map = self.site_config.get("field_map", {})

        if not list_url:
            print("  ERROR: No list endpoint configured")
            return []

        # Build URL with query params
        if params:
            qs = "&".join(f"{k}={v}" for k, v in params.items())
            sep = "&" if "?" in list_url else "?"
            list_url = f"{list_url}{sep}{qs}"

        # Set custom headers
        for k, v in headers.items():
            self.session.headers[k] = v

        print(f"  Fetching member directory via {method} {list_url}...")

        try:
            if method == "POST":
                resp = self.session.post(list_url, json=body, timeout=30)
            else:
                resp = self.session.get(list_url, timeout=30)
            resp.raise_for_status()
            data = resp.json()
        except Exception as e:
            print(f"  ERROR: API call failed: {e}")
            return []

        # Navigate response_path to find the array
        raw_items = data
        for key in response_path.split("."):
            if key and isinstance(raw_items, dict):
                raw_items = raw_items.get(key, [])

        if not isinstance(raw_items, list):
            print(f"  ERROR: Expected list at response_path '{response_path}', got {type(raw_items)}")
            return []

        total_key = self.site_config.get("total_key", "totalNoOfItems")
        total = data.get(total_key, len(raw_items)) if isinstance(data, dict) else len(raw_items)
        print(f"  Found {total} members ({len(raw_items)} returned)")

        # Map fields
        members = []
        for item in raw_items:
            member = {"source": self.site_name}
            for our_field, their_field in field_map.items():
                val = item.get(their_field, "")
                if isinstance(val, str):
                    val = val.strip()
                member[our_field] = val

            # Clean website URL
            website = member.get("website", "")
            if website and not website.startswith("http"):
                member["website"] = f"https://{website}"
            if website and website.lower() in ("null", "n/a", "-", "none", ""):
                member["website"] = ""

            # Build detail URL if template provided
            detail_template = self.site_config.get("detail_url_template", "")
            if detail_template:
                member["detail_url"] = detail_template.format(**item, base_url=self.base_url)

            if member.get("company_name"):
                members.append(member)

        members.sort(key=lambda m: (m.get("company_name") or "").lower())
        print(f"  Parsed {len(members)} valid members")

        # Print breakdown by a key field if available
        breakdown_field = self.site_config.get("breakdown_field", "")
        if breakdown_field and members:
            cats = {}
            for m in members:
                cat = m.get(breakdown_field, "Unknown")
                cats[cat] = cats.get(cat, 0) + 1
            print(f"\n  Breakdown by {breakdown_field}:")
            for cat, count in sorted(cats.items(), key=lambda x: -x[1]):
                print(f"    {cat}: {count}")

        return members

    def save(self, products: list[dict], data_dir: Path):
        """Save as both JSON and CSV."""
        # JSON
        filepath = data_dir / f"{self.site_name}_members.json"
        with open(filepath, "w", encoding="utf-8") as f:
            json.dump({
                "source": self.site_config.get("source_name", self.base_url),
                "source_url": self.base_url,
                "scraped_at": __import__("datetime").datetime.now(
                    __import__("datetime").timezone.utc
                ).isoformat(),
                "total_members": len(products),
                "members": products,
            }, f, indent=2, ensure_ascii=False)
        print(f"  💾 JSON: {len(products)} members → {filepath}")

        # CSV
        if products:
            csv_path = data_dir / f"{self.site_name}_members.csv"
            all_keys = []
            seen = set()
            for m in products:
                for k in m.keys():
                    if k not in seen:
                        all_keys.append(k)
                        seen.add(k)
            with open(csv_path, "w", newline="", encoding="utf-8") as f:
                writer = csv.DictWriter(f, fieldnames=all_keys, extrasaction="ignore")
                writer.writeheader()
                writer.writerows(products)
            print(f"  📊 CSV:  {len(products)} members → {csv_path}")


class PlaywrightScraper(BaseScraper):
    """
    Playwright-based scraper for sites behind Cloudflare or requiring JS rendering.
    Uses a persistent browser context to save/reuse Cloudflare cookies.

    Config:
        type: playwright
        base_url: https://emiratesgbc.org
        headless: false                   # true only after first run saved cookies
        pages:                            # list of pages to scrape
          - url: /corporate-membership-form-submitted/corporate-industry-partner/
            label: Corporate Industry Partner
          - url: /corporate-membership-form-submitted/corporate-strategic-partner/
            label: Corporate Strategic Partner
        parse_mode: auto                  # auto, list_items, images, text_blocks
        cloudflare_wait: 90               # max seconds to wait for CF challenge
    """

    def scrape(self) -> list[dict]:
        try:
            from playwright.sync_api import sync_playwright
            from bs4 import BeautifulSoup
        except ImportError:
            print("  ERROR: playwright and beautifulsoup4 required.")
            print("  Run: pip install playwright beautifulsoup4 lxml")
            print("  Run: python -m playwright install chromium")
            return []

        headless = self.site_config.get("headless", False)
        pages_config = self.site_config.get("pages", [])
        cf_wait = self.site_config.get("cloudflare_wait", 90)
        parse_mode = self.site_config.get("parse_mode", "auto")
        browser_state = Path(self.global_config.get("data_dir", "data")) / ".browser_state"

        if not pages_config:
            print("  ERROR: No pages configured")
            return []

        members = []

        with sync_playwright() as p:
            browser_state.mkdir(parents=True, exist_ok=True)
            context = p.chromium.launch_persistent_context(
                str(browser_state),
                headless=headless,
                user_agent=(
                    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
                ),
                args=["--disable-blink-features=AutomationControlled"],
                locale="en-US",
                viewport={"width": 1280, "height": 720},
            )

            page = context.pages[0] if context.pages else context.new_page()
            page.add_init_script(
                "Object.defineProperty(navigator, 'webdriver', {get: () => undefined})"
            )

            for page_cfg in pages_config:
                url = page_cfg if isinstance(page_cfg, str) else page_cfg.get("url", "")
                label = page_cfg.get("label", url) if isinstance(page_cfg, dict) else url
                full_url = f"{self.base_url}{url}" if not url.startswith("http") else url

                print(f"\n  Scraping: {label}")
                print(f"  URL: {full_url}")

                try:
                    page.goto(full_url, timeout=90000, wait_until="domcontentloaded")
                except Exception as e:
                    print(f"    WARN: Navigation error: {e}")

                # Wait for Cloudflare challenge
                cf_passed = False
                for i in range(cf_wait // 2):
                    title = page.title()
                    if "just a moment" not in title.lower():
                        cf_passed = True
                        if i > 0:
                            print(f"    ✅ Cloudflare passed after {i * 2}s")
                        break
                    if i == 0:
                        print("    ⏳ Waiting for Cloudflare challenge...")
                    time.sleep(2)

                if not cf_passed:
                    print("    ❌ Cloudflare challenge did not resolve.")
                    print("    TIP: Run with headless: false to solve it manually.")
                    continue

                time.sleep(3)
                try:
                    page.wait_for_load_state("networkidle", timeout=15000)
                except Exception:
                    pass
                time.sleep(1)

                html = page.content()
                soup = BeautifulSoup(html, "lxml")
                page_members = self._parse_page(soup, label, parse_mode)
                members.extend(page_members)
                print(f"    Found {len(page_members)} members")

            context.close()

        # Deduplicate
        seen = set()
        unique = []
        for m in members:
            key = (m.get("company_name") or "").lower().strip()
            if key and key not in seen:
                seen.add(key)
                unique.append(m)

        return unique

    def _parse_page(self, soup, label: str, mode: str) -> list[dict]:
        """Parse member entries from page HTML."""
        members = []

        # Try structured selectors first
        for selector in [
            ".member-item", ".member-card", ".partner-item", ".partner-card",
            ".elementor-widget-container .elementor-image",
            ".wpb_wrapper .vc_single_image-wrapper",
            ".entry-content li", ".entry-content p",
        ]:
            items = soup.select(selector)
            if len(items) >= 3:
                for item in items:
                    m = self._extract_member(item, label)
                    if m:
                        members.append(m)
                if members:
                    return members

        # Try images with alt text (logo-based member pages)
        images = soup.select(".entry-content img, .wpb_wrapper img, .page-content img")
        for img in images:
            alt = (img.get("alt") or "").strip()
            src = img.get("src", "") or img.get("data-src", "")
            if alt and 3 < len(alt) < 200:
                parent_link = img.find_parent("a")
                website = ""
                if parent_link and parent_link.get("href", "").startswith("http"):
                    href = parent_link["href"]
                    if self.base_url.split("//")[1].split("/")[0] not in href:
                        website = href
                members.append({
                    "source": self.site_name,
                    "company_name": alt,
                    "website": website,
                    "logo_url": src,
                    "membership_category": label,
                })

        if members:
            return members

        # Fallback: text blocks
        content = soup.select_one(".entry-content, .page-content, .wpb_wrapper, main")
        if content:
            text = content.get_text(separator="\n", strip=True)
            skip = {"membership", "join", "click", "submit", "form", "partner", "welcome",
                    "corporate", "about", "home", "contact", "menu", "search", "privacy",
                    "cookie", "copyright", "©", "all rights", "read more", "learn more"}
            for line in text.split("\n"):
                line = line.strip()
                if 5 < len(line) < 150 and not line.startswith("http"):
                    if not any(s in line.lower() for s in skip):
                        members.append({
                            "source": self.site_name,
                            "company_name": line,
                            "website": "",
                            "membership_category": label,
                        })

        return members

    def _extract_member(self, item, label: str) -> Optional[dict]:
        """Extract a single member from an HTML element."""
        name = item.get_text(strip=True)
        if not name or len(name) < 3 or len(name) > 200:
            return None

        link = item.find("a")
        website = ""
        if link and link.get("href", "").startswith("http"):
            href = link["href"]
            if self.base_url.split("//")[1].split("/")[0] not in href:
                website = href

        img = item.find("img")
        logo = img.get("src", "") if img else ""

        return {
            "source": self.site_name,
            "company_name": name,
            "website": website,
            "logo_url": logo,
            "membership_category": label,
        }

    def save(self, products: list[dict], data_dir: Path):
        """Save as both JSON and CSV."""
        # JSON
        filepath = data_dir / f"{self.site_name}_members.json"
        with open(filepath, "w", encoding="utf-8") as f:
            json.dump({
                "source": self.site_config.get("source_name", self.base_url),
                "source_url": self.base_url,
                "scraped_at": __import__("datetime").datetime.now(
                    __import__("datetime").timezone.utc
                ).isoformat(),
                "total_members": len(products),
                "members": products,
            }, f, indent=2, ensure_ascii=False)
        print(f"  💾 JSON: {len(products)} members → {filepath}")

        # CSV
        if products:
            csv_path = data_dir / f"{self.site_name}_members.csv"
            all_keys = []
            seen = set()
            for m in products:
                for k in m.keys():
                    if k not in seen:
                        all_keys.append(k)
                        seen.add(k)
            with open(csv_path, "w", newline="", encoding="utf-8") as f:
                writer = csv.DictWriter(f, fieldnames=all_keys, extrasaction="ignore")
                writer.writeheader()
                writer.writerows(products)
            print(f"  📊 CSV:  {len(products)} members → {csv_path}")
