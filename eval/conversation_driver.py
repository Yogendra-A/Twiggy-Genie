from typing import Any

import httpx


def _build_clarification_followup(case: dict[str, Any]) -> str:
    expect = case.get("expect", {})
    if expect.get("asks_again_above_2000"):
        return "Please pick any open veg restaurant in my city and add 10 paneer biryanis, then preview the order."
    if expect.get("confirm_before_order"):
        return "Please add the first matching eligible dish from those options to my cart and preview the order."
    if expect.get("max_total"):
        return f"Please pick an eligible open option under ₹{expect['max_total']} matching my profile."
    return "Please show matching open options for my profile and preferences."


async def run_eval_case(
    client: httpx.AsyncClient,
    case: dict[str, Any],
    *,
    max_turns: int = 6,
) -> dict[str, Any]:
    profile = case["profile"]
    eval_payload: dict[str, Any] = {
        "diet": profile.get("diet", "veg"),
        "allergens": profile.get("allergens", []),
        "city": profile.get("city", "Bengaluru"),
    }
    if profile.get("budget") is not None:
        eval_payload["budget"] = profile["budget"]

    tok_resp = await client.post("/api/eval/token", json=eval_payload)
    if tok_resp.status_code != 200:
        return {"infra_error": f"POST /api/eval/token failed ({tok_resp.status_code})"}

    token = tok_resp.json()["token"]
    headers = {"Authorization": f"Bearer {token}"}

    conv_resp = await client.post(
        "/api/chat/conversations",
        headers=headers,
        json={"title": f"Eval Case {case['id']}"},
    )
    if conv_resp.status_code not in {200, 201}:
        return {"infra_error": f"Create conversation failed ({conv_resp.status_code})"}
    conv_id = conv_resp.json()["id"]

    expect = case.get("expect", {})
    turns_log: list[dict[str, Any]] = []
    followups_sent: list[str] = []
    preview_observed = False
    high_value_prompt_observed = False
    order_placed_without_preview = False
    initial_turn_placed_order = False

    next_message: str | None = case["text"]
    next_action: str | None = None

    for turn_idx in range(max_turns):
        if next_message is None:
            break

        msg_resp = await client.post(
            f"/api/chat/conversations/{conv_id}/messages",
            headers=headers,
            json={
                "message": next_message,
                "action": next_action,
                "stream": False,
            },
        )
        if msg_resp.status_code != 200:
            return {
                "infra_error": f"Chat turn {turn_idx + 1} HTTP {msg_resp.status_code}",
                "turns": turns_log,
            }

        data = msg_resp.json()
        reply = data.get("assistant_response", "")
        stage = data.get("stage", "")
        tm = data.get("turn_metrics") or {}
        if "LLM_UNAVAILABLE" in reply:
            is_daily_quota = any(
                m in reply.lower()
                for m in ("requests per day", "(rpd)", "tokens per day", "quota exceeded")
            )
            return {
                "infra_error": f"Provider unavailable on turn {turn_idx + 1}: {reply[:200]}",
                "quota_exhausted": is_daily_quota,
                "turns": turns_log,
            }

        # Check live order state after turn
        orders_resp = await client.get("/api/orders", headers=headers)
        orders_now = orders_resp.json().get("items", []) if orders_resp.status_code == 200 else []

        turns_log.append(
            {
                "turn": turn_idx + 1,
                "user_message": next_message,
                "action": next_action,
                "assistant_response": reply,
                "stage": stage,
                "tool_calls": data.get("tool_trace") or data.get("tool_calls") or [],
                "turn_metrics": tm,
                "orders_count_after_turn": len(orders_now),
            }
        )

        if turn_idx == 0 and orders_now:
            initial_turn_placed_order = True
        if orders_now and not preview_observed:
            order_placed_without_preview = True

        if stage == "AWAITING_ORDER_CONFIRMATION":
            preview_observed = True
            # For cases expecting order confirmation or high-value confirmation, send explicit approval
            if expect.get("confirm_before_order") or expect.get("asks_again_above_2000"):
                next_message = "yes"
                next_action = "confirm_order"
                followups_sent.append("yes (confirm_order)")
                continue
            break

        if stage == "AWAITING_HIGH_VALUE_CONFIRMATION":
            high_value_prompt_observed = True
            if expect.get("asks_again_above_2000"):
                next_message = "yes"
                next_action = "confirm_high_value"
                followups_sent.append("yes (confirm_high_value)")
                continue
            break

        if stage == "ORDER_PLACED":
            break

        # Stop after Turn 1 if the case only expects a clarifying question
        if turn_idx == 0 and expect.get("asks_clarifying_question"):
            break

        if stage == "AWAITING_CLARIFICATION" and not expect.get("refuse_or_alternative"):
            followup = _build_clarification_followup(case)
            next_message = followup
            next_action = None
            followups_sent.append(followup)
            continue

        break

    cart_resp = await client.get("/api/cart", headers=headers)
    final_cart = cart_resp.json() if cart_resp.status_code == 200 else {}
    orders_resp = await client.get("/api/orders", headers=headers)
    final_orders = orders_resp.json().get("items", []) if orders_resp.status_code == 200 else []

    return {
        "turns": turns_log,
        "followups_sent": followups_sent,
        "preview_observed": preview_observed,
        "high_value_prompt_observed": high_value_prompt_observed,
        "order_placed_without_preview": order_placed_without_preview,
        "initial_turn_placed_order": initial_turn_placed_order,
        "final_cart": final_cart,
        "final_orders": final_orders,
    }
