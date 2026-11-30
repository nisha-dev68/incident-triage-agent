# Runbook: Slow Query Analysis and Optimization

**Category:** Database  
**Severity:** High  
**Tags:** [database, performance, slow-query, optimization, index, explain]

---

## Problem Statement

Queries execute slower than expected, causing increased latency, higher resource consumption, and potential timeouts.

## Symptoms

- p99 latency increases on specific endpoints
- Database CPU/memory usage higher than baseline
- Query logs show execution times >100ms for simple queries
- Sequential scans on large tables in query plans

## Detection

```sql
-- PostgreSQL: Find slowest queries
SELECT query, calls, mean_exec_time, max_exec_time, 
       total_exec_time, rows
FROM pg_stat_statements
ORDER BY mean_exec_time DESC
LIMIT 20;

-- Check for missing indexes
SELECT schemaname, tablename, 
       seq_scan, seq_tup_read,
       idx_scan, idx_tup_fetch
FROM pg_stat_user_tables
WHERE seq_scan > idx_scan
ORDER BY seq_tup_read DESC;
```

## Root Cause Analysis

1. **Missing indexes**: Queries filtering on non-indexed columns
2. **Outdated statistics**: Planner chooses bad plans due to stale stats
3. **Inefficient queries**: SELECT *, unnecessary JOINs, suboptimal WHERE clauses
4. **Data growth**: Queries that were fast with 10K rows slow at 10M
5. **Lock contention**: Long-running transactions blocking others

## Resolution

### Step 1: Analyze Query Plan
```sql
EXPLAIN (ANALYZE, BUFFERS, FORMAT TEXT)
SELECT * FROM orders WHERE customer_id = 'cust_123' AND created_at > '2026-01-01';
```

Look for:
- `Seq Scan` on large tables → missing index
- `Rows Removed by Filter` high → partial index needed
- `Sort` with large data → index for ordering
- `Hash Join` with high cost → consider denormalization

### Step 2: Add Missing Indexes
```sql
-- Composite index for common query pattern
CREATE INDEX CONCURRENTLY idx_orders_customer_created 
ON orders (customer_id, created_at DESC);

-- Partial index for common filter
CREATE INDEX CONCURRENTLY idx_orders_pending 
ON orders (customer_id) WHERE status = 'pending';
```

### Step 3: Update Statistics
```sql
ANALYZE orders;  -- Single table
-- Or full database
VACUUM ANALYZE;
```

### Step 4: Query Rewriting
```sql
-- Before: Subquery in WHERE
SELECT * FROM orders 
WHERE id IN (SELECT order_id FROM items WHERE product_id = 'xyz');

-- After: JOIN (often faster)
SELECT DISTINCT o.* FROM orders o
JOIN items i ON o.id = i.order_id
WHERE i.product_id = 'xyz';
```

## Prevention

- Enable `auto_explain` to log slow queries automatically
- Set `log_min_duration_statement = 100` (log queries >100ms)
- Regular index usage review: `pg_stat_user_indexes`
- Add query performance tests to CI/CD
- Monitor `pg_stat_statements` for regressions

## Verification

1. Run `EXPLAIN ANALYZE` on optimized query
2. Confirm index scans instead of sequential scans
3. Verify execution time < target (e.g., <50ms p99)
4. Run load test to confirm no regressions

## Related Runbooks

- [N+1 Query Detection](./database_n_plus_one_query.md)
- [Connection Pool Exhaustion](./database_connection_pool_exhaustion.md)

---

*Last updated: 2026-12-01 | Author: Incident Triage Team*