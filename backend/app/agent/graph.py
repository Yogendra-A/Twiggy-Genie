from collections.abc import Awaitable, Callable
import json
import re
import time
from typing import Any

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langgraph.graph import END, START, StateGraph

from app.agent.llm import LLMCallMetrics, LLMRouter
from app.agent.mcp_client import InternalMCPClient, MCPToolError
from app.agent.prompts import SYSTEM_PROMPT, build_context_summary
from app.agent.state import AgentState
from app.config import get_settings

EventSink = Callable[[str, dict[str, Any]], Awaitable[None]]

_APPROVAL_EXACT = frozenset(
    {
        "yes",
        "y",
        "ok",
        "okay",
        "sure",
        "confirm",
        "confirmed",
        "proceed",
        "go ahead",
        "place order",
        "place the order",
        "yes confirm",
        "yes please",
        "yes place order",
        "yes place the order",
        "yes go ahead",
        "confirm order",
        "confirm high value",
        "yes confirm high value",
        "approve",
        "approved",
        "haan",
        "ha",
        "haan karo",
        "haan order karo",
        "haan confirm karo",
        "haan order confirm karo",
        "order confirm karo",
        "theek hai confirm karo",
        "kar do",
        "order kar do",
        "bhej do",
        "pakka",
    }
)
_REJECTION_EXACT = frozenset(
    {
        "no",
        "n",
        "nope",
        "cancel",
        "stop",
        "wait",
        "dont",
        "don't",
        "do not",
        "no thanks",
        "nahi",
        "na",
        "mat karo",
        "rehne do",
        "cancel karo",
        "abhi nahi",
        "ruko",
    }
)
_MODIFICATION_OR_CAVEAT_MARKERS = frozenset(
    {
        "lekin",
        "par",
        "magar",
        "but",
        "however",
        "pehle",
        "before",
        "change",
        "badlo",
        "hata",
        "hatao",
        "remove",
        "swap",
        "instead",
        "kam",
        "zyada",
        "add",
        "update",
        "edit",
    }
)

# Tool calls allowed from LLM selection; place_order & confirm_high_value_order
# are strictly gated by deterministic confirmation state machine nodes.
LLM_ALLOWED_TOOLS = frozenset(
    {
        "search_restaurants",
        "get_menu",
        "add_to_cart",
        "view_cart",
        "preview_order",
        "track_order",
        "cancel_order",
        "update_cart_item",
        "remove_cart_item",
        "clear_cart",
    }
)


def _normalize_phrase(text: str) -> str:
    cleaned = re.sub(r"[^\w\s]", " ", text.lower())
    return " ".join(cleaned.split())


def _is_explicit_approval(text: str) -> bool:
    norm = _normalize_phrase(text)
    tokens = set(norm.split())
    if tokens & _MODIFICATION_OR_CAVEAT_MARKERS:
        return False
    return norm in _APPROVAL_EXACT


def _is_explicit_rejection(text: str) -> bool:
    norm = _normalize_phrase(text)
    return norm in _REJECTION_EXACT


def _extract_constraints(text: str, existing: dict[str, Any]) -> dict[str, Any]:
    updated = dict(existing)
    lower = text.lower()

    budget_match = (
        re.search(
            r"(?:under|below|within|max(?:imum)?\s*budget(?:\s*of)?|budget(?:\s*is)?)\s*₹?\s*(\d+)",
            lower,
        )
        or re.search(
            r"₹?\s*(\d+)\s*(?:ke\s*andar|tak|se\s*kam|under|or\s*less)", lower
        )
    )
    if budget_match:
        val = int(budget_match.group(1))
        if val > 0:
            updated["explicit_max_budget"] = val

    eta_match = re.search(
        r"(?:within|under|in)\s*(\d+)\s*(?:min|mins|minutes)", lower
    ) or re.search(r"(\d+)\s*(?:min|mins|minute|minutes)\s*(?:mein|ke\s*andar)", lower)
    if eta_match:
        val = int(eta_match.group(1))
        if val > 0:
            updated["max_eta"] = val

    if (
        "less spicy" in lower
        or "mild" in lower
        or "not spicy" in lower
        or "kam spicy" in lower
        or "kam teekha" in lower
        or "zyada spicy nahi" in lower
    ):
        updated["max_spice"] = 2

    return updated


def _validate_tool_args(tool_name: str, args: Any) -> dict[str, Any]:
    if not isinstance(args, dict):
        raise ValueError(f"Tool '{tool_name}' arguments must be a JSON object")
    if tool_name in ("add_to_cart", "update_cart_item"):
        qty = args.get("quantity", 1)
        if not isinstance(qty, int) or qty < 1 or qty > 20:
            raise ValueError("quantity must be an integer between 1 and 20")
        if not isinstance(args.get("dish_id"), str) or not args["dish_id"].strip():
            raise ValueError("dish_id must be a non-empty string")
    if tool_name == "remove_cart_item":
        if not isinstance(args.get("dish_id"), str) or not args["dish_id"].strip():
            raise ValueError("dish_id must be a non-empty string")
    if tool_name == "get_menu":
        if (
            not isinstance(args.get("restaurant_id"), str)
            or not args["restaurant_id"].strip()
        ):
            raise ValueError("restaurant_id must be a non-empty string")
    if tool_name in ("track_order", "cancel_order"):
        if not isinstance(args.get("order_id"), str) or not args["order_id"].strip():
            raise ValueError("order_id must be a non-empty string")
    return args


def _mcp_tools_to_llm_schemas(mcp_tools: list[dict[str, Any]]) -> list[dict[str, Any]]:
    schemas: list[dict[str, Any]] = []
    for tool in mcp_tools:
        name = tool.get("name", "")
        if name not in LLM_ALLOWED_TOOLS:
            continue
        schemas.append(
            {
                "type": "function",
                "function": {
                    "name": name,
                    "description": tool.get("description", ""),
                    "parameters": tool.get("inputSchema", {"type": "object", "properties": {}}),
                },
            }
        )
    return schemas


def build_agent_graph(
    *,
    llm_router: LLMRouter,
    mcp_client: InternalMCPClient,
    mcp_tools_cache: list[dict[str, Any]],
    emit_event: EventSink | None = None,
):
    settings = get_settings()
    llm_metrics = LLMCallMetrics()
    llm_tool_schemas = _mcp_tools_to_llm_schemas(mcp_tools_cache)

    async def _emit(event_type: str, data: dict[str, Any]) -> None:
        if emit_event is not None:
            await emit_event(event_type, data)

    async def resolve_context(state: AgentState) -> dict[str, Any]:
        user_text = state.get("user_input", "")
        constraints = _extract_constraints(
            user_text, state.get("explicit_constraints", {})
        )
        return {
            "explicit_constraints": constraints,
            "iteration_count": 0,
            "tool_call_count": 0,
            "tool_trace": [],
            "tool_results": [],
            "error": None,
            "started_at": state.get("started_at") or time.monotonic(),
            "routing_reason": "Context and constraints resolved",
        }

    async def interpret_intent(state: AgentState) -> dict[str, Any]:
        stage = state.get("stage", "BROWSING")
        user_text = state.get("user_input", "")
        action = state.get("action")
        pending_conf = state.get("pending_confirmation")
        pending_replace = state.get("pending_cart_replacement")
        iterations = state.get("iteration_count", 0)

        if iterations >= settings.agent_max_iterations:
            return {
                "current_intent": "limit_reached",
                "routing_reason": "Maximum graph iterations reached",
                "assistant_response": (
                    "I reached the maximum number of steps for this turn. "
                    "Please let me know what you would like to do next."
                ),
            }

        if (time.monotonic() - state.get("started_at", time.monotonic())) > settings.agent_timeout_seconds:
            return {
                "current_intent": "timeout",
                "routing_reason": "Execution time limit exceeded",
                "error": {"code": "AGENT_TIMEOUT", "message": "Turn timed out"},
            }

        # Handle explicit cart replacement approval first (only on first iteration)
        if iterations == 0 and pending_replace is not None:
            if action == "approve_replace_cart" or _is_explicit_approval(user_text):
                return {
                    "current_intent": "execute_tools",
                    "routing_reason": "User explicitly approved cart replacement",
                    "pending_cart_replacement": None,
                    "planned_tool_calls": [
                        {
                            "id": "approved_replace_cart",
                            "name": "add_to_cart",
                            "args": {
                                "dish_id": pending_replace["dish_id"],
                                "quantity": pending_replace.get("quantity", 1),
                                "replace_cart": True,
                            },
                        }
                    ],
                }
            if action == "cancel_confirmation" or _is_explicit_rejection(user_text):
                return {
                    "current_intent": "respond",
                    "stage": "CART_EDITING",
                    "pending_cart_replacement": None,
                    "routing_reason": "User declined cart replacement",
                    "assistant_response": "Okay, I kept your existing cart unchanged.",
                }

        # Deterministic confirmation state machine checks (only on first iteration)
        if iterations == 0 and stage == "AWAITING_ORDER_CONFIRMATION" and pending_conf:
            if action == "confirm_order" or _is_explicit_approval(user_text):
                if pending_conf.get("requires_high_value_confirm"):
                    total = pending_conf.get("total_amount", 0)
                    return {
                        "current_intent": "await_high_value",
                        "stage": "AWAITING_HIGH_VALUE_CONFIRMATION",
                        "routing_reason": "High-value order (> ₹2,000) requires separate explicit confirmation",
                        "assistant_response": (
                            f"Your order total is ₹{total}, which exceeds ₹2,000. "
                            "Please explicitly confirm this high-value purchase to place the order."
                        ),
                    }
                return {
                    "current_intent": "place_confirmed_order",
                    "routing_reason": "Explicit user order confirmation received",
                }
            if action == "cancel_confirmation" or _is_explicit_rejection(user_text):
                return {
                    "current_intent": "respond",
                    "stage": "CART_EDITING",
                    "pending_confirmation": None,
                    "high_value_state": None,
                    "routing_reason": "User cancelled pending order confirmation",
                    "assistant_response": "Order confirmation cancelled. Your cart is still saved if you'd like to make changes.",
                }

        if iterations == 0 and stage == "AWAITING_HIGH_VALUE_CONFIRMATION" and pending_conf:
            if action == "confirm_high_value" or _is_explicit_approval(user_text):
                return {
                    "current_intent": "place_confirmed_order",
                    "routing_reason": "Explicit high-value confirmation received",
                }
            if action == "cancel_confirmation" or _is_explicit_rejection(user_text):
                return {
                    "current_intent": "respond",
                    "stage": "CART_EDITING",
                    "pending_confirmation": None,
                    "high_value_state": None,
                    "routing_reason": "User cancelled high-value confirmation",
                    "assistant_response": "High-value order cancelled. No order was placed.",
                }

        # Invoke LLM router with bounded context and allowed MCP tools
        prompt_messages = [
            SystemMessage(content=SYSTEM_PROMPT),
            SystemMessage(content=build_context_summary(state)),
            *list(state.get("messages", []))[-12:],
        ]
        try:
            ai_msg, _ = await llm_router.ainvoke(
                prompt_messages, tools=llm_tool_schemas, metrics=llm_metrics
            )
        except Exception as exc:
            return {
                "current_intent": "error",
                "routing_reason": "LLM provider error",
                "error": {"code": "LLM_UNAVAILABLE", "message": str(exc)},
            }

        tool_calls = getattr(ai_msg, "tool_calls", None) or []
        if tool_calls:
            planned = [
                {
                    "id": tc.get("id") or f"call_{iterations}_{idx}",
                    "name": tc.get("name", ""),
                    "args": tc.get("args", {}),
                }
                for idx, tc in enumerate(tool_calls)
            ]
            return {
                "messages": [ai_msg],
                "current_intent": "execute_tools",
                "planned_tool_calls": planned,
                "iteration_count": iterations + 1,
                "routing_reason": f"LLM requested tool(s): {[p['name'] for p in planned]}",
            }

        content_text = (
            ai_msg.content
            if isinstance(ai_msg.content, str)
            else json.dumps(ai_msg.content)
        )
        new_stage = stage
        if "?" in content_text and stage in ("BROWSING", "CART_EDITING"):
            new_stage = "AWAITING_CLARIFICATION"

        return {
            "messages": [ai_msg],
            "current_intent": "respond",
            "stage": new_stage,
            "assistant_response": content_text,
            "iteration_count": iterations + 1,
            "routing_reason": "LLM produced direct response or clarification",
        }

    async def execute_mcp_tool(state: AgentState) -> dict[str, Any]:
        planned = state.get("planned_tool_calls", [])
        tool_count = state.get("tool_call_count", 0)
        trace = list(state.get("tool_trace", []))
        results = list(state.get("tool_results", []))
        new_messages: list[ToolMessage] = []

        rest_refs = list(state.get("restaurant_refs", []))
        dish_refs = list(state.get("dish_refs", []))
        cart_context = state.get("cart_context")
        stage = state.get("stage", "BROWSING")
        pending_conf = state.get("pending_confirmation")
        pending_replace = state.get("pending_cart_replacement")
        clarification_prompt: str | None = None
        constraints = state.get("explicit_constraints", {})

        for call in planned:
            if tool_count >= settings.agent_max_tool_calls:
                return {
                    "tool_call_count": tool_count,
                    "tool_trace": trace,
                    "tool_results": results,
                    "messages": new_messages,
                    "current_intent": "error",
                    "error": {
                        "code": "TOOL_CALL_LIMIT_EXCEEDED",
                        "message": "Maximum MCP tool calls per turn exceeded",
                    },
                }

            name = call["name"]
            call_id = call["id"]

            # Enforce deterministic boundary: LLM cannot invoke place_order or confirm_high_value_order directly
            if name not in LLM_ALLOWED_TOOLS:
                err = {
                    "code": "TOOL_NOT_PERMITTED",
                    "message": f"Tool '{name}' requires explicit user confirmation before execution",
                }
                new_messages.append(
                    ToolMessage(content=json.dumps({"error": err}), tool_call_id=call_id)
                )
                results.append({"tool": name, "ok": False, "error": err})
                continue

            try:
                args = _validate_tool_args(name, call.get("args", {}))
            except ValueError as exc:
                err = {"code": "INVALID_TOOL_ARGUMENTS", "message": str(exc)}
                new_messages.append(
                    ToolMessage(content=json.dumps({"error": err}), tool_call_id=call_id)
                )
                results.append({"tool": name, "ok": False, "error": err})
                continue

            # Inject persisted explicit constraints into search/preview if omitted
            if name == "search_restaurants":
                if "max_price" not in args and constraints.get("explicit_max_budget"):
                    args["max_price"] = constraints["explicit_max_budget"]
                if "max_eta" not in args and constraints.get("max_eta"):
                    args["max_eta"] = constraints["max_eta"]
                if "max_spice" not in args and constraints.get("max_spice") is not None:
                    args["max_spice"] = constraints["max_spice"]
            elif name == "preview_order":
                if "max_budget" not in args and constraints.get("explicit_max_budget"):
                    args["max_budget"] = constraints["explicit_max_budget"]

            # Prevent silent cart replacement without explicit user approval
            if (
                name == "add_to_cart"
                and args.get("replace_cart") is True
                and call_id != "approved_replace_cart"
            ):
                clarification_prompt = (
                    "Your cart already has items from another restaurant. "
                    "Would you like me to replace your existing cart with this dish?"
                )
                pending_replace = {
                    "dish_id": args["dish_id"],
                    "quantity": args.get("quantity", 1),
                }
                stage = "AWAITING_CLARIFICATION"
                err = {
                    "code": "REPLACEMENT_APPROVAL_REQUIRED",
                    "message": clarification_prompt,
                }
                new_messages.append(
                    ToolMessage(content=json.dumps({"error": err}), tool_call_id=call_id)
                )
                results.append({"tool": name, "ok": False, "error": err})
                continue

            await _emit("tool_call", {"tool": name, "arguments": args})
            tool_count += 1
            try:
                output = await mcp_client.call_tool(name, args)
            except MCPToolError as exc:
                if exc.code == "MIXED_RESTAURANT_CART":
                    pending_replace = {
                        "dish_id": args["dish_id"],
                        "quantity": args.get("quantity", 1),
                    }
                    stage = "AWAITING_CLARIFICATION"
                    clarification_prompt = (
                        "Your cart currently contains items from another restaurant. "
                        "Would you like me to replace your current cart with this item?"
                    )
                err = {"code": exc.code, "message": exc.message, "details": exc.details}
                trace.append({"tool": name, "ok": False, "error_code": exc.code})
                results.append({"tool": name, "ok": False, "error": err})
                new_messages.append(
                    ToolMessage(content=json.dumps({"error": err}), tool_call_id=call_id)
                )
                await _emit("tool_result", {"tool": name, "ok": False, "error": err})
                continue

            trace.append({"tool": name, "ok": True})
            results.append({"tool": name, "ok": True, "output": output})
            new_messages.append(
                ToolMessage(content=json.dumps(output, default=str), tool_call_id=call_id)
            )
            await _emit("tool_result", {"tool": name, "ok": True, "output": output})

            # Update structured state references from validated MCP outputs
            if name == "search_restaurants":
                rest_refs = [
                    {
                        "id": r["id"],
                        "name": r["name"],
                        "city": r["city"],
                        "cuisine": r["cuisine"],
                        "eta_minutes": r["estimated_eta"]["eta_minutes"],
                    }
                    for r in output.get("items", [])[:10]
                ]
            elif name == "get_menu":
                dish_refs = [
                    {
                        "id": d["id"],
                        "restaurant_id": d["restaurant_id"],
                        "name": d["name"],
                        "price": d["price"],
                        "spice_level": d["spice_level"],
                        "eligible": d["eligible"],
                    }
                    for d in output.get("dishes", [])[:25]
                ]
            elif name in (
                "add_to_cart",
                "view_cart",
                "update_cart_item",
                "remove_cart_item",
                "clear_cart",
            ):
                cart_context = output
                if name != "view_cart":
                    pending_conf = None
                    stage = "CART_EDITING" if output.get("items") else "BROWSING"
                    await _emit("cart_updated", {"cart": output})
            elif name == "preview_order":
                pending_conf = {
                    "confirmation_id": output["confirmation_id"],
                    "total_amount": output["total_amount"],
                    "requires_high_value_confirm": output["requires_high_value_confirm"],
                    "high_value_challenge_token": output.get("high_value_challenge_token"),
                    "delivery_address": output["delivery_address"],
                    "eta_minutes": output["estimated_eta"]["eta_minutes"],
                    "expires_at": output["expires_at"],
                }
                stage = "AWAITING_ORDER_CONFIRMATION"
                await _emit("confirmation_required", {"preview": output})

        return {
            "messages": new_messages,
            "tool_call_count": tool_count,
            "tool_trace": trace,
            "tool_results": results,
            "restaurant_refs": rest_refs,
            "dish_refs": dish_refs,
            "cart_context": cart_context,
            "stage": stage,
            "pending_confirmation": pending_conf,
            "pending_cart_replacement": pending_replace,
            "pending_clarification": (
                {"question": clarification_prompt} if clarification_prompt else None
            ),
        }

    async def interpret_results(state: AgentState) -> dict[str, Any]:
        if state.get("error"):
            return {"routing_reason": "Routing to error recovery"}
        if state.get("pending_clarification"):
            return {"routing_reason": "Routing to clarification"}
        if state.get("stage") == "AWAITING_ORDER_CONFIRMATION" and state.get("pending_confirmation"):
            conf = state["pending_confirmation"]
            cart_items = (state.get("cart_context") or {}).get("items", [])
            items_text = ", ".join(
                f"{i['quantity']}x {i['dish_name']} (₹{i['line_total']})"
                for i in cart_items
            )
            msg = (
                f"Here is your order preview ({items_text}) for ₹{conf['total_amount']}, "
                f"delivering to {conf['delivery_address']} (ETA ~{conf['eta_minutes']} mins). "
                "Please reply 'yes' or 'confirm' to place the order."
            )
            return {
                "assistant_response": msg,
                "routing_reason": "Order previewed; waiting for explicit user confirmation",
            }
        if state.get("iteration_count", 0) >= settings.agent_max_iterations:
            return {
                "assistant_response": (
                    "I reached the maximum number of steps for this turn. "
                    "Please let me know what you would like to do next."
                ),
                "routing_reason": "Maximum graph iterations reached",
            }
        return {"routing_reason": "Returning to model to summarize tool results"}

    async def clarify(state: AgentState) -> dict[str, Any]:
        pending = state.get("pending_clarification") or {}
        question = pending.get("question") or state.get("assistant_response") or (
            "Could you clarify which dish or restaurant you would like?"
        )
        await _emit("clarification_required", {"question": question})
        return {
            "stage": "AWAITING_CLARIFICATION",
            "assistant_response": question,
        }

    async def preview_cart(state: AgentState) -> dict[str, Any]:
        # Dedicated node if graph routes directly to preview
        return await execute_mcp_tool(
            {**state, "planned_tool_calls": [{"id": "preview_1", "name": "preview_order", "args": {}}]}
        )

    async def execute_order_placement(state: AgentState) -> dict[str, Any]:
        pending_conf = state.get("pending_confirmation")
        if not pending_conf:
            return {
                "stage": "BROWSING",
                "assistant_response": "There is no pending order preview to confirm.",
            }

        conf_id = pending_conf["confirmation_id"]
        trace = list(state.get("tool_trace", []))
        tool_count = state.get("tool_call_count", 0)

        try:
            if pending_conf.get("requires_high_value_confirm"):
                challenge = pending_conf.get("high_value_challenge_token")
                await _emit(
                    "tool_call",
                    {"tool": "confirm_high_value_order", "arguments": {"confirmation_id": conf_id}},
                )
                tool_count += 1
                ch_out = await mcp_client.call_tool(
                    "confirm_high_value_order",
                    {"confirmation_id": conf_id, "challenge_token": challenge},
                )
                trace.append({"tool": "confirm_high_value_order", "ok": True})
                await _emit(
                    "tool_result",
                    {"tool": "confirm_high_value_order", "ok": True, "output": ch_out},
                )

            await _emit(
                "tool_call",
                {"tool": "place_order", "arguments": {"confirmation_id": conf_id}},
            )
            tool_count += 1
            order_out = await mcp_client.call_tool(
                "place_order", {"confirmation_id": conf_id}
            )
            trace.append({"tool": "place_order", "ok": True})
            await _emit(
                "tool_result", {"tool": "place_order", "ok": True, "output": order_out}
            )
            await _emit("order_placed", {"order": order_out})

            return {
                "stage": "ORDER_PLACED",
                "pending_confirmation": None,
                "high_value_state": None,
                "cart_context": None,
                "tool_count": tool_count,
                "tool_call_count": tool_count,
                "tool_trace": trace,
                "assistant_response": (
                    f"Order {order_out['order_code']} placed! Total: ₹{order_out['total_amount']}. "
                    f"Status: {order_out['status']}, ETA: ~{order_out['eta_minutes']} mins."
                ),
            }
        except MCPToolError as exc:
            trace.append({"tool": "place_order", "ok": False, "error_code": exc.code})
            return {
                "stage": "CART_EDITING",
                "pending_confirmation": None,
                "tool_call_count": tool_count,
                "tool_trace": trace,
                "error": {"code": exc.code, "message": exc.message},
            }

    async def error_recovery(state: AgentState) -> dict[str, Any]:
        err = state.get("error") or {}
        code = err.get("code", "UNKNOWN_ERROR")
        msg = err.get("message", "Something went wrong while processing your request.")
        return {
            "assistant_response": f"I couldn't complete that action ({code}): {msg}",
        }

    async def generate_response(state: AgentState) -> dict[str, Any]:
        elapsed_ms = round((time.monotonic() - state.get("started_at", time.monotonic())) * 1000, 2)
        metrics_dict = {
            "provider": llm_metrics.provider,
            "model": llm_metrics.model,
            "wall_clock_latency_ms": elapsed_ms,
            "llm_calls": llm_metrics.llm_calls,
            "mcp_tool_calls": state.get("tool_call_count", 0),
            "input_tokens": llm_metrics.input_tokens,
            "output_tokens": llm_metrics.output_tokens,
            "estimated_cost_usd": llm_metrics.estimated_cost_usd,
            "cost_status": llm_metrics.cost_status,
            "fallback_used": llm_metrics.fallback_used,
            "errors": llm_metrics.errors,
        }
        return {"turn_metrics": metrics_dict}

    def _route_after_intent(state: AgentState) -> str:
        intent = state.get("current_intent")
        if intent == "execute_tools":
            return "execute_mcp_tool"
        if intent == "place_confirmed_order":
            return "execute_order_placement"
        if intent == "error":
            return "error_recovery"
        if intent in ("await_high_value", "respond", "limit_reached"):
            return "generate_response"
        return "generate_response"

    def _route_after_results(state: AgentState) -> str:
        if state.get("error"):
            return "error_recovery"
        if state.get("pending_clarification"):
            return "clarify"
        if state.get("assistant_response"):
            return "generate_response"
        if state.get("iteration_count", 0) >= settings.agent_max_iterations:
            return "generate_response"
        return "interpret_intent"

    graph = StateGraph(AgentState)
    graph.add_node("resolve_context", resolve_context)
    graph.add_node("interpret_intent", interpret_intent)
    graph.add_node("clarify", clarify)
    graph.add_node("execute_mcp_tool", execute_mcp_tool)
    graph.add_node("interpret_results", interpret_results)
    graph.add_node("preview_cart", preview_cart)
    graph.add_node("execute_order_placement", execute_order_placement)
    graph.add_node("error_recovery", error_recovery)
    graph.add_node("generate_response", generate_response)

    graph.add_edge(START, "resolve_context")
    graph.add_edge("resolve_context", "interpret_intent")
    graph.add_conditional_edges(
        "interpret_intent",
        _route_after_intent,
        {
            "execute_mcp_tool": "execute_mcp_tool",
            "execute_order_placement": "execute_order_placement",
            "error_recovery": "error_recovery",
            "generate_response": "generate_response",
        },
    )
    graph.add_edge("execute_mcp_tool", "interpret_results")
    graph.add_conditional_edges(
        "interpret_results",
        _route_after_results,
        {
            "error_recovery": "error_recovery",
            "clarify": "clarify",
            "generate_response": "generate_response",
            "interpret_intent": "interpret_intent",
        },
    )
    graph.add_edge("clarify", "generate_response")
    graph.add_edge("preview_cart", "interpret_results")
    graph.add_edge("execute_order_placement", "generate_response")
    graph.add_edge("error_recovery", "generate_response")
    graph.add_edge("generate_response", END)

    return graph.compile()
