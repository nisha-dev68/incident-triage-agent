# Runbook: Feature Flag Causing Regression

**Category:** Application  
**Severity:** High  
**Tags:** [feature-flag, rollout, regression, canary, toggle]

---

## Problem Statement

A feature flag flip (enable/disable) causes unexpected behavior, performance regression, or errors in production.

## Symptoms

- Error rate spikes immediately after flag change
- Latency increases on previously stable endpoints
- New errors appear referencing new code paths
- Business metrics drop (conversion, revenue)
- Rollback of flag doesn't immediately restore behavior

## Detection

```bash
# Correlate flag changes with error rate
grep "feature_flag_changed" /var/log/app/*.log | tail -10

# Check flag state at time of incident
curl -s https://api.feature-flags.com/flags | jq '.new_checkout'
```

## Root Cause Analysis

1. **Insufficient testing**: Flag enabled without load testing new path
2. **Hidden dependencies**: New code calls untested services
3. **Data migration incomplete**: Flag assumes data exists that doesn't
4. **Partial rollout**: Flag enabled for 100% instead of gradual
5. **Stale flag**: Old flag not cleaned up, interacts with new flag
6. **Client-side caching**: Frontend caches old flag state

## Resolution

### Immediate: Kill Switch
```python
# Emergency: Disable flag via API or config
# If using LaunchDarkly/Unleash/ConfigCat:
# POST /api/v1/flags/new_checkout/toggle {"enabled": false}

# Or environment variable override
export FEATURE_NEW_CHECKOUT=false
# Restart pods (or use configmap hot-reload)
```

### Safe Rollout Pattern
```python
# feature_flags.py
from enum import Enum

class RolloutStrategy(Enum):
    CANARY = "canary"      # 5% → 25% → 50% → 100%
    RING = "ring"          # Internal → Beta → All
    USER_SEGMENT = "segment"  # Specific user groups

FEATURE_FLAGS = {
    "new_checkout": {
        "enabled": True,
        "rollout": RolloutStrategy.CANARY,
        "percentage": 25,  # Start at 25%
        "dependencies": ["payment_service_v2"],  # Must be healthy
        "metrics": ["checkout_completion_rate", "payment_error_rate"],
        "rollback_threshold": {
            "error_rate": 0.05,  # Rollback if >5% errors
            "latency_p99_ms": 2000  # Rollback if p99 > 2s
        }
    }
}
```

### Automated Rollback
```python
async def monitor_feature_flag(flag_name: str):
    """Background task: monitor metrics, auto-rollback if thresholds breached."""
    flag = FEATURE_FLAGS[flag_name]
    
    while flag["enabled"]:
        metrics = await fetch_metrics(flag["metrics"])
        
        for threshold_name, threshold_value in flag["rollback_threshold"].items():
            if metrics[threshold_name] > threshold_value:
                logger.critical("feature_flag_rollback_triggered", 
                              flag=flag_name, 
                              metric=threshold_name,
                              value=metrics[threshold_name],
                              threshold=threshold_value)
                
                await disable_flag(flag_name)
                await alert_oncall(flag_name, metrics)
                break
        
        await asyncio.sleep(60)  # Check every minute
```

## Prevention

- **Canary by default**: Never enable 100% on first flip
- **Pre-flight checks**: Verify dependencies healthy before enabling
- **Automated rollback**: Monitor key metrics, auto-disable on regression
- **Flag hygiene**: Remove flags after full rollout (max 2 weeks)
- **Client sync**: Force frontend flag refresh on change

## Verification

1. Enable flag at 5% → monitor 30 min
2. Increase to 25% → monitor 1 hour
3. Increase to 50% → monitor 2 hours
4. Enable 100% → monitor 24h
5. Remove flag code after 2 weeks

## Related Runbooks

- [Config Drift](./application_config_drift.md)
- [Deployment Rollback](./application_deployment_rollback.md)

---

*Last updated: 2026-12-01 | Author: Incident Triage Team*