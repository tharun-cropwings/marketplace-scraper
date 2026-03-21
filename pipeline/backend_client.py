"""HTTP client for posting ingest payloads to the CropWings backend.

Supports three modes (configured in training.yaml → backend.mode):
  - ``stub``  — write payload to disk only (default, safe for dev)
  - ``api``   — POST JSON to ``/api/training/ingest`` (REST endpoint)
  - ``graphql`` — POST via GraphQL mutation (future)

Auth: Bearer token from ``CW_SCRAPER_API_KEY`` env var (or config override).

Usage::

    from pipeline.backend_client import BackendClient

    client = BackendClient.from_config(config)
    result = client.send(ingest_payload)
"""

from __future__ import annotations

import json
import logging
import os
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import requests
from pydantic import BaseModel

from models.backend_contract import IngestBatchPayload

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Result / error types
# ---------------------------------------------------------------------------

@dataclass
class SyncResult:
    """Outcome of a backend sync attempt."""

    success: bool
    mode: str                          # stub | api | graphql
    status_code: int | None = None     # HTTP status if mode=api/graphql
    response_body: dict[str, Any] | None = None
    records_accepted: int = 0
    records_rejected: int = 0
    error: str | None = None
    elapsed_ms: int = 0
    dry_run: bool = False
    payload_path: str | None = None    # where the payload was saved (stub/dry-run)

    def __str__(self) -> str:
        if self.dry_run:
            return f"[DRY-RUN] Payload saved → {self.payload_path}"
        if self.success:
            return (
                f"[{self.mode.upper()}] ✅ {self.records_accepted} accepted, "
                f"{self.records_rejected} rejected ({self.elapsed_ms}ms)"
            )
        return f"[{self.mode.upper()}] ❌ {self.error} (HTTP {self.status_code})"


# ---------------------------------------------------------------------------
# Client
# ---------------------------------------------------------------------------

class BackendClient:
    """Sends ``IngestBatchPayload`` to the CropWings backend."""

    # Retry config
    MAX_RETRIES = 3
    RETRY_BACKOFF = [1, 3, 10]  # seconds

    def __init__(
        self,
        *,
        mode: str = "stub",
        api_url: str = "",
        api_key: str = "",
        timeout: int = 30,
        verify_ssl: bool = True,
        dry_run: bool = False,
        output_dir: Path | None = None,
    ):
        self.mode = mode.lower().strip()
        self.api_url = api_url.rstrip("/")
        self.api_key = api_key
        self.timeout = timeout
        self.verify_ssl = verify_ssl
        self.dry_run = dry_run
        self.output_dir = output_dir or Path("data/training")

        if self.mode not in ("stub", "api", "graphql"):
            raise ValueError(f"Invalid backend mode: {self.mode!r}. Use stub|api|graphql")

    # ── Factory ────────────────────────────────────────────────────────────

    @classmethod
    def from_config(cls, config: dict[str, Any], *, dry_run: bool = False) -> "BackendClient":
        """Build a client from the training YAML config.

        Config shape (``backend:`` section)::

            backend:
              mode: api                # stub | api | graphql
              api_url: https://...     # required when mode=api
              api_key_env: CW_SCRAPER_API_KEY  # env var holding the Bearer token
              timeout: 30
              verify_ssl: true
        """
        backend = config.get("backend", {})
        mode = backend.get("mode", "stub")

        # Resolve API key: explicit value > env var > empty
        api_key = backend.get("api_key", "")
        if not api_key:
            env_var = backend.get("api_key_env", "CW_SCRAPER_API_KEY")
            api_key = os.environ.get(env_var, "")

        api_url = backend.get("api_url", "")
        # Also accept env override
        if not api_url:
            api_url = os.environ.get("CW_BACKEND_API_URL", "")

        from marketplace_scraper.config import get_data_dir
        output_dir = get_data_dir(config)

        return cls(
            mode=mode,
            api_url=api_url,
            api_key=api_key,
            timeout=backend.get("timeout", 30),
            verify_ssl=backend.get("verify_ssl", True),
            dry_run=dry_run,
            output_dir=output_dir,
        )

    # ── Public API ─────────────────────────────────────────────────────────

    def send(self, payload: IngestBatchPayload) -> SyncResult:
        """Send the ingest payload to the configured backend.

        Dispatches to the right handler based on ``self.mode``.
        Always saves the payload to disk regardless of mode.
        """
        # Always persist locally first
        payload_path = self._save_payload(payload)

        if self.dry_run:
            return SyncResult(
                success=True,
                mode=self.mode,
                records_accepted=payload.total_records,
                dry_run=True,
                payload_path=str(payload_path),
            )

        if self.mode == "stub":
            return self._send_stub(payload, payload_path)
        elif self.mode == "api":
            return self._send_api(payload, payload_path)
        elif self.mode == "graphql":
            return self._send_graphql(payload, payload_path)
        else:
            return SyncResult(success=False, mode=self.mode, error=f"Unknown mode: {self.mode}")

    # ── Mode handlers ──────────────────────────────────────────────────────

    def _send_stub(self, payload: IngestBatchPayload, payload_path: Path) -> SyncResult:
        """Stub mode: just save to disk."""
        logger.info("Stub mode — payload saved to %s", payload_path)
        return SyncResult(
            success=True,
            mode="stub",
            records_accepted=payload.total_records,
            payload_path=str(payload_path),
        )

    def _send_api(self, payload: IngestBatchPayload, payload_path: Path) -> SyncResult:
        """REST API mode: POST JSON to ``/api/training/ingest``."""
        if not self.api_url:
            return SyncResult(
                success=False,
                mode="api",
                error="api_url not configured. Set backend.api_url in config or CW_BACKEND_API_URL env var.",
                payload_path=str(payload_path),
            )

        url = f"{self.api_url}/api/training/ingest"
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"

        body = payload.model_dump(mode="json", exclude_none=True)

        last_error: str | None = None
        for attempt in range(self.MAX_RETRIES):
            try:
                t0 = time.monotonic()
                resp = requests.post(
                    url,
                    json=body,
                    headers=headers,
                    timeout=self.timeout,
                    verify=self.verify_ssl,
                )
                elapsed = int((time.monotonic() - t0) * 1000)

                if resp.status_code in (200, 201, 202):
                    resp_data = self._safe_json(resp)
                    return SyncResult(
                        success=True,
                        mode="api",
                        status_code=resp.status_code,
                        response_body=resp_data,
                        records_accepted=resp_data.get("accepted", payload.total_records) if resp_data else payload.total_records,
                        records_rejected=resp_data.get("rejected", 0) if resp_data else 0,
                        elapsed_ms=elapsed,
                        payload_path=str(payload_path),
                    )

                if resp.status_code == 429:
                    # Rate limited — respect Retry-After if present
                    retry_after = int(resp.headers.get("Retry-After", self.RETRY_BACKOFF[min(attempt, len(self.RETRY_BACKOFF) - 1)]))
                    logger.warning("Rate limited (429). Retrying in %ds...", retry_after)
                    time.sleep(retry_after)
                    last_error = f"Rate limited (429)"
                    continue

                if resp.status_code >= 500:
                    wait = self.RETRY_BACKOFF[min(attempt, len(self.RETRY_BACKOFF) - 1)]
                    logger.warning("Server error (%d). Retrying in %ds...", resp.status_code, wait)
                    time.sleep(wait)
                    last_error = f"HTTP {resp.status_code}: {resp.text[:200]}"
                    continue

                # 4xx (non-429) — don't retry
                return SyncResult(
                    success=False,
                    mode="api",
                    status_code=resp.status_code,
                    response_body=self._safe_json(resp),
                    error=f"HTTP {resp.status_code}: {resp.text[:500]}",
                    elapsed_ms=elapsed,
                    payload_path=str(payload_path),
                )

            except requests.exceptions.Timeout:
                last_error = f"Timeout after {self.timeout}s"
                logger.warning("Request timed out (attempt %d/%d)", attempt + 1, self.MAX_RETRIES)
            except requests.exceptions.ConnectionError as exc:
                last_error = f"Connection error: {exc}"
                logger.warning("Connection error (attempt %d/%d): %s", attempt + 1, self.MAX_RETRIES, exc)

            if attempt < self.MAX_RETRIES - 1:
                wait = self.RETRY_BACKOFF[min(attempt, len(self.RETRY_BACKOFF) - 1)]
                time.sleep(wait)

        return SyncResult(
            success=False,
            mode="api",
            error=f"All {self.MAX_RETRIES} attempts failed. Last: {last_error}",
            payload_path=str(payload_path),
        )

    def _send_graphql(self, payload: IngestBatchPayload, payload_path: Path) -> SyncResult:
        """GraphQL mode: POST mutation to HotChocolate endpoint.

        Not yet implemented — placeholder for when the backend exposes a
        ``upsertTrainingCenters`` mutation.
        """
        return SyncResult(
            success=False,
            mode="graphql",
            error="GraphQL sync not yet implemented. Use mode=api or mode=stub.",
            payload_path=str(payload_path),
        )

    # ── Helpers ─────────────────────────────────────────────────────────────

    def _save_payload(self, payload: IngestBatchPayload) -> Path:
        """Persist the ingest payload to disk."""
        self.output_dir.mkdir(parents=True, exist_ok=True)
        path = self.output_dir / "backend_ingest_payload.json"
        data = payload.model_dump(mode="json", exclude_none=True)
        path.write_text(
            json.dumps(data, indent=2, ensure_ascii=False, default=str),
            encoding="utf-8",
        )
        return path

    @staticmethod
    def _safe_json(resp: requests.Response) -> dict[str, Any] | None:
        try:
            return resp.json()
        except (ValueError, json.JSONDecodeError):
            return None
