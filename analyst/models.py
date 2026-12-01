"""
Shared models for the Analyst Agent (Diagnosis output contract).

Diagnosis: Output from Analyst Agent
"""

from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from typing import Any, list


@dataclass
class Diagnosis:
    incident_id: str
    diagnosed_at: str          # ISO-8601 UTC
    root_cause: str
    confidence: float          # 0.0 - 1.0
    evidence: list[dict]       # Each item: source, title, score, content
    suggested_fix: str
    risk_level: str            # low | medium | high
    tokens_used: int = 0
    estimated_cost_usd: float = 0.0

    def to_dict(self) -> dict:
        return asdict(self)

    def to_json(self) -> str:
        import json
        return json.dumps(self.to_dict(), default=str)