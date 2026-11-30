# Runbook: Disk Pressure / Storage Full

**Category:** Resource  
**Severity:** Critical  
**Tags:** [disk, storage, capacity, logs, cleanup]

---

## Problem Statement

Disk space exhaustion causes application crashes, database corruption, and inability to write logs/metrics.

## Symptoms

- "No space left on device" errors
- Database fails to write (WAL files)
- Log rotation stops working
- Container eviction by kubelet (ephemeral storage)
- Metrics collection fails

## Detection

```bash
# Check disk usage
df -h

# Find largest directories
du -h /var/log | sort -hr | head -20
du -h /var/lib/docker | sort -hr | head -20

# Kubernetes ephemeral storage
kubectl describe node | grep -A5 "ephemeral-storage"
```

## Root Cause Analysis

1. **Log accumulation**: No rotation or retention policy
2. **Container image bloat**: Unused images not cleaned
3. **Database growth**: No vacuum, WAL accumulation, no partitioning
4. **Temporary files not cleaned**: /tmp fills up
5. **Metrics/TSDB retention**: Prometheus/InfluxDB keeping too much history

## Resolution

### Immediate Relief
```bash
# Clean Docker (safe)
docker system prune -f --volumes

# Rotate logs manually
logrotate -f /etc/logrotate.conf

# Clear temp files
find /tmp -type f -atime +1 -delete

# Truncate large log files (keep last 1000 lines)
tail -1000 /var/log/app/large.log > /var/log/app/large.log.tmp && mv /var/log/app/large.log.tmp /var/log/app/large.log
```

### Permanent Fixes

**Log rotation configuration:**
```conf
# /etc/logrotate.d/app
/var/log/app/*.log {
    daily
    rotate 7
    compress
    delaycompress
    missingok
    notifempty
    create 0640 app app
    sharedscripts
    postrotate
        systemctl reload app > /dev/null 2>&1 || true
    endscript
}
```

**Docker image cleanup cron:**
```yaml
# Kubernetes CronJob
apiVersion: batch/v1
kind: CronJob
metadata:
  name: docker-cleanup
spec:
  schedule: "0 3 * * *"  # Daily 3 AM
  jobTemplate:
    spec:
      template:
        spec:
          containers:
          - name: docker-prune
            image: docker:24-cli
            command: ["docker", "system", "prune", "-f", "--filter", "until=168h"]
            volumeMounts:
            - name: docker-sock
              mountPath: /var/run/docker.sock
          volumes:
          - name: docker-sock
            hostPath:
              path: /var/run/docker.sock
          restartPolicy: OnFailure
```

**Database maintenance:**
```sql
-- PostgreSQL: Regular vacuum and index maintenance
-- Run weekly via pg_cron or external scheduler
VACUUM ANALYZE;
REINDEX DATABASE production;

-- Partition large tables by time
CREATE TABLE orders_2026_12 PARTITION OF orders
FOR VALUES FROM ('2026-12-01') TO ('2027-01-01');
```

## Prevention

- Set disk usage alerts at 70%, 85%, 95%
- Enforce log rotation on all services
- Regular Docker cleanup (cron)
- Database partitioning for time-series data
- Monitor ephemeral storage in Kubernetes

## Verification

1. Fill disk to 90% → verify alerts fire
2. Run log rotation → verify space freed
3. Run Docker prune → verify images removed
4. Check 30-day trend: disk usage stable

## Related Runbooks

- [Memory Leak](./resource_memory_leak.md)
- [CPU Throttling](./resource_cpu_throttling.md)

---

*Last updated: 2026-12-01 | Author: Incident Triage Team*