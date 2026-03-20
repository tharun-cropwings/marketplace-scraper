"""Pipeline helpers for training data post-scrape processing.

Key components:
  - ``diff_engine``: detect changes between scrape runs
  - ``sync_to_backend``: merge canonical + enrichment, prepare backend payload
  - ``payload_builder``: transform merged records → backend ingest contract
  - ``validate_training``: sanity checks & contract validation
"""
