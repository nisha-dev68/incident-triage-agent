# Runbook: CPU Throttling / High CPU Utilization

**Category:** Resource  
**Severity:** High  
**Tags:** [cpu, throttling, performance, container, limits]

---

## Problem Statement

Application CPU usage hits container limits, causing throttling, increased latency, and potential request timeouts.

## Symptoms

- Container CPU usage at or near limit (100% of allocated cores)
- Increased request latency without increased traffic
- `cpu_throttled_seconds_total` metric increasing
- Thread context switching overhead visible in profiles
- Requests queue up, response times degrade

## Detection

```bash
# Check container CPU throttling
kubectl top pods -n production --containers

# Prometheus query for throttling
rate(container_cpu_cfs_throttled_seconds_total[5m])

# Application-level: check for busy loops
py-spy top --pid <pid>
```

## Root Cause Analysis

1. **CPU limit too low**: Container limit < application needs
2. **Inefficient algorithms**: O(n²) operations on growing data
3. **Excessive serialization/deserialization**: JSON parsing hot path
4. **Synchronous I/O in async code**: Blocking event loop
5. **GC pressure**: Frequent collections from allocation rate
6. **Infinite loops / busy waits**: Bug in code logic

## Resolution

### Profile First
```bash
# CPU profiling
py-spy record -o profile.svg --pid <pid> --duration 30
# Or use cProfile
python -m cProfile -o profile.stats app.py
```

### Common Fixes

**Increase CPU limits (if workload genuinely needs it):**
```yaml
# Kubernetes
resources:
  limits:
    cpu: "2000m"  # 2 cores
  requests:
    cpu: "1000m"
```

**Fix synchronous I/O in async code:**
```python
# Bad: blocking call in async function
async def handle_request():
    data = requests.get(url).json()  # Blocks event loop!
    return process(data)

# Good: use async client
async def handle_request():
    async with aiohttp.ClientSession() as session:
        async with session.get(url) as resp:
            data = await resp.json()
    return process(data)
```

**Optimize hot paths:**
```python
# Before: JSON serialization per item
for item in items:
    queue.send(json.dumps(item))

# After: batch serialization
batch = [item.to_dict() for item in items]
queue.send_batch(batch)
```

**Fix algorithmic complexity:**
```python
# Before: O(n²) duplicate detection
def has_duplicates(items):
    for i, a in enumerate(items):
        for b in items[i+1:]:
            if a == b:
                return True
    return False

# After: O(n) with set
def has_duplicates(items):
    seen = set()
    for item in items:
        if item in seen:
            return True
        seen.add(item)
    return False
```

## Prevention

- Set CPU requests/limits based on load testing
- Profile before optimizing (don't guess)
- Use async I/O consistently
- Monitor `container_cpu_cfs_throttled_seconds_total`
- Alert on CPU utilization > 80% of limit

## Verification

1. Run load test at expected peak
2. CPU utilization < 70% of limit
3. No throttling metrics increasing
4. p99 latency within SLO

## Related Runbooks

- [Memory Leak](./resource_memory_leak.md)
- [Disk Pressure](./resource_disk_pressure.md)

---

*Last updated: 2026-12-01 | Author: Incident Triage Team*