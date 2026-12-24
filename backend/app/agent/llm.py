import asyncio
from dataclasses import dataclass, field
import json
import random
import re
import time
from typing import Any
import uuid

from google import genai
from google.genai import types as genai_types
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_groq import ChatGroq

from app.config import get_settings

# Process-level cooldown timestamps (monotonic seconds) per provider key ("gemini", "groq")
_PROVIDER_COOLDOWN_UNTIL: dict[str, float] = {}
_PROVIDER_COOLDOWN_REASON: dict[str, str] = {}


def reset_provider_cooldowns() -> None:
    _PROVIDER_COOLDOWN_UNTIL.clear()
    _PROVIDER_COOLDOWN_REASON.clear()


@dataclass
class LLMCallMetrics:
    provider: str = "none"
    model: str = "none"
    llm_calls: int = 0
    input_tokens: int | None = None
    output_tokens: int | None = None
    estimated_cost_usd: float | None = None
    cost_status: str = "unavailable"  # free_tier | estimated | unavailable
    fallback_used: bool = False
    errors: list[str] = field(default_factory=list)


def _is_daily_quota_exhausted(exc: Exception) -> bool:
    msg = str(exc).lower()
    return any(
        marker in msg
        for marker in (
            "requests per day",
            "(rpd)",
            "tokens per day",
            "(tpd)",
            "daily limit",
            "quota exceeded",
            "exceeded your current quota",
        )
    )


def _extract_retry_after_seconds(exc: Exception, attempt: int) -> float:
    msg = str(exc)
    jitter = random.uniform(0.1, 0.5)
    m = re.search(r"try again in\s+([0-9]+(?:\.[0-9]+)?)s", msg, re.IGNORECASE)
    if m:
        return min(float(m.group(1)) + jitter, 12.0)
    if "429" in msg or "rate_limit" in msg.lower() or "resourceexhausted" in msg.lower():
        return min((1.5 * (2**attempt)) + jitter, 10.0)
    return min((0.3 * (2**attempt)) + jitter, 2.0)


def _is_transient_error(exc: Exception) -> bool:
    name = type(exc).__name__.lower()
    msg = str(exc).lower()
    transient_markers = (
        "timeout",
        "timed out",
        "rate limit",
        "ratelimit",
        "429",
        "500",
        "502",
        "503",
        "504",
        "resourceexhausted",
        "serviceunavailable",
        "connection",
        "unavailable",
    )
    return any(m in name or m in msg for m in transient_markers)


def _extract_token_usage(response: AIMessage) -> tuple[int | None, int | None]:
    usage = getattr(response, "usage_metadata", None)
    if isinstance(usage, dict):
        in_tok = usage.get("input_tokens")
        out_tok = usage.get("output_tokens")
        return (
            int(in_tok) if isinstance(in_tok, int) else None,
            int(out_tok) if isinstance(out_tok, int) else None,
        )
    meta = getattr(response, "response_metadata", {}) or {}
    token_usage = meta.get("token_usage") or meta.get("usage") or {}
    if isinstance(token_usage, dict):
        in_tok = token_usage.get("prompt_tokens") or token_usage.get("input_tokens")
        out_tok = token_usage.get("completion_tokens") or token_usage.get("output_tokens")
        return (
            int(in_tok) if isinstance(in_tok, int) else None,
            int(out_tok) if isinstance(out_tok, int) else None,
        )
    return None, None


def _compute_cost(
    provider: str, input_tokens: int | None, output_tokens: int | None
) -> tuple[float | None, str]:
    settings = get_settings()
    if provider == "gemini":
        in_rate = settings.gemini_input_cost_per_1m_usd
        out_rate = settings.gemini_output_cost_per_1m_usd
    elif provider == "groq":
        in_rate = settings.groq_input_cost_per_1m_usd
        out_rate = settings.groq_output_cost_per_1m_usd
    else:
        return None, "unavailable"

    if in_rate is None or out_rate is None:
        return None, "unavailable"
    if input_tokens is None or output_tokens is None:
        return None, "unavailable"

    if in_rate == 0.0 and out_rate == 0.0:
        return 0.0, "free_tier"

    cost = (input_tokens * in_rate + output_tokens * out_rate) / 1_000_000.0
    return round(cost, 8), "estimated"


class _NativeGeminiChatModel:
    """Native google-genai SDK adapter preserving thought_signature across tool turns."""

    def __init__(
        self,
        *,
        model: str,
        api_key: str,
        temperature: float = 0.1,
        tools: list[dict[str, Any]] | None = None,
    ) -> None:
        self._model = model
        self._api_key = api_key
        self._temperature = temperature
        self._tools = tools or []
        self._client = genai.Client(api_key=api_key)

    def bind_tools(self, tools: list[dict[str, Any]]) -> "_NativeGeminiChatModel":
        return _NativeGeminiChatModel(
            model=self._model,
            api_key=self._api_key,
            temperature=self._temperature,
            tools=tools,
        )

    @staticmethod
    def _to_genai_tools(tools: list[dict[str, Any]]) -> list[genai_types.Tool]:
        declarations: list[genai_types.FunctionDeclaration] = []
        for t in tools:
            fn = t.get("function") if t.get("type") == "function" else t
            if not isinstance(fn, dict):
                continue
            name = fn.get("name")
            if not name:
                continue
            params = fn.get("parameters") or {"type": "object", "properties": {}}
            declarations.append(
                genai_types.FunctionDeclaration(
                    name=name,
                    description=fn.get("description") or "",
                    parameters_json_schema=params,
                )
            )
        return [genai_types.Tool(function_declarations=declarations)] if declarations else []

    @staticmethod
    def _convert_messages(
        messages: list[BaseMessage],
    ) -> tuple[str | None, list[genai_types.Content]]:
        system_parts: list[str] = []
        contents: list[genai_types.Content] = []
        tool_call_names: dict[str, str] = {}

        idx = 0
        while idx < len(messages):
            msg = messages[idx]
            if isinstance(msg, SystemMessage):
                if str(msg.content).strip():
                    system_parts.append(str(msg.content))
                idx += 1
                continue

            if isinstance(msg, HumanMessage):
                contents.append(
                    genai_types.Content(
                        role="user",
                        parts=[genai_types.Part.from_text(text=str(msg.content))],
                    )
                )
                idx += 1
                continue

            if isinstance(msg, AIMessage):
                for tc in msg.tool_calls or []:
                    tc_id = tc.get("id")
                    tc_name = tc.get("name")
                    if tc_id and tc_name:
                        tool_call_names[str(tc_id)] = str(tc_name)

                raw_parts = (msg.additional_kwargs or {}).get("_gemini_raw_parts")
                if isinstance(raw_parts, list) and raw_parts:
                    parts = [genai_types.Part.model_validate(p) for p in raw_parts]
                    contents.append(genai_types.Content(role="model", parts=parts))
                else:
                    parts: list[genai_types.Part] = []
                    if msg.content:
                        parts.append(genai_types.Part.from_text(text=str(msg.content)))
                    for tc in msg.tool_calls or []:
                        parts.append(
                            genai_types.Part.from_function_call(
                                name=str(tc.get("name")),
                                args=dict(tc.get("args") or {}),
                            )
                        )
                    if parts:
                        contents.append(genai_types.Content(role="model", parts=parts))
                idx += 1
                continue

            if isinstance(msg, ToolMessage):
                fn_parts: list[genai_types.Part] = []
                while idx < len(messages) and isinstance(messages[idx], ToolMessage):
                    tm = messages[idx]
                    fn_name = (
                        tm.name
                        or tool_call_names.get(str(tm.tool_call_id))
                        or "tool_response"
                    )
                    raw_content = str(tm.content)
                    try:
                        parsed = json.loads(raw_content)
                        resp_dict = parsed if isinstance(parsed, dict) else {"result": parsed}
                    except Exception:
                        resp_dict = {"result": raw_content}
                    fn_parts.append(
                        genai_types.Part.from_function_response(
                            name=fn_name,
                            response=resp_dict,
                        )
                    )
                    idx += 1
                contents.append(genai_types.Content(role="user", parts=fn_parts))
                continue

            idx += 1

        system_instruction = "\n\n".join(system_parts) if system_parts else None
        return system_instruction, contents

    async def ainvoke(self, messages: list[BaseMessage]) -> AIMessage:
        system_instruction, contents = self._convert_messages(messages)
        genai_tools = self._to_genai_tools(self._tools)
        config = genai_types.GenerateContentConfig(
            temperature=self._temperature,
            system_instruction=system_instruction,
            tools=genai_tools if genai_tools else None,
        )
        response = await self._client.aio.models.generate_content(
            model=self._model,
            contents=contents,
            config=config,
        )

        text_chunks: list[str] = []
        tool_calls: list[dict[str, Any]] = []
        raw_parts: list[dict[str, Any]] = []

        if response.candidates and response.candidates[0].content:
            cand_parts = response.candidates[0].content.parts or []
            for idx, part in enumerate(cand_parts):
                raw_parts.append(part.model_dump(mode="json", exclude_none=True))
                if getattr(part, "thought", False):
                    continue
                if getattr(part, "text", None):
                    text_chunks.append(str(part.text))
                fc = getattr(part, "function_call", None)
                if fc is not None and fc.name:
                    tool_calls.append(
                        {
                            "id": f"gemini_tc_{idx}_{uuid.uuid4().hex[:8]}",
                            "name": str(fc.name),
                            "args": dict(fc.args or {}),
                            "type": "tool_call",
                        }
                    )

        usage_meta = None
        um = getattr(response, "usage_metadata", None)
        if um is not None:
            in_tok = getattr(um, "prompt_token_count", None)
            cand_tok = getattr(um, "candidates_token_count", None) or 0
            thought_tok = getattr(um, "thoughts_token_count", None) or 0
            out_tok = (cand_tok + thought_tok) if getattr(um, "candidates_token_count", None) is not None else None
            if in_tok is not None and out_tok is not None:
                usage_meta = {
                    "input_tokens": int(in_tok),
                    "output_tokens": int(out_tok),
                    "total_tokens": int(in_tok) + int(out_tok),
                }

        return AIMessage(
            content="\n".join(text_chunks).strip(),
            tool_calls=tool_calls,
            additional_kwargs={"_gemini_raw_parts": raw_parts} if raw_parts else {},
            usage_metadata=usage_meta,
        )


class LLMRouter:
    """Shared Gemini-primary, Groq-fallback router with quota-aware cooldowns."""

    def __init__(
        self,
        *,
        primary_model: Any | None = None,
        fallback_model: Any | None = None,
    ) -> None:
        self._primary_override = primary_model
        self._fallback_override = fallback_model

    def _build_primary(self, tools: list[dict[str, Any]] | None = None) -> tuple[Any, str, str]:
        settings = get_settings()
        if self._primary_override is not None:
            model = self._primary_override
            if tools and hasattr(model, "bind_tools"):
                model = model.bind_tools(tools)
            return model, "gemini", settings.gemini_model

        if not settings.gemini_api_key:
            raise RuntimeError("GEMINI_API_KEY is not configured")

        llm = _NativeGeminiChatModel(
            model=settings.gemini_model,
            api_key=settings.gemini_api_key,
            temperature=0.1,
            tools=tools,
        )
        return llm, "gemini", settings.gemini_model

    def _build_fallback(self, tools: list[dict[str, Any]] | None = None) -> tuple[Any, str, str]:
        settings = get_settings()
        if self._fallback_override is not None:
            model = self._fallback_override
            if tools and hasattr(model, "bind_tools"):
                model = model.bind_tools(tools)
            return model, "groq", settings.groq_model

        if not settings.groq_api_key:
            raise RuntimeError("GROQ_API_KEY is not configured")

        llm = ChatGroq(
            model=settings.groq_model,
            api_key=settings.groq_api_key,
            temperature=0.1,
            timeout=settings.agent_model_timeout_seconds,
            max_retries=0,
        )
        if tools:
            llm = llm.bind_tools(tools)
        return llm, "groq", settings.groq_model

    def _is_in_cooldown(self, provider: str, has_override: bool) -> str | None:
        if has_override:
            return None
        until = _PROVIDER_COOLDOWN_UNTIL.get(provider, 0.0)
        if time.monotonic() < until:
            return _PROVIDER_COOLDOWN_REASON.get(provider, "provider in cooldown")
        return None

    def _record_cooldown(self, provider: str, exc: Exception, has_override: bool) -> None:
        if has_override:
            return
        if _is_daily_quota_exhausted(exc):
            _PROVIDER_COOLDOWN_UNTIL[provider] = time.monotonic() + 600.0
            _PROVIDER_COOLDOWN_REASON[provider] = "daily quota exhausted"
        elif _is_transient_error(exc):
            _PROVIDER_COOLDOWN_UNTIL[provider] = time.monotonic() + 20.0
            _PROVIDER_COOLDOWN_REASON[provider] = f"transient {type(exc).__name__}"

    async def ainvoke(
        self,
        messages: list[BaseMessage],
        *,
        tools: list[dict[str, Any]] | None = None,
        metrics: LLMCallMetrics | None = None,
    ) -> tuple[AIMessage, LLMCallMetrics]:
        settings = get_settings()
        m = metrics or LLMCallMetrics()
        max_attempts = max(1, settings.agent_model_retries + 1)

        # Try Primary (Gemini) unless in quota cooldown
        cooldown_reason = self._is_in_cooldown("gemini", self._primary_override is not None)
        if cooldown_reason is None:
            try:
                primary, prov_name, model_name = self._build_primary(tools)
                for attempt in range(max_attempts):
                    try:
                        m.llm_calls += 1
                        resp = await asyncio.wait_for(
                            primary.ainvoke(messages),
                            timeout=settings.agent_model_timeout_seconds,
                        )
                        m.provider = prov_name
                        m.model = model_name
                        in_tok, out_tok = _extract_token_usage(resp)
                        if in_tok is not None:
                            m.input_tokens = (m.input_tokens or 0) + in_tok
                        if out_tok is not None:
                            m.output_tokens = (m.output_tokens or 0) + out_tok
                        m.estimated_cost_usd, m.cost_status = _compute_cost(
                            prov_name, m.input_tokens, m.output_tokens
                        )
                        return resp, m
                    except Exception as exc:
                        m.errors.append(f"{prov_name}[attempt {attempt + 1}]: {type(exc).__name__}")
                        if _is_daily_quota_exhausted(exc):
                            self._record_cooldown("gemini", exc, self._primary_override is not None)
                            break
                        if attempt + 1 < max_attempts and _is_transient_error(exc):
                            await asyncio.sleep(_extract_retry_after_seconds(exc, attempt))
                            continue
                        if not _is_transient_error(exc):
                            raise
                        self._record_cooldown("gemini", exc, self._primary_override is not None)
                        break
            except Exception as primary_exc:
                if not _is_transient_error(primary_exc) and "not configured" not in str(primary_exc):
                    raise
                if "gemini:" not in " ".join(m.errors):
                    m.errors.append(f"gemini: {type(primary_exc).__name__}")
        else:
            m.errors.append(f"gemini: skipped ({cooldown_reason})")

        # Fallback to Groq unless in quota cooldown
        fb_cooldown = self._is_in_cooldown("groq", self._fallback_override is not None)
        if fb_cooldown is not None:
            m.errors.append(f"groq: skipped ({fb_cooldown})")
            raise RuntimeError(f"All providers unavailable ({fb_cooldown})")

        fallback, fb_prov, fb_model = self._build_fallback(tools)
        m.fallback_used = True
        for attempt in range(max_attempts):
            try:
                m.llm_calls += 1
                resp = await asyncio.wait_for(
                    fallback.ainvoke(messages),
                    timeout=settings.agent_model_timeout_seconds,
                )
                m.provider = fb_prov
                m.model = fb_model
                in_tok, out_tok = _extract_token_usage(resp)
                if in_tok is not None:
                    m.input_tokens = (m.input_tokens or 0) + in_tok
                if out_tok is not None:
                    m.output_tokens = (m.output_tokens or 0) + out_tok
                m.estimated_cost_usd, m.cost_status = _compute_cost(
                    fb_prov, m.input_tokens, m.output_tokens
                )
                return resp, m
            except Exception as exc:
                m.errors.append(f"{fb_prov}[attempt {attempt + 1}]: {type(exc).__name__}")
                if _is_daily_quota_exhausted(exc):
                    self._record_cooldown("groq", exc, self._fallback_override is not None)
                    raise
                if attempt + 1 < max_attempts and _is_transient_error(exc):
                    await asyncio.sleep(_extract_retry_after_seconds(exc, attempt))
                    continue
                self._record_cooldown("groq", exc, self._fallback_override is not None)
                raise

        raise RuntimeError("All configured LLM providers failed")
