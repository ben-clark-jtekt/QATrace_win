"""Controlled claim/render/submit/report lifecycle for one worker process."""

import logging
import time
from pathlib import Path
from typing import Any

from .api import ApiError, ApiTransportError, QATraceApiClient
from .config import WorkerConfig
from .pdf import build_label_pdf, document_name
from .spooler import SpoolerError, SubmissionUncertain, WindowsSpooler
from .state import WorkStateStore

LOGGER = logging.getLogger(__name__)


class PrintWorker:
    def __init__(
        self,
        config: WorkerConfig,
        api: QATraceApiClient,
        spooler: WindowsSpooler,
        states: WorkStateStore,
    ) -> None:
        self.config = config
        self.api = api
        self.spooler = spooler
        self.states = states
        self._shutdown = False
        self._session_started = False
        self._pending_outcome: tuple[dict[str, Any], str, int | None, str] | None = None

    def run(self, *, once: bool = False) -> None:
        while not self._shutdown:
            try:
                processed = self.run_once()
            except (ApiError, ApiTransportError, SpoolerError) as exc:
                LOGGER.warning("Worker cycle did not complete: %s", exc)
                processed = False
            if once:
                return
            if not processed:
                time.sleep(self.config.poll_interval_seconds)

    def run_once(self) -> bool:
        if not self._session_started:
            self.states.start_session()
            self._session_started = True
        if self._pending_outcome is not None:
            self._report_outcome(*self._pending_outcome)
            return True

        printer_names = self.spooler.printer_names()
        if not printer_names:
            LOGGER.warning("No Windows printers are available to this worker.")
            return False

        job = self.api.claim_job(printer_names)
        if job is None:
            return False
        self._process_claimed_job(job)
        return True

    def _process_claimed_job(self, job: dict[str, Any]) -> None:
        try:
            job_id, printer_name, copies = _claim_fields(job)
        except ValueError as exc:
            job_id = job.get("id")
            if isinstance(job_id, bool) or not isinstance(job_id, int) or job_id < 1:
                raise
            state = {
                "job_id": job_id,
                "document_name": document_name(job_id),
                "printer_name": "",
                "stage": "claimed",
                "rendered_event_id": f"qatrace-job-{job_id}-rendered",
                "outcome_event_id": f"qatrace-job-{job_id}-outcome",
            }
            self.states.save(state)
            self._report_outcome(state, "failed", None, f"Invalid claimed job payload: {exc}")
            return

        identity = str(job.get("document_name") or document_name(job_id))
        state = {
            "job_id": job_id,
            "document_name": identity,
            "printer_name": printer_name,
            "stage": "claimed",
            "rendered_event_id": f"qatrace-job-{job_id}-rendered",
            "outcome_event_id": f"qatrace-job-{job_id}-outcome",
        }
        self.states.save(state)
        LOGGER.info("Processing print job %s for printer %s", job_id, printer_name)

        try:
            if printer_name not in self.spooler.printer_names():
                raise SpoolerError(f"Claimed printer is unavailable locally: {printer_name}")
            pdf_path = build_label_pdf(job, self.config.pdf_dir)
            state.update({"stage": "rendered", "pdf_path": str(pdf_path)})
            self.states.save(state)
            self._report_rendered(state)
            self._submit_or_reconcile(state, copies)
        except (OSError, ValueError, SpoolerError) as exc:
            self._report_outcome(state, "failed", None, f"Submission did not reach Windows: {exc}")
        except SubmissionUncertain as exc:
            self._report_outcome(state, "outcome_unknown", None, str(exc))

    def _submit_or_reconcile(self, state: dict[str, Any], copies: int) -> None:
        printer_name = str(state["printer_name"])
        identity = str(state["document_name"])
        pdf_path = Path(str(state["pdf_path"]))

        existing = self.spooler.find_document(printer_name, identity)
        if existing is not None:
            self._report_outcome(
                state,
                "submitted",
                existing.job_id,
                "Existing spooler job found; duplicate submission suppressed.",
            )
            return

        state["stage"] = "submission_started"
        self.states.save(state)
        self.spooler.submit_pdf(
            self.config.sumatra_path,
            printer_name,
            pdf_path,
            copies,
            self.config.submission_timeout_seconds,
        )
        observed = self.spooler.wait_for_document(
            printer_name,
            identity,
            self.config.job_discovery_timeout_seconds,
            self.config.job_poll_interval_seconds,
        )
        if observed is None:
            self._report_outcome(
                state,
                "outcome_unknown",
                None,
                "SumatraPDF completed, but the deterministic document was not observed.",
            )
            return
        if observed.status & (0x00000002 | 0x00000100 | 0x00000200 | 0x00000400):
            self._report_outcome(
                state,
                "failed",
                observed.job_id,
                f"Spooler job requires attention: {', '.join(observed.statuses)}",
            )
            return
        self._report_outcome(
            state,
            "submitted",
            observed.job_id,
            "Document accepted by the Windows print queue.",
        )

    def _report_rendered(self, state: dict[str, Any]) -> None:
        try:
            self.api.report_event(
                int(state["job_id"]),
                str(state["rendered_event_id"]),
                "document_rendered",
                "PDF document generated",
                {"document_name": state["document_name"]},
            )
            state["rendered_reported"] = True
            self.states.save(state)
        except ApiTransportError:
            LOGGER.warning("Rendered event for job %s could not be confirmed.", state["job_id"])

    def _report_outcome(
        self,
        state: dict[str, Any],
        outcome: str,
        spooler_job_id: int | None,
        message: str,
    ) -> None:
        self._pending_outcome = (state, outcome, spooler_job_id, message)
        self.api.report_outcome(
            int(state["job_id"]),
            str(state["outcome_event_id"]),
            outcome,
            spooler_job_id=spooler_job_id,
            message=message,
            details={"document_name": state["document_name"]},
        )
        self._pending_outcome = None
        self._cleanup_state(state)

    def _cleanup_state(self, state: dict[str, Any]) -> None:
        job_id = int(state["job_id"])
        pdf_path = state.get("pdf_path")
        if pdf_path:
            Path(str(pdf_path)).unlink(missing_ok=True)
        self.states.clear(job_id)

    def shutdown(self) -> None:
        self._shutdown = True


def _claim_fields(job: dict[str, Any]) -> tuple[int, str, int]:
    job_id = job.get("id")
    printer = job.get("printer")
    printer_name = printer.get("name") if isinstance(printer, dict) else None
    copies = job.get("copies")
    if isinstance(job_id, bool) or not isinstance(job_id, int) or job_id < 1:
        raise ValueError("Claimed job payload requires a positive integer id")
    if not isinstance(printer_name, str) or not printer_name:
        raise ValueError("Claimed job payload requires printer.name")
    if isinstance(copies, bool) or not isinstance(copies, int) or copies < 1:
        raise ValueError("Claimed job payload requires a positive integer copies")
    return job_id, printer_name, copies
