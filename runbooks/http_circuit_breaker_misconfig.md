# Runbook: Circuit Breaker Misconfiguration

**Category:** HTTP/External  
**Severity:** High  
**Tags:** [circuit-breaker, resilience, misconfiguration, false-positive]

---

## Problem Statement

Circuit breaker opens too aggressively (false positives) or fails to open when needed, causing either unnecessary service degradation or cascading failures.

## Symptoms

**Opens too easily:**
- Service shows "circuit open" errors during normal traffic spikes
- Legitimate requests rejected despite downstream being healthy
- Frequent flip-flopping between open/half-open/closed states

**Fails to open:**
- Downstream service fails but circuit stays closed
- Upstream continues hammering failed service
- Thread pool exhaustion from blocked calls

## Detection

```bash
# Check circuit breaker state changes in logs
grep -E "circuit.*(open|closed|half-open)" /var/log/app/*.log | tail -20

# Metrics: circuit breaker state over time
# Should see: closed (normal) → open (failure) → half-open (testing) → closed (recovery)
```

## Root Cause Analysis

**Opens too easily:**
- Failure threshold too low (e.g., 2 failures opens circuit)
- Timeout too short for legitimate slow responses
- Counting non-failures as failures (4xx errors, validation errors)
- Short recovery timeout causing premature half-open attempts

**Fails to open:**
- Failure threshold too high (e.g., 50 failures)
- Only counting exceptions, not HTTP 5xx responses
- Success criteria too loose (any response = success)
- No monitoring of circuit state

## Resolution

### Proper Configuration
```python
from circuitbreaker import circuit

@circuit(
    failure_threshold=5,           # Open after 5 consecutive failures
    success_threshold=2,           # Close after 2 successes in half-open
    expected_exception=(
        httpx.TimeoutException,
        httpx.ConnectError,
        httpx.HTTPStatusError  # Only 5xx by default
    ),
    recovery_timeout=30,           # Wait 30s before half-open
    name="payment-service"
)
async def call_payment_service(data):
    ...
```

### Custom Failure Predicate
```python
def is_failure(exc_or_response):
    """Define what counts as a failure for circuit breaker."""
    if isinstance(exc_or_response, Exception):
        return isinstance(exc_or_response, (httpx.TimeoutException, httpx.ConnectError))
    
    if isinstance(exc_or_response, httpx.Response):
        # Only 5xx are failures; 4xx are client errors, not service failures
        return 500 <= exc_or_response.status_code < 600
    
    return False

@circuit(failure_threshold=5, expected_exception=Exception, recovery_timeout=30)
async def call_with_custom_failure(url, data):
    response = await client.post(url, json=data)
    if is_failure(response):
        raise CircuitBreakerError("Service returned 5xx")
    return response
```

### Monitor Circuit State
```python
from circuitbreaker import CircuitBreakerMonitor

monitor = CircuitBreakerMonitor()

# Expose metrics
@app.get("/metrics/circuit-breakers")
async def circuit_breaker_metrics():
    return {
        name: {
            "state": cb.state,
            "failure_count": cb.failure_count,
            "success_count": cb.success_count,
            "last_failure": cb.last_failure_time,
            "last_success": cb.last_success_time
        }
        for name, cb in monitor.get_circuits().items()
    }
```

## Prevention

- Start conservative: failure_threshold=5, recovery_timeout=30s
- Only count 5xx and network errors as failures
- Monitor circuit state changes in dashboards
- Alert on circuit open events
- Regular chaos testing: inject failures, verify circuit behavior

## Verification

1. Inject 5 consecutive 500 errors → circuit should open
2. Wait 30s → circuit should go half-open
3. Send 2 successful requests → circuit should close
4. Inject intermittent failures → circuit should not flip-flop

## Related Runbooks

- [Timeout Cascade](./http_timeout_cascade.md)
- [Retry Storm](./http_retry_storm.md)

---

*Last updated: 2026-12-01 | Author: Incident Triage Team*