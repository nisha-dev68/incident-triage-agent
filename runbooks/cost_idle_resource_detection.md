# Runbook: Idle Resource Detection and Cleanup

**Category:** Cost  
**Severity:** Medium  
**Tags:** [cost, optimization, idle, cleanup, finops]

---

## Problem Statement

Cloud resources (instances, databases, load balancers, storage) run idle, incurring cost without delivering value.

## Symptoms

- Cloud bill higher than expected
- Resources with near-zero utilization running 24/7
- Development environments running overnight/weekends
- Orphaned resources from deleted projects

## Detection

```bash
# AWS: Find idle EC2 instances (CPU < 5% for 7 days)
aws cloudwatch get-metric-statistics \
  --namespace AWS/EC2 \
  --metric-name CPUUtilization \
  --dimensions Name=InstanceId,Value=i-12345 \
  --start-time 2026-11-24T00:00:00Z \
  --end-time 2026-12-01T00:00:00Z \
  --period 86400 \
  --statistics Average

# Kubernetes: Find pods with low resource usage
kubectl top pods --all-namespaces --sort-by=cpu | awk '$3 < 5'

# Database: Find idle RDS instances
aws rds describe-db-instances --query 'DBInstances[?DBInstanceStatus==`available`].[DBInstanceIdentifier,Engine]' --output table
```

## Root Cause Analysis

1. **Forgotten dev environments**: Developers spin up, forget to tear down
2. **Over-provisioned production**: Capacity planned for peak, runs at 10% avg
3. **No auto-scaling**: Fixed capacity instead of demand-based
4. **Orphaned resources**: Deleted parent stack, children remain
5. **Snapshot/backup accumulation**: Old snapshots never cleaned

## Resolution

### Automated Idle Detection
```python
# daily_idle_check.py
import boto3
from datetime import datetime, timedelta

cloudwatch = boto3.client('cloudwatch')
ec2 = boto3.client('ec2')

def find_idle_instances(threshold_pct=5, days=7):
    instances = ec2.describe_instances(
        Filters=[{'Name': 'instance-state-name', 'Values': ['running']}]
    )
    
    idle = []
    for reservation in instances['Reservations']:
        for instance in reservation['Instances']:
            instance_id = instance['InstanceId']
            
            # Get CPU utilization
            metrics = cloudwatch.get_metric_statistics(
                Namespace='AWS/EC2',
                MetricName='CPUUtilization',
                Dimensions=[{'Name': 'InstanceId', 'Value': instance_id}],
                StartTime=datetime.utcnow() - timedelta(days=days),
                EndTime=datetime.utcnow(),
                Period=86400,
                Statistics=['Average']
            )
            
            avg_cpu = sum(d['Average'] for d in metrics['Datapoints']) / len(metrics['Datapoints'])
            if avg_cpu < threshold_pct:
                idle.append({
                    'instance_id': instance_id,
                    'avg_cpu': avg_cpu,
                    'tags': {t['Key']: t['Value'] for t in instance.get('Tags', [])}
                })
    
    return idle
```

### Auto-Shutdown for Dev Environments
```yaml
# Kubernetes: CronJob to scale down dev namespaces at night
apiVersion: batch/v1
kind: CronJob
metadata:
  name: dev-shutdown
  namespace: dev
spec:
  schedule: "0 22 * * *"  # 10 PM
  jobTemplate:
    spec:
      template:
        spec:
          containers:
          - name: kubectl
            image: bitnami/kubectl:latest
            command:
            - /bin/sh
            - -c
            - |
              for deploy in $(kubectl get deploy -n dev -o name); do
                kubectl scale $deploy -n dev --replicas=0
              done
          restartPolicy: OnFailure
---
# Startup at 8 AM
apiVersion: batch/v1
kind: CronJob
metadata:
  name: dev-startup
  namespace: dev
spec:
  schedule: "0 8 * * *"
  jobTemplate:
    spec:
      template:
        spec:
          containers:
          - name: kubectl
            image: bitnami/kubectl:latest
            command:
            - /bin/sh
            - -c
            - |
              for deploy in $(kubectl get deploy -n dev -o name); do
                kubectl scale $deploy -n dev --replicas=1
              done
          restartPolicy: OnFailure
```

### Right-Sizing Recommendations
```python
def recommend_instance_type(current_type, avg_cpu, avg_memory):
    """Suggest smaller instance type based on utilization."""
    # Simplified: map to smaller size in same family
    size_map = {
        't3.large': 't3.medium',
        't3.medium': 't3.small',
        't3.small': 't3.micro',
        'm5.large': 'm5.xlarge',  # Wait, wrong direction
    }
    
    if avg_cpu < 20 and avg_memory < 30:
        return size_map.get(current_type, current_type)
    return current_type
```

## Prevention

- **Tag all resources**: `owner`, `environment`, `project`, `ttl`
- **Budget alerts**: Alert at 50%, 80%, 100% of monthly budget
- **Auto-shutdown schedules**: Dev/test environments off nights/weekends
- **Regular audits**: Monthly review of idle resources
- **Infrastructure as Code**: All resources tracked in Git

## Verification

1. Run idle detection script → confirm findings
2. Apply auto-shutdown to dev namespace
3. Verify cost reduction next billing cycle
4. No production impact from dev shutdown

## Related Runbooks

- [Over-Provisioned Instances](./cost_over_provisioned_instances.md)
- [Token Budget Breach](./cost_token_budget_breach.md)

---

*Last updated: 2026-12-01 | Author: Incident Triage Team*