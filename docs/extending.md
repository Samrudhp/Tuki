# Extending — Adding a New MCP Server

The registry pattern means adding a new data source requires editing exactly one file: `config/mcp_servers.json`. No Python code changes needed.

---

## How it works

When the agent starts:
1. `connect_all()` reads the config and iterates every `enabled` server entry
2. For each server it opens a session (stdio or HTTP — detected from `"transport"`)
3. Calls `list_tools()` to discover all available tools automatically
4. Filters out denylisted tools
5. Adds everything to the flat registry under the `<server_name>__<tool_name>` prefix

The LangGraph graph finds tools by pattern (e.g. `"search_restaurant"`, `"freebusy"`) — so a new server whose tools match an existing pattern will be picked up automatically.

---

## Example: adding an OpenTable server

**Step 1 — add the entry to `config/mcp_servers.json`:**

```json
{
  "name": "opentable",
  "enabled": true,
  "transport": "streamable-http",
  "url": "${OPENTABLE_MCP_URL}",
  "auth": "oauth_token_file",
  "token_file": ".secrets/opentable_token.json",
  "denylist_patterns": ["confirm_reservation", "cancel_reservation", "modify_booking"]
}
```

**Step 2 — add the URL to `.env`:**

```
OPENTABLE_MCP_URL=https://api.opentable.com/mcp
```

**That's it.** No changes to any `.py` file.

On next startup:
- The registry connects to OpenTable and calls `list_tools()`
- Tools like `opentable__search_restaurants` appear in the flat tool list
- If any of those names match the patterns in `search_options` node (e.g. `"search_restaurant"`), they'll be called automatically in the `dine_out` branch
- Denylisted tools (`confirm_reservation`, etc.) are hidden from the LLM and hard-blocked

---

## Example: adding a stdio server (e.g. a local notes MCP)

```json
{
  "name": "notes",
  "enabled": true,
  "transport": "stdio",
  "command": "python",
  "args": ["-m", "my_notes_mcp_server"],
  "env": {
    "NOTES_DB_PATH": "${NOTES_DB_PATH}"
  },
  "denylist_patterns": ["delete_note", "wipe_database"]
}
```

Add `NOTES_DB_PATH=/path/to/notes.db` to `.env`. Done.

---

## Making the graph use a new server's tools

The graph finds tools by calling `_first_matching_tool(registry, "pattern1", "pattern2", ...)`.

If your new server exposes tools that don't match any existing pattern in `agent_graph.py`, you have two options:

**Option A — your tool names match an existing pattern (no code change):**

If the new server has a tool called `get_restaurant_availability`, it contains `"availability"` which is already a pattern in the `dine_out` branch of `search_options`. It'll just work.

**Option B — add a new pattern to the graph node:**

Open `src/agent_graph.py`, find `make_search_options_node`, and add your pattern:

```python
# Before
avail_tool = _first_matching_tool(
    registry,
    "availability", "search_restaurant", "dineout_search",
)

# After — add your new pattern
avail_tool = _first_matching_tool(
    registry,
    "availability", "search_restaurant", "dineout_search",
    "opentable_search",   # your new pattern
)
```

This is the only code change needed, and it's additive — you're not modifying existing logic, just broadening the search.

---

## Supported transports

| Transport value | Client used | Typical use case |
|---|---|---|
| `"stdio"` | `mcp.client.stdio.stdio_client` | Local servers launched as subprocesses |
| `"streamable-http"` | `mcp.client.streamable_http.streamablehttp_client` | Remote HTTP servers |
| `"sse"` | same as streamable-http | Legacy SSE servers (treated identically) |

To support a new transport type, add a branch in `_open_session()` in `mcp_registry.py`. This is the only place transport logic lives.

---

## Checklist for a new server

- [ ] Add JSON entry to `config/mcp_servers.json`
- [ ] Add any new env vars to `.env` and `.env.example`
- [ ] Add appropriate `denylist_patterns` for any write/transactional tools
- [ ] If new tool names don't match existing patterns, add patterns in `agent_graph.py`
- [ ] Restart the agent — connection and tool discovery happen automatically
