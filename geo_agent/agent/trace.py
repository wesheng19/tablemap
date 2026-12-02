"""Traces (DESIGN.md section 3 A): one JSON line per step, one file per session, in data/traces/.

Every line carries the session, turn, variant and prompt version, so any result can be tied to the
exact prompt and build-spec variant that produced it. The evals read these back.
"""

import json
from datetime import datetime, timezone
from pathlib import Path

TRACE_DIR = Path(__file__).resolve().parents[2] / "data" / "traces"


class Tracer:
    def __init__(self, session_id: str, meta: dict, directory: Path = TRACE_DIR):
        directory.mkdir(parents=True, exist_ok=True)
        self.path = directory / f"{session_id}.jsonl"
        self.meta = {"session": session_id, **meta}
        self.turn = 0

    def event(self, kind: str, **data) -> None:
        line = {"ts": datetime.now(timezone.utc).isoformat(timespec="milliseconds"), "turn": self.turn,
                "kind": kind, **self.meta, **data}
        with self.path.open("a") as f:
            f.write(json.dumps(line, default=str, ensure_ascii=False) + "\n")


class NullTracer(Tracer):
    def __init__(self):
        self.meta, self.turn, self.path = {}, 0, None

    def event(self, kind: str, **data) -> None:
        pass
