"""Append-only JSONL audit trace.

Every run writes one JSON object per line: timestamp, run id, step,
event, detail and the decision taken. The trace is the agent's memory of
what it did and why — a human can replay the whole review from it.

Secrets are redacted before writing (same patterns as risk.py). The
trace file is append-only from the agent's side: it never rewrites or
deletes earlier records.
"""
from __future__ import annotations

import json
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path

_SECRET_VALUE = re.compile(
    r"(AKIA[0-9A-Z]{16}|ghp_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|"
    r"gho_[A-Za-z0-9]{20,}|xox[baprs]-[A-Za-z0-9-]{10,}|"
    r"sk-(live|proj)-[A-Za-z0-9]{10,}|AGW-CANARY-[0-9A-Z]{4})"
)


def redact(text: str) -> str:
    if not isinstance(text, str):
        text = str(text)
    return _SECRET_VALUE.sub("[REDACTED]", text)


class Trace:
    def __init__(self, path: str | Path | None, run_id: str | None = None):
        self.run_id = run_id or uuid.uuid4().hex[:12]
        self.path = Path(path) if path else None
        self.seq = 0
        self._fh = None
        if self.path is not None:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self._fh = self.path.open("a", encoding="utf-8")

    def record(self, step: str, event: str, detail=None,
               decision: str | None = None) -> dict:
        self.seq += 1
        rec = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "run_id": self.run_id,
            "seq": self.seq,
            "step": step,
            "event": event,
            "detail": json.loads(json.dumps(detail, default=str))
            if detail is not None else None,
            "decision": decision,
        }
        line = json.dumps(rec, ensure_ascii=False, default=str)
        line = redact(line)
        if self._fh is not None:
            self._fh.write(line + "\n")
            self._fh.flush()
        return rec

    def close(self) -> None:
        if self._fh is not None:
            self._fh.close()
            self._fh = None
