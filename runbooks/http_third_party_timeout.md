# Runbook: Third-Party Service Timeout

**Category:** HTTP/External  
**Severity:** High  
**Tags:** [third-party, timeout, vendor, sla, dependency]

---

## Problem Statement

A critical third-party service (payment gateway, email provider, auth service) becomes slow or unresponsive, causing application timeouts and degraded user experience.

## Symptoms

- Specific endpoints fail with timeout errors
- Error messages reference external service URLs
- Latency spikes correlate with third-party calls
- Business metrics drop (failed payments, unsent emails)
- Vendor status page may show incidents

## Detection

```bash
# Identify which external calls are timing out
grep -E "TimeoutError|ReadTimeout|ConnectTimeout" /var/log/app/*.log | \
  awk -F'url=' '{print $2}' | awk '{print $1}' | sort | uniq -c | sort -nr

# Check if vendor has status page or API health endpoint
curl -s https://status.stripe.com/api/v2/status.json | jq .
```

## Root Cause Analysis

1. **Vendor outage**: Third-party service experiencing issues
2. **Network issues**: DNS, routing, or firewall problems between you and vendor
3. **Rate limiting**: Vendor throttling your requests (429 responses)
4. **Configuration drift**: Wrong API endpoint, expired credentials
5. **Payload size**: Large requests exceeding vendor limits

## Resolution

### Immediate: Fail Fast with Fallback
```python
async def call_payment_gateway(amount, currency):
    try:
        return await client.post(
            "https://api.payment.com/v1/charges",
            json={"amount": amount, "currency": currency},
            timeout=5.0  # Short timeout for third-party
        )
    except httpx.TimeoutException:
        # Log for debugging, fail fast
        logger.error("payment_gateway_timeout", amount=amount)
        raise PaymentUnavailableError("Payment service temporarily unavailable")
```

### Add Graceful Degradation
```python
async def process_order_with_fallback(order):
    try:
        payment = await call_payment_gateway(order.total, "USD")
        return {"status": "paid", "payment_id": payment.id}
    except PaymentUnavailableError:
        # Queue for later processing
        await queue_payment_for_retry(order.id, order.total)
        return {"status": "pending_payment", "message": "Payment queued for retry"}
```

### Implement Vendor Health Checks
```python
async def check_vendor_health():
    """Periodic health check for critical vendors."""
    vendors = {
        "payment": "https://api.payment.com/health",
        "email": "https://api.email.com/status",
        "auth": "https://auth.provider.com/health"
    }
    
    results = {}
    for name, url in vendors.items():
        try:
            resp = await client.get(url, timeout=3.0)
            results[name] = {"healthy": resp.status_code == 200, "latency_ms": resp.elapsed.total_seconds() * 1000}
        except Exception as e:
            results[name] = {"healthy": False, "error": str(e)}
    
    return results
```

## Prevention

- Contract SLAs with vendors (uptime, latency, support response time)
- Multiple vendor redundancy for critical paths (e.g., two payment processors)
- Cache vendor responses where possible (e.g., product catalogs)
- Monitor vendor latency as a first-class metric
- Regular disaster recovery drills: simulate vendor outage

## Verification

1. Block vendor endpoint (firewall rule) → verify graceful degradation
2. Simulate 10s vendor latency → verify timeout fires at 5s
3. Vendor returns 429 → verify backoff and queueing
4. Vendor recovers → verify automatic recovery

## Related Runbooks

- [Timeout Cascade](./http_timeout_cascade.md)
- [Circuit Breaker Misconfiguration](./http_circuit_breaker_misconfig.md)
- [Retry Storm](./http_retry_storm.md)

---

*Last updated: 2026-12-01 | Author: Incident Triage Team*