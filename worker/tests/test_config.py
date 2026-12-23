"""Tests for worker TOML configuration and token handling."""

from pathlib import Path

import pytest
from qatrace_worker.config import load_config


def test_load_config_reads_token_only_from_environment(tmp_path: Path, monkeypatch) -> None:
    config_path = tmp_path / "worker.toml"
    config_path.write_text(
        """
api_base_url = "https://qatrace.test/"
worker_name = "station-01"
worker_token_env = "TEST_WORKER_TOKEN"
sumatra_path = "C:/Tools/SumatraPDF.exe"
work_dir = "C:/QATrace/work"
poll_interval_seconds = 2
""",
        encoding="utf-8",
    )
    monkeypatch.setenv("TEST_WORKER_TOKEN", "token-value")

    config = load_config(config_path)

    assert config.api_base_url == "https://qatrace.test"
    assert config.worker_token == "token-value"
    assert config.poll_interval_seconds == 2.0


def test_load_config_rejects_missing_token(tmp_path: Path, monkeypatch) -> None:
    config_path = tmp_path / "worker.toml"
    config_path.write_text(
        """
api_base_url = "https://qatrace.test"
worker_name = "station-01"
worker_token_env = "MISSING_TEST_TOKEN"
sumatra_path = "C:/Tools/SumatraPDF.exe"
work_dir = "C:/QATrace/work"
""",
        encoding="utf-8",
    )
    monkeypatch.delenv("MISSING_TEST_TOKEN", raising=False)

    with pytest.raises(ValueError, match="MISSING_TEST_TOKEN"):
        load_config(config_path)
