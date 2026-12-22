"""Shared worker test fixtures."""

from pathlib import Path
from typing import Any

import pytest
from qatrace_worker.config import WorkerConfig
from qatrace_worker.state import WorkStateStore


@pytest.fixture
def config(tmp_path: Path) -> WorkerConfig:
    return WorkerConfig(
        api_base_url="https://qatrace.test",
        worker_name="print-station-01",
        worker_token="secret-token",
        sumatra_path=tmp_path / "SumatraPDF.exe",
        work_dir=tmp_path,
        poll_interval_seconds=0.01,
        request_timeout_seconds=1.0,
        job_discovery_timeout_seconds=0.01,
        job_poll_interval_seconds=0.001,
        submission_timeout_seconds=1.0,
    )


@pytest.fixture
def job_payload() -> dict[str, Any]:
    return {
        "id": 42,
        "document_name": "QATrace-PrintJob-42",
        "status": "sending",
        "copies": 2,
        "printer": {"id": 1, "name": "QA PDF Printer 01"},
        "label": {
            "id": 7,
            "serial_number": "00123-ABC 45",
            "metadata_version": 1,
            "metadata": {
                "line": "JF1",
                "shift": "1st",
                "operator_name": "operator1",
                "timestamp": 1784116800,
            },
        },
        "spooler_job_id": None,
    }


@pytest.fixture
def states(config: WorkerConfig) -> WorkStateStore:
    return WorkStateStore(config.state_dir)
