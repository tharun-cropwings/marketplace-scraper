# CropWings Training Pipeline

> Data ingestion for the Pilot Training product feature.

## Overview

The training pipeline populates CropWings with DGCA-approved Remote Pilot Training Organisation (RPTO) data. It follows a **canonical + enrichment** model:

```
DGCA Registry ──▶ Canonical Records ──▶ Merge ◀── RPTO Website Enrichment
    (truth)           (our DB)                      (courses, fees, etc.)
```

### Key Rules

1. **DGCA registry is truth.** An RPTO not in the official list does not appear in CropWings.
2. **Enrichment never overrides canonical fields** (approval number, official name, approval status).
3. **Scraped data has `last_scraped_at` timestamps.** Records older than 30 days get flagged stale.
4. **Admin edits are versioned** and marked `source: admin` vs `source: scraper`.

## Architecture

```
marketplace-scraper/
├── scrapers/
│   ├── dgca_registry.py              # Canonical: Official RPTO list
│   └── enrichment/
│       ├── base_rpto_scraper.py       # Abstract enrichment scraper
│       ├── pavaman.py                 # Pavaman Aviation
│       ├── drone_destination.py       # Drone Destination
│       ├── droneacharya.py            # DroneAcharya
│       ├── india_drone_academy.py     # India Drone Academy
│       ├── flytech.py                 # Flytech Aviation
│       └── avi_drones.py              # AVI Drones (Hyderabad)
├── models/
│   └── rpto.py                        # Pydantic models (RptoRecord, etc.)
├── pipeline/
│   ├── diff_engine.py                 # Change detection between runs
│   ├── sync_to_backend.py             # Merge canonical + enrichment
│   └── training_pipeline.py           # End-to-end orchestrator
├── configs/
│   └── training.yaml                  # Pipeline configuration
└── data/
    └── training/
        ├── dgca_rpto_seed.json        # Fallback seed data (53 RPTOs)
        ├── dgca_registry_rpto.json    # Latest registry scrape output
        ├── *_rpto.json                # Per-site enrichment outputs
        └── merged_rpto.json           # Final merged output
```

## Quick Start

### Full pipeline run
```bash
cd marketplace-scraper
source .venv/bin/activate

# Full pipeline: scrape all → merge → output
python -m pipeline.training_pipeline

# With diff against previous run
python -m pipeline.training_pipeline --diff
```

### Individual steps
```bash
# Registry only (canonical data)
python -m pipeline.training_pipeline --registry-only

# Enrichment only (RPTO websites)
python -m pipeline.training_pipeline --enrichment-only

# Merge only (no scraping, just merge existing data files)
python -m pipeline.training_pipeline --merge-only

# Single site
python -m pipeline.training_pipeline --site pavaman

# Using the general scraper CLI
marketplace-scraper -c configs/training.yaml
marketplace-scraper -c configs/training.yaml -s dgca_registry
```

### Merge + sync (without re-scraping)
```bash
python -m pipeline.sync_to_backend -c configs/training.yaml --diff
```

## Data Model

### `RptoRecord` (Pydantic)

| Field | Type | Source | Notes |
|-------|------|--------|-------|
| `dgca_approval_number` | str | DGCA | Canonical identifier (unique) |
| `name` | str | DGCA | Official registered name |
| `display_name` | str | Enrichment | Marketing / friendly name |
| `approval_status` | enum | DGCA | active, approved, suspended, expired |
| `website` | HttpUrl | DGCA/Enrichment | |
| `city`, `state`, `pin` | str | DGCA | |
| `location.latitude/longitude` | float | Enrichment | For map display |
| `contact.phone/email/whatsapp` | str | Enrichment | |
| `courses[]` | CourseOffering[] | Enrichment | Name, type, fees, duration |
| `facilities[]` | str[] | Enrichment | "Simulator", "Hostel", etc. |
| `fleet` | FleetInfo | Enrichment | Drone models, counts |
| `gallery_urls[]` | str[] | Enrichment | |
| `last_scraped_at` | datetime | Auto | Staleness tracking |
| `data_source` | enum | Auto | dgca_registry, scraper, admin |

### Merge Rules

- **Canonical fields** (`dgca_approval_number`, `name`, `approval_status`, `approval_date`, `valid_until`): only set by DGCA registry scraper.
- **List fields** (`courses`, `facilities`, `gallery_urls`): enrichment extends, never replaces.
- **Dict fields** (`contact`, `fleet`, `location`): enrichment fills empty sub-fields.
- **Scalar fields** (`display_name`, `website`): enrichment fills if canonical is empty.

## Adding a New RPTO Enrichment Scraper

1. Create `scrapers/enrichment/<rpto_name>.py`
2. Inherit from `BaseRptoEnrichmentScraper`
3. Implement `extract_details(soup) → dict`
4. Use helper methods: `build_course()`, `build_contact()`, `detect_facilities()`, etc.
5. Add entry in `configs/training.yaml` under `sites:`
6. Add import in `scrapers/enrichment/__init__.py`

Example:
```python
from scrapers.enrichment.base_rpto_scraper import BaseRptoEnrichmentScraper

class MyRptoScraper(BaseRptoEnrichmentScraper):
    def extract_details(self, soup):
        page_text = soup.get_text("\\n", strip=True)
        lowered = page_text.lower()
        
        courses = [
            self.build_course("Remote Pilot Certificate (RPC)",
                course_type=self.classify_course_type("Remote Pilot Certificate"))
        ]
        facilities = self.detect_facilities(lowered)
        
        return self.build_record(
            source=self.site_name,
            source_url=self.base_url,
            name="My RPTO Name",
            courses=courses,
            facilities=facilities,
        )
```

## Backend Ingest Contract

The pipeline now emits a **backend-ready ingest payload** alongside the merged output.
See [`BACKEND_INGEST_CONTRACT.md`](./BACKEND_INGEST_CONTRACT.md) for the full contract spec.

```bash
# Validate pipeline output against backend contract
python -m pipeline.validate_training --emit-payload --verbose

# Files produced:
#   data/training/merged_rpto.json            ← internal merged format
#   data/training/backend_ingest_payload.json  ← ready-to-POST to backend
```

Key modules:
- `models/backend_contract.py` — Pydantic models mirroring .NET entities
- `pipeline/payload_builder.py` — transforms merged → ingest payloads
- `pipeline/validate_training.py` — validation & sanity checks
- `pipeline/backend_client.py` — HTTP client for POSTing to the backend

## Dev Sync — End-to-End Local Workflow

The **dev sync** path lets you run the full scraper → merge → validate → POST
loop against a local or staging CropWings backend.

### Setup

```bash
# 1. Clone and create venv
cd marketplace-scraper
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# 2. Configure environment
cp .env.example .env
# Edit .env:
#   CW_BACKEND_API_URL=http://localhost:5000   (or your staging URL)
#   CW_SCRAPER_API_KEY=<your-dev-api-key>
```

### Run

```bash
# Full end-to-end: merge + validate + POST to backend
./scripts/dev_sync.sh

# Dry-run: everything except the actual POST (validates the full path)
./scripts/dev_sync.sh --dry-run

# Merge only (no POST)
./scripts/dev_sync.sh --merge-only

# Validate only (no merge, no POST — checks existing payload on disk)
./scripts/dev_sync.sh --validate-only
```

### Or run steps manually

```bash
# Merge existing scrape data
python -m pipeline.sync_to_backend -c configs/training.yaml --diff

# Validate
python -m pipeline.validate_training -c configs/training.yaml --emit-payload

# POST to backend (requires mode=api + env vars)
python -m pipeline.sync_to_backend -c configs/training.yaml --post

# Dry-run POST (saves payload, skips HTTP)
python -m pipeline.sync_to_backend -c configs/training.yaml --post --dry-run
```

### Backend Modes

Configured in `configs/training.yaml → backend.mode`:

| Mode | Behavior | When to use |
|------|----------|-------------|
| `stub` | Save payload to disk only | Default, safe for dev |
| `api` | POST JSON to `/api/training/ingest` with Bearer auth | When backend is running |
| `graphql` | Reserved for HotChocolate mutation | Future |

### Environment Variables

| Variable | Purpose | Example |
|----------|---------|---------|
| `CW_BACKEND_API_URL` | Backend base URL (overrides yaml) | `http://localhost:5000` |
| `CW_SCRAPER_API_KEY` | Bearer token for auth | `dev-local-key-123` |

### Pipeline CLI Flags

| Flag | Description |
|------|-------------|
| `--post` | POST ingest payload to backend after pipeline completes |
| `--dry-run` | Build & save payload without actually POSTing |
| `--diff` | Show diff against previous merged output |
| `--merge-only` | Only merge existing data (no scraping) |
| `--config <path>` | Path to training config YAML |

## Scheduling

| Source | Frequency | Trigger |
|--------|-----------|---------|
| DGCA Registry | Weekly | Azure Timer / cron |
| RPTO Enrichment | Daily (batch info), Weekly (static) | Azure Timer / cron |
| Merge + Sync | After every scrape run | Pipeline step |

## Diff Engine

The diff engine compares new scrape results against the previous run:

- **New**: records not seen before
- **Updated**: existing records with changed fields
- **Unchanged**: identical to previous run
- **Stale**: records in previous run but missing from new scrape

Run with `--diff` flag to see changes:
```
──────────────────────────────────────────────────
  Diff Summary
──────────────────────────────────────────────────
  New:       2
  Updated:   5
  Unchanged: 46
  Stale:     0
──────────────────────────────────────────────────
  ↻ Pavaman Aviation Pvt Ltd: changed [courses, facilities]
  ✚ New RPTO Name
```
