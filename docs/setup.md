# Setup Guide

## Prerequisites

| Requirement | Version | Notes |
|---|---|---|
| Python | 3.11+ | Check with `python --version` |
| Node.js + npm | 18+ | Required for the Calendar MCP server (npx) |
| pip | any | For Python dependencies |

---

## 1. Clone and create virtualenv

```bash
git clone <your-repo-url>
cd evening-concierge

python -m venv venv
source venv/bin/activate        # macOS/Linux
# venv\Scripts\activate         # Windows
```

---

## 2. Install Python dependencies

```bash
pip install -r requirements.txt
```

All packages install from PyPI — no local builds needed.

---

## 3. Configure environment variables

```bash
cp .env.example .env
```

Open `.env` in your editor. At minimum you need:

```
GROQ_API_KEY=gsk_...          # required — agent won't start without this
DEFAULT_CITY=Mumbai            # used for weather if you don't type a city
```

The other variables are only needed if you enable the corresponding MCP server. See [mcp-servers.md](mcp-servers.md) for per-server setup.

For the full list of every variable and what it does, see [config-reference.md](config-reference.md).

---

## 4. Install the Weather MCP server

```bash
pip install mcp-weather-server
```

This is a standalone Python package. After installing it, the weather server in `config/mcp_servers.json` will work as-is.

---

## 5. Run

```bash
python main.py
```

On startup the agent will:

1. Load `.env`
2. Read `config/mcp_servers.json`
3. Attempt to connect to each enabled server — printing OK or FAILED per server
4. Compile the LangGraph graph
5. Ask which city you're in (or use `DEFAULT_CITY` from `.env`)
6. Enter the REPL

A server failure is non-fatal. If Calendar or Swiggy can't connect, the agent runs in degraded mode with whatever servers did connect.

---

## 6. First run with only Groq (minimal)

If you just want to see the agent running before setting up all MCP servers:

1. Set `GROQ_API_KEY` in `.env`
2. Set `"enabled": false` for `calendar`, `swiggy_food`, `swiggy_dineout` in `config/mcp_servers.json`
3. Run `python main.py`

The agent will run in LLM-only mode — it will still give recommendations, just without live calendar/food data.

---

## Updating dependencies

```bash
pip install -r requirements.txt --upgrade
```

---

## Deactivating the virtualenv

```bash
deactivate
```
