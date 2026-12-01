#!/usr/bin/env python3
"""
Fault Injection: Third-Party Gateway Timeout

Triggers payment timeout fault. Watcher catches error spike; Analyst
matches third-party timeout runbook; Remediation suggests fallback queue.
"""

import sys
import requests

BASE_URL = "http://localhost:8001"


def enable_timeout():
    resp = requests.post(f"{BASE_URL}/faults/third-party-timeout", params={"enabled": True}, timeout=5)
    print(f"[inject] Third-party timeout enabled: {resp.json()}")
    return resp.json()


def disable_timeout():
    resp = requests.post(f"{BASE_URL}/faults/third-party-timeout", params={"enabled": False}, timeout=5)
    print(f"[inject] Third-party timeout disabled: {resp.json()}")
    return resp.json()


def trigger_timeout():
    payload = {"items": [{"item_id": "item_001", "quantity": 1}], "customer_id": "demo_timeout"}
    try:
        resp = requests.post(f"{BASE_URL}/orders", json=payload, timeout=15)
        print(f"[inject] Order result status={resp.status_code}: {resp.text}")
    except Exception as exc:
        print(f"[inject] Order timed out as expected: {exc}")


if __name__ == "__main__":
    action = sys.argv[1] if len(sys.argv) > 1 else "enable"

    if action == "enable":
        enable_timeout()
        print("[inject] Triggering timeout order...")
        trigger_timeout()
    elif action == "disable":
        disable_timeout()
    else:
        print("Usage: python inject_third_party_timeout.py [enable|disable]")