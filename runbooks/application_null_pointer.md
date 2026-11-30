# Runbook: Null Pointer / AttributeError in Production

**Category:** Application  
**Severity:** High  
**Tags:** [null-pointer, attributeerror, bug, regression, defensive-coding]

---

## Problem Statement

Application crashes with NullPointerException (Java), AttributeError (Python), or segfault (Go/C++) due to unexpected None/null values.

## Symptoms

- 500 errors on specific endpoints
- Stack traces showing `.attribute` on None or `NoneType` has no attribute
- Error rate spikes after deployment
- Specific user actions trigger crashes

## Detection

```bash
# Search for null/None errors in logs
grep -E "NoneType|AttributeError|NullPointer|nil pointer" /var/log/app/*.log | tail -20

# Group by endpoint
grep "AttributeError" /var/log/app/*.log | \
  awk '{print $7}' | sort | uniq -c | sort -nr
```

## Root Cause Analysis

1. **Missing null checks**: Code assumes value exists
2. **Database NULLs**: ORM returns None for nullable columns
3. **API response changes**: Third-party returns null for previously required fields
4. **Race condition**: Object deleted between check and use
5. **Incomplete initialization**: Object created but not fully populated
6. **Feature flag rollout**: New code path accesses old data structure

## Resolution

### Immediate: Add Defensive Checks
```python
# Before
def process_user(user):
    return user.profile.settings.theme  # Crashes if profile/settings None

# After: Safe navigation
def process_user(user):
    return getattr(getattr(user, 'profile', None), 'settings', None)?.theme or 'default'

# Or explicit checks
def process_user(user):
    if not user or not user.profile or not user.profile.settings:
        return 'default'
    return user.profile.settings.theme
```

### Use Optional Types (Python 3.10+)
```python
from typing import Optional

def get_user_theme(user: Optional[User]) -> str:
    if user is None:
        return 'default'
    if user.profile is None:
        return 'default'
    if user.profile.settings is None:
        return 'default'
    return user.profile.settings.theme
```

### Database: Handle NULLs Explicitly
```python
# SQLAlchemy: Use coalesce or handle None
user = session.query(User).filter(User.id == user_id).first()
theme = user.profile.settings.theme if user and user.profile and user.profile.settings else 'default'

# Or in query
theme = session.query(coalesce(User.profile.settings.theme, 'default')).scalar()
```

## Prevention

- Enable strict null checks in type checker (mypy `--strict`)
- Add `Optional[]` types everywhere
- Use `dataclasses` with default values
- Contract testing for external APIs
- Canary deployments with error rate monitoring

## Verification

1. Deploy fix to staging
2. Run integration tests with null injection
3. Monitor error rate for 24h
4. Confirm zero null-related crashes

## Related Runbooks

- [Config Drift](./application_config_drift.md)
- [Feature Flag Flip](./application_feature_flag_flip.md)

---

*Last updated: 2026-12-01 | Author: Incident Triage Team*