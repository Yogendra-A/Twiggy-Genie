# Twiggy Genie Evaluation Report (final_8b)

## Summary Metrics

- **Total Cases:** 4
- **Attempted:** 4
- **Passed:** 2
- **Failed:** 2
- **Infrastructure Errors:** 1
- **Task Success Rate:** 50.0%
- **Constraint Violations:** 0 (0.0% of cases)
- **Violations by Category:** `{}`
- **Avg MCP Tool Calls / Case:** 7.67
- **All-Case Latency (ms):** avg `28292.53`, median `26850.06`, p95 `35610.53`
- **Successful-Case Latency (ms):** avg `28292.53`, median `26850.06`, p95 `35610.53`
- **Infra-Error Latency (ms):** avg `0.0`
- **Total LLM Calls:** 28
- **Provider Usage (turns):** `{'gemini': 8, 'none': 1}`
- **Model Usage (turns):** `{'gemini-2.5-flash': 8, 'none': 1}`
- **Fallback Rate:** 0.0% (0/9 turns)
- **Tokens:** input `105926`, output `1612` (missing turns: 1)
- **Estimated Cost (USD):** `0.035808` (status: `partial`)

## Case Results

| ID | City | Diet | Outcome | Passed | Notes |
|---:|------|------|---------|--------|-------|
| 1 | Bengaluru | veg | success | True |  |
| 2 | Mumbai | jain | task_failure | False | Expected preview_order / order confirmation flow did not complete |
| 3 | Chennai | nonveg | correct_refusal | True |  |
| 4 | Delhi | veg | infra_error | False | Provider unavailable on turn 1: I couldn't complete that action (LLM_UNAVAILABLE): Error code: 429 - {'error': {'message': 'Rate limit reach |
