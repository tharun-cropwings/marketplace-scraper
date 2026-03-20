# Backend Ingest Contract

> Defines the exact payload shapes the CropWings backend (`ScraperIngestService`) expects from the training pipeline.

## Endpoint

```
POST /api/training/ingest
Authorization: Bearer <CW_SCRAPER_API_KEY>
Content-Type: application/json
```

## Top-Level Payload: `IngestBatchPayload`

```jsonc
{
  "project": "training",
  "source": "marketplace-scraper",
  "batch_id": "scraper-20260321T041000-a1b2c3d4",  // unique per run
  "sync_timestamp": "2026-03-21T04:10:00+00:00",
  "total_records": 53,
  "training_centers": [ /* TrainingCenterPayload[] */ ]
}
```

| Field | Type | Required | Notes |
|-------|------|----------|-------|
| `project` | string | yes | Always `"training"` |
| `source` | string | yes | Always `"marketplace-scraper"` |
| `batch_id` | string | yes | Unique per pipeline run for idempotency |
| `sync_timestamp` | ISO 8601 datetime | yes | UTC timestamp of this sync |
| `total_records` | int | yes | Count of `training_centers` |
| `training_centers` | TrainingCenterPayload[] | yes | Array of center payloads |

## `TrainingCenterPayload`

Maps 1:1 to the backend `TrainingCenter` entity.

```jsonc
{
  // ── Canonical (from DGCA registry — NEVER overwritten by enrichment) ──
  "dgca_approval_number": "RPTO-001-2024",
  "official_name": "Pavaman Aviation Pvt Ltd",
  "status": "Active",               // Active | Suspended | Expired
  "approval_date": "2024-01-15",    // ISO date or null
  "valid_until": "2026-01-14",      // ISO date or null

  // ── Display / enrichment ──
  "display_name": "Pavaman Aviation",
  "description": "DGCA-approved RPTO offering hands-on flying training.",
  "logo_url": null,
  "cover_image_url": null,
  "gallery_urls": [],

  // ── Location ──
  "address": {
    "full_address": "Hyderabad, Telangana",
    "city": "Hyderabad",
    "state": "Telangana",
    "pin": "500001",
    "country": "India"
  },
  "location": {
    "latitude": 17.385,
    "longitude": 78.4867
  },

  // ── Contact ──
  "contact_phone": "+91-9876543210",
  "contact_email": "info@pavaman.in",
  "website_url": "https://www.pavaman.in",

  // ── Enrichment ──
  "facilities": ["Simulator", "Hands-on flying practice", "Expert instructors"],
  "fleet_info": {
    "drone_models": ["DJI Agras T30"],
    "total_count": 5,
    "notes": ""
  },
  "placement_stats": null,

  // ── Courses ──
  "courses": [ /* CoursePayload[] */ ],

  // ── Metadata ──
  "data_source": "DgcaRegistry",     // DgcaRegistry | Scraper | Admin
  "last_scraped_at": "2026-03-21T04:10:00+00:00",
  "is_verified_by_admin": false
}
```

### Canonical vs Enrichment Fields

| Category | Fields | Rule |
|----------|--------|------|
| **Canonical** | `dgca_approval_number`, `official_name`, `status`, `approval_date`, `valid_until` | Set ONLY by DGCA registry scraper. Backend must reject overwrites from `data_source: Scraper`. |
| **Enrichment** | Everything else | Additive. Lists are extended, dicts are deep-merged, scalars fill-if-empty. |

### Status Mapping

| Scraper value | Backend enum |
|---------------|-------------|
| `active` | `Active` |
| `approved` | `Active` |
| `suspended` | `Suspended` |
| `expired` | `Expired` |

## `CoursePayload`

Maps to the backend `Course` entity.

```jsonc
{
  "name": "Remote Pilot Certificate (RPC)",
  "dgca_category": "Small",              // Nano | Micro | Small | Medium | Large | null
  "course_type": "InitialTraining",      // InitialTraining | TypeRating | InstructorRating | Refresher
  "duration_days": 5,
  "theory_hours": null,
  "practical_hours": null,
  "simulator_hours": null,
  "fee_amount": 25000.0,                 // decimal or null
  "fee_currency": "INR",
  "prerequisites": ["Age 18+", "10th Pass"],
  "syllabus_outline": null,
  "includes_exam_prep": false,
  "is_active": true,
  "data_source": "Scraper",
  "last_scraped_at": "2026-03-21T04:10:00+00:00"
}
```

### CourseType Mapping

| Scraper `course_type` | Backend enum |
|----------------------|-------------|
| `initial_training` | `InitialTraining` |
| `type_rating` | `TypeRating` |
| `instructor_rating` | `InstructorRating` |
| `refresher` | `Refresher` |
| `agriculture`, `cinematography`, `mapping`, `maintenance`, `other` | `InitialTraining` (with course name carrying the specialization) |

### DgcaCategory Mapping

| Scraper `dgca_category` | Backend enum |
|-------------------------|-------------|
| `nano` | `Nano` |
| `micro` | `Micro` |
| `small` | `Small` |
| `medium` | `Medium` |
| `large` | `Large` |

## Backend Upsert Logic

The `ScraperIngestService` should:

1. **Match** by `dgca_approval_number` (primary) or `official_name` (fallback)
2. **Create** if no match exists and `data_source` is `DgcaRegistry`
3. **Update** enrichment fields only — never overwrite canonical fields from non-registry sources
4. **Merge courses** by name match — update existing, add new, never delete
5. **Stamp** `LastScrapedAt` from the payload
6. **Log** diff for admin review

## Validation

Run the validation script to check pipeline output:

```bash
python -m pipeline.validate_training                    # basic validation
python -m pipeline.validate_training --strict           # fail on warnings
python -m pipeline.validate_training --emit-payload     # save ingest payload
python -m pipeline.validate_training --verbose          # show sample payload
```

## Files

| File | Purpose |
|------|---------|
| `models/backend_contract.py` | Pydantic models mirroring backend entities |
| `pipeline/payload_builder.py` | Transforms merged records → ingest payloads |
| `pipeline/validate_training.py` | Validation & sanity checks |
| `data/training/backend_ingest_payload.json` | Latest generated ingest payload |
| `tests/fixtures/sample_ingest_payload.json` | Example fixture for integration tests |
