# Configuration Reference

---

## `.env` variables

| Variable | Required | Default | Description |
|---|---|---|---|
| `GROQ_API_KEY` | **Yes** | — | Groq API key. Get one at [console.groq.com/keys](https://console.groq.com/keys) |
| `GROQ_MODEL` | No | `llama-3.3-70b-versatile` | Any model available on Groq |
| `GOOGLE_OAUTH_CREDENTIALS` | If calendar enabled | — | Absolute path to GCP OAuth 2.0 client credentials JSON |
| `DEFAULT_CITY` | No | `Mumbai` | City used for weather when not specified in the REPL |
| `SWIGGY_FOOD_MCP_URL` | If swiggy_food enabled | — | Full URL to Swiggy Food MCP endpoint |
| `SWIGGY_DINEOUT_MCP_URL` | If swiggy_dineout enabled | — | Full URL to Swiggy Dineout MCP endpoint |
| `SWIGGY_PHONE` | If either Swiggy enabled | — | Phone number for OTP auth, with country code (e.g. `+919876543210`) |
| `LOG_LEVEL` | No | `WARNING` | Python logging level. Set to `DEBUG` for verbose output |

---

## `config/mcp_servers.json` — full field reference

The file contains a single `"servers"` array. Each object in the array is one server entry.

### Common fields (all transports)

| Field | Type | Required | Description |
|---|---|---|---|
| `name` | string | Yes | Unique identifier. Used as the tool name prefix (e.g. `calendar__list-events`) |
| `enabled` | boolean | Yes | Set to `false` to skip this server at startup without deleting its config |
| `transport` | string | Yes | `"stdio"` or `"streamable-http"` |
| `denylist_patterns` | string[] | No | List of substrings or regex patterns. Any tool whose name matches is hidden from the LLM and blocked at execution |

### stdio-specific fields

| Field | Type | Required | Description |
|---|---|---|---|
| `command` | string | Yes | Executable to run (e.g. `"npx"`, `"python"`) |
| `args` | string[] | Yes | Arguments passed to the command |
| `env` | object | No | Extra env vars merged into the server process environment. Supports `${VAR}` interpolation |

### streamable-http-specific fields

| Field | Type | Required | Description |
|---|---|---|---|
| `url` | string | Yes | Full MCP endpoint URL. Supports `${VAR}` interpolation |
| `auth` | string | No | Auth strategy. Currently only `"oauth_token_file"` is supported |
| `token_file` | string | If auth set | Path to the cached token JSON file (relative to project root). Gitignored by default if under `.secrets/` |

### `${VAR}` interpolation

Any string value in the JSON (including nested inside `env` objects) can reference an environment variable using `${VAR_NAME}` syntax. These are resolved from the environment at load time. If a referenced variable is not set, the value becomes an empty string and a warning is logged.

Example:
```json
"url": "${SWIGGY_FOOD_MCP_URL}"
```

---

## Full annotated example

```jsonc
{
  "servers": [
    {
      "name": "calendar",           // prefix for all tools: calendar__*
      "enabled": true,
      "transport": "stdio",
      "command": "npx",
      "args": ["-y", "@nspady/google-calendar-mcp"],
      "env": {
        // Path to GCP OAuth credentials — resolved from environment
        "GOOGLE_OAUTH_CREDENTIALS": "${GOOGLE_OAUTH_CREDENTIALS}",
        // Comma-separated list of allowed tools (server-side filtering)
        "ENABLED_TOOLS": "list-events,search-events,get-freebusy,get-current-time"
      }
    },
    {
      "name": "weather",
      "enabled": true,
      "transport": "stdio",
      "command": "python",
      "args": ["-m", "mcp_weather_server"]
      // no env block needed — no auth, no extra config
    },
    {
      "name": "swiggy_food",
      "enabled": true,
      "transport": "streamable-http",
      "url": "${SWIGGY_FOOD_MCP_URL}",   // resolved from .env
      "auth": "oauth_token_file",
      "token_file": ".secrets/swiggy_food_token.json",  // gitignored
      // Additional server-specific blocks on top of the global denylist
      "denylist_patterns": ["place_order", "checkout", "add_to_cart", "confirm"]
    },
    {
      "name": "swiggy_dineout",
      "enabled": true,
      "transport": "streamable-http",
      "url": "${SWIGGY_DINEOUT_MCP_URL}",
      "auth": "oauth_token_file",
      "token_file": ".secrets/swiggy_dineout_token.json",
      "denylist_patterns": ["book", "reserve", "confirm"]
    }
  ]
}
```

---

## How the config is loaded

1. `cli.py` calls `mcp_registry.load_config("config/mcp_servers.json")`
2. The file is parsed as JSON
3. Every string value is scanned for `${VAR}` patterns and replaced with `os.environ.get(VAR, "")`
4. The resolved config dict is passed to `connect_all()`

No config values are written back to disk. The JSON file is read-only at runtime.
