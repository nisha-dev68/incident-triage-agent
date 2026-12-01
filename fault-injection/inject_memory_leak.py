#!/usr/bin/env python3
"""
Fault Injection: Memory Leak

Triggers memory leak in the test app. Each order accumulates 10KB in global
state. Watcher should catch the memory growth rate.
"""

import sys
import time
import requests

BASE_URL = "http://localhost:8001"


def enable_memory_leak():
    resp = requests.post(f"{BASE_URL}/faults/memory-leak", params={"enabled": True}, timeout=5)
    print(f"[inject] Memory leak enabled: {resp.json()}")
    return resp.json()


def disable_memory_leak():
    resp = requests.post(f"{BASE_URL}/faults/memory-leak", params={"enabled": False}, timeout=5)
    print(f"[inject] Memory leak disabled: {resp.json()}")
    return resp.json()


def generate_traffic(count=50):
    payload = {
        "items": [{"item_id": "item_001", "quantity": 1}],
        "customer_id": "demo_leak",
    }
    for i in range(count):
        try:
            requests.post(f"{BASE_URL}/orders", json=payload, timeout=5)
            if i % 10 == 0:
                mem = requests.get(f"{BASE_URL}/debug/memory").json()
                print(f"[inject] Order {i+1}/{count} created. Stored: {mem['stored_items']} items (~{mem['estimated_mb']} MB)")
        except Exception as exc:
            print(f"[inject] Order {i+1}/{count} error: {exc}")
        time.sleep(0.5)


if __name__ == "__main__":
    action = sys.argv[1] if len(sys.argv) > 1 else "enable"

    if action == "enable":
        enable_memory_leak()
        print("[inject] Generating traffic to leak memory...")
        generate_traffic(count=50)
    elif action == "disable":
        disable_memory_leak()
    else:
        print("Usage: python inject_memory_leak.py [enable|disable]")