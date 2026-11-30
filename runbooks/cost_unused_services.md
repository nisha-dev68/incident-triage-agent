# Runbook: Unused/Abandoned Cloud Services

**Category:** Cost  
**Severity:** Low  
**Tags:** [cost, unused, abandoned, zombie, cleanup]

---

## Problem Statement

Cloud services (databases, queues, buckets, functions) provisioned but no longer used, silently accumulating charges.

## Symptoms

- Charges for services with no recent activity
- Resources not tagged with owner/project
- Services created by departed team members
- "Zombie" resources from proof-of-concepts

## Detection

```bash
# AWS: Find RDS instances with no connections
aws cloudwatch get-metric-statistics \
  --namespace AWS/RDS \
  --metric-name DatabaseConnections \
  --dimensions Name=DBInstanceIdentifier,Value=mydb \
  --start-time 2026-11-24T00:00:00Z \
  --end-time 2026-12-01T00:00:00Z \
  --period 86400 \
  --statistics Maximum

# Find S3 buckets with no recent access
aws s3api list-buckets --query 'Buckets[].Name' | \
  xargs -I {} aws s3api get-bucket-location --bucket {} | \
  # Check last access time via CloudTrail or S3 access logs

# Lambda functions with zero invocations
aws lambda list-functions --query 'Functions[].[FunctionName,LastModified]' --output table
```

## Root Cause Analysis

1. **No decommission process**: Resources created but never deleted
2. **Missing tags**: No owner to contact for cleanup
3. **POC/prototype left running**: Temporary resources become permanent
4. **Service replacement**: New service deployed, old one not removed
5. **Team/org changes**: Resources owned by disbanded teams

## Resolution

### Automated Discovery
```python
# find_unused.py
import boto3
from datetime import datetime, timedelta

def find_unused_rds(days_inactive=14):
    rds = boto3.client('rds')
    cw = boto3.client('cloudwatch')
    
    instances = rds.describe_db_instances()['DBInstances']
    unused = []
    
    for db in instances:
        if db['DBInstanceStatus'] != 'available':
            continue
            
        metrics = cw.get_metric_statistics(
            Namespace='AWS/RDS',
            MetricName='DatabaseConnections',
            Dimensions=[{'Name': 'DBInstanceIdentifier', 'Value': db['DBInstanceIdentifier']}],
            StartTime=datetime.utcnow() - timedelta(days=days_inactive),
            EndTime=datetime.utcnow(),
            Period=86400,
            Statistics=['Maximum']
        )
        
        max_connections = max((d['Maximum'] for d in metrics['Datapoints']), default=0)
        if max_connections == 0:
            unused.append({
                'id': db['DBInstanceIdentifier'],
                'engine': db['Engine'],
                'class': db['DBInstanceClass'],
                'monthly_cost': estimate_rds_cost(db['DBInstanceClass'], db['Engine']),
                'tags': {t['Key']: t['Value'] for t in db.get('TagList', [])}
            })
    
    return unused

def find_unused_lambda(days_inactive=30):
    lambda_client = boto3.client('lambda')
    cw = boto3.client('cloudwatch')
    
    functions = lambda_client.list_functions()['Functions']
    unused = []
    
    for fn in functions:
        metrics = cw.get_metric_statistics(
            Namespace='AWS/Lambda',
            MetricName='Invocations',
            Dimensions=[{'Name': 'FunctionName', 'Value': fn['FunctionName']}],
            StartTime=datetime.utcnow() - timedelta(days=days_inactive),
            EndTime=datetime.utcnow(),
            Period=86400,
            Statistics=['Sum']
        )
        
        total_invocations = sum(d['Sum'] for d in metrics['Datapoints'])
        if total_invocations == 0:
            unused.append({
                'name': fn['FunctionName'],
                'runtime': fn['Runtime'],
                'last_modified': fn['LastModified'],
                'tags': fn.get('Tags', {})
            })
    
    return unused
```

### Safe Decommission Process
```python
def decommission_resource(resource_type, resource_id, dry_run=True):
    """Safely decommission with verification steps."""
    steps = [
        ("verify_unused", lambda: verify_no_traffic(resource_type, resource_id)),
        ("backup", lambda: create_final_backup(resource_type, resource_id)),
        ("notify_owner", lambda: notify_tags_owner(resource_id)),
        ("wait_period", lambda: wait(7 * 24 * 3600)),  # 7 days
        ("delete", lambda: actually_delete(resource_type, resource_id)),
    ]
    
    for name, step in steps:
        logger.info(f"decommission_step", resource=resource_id, step=name)
        if not dry_run:
            step()
    
    return {"resource": resource_id, "status": "completed" if not dry_run else "dry_run_complete"}
```

## Prevention

- **Mandatory tags**: `owner`, `project`, `environment`, `ttl`
- **TTL enforcement**: Auto-delete resources past TTL without renewal
- **Quarterly audits**: Review all resources, confirm ownership
- **Decommission checklist**: Required before deleting any resource
- **Cost allocation tags**: Enable on all cloud accounts

## Verification

1. Run discovery script → list candidates
2. Verify each with owner (or auto-delete if no owner after 30 days)
3. Track monthly savings from cleanup
4. Zero "unknown owner" resources after 90 days

## Related Runbooks

- [Idle Resource Detection](./cost_idle_resource_detection.md)
- [Over-Provisioned Instances](./cost_over_provisioned_instances.md)

---

*Last updated: 2026-12-01 | Author: Incident Triage Team*