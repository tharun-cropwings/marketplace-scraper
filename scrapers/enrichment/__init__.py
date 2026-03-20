"""RPTO enrichment scrapers — per-site scrapers for top training centers.

Each scraper inherits from ``BaseRptoEnrichmentScraper`` and implements
``extract_details(soup)`` to parse the RPTO's website.

These produce enrichment data (courses, fees, facilities, contact)
that supplements canonical DGCA registry records.
"""

from .avi_drones import AviDronesRptoScraper
from .drone_destination import DroneDestinationRptoScraper
from .droneacharya import DroneAcharyaRptoScraper
from .flytech import FlytechRptoScraper
from .india_drone_academy import IndiaDroneAcademyRptoScraper
from .pavaman import PavamanRptoScraper

__all__ = [
    "AviDronesRptoScraper",
    "DroneDestinationRptoScraper",
    "DroneAcharyaRptoScraper",
    "FlytechRptoScraper",
    "IndiaDroneAcademyRptoScraper",
    "PavamanRptoScraper",
]
