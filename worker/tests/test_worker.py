"""Lifecycle tests using fake API and spooler boundaries."""

from typing import Any
from unittest.mock import Mock

import pytest
from qatrace_worker.api import ApiTransportError
from qatrace_worker.config import WorkerConfig
from qatrace_worker.spooler import SpoolerJob, SubmissionUncertain
from qatrace_worker.state import WorkStateStore
from qatrace_worker.worker import PrintWorker


class FakeApi:
    def __init__(self, job: dict[str, Any] | None = None, outcome_error=None) -> None:
        self.job = job
        self.outcome_error = outcome_error
        self.claims = []
        self.events = []
        self.outcomes = []

    def claim_job(self, printer_names):
        self.claims.append(printer_names)
        return self.job

    def report_event(self, job_id, event_id, event_type, message=None, details=None):
        self.events.append((job_id, event_id, event_type, message, details))
        return {"id": 1, "duplicate": False}

    def report_outcome(
        self, job_id, event_id, outcome, spooler_job_id=None, message=None, details=None
    ):
        self.outcomes.append((job_id, event_id, outcome, spooler_job_id, message, details))
        if self.outcome_error is not None:
            raise self.outcome_error
        return {"status": outcome}


class FakeSpooler:
    def __init__(self, printers=None, jobs=None, submit_error=None) -> None:
        self.printers = printers or ["QA PDF Printer 01"]
        self.jobs = list(jobs or [])
        self.submit_error = submit_error
        self.submissions = []

    def printer_names(self):
        return list(self.printers)

    def find_document(self, printer_name, identity):
        return next(
            (job for job in self.jobs if job.document in {identity, f"{identity}.pdf"}),
            None,
        )

    def submit_pdf(self, sumatra_path, printer_name, pdf_path, copies, timeout_seconds):
        self.submissions.append((printer_name, pdf_path, copies))
        if self.submit_error is not None:
            raise self.submit_error
        self.jobs.append(
            SpoolerJob(91, f"QATrace-PrintJob-{int(pdf_path.stem.rsplit('-', 1)[-1])}.pdf", 8, ())
        )

    def wait_for_document(self, printer_name, identity, timeout_seconds, poll_interval_seconds):
        return self.find_document(printer_name, identity)


def worker(config, api, spooler, states):
    return PrintWorker(config, api, spooler, states)


def test_successful_job_submits_once_reports_and_cleans_up(
    config: WorkerConfig, job_payload, states: WorkStateStore
) -> None:
    api = FakeApi(job_payload)
    spooler = FakeSpooler()

    assert worker(config, api, spooler, states).run_once() is True

    assert api.claims == [["QA PDF Printer 01"]]
    assert len(spooler.submissions) == 1
    assert api.events[0][2] == "document_rendered"
    assert api.outcomes[0][2:4] == ("submitted", 91)
    assert states.load_all() == []
    assert list(config.pdf_dir.iterdir()) == []


def test_existing_spooler_job_suppresses_duplicate_submission(
    config: WorkerConfig, job_payload, states: WorkStateStore
) -> None:
    existing = SpoolerJob(55, "QATrace-PrintJob-42.pdf", 8, ())
    api = FakeApi(job_payload)
    spooler = FakeSpooler(jobs=[existing])

    worker(config, api, spooler, states).run_once()

    assert spooler.submissions == []
    assert api.outcomes[0][2:4] == ("submitted", 55)


def test_uncertain_submission_reports_outcome_unknown_without_retry(
    config: WorkerConfig, job_payload, states: WorkStateStore
) -> None:
    api = FakeApi(job_payload)
    spooler = FakeSpooler(submit_error=SubmissionUncertain("timeout after invocation"))

    worker(config, api, spooler, states).run_once()

    assert len(spooler.submissions) == 1
    assert api.outcomes[0][2] == "outcome_unknown"
    assert states.load_all() == []


def test_failed_pre_submission_validation_reports_failed(
    config: WorkerConfig, job_payload, states: WorkStateStore
) -> None:
    job_payload["label"]["metadata"].pop("line")
    api = FakeApi(job_payload)
    spooler = FakeSpooler()

    worker(config, api, spooler, states).run_once()

    assert spooler.submissions == []
    assert api.outcomes[0][2] == "failed"


def test_invalid_claimed_payload_reports_failure_without_submitting(
    config: WorkerConfig, job_payload, states: WorkStateStore
) -> None:
    job_payload["copies"] = 0
    api = FakeApi(job_payload)
    spooler = FakeSpooler()

    worker(config, api, spooler, states).run_once()

    assert spooler.submissions == []
    assert api.outcomes[0][2] == "failed"


@pytest.mark.parametrize("stage", ["claimed", "rendered", "submission_started", "reporting"])
@pytest.mark.parametrize("claim_expired", [False, True])
def test_restart_quarantines_old_work_and_processes_new_job(
    config: WorkerConfig, states: WorkStateStore, job_payload, stage, claim_expired
) -> None:
    states.save({"job_id": 41, "stage": stage, "claim_expired": claim_expired})
    stale_bytes = states.path_for(41).read_bytes()
    api = FakeApi(job_payload)
    spooler = FakeSpooler(jobs=[SpoolerJob(88, "QATrace-PrintJob-41.pdf", 8, ())])
    spooler.find_document = Mock(wraps=spooler.find_document)
    states.load_all = Mock(side_effect=AssertionError("Old state must not be consumed"))

    assert worker(config, api, spooler, states).run_once() is True

    assert len(spooler.submissions) == 1
    assert spooler.submissions[0][1].name == "QATrace-PrintJob-42.pdf"
    assert all(
        call.args[1] == "QATrace-PrintJob-42" for call in spooler.find_document.call_args_list
    )
    assert [event[0] for event in api.events] == [42]
    assert [outcome[0] for outcome in api.outcomes] == [42]
    quarantined = list((config.work_dir / "quarantine").glob("*/41.json"))
    assert len(quarantined) == 1
    assert quarantined[0].read_bytes() == stale_bytes


def test_corrupt_stale_state_does_not_block_startup(config, states) -> None:
    states.state_dir.mkdir(parents=True)
    (states.state_dir / "broken.json").write_text("not JSON")
    (states.state_dir / "unfinished.tmp").write_text("partial write")
    api = FakeApi()
    spooler = FakeSpooler()
    spooler.find_document = Mock(side_effect=AssertionError("No previous job lookup"))

    assert worker(config, api, spooler, states).run_once() is False

    assert len(api.claims) == 1
    assert api.events == api.outcomes == []
    assert list(states.state_dir.iterdir()) == []
    assert len(list((config.work_dir / "quarantine").glob("*/*"))) == 2


def test_same_session_retries_identical_outcome_without_resubmission(config, states, job_payload):
    api = FakeApi(job_payload, outcome_error=ApiTransportError("network lost"))
    spooler = FakeSpooler()
    instance = worker(config, api, spooler, states)
    with pytest.raises(ApiTransportError):
        instance.run_once()
    first_outcome = api.outcomes[0]
    api.outcome_error = None

    assert instance.run_once() is True

    assert api.outcomes == [first_outcome, first_outcome]
    assert len(spooler.submissions) == 1
    assert len(api.claims) == 1


def test_new_session_does_not_report_previous_unconfirmed_outcome(config, states, job_payload):
    api = FakeApi(job_payload, outcome_error=ApiTransportError("network lost"))
    spooler = FakeSpooler()
    with pytest.raises(ApiTransportError):
        worker(config, api, spooler, states).run_once()
    fresh_api = FakeApi()

    assert worker(config, fresh_api, spooler, states).run_once() is False

    assert fresh_api.outcomes == fresh_api.events == []
    assert len(fresh_api.claims) == 1
    assert len(spooler.submissions) == 1
