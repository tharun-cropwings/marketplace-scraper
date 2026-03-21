#!/usr/bin/env bash
# ──────────────────────────────────────────────────────────────
# dev_sync.sh — End-to-end training sync for local development
#
# Runs the full pipeline: seed → merge → validate → POST to backend
#
# Prerequisites:
#   1. Python venv active (source .venv/bin/activate)
#   2. .env file configured (cp .env.example .env && edit)
#   3. CropWings backend running locally (dotnet run)
#
# Usage:
#   ./scripts/dev_sync.sh                 # full: merge + validate + POST
#   ./scripts/dev_sync.sh --dry-run       # everything except the actual POST
#   ./scripts/dev_sync.sh --merge-only    # just merge existing data files
#   ./scripts/dev_sync.sh --validate-only # just validate existing payload
# ──────────────────────────────────────────────────────────────
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
ROOT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
cd "$ROOT_DIR"

# ── Load .env if present ──
if [ -f .env ]; then
    echo "  📋 Loading .env..."
    set -a
    source .env
    set +a
fi

CONFIG="configs/training.yaml"
DRY_RUN=""
MERGE_ONLY=""
VALIDATE_ONLY=""

for arg in "$@"; do
    case "$arg" in
        --dry-run)     DRY_RUN="--dry-run" ;;
        --merge-only)  MERGE_ONLY=1 ;;
        --validate-only) VALIDATE_ONLY=1 ;;
        --help|-h)
            echo "Usage: $0 [--dry-run] [--merge-only] [--validate-only]"
            exit 0
            ;;
    esac
done

echo ""
echo "═══════════════════════════════════════════════════════════"
echo "  🛩  CropWings Training — Dev Sync"
echo "═══════════════════════════════════════════════════════════"
echo ""
echo "  Config:  $CONFIG"
echo "  Backend: ${CW_BACKEND_API_URL:-not set}"
echo "  API Key: ${CW_SCRAPER_API_KEY:+****${CW_SCRAPER_API_KEY: -4}}"
echo ""

# ── Step 1: Merge (from existing scraped data or seed) ──
if [ -z "$VALIDATE_ONLY" ]; then
    echo "──────────────────────────────────────────────────────────"
    echo "  Step 1/3: Merge canonical + enrichment data"
    echo "──────────────────────────────────────────────────────────"
    python -m pipeline.sync_to_backend -c "$CONFIG" --diff
    echo ""
fi

# ── Step 2: Validate ──
echo "──────────────────────────────────────────────────────────"
echo "  Step 2/3: Validate merged payload against backend contract"
echo "──────────────────────────────────────────────────────────"
python -m pipeline.validate_training -c "$CONFIG" --emit-payload
echo ""

if [ -n "$MERGE_ONLY" ] || [ -n "$VALIDATE_ONLY" ]; then
    echo "  ℹ️  Stopping here (--merge-only / --validate-only)"
    exit 0
fi

# ── Step 3: POST to backend ──
echo "──────────────────────────────────────────────────────────"
echo "  Step 3/3: Sync to backend"
echo "──────────────────────────────────────────────────────────"
if [ -z "${CW_BACKEND_API_URL:-}" ]; then
    echo "  ⚠ CW_BACKEND_API_URL not set — running in stub mode (disk only)"
    python -m pipeline.sync_to_backend -c "$CONFIG" --post
else
    python -m pipeline.sync_to_backend -c "$CONFIG" --post $DRY_RUN
fi

echo ""
echo "═══════════════════════════════════════════════════════════"
echo "  ✅ Dev sync complete"
echo "═══════════════════════════════════════════════════════════"
echo ""
echo "  Output files:"
echo "    data/training/merged_rpto.json             ← merged scraper output"
echo "    data/training/backend_ingest_payload.json  ← ready-to-POST payload"
echo ""
