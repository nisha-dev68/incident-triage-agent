"""
Rule-based anomaly detectors for the Watcher Agent.

Each detector reads log lines / metrics and yields IncidentEvent objects when
a threshold is crossed. These are rule-based (deterministic) — LLM analysis
happens downstream in the Analyst Agent.
"""

import re
import time
from datetime import datetime, timezone, timedelta
from typing import Iterable, Optional

from shared.models import IncidentEvent, make_incident_id, utc_now_iso


# ---------------------------------------------------------------------------
# Thresholds
# ---------------------------------------------------------------------------
ERROR_RATE_THRESHOLD = 0.10        # >10% errors in a 2-min window
LATENCY_P99_THRESHOLD_MS = 500     # >500ms p99 latency
ERROR_COUNT_WINDOW_SEC = 120       # 2-minute rolling window for error counting
MEMORY_GROWTH_MB_PER_MIN = 5       # >5MB/min growth triggers alert


# ---------------------------------------------------------------------------
# Helper parsers
# ---------------------------------------------------------------------------
_LOG_LINE_RE = re.compile(r"^{.*}$")
_LOG_ERROR_RE = re.compile(r'"level"\s*:\s*"(?:error|critical)"', re.IGNORECASE)


def _is_error_line(line: str) -> bool:
    """True if the line looks like a structured error log entry."""
    if not line.strip():
        return False
    return bool(_LOG_ERROR_RE.search(line))


def _count_errors(lines: list[str], window_sec: int) -> int:
    """Count error-level lines within the last `window_sec` seconds."""
    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(seconds=window_sec)
    count = 0
    for line in lines:
        if not _is_error_line(line):
            continue
        # Extract timestamp if present
        try:
            ts_match = re.search(r'"timestamp"\s*:\s*"([^"]+)"', line)
            if ts_match:
                ts = datetime.fromisoformat(ts_match.group(1).replace("Z", "+00:00"))
                if ts < cutoff:
                    continue
        except Exception:
            pass
        count += 1
    return count


# ---------------------------------------------------------------------------
# Detectors
# ---------------------------------------------------------------------------

def error_spike_detector(lines: Iterable[str], threshold: float = ERROR_RATE_THRESHOLD,
                         window_sec: int = ERROR_COUNT_WINDOW_SEC) -> Optional[IncidentEvent]:
    """Detect if error rate exceeds threshold in the last window."""
    lines = list(lines)
    total = len(lines)
    if total == 0:
        return None

    errors = _count_errors(lines, window_sec)
    rate = errors / total

    if rate > threshold:
        return IncidentEvent(
            incident_id=make_incident_id("error_spike"),
            detected_at=utc_now_iso(),
            service="order-api",
            event_type="error_spike",
            severity="high",
            metric="error_rate",
            value=rate,
            threshold=threshold,
            description=f"Error rate {rate:.1%} exceeds threshold {threshold:.1%} "
                        f"({errors} errors in last {window_sec}s out of {total} lines)",
            context={"error_count": errors, "total_lines": total,
                     "window_sec": window_sec},
        )
    return None


def latency_spike_detector(p99_latency_ms: float,
                           threshold: float = LATENCY_P99_THRESHOLD_MS) -> Optional[IncidentEvent]:
    """Detect if p99 latency exceeds threshold."""
    if p99_latency_ms > threshold:
        return IncidentEvent(
            incident_id=make_incident_id("latency_spike"),
            detected_at=utc_now_iso(),
            service="order-api",
            event_type="latency_spike",
            severity="high",
            metric="p99_latency_ms",
            value=p99_latency_ms,
            threshold=threshold,
            description=f"p99 latency {p99_latency_ms:.0f}ms exceeds threshold {threshold:.0f}ms",
            context={"p99_latency_ms": p99_latency_ms},
        )
    return None


def memory_growth_detector(memory_mb_now: float,
                           memory_mb_before: float,
                           interval_sec: int,
                           threshold_mb_per_min: float = MEMORY_GROWTH_MB_PER_MIN) -> Optional[IncidentEvent]:
    """Detect memory growth exceeding threshold per minute."""
    if memory_mb_before <= 0:
        return None  # need baseline

    elapsed_min = interval_sec / 60.0
    growth_mb = memory_mb_now - memory_mb_before
    growth_per_min = growth_mb / elapsed_min if elapsed_min > 0 else 0

    if growth_per_min > threshold_mb_per_min:
        return IncidentEvent(
            incident_id=make_incident_id("memory_growth"),
            detected_at=utc_now_iso(),
            service="order-api",
            event_type="memory_growth",
            severity="medium",
            metric="memory_growth_mb_per_min",
            value=growth_per_min,
            threshold=threshold_mb_per_min,
            description=f"Memory growing {growth_per_min:.1f}MB/min "
                        f"({memory_mb_before:.1f}MB -> {memory_mb_now:.1f}MB)",
            context={"memory_mb_before": memory_mb_before,
                     "memory_mb_now": memory_mb_now,
                     "interval_sec": interval_sec},
        )
    return None


def cost_spike_detector(token_cost_usd: float,
                        threshold_usd: float = 1.0) -> Optional[IncidentEvent]:
    """Detect if token cost per incident exceeds threshold."""
    if token_cost_usd > threshold_usd:
        return IncidentEvent(
            incident_id=make_incident_id("cost_spike"),
            detected_at=utc_now_iso(),
            service="order-api",
            event_type="cost_spike",
            severity="medium",
            metric="token_cost_usd",
            value=token_cost_usd,
            threshold=threshold_usd,
            description=f"Token cost ${token_cost_usd:.2f} exceeds threshold ${threshold_usd:.2f}",
            context={"token_cost_usd": token_cost_usd},
        )
    return None


# ---------------------------------------------------------------------------
# Runner: runs all detectors against current data
# ---------------------------------------------------------------------------

def run_all_detectors(log_lines: list[str],
                      p99_latency_ms: Optional[float] = None,
                      memory_mb_now: Optional[float] = None,
                      memory_mb_before: Optional[float] = None,
                      memory_interval_sec: Optional[int] = None,
                      token_cost_usd: Optional[float] = None) -> list[IncidentEvent]:
    """Run every detector and return all incidents found."""
    incidents: list[IncidentEvent] = []

    # Error rate
    incident = error_spike_detector(log_lines)
    if incident:
        incidents.append(incident)

    # Latency
    if p99_latency_ms is not None:
        incident = latency_spike_detector(p99_latency_ms)
        if incident:
            incidents.append(incident)

    # Memory growth
    if memory_mb_now is not None and memory_mb_before is not None and memory_interval_sec:
        incident = memory_growth_detector(
            memory_mb_now, memory_mb_before, memory_interval_sec)
        if incident:
            incidents.append(incident)

    # Cost
    if token_cost_usd is not None:
        incident = cost_spike_detector(token_cost_usd)
        if incident:
            incidents.append(incident)

    return incidents
