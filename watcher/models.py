"""
Shared data models for the Incident Triage pipeline.

IncidentEvent: Watcher -> Analyst
This schema is the contract between agents. Do not change without updating
analyst/models.py and remediation/models.py.
"""

from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from typing import Any, Optional
import json


@dataclass
class IncidentEvent:
    """An anomaly detected by the Watcher Agent."""

    # Identity
    incident_id: str                      # e.g. "inc_20261201_143012_err_spike"
    detected_at: str                      # ISO-8601 UTC
    service: str                          # e.g. "order-api"

    # Classification
    event_type: str                       # error_spike | latency_spike | memory_growth | cost_spike
    severity: str                         # critical | high | medium | low
    metric: str                           # e.g. "p99_latency_ms", "error_rate"
    value: float                          # observed value
    threshold: float                      # configured threshold crossed

    # Human-readable
    description: str

    # Evidence for the Analyst
    context: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict:
        return asdict(self)

    def to_json(self) -> str:
        return json.dumps(self.to_dict())

    @classmethod
    def from_dict(cls, data: dict) -> "IncidentEvent":
        return cls(**data)


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def make_incident_id(event_type: str, seen_type: Optional[str] = None) -> str:
    """Stable-ish unique ID: timestamp + event type + short hash."""
    import hashlib
    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    seed = f"{ts}:{event_type}:{seen_type or ''}"
    short = hashlib.sha256(seed.encode()).hexdigest()[:6]
    return f"inc_{ts}_{event_type}_{short}"
