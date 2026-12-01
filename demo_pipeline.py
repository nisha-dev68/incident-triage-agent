#!/usr/bin/env python3
"""
End-to-end demo of the Incident Triage pipeline.

Runs without Docker / Prometheus / GitHub / Slack by using the seeded
message bus. Exercises:

    IncidentEvent -> Analyst -> Diagnosis -> Remediation -> RemediationAction

Usage:
    python demo_pipeline.py

Output files:
    analyst/diagnoses.jsonl
    remediation/actions.jsonl
"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from shared.models import IncidentEvent, Diagnosis
from analyst.agent import diagnose
from remediation.agent import process_diagnosis


def load_demo_events() -> list[IncidentEvent]:
    bus = ROOT / "watcher" / "message_bus.jsonl"
    if not bus.exists():
        print(f"ERROR: no message bus at {bus}")
        sys.exit(1)

    events = []
    for line in bus.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            events.append(IncidentEvent.from_dict(json.loads(line)))
        except json.JSONDecodeError as exc:
            print(f"  skip malformed line: {exc}")
    return events


def main() -> None:
    # Start from a clean slate so the demo is repeatable
    for f in [
        ROOT / "analyst" / "diagnoses.jsonl",
        ROOT / "remediation" / "actions.jsonl",
    ]:
        if f.exists():
            f.unlink()

    events = load_demo_events()
    print(f"\n=== Incident Triage Pipeline Demo ===")
    print(f"Loaded {len(events)} incident(s) from message bus\n")

    if not events:
        print("No incidents to process.")
        return

    diagnoses: list[Diagnosis] = []

    for i, incident in enumerate(events, 1):
        print(f"--- [{i}/{len(events)}] {incident.incident_id} ---")
        print(f"    Type:     {incident.event_type} ({incident.severity})")
        print(f"    Metric:   {incident.metric}={incident.value} (threshold {incident.threshold})")

        # ANALYST: produce diagnosis
        diagnose(incident)

    # Read back the diagnoses the analyst emitted
    diag_file = ROOT / "analyst" / "diagnoses.jsonl"
    if diag_file.exists():
        for line in diag_file.read_text().splitlines():
            if line.strip():
                diagnoses.append(Diagnosis.from_dict(json.loads(line)))

    print(f"\n=== Remediation ===")
    for d in diagnoses:
        print(f"--- {d.incident_id} ---")
        print(f"    Root cause:  {d.root_cause[:90]}")
        print(f"    Confidence:  {d.confidence:.0%}")
        print(f"    Risk:        {d.risk_level}")
        print(f"    Fix:         {d.suggested_fix[:80]}")
        # REMEDIATION: generate action
        process_diagnosis(d)

    # Summary
    print(f"\n=== Summary ===")
    print(f"Incidents processed:  {len(events)}")
    print(f"Diagnoses produced:   {len(diagnoses)}")
    action_file = ROOT / "remediation" / "actions.jsonl"
    action_count = 0
    if action_file.exists():
        action_count = sum(1 for l in action_file.read_text().splitlines() if l.strip())
    print(f"Actions generated:    {action_count}")
    print(f"\nOutputs:")
    print(f"  {diag_file}")
    print(f"  {action_file}")


if __name__ == "__main__":
    main()