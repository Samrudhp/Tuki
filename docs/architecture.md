# Architecture

## Overview

Evening Concierge is a CLI agent that recommends an evening plan by combining three real-time data sources (calendar, weather, food/dineout search) with an LLM for reasoning. It is built around a single core design principle:

> **The agent graph never knows which server it is talking to.**

All server-specific details (transport type, URL, credentials, tool names) live in `config/mcp_servers.json`. The graph works on a flat list of prefixed tool names and finds what it needs by pattern matching.

---

## Component map

```
┌─────────────────────────────────────────────────────────────────┐
│                         cli.py (REPL)                           │
│  - reads .env                                                   │
│  - loads config, calls connect_all()                            │
│  - compiles graph, enters input loop                            │
└────────────────────────┬────────────────────────────────────────┘
                         │ user query + city
                         ▼
┌─────────────────────────────────────────────────────────────────┐
│                    agent_graph.py (LangGraph)                   │
│                                                                 │
│   fetch_context ──► decide_mode ──►─(order_in)──► search ──►   │
│                                  │                         │    │
│                                  └─(dine_out)──► search ──►│    │
│                                  └─(stay_in)──────────────►│    │
│                                                             ▼   │
│                                              summarize_recommendation│
└──────────┬──────────────────────────────────────────────────────┘
           │ call_tool(prefixed_name, args)
           ▼
┌─────────────────────────────────────────────────────────────────┐
│                      mcp_registry.py                            │
│  - RegistryState: list of ServerEntry objects                   │
│  - ServerEntry: {name, config, session, tools}                  │
│  - call_tool(): parses prefix → finds session → checks denylist │
│                 → invokes                                       │
└──────────┬──────────────────────────────────────────────────────┘
           │ per-transport session management
           ▼
┌──────────────────────────────────────────────────────────────┐
│  stdio transport         │  streamable-http transport        │
│  (calendar, weather)     │  (swiggy_food, swiggy_dineout)    │
│  mcp.client.stdio        │  mcp.client.streamable_http       │
└──────────────────────────┴────────────────────────────────────┘
```

---

## LangGraph workflow

The graph is a `StateGraph` compiled from four nodes. State flows as a `TypedDict` called `ConciergeState`.

```
ConciergeState fields:
  user_query        str    — what the user typed
  city              str    — for weather lookup
  calendar_context  str    — stringified freebusy/events result
  weather_context   str    — stringified weather result
  decision          str    — order_in | dine_out | stay_in_no_order | needs_more_info
  rationale         str    — 1-2 sentence LLM explanation
  search_results    str    — stringified tool results from search node
  final_recommendation str — the text shown to the user
```

### Node: `fetch_context`

Calls calendar + weather tools **in parallel** via `asyncio.gather`. Uses `_first_matching_tool()` to find the right tool by name pattern — so swapping the weather server for a different one (with different tool names) only requires updating the pattern list, not the node logic.

### Node: `decide_mode`

Single Groq LLM call. System prompt constrains the output to a strict JSON schema:

```json
{"decision": "order_in | dine_out | stay_in_no_order | needs_more_info", "rationale": "..."}
```

### Conditional edge after `decide_mode`

```python
def _route_after_decide(state):
    if state["decision"] in ("order_in", "dine_out"):
        return "search_options"
    return "summarize_recommendation"   # skip search for stay_in
```

### Node: `search_options`

Finds tools by substring pattern depending on the decision:
- `order_in` → searches for `"search_restaurant"`, `"food_search"`, etc.
- `dine_out` → searches for `"availability"`, `"dineout_search"`, etc.

No hardcoded server name checks.

### Node: `summarize_recommendation`

Second Groq LLM call. Takes all context + raw search results, produces a friendly 2-3 option recommendation in plain prose. Appends the safety footer unconditionally.

---

## MCP registry design

`RegistryState` is a plain dataclass:

```python
@dataclass
class RegistryState:
    servers: list[ServerEntry]
    _exit_stacks: list[Any]   # async context managers for cleanup
```

`ServerEntry` holds one server's session and its allowed (post-denylist) tools:

```python
@dataclass
class ServerEntry:
    name: str
    config: dict
    session: ClientSession
    tools: list   # mcp.types.Tool, already filtered
```

The only branching on transport type is in `_open_session()` → `_open_stdio_session()` / `_open_http_session()`. Everything else operates on the `ServerEntry` abstraction.

### Tool name prefixing

Every tool is exposed as `<server_name>__<tool_name>`, e.g.:

```
calendar__list-events
weather__get_current_weather
swiggy_food__search_restaurants
swiggy_dineout__get_table_availability
```

This prevents name collisions between servers and makes routing in `call_tool()` unambiguous.

---

## Key design decisions

| Decision | Rationale |
|---|---|
| JSON config for server registry | Means adding a server never touches Python code |
| Tool name prefixing | Zero ambiguity when multiple servers expose similarly-named tools |
| Pattern-based tool discovery in graph nodes | Graph is server-agnostic; new servers with matching tool names are picked up automatically |
| Denylist at two layers (discovery + execution) | LLM never sees blocked tools; even if it somehow constructs a call, execution is hard-blocked |
| Per-server connection failure is non-fatal | A broken server warns but doesn't crash the agent |
| Groq via langchain-groq | Groq's OpenAI-compatible API fits natively into LangChain's tool-calling interface |
