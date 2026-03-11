"""Base seeder ABC."""

from abc import ABC, abstractmethod


class BaseSeeder(ABC):
    """Abstract base class for database seeders."""

    def __init__(self, config: dict):
        self.config = config
        self.db_config = config.get("database", {})

    @abstractmethod
    def connect(self):
        """Establish database connection."""
        ...

    @abstractmethod
    def seed(self, all_products: dict[str, list[dict]]):
        """Seed all products into the database.

        Args:
            all_products: {site_name: [product_dicts]}
        """
        ...

    @abstractmethod
    def close(self):
        """Close database connection."""
        ...
