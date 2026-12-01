"""
Watcher Agent — the first agent in the Incident Triage pipeline.

Responsibilities:
1. Poll test-app logs (structured JSON) for error spikes
2. Poll Prometheus metrics for p99 latency
3. Watch memory growth / cost signals
4. Run rule-based detectors and emit IncidentEvent(s) to the message bus

The message bus is a JSONL file at watcher/message_bus.jsonl so that any
downstream agent (Analyst) can pick up events without shared memory.
"""

import json
import logging
import os
import sys
import time
from pathlib import Path

# Allow running from project root
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from shared.models import IncidentEvent, utc_now_iso
from watcher.detectors import run_all_detectors

# ---- Configuration -------------------------------------------------------

LOG_FILE = Path("test-app.log")              # test-app writes structured JSON here
PROMETHEUS_URL = "http://localhost:9090/api/v1/query"  # Prometheus query API
MESSAGE_BUS = Path("watcher/message_bus.jsonl")        # downstream agents read this

LOG_TAIL_INTERVAL = 5.0      # seconds between log tail checks
METRICS_POLL_INTERVAL = 15.0  # seconds between Prometheus queries
MEMORY_INTERVAL_SEC = 30     # seconds between memory snapshots

# Fallback to synthetic mode when no real infra is available
SYNTHETIC_MODE = os.getenv("WATCHER_SYNTHETIC", "false").lower() == "true"

# ---- Logging -------------------------------------------------------------

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.FileHandler("watcher.log"),
        logging.StreamHandler(),
    ],
)
logger = logging.getLogger("watcher")


# ---- Helpers -------------------------------------------------------------

def tail_log_file(position: int) -> tuple[list[str], int]:
    """Return new lines since `position` and the new file position."""
    if not LOG_FILE.exists():
        return [], 0
    size = LOG_FILE.stat().st_size
    if size <= position:
        return [], size
    with open(LOG_FILE, "r") as f:
        f.seek(position)
        lines = f.readlines()
    return lines, size


def query_prometheus(query: str) -> float | None:
    """Query Prometheus. Returns the value or None on failure."""
    try:
        import requests
    except ImportError:
        return None
    try:
        resp = requests.get(PROMETHEUS_URL, params={"query": query}, timeout=5)
        resp.raise_for_status()
        data = resp.json()
        results = data.get("data", {}).get("result", [])
        if not results:
            return None
        return float(results[0]["value"][1])
    except Exception as exc:
        logger.debug(f"Prometheus query failed ({query}): {exc}")
        return None


def emit_event(incident: IncidentEvent) -> None:
    """Append an IncidentEvent to the message bus JSONL file."""
    MESSAGE_BUS.parent.mkdir(parents=True, exist_ok=True)
    with open(MESSAGE_BUS, "a") as f:
        f.write(incident.to_json() + "\n")
    logger.info(f"[Watcher] Incident emitted: {incident.incident_id} | {incident.event_type} | {incident.severity}")


# ---- Main loop -----------------------------------------------------------

def main() -> None:
    position = 0
    last_metrics_poll = 0.0
    last_memory_check = 0.0
    memory_mb_before: float | None = None

    mode = "SYNTHETIC" if SYNTHETIC_MODE else "LIVE"
    logger.info(f"Watcher started in {mode} mode")

    while True:
        now = time.time()

        # ---- 1. Poll logs for error spikes --------------------------------
        new_lines, position = tail_log_file(position)
        if new_lines:
            incidents = run_all_detectors(log_lines=new_lines)
            for inc in incidents:
                emit_event(inc)

        # ---- 2. Poll Prometheus for p99 latency --------------------------
        if now - last_metrics_poll >= METRICS_POLL_INTERVAL:
            last_metrics_poll = now
            p99_ms = query_prometheus('histogram_quantile(0.99, rate(http_request_duration_seconds_bucket[2m])) * 1000')
            if p99_ms is not None:
                incidents = run_all_detectors(log_lines=[], p99_latency_ms=p99_ms)
                for inc in incidents:
                    emit_event(inc)

        # ---- 3. Poll memory growth ---------------------------------------
        if now - last_memory_check >= MEMORY_INTERVAL_SEC:
            last_memory_check = now
            memory_mb_now: float | None = None

            # Try reading from /proc/meminfo or Docker stats if available
            try:
                meminfo = Path("/proc/meminfo")
                if meminfo.exists():
                    with open(meminfo) as f:
                        for line in f:
                            if line.startswith("MemAvailable:"):
                                kb = int(line.split()[1])
                                memory_mb_now = kb / 1024.0
                                break
            except Exception:
                pass

            if memory_mb_now is not None:
                incidents = run_all_detectors(
                    log_lines=[],
                    memory_mb_now=memory_mb_now,
                    memory_mb_before=memory_mb_before or memory_mb_now,
                    memory_interval_sec=MEMORY_INTERVAL_SEC,
                )
                for inc in incidents:
                    emit_event(inc)
                memory_mb_before = memory_mb_now

        # ---- 4. Synthetic mode: inject events for demo -------------------
        if SYNTHETIC_MODE:
            # Every 60 seconds, emit a synthetic latency spike so demo works
            if now - last_metrics_poll >= 60:
                last_metrics_poll = now
                incidents = run_all_detectors(
                    log_lines=[],
                    p99_latency_ms=1200.0,   # above 500ms threshold
                    token_cost_usd=2.50,     # above $1 threshold
                )
                for inc in incidents:
                    emit_event(inc)

        time.sleep(LOG_TAIL_INTERVAL)


if __name__ == "__main__":
    main()