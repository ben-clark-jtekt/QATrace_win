"""Small authenticated client for the Phase B worker API."""

from typing import Any

import requests


class ApiError(RuntimeError):
    """Expected non-success response from QATrace."""

    def __init__(self, status_code: int, code: str, message: str) -> None:
        super().__init__(f"QATrace API error {status_code} ({code}): {message}")
        self.status_code = status_code
        self.code = code
        self.message = message


class ApiTransportError(RuntimeError):
    """The API request may or may not have reached QATrace."""


class QATraceApiClient:
    def __init__(self, base_url: str, worker_name: str, token: str, timeout: float) -> None:
        self._base_url = base_url.rstrip("/")
        self._timeout = timeout
        self._session = requests.Session()
        self._session.headers.update(
            {
                "X-QATrace-Worker": worker_name,
                "Authorization": f"Bearer {token}",
                "Accept": "application/json",
            }
        )

    def claim_job(self, printer_names: list[str]) -> dict[str, Any] | None:
        response = self._post("/api/printing/worker/jobs/claim/", {"printer_names": printer_names})
        if response.status_code == 204:
            return None
        self._expect(response, {200})
        return self._json(response)

    def report_event(
        self,
        job_id: int,
        event_id: str,
        event_type: str,
        message: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        body: dict[str, Any] = {"event_id": event_id, "event_type": event_type}
        if message is not None:
            body["message"] = message
        if details is not None:
            body["details"] = details
        response = self._post(f"/api/printing/worker/jobs/{job_id}/events/", body)
        self._expect(response, {200, 201})
        return self._json(response)

    def report_outcome(
        self,
        job_id: int,
        event_id: str,
        outcome: str,
        spooler_job_id: int | None = None,
        message: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        body: dict[str, Any] = {"event_id": event_id, "outcome": outcome}
        if spooler_job_id is not None:
            body["spooler_job_id"] = spooler_job_id
        if message is not None:
            body["message"] = message
        if details is not None:
            body["details"] = details
        response = self._post(f"/api/printing/worker/jobs/{job_id}/outcome/", body)
        self._expect(response, {200})
        return self._json(response)

    def _post(self, path: str, payload: dict[str, Any]) -> requests.Response:
        try:
            return self._session.post(
                f"{self._base_url}{path}",
                json=payload,
                timeout=(self._timeout, self._timeout),
            )
        except requests.RequestException as exc:
            raise ApiTransportError(f"QATrace request did not complete safely: {exc}") from exc

    @staticmethod
    def _expect(response: requests.Response, statuses: set[int]) -> None:
        if response.status_code in statuses:
            return
        code = "unexpected_status"
        message = response.text[:500]
        try:
            error = response.json().get("error", {})
            code = str(error.get("code", code))
            message = str(error.get("message", message))
        except ValueError:
            pass
        raise ApiError(response.status_code, code, message)

    @staticmethod
    def _json(response: requests.Response) -> dict[str, Any]:
        try:
            payload = response.json()
        except ValueError as exc:
            raise ApiTransportError("QATrace returned malformed JSON.") from exc
        if not isinstance(payload, dict):
            raise ApiTransportError("QATrace returned an unexpected JSON payload.")
        return payload
