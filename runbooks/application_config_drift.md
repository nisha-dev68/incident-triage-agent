# Runbook: Configuration Drift Between Environments

**Category:** Application  
**Severity:** Medium  
**Tags:** [config, drift, environment, deployment, consistency]

---

## Problem Statement

Application behaves differently across environments (dev/staging/prod) due to configuration differences, causing "works on my machine" failures in production.

## Symptoms

- Feature works in staging but fails in production
- Different error messages for same input across environments
- Feature flags enabled in one env but not another
- Database connection strings, API endpoints differ unexpectedly
- Secrets/credentials not synced

## Detection

```bash
# Compare configs across environments
diff <(kubectl get configmap app-config -n staging -o yaml) \
     <(kubectl get configmap app-config -n production -o yaml)

# Check feature flags
curl -s https://staging.api.com/flags | jq .
curl -s https://prod.api.com/flags | jq .

# Compare secrets (names only, not values)
kubectl get secrets -n staging -o name | sort
kubectl get secrets -n production -o name | sort
```

## Root Cause Analysis

1. **Manual config changes**: Someone edited prod config directly
2. **Drifted IaC**: Terraform/Helm not applied to all environments
3. **Environment-specific values not parameterized**: Hardcoded in code
4. **Secret rotation not propagated**: Rotated in one env, not others
5. **Feature flag rollout inconsistency**: Gradual rollout paused mid-way

## Resolution

### Audit Current State
```bash
# Generate config inventory
for env in dev staging prod; do
  kubectl get configmap,secret -n $env -o yaml > configs-$env.yaml
done

# Compare with diff tool
diff -u configs-staging.yaml configs-production.yaml
```

### Enforce GitOps
```yaml
# All config in Git, applied via ArgoCD/Flux
# No manual kubectl edit/apply to production
apiVersion: argoproj.io/v1alpha1
kind: Application
metadata:
  name: app-config
spec:
  source:
    repoURL: https://github.com/org/infra-config
    path: environments/production
  destination:
    server: https://kubernetes.default.svc
    namespace: production
  syncPolicy:
    automated:
      prune: true
      selfHeal: true
```

### Parameterize Environment Differences
```python
# config.py - Single source of truth
from pydantic_settings import BaseSettings

class Settings(BaseSettings):
    # Same across all environments
    app_name: str = "order-api"
    log_level: str = "INFO"
    
    # Environment-specific (injected via env vars)
    database_url: str
    redis_url: str
    payment_api_url: str
    feature_new_checkout: bool = False
    
    class Config:
        env_file = ".env"
        case_sensitive = False

settings = Settings()  # Loads from environment
```

## Prevention

- **GitOps only**: All config changes via PR, auto-synced
- **No manual changes**: Protect production namespaces
- **Config validation**: CI checks required keys exist in all envs
- **Drift detection**: Daily job comparing actual vs desired state
- **Secrets management**: External secrets operator (AWS Secrets Manager, Vault)

## Verification

1. Make config change via PR
2. Verify auto-sync to all environments
3. Run config validation in CI
4. Confirm zero drift after 24h

## Related Runbooks

- [Feature Flag Flip](./application_feature_flag_flip.md)
- [Deployment Rollback](./application_deployment_rollback.md)

---

*Last updated: 2026-12-01 | Author: Incident Triage Team*