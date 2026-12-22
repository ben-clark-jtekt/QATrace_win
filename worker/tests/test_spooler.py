"""Tests for Windows spooler behavior with pywin32 and subprocess mocked."""

import subprocess
from pathlib import Path

import pytest
from qatrace_worker import spooler as spooler_module
from qatrace_worker.spooler import (
    SpoolerError,
    SubmissionUncertain,
    WindowsSpooler,
    document_matches,
    sumatra_command,
)


class FakeWin32Print:
    PRINTER_ENUM_LOCAL = 1
    PRINTER_ENUM_CONNECTIONS = 2

    def __init__(self) -> None:
        self.jobs = []
        self.closed = 0

    def EnumPrinters(self, flags, name, level):
        return [{"pPrinterName": "QA PDF Printer 01"}, {"pPrinterName": "Other Printer"}]

    def OpenPrinter(self, printer_name):
        if printer_name != "QA PDF Printer 01":
            raise RuntimeError("printer missing")
        return "handle"

    def EnumJobs(self, handle, first, count, level):
        return list(self.jobs)

    def ClosePrinter(self, handle):
        self.closed += 1


def test_printer_enumeration_uses_exact_windows_names() -> None:
    adapter = WindowsSpooler(FakeWin32Print())
    assert adapter.printer_names() == ["QA PDF Printer 01", "Other Printer"]


def test_jobs_decode_status_and_always_close_handle() -> None:
    win32 = FakeWin32Print()
    win32.jobs.append({"JobId": 77, "pDocument": "QATrace-PrintJob-42.pdf", "Status": 0x10})
    job = WindowsSpooler(win32).find_document("QA PDF Printer 01", "QATrace-PrintJob-42")

    assert job is not None
    assert job.job_id == 77
    assert job.statuses == ("PRINTING",)
    assert win32.closed == 1


def test_document_matching_accepts_identity_or_pdf_basename_only() -> None:
    assert document_matches("QATrace-PrintJob-42", "QATrace-PrintJob-42")
    assert document_matches("QATrace-PrintJob-42.pdf", "QATrace-PrintJob-42")
    assert document_matches("C:\\temp\\QATrace-PrintJob-42.pdf", "QATrace-PrintJob-42")
    assert not document_matches("QATrace-PrintJob-42 copy.pdf", "QATrace-PrintJob-42")


def test_sumatra_command_uses_exact_printer_pdf_and_copies(tmp_path: Path) -> None:
    command = sumatra_command(
        tmp_path / "SumatraPDF.exe", "QA PDF Printer 01", tmp_path / "job.pdf", 3
    )
    assert command == [
        str(tmp_path / "SumatraPDF.exe"),
        "-print-to",
        "QA PDF Printer 01",
        "-print-settings",
        "noscale,copies=3",
        "-silent",
        "-exit-when-done",
        str(tmp_path / "job.pdf"),
    ]


def test_missing_sumatra_is_known_pre_submission_failure(tmp_path: Path) -> None:
    adapter = WindowsSpooler(FakeWin32Print())
    with pytest.raises(SpoolerError, match="SumatraPDF"):
        adapter.submit_pdf(tmp_path / "missing.exe", "QA PDF Printer 01", tmp_path / "x.pdf", 1, 1)


def test_nonzero_process_result_is_uncertain(monkeypatch, tmp_path: Path) -> None:
    sumatra = tmp_path / "SumatraPDF.exe"
    pdf = tmp_path / "job.pdf"
    sumatra.write_text("exe")
    pdf.write_bytes(b"%PDF")
    monkeypatch.setattr(
        spooler_module.subprocess,
        "run",
        lambda *args, **kwargs: subprocess.CompletedProcess(args[0], 2, "", "failed"),
    )
    with pytest.raises(SubmissionUncertain):
        WindowsSpooler(FakeWin32Print()).submit_pdf(sumatra, "QA PDF Printer 01", pdf, 1, 1)


def test_process_timeout_is_uncertain(monkeypatch, tmp_path: Path) -> None:
    sumatra = tmp_path / "SumatraPDF.exe"
    pdf = tmp_path / "job.pdf"
    sumatra.write_text("exe")
    pdf.write_bytes(b"%PDF")

    def timeout(*args, **kwargs):
        raise subprocess.TimeoutExpired(args[0], kwargs["timeout"])

    monkeypatch.setattr(spooler_module.subprocess, "run", timeout)
    with pytest.raises(SubmissionUncertain):
        WindowsSpooler(FakeWin32Print()).submit_pdf(sumatra, "QA PDF Printer 01", pdf, 1, 1)
