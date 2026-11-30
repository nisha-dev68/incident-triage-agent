# Runbook: Over-Provisioned Cloud Instances

**Category:** Cost  
**Severity:** Medium  
**Tags:** [cost, right-sizing, over-provisioned, capacity, optimization]

---

## Problem Statement

Compute instances (EC2, VMs, Kubernetes nodes) are larger than needed for actual workload, wasting money.

## Symptoms

- Consistently low CPU utilization (<20%) on production instances
- Memory utilization well below allocated
- Cloud bill shows compute as largest cost category
- Same instance type used for all workloads regardless of profile

## Detection

```bash
# AWS: Check instance utilization over 14 days
aws cloudwatch get-metric-statistics \
  --namespace AWS/EC2 \
  --metric-name CPUUtilization \
  --dimensions Name=InstanceId,Value=i-12345 \
  --start-time 2026-11-17T00:00:00Z \
  --end-time 2026-12-01T00:00:00Z \
  --period 86400 \
  --statistics Average,Maximum

# Kubernetes: Node resource utilization
kubectl top nodes
kubectl describe node <node-name> | grep -A5 "Allocated resources"
```

## Root Cause Analysis

1. **One-size-fits-all**: Using same instance type for all services
2. **Peak capacity planning**: Sized for Black Friday, runs at 10% rest of year
3. **No right-sizing process**: Never reviewed after initial provisioning
4. **Fear of undersizing**: Over-provisioned "just in case"
5. **Legacy choices**: Instance types from 3 years ago, newer generations more efficient

## Resolution

### Right-Sizing Analysis
```python
# right_sizing.py
def analyze_instance(instance_id, metrics_14d):
    avg_cpu = statistics.mean(m['Average'] for m in metrics_14d['CPUUtilization'])
    max_cpu = max(m['Maximum'] for m in metrics_14d['CPUUtilization'])
    avg_mem = statistics.mean(m['Average'] for m in metrics_14d['MemoryUtilization'])
    max_mem = max(m['Maximum'] for m in metrics_14d['MemoryUtilization'])
    
    # Headroom: keep 2x peak for safety
    required_cpu = max_cpu * 2
    required_mem = max_mem * 2
    
    current_specs = INSTANCE_SPECS[current_type]
    
    # Find smaller instance that meets requirements
    for candidate_type, specs in sorted(INSTANCE_SPECS.items(), key=lambda x: x[1]['vcpu']):
        if specs['vcpu'] >= required_cpu and specs['memory_gb'] >= required_mem:
            if specs['cost_per_hour'] < current_specs['cost_per_hour']:
                return {
                    'current': current_type,
                    'recommended': candidate_type,
                    'monthly_savings': (current_specs['cost_per_hour'] - specs['cost_per_hour']) * 730,
                    'cpu_headroom': specs['vcpu'] / required_cpu,
                    'mem_headroom': specs['memory_gb'] / required_mem
                }
    
    return {'current': current_type, 'recommended': current_type, 'reason': 'already optimal'}

INSTANCE_SPECS = {
    't3.micro': {'vcpu': 2, 'memory_gb': 1, 'cost_per_hour': 0.0104},
    't3.small': {'vcpu': 2, 'memory_gb': 2, 'cost_per_hour': 0.0208},
    't3.medium': {'vcpu': 2, 'memory_gb': 4, 'cost_per_hour': 0.0416},
    't3.large': {'vcpu': 2, 'memory_gb': 8, 'cost_per_hour': 0.0832},
    't3.xlarge': {'vcpu': 4, 'memory_gb': 16, 'cost_per_hour': 0.1664},
    # ... add more
}
```

### Implement Auto-Scaling Instead
```yaml
# Kubernetes: HPA instead of fixed replicas
apiVersion: autoscaling/v2
kind: HorizontalPodAutoscaler
metadata:
  name: order-api-hpa
spec:
  scaleTargetRef:
    apiVersion: apps/v1
    kind: Deployment
    name: order-api
  minReplicas: 2
  maxReplicas: 20
  metrics:
  - type: Resource
    resource:
      name: cpu
      target:
        type: Utilization
        averageUtilization: 70
  - type: Resource
    resource:
      name: memory
      target:
        type: Utilization
        averageUtilization: 80
  behavior:
    scaleDown:
      stabilizationWindowSeconds: 300
      policies:
      - type: Percent
        value: 10
        periodSeconds: 60
    scaleUp:
      stabilizationWindowSeconds: 0
      policies:
      - type: Percent
        value: 100
        periodSeconds: 15
      - type: Pods
        value: 4
        periodSeconds: 15
      selectPolicy: Max
```

### Use Spot/Preemptible for Fault-Tolerant Workloads
```yaml
# Kubernetes: Node pool with spot instances
apiVersion: karpenter.sh/v1beta1
kind: NodePool
metadata:
  name: spot-pool
spec:
  template:
    spec:
      requirements:
      - key: karpenter.sh/capacity-type
        operator: In
        values: ["spot"]
      - key: karpenter.k8s.aws/instance-category
        operator: In
        values: ["t3", "t3a", "t4g"]
  disruption:
    consolidationPolicy: WhenEmpty
    consolidateAfter: 30s
```

## Prevention

- Monthly right-sizing review (automated report)
- Default to auto-scaling, not fixed capacity
- Use newer generation instances (better price/performance)
- Spot instances for batch/fault-tolerant workloads
- Tag instances with `owner` and `review-date`

## Verification

1. Run right-sizing analysis on all production instances
2. Apply recommendations to staging first
3. Monitor 1 week for performance impact
4. Roll to production with rollback plan
5. Track monthly savings

## Related Runbooks

- [Idle Resource Detection](./cost_idle_resource_detection.md)
- [Token Budget Breach](./cost_token_budget_breach.md)

---

*Last updated: 2026-12-01 | Author: Incident Triage Team*