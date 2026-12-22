"""Tests for deterministic PDF generation and payload validation."""

from pathlib import Path
from typing import Any

import pytest
from qatrace_worker.pdf import build_label_pdf, document_name, pdf_filename


def test_pdf_uses_deterministic_name_and_preserves_serial(
    job_payload: dict[str, Any], tmp_path: Path
) -> None:
    output = build_label_pdf(job_payload, tmp_path)

    assert output.name == "QATrace-PrintJob-42.pdf"
    assert output.read_bytes().startswith(b"%PDF")
    content = output.read_bytes()
    assert b"00123-ABC 45" in content
    assert b"07/15/2026 08:00:00 EDT" in content
    assert document_name(42) == "QATrace-PrintJob-42"
    assert pdf_filename(42) == "QATrace-PrintJob-42.pdf"


def test_pdf_rejects_missing_required_metadata(job_payload: dict[str, Any], tmp_path: Path) -> None:
    del job_payload["label"]["metadata"]["operator_name"]
    with pytest.raises(ValueError, match="operator_name"):
        build_label_pdf(job_payload, tmp_path)


def test_pdf_rejects_non_integer_timestamp(job_payload: dict[str, Any], tmp_path: Path) -> None:
    job_payload["label"]["metadata"]["timestamp"] = "tomorrow"
    with pytest.raises(ValueError, match="timestamp"):
        build_label_pdf(job_payload, tmp_path)
