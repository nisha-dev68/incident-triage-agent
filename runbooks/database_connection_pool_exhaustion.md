# Runbook: Database Connection Pool Exhaustion

**Category:** Database  
**Severity:** Critical  
**Tags:** [database, connection-pool, exhaustion, capacity, postgres]

---

## Problem Statement

Application cannot acquire database connections because the pool is exhausted. All threads/requests block waiting for connections, causing cascading timeouts.

## Symptoms

- "connection pool exhausted" or "timeout waiting for connection" errors
- All database-dependent endpoints return 500/503
- Database shows max_connections reached
- Application threads stuck in "acquiring connection" state
- Sudden drop in throughput to near zero

## Detection

```sql
-- PostgreSQL: Check current connections vs max
SELECT count(*) as current_connections, 
       setting::int as max_connections,
       (count(*)::float / setting::int) * 100 as utilization_pct
FROM pg_stat_activity, pg_settings
WHERE name = 'max_connections';

-- Check for idle connections
SELECT state, count(*) 
FROM pg_stat_activity 
WHERE datname = current_database() 
GROUP BY state;
```

## Root Cause Analysis

1. **Connection leaks**: Connections not returned to pool (missing `finally` blocks, exceptions)
2. **N+1 queries**: Each query holds connection longer, reducing throughput
3. **Long-running transactions**: Holding connections during external API calls
4. **Pool size too small**: Configured max_connections < peak concurrent requests
5. **Database bloat**: Vacuum not running, queries slow, connections held longer

## Resolution

### Immediate Mitigation
```python
# Increase pool size temporarily (if DB max_connections allows)
pool_size = 20  # was 10
max_overflow = 10  # was 5
pool_timeout = 30  # seconds
```

### Fix Connection Leaks
```python
# Ensure connections always returned
async def get_db():
    async with async_session() as session:
        try:
            yield session
        finally:
            await session.close()  # Always executed
```

### Fix Long-Running Transactions
```python
# Bad: External call inside transaction
async def process_order(order_id):
    async with session.begin():
        order = await get_order(order_id)
        await external_api.call(order)  # Holds connection!
        await update_order_status(order)

# Good: Short transaction, external call outside
async def process_order(order_id):
    async with session.begin():
        order = await get_order(order_id)
        await update_order_status(order, "processing")
    
    await external_api.call(order)  # Connection released
    
    async with session.begin():
        await update_order_status(order, "completed")
```

## Prevention

- Monitor pool utilization (alert at >80%)
- Set `pool_pre_ping=True` to detect dead connections
- Use connection pool profiling in load tests
- Enforce max transaction duration (statement_timeout)
- Regular `VACUUM ANALYZE` to prevent query slowdown

## Verification

1. Run load test at 2x expected peak traffic
2. Verify pool utilization stays <70%
3. Confirm no "pool exhausted" errors in logs
4. Check connection count in DB matches expectations

## Related Runbooks

- [N+1 Query Detection](./database_n_plus_one_query.md)
- [Slow Query Analysis](./database_slow_query_analysis.md)

---

*Last updated: 2026-12-01 | Author: Incident Triage Team*