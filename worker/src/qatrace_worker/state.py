"""Current-session diagnostic state, quarantined without consumption on restart."""

import json
import os
from pathlib import Path
from typing import Any
from uuid import uuid4


class WorkStateStore:
    def __init__(self, state_dir: Path) -> None:
        self.state_dir = state_dir

    def start_session(self) -> None:
        if self.state_dir.exists():
            quarantine = self.state_dir.parent / "quarantine"
            quarantine.mkdir(parents=True, exist_ok=True)
            self.state_dir.rename(quarantine / f"state-{uuid4().hex}")
        self.state_dir.mkdir(parents=True, exist_ok=True)

    def load_all(self) -> list[dict[str, Any]]:
        if not self.state_dir.exists():
            return []
        states = []
        for path in sorted(self.state_dir.glob("*.json")):
            try:
                payload = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                payload = {"state_path": str(path), "stage": "corrupt"}
            payload.setdefault("state_path", str(path))
            states.append(payload)
        return states

    def path_for(self, job_id: int) -> Path:
        return self.state_dir / f"{job_id}.json"

    def save(self, state: dict[str, Any]) -> None:
        job_id = int(state["job_id"])
        self.state_dir.mkdir(parents=True, exist_ok=True)
        target = self.path_for(job_id)
        temporary = target.with_suffix(".tmp")
        temporary.write_text(json.dumps(state, indent=2, sort_keys=True), encoding="utf-8")
        os.replace(temporary, target)

    def clear(self, job_id: int) -> None:
        self.path_for(job_id).unlink(missing_ok=True)
