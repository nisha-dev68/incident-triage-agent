# Runbook: N+1 Query Detection and Resolution

**Category:** Database  
**Severity:** High  
**Tags:** [database, performance, n+1, orm, sql]

---

## Problem Statement

An N+1 query occurs when an application executes 1 query to fetch parent records, then N additional queries to fetch related data for each parent. This causes severe performance degradation as data scales.

## Symptoms

- Sudden latency spike on endpoints that fetch collections
- Database CPU utilization spikes
- Connection pool exhaustion (too many concurrent queries)
- Query count in logs grows linearly with result set size
- p99 latency increases disproportionately to traffic

## Detection

```sql
-- PostgreSQL: Find queries executed many times with similar patterns
SELECT query, calls, mean_exec_time, total_exec_time
FROM pg_stat_statements
WHERE calls > 100
ORDER BY calls DESC;

-- Look for repeated similar queries differing only in WHERE clause values
```

## Root Cause Analysis

1. **ORM lazy loading**: Accessing related objects in a loop triggers individual queries
2. **Missing JOINs**: Manual queries that don't use proper JOINs or batch loading
3. **List comprehensions with DB access**: `[item.relation for item in items]` where relation is not preloaded

## Resolution

### Option 1: Eager Loading (ORM)
```python
# Before (N+1)
orders = session.query(Order).all()
for order in orders:
    print(order.items)  # Triggers query per order

# After (1 query with JOIN)
orders = session.query(Order).options(joinedload(Order.items)).all()
```

### Option 2: Batch Loading
```python
# Load all related items in 2 queries
orders = session.query(Order).all()
order_ids = [o.id for o in orders]
items = session.query(Item).filter(Item.order_id.in_(order_ids)).all()
# Group in memory
```

### Option 3: Subquery/EXISTS
```sql
-- Single query with subquery
SELECT * FROM orders o
WHERE EXISTS (
    SELECT 1 FROM items i WHERE i.order_id = o.id
)
```

## Prevention

- Enable `echo=True` in SQLAlchemy during development to see all queries
- Use query profiling tools (pg_stat_statements, Django Debug Toolbar)
- Add integration tests that assert query count
- Code review checklist: "Does this loop access related data?"

## Verification

1. Deploy fix to staging
2. Run load test with realistic data volume
3. Verify query count is constant regardless of result set size
4. Confirm p99 latency returns to baseline

## Related Runbooks

- [Connection Pool Exhaustion](./database_connection_pool_exhaustion.md)
- [Slow Query Analysis](./database_slow_query_analysis.md)

---

*Last updated: 2026-12-01 | Author: Incident Triage Team*