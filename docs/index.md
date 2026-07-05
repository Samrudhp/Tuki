# Evening Concierge — Documentation

Welcome to the Evening Concierge docs. Each file covers one specific topic.

---

## Contents

| Document | What it covers |
|---|---|
| [architecture.md](architecture.md) | How the pieces fit together — registry, graph, LLM, transports |
| [setup.md](setup.md) | Step-by-step installation and first-run guide |
| [mcp-servers.md](mcp-servers.md) | Per-server setup: Calendar, Weather, Swiggy Food, Swiggy Dineout |
| [config-reference.md](config-reference.md) | Every field in `mcp_servers.json` and `.env` explained |
| [safety.md](safety.md) | How the recommend-only guarantee is enforced |
| [extending.md](extending.md) | How to add a new MCP server (the whole point of the registry pattern) |
| [troubleshooting.md](troubleshooting.md) | Common errors and how to fix them |

---

## Quick orientation

```
evening-concierge/
├── config/mcp_servers.json   ← only file to edit when adding a server
├── src/
│   ├── mcp_registry.py       ← connects servers, discovers + filters tools
│   ├── tool_policy.py        ← denylist enforcement
│   ├── groq_llm.py           ← Groq LLM client
│   ├── agent_graph.py        ← LangGraph 4-node workflow
│   └── cli.py                ← REPL entrypoint
├── docs/                     ← you are here
└── main.py                   ← python main.py to run
```

Start with [setup.md](setup.md) if you're getting the project running for the first time.
Start with [architecture.md](architecture.md) if you want to understand the design before touching code.
