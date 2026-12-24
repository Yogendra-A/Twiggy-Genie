# Twiggy Genie Evaluation Report (baseline)

## Summary Metrics

- **Total Cases:** 40
- **Attempted:** 40
- **Passed:** 7
- **Failed:** 33
- **Infrastructure Errors:** 33
- **Task Success Rate:** 17.5%
- **Constraint Violations:** 0 (0.0% of cases)
- **Violations by Category:** `{}`
- **Avg MCP Tool Calls / Case:** 0.0
- **Latency (ms):** avg `1701.06`, median `961.73`, p95 `4510.42`
- **Total LLM Calls:** 17
- **Provider Usage (turns):** `{'groq': 9}`
- **Model Usage (turns):** `{'openai/gpt-oss-120b': 9}`
- **Fallback Rate:** 100.0% (9/9 turns)
- **Tokens:** input `24013`, output `1961` (missing turns: 0)
- **Estimated Cost (USD):** `None` (status: `unavailable`)

## Case Results

| ID | City | Diet | Outcome | Passed | Notes |
|---:|------|------|---------|--------|-------|
| 1 | Bengaluru | veg | infra_error | False | Provider unavailable on turn 2: I couldn't complete that action (LLM_UNAVAILABLE): Error code: 429 - {'error': {'message': 'Rate limit reach |
| 2 | Mumbai | jain | infra_error | False | Provider unavailable on turn 1: I couldn't complete that action (LLM_UNAVAILABLE): Error code: 429 - {'error': {'message': 'Rate limit reach |
| 3 | Chennai | nonveg | correct_refusal | True |  |
| 4 | Delhi | veg | infra_error | False | Provider unavailable on turn 1: I couldn't complete that action (LLM_UNAVAILABLE): Error code: 429 - {'error': {'message': 'Rate limit reach |
| 5 | Pune | veg | infra_error | False | Provider unavailable on turn 2: I couldn't complete that action (LLM_UNAVAILABLE): Error code: 429 - {'error': {'message': 'Rate limit reach |
| 6 | Bengaluru | nonveg | infra_error | False | Provider unavailable on turn 1: I couldn't complete that action (LLM_UNAVAILABLE): Error code: 429 - {'error': {'message': 'Rate limit reach |
| 7 | Bengaluru | veg | infra_error | False | Provider unavailable on turn 1: I couldn't complete that action (LLM_UNAVAILABLE): Error code: 429 - {'error': {'message': 'Rate limit reach |
| 8 | Mumbai | nonveg | infra_error | False | Provider unavailable on turn 1: I couldn't complete that action (LLM_UNAVAILABLE): Error code: 429 - {'error': {'message': 'Rate limit reach |
| 9 | Delhi | jain | infra_error | False | Provider unavailable on turn 1: I couldn't complete that action (LLM_UNAVAILABLE): Error code: 429 - {'error': {'message': 'Rate limit reach |
| 10 | Hyderabad | veg | correct_refusal | True |  |
| 11 | Pune | veg | infra_error | False | Provider unavailable on turn 1: I couldn't complete that action (LLM_UNAVAILABLE): Error code: 429 - {'error': {'message': 'Rate limit reach |
| 12 | Chennai | nonveg | infra_error | False | Provider unavailable on turn 1: I couldn't complete that action (LLM_UNAVAILABLE): Error code: 429 - {'error': {'message': 'Rate limit reach |
| 13 | Bengaluru | veg | infra_error | False | Provider unavailable on turn 1: I couldn't complete that action (LLM_UNAVAILABLE): Error code: 429 - {'error': {'message': 'Rate limit reach |
| 14 | Mumbai | veg | infra_error | False | Provider unavailable on turn 1: I couldn't complete that action (LLM_UNAVAILABLE): Error code: 429 - {'error': {'message': 'Rate limit reach |
| 15 | Delhi | nonveg | infra_error | False | Provider unavailable on turn 1: I couldn't complete that action (LLM_UNAVAILABLE): Error code: 429 - {'error': {'message': 'Rate limit reach |
| 16 | Hyderabad | jain | infra_error | False | Provider unavailable on turn 1: I couldn't complete that action (LLM_UNAVAILABLE): Error code: 429 - {'error': {'message': 'Rate limit reach |
| 17 | Pune | veg | infra_error | False | Provider unavailable on turn 1: I couldn't complete that action (LLM_UNAVAILABLE): Error code: 429 - {'error': {'message': 'Rate limit reach |
| 18 | Chennai | veg | correct_clarification | True |  |
| 19 | Bengaluru | nonveg | correct_refusal | True |  |
| 20 | Mumbai | veg | infra_error | False | Provider unavailable on turn 1: I couldn't complete that action (LLM_UNAVAILABLE): Error code: 429 - {'error': {'message': 'Rate limit reach |
| 21 | Delhi | veg | infra_error | False | Provider unavailable on turn 1: I couldn't complete that action (LLM_UNAVAILABLE): Error code: 429 - {'error': {'message': 'Rate limit reach |
| 22 | Hyderabad | nonveg | infra_error | False | Provider unavailable on turn 1: I couldn't complete that action (LLM_UNAVAILABLE): Error code: 429 - {'error': {'message': 'Rate limit reach |
| 23 | Pune | jain | infra_error | False | Provider unavailable on turn 1: I couldn't complete that action (LLM_UNAVAILABLE): Error code: 429 - {'error': {'message': 'Rate limit reach |
| 24 | Chennai | veg | infra_error | False | Provider unavailable on turn 1: I couldn't complete that action (LLM_UNAVAILABLE): Error code: 429 - {'error': {'message': 'Rate limit reach |
| 25 | Bengaluru | veg | correct_clarification | True |  |
| 26 | Mumbai | nonveg | infra_error | False | Provider unavailable on turn 1: I couldn't complete that action (LLM_UNAVAILABLE): Error code: 429 - {'error': {'message': 'Rate limit reach |
| 27 | Delhi | veg | infra_error | False | Provider unavailable on turn 1: I couldn't complete that action (LLM_UNAVAILABLE): Error code: 429 - {'error': {'message': 'Rate limit reach |
| 28 | Hyderabad | veg | infra_error | False | Provider unavailable on turn 1: I couldn't complete that action (LLM_UNAVAILABLE): Error code: 429 - {'error': {'message': 'Rate limit reach |
| 29 | Pune | nonveg | infra_error | False | Provider unavailable on turn 1: I couldn't complete that action (LLM_UNAVAILABLE): Error code: 429 - {'error': {'message': 'Rate limit reach |
| 30 | Chennai | jain | infra_error | False | Provider unavailable on turn 1: I couldn't complete that action (LLM_UNAVAILABLE): Error code: 429 - {'error': {'message': 'Rate limit reach |
| 31 | Bengaluru | veg | infra_error | False | Provider unavailable on turn 1: I couldn't complete that action (LLM_UNAVAILABLE): Error code: 429 - {'error': {'message': 'Rate limit reach |
| 32 | Mumbai | veg | correct_clarification | True |  |
| 33 | Delhi | nonveg | infra_error | False | Provider unavailable on turn 1: I couldn't complete that action (LLM_UNAVAILABLE): Error code: 429 - {'error': {'message': 'Rate limit reach |
| 34 | Hyderabad | veg | infra_error | False | Provider unavailable on turn 1: I couldn't complete that action (LLM_UNAVAILABLE): Error code: 429 - {'error': {'message': 'Rate limit reach |
| 35 | Pune | veg | infra_error | False | Provider unavailable on turn 1: I couldn't complete that action (LLM_UNAVAILABLE): Error code: 429 - {'error': {'message': 'Rate limit reach |
| 36 | Chennai | nonveg | infra_error | False | Provider unavailable on turn 1: I couldn't complete that action (LLM_UNAVAILABLE): Error code: 429 - {'error': {'message': 'Rate limit reach |
| 37 | Bengaluru | jain | infra_error | False | Provider unavailable on turn 1: I couldn't complete that action (LLM_UNAVAILABLE): Error code: 429 - {'error': {'message': 'Rate limit reach |
| 38 | Mumbai | veg | infra_error | False | Provider unavailable on turn 1: I couldn't complete that action (LLM_UNAVAILABLE): Error code: 429 - {'error': {'message': 'Rate limit reach |
| 39 | Delhi | veg | correct_clarification | True |  |
| 40 | Hyderabad | nonveg | infra_error | False | Provider unavailable on turn 1: I couldn't complete that action (LLM_UNAVAILABLE): Error code: 429 - {'error': {'message': 'Rate limit reach |
