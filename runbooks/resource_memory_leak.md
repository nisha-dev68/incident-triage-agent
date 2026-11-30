# Runbook: Memory Leak Detection and Resolution

**Category:** Resource  
**Severity:** High  
**Tags:** [memory, leak, oom, garbage-collection, profiling]

---

## Problem Statement

Application memory usage grows unbounded over time, eventually causing OOM kills, increased GC pressure, and degraded performance.

## Symptoms

- Container memory usage steadily increases (sawtooth pattern if GC runs)
- OOMKilled events in container orchestration
- Increased GC pause times (monitor GC logs)
- Application slowdown as heap fills
- Restart temporarily "fixes" the issue

## Detection

```bash
# Container memory usage over time
kubectl top pods -n production --containers

# Application-level: Python memory profiler
python -m memory_profiler app.py

# Or use objgraph/tracemalloc
python -c "
import tracemalloc
tracemalloc.start()
# ... run workload ...
snapshot = tracemalloc.take_snapshot()
top_stats = snapshot.statistics('lineno')
for stat in top_stats[:10]:
    print(stat)
"
```

## Root Cause Analysis

1. **Global caches growing unbounded**: LRU cache without maxsize
2. **Event listeners not unsubscribed**: Accumulating callbacks
3. **Large objects in global scope**: Lists/dicts that never cleared
4. **Circular references**: Preventing garbage collection
5. **Database cursor/connection not closed**
6. **File handles not closed**
7. **Thread-local storage accumulating data**

## Resolution

### Find the Leak
```python
# Add memory tracking middleware
import tracemalloc
tracemalloc.start(25)  # Track 25 frames

@app.middleware("http")
async def memory_tracking(request, call_next):
    snapshot_before = tracemalloc.take_snapshot()
    response = await call_next(request)
    snapshot_after = tracemalloc.take_snapshot()
    
    top_diff = snapshot_after.compare_to(snapshot_before, 'lineno')[:5]
    for stat in top_diff:
        if stat.size_diff > 1024 * 1024:  # >1MB growth
            logger.warning("memory_growth_detected", 
                          endpoint=request.url.path,
                          growth_mb=stat.size_diff / 1024 / 1024,
                          traceback=str(stat.traceback))
    return response
```

### Common Fixes

**Unbounded cache:**
```python
# Before
cache = {}

# After: Use LRU with maxsize
from functools import lru_cache
@lru_cache(maxsize=1000)
def expensive_computation(key):
    ...

# Or use cachetools for TTL
from cachetools import TTLCache
cache = TTLCache(maxsize=1000, ttl=300)
```

**Unclosed resources:**
```python
# Use context managers
async with aiohttp.ClientSession() as session:
    async with session.get(url) as resp:
        return await resp.json()

# Database connections
async with pool.acquire() as conn:
    return await conn.fetch(query)
```

**Event listener cleanup:**
```python
class Service:
    def __init__(self):
        self._listeners = []
    
    def subscribe(self, callback):
        self._listeners.append(callback)
        return lambda: self._listeners.remove(callback)  # Return unsubscribe fn
    
    def shutdown(self):
        self._listeners.clear()
```

## Prevention

- Enable memory profiling in CI for memory-intensive tests
- Set memory limits on containers (requests/limits)
- Use `tracemalloc` in staging
- Regular heap dumps analysis
- Code review: check for global mutable state

## Verification

1. Run 24h soak test with realistic load
2. Memory growth < 10% over test duration
3. No OOM kills
4. GC pause times stable

## Related Runbooks

- [CPU Throttling](./resource_cpu_throttling.md)
- [Disk Pressure](./resource_disk_pressure.md)

---

*Last updated: 2026-12-01 | Author: Incident Triage Team*