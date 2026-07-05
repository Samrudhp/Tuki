# Troubleshooting

---

## Startup errors

### `EnvironmentError: GROQ_API_KEY is not set`

You haven't filled in `.env`. Make sure you:
1. Copied `.env.example` → `.env`
2. Set `GROQ_API_KEY=gsk_...` with your real key from [console.groq.com/keys](https://console.groq.com/keys)

---

### `FileNotFoundError: MCP config not found: config/mcp_servers.json`

You're running `python main.py` from the wrong directory. Always run from the project root:

```bash
# correct
cd evening-concierge
python main.py

# wrong — will fail
cd evening-concierge/src
python ../main.py
```

---

### `ModuleNotFoundError: No module named 'mcp'` (or any other package)

Your virtualenv isn't activated, or you installed into the wrong Python. Make sure:

```bash
source venv/bin/activate
pip install -r requirements.txt
python main.py
```

Check which Python is active: `which python` should point into your `venv/` folder.

---

## Calendar server

### Calendar fails to connect: `npx: command not found`

Node.js is not installed or not on your PATH. Install Node.js 18+ from [nodejs.org](https://nodejs.org).

---

### Calendar fails to connect: `GOOGLE_OAUTH_CREDENTIALS not set` or `file not found`

- Check the path in `.env` is absolute (not relative)
- Verify the file exists: `ls -la /path/to/your/gcp_credentials.json`
- Make sure you downloaded the **OAuth 2.0 Client ID** JSON, not a Service Account key

---

### Calendar connects but tools return empty results

- The OAuth token may have expired. Delete the cached token file (the MCP server stores it — check the server's own docs for the location) and re-run to trigger a fresh browser auth.
- Check that the Google Calendar API is enabled for your GCP project under **APIs & Services → Enabled APIs**.

---

## Weather server

### Weather fails to connect: `No module named 'mcp_weather_server'`

```bash
pip install mcp-weather-server
```

If that package name doesn't exist on PyPI, search for the correct name:

```bash
pip search mcp weather   # or check https://pypi.org
```

Then update `config/mcp_servers.json` → `args` to match the actual module name.

---

### Weather returns `[Weather server not available]`

The weather server connected but its tool names don't match the patterns the graph looks for. Enable debug logging to see what tools it actually exposes:

```
LOG_LEVEL=DEBUG python main.py
```

Look for lines like `• weather__<tool_name>`. Then add the matching pattern in `make_fetch_context_node` inside `src/agent_graph.py`.

---

## Swiggy servers

### Swiggy fails with `401 Unauthorized`

The cached Bearer token has expired. Delete it and re-run to trigger a fresh OTP auth:

```bash
rm .secrets/swiggy_food_token.json
rm .secrets/swiggy_dineout_token.json
python main.py
```

---

### OTP auth fails: `Could not send OTP`

- Check `SWIGGY_PHONE` in `.env` includes the country code (e.g. `+919876543210`)
- Check `SWIGGY_FOOD_MCP_URL` / `SWIGGY_DINEOUT_MCP_URL` are correct
- The auth endpoint is assumed to be at `<base>/auth/otp/send` — if Swiggy's actual endpoint differs, update `_acquire_swiggy_token()` in `src/mcp_registry.py`

---

### Swiggy URL env var is empty

Check that `SWIGGY_FOOD_MCP_URL` and `SWIGGY_DINEOUT_MCP_URL` are set in `.env` (not just in `.env.example`). The startup warning will say:

```
Config references env var 'SWIGGY_FOOD_MCP_URL' which is not set.
```

---

## LLM / graph errors

### `decide_mode` keeps returning `needs_more_info`

The LLM isn't producing valid JSON. Enable debug logging and look at the raw response:

```
LOG_LEVEL=DEBUG python main.py
```

Look for a line like `decide_mode LLM output parse error`. This can happen if:
- The context is very long and the model truncates its output
- The model wraps the JSON in unexpected text

Try shortening your query or switching to a different Groq model via `GROQ_MODEL` in `.env`.

---

### `ValueError: Invalid prefixed tool name`

The LLM generated a tool call with an unexpected format. This shouldn't happen in normal use but can occur with certain Groq models that don't strictly follow function-calling format. Try:

```
GROQ_MODEL=llama-3.3-70b-versatile
```

(the default model has the best function-calling reliability on Groq)

---

### Graph finishes but `final_recommendation` is empty

The `summarize_recommendation` node failed silently. Run with `LOG_LEVEL=DEBUG` and look for exceptions in the `summarize` node logs.

---

## General debugging tips

**See all available tools:**

Type `tools` in the REPL after startup. This lists every non-denylisted tool across all connected servers.

**See verbose logs:**

```bash
LOG_LEVEL=DEBUG python main.py
```

**Run the denylist self-test:**

```bash
python -m src.tool_policy
```

**Check which servers connected:**

The startup output shows this clearly:

```
  ✓  calendar  OK (4 tools)
  ✗  swiggy_food  FAILED
  ✓  weather  OK (3 tools)
```

A failed server is skipped — the agent runs in degraded mode with the rest.
