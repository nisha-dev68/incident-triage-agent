#!/usr/bin/env python3
"""
Fault Injection: Retry Storm

Triggers the retry storm fault in the test app. Causes payment attempts
to execute 10 exponential retries instead of 3, spiking latency and error logs.
"""

import sys
import time
import requests

BASE_URL = "http://localhost:8001"


def enable_retry_storm():
    resp = requests.post(f"{BASE_URL}/faults/retry-storm", params={"enabled": True}, timeout=5)
    print(f"[inject] Retry storm enabled: {resp.json()}")
    return resp.json()


def disable_retry_storm():
    resp = requests.post(f"{BASE_URL}/faults/retry-storm", params={"enabled": False}, timeout=5)
    print(f"[inject] Retry storm disabled: {resp.json()}")
    return resp.json()


def generate_payment_traffic(count=5):
    payload = {"order_id": "ord_demo_retry", "amount": 149.99, "payment_method": "card"}
    for i in range(count):
        try:
            start = time.time()
            resp = requests.post(f"{BASE_URL}/payments", json=payload, timeout=15)
            duration = time.time() - start
            print(f"[inject] Payment {i+1}/{count} status={resp.status_code} in {duration:.2f}s")
        except Exception as exc:
            print(f"[inject] Payment {i+1}/{count} error: {exc}")
        time.sleep(1)


if __name__ == "__main__":
    action = sys.argv[1] if len(sys.argv) > 1 else "enable"

    if action == "enable":
        enable_retry_storm()
        print("[inject] Generating payment traffic to trigger retry storm...")
        generate_payment_traffic(count=5)
    elif action == "disable":
        disable_retry_storm()
    else:
        print("Usage: python inject_retry_storm.py [enable|disable]")