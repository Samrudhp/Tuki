"""
agent_graph.py — LangGraph state machine for the Evening Concierge.

Graph topology
--------------

    fetch_context  →  decide_mode  →─(order_in)──────→  search_options  →  summarize
                                   │                                           ↑
                                   ├─(dine_out)───────→  search_options  ─────┘
                                   └─(stay_in / other)→  summarize  (skip search)

Nodes
-----
  fetch_context        — parallel calendar + weather lookup
  decide_mode          — Groq LLM chooses order_in / dine_out / stay_in_no_order
  search_options       — generic tool caller (routes based on decision)
  summarize_recommendation — Groq LLM produces the final friendly recommendation

The graph only knows about:
  * a RegistryState (passed via config at compile time)
  * prefixed tool names (server__tool)
It does NOT contain any server-specific if/elif chains.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
from typing import Annotated, Any, Literal

from langchain_core.messages import HumanMessage, SystemMessage
from langgraph.graph import END, StateGraph
from typing_extensions import TypedDict

from src.groq_llm import build_llm
from src.mcp_registry import RegistryState, call_tool, get_llm_tool_schema

logger = logging.getLogger(__name__)

# ── State schema ──────────────────────────────────────────────────────────────

Decision = Literal["order_in", "dine_out", "stay_in_no_order", "needs_more_info"]


class ConciergeState(TypedDict, total=False):
    user_query: str
    city: str
    calendar_context: str        # Stringified calendar/freebusy summary
    weather_context: str         # Stringified weather summary
    decision: Decision
    rationale: str               # 1-2 sentence explanation of the decision
    search_results: str          # Stringified tool results from search_options
    final_recommendation: str    # The output shown to the user


# ── Helpers ───────────────────────────────────────────────────────────────────

def _tool_names(registry: RegistryState) -> set[str]:
    """Return the full set of available prefixed tool names."""
    return {
        f"{e.name}__{t.name}"
        for e in registry.servers
        for t in e.tools
    }


def _first_matching_tool(registry: RegistryState, *substrings: str) -> str | None:
    """
    Return the first prefixed tool name whose name contains any of the
    given substrings (case-insensitive).  Returns None if nothing matches.
    """
    available = _tool_names(registry)
    for name in sorted(available):
        lower = name.lower()
        if any(s.lower() in lower for s in substrings):
            return name
    return None


async def _safe_call(
    registry: RegistryState,
    prefixed_name: str,
    arguments: dict,
    label: str = "",
) -> str:
    """Call a tool and return a string result, or an error string on failure."""
    try:
        result = await call_tool(registry, prefixed_name, arguments)
        # result is a list of ContentBlock objects; coerce to string
        if isinstance(result, list):
            parts = []
            for block in result:
                if hasattr(block, "text"):
                    parts.append(block.text)
                else:
                    parts.append(str(block))
            return "\n".join(parts)
        return str(result)
    except Exception as exc:
        logger.warning("Tool call '%s' failed: %s", prefixed_name, exc)
        return f"[{label or prefixed_name} unavailable: {exc}]"


# ── Node factories ─────────────────────────────────────────────────────────────
# Each node is a plain async function that takes + returns ConciergeState.
# They are closures over `registry` which is injected at graph-compile time.

def make_fetch_context_node(registry: RegistryState):
    async def fetch_context(state: ConciergeState) -> ConciergeState:
        """
        Fetch calendar free/busy context and current weather in parallel.
        Gracefully degrades if either server is unavailable.
        """
        city = state.get("city") or os.environ.get("DEFAULT_CITY", "your city")

        # ── Calendar ──────────────────────────────────────────────────────────
        async def get_calendar() -> str:
            tool = _first_matching_tool(registry, "freebusy", "list_events", "list-events")
            if not tool:
                return "[Calendar server not available]"
            # Try freebusy first, fall back to list-events
            if "freebusy" in tool.lower():
                return await _safe_call(registry, tool, {}, label="calendar")
            else:
                return await _safe_call(
                    registry, tool,
                    {"timeMin": "today", "maxResults": 10},
                    label="calendar",
                )

        # ── Weather ───────────────────────────────────────────────────────────
        async def get_weather() -> str:
            # Weather server tools vary; try common naming patterns
            tool = _first_matching_tool(
                registry,
                "current_weather", "get_weather", "weather_forecast",
                "forecast", "get_current",
            )
            if not tool:
                return "[Weather server not available]"
            return await _safe_call(
                registry, tool,
                {"city": city, "location": city},
                label="weather",
            )

        cal_result, wx_result = await asyncio.gather(
            get_calendar(),
            get_weather(),
            return_exceptions=False,
        )

        return {
            **state,
            "calendar_context": str(cal_result),
            "weather_context": str(wx_result),
        }

    return fetch_context


def make_decide_mode_node(registry: RegistryState):
    llm = build_llm(temperature=0.2)

    async def decide_mode(state: ConciergeState) -> ConciergeState:
        """
        Ask Groq to decide: order_in | dine_out | stay_in_no_order | needs_more_info.
        """
        system_prompt = """You are an evening planning assistant.
Based on the user's query, their calendar, and the weather, decide which ONE option fits best:

  order_in          — the user should order food for delivery
  dine_out          — the user should go out to a restaurant
  stay_in_no_order  — the user seems busy or the weather/context suggests staying in without food ordering
  needs_more_info   — you genuinely cannot decide without more information

Rules:
- Reply with ONLY a JSON object: {"decision": "<one of the four options>", "rationale": "<1-2 sentence explanation>"}
- Do NOT include any other text before or after the JSON.
- Consider weather (rain, heat, cold) and calendar (busy evening, free evening) carefully.
- If the user explicitly mentions a preference, honour it."""

        user_content = f"""User query: {state.get('user_query', 'What should I do tonight?')}

Calendar/schedule context:
{state.get('calendar_context', 'No calendar data available.')}

Weather context for {state.get('city', 'the city')}:
{state.get('weather_context', 'No weather data available.')}"""

        messages = [
            SystemMessage(content=system_prompt),
            HumanMessage(content=user_content),
        ]

        response = await llm.ainvoke(messages)
        raw = response.content.strip()

        try:
            # Strip markdown code fences if the LLM adds them
            if raw.startswith("```"):
                raw = raw.split("```")[1]
                if raw.startswith("json"):
                    raw = raw[4:]
            data = json.loads(raw)
            decision: Decision = data.get("decision", "needs_more_info")
            rationale: str = data.get("rationale", "")
        except (json.JSONDecodeError, KeyError) as exc:
            logger.warning("decide_mode LLM output parse error: %s — raw: %s", exc, raw)
            decision = "needs_more_info"
            rationale = raw[:300]  # keep partial response for debugging

        logger.info("Decision: %s | %s", decision, rationale)
        return {**state, "decision": decision, "rationale": rationale}

    return decide_mode


def make_search_options_node(registry: RegistryState):
    async def search_options(state: ConciergeState) -> ConciergeState:
        """
        Call the appropriate MCP tools based on the decision.
        Generic: finds tools by name pattern, not by hardcoded server name.
        """
        decision = state.get("decision")
        city = state.get("city") or os.environ.get("DEFAULT_CITY", "")
        query = state.get("user_query", "")
        results_parts: list[str] = []

        if decision == "order_in":
            # Search for food delivery options
            rest_tool = _first_matching_tool(
                registry, "search_restaurant", "restaurant_search",
                "food_search", "search_food",
            )
            addr_tool = _first_matching_tool(
                registry, "get_address", "list_address", "saved_address",
            )

            if rest_tool:
                res = await _safe_call(
                    registry, rest_tool,
                    {"query": query or "popular", "city": city, "location": city},
                    label="food_search",
                )
                results_parts.append(f"=== Food Delivery Options ===\n{res}")
            else:
                results_parts.append("[Food search tool not available]")

            if addr_tool:
                res = await _safe_call(registry, addr_tool, {}, label="addresses")
                results_parts.append(f"=== Saved Delivery Addresses ===\n{res}")

        elif decision == "dine_out":
            # Search for dine-out / table availability
            avail_tool = _first_matching_tool(
                registry,
                "availability", "search_restaurant", "dineout_search",
                "table_search", "get_restaurant",
            )
            if avail_tool:
                res = await _safe_call(
                    registry, avail_tool,
                    {"city": city, "query": query or "dinner", "location": city},
                    label="dineout_search",
                )
                results_parts.append(f"=== Dine-Out Options ===\n{res}")
            else:
                results_parts.append("[Dineout search tool not available]")

        else:
            # stay_in_no_order or needs_more_info — nothing to search
            results_parts.append("[No external search needed for this decision]")

        return {**state, "search_results": "\n\n".join(results_parts)}

    return search_options


def make_summarize_node(registry: RegistryState):
    llm = build_llm(temperature=0.5)

    async def summarize_recommendation(state: ConciergeState) -> ConciergeState:
        """
        Produce a friendly, concrete evening plan recommendation.
        """
        system_prompt = """You are the Evening Concierge — a warm, helpful evening planner.
Your job is to synthesise the context and search results into a clear, friendly recommendation.

Rules:
- Mention 2-3 specific options (restaurant names, dishes, or table availability) when data is available.
- Briefly explain WHY each option fits the weather and calendar context.
- End EVERY response with exactly this line (verbatim):
  "Say 'go ahead' if you'd like help acting on this — I won't place any order or make any booking automatically."
- Keep the total response under 300 words.
- Use plain prose, no markdown headers."""

        decision = state.get("decision", "needs_more_info")
        rationale = state.get("rationale", "")
        calendar_ctx = state.get("calendar_context", "N/A")
        weather_ctx = state.get("weather_context", "N/A")
        search_res = state.get("search_results", "N/A")
        city = state.get("city", "your city")
        query = state.get("user_query", "")

        user_content = f"""User asked: {query}

My decision: {decision}
My reasoning: {rationale}

Calendar context:
{calendar_ctx}

Weather in {city}:
{weather_ctx}

Search results:
{search_res}

Please write the final recommendation now."""

        messages = [
            SystemMessage(content=system_prompt),
            HumanMessage(content=user_content),
        ]

        response = await llm.ainvoke(messages)
        recommendation = response.content.strip()

        # Ensure the safety footer is always present
        safety_footer = "Say 'go ahead' if you'd like help acting on this — I won't place any order or make any booking automatically."
        if safety_footer not in recommendation:
            recommendation += f"\n\n{safety_footer}"

        return {**state, "final_recommendation": recommendation}

    return summarize_recommendation


# ── Graph wiring ──────────────────────────────────────────────────────────────

def _route_after_decide(state: ConciergeState) -> str:
    """
    Conditional edge: send order_in / dine_out to search_options,
    everything else straight to summarize.
    """
    decision = state.get("decision", "needs_more_info")
    if decision in ("order_in", "dine_out"):
        return "search_options"
    return "summarize_recommendation"


def build_graph(registry: RegistryState) -> Any:
    """
    Compile and return the LangGraph StateGraph.

    `registry` is injected here so no global state is needed; the graph
    is a pure function of its inputs.
    """
    graph = StateGraph(ConciergeState)

    # Register nodes
    graph.add_node("fetch_context", make_fetch_context_node(registry))
    graph.add_node("decide_mode", make_decide_mode_node(registry))
    graph.add_node("search_options", make_search_options_node(registry))
    graph.add_node("summarize_recommendation", make_summarize_node(registry))

    # Edges
    graph.set_entry_point("fetch_context")
    graph.add_edge("fetch_context", "decide_mode")
    graph.add_conditional_edges(
        "decide_mode",
        _route_after_decide,
        {
            "search_options": "search_options",
            "summarize_recommendation": "summarize_recommendation",
        },
    )
    graph.add_edge("search_options", "summarize_recommendation")
    graph.add_edge("summarize_recommendation", END)

    return graph.compile()
