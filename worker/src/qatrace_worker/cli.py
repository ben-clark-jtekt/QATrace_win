"""Command-line entry point for the manually launched worker."""

import argparse
import logging
from pathlib import Path

from .api import QATraceApiClient
from .config import load_config
from .lock import WorkerLock
from .spooler import WindowsSpooler
from .state import WorkStateStore
from .worker import PrintWorker


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="QATrace Windows PDF print worker")
    parser.add_argument("--config", type=Path, required=True, help="Path to worker TOML config")
    parser.add_argument("--once", action="store_true", help="Process at most one polling cycle")
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    config = load_config(args.config)
    config.pdf_dir.mkdir(parents=True, exist_ok=True)
    config.state_dir.mkdir(parents=True, exist_ok=True)

    api = QATraceApiClient(
        config.api_base_url,
        config.worker_name,
        config.worker_token,
        config.request_timeout_seconds,
    )
    worker = PrintWorker(config, api, WindowsSpooler(), WorkStateStore(config.state_dir))
    with WorkerLock(config.lock_path):
        worker.run(once=args.once)
    return 0
