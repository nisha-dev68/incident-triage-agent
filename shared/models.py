"""
Shared data models for the Incident Triage pipeline.

These are the contracts BETWEEN agents. Change carefully.

    Watcher  --IncidentEvent-->  Analyst  --Diagnosis-->  Remediation
"""

from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from typing import Any, Optional
import hashlib
import json


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


# ---------------------------------------------------------------------------
# Watcher -> Analyst
# ---------------------------------------------------------------------------
@dataclass
class IncidentEvent:
    """An anomaly detected by the Watcher Agent."""

    incident_id: str          # "inc_20261201_143012_latency_spike_ab12cd"
    detected_at: str          # ISO-8601 UTC
    service: str              # "order-api"

    event_type: str           # error_spike | latency_spike | memory_growth | cost_spike
    severity: str             # critical | high | medium | low
    metric: str               # "p99_latency_ms"
    value: float              # observed value
    threshold: float          # threshold that was crossed
    description: str

    context: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict:
        return asdict(self)

    def to_json(self) -> str:
        return json.dumps(self.to_dict())

    @classmethod
    def from_dict(cls, data: dict) -> "IncidentEvent":
        return cls(**data)


# ---------------------------------------------------------------------------
# Analyst -> Remediation
# ---------------------------------------------------------------------------
@dataclass
class Evidence:
    """One piece of supporting evidence for a diagnosis."""
    source: str               # "runbook" | "commit" | "incident"
    title: str
    score: float              # retrieval similarity 0..1
    content: str              # excerpt used


@dataclass
class Diagnosis:
    """Root-cause analysis produced by the Analyst Agent."""

    incident_id: str
    diagnosed_at: str

    root_cause: str
    confidence: float         # 0..1
    evidence: list = field(default_factory=list)   # list[Evidence] or list[dict]

    suggested_fix: str = ""
    risk_level: str = "low"   # low | medium | high

    # Cost accounting (Operate pillar evidence)
    tokens_used: int = 0
    estimated_cost_usd: float = 0.0

    def to_dict(self) -> dict:
        return asdict(self)

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), default=str)

    @classmethod
    def from_dict(cls, data: dict) -> "Diagnosis":
        """Rebuild a Diagnosis from JSON (evidence may be plain dicts)."""
        known = {
            "incident_id", "diagnosed_at", "root_cause", "confidence",
            "evidence", "suggested_fix", "risk_level", "tokens_used",
            "estimated_cost_usd",
        }
        filtered = {k: v for k, v in data.items() if k in known}
        return cls(**filtered)


# ---------------------------------------------------------------------------
# Remediation -> GitHub / Slack
# ---------------------------------------------------------------------------
@dataclass
class RemediationAction:
    """A concrete remediation proposal awaiting human approval."""

    incident_id: str
    created_at: str

    action_type: str          # pr_comment | escalate | none
    title: str
    body: str
    diff: str = ""

    requires_approval: bool = True
    auto_merge_on_approval: bool = False

    def to_dict(self) -> dict:
        return asdict(self)

    def to_json(self) -> str:
        return json.dumps(self.to_dict())


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def make_incident_id(event_type: str) -> str:
    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    digest = hashlib.sha256(f"{ts}:{event_type}".encode()).hexdigest()[:6]
    return f"inc_{ts}_{event_type}_{digest}"
