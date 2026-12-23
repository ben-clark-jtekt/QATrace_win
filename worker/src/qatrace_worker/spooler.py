"""Windows printer and spooler adapter isolated behind testable methods."""

import importlib
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

JOB_STATUS = {
    0x00000001: "PAUSED",
    0x00000002: "ERROR",
    0x00000004: "DELETING",
    0x00000008: "SPOOLING",
    0x00000010: "PRINTING",
    0x00000020: "OFFLINE",
    0x00000040: "PAPER OUT",
    0x00000080: "PRINTED",
    0x00000100: "DELETED",
    0x00000200: "BLOCKED",
    0x00000400: "USER INTERVENTION",
    0x00000800: "RESTART",
    0x00001000: "COMPLETE",
    0x00002000: "RETAINED",
    0x00004000: "RENDERING LOCALLY",
}
ATTENTION_STATUS = 0x00000002 | 0x00000100 | 0x00000200 | 0x00000400


class SpoolerError(RuntimeError):
    """A known failure before a document could reach the spooler."""


class SubmissionUncertain(RuntimeError):
    """The external print process may already have reached the spooler."""


@dataclass(frozen=True)
class SpoolerJob:
    job_id: int
    document: str
    status: int
    statuses: tuple[str, ...]


class WindowsSpooler:
    def __init__(self, win32print: Any | None = None) -> None:
        self._win32print = win32print or importlib.import_module("win32print")

    def printer_names(self) -> list[str]:
        flags = self._win32print.PRINTER_ENUM_LOCAL | self._win32print.PRINTER_ENUM_CONNECTIONS
        try:
            printers = self._win32print.EnumPrinters(flags, None, 2)
        except Exception as exc:
            raise SpoolerError(f"Unable to enumerate Windows printers: {exc}") from exc
        return [printer["pPrinterName"] for printer in printers]

    def jobs(self, printer_name: str) -> list[SpoolerJob]:
        handle = None
        try:
            handle = self._win32print.OpenPrinter(printer_name)
            raw_jobs = self._win32print.EnumJobs(handle, 0, 999, 2)
        except Exception as exc:
            raise SpoolerError(f"Unable to enumerate queue for {printer_name}: {exc}") from exc
        finally:
            if handle is not None:
                self._win32print.ClosePrinter(handle)
        return [
            SpoolerJob(
                job_id=int(job["JobId"]),
                document=str(job["pDocument"]),
                status=int(job["Status"]),
                statuses=tuple(decode_flags(int(job["Status"]))),
            )
            for job in raw_jobs
        ]

    def find_document(self, printer_name: str, identity: str) -> SpoolerJob | None:
        for job in self.jobs(printer_name):
            if document_matches(job.document, identity):
                return job
        return None

    def wait_for_document(
        self,
        printer_name: str,
        identity: str,
        timeout_seconds: float,
        poll_interval_seconds: float,
    ) -> SpoolerJob | None:
        deadline = time.monotonic() + timeout_seconds
        while True:
            job = self.find_document(printer_name, identity)
            if job is not None or time.monotonic() >= deadline:
                return job
            time.sleep(poll_interval_seconds)

    def submit_pdf(
        self,
        sumatra_path: Path,
        printer_name: str,
        pdf_path: Path,
        copies: int,
        timeout_seconds: float,
    ) -> None:
        if not sumatra_path.is_file():
            raise SpoolerError(f"SumatraPDF executable not found: {sumatra_path}")
        if not pdf_path.is_file():
            raise SpoolerError(f"PDF not found: {pdf_path}")
        if printer_name not in self.printer_names():
            raise SpoolerError(f"Configured printer is unavailable: {printer_name}")

        command = sumatra_command(sumatra_path, printer_name, pdf_path, copies)
        try:
            result = subprocess.run(
                command,
                capture_output=True,
                text=True,
                timeout=timeout_seconds,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise SubmissionUncertain(
                "SumatraPDF timed out after submission may have begun."
            ) from exc
        except OSError as exc:
            raise SpoolerError(f"Unable to start SumatraPDF: {exc}") from exc

        if result.returncode != 0:
            diagnostics = (result.stderr or result.stdout or "").strip()
            raise SubmissionUncertain(
                "SumatraPDF exited unsuccessfully after invocation; spooler state must be "
                f"reconciled. Diagnostics: {diagnostics[:500]}"
            )


def sumatra_command(
    sumatra_path: Path, printer_name: str, pdf_path: Path, copies: int
) -> list[str]:
    return [
        str(sumatra_path),
        "-print-to",
        printer_name,
        "-print-settings",
        f"noscale,copies={copies}",
        "-silent",
        "-exit-when-done",
        str(pdf_path),
    ]


def document_matches(observed_document: str, identity: str) -> bool:
    """Match only deterministic identities Sumatra can expose via pDocument."""
    normalized = observed_document.replace("\\", "/").rsplit("/", 1)[-1]
    return normalized in {identity, f"{identity}.pdf"}


def decode_flags(value: int) -> list[str]:
    if value == 0:
        return ["NO STATUS FLAGS"]
    decoded = [description for flag, description in JOB_STATUS.items() if value & flag]
    return decoded or [f"UNKNOWN 0x{value:08X}"]
