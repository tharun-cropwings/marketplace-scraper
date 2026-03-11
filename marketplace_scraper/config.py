"""YAML config loader and validator."""

import yaml
from pathlib import Path
from typing import Any


class ConfigError(Exception):
    """Raised when config is invalid."""
    pass


def load_config(config_path: str | Path) -> dict[str, Any]:
    """Load and validate a YAML config file."""
    path = Path(config_path)
    if not path.exists():
        raise ConfigError(f"Config file not found: {path}")

    with open(path, "r", encoding="utf-8") as f:
        config = yaml.safe_load(f)

    if not isinstance(config, dict):
        raise ConfigError("Config must be a YAML mapping")

    _validate_config(config)
    return config


def _validate_config(config: dict):
    """Validate required config fields."""
    if "project" not in config:
        raise ConfigError("Missing required field: 'project'")

    if "sites" not in config or not config["sites"]:
        raise ConfigError("Missing or empty 'sites' section")

    valid_types = {"woocommerce_api", "woocommerce_sitemap", "api", "zoho", "static", "custom",
                   "member_directory_api", "playwright"}

    for site_name, site_cfg in config["sites"].items():
        if not isinstance(site_cfg, dict):
            raise ConfigError(f"Site '{site_name}' must be a mapping")

        site_type = site_cfg.get("type")
        if not site_type:
            raise ConfigError(f"Site '{site_name}' missing 'type'")

        if site_type not in valid_types:
            raise ConfigError(
                f"Site '{site_name}' has invalid type '{site_type}'. "
                f"Valid types: {', '.join(sorted(valid_types))}"
            )

        if "base_url" not in site_cfg and site_type != "static":
            raise ConfigError(f"Site '{site_name}' missing 'base_url'")


def get_data_dir(config: dict) -> Path:
    """Get the data directory from config, creating it if needed."""
    data_dir = Path(config.get("data_dir", f"data/{config['project']}"))
    data_dir.mkdir(parents=True, exist_ok=True)
    return data_dir
