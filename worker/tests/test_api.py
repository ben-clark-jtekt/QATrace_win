"""Tests for authenticated worker API request handling."""

from typing import Any

import pytest
import requests
from qatrace_worker.api import ApiError, ApiTransportError, QATraceApiClient


class FakeResponse:
    def __init__(self, status_code: int, payload: Any = None, text: str = "") -> None:
        self.status_code = status_code
        self._payload = payload
        self.text = text

    def json(self) -> Any:
        if isinstance(self._payload, Exception):
            raise self._payload
        return self._payload


class FakeSession:
    def __init__(self, response=None, exc: Exception | None = None) -> None:
        self.headers = {}
        self.response = response
        self.exc = exc
        self.calls = []

    def post(self, url: str, json: dict, timeout: tuple[float, float]):
        self.calls.append((url, json, timeout))
        if self.exc is not None:
            raise self.exc
        return self.response


def client_with_session(session: FakeSession) -> QATraceApiClient:
    client = QATraceApiClient("https://qatrace.test/", "worker-1", "token", 3.0)
    session.headers.update(client._session.headers)
    client._session = session
    return client


def test_claim_sends_worker_headers_and_printer_names() -> None:
    session = FakeSession(FakeResponse(200, {"id": 42}))
    client = client_with_session(session)

    assert client.claim_job(["Printer A"]) == {"id": 42}
    assert session.headers["X-QATrace-Worker"] == "worker-1"
    assert session.headers["Authorization"] == "Bearer token"
    assert session.calls == [
        (
            "https://qatrace.test/api/printing/worker/jobs/claim/",
            {"printer_names": ["Printer A"]},
            (3.0, 3.0),
        )
    ]


def test_claim_returns_none_for_empty_queue() -> None:
    assert client_with_session(FakeSession(FakeResponse(204))).claim_job(["A"]) is None


def test_api_error_uses_response_error_payload() -> None:
    response = FakeResponse(409, {"error": {"code": "conflict", "message": "retry differs"}})
    with pytest.raises(ApiError, match="conflict"):
        client_with_session(FakeSession(response)).claim_job(["A"])


def test_transport_failure_is_not_treated_as_a_response() -> None:
    session = FakeSession(exc=requests.Timeout("read timed out"))
    with pytest.raises(ApiTransportError):
        client_with_session(session).report_outcome(42, "event", "submitted", 9)


def test_malformed_json_is_an_unsafe_transport_result() -> None:
    session = FakeSession(FakeResponse(200, ValueError("bad json")))
    with pytest.raises(ApiTransportError):
        client_with_session(session).claim_job(["A"])
