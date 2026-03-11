"""Utility functions: price parsing, category classification, brand extraction."""

import re
from typing import Optional


def parse_price(price_str: str) -> int:
    """Extract numeric price from strings like '₹4,399.00' or '₹ 4,399'."""
    cleaned = re.sub(r"[^\d.]", "", str(price_str))
    try:
        return int(float(cleaned))
    except (ValueError, TypeError):
        return 0


def classify_category(name: str, description: str = "", source_category: str = "",
                      keywords_config: Optional[list] = None, default: str = "Uncategorized") -> str:
    """
    Classify a product into a category based on name, description, and source category.

    Args:
        name: Product name
        description: Product description
        source_category: Original category from source site
        keywords_config: List of dicts with 'keywords' and 'category' keys
        default: Fallback category if no match
    """
    if not keywords_config:
        return default

    combined = f"{name} {description} {source_category}".lower()
    for entry in keywords_config:
        keywords = entry.get("keywords", [])
        category = entry.get("category", "")
        for kw in keywords:
            if kw.lower() in combined:
                return category
    return default


def extract_brand(name: str, known_brands: list[str], default_brand: str = "Generic") -> str:
    """Extract brand from product name using a list of known brands."""
    name_lower = name.lower()
    for brand in known_brands:
        if brand.lower() in name_lower:
            return brand
    return default_brand
