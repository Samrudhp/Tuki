# 🌆 Tuki

A CLI agent that recommends your evening plan — order in or dine out — by reading your Google Calendar, checking the weather, and searching Swiggy for options. It **never** places an order or makes a booking automatically.

Built as a learning project showcasing clean MCP multi-server integration patterns with LangGraph + Groq.

---

## Architecture at a glance

### System overview

```mermaid
flowchart LR
    User(["👤 You\n(CLI)"])

    subgraph Agent["Agent Process"]
        CLI["cli.py\nREPL"]
        Graph["agent_graph.py\nLangGraph"]
        Registry["mcp_registry.py\nTool Registry"]
        Groq["groq_llm.py\nGroq LLM"]
        Policy["tool_policy.py\nDenylist"]
    end

    subgraph MCP_stdio["MCP — stdio transport"]
        Cal["📅 Google Calendar\n@nspady/google-calendar-mcp"]
        Wx["🌤 Weather\nmcp-weather-server"]
    end

    subgraph MCP_http["MCP — streamable-http transport"]
        Food["🍔 Swiggy Food\nmcp.swiggy.com/food"]
        Dineout["🍽 Swiggy Dineout\nmcp.swiggy.com/dineout"]
    end

    User -->|query| CLI
    CLI -->|invoke| Graph
    Graph -->|tool calls| Registry
    Graph <-->|LLM reasoning| Groq
    Registry -->|filter tools| Policy
    Registry -->|stdio| Cal
    Registry -->|stdio| Wx
    Registry -->|HTTP + Bearer| Food
    Registry -->|HTTP + Bearer| Dineout
    Registry -->|recommendation| CLI
    CLI -->|print| User
```

### LangGraph workflow

```mermaid
flowchart TD
    START(["▶ START"])
    FC["fetch_context\nCalendar + Weather\nin parallel"]
    DM["decide_mode\nGroq LLM picks:\norder_in / dine_out\nstay_in / needs_more_info"]
    SO["search_options\nSwiggy Food or Dineout\ntool call"]
    SR["summarize_recommendation\nGroq LLM writes\nfriendly plan"]
    END(["⏹ END"])

    START --> FC
    FC --> DM
    DM -->|order_in| SO
    DM -->|dine_out| SO
    DM -->|stay_in_no_order| SR
    DM -->|needs_more_info| SR
    SO --> SR
    SR --> END
```

### Project structure

```mermaid
graph TD
    Root["📁 evening-concierge/"]

    Root --> Config["📁 config/"]
    Root --> Src["📁 src/"]
    Root --> Docs["📁 docs/"]
    Root --> Main["main.py"]
    Root --> Req["requirements.txt"]
    Root --> Env[".env.example"]

    Config --> JSON["mcp_servers.json\n⭐ only file to edit\nto add a new server"]

    Src --> Registry["mcp_registry.py\nconnects servers\ndiscovers tools\nroutes calls"]
    Src --> Policy["tool_policy.py\ndenylist enforcement"]
    Src --> LLM["groq_llm.py\nGroq client"]
    Src --> Graph["agent_graph.py\nLangGraph 4-node graph"]
    Src --> CLI["cli.py\nREPL entrypoint"]

    style JSON fill:#fffde7,stroke:#f9a825
```

**Key design principle:** `agent_graph.py` never mentions a server by name. It finds tools by pattern (`"freebusy"`, `"search_restaurant"`) from a flat tool registry. Adding a new server requires only editing `config/mcp_servers.json`.

---

## Quick start

### 1. Clone and install

```bash
cd evening-concierge
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

### 2. Copy and fill `.env`

```bash
cp .env.example .env
```

Then open `.env` and fill in each value (details per-server below).

### 3. Set up each MCP server

#### 3a. Groq

1. Go to [console.groq.com/keys](https://console.groq.com/keys) and create an API key.
2. Set `GROQ_API_KEY=gsk_...` in `.env`.

#### 3b. Google Calendar MCP (`@nspady/google-calendar-mcp`)

This server runs via `npx` — Node.js is the only system dependency.

**One-time Google Cloud setup:**

1. Go to [console.cloud.google.com](https://console.cloud.google.com).
2. Create a project (or use an existing one).
3. Enable the **Google Calendar API** for that project.
4. Go to **APIs & Services → Credentials → Create Credentials → OAuth 2.0 Client ID**.
5. Choose **Desktop app** as the application type.
6. Download the JSON file (e.g. `gcp_oauth_credentials.json`).
7. Set the absolute path in `.env`:
   ```
   GOOGLE_OAUTH_CREDENTIALS=/Users/you/gcp_oauth_credentials.json
   ```

**First run — browser auth flow:**

On the very first run, the MCP server will open a browser tab asking you to sign in with your Google account and grant Calendar read access. After approving, a token is cached locally and re-used on subsequent runs — you won't be asked again.

> **Note:** The `ENABLED_TOOLS` env var in `config/mcp_servers.json` restricts the calendar server to read-only tools: `list-events`, `search-events`, `get-freebusy`, `get-current-time`. No write tools are exposed.

#### 3c. Weather MCP (`mcp-weather-server`)

No API key needed — it uses [Open-Meteo](https://open-meteo.com/) (free, open data).

Install the Python package:

```bash
pip install mcp-weather-server
```

> **Note:** The exact package name on PyPI may vary slightly. If `mcp-weather-server` isn't found, try `mcp_weather_server` or search PyPI for the `isdaniel` package. Update `config/mcp_servers.json` → `args` if the module name differs.

Set your default city in `.env`:

```
DEFAULT_CITY=Mumbai
```

You can also change city mid-session by typing `city <name>` in the REPL.

#### 3d. Swiggy Builders MCP

> **Documented assumption:** The exact Swiggy MCP endpoint URLs and auth flow are based on the [Swiggy Builders documentation](https://mcp.swiggy.com/builders/docs/start/developer/). If the URLs differ from the defaults below, update `SWIGGY_FOOD_MCP_URL` and `SWIGGY_DINEOUT_MCP_URL` in `.env` — no code changes needed.

**Pre-requisites:**

1. Register at [mcp.swiggy.com](https://mcp.swiggy.com) as a developer.
2. Note the exact MCP endpoint URLs for Food and Dineout from your dashboard.
3. Set them in `.env`:
   ```
   SWIGGY_FOOD_MCP_URL=https://mcp.swiggy.com/food/mcp
   SWIGGY_DINEOUT_MCP_URL=https://mcp.swiggy.com/dineout/mcp
   SWIGGY_PHONE=+91XXXXXXXXXX
   ```

**Phone + OTP auth flow (first run):**

On first run (or if the cached token expires), the agent will interactively prompt:

```
[swiggy_food] No cached token found. Starting interactive auth...
[Swiggy Auth] Requesting OTP for +91XXXXXXXXXX ...
  Enter the OTP you received:
```

Enter the OTP from your SMS. The token is saved to `.secrets/swiggy_food_token.json` (gitignored) and reused on subsequent runs.

**Safety:** Any Swiggy tool whose name contains `place_order`, `checkout`, `add_to_cart`, `confirm`, `book`, or `reserve` is blocked at both discovery time (hidden from the LLM) and execution time (hard-blocked even if the LLM somehow requests it). See `src/tool_policy.py`.

---

## Running the agent

```bash
python main.py
```

Example session:

```
  ╔══════════════════════════════════════════════════╗
  ║        🌆  Evening Concierge  🌆                 ║
  ╚══════════════════════════════════════════════════╝

Connecting to MCP servers:
  ✓  calendar  OK (4 tools)
  ✓  weather   OK (3 tools)
  ✓  swiggy_food  OK (5 tools, 2 hidden by denylist)
  ✓  swiggy_dineout  OK (4 tools, 1 hidden by denylist)

You: what should I do tonight?

  ⟳  Thinking ...

  [DINE_OUT]

  It's a clear, pleasant evening in Mumbai — perfect for going out. Your
  calendar shows you're free after 7 PM. Here are three options:

  1. **Bastian** (Bandra) — seafood-forward menu, great for a relaxed dinner.
  2. **The Bombay Canteen** (Lower Parel) — inventive Indian, buzzy atmosphere.
  3. **Suzette** (Bandra) — French crêpes, lighter option if you want something easy.

  Say 'go ahead' if you'd like help acting on this — I won't place any order or make any booking automatically.
```

**REPL commands:**

| Input | Effect |
|---|---|
| Any question | Run the full planning graph |
| `city <name>` | Update city for weather lookups |
| `tools` | List all available (non-denylisted) tools |
| `quit` / `exit` | Exit gracefully |

**Logging:**

Set `LOG_LEVEL=DEBUG` in `.env` for verbose output including all tool calls and LLM prompts.

---

## How to add a new MCP server

This is the whole point of the registry pattern. Here's a hypothetical example — adding an **OpenTable** MCP server for restaurant reservations:

**Step 1 — Add an entry to `config/mcp_servers.json`:**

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

**Step 2 — Add the URL to `.env`:**

```
OPENTABLE_MCP_URL=https://api.opentable.com/mcp
```

**That's it.** No changes to `mcp_registry.py`, `agent_graph.py`, `tool_policy.py`, or `cli.py`.

On next startup the registry will:
1. Open a connection to the new server
2. Call `list_tools()` automatically
3. Filter out any denylisted tools
4. Expose the rest to the LLM under prefixed names like `opentable__search_restaurants`

The LangGraph graph finds tools by name patterns, so `opentable__search_restaurants` would naturally be picked up in the `search_options → dine_out` branch alongside the Swiggy dineout tools.

---

## Safety design

The "recommend-only" guarantee is enforced at three independent layers:

```mermaid
flowchart LR
    MCP["MCP Server\n(all tools)"]
    Filter["Layer 2\ntool_policy.py\nDenylist filter\nat discovery"]
    LLM["Groq LLM\n(only sees\nallowed tools)"]
    Gate["Layer 3\ncall_tool()\nHard block\nat execution"]
    Prompt["Layer 1\nSystem prompt\nrecommend-only\ninstruction"]
    Action["✅ Tool called\n(read-only only)"]
    Blocked["🚫 Blocked\nValueError raised"]

    MCP -->|all tools| Filter
    Filter -->|allowed tools only| LLM
    Prompt --> LLM
    LLM -->|tool call request| Gate
    Gate -->|passes denylist| Action
    Gate -->|hits denylist| Blocked

    style Blocked fill:#ffebee,stroke:#c62828
    style Action fill:#e8f5e9,stroke:#2e7d32
    style Filter fill:#fff3e0,stroke:#e65100
    style Gate fill:#fff3e0,stroke:#e65100
```

| Layer | Mechanism |
|---|---|
| LLM system prompt | Instructs the model it is a recommendation-only agent |
| Tool discovery | Denylisted tools are never included in the tool schema sent to the LLM |
| Tool execution | `call_tool()` re-checks the denylist before invoking — even if the LLM somehow requests a blocked tool, it gets a hard error |

The global denylist (in `tool_policy.py`) blocks any tool whose name contains: `order`, `checkout`, `book`, `reserve`, `pay`, `confirm`, `cancel`, `delete`, `purchase`, `buy`, `submit`.

Per-server `denylist_patterns` in the JSON config add additional server-specific blocks.

To verify the denylist independently:

```bash
python -m src.tool_policy
```

---

## What's NOT in this version

- No hot-reload of MCP config while the agent is running (restart to pick up config changes)
- No real order placement or table booking
- No web/GUI frontend
- No persistent memory across CLI sessions
- No multi-user support

---

## Troubleshooting

**`ModuleNotFoundError: No module named 'mcp'`**
→ Run `pip install -r requirements.txt` inside your virtualenv.

**Calendar server fails to connect**
→ Check that `GOOGLE_OAUTH_CREDENTIALS` points to a valid file and that the Google Calendar API is enabled in your GCP project.

**Swiggy server fails with 401**
→ Delete `.secrets/swiggy_*_token.json` and re-run to trigger a fresh OTP auth.

**Weather returns no data**
→ Verify `mcp-weather-server` is installed (`pip install mcp-weather-server`). Try `DEFAULT_CITY=London` to rule out city-name issues.

**LLM returns garbled JSON in `decide_mode`**
→ Set `LOG_LEVEL=DEBUG` and check the raw LLM response. This sometimes happens with very long context; try a shorter query.
