# Runbook: HTTP Timeout Cascade Failure

**Category:** HTTP/External  
**Severity:** Critical  
**Tags:** [http, timeout, cascade, circuit-breaker, resilience]

---

## Problem Statement

A downstream service timeout causes upstream services to block, exhausting thread pools and spreading failure across the system.

## Symptoms

- Multiple services simultaneously report increased latency
- Thread pool exhaustion errors in application logs
- Upstream services return 504 Gateway Timeout
- Cascading failure: service A waits for B, B waits for C, C is down
- Health checks pass but functional endpoints fail

## Detection

```bash
# Check for timeout patterns in logs
grep -E "timeout|TimeoutError|ReadTimeout" /var/log/app/*.log | tail -20

# Correlation: multiple services spiking latency at same time
# Check distributed traces for long spans with no child spans
```

## Root Cause Analysis

1. **No timeout configured**: Default infinite wait on downstream calls
2. **Timeout too long**: 30s timeout on service that should respond in 200ms
3. **No circuit breaker**: Failed calls keep hammering down service
4. **Synchronous chain**: A→B→C where C failure blocks A and B
5. **No bulkheads**: Single thread pool shared across all external calls

## Resolution

### Immediate: Configure Timeouts
```python
# HTTP client with aggressive timeouts
client = httpx.AsyncClient(
    timeout=httpx.Timeout(
        connect=2.0,      # Connection establishment
        read=5.0,         # Response read
        write=5.0,        # Request write
        pool=2.0          # Connection pool acquire
    )
)
```

### Add Circuit Breaker
```python
from circuitbreaker import circuit

@circuit(failure_threshold=5, expected_exception=httpx.RequestError, recovery_timeout=30)
async def call_downstream_service(payload):
    return await client.post("https://api.downstream.com/endpoint", json=payload)
```

### Implement Bulkheads
```python
# Separate thread pools per downstream service
from concurrent.futures import ThreadPoolExecutor

payment_executor = ThreadPoolExecutor(max_workers=10, thread_name_prefix="payment-")
inventory_executor = ThreadPoolExecutor(max_workers=20, thread_name_prefix="inventory-")

async def call_payment(data):
    loop = asyncio.get_event_loop()
    return await loop.run_in_executor(payment_executor, _sync_payment_call, data)
```

### Add Retry with Jitter
```python
from tenacity import retry, stop_after_attempt, wait_exponential_jitter

@retry(
    wait=wait_exponential_jitter(initial=0.1, max=2.0),
    stop=stop_after_attempt(3),
    retry=retry_if_exception_type(httpx.TimeoutException)
)
async def resilient_call(url, data):
    return await client.post(url, json=data)
```

## Prevention

- Default timeouts on ALL external calls (connect + read)
- Circuit breakers on every downstream dependency
- Bulkhead pattern: isolate thread pools per dependency
- Chaos engineering: regularly test timeout scenarios
- Monitor: timeout rate, circuit breaker state, thread pool saturation

## Verification

1. Inject latency into downstream service (tc/netem or mock)
2. Verify upstream returns fast failure (not hang)
3. Confirm circuit breaker opens after threshold
4. Verify recovery when downstream returns healthy

## Related Runbooks

- [Retry Storm](./http_retry_storm.md)
- [Circuit Breaker Misconfiguration](./http_circuit_breaker_misconfig.md)
- [Third-Party Timeout](./http_third_party_timeout.md)

---

*Last updated: 2026-12-01 | Author: Incident Triage Team*