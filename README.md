<div align="center">

# Tuki

**Your evening, reasoned about — not automated.**

Tuki reads your calendar, checks the weather, and searches Swiggy on your behalf to determine whether tonight is an order-in night or a dine-out night — then presents two or three concrete options. It never places an order. It never books a table. It recommends; you decide.

[Quick Start](#quick-start) · [Architecture](#architecture) · [Adding a New MCP Server](#adding-a-new-mcp-server) · [Safety Model](#safety-model)

</div>

---

## Why Tuki

Most "AI assistant" demos either do nothing real (chat-only) or do too much (auto-booking things you never fully confirmed). Tuki is built deliberately in between: a multi-source reasoning agent — calendar, weather, and live restaurant/dineout data — that produces a genuinely useful recommendation, with hard technical guardrails preventing it from taking any real-world action on your behalf.

It is also built to extend cleanly. Every capability Tuki has comes from an [MCP](https://modelcontextprotocol.io) server declared in a single configuration file. Adding a new data source — a reservation platform, a fitness tracker, a budgeting API — means adding one entry to that file. The agent, the LLM's available tools, and the safety layer all pick it up automatically, without any code changes.

| Capability | Detail |
|---|---|
| Reasoning | Groq-hosted LLM plans the decision and explains its rationale |
| Extensibility | New capabilities are added via configuration, not new code |
| Calendar awareness | Reads actual free/busy state from Google Calendar |
| Weather awareness | Live conditions via Open-Meteo |
| Live options | Real Swiggy Food and Dineout search results |
| Recommend-only | Three independent layers prevent any real order or booking |

---

## Architecture

Tuki separates cleanly into three layers: the **interface** (CLI + LangGraph planner), the **integration layer** (a generic MCP registry that knows nothing about any specific service), and the **connected services** (whatever MCP servers happen to be configured). The planner only ever talks to the registry — never to a specific service — which is what makes the "add a server, change nothing else" claim actually hold.

```mermaid
flowchart TB
    subgraph Interface["Interface Layer"]
        direction LR
        User["User\n(terminal)"]
        CLI["CLI / REPL\nsrc/cli.py"]
        User <--> CLI
    end

    subgraph Planning["Planning Layer"]
        direction TB
        Graph["LangGraph State Machine\nsrc/agent_graph.py"]
        LLM["Groq LLM\nsrc/groq_llm.py"]
        Graph <--> LLM
    end

    subgraph Integration["Integration Layer — generic, service-agnostic"]
        direction TB
        Registry["MCP Registry\nsrc/mcp_registry.py\n\nconnects servers, discovers tools\nroutes calls, unifies schema"]
        Policy["Safety Policy\nsrc/tool_policy.py\n\ndiscovery-time filter\nexecution-time gate"]
        Config["config/mcp_servers.json\nsingle source of truth for\nwhich services are connected"]
        Registry --> Policy
        Config -.defines.-> Registry
    end

    subgraph Services["Connected MCP Servers"]
        direction TB
        Cal["Google Calendar\n(stdio)"]
        Wx["Weather\n(stdio)"]
        Food["Swiggy Food\n(streamable-http)"]
        Dineout["Swiggy Dineout\n(streamable-http)"]
    end

    CLI --> Graph
    Graph -->|"get_tools() / call_tool()"| Registry
    Registry <--> Cal
    Registry <--> Wx
    Registry <--> Food
    Registry <--> Dineout

    Graph -->|final recommendation| CLI
```

### Planning workflow

Each request runs through a fixed four-step graph: gather context, decide a direction, search for concrete options, then summarize.

```mermaid
flowchart LR
    A(["start"]) --> B["fetch_context\ncalendar + weather,\nfetched in parallel"]
    B --> C["decide_mode\nLLM selects a direction\nand states its reasoning"]
    C -->|order_in| D["search_options\nquery the relevant\nconnected service"]
    C -->|dine_out| D
    C -->|stay_in| E["summarize\ncompose the final,\nconcrete recommendation"]
    D --> E
    E --> F(["end"])
```

### Project layout

```
tuki/
├── config/
│   └── mcp_servers.json     the only file edited to add a capability
├── src/
│   ├── mcp_registry.py      connects servers, discovers tools, routes calls
│   ├── tool_policy.py       the safety denylist
│   ├── groq_llm.py          Groq client
│   ├── agent_graph.py       the LangGraph workflow above
│   └── cli.py               REPL
├── main.py
├── requirements.txt
└── .env.example
```

---

## Quick Start

```bash
git clone <your-repo-url> tuki && cd tuki
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env   # then fill it in — see below
python main.py
```

### Setting up each connected service

<details>
<summary><strong>Groq</strong> — required, powers the reasoning</summary>

1. Get a key at [console.groq.com/keys](https://console.groq.com/keys).
2. In `.env`: `GROQ_API_KEY=gsk_...`

</details>

<details>
<summary><strong>Google Calendar</strong> — read-only</summary>

1. In [Google Cloud Console](https://console.cloud.google.com), create or select a project and enable the Calendar API.
2. Go to APIs & Services → Credentials → Create Credentials → OAuth Client ID → Desktop app.
3. Download the resulting JSON and reference it in `.env`:
   ```
   GOOGLE_OAUTH_CREDENTIALS=/absolute/path/to/credentials.json
   ```
4. The first run opens a browser for one-time consent; the token is cached afterward.

Only `list-events`, `search-events`, `get-freebusy`, and `get-current-time` are exposed. Tuki cannot create, edit, or delete calendar entries.

</details>

<details>
<summary><strong>Weather</strong> — no key required</summary>

```bash
pip install mcp-weather-server
```

Set a default city in `.env`:
```
DEFAULT_CITY=Bengaluru
```
Change it at any time with `city <name>` inside the REPL.

</details>

<details>
<summary><strong>Swiggy Builders MCP</strong></summary>

1. Register at [mcp.swiggy.com/builders](https://mcp.swiggy.com/builders) and obtain your Food and Dineout MCP endpoint URLs.
2. In `.env`:
   ```
   SWIGGY_FOOD_MCP_URL=https://mcp.swiggy.com/food/mcp
   SWIGGY_DINEOUT_MCP_URL=https://mcp.swiggy.com/dineout/mcp
   SWIGGY_PHONE=+91XXXXXXXXXX
   ```
3. The first run triggers an interactive phone and OTP flow in the terminal. Tokens are cached to `.secrets/` (gitignored).

Any Swiggy tool capable of placing an order or confirming a booking is filtered out before the LLM ever sees it — see [Safety Model](#safety-model).

</details>

---

## Using It

```bash
python main.py
```

```
  Tuki

Connecting to MCP servers:
  calendar        connected — 4 tools
  weather         connected — 3 tools
  swiggy_food     connected — 5 tools (2 withheld by policy)
  swiggy_dineout  connected — 4 tools (1 withheld by policy)

You: what should I do tonight?

  [dine_out]

  Clear, pleasant evening in Bengaluru, and your calendar is open after
  7 PM. A few places worth considering:

  1. Toit — Indiranagar, brewpub with a lively atmosphere
  2. Fatty Bao — Asian gastro-bar, good if you want something different
  3. Truffles — casual, quick, consistently reliable

  Say "go ahead" if you'd like help taking this further — Tuki will not
  book or order anything on its own regardless.
```

| Command | Effect |
|---|---|
| any question | runs the full planning graph |
| `city <name>` | changes the weather lookup city |
| `tools` | lists everything currently available to the agent |
| `quit` / `exit` | shuts down cleanly, closing all MCP sessions |

Set `LOG_LEVEL=DEBUG` in `.env` to see every tool call and LLM prompt as it happens.

---

## Adding a New MCP Server

This is the central design goal of the project. To add, for example, an OpenTable integration:

**1. One block in `config/mcp_servers.json`:**

```json
{
  "name": "opentable",
  "enabled": true,
  "transport": "streamable-http",
  "url": "${OPENTABLE_MCP_URL}",
  "auth": "oauth_token_file",
  "token_file": ".secrets/opentable_token.json",
  "denylist_patterns": ["confirm_reservation", "cancel_reservation", "modify"]
}
```

**2. One line in `.env`:**

```
OPENTABLE_MCP_URL=https://api.opentable.com/mcp
```

That is the entire change. Nothing in `mcp_registry.py`, `agent_graph.py`, `tool_policy.py`, or `cli.py` is touched. On the next run, Tuki connects, discovers OpenTable's tools, filters the ones capable of taking action, and the LLM begins considering `opentable__search_restaurants` alongside Swiggy Dineout in the dine-out branch — automatically.

---

## Safety Model

Recommend-only is not a prompt-level suggestion — it is enforced independently at two structural layers plus the system prompt, so a prompt-injection attempt or a model mistake cannot result in a real order or booking.

```mermaid
flowchart TB
    MCP["MCP server exposes\nits full tool set"]
    L1["Discovery-time filter\ntool_policy.py\n\ndenylisted tools are removed\nbefore the LLM ever sees them"]
    LLM["Groq LLM\nreasons only over the\nremaining allowed tools"]
    L2["Execution-time gate\ncall_tool()\n\nindependently re-checks every\ncall against the same denylist"]
    Ok(["read-only call proceeds"])
    Blocked(["blocked — error raised, no call made"])

    MCP --> L1 --> LLM --> L2
    L2 -->|clean| Ok
    L2 -->|denylisted| Blocked
```

- **System prompt** — the model is told plainly that it is a recommendation-only assistant.
- **Discovery-time filter** — any tool matching a denylist pattern is removed before it is ever included in the schema sent to the LLM.
- **Execution-time gate** — every tool call is independently re-checked against the same denylist immediately before invocation, so even a tool that slipped through discovery is still blocked.

The global denylist blocks any tool name containing: `order`, `checkout`, `book`, `reserve`, `pay`, `confirm`, `cancel`, `delete`, `purchase`, `buy`, `submit`. Individual server configurations may add further restrictions.

Verify independently:

```bash
python -m src.tool_policy
```

---

## Roadmap

- Hot-reload of MCP configuration (currently requires a restart)
- Actual order placement or booking, behind an explicit, separately confirmed opt-in flow
- A lightweight web interface
- Cross-session memory
- Multi-user support

---

## Troubleshooting

| Symptom | Resolution |
|---|---|
| `ModuleNotFoundError: No module named 'mcp'` | Run `pip install -r requirements.txt` inside the virtual environment |
| Calendar fails to connect | Check the `GOOGLE_OAUTH_CREDENTIALS` path and confirm the Calendar API is enabled |
| Swiggy returns 401 | Delete `.secrets/swiggy_*_token.json` and re-run to trigger a fresh OTP flow |
| Weather returns nothing | Confirm `mcp-weather-server` is installed; try `DEFAULT_CITY=London` to isolate the issue |
| LLM response looks malformed in `decide_mode` | Set `LOG_LEVEL=DEBUG` and inspect the raw response; try a shorter query |

---

<div align="center">

Built as a practical exploration of real MCP client integration — multiple transports, dynamic tool discovery, and safety enforced by architecture rather than instruction — using LangGraph and Groq.

</div>