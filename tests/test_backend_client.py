"""Unit tests for pipeline.backend_client — HTTP sync to CropWings backend."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from models.backend_contract import IngestBatchPayload, TrainingCenterPayload
from pipeline.backend_client import BackendClient, SyncResult


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

def _sample_payload(n: int = 2) -> IngestBatchPayload:
    centers = [
        TrainingCenterPayload(
            official_name=f"Test RPTO {i}",
            dgca_approval_number=f"RPTO-{i:03d}",
        )
        for i in range(n)
    ]
    return IngestBatchPayload(
        project="training",
        source="test",
        batch_id="test-batch-001",
        training_centers=centers,
        total_records=n,
    )


# ---------------------------------------------------------------------------
# Construction
# ---------------------------------------------------------------------------

class TestClientConstruction:
    def test_default_stub_mode(self):
        client = BackendClient()
        assert client.mode == "stub"

    def test_invalid_mode_raises(self):
        with pytest.raises(ValueError, match="Invalid backend mode"):
            BackendClient(mode="kafka")

    def test_from_config_stub(self):
        config = {
            "project": "training",
            "data_dir": "data/training",
            "backend": {"mode": "stub"},
        }
        client = BackendClient.from_config(config)
        assert client.mode == "stub"

    def test_from_config_api_with_env(self, monkeypatch, tmp_path):
        monkeypatch.setenv("CW_BACKEND_API_URL", "https://test.example.com")
        monkeypatch.setenv("CW_SCRAPER_API_KEY", "test-key-123")
        config = {
            "project": "training",
            "data_dir": str(tmp_path),
            "backend": {"mode": "api"},
        }
        client = BackendClient.from_config(config)
        assert client.mode == "api"
        assert client.api_url == "https://test.example.com"
        assert client.api_key == "test-key-123"

    def test_from_config_api_url_from_yaml(self, tmp_path):
        config = {
            "project": "training",
            "data_dir": str(tmp_path),
            "backend": {
                "mode": "api",
                "api_url": "https://yaml-url.example.com",
                "api_key": "yaml-key",
            },
        }
        client = BackendClient.from_config(config)
        assert client.api_url == "https://yaml-url.example.com"
        assert client.api_key == "yaml-key"


# ---------------------------------------------------------------------------
# Stub mode
# ---------------------------------------------------------------------------

class TestStubMode:
    def test_stub_saves_to_disk(self, tmp_path):
        client = BackendClient(mode="stub", output_dir=tmp_path)
        payload = _sample_payload()
        result = client.send(payload)

        assert result.success
        assert result.mode == "stub"
        assert result.records_accepted == 2

        saved = tmp_path / "backend_ingest_payload.json"
        assert saved.exists()
        data = json.loads(saved.read_text())
        assert data["total_records"] == 2
        assert len(data["training_centers"]) == 2


# ---------------------------------------------------------------------------
# Dry-run mode
# ---------------------------------------------------------------------------

class TestDryRun:
    def test_dry_run_saves_without_posting(self, tmp_path):
        client = BackendClient(mode="api", api_url="https://should-not-call.example.com", dry_run=True, output_dir=tmp_path)
        payload = _sample_payload()
        result = client.send(payload)

        assert result.success
        assert result.dry_run
        assert result.records_accepted == 2
        # File saved
        assert (tmp_path / "backend_ingest_payload.json").exists()


# ---------------------------------------------------------------------------
# API mode
# ---------------------------------------------------------------------------

class TestApiMode:
    def test_api_no_url_fails(self, tmp_path):
        client = BackendClient(mode="api", output_dir=tmp_path)
        result = client.send(_sample_payload())
        assert not result.success
        assert "api_url not configured" in result.error

    @patch("pipeline.backend_client.requests.post")
    def test_api_success(self, mock_post, tmp_path):
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {"accepted": 2, "rejected": 0}
        mock_post.return_value = mock_resp

        client = BackendClient(mode="api", api_url="https://test.example.com", api_key="key", output_dir=tmp_path)
        result = client.send(_sample_payload())

        assert result.success
        assert result.records_accepted == 2
        assert result.status_code == 200

        # Verify request
        call_args = mock_post.call_args
        assert call_args.kwargs["headers"]["Authorization"] == "Bearer key"
        assert "/api/training/ingest" in call_args.args[0]

    @patch("pipeline.backend_client.requests.post")
    def test_api_401_no_retry(self, mock_post, tmp_path):
        mock_resp = MagicMock()
        mock_resp.status_code = 401
        mock_resp.text = "Unauthorized"
        mock_resp.json.side_effect = ValueError
        mock_post.return_value = mock_resp

        client = BackendClient(mode="api", api_url="https://test.example.com", output_dir=tmp_path)
        result = client.send(_sample_payload())

        assert not result.success
        assert result.status_code == 401
        # Should NOT retry on 4xx
        assert mock_post.call_count == 1

    @patch("pipeline.backend_client.requests.post")
    def test_api_500_retries(self, mock_post, tmp_path):
        mock_resp = MagicMock()
        mock_resp.status_code = 500
        mock_resp.text = "Internal Server Error"
        mock_post.return_value = mock_resp

        client = BackendClient(mode="api", api_url="https://test.example.com", output_dir=tmp_path)
        # Patch sleep to avoid actual waits
        with patch("pipeline.backend_client.time.sleep"):
            result = client.send(_sample_payload())

        assert not result.success
        assert mock_post.call_count == client.MAX_RETRIES

    @patch("pipeline.backend_client.requests.post")
    def test_api_timeout_retries(self, mock_post, tmp_path):
        import requests as req
        mock_post.side_effect = req.exceptions.Timeout("timed out")

        client = BackendClient(mode="api", api_url="https://test.example.com", output_dir=tmp_path)
        with patch("pipeline.backend_client.time.sleep"):
            result = client.send(_sample_payload())

        assert not result.success
        assert "Timeout" in result.error
        assert mock_post.call_count == client.MAX_RETRIES


# ---------------------------------------------------------------------------
# GraphQL mode
# ---------------------------------------------------------------------------

class TestGraphqlMode:
    def test_graphql_not_implemented(self, tmp_path):
        client = BackendClient(mode="graphql", output_dir=tmp_path)
        result = client.send(_sample_payload())
        assert not result.success
        assert "not yet implemented" in result.error


# ---------------------------------------------------------------------------
# SyncResult
# ---------------------------------------------------------------------------

class TestSyncResult:
    def test_str_success(self):
        r = SyncResult(success=True, mode="api", records_accepted=53, elapsed_ms=120)
        assert "53 accepted" in str(r)

    def test_str_failure(self):
        r = SyncResult(success=False, mode="api", error="Connection refused", status_code=None)
        assert "Connection refused" in str(r)

    def test_str_dry_run(self):
        r = SyncResult(success=True, mode="api", dry_run=True, payload_path="/tmp/payload.json")
        assert "DRY-RUN" in str(r)
