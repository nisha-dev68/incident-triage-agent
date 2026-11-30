# Runbook: Retry Storm Causing Downstream Overload

**Category:** HTTP/External  
**Severity:** High  
**Tags:** [http, retry, storm, backoff, thundering-herd]

---

## Problem Statement

Aggressive retry logic without backoff causes a "thundering herd" that overwhelms a recovering downstream service, preventing its recovery.

## Symptoms

- Downstream service recovers briefly then fails again
- Logs show burst of identical requests at regular intervals
- Upstream service logs show repeated retry attempts
- Downstream CPU/memory spikes correlate with retry bursts
- Error rate increases despite downstream appearing healthy

## Detection

```bash
# Look for repeated identical requests in short windows
grep "POST /api/payment" /var/log/nginx/access.log | \
  awk '{print $4}' | sort | uniq -c | sort -nr | head -20

# Check retry headers or application logs
grep -E "retry|attempt.*[0-9]" /var/log/app/*.log
```

## Root Cause Analysis

1. **Fixed interval retries**: All clients retry at same interval (e.g., every 1s)
2. **No jitter**: Synchronized retries create traffic spikes
3. **Too many retries**: 10+ attempts before giving up
4. **No circuit breaker**: Retries continue even when service is clearly down
5. **Retry on non-retryable errors**: 4xx errors shouldn't be retried

## Resolution

### Implement Exponential Backoff with Jitter
```python
from tenacity import retry, stop_after_attempt, wait_exponential_jitter

@retry(
    wait=wait_exponential_jitter(initial=0.5, max=10.0),  # 0.5s, 1s, 2s... + jitter
    stop=stop_after_attempt(5),
    retry=retry_if_exception_type((httpx.TimeoutException, httpx.ConnectError)),
    before_sleep=lambda retry_state: logger.warning(
        "retry_attempt", 
        attempt=retry_state.attempt_number,
        wait=retry_state.next_action.sleep
    )
)
async def call_with_backoff(url, data):
    return await client.post(url, json=data)
```

### Add Retry-After Header Support
```python
async def call_with_retry_after(url, data):
    response = await client.post(url, json=data)
    
    if response.status_code == 429:  # Too Many Requests
        retry_after = response.headers.get("Retry-After")
        if retry_after:
            wait_time = int(retry_after)
            logger.info("retry_after_received", wait_time=wait_time)
            await asyncio.sleep(wait_time)
            return await client.post(url, json=data)
    
    response.raise_for_status()
    return response
```

### Categorize Retryable Errors
```python
RETRYABLE_STATUS_CODES = {429, 500, 502, 503, 504}
RETRYABLE_EXCEPTIONS = (httpx.TimeoutException, httpx.ConnectError, httpx.ReadTimeout)

def is_retryable(response_or_exc):
    if isinstance(response_or_exc, httpx.Response):
        return response_or_exc.status_code in RETRYABLE_STATUS_CODES
    return isinstance(response_or_exc, RETRYABLE_EXCEPTIONS)
```

## Prevention

- Always use exponential backoff + jitter
- Limit max retries (3-5 for most services)
- Respect `Retry-After` headers
- Don't retry 4xx errors (except 429)
- Add circuit breaker to stop retry storm entirely
- Monitor retry rate as a key metric

## Verification

1. Simulate downstream failure for 30s
2. Observe retry pattern: should spread out, not burst
3. Verify downstream recovers without being overwhelmed
4. Check total retry attempts per original request < limit

## Related Runbooks

- [Timeout Cascade](./http_timeout_cascade.md)
- [Circuit Breaker Misconfiguration](./http_circuit_breaker_misconfig.md)

---

*Last updated: 2026-12-01 | Author: Incident Triage Team*