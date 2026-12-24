import asyncio
from dataclasses import dataclass, field
import re
from typing import Any

from langchain_core.messages import AIMessage, BaseMessage
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_groq import ChatGroq

from app.config import get_settings

_INCOMPATIBLE_GEMINI_TOOL_MODELS: set[str] = set()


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


def _extract_retry_after_seconds(exc: Exception, attempt: int) -> float:
    msg = str(exc)
    m = re.search(r"try again in\s+([0-9]+(?:\.[0-9]+)?)s", msg, re.IGNORECASE)
    if m:
        return min(float(m.group(1)) + 0.5, 12.0)
    if "429" in msg or "rate_limit" in msg.lower():
        return min(3.0 * (attempt + 1), 10.0)
    return min(0.2 * (attempt + 1), 1.0)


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
        "thought_signature",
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
    if in_rate == 0.0 and out_rate == 0.0:
        return 0.0, "free_tier"
    if input_tokens is None or output_tokens is None:
        return None, "unavailable"

    cost = ((input_tokens / 1_000_000) * in_rate) + (
        (output_tokens / 1_000_000) * out_rate
    )
    return round(cost, 8), "estimated"


class LLMRouter:
    """Shared LLM provider interface: Gemini primary, Groq fallback."""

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

        llm = ChatGoogleGenerativeAI(
            model=settings.gemini_model,
            google_api_key=settings.gemini_api_key,
            temperature=0.1,
            timeout=settings.agent_model_timeout_seconds,
            max_retries=0,
        )
        if tools:
            llm = llm.bind_tools(tools)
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

        skip_gemini = (
            self._primary_override is None
            and bool(tools)
            and settings.gemini_model in _INCOMPATIBLE_GEMINI_TOOL_MODELS
        )

        # Try Primary (Gemini) with bounded retries on transient errors
        if not skip_gemini:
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
                        if "thought_signature" in str(exc).lower():
                            if self._primary_override is None:
                                _INCOMPATIBLE_GEMINI_TOOL_MODELS.add(model_name)
                            break
                        if attempt + 1 < max_attempts and _is_transient_error(exc):
                            await asyncio.sleep(_extract_retry_after_seconds(exc, attempt))
                            continue
                        if not _is_transient_error(exc):
                            raise
                        break
            except Exception as primary_exc:
                if not _is_transient_error(primary_exc) and "not configured" not in str(primary_exc):
                    raise
                if "gemini:" not in " ".join(m.errors):
                    m.errors.append(f"gemini: {type(primary_exc).__name__}")
        else:
            m.errors.append(
                f"gemini: skipped ({settings.gemini_model} thought_signature incompatibility)"
            )

        # Fallback to Groq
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
                if attempt + 1 < max_attempts and _is_transient_error(exc):
                    await asyncio.sleep(_extract_retry_after_seconds(exc, attempt))
                    continue
                raise

        raise RuntimeError("All configured LLM providers failed")
