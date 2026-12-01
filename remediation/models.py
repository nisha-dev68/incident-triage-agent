"""
Models used by the Remediation Agent.

RemediationAction: Action proposed for human approval.
"""

from dataclasses import dataclass, field, asdict


@dataclass
class RemediationAction:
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
        import json
        return json.dumps(self.to_dict(), default=str)

    @classmethod
    def from_dict(cls, data: dict) -> "RemediationAction":
        return cls(**data)