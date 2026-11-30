# Runbook: Failed Deployment Rollback

**Category:** Application  
**Severity:** Critical  
**Tags:** [deployment, rollback, ci-cd, release, recovery]

---

## Problem Statement

A new deployment introduces bugs, performance regressions, or breaks functionality. Rapid rollback is required to restore service.

## Symptoms

- Error rate spikes immediately after deployment
- New error types appear in logs
- Health checks fail
- Business metrics drop
- Customer reports increase

## Detection

```bash
# Check recent deployments
kubectl rollout history deployment/order-api -n production

# Correlate deployment time with error rate
grep "deployment_started" /var/log/deploy/*.log | tail -5

# Check current vs previous replica set
kubectl get replicasets -n production -l app=order-api
```

## Root Cause Analysis

1. **Insufficient testing**: Code passed CI but fails in production environment
2. **Database migration issue**: Schema change not backward compatible
3. **Configuration missing**: New env vars not set in production
4. **Dependency version mismatch**: New version of library incompatible
5. **Feature flag not ready**: Flag enabled but code not fully deployed

## Resolution

### Kubernetes Rollback (Fastest)
```bash
# Rollback to previous revision
kubectl rollout undo deployment/order-api -n production

# Rollback to specific revision
kubectl rollout undo deployment/order-api -n production --to-revision=42

# Verify rollout
kubectl rollout status deployment/order-api -n production
```

### Database Migration Rollback
```bash
# If migration caused issue, rollback migration
# Using Alembic
alembic downgrade -1

# Or manual SQL
# Run down migration script
psql -f migrations/versions/20261201_add_column_down.sql
```

### Blue/Green or Canary Rollback
```bash
# Blue/Green: Switch traffic back to blue
kubectl patch service order-api -n production -p '{"spec":{"selector":{"version":"blue"}}}'

# Canary: Reduce canary weight to 0
kubectl patch virtualservice order-api -n production -p '{"spec":{"http":[{"route":[{"destination":{"host":"order-api","subset":"stable"},"weight":100}]}}]}'
```

### Helm Rollback
```bash
# List releases
helm history order-api -n production

# Rollback
helm rollback order-api 3 -n production
```

## Prevention

- **Pre-deployment checks**: Smoke tests, contract tests, load test
- **Canary deployments**: 5% → 25% → 50% → 100% with automated rollback
- **Database backward compatibility**: Expand-contract pattern for migrations
- **Immutable infrastructure**: Never patch running pods, always new deployment
- **Rollback SLA**: Document and practice rollback procedures monthly

## Verification

1. Deploy known-bad version to staging
2. Execute rollback procedure
3. Verify service restored < 5 minutes
4. Confirm zero data loss

## Related Runbooks

- [Feature Flag Flip](./application_feature_flag_flip.md)
- [Config Drift](./application_config_drift.md)

---

*Last updated: 2026-12-01 | Author: Incident Triage Team*