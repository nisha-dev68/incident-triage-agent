# Runbook: LLM Token Budget Breach

**Category:** Cost  
**Severity:** High  
**Tags:** [cost, llm, tokens, budget, ai, openai]

---

## Problem Statement

AI/LLM token usage exceeds budget, causing unexpected costs. Critical for agent-based systems where each incident triggers multiple LLM calls.

## Symptoms

- Daily/monthly token spend exceeds threshold
- Cost alerts from cloud provider or OpenAI dashboard
- Agent loops consuming excessive tokens
- Uncached repeated queries to LLM

## Detection

```python
# Token tracking middleware
TOKEN_BUDGET_DAILY = 5.00  # USD
TOKEN_BUDGET_PER_INCIDENT = 0.50  # USD

async def track_tokens(agent_name: str, input_tokens: int, output_tokens: int, model: str):
    cost = calculate_cost(input_tokens, output_tokens, model)
    
    # Record in metrics
    TOKEN_USAGE.labels(agent=agent_name, model=model).inc(cost)
    DAILY_TOKEN_SPEND.inc(cost)
    INCIDENT_TOKEN_SPEND.labels(incident_id=current_incident_id).inc(cost)
    
    # Check budgets
    if DAILY_TOKEN_SPEND._value.get() > TOKEN_BUDGET_DAILY:
        alert_oncall("daily_token_budget_exceeded", spend=DAILY_TOKEN_SPEND._value.get())
    
    if INCIDENT_TOKEN_SPEND.labels(incident_id=current_incident_id)._value.get() > TOKEN_BUDGET_PER_INCIDENT:
        alert_oncall("incident_token_budget_exceeded", 
                    incident=current_incident_id,
                    spend=INCIDENT_TOKEN_SPEND.labels(incident_id=current_incident_id)._value.get())

def calculate_cost(input_tokens: int, output_tokens: int, model: str) -> float:
    pricing = {
        "gpt-4o-mini": {"input": 0.15/1_000_000, "output": 0.60/1_000_000},
        "gpt-4o": {"input": 2.50/1_000_000, "output": 10.00/1_000_000},
        "gpt-3.5-turbo": {"input": 0.50/1_000_000, "output": 1.50/1_000_000},
    }
    p = pricing.get(model, pricing["gpt-4o-mini"])
    return (input_tokens * p["input"]) + (output_tokens * p["output"])
```

## Root Cause Analysis

1. **No token budget enforcement**: Agents call LLM without limits
2. **Redundant context**: Sending full history instead of summaries
3. **No caching**: Same queries re-embedded and re-processed
4. **Model mismatch**: Using GPT-4o when GPT-4o-mini suffices
5. **Agent loops**: Retry logic calling LLM repeatedly on failure

## Resolution

### Enforce Per-Incident Budget
```python
class TokenBudgetExceeded(Exception):
    pass

class BudgetedLLMClient:
    def __init__(self, client, incident_id: str, budget_usd: float = 0.50):
        self.client = client
        self.incident_id = incident_id
        self.budget_usd = budget_usd
        self.spent_usd = 0.0
    
    async def chat_completion(self, messages, model="gpt-4o-mini", **kwargs):
        # Estimate cost before call
        estimated_input = estimate_tokens(messages)
        estimated_cost = calculate_cost(estimated_input, 500, model)  # Assume 500 output
        
        if self.spent_usd + estimated_cost > self.budget_usd:
            raise TokenBudgetExceeded(f"Incident {self.incident_id} budget exceeded")
        
        response = await self.client.chat.completions.create(
            model=model, messages=messages, **kwargs
        )
        
        actual_cost = calculate_cost(
            response.usage.prompt_tokens,
            response.usage.completion_tokens,
            model
        )
        self.spent_usd += actual_cost
        
        return response
```

### Implement Caching
```python
from functools import lru_cache
import hashlib

class CachedLLMClient:
    def __init__(self, client):
        self.client = client
        self.cache = {}
    
    def _cache_key(self, messages, model, **kwargs):
        content = str(messages) + model + str(sorted(kwargs.items()))
        return hashlib.sha256(content.encode()).hexdigest()[:16]
    
    async def chat_completion(self, messages, model="gpt-4o-mini", **kwargs):
        key = self._cache_key(messages, model, **kwargs)
        
        if key in self.cache:
            TOKEN_CACHE_HITS.inc()
            return self.cache[key]
        
        response = await self.client.chat.completions.create(
            model=model, messages=messages, **kwargs
        )
        
        self.cache[key] = response
        return response
```

### Use Cheaper Models for Simple Tasks
```python
MODEL_SELECTION = {
    "diagnosis": "gpt-4o-mini",      # Complex reasoning
    "summarization": "gpt-4o-mini",  # Simple extraction
    "classification": "gpt-3.5-turbo",  # Binary choice
    "patch_generation": "gpt-4o",    # Code generation needs quality
}

async def route_to_model(task_type: str, messages, **kwargs):
    model = MODEL_SELECTION.get(task_type, "gpt-4o-mini")
    return await client.chat_completion(messages, model=model, **kwargs)
```

## Prevention

- Hard budget limits per incident and per day
- Automatic model selection by task complexity
- Aggressive caching (embedding + exact match)
- Prompt compression: summarize context before sending
- Monitor token usage in real-time dashboard

## Verification

1. Set daily budget to $1 → verify alerts fire
2. Run 10 incidents → verify per-incident budget enforced
3. Check cache hit rate > 30%
4. Confirm monthly cost < projection

## Related Runbooks

- [Idle Resource Detection](./cost_idle_resource_detection.md)
- [Over-Provisioned Instances](./cost_over_provisioned_instances.md)

---

*Last updated: 2026-12-01 | Author: Incident Triage Team*