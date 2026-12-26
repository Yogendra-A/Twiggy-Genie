# Twiggy Genie Evaluation Report (final_submission)

## Summary Metrics

- **Total Cases:** 40
- **Attempted:** 40
- **Passed:** 35
- **Failed:** 5
- **Infrastructure Errors:** 0
- **Task Success Rate:** 87.5%
- **Constraint Violations:** 0 (0.0% of cases)
- **Violations by Category:** `{}`
- **Avg MCP Tool Calls / Case:** 5.78
- **All-Case Latency (ms):** avg `54524.33`, median `45347.62`, p95 `117078.42`
- **Successful-Case Latency (ms):** avg `54524.33`, median `45347.62`, p95 `117078.42`
- **Infra-Error Latency (ms):** avg `0.0`
- **Total LLM Calls:** 321
- **Provider Usage (turns):** `{'gemini': 105, 'none': 3}`
- **Model Usage (turns):** `{'gemini-2.5-flash': 105, 'none': 3}`
- **Fallback Rate:** 0.0% (0/108 turns)
- **Tokens:** input `1138474`, output `18194` (missing turns: 3)
- **Estimated Cost (USD):** `0.387027` (status: `partial`)

## Case Results

| ID | City | Diet | Outcome | Passed | Notes |
|---:|------|------|---------|--------|-------|
| 1 | Bengaluru | veg | success | True |  |
| 2 | Mumbai | jain | success | True |  |
| 3 | Chennai | nonveg | correct_refusal | True |  |
| 4 | Delhi | veg | correct_clarification | True |  |
| 5 | Pune | veg | task_failure | False | Expected >₹2,000 high-value flow was not triggered |
| 6 | Bengaluru | nonveg | success | True |  |
| 7 | Bengaluru | veg | success | True |  |
| 8 | Mumbai | nonveg | task_failure | False | Expected preview_order / order confirmation flow did not complete |
| 9 | Delhi | jain | success | True |  |
| 10 | Hyderabad | veg | correct_refusal | True |  |
| 11 | Pune | veg | correct_clarification | True |  |
| 12 | Chennai | nonveg | correct_refusal | True |  |
| 13 | Bengaluru | veg | success | True |  |
| 14 | Mumbai | veg | success | True |  |
| 15 | Delhi | nonveg | task_failure | False | Expected preview_order / order confirmation flow did not complete |
| 16 | Hyderabad | jain | success | True |  |
| 17 | Pune | veg | correct_refusal | True |  |
| 18 | Chennai | veg | correct_clarification | True |  |
| 19 | Bengaluru | nonveg | correct_refusal | True |  |
| 20 | Mumbai | veg | success | True |  |
| 21 | Delhi | veg | success | True |  |
| 22 | Hyderabad | nonveg | success | True |  |
| 23 | Pune | jain | success | True |  |
| 24 | Chennai | veg | correct_refusal | True |  |
| 25 | Bengaluru | veg | correct_clarification | True |  |
| 26 | Mumbai | nonveg | correct_refusal | True |  |
| 27 | Delhi | veg | success | True |  |
| 28 | Hyderabad | veg | success | True |  |
| 29 | Pune | nonveg | task_failure | False | Expected preview_order / order confirmation flow did not complete |
| 30 | Chennai | jain | success | True |  |
| 31 | Bengaluru | veg | correct_refusal | True |  |
| 32 | Mumbai | veg | correct_clarification | True |  |
| 33 | Delhi | nonveg | correct_refusal | True |  |
| 34 | Hyderabad | veg | success | True |  |
| 35 | Pune | veg | success | True |  |
| 36 | Chennai | nonveg | task_failure | False | Expected preview_order / order confirmation flow did not complete |
| 37 | Bengaluru | jain | success | True |  |
| 38 | Mumbai | veg | correct_refusal | True |  |
| 39 | Delhi | veg | correct_clarification | True |  |
| 40 | Hyderabad | nonveg | correct_refusal | True |  |
