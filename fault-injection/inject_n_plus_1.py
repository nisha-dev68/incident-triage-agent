#!/usr/bin/env python3
"""
Fault Injection: N+1 Query

Triggers the N+1 query fault in the test app via its REST endpoint.
Run this during your demo to show the Watcher detecting a latency spike
and the Analyst correlating it with the N+1 runbook.
"""

import sys
import time
import requests

BASE_URL = "http://localhost:8001"


def enable_n_plus_one():
    """Enable N+1 query fault on the test app."""
    resp = requests.post(f"{BASE_URL}/faults/n-plus-one", params={"enabled": True}, timeout=5)
    print(f"[inject] N+1 fault enabled: {resp.json()}")
    return resp.json()


def disable_n_plus_one():
    """Disable N+1 query fault."""
    resp = requests.post(f"{BASE_URL}/faults/n-plus-one", params={"enabled": False}, timeout=5)
    print(f"[inject] N+1 fault disabled: {resp.json()}")
    return resp.json()


def generate_traffic(count=10):
    """Generate orders traffic that triggers N+1 query behavior."""
    payload = {
        "items": [{"item_id": "item_001", "quantity": 5}, {"item_id": "item_002", "quantity": 3}],
        "customer_id": "demo_customer_001",
    }
    for i in range(count):
        try:
            resp = requests.post(f"{BASE_URL}/orders", json=payload, timeout=10)
            if resp.status_code == 201:
                data = resp.json()
                print(f"[inject] Order {i+1}/{count} created: {data['order_id']} (total=${data['total']:.2f})")
            else:
                print(f"[inject] Order {i+1}/{count} failed: {resp.status_code}")
        except Exception as exc:
            print(f"[inject] Order {i+1}/{count} error: {exc}")
        time.sleep(0.5)


if __name__ == "__main__":
    action = sys.argv[1] if len(sys.argv) > 1 else "enable"

    if action == "enable":
        enable_n_plus_one()
        print("[inject] Generating traffic to trigger N+1 queries...")
        generate_traffic(count=10)
    elif action == "disable":
        disable_n_plus_one()
    else:
        print("Usage: python inject_n_plus_1.py [enable|disable]")
        print("  enable   - Turn on N+1 fault and generate traffic")
        print("  disable  - Turn off N+1 fault")