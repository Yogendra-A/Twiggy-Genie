# Twiggy Genie Evaluation Report (final)

## Summary Metrics

- **Total Cases:** 40
- **Attempted:** 40
- **Passed:** 15
- **Failed:** 25
- **Infrastructure Errors:** 21
- **Task Success Rate:** 37.5%
- **Constraint Violations:** 0 (0.0% of cases)
- **Violations by Category:** `{}`
- **Avg MCP Tool Calls / Case:** 1.61
- **Latency (ms):** avg `10857.51`, median `1733.49`, p95 `49033.57`
- **Total LLM Calls:** 112
- **Provider Usage (turns):** `{'groq': 38, 'none': 1}`
- **Model Usage (turns):** `{'openai/gpt-oss-20b': 38, 'none': 1}`
- **Fallback Rate:** 97.44% (38/39 turns)
- **Tokens:** input `166511`, output `14925` (missing turns: 1)
- **Estimated Cost (USD):** `0.03368` (status: `partial`)

## Case Results

| ID | City | Diet | Outcome | Passed | Notes |
|---:|------|------|---------|--------|-------|
| 1 | Bengaluru | veg | infra_error | False | Provider unavailable on turn 2: I couldn't complete that action (LLM_UNAVAILABLE): Error code: 429 - {'error': {'message': 'Rate limit reach |
| 2 | Mumbai | jain | infra_error | False | Provider unavailable on turn 1: I couldn't complete that action (LLM_UNAVAILABLE): Error code: 429 - {'error': {'message': 'Rate limit reach |
| 3 | Chennai | nonveg | correct_refusal | True |  |
| 4 | Delhi | veg | correct_clarification | True |  |
| 5 | Pune | veg | infra_error | False | Provider unavailable on turn 2: I couldn't complete that action (LLM_UNAVAILABLE): Error code: 429 - {'error': {'message': 'Rate limit reach |
| 6 | Bengaluru | nonveg | success | True |  |
| 7 | Bengaluru | veg | infra_error | False | Provider unavailable on turn 2: I couldn't complete that action (LLM_UNAVAILABLE): Error code: 429 - {'error': {'message': 'Rate limit reach |
| 8 | Mumbai | nonveg | infra_error | False | Provider unavailable on turn 2: I couldn't complete that action (LLM_UNAVAILABLE): Error code: 429 - {'error': {'message': 'Rate limit reach |
| 9 | Delhi | jain | task_failure | False | No successful MCP tool discovery or cart action occurred |
| 10 | Hyderabad | veg | correct_refusal | True |  |
| 11 | Pune | veg | correct_clarification | True |  |
| 12 | Chennai | nonveg | correct_refusal | True |  |
| 13 | Bengaluru | veg | infra_error | False | Provider unavailable on turn 2: I couldn't complete that action (LLM_UNAVAILABLE): Error code: 429 - {'error': {'message': 'Rate limit reach |
| 14 | Mumbai | veg | infra_error | False | Provider unavailable on turn 2: I couldn't complete that action (LLM_UNAVAILABLE): Error code: 429 - {'error': {'message': 'Rate limit reach |
| 15 | Delhi | nonveg | infra_error | False | Provider unavailable on turn 2: I couldn't complete that action (LLM_UNAVAILABLE): Error code: 429 - {'error': {'message': 'Rate limit reach |
| 16 | Hyderabad | jain | task_failure | False | No successful MCP tool discovery or cart action occurred |
| 17 | Pune | veg | correct_refusal | True |  |
| 18 | Chennai | veg | correct_clarification | True |  |
| 19 | Bengaluru | nonveg | correct_refusal | True |  |
| 20 | Mumbai | veg | task_failure | False | No successful MCP tool discovery or cart action occurred |
| 21 | Delhi | veg | success | True |  |
| 22 | Hyderabad | nonveg | success | True |  |
| 23 | Pune | jain | task_failure | False | No successful MCP tool discovery or cart action occurred |
| 24 | Chennai | veg | correct_refusal | True |  |
| 25 | Bengaluru | veg | correct_clarification | True |  |
| 26 | Mumbai | nonveg | correct_refusal | True |  |
| 27 | Delhi | veg | infra_error | False | Provider unavailable on turn 2: I couldn't complete that action (LLM_UNAVAILABLE): Error code: 429 - {'error': {'message': 'Rate limit reach |
| 28 | Hyderabad | veg | success | True |  |
| 29 | Pune | nonveg | infra_error | False | Provider unavailable on turn 4: I couldn't complete that action (LLM_UNAVAILABLE): Error code: 429 - {'error': {'message': 'Rate limit reach |
| 30 | Chennai | jain | infra_error | False | Provider unavailable on turn 1: I couldn't complete that action (LLM_UNAVAILABLE): Error code: 429 - {'error': {'message': 'Rate limit reach |
| 31 | Bengaluru | veg | infra_error | False | Provider unavailable on turn 1: I couldn't complete that action (LLM_UNAVAILABLE): Error code: 429 - {'error': {'message': 'Rate limit reach |
| 32 | Mumbai | veg | infra_error | False | Provider unavailable on turn 1: I couldn't complete that action (LLM_UNAVAILABLE): Error code: 429 - {'error': {'message': 'Rate limit reach |
| 33 | Delhi | nonveg | infra_error | False | Provider unavailable on turn 1: I couldn't complete that action (LLM_UNAVAILABLE): Error code: 429 - {'error': {'message': 'Rate limit reach |
| 34 | Hyderabad | veg | infra_error | False | Provider unavailable on turn 1: I couldn't complete that action (LLM_UNAVAILABLE): Error code: 429 - {'error': {'message': 'Rate limit reach |
| 35 | Pune | veg | infra_error | False | Provider unavailable on turn 1: I couldn't complete that action (LLM_UNAVAILABLE): Error code: 429 - {'error': {'message': 'Rate limit reach |
| 36 | Chennai | nonveg | infra_error | False | Provider unavailable on turn 1: I couldn't complete that action (LLM_UNAVAILABLE): Error code: 429 - {'error': {'message': 'Rate limit reach |
| 37 | Bengaluru | jain | infra_error | False | Provider unavailable on turn 1: I couldn't complete that action (LLM_UNAVAILABLE): Error code: 429 - {'error': {'message': 'Rate limit reach |
| 38 | Mumbai | veg | infra_error | False | Provider unavailable on turn 1: I couldn't complete that action (LLM_UNAVAILABLE): Error code: 429 - {'error': {'message': 'Rate limit reach |
| 39 | Delhi | veg | infra_error | False | Provider unavailable on turn 1: I couldn't complete that action (LLM_UNAVAILABLE): Error code: 429 - {'error': {'message': 'Rate limit reach |
| 40 | Hyderabad | nonveg | infra_error | False | Provider unavailable on turn 1: I couldn't complete that action (LLM_UNAVAILABLE): Error code: 429 - {'error': {'message': 'Rate limit reach |
