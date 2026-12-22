"""Worker configuration loading and validation."""

import os
import tomllib
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class WorkerConfig:
    api_base_url: str
    worker_name: str
    worker_token: str
    sumatra_path: Path
    work_dir: Path
    poll_interval_seconds: float = 5.0
    request_timeout_seconds: float = 10.0
    job_discovery_timeout_seconds: float = 10.0
    job_poll_interval_seconds: float = 1.0
    submission_timeout_seconds: float = 90.0

    @property
    def state_dir(self) -> Path:
        return self.work_dir / "state"

    @property
    def pdf_dir(self) -> Path:
        return self.work_dir / "pdf"

    @property
    def lock_path(self) -> Path:
        return self.work_dir / "qatrace-worker.lock"


def load_config(path: Path) -> WorkerConfig:
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    required = (
        "api_base_url",
        "worker_name",
        "sumatra_path",
        "work_dir",
    )
    missing = [key for key in required if not isinstance(data.get(key), str) or not data[key]]
    if missing:
        raise ValueError(f"Missing required worker settings: {', '.join(missing)}")

    token_env = data.get("worker_token_env", "QATRACE_WORKER_TOKEN")
    token = os.environ.get(token_env, "")
    if not token:
        raise ValueError(f"Worker token environment variable is not set: {token_env}")

    intervals = {
        "poll_interval_seconds": 5.0,
        "request_timeout_seconds": 10.0,
        "job_discovery_timeout_seconds": 10.0,
        "job_poll_interval_seconds": 1.0,
        "submission_timeout_seconds": 90.0,
    }
    for key, default in intervals.items():
        value = data.get(key, default)
        if isinstance(value, bool) or not isinstance(value, int | float) or value <= 0:
            raise ValueError(f"{key} must be a positive number")
        intervals[key] = float(value)

    return WorkerConfig(
        api_base_url=data["api_base_url"].rstrip("/"),
        worker_name=data["worker_name"],
        worker_token=token,
        sumatra_path=Path(data["sumatra_path"]),
        work_dir=Path(data["work_dir"]),
        **intervals,
    )
