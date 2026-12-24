# Twiggy Genie Evaluation Harness

Reproducible end-to-end evaluation framework for the 40 competition intents (`1797832421911-twiggy_genie_v1/twiggy_genie_v1/intents.json`) and supplemental adversarial suite (`eval/adversarial_cases.json`).

## Running Evaluations

```bash
# Full 40-intent original suite
python -m eval.run_eval --suite original --output-tag final --delay-seconds 3.0

# Selected intents
python -m eval.run_eval --suite original --ids 1,2,4,5,6 --output-tag spotcheck

# Supplemental adversarial suite
python -m eval.run_eval --suite adversarial --output-tag adversarial --delay-seconds 3.0
```

## Metric Definitions

- **Task Success Rate:** `(cases_passed / total_cases) * 100` (infrastructure errors remain in the denominator `total_cases`).
- **Constraint Violation Rate:** `(cases_with_violations / total_cases) * 100`.
- **Avg MCP Tool Calls:** Mean number of MCP tool calls executed per attempted case.
- **Latency (avg, median, P95):** Sum of per-turn wall-clock latencies (`wall_clock_latency_ms`) across each case.
- **Estimated Cost (USD):** Computed from recorded `input_tokens` and `output_tokens` multiplied by configured provider rates. If any turn lacks token counts or pricing configuration, `cost_status` is reported as `partial` or `unavailable` rather than reporting a false zero.

## Configured Pricing Sources (Effective 2026-12-24)

- **Groq `openai/gpt-oss-120b`:** `$0.33 / 1M` input tokens, `$0.71 / 1M` output tokens (Groq official pricing).
- **Groq `whisper-large-v3-turbo`:** `$0.04 / hour` of audio transcribed (Groq official pricing).
- **Google `gemini-2.5-flash`:** `$0.30 / 1M` input tokens, `$2.50 / 1M` output tokens (Google AI official pricing).

## Dataset Discrepancy Note (Intent #6)

Intent #6 requests `"Spice House 7"`, which does not exist in `restaurants.json` (`R007` is `"Dosa Junction 7"`). The harness preserves Intent #6 unmodified without fabricating a restaurant or hardcoding a remap, and tests `R007` and other adversarial restaurant descriptions separately in `eval/adversarial_cases.json`.
