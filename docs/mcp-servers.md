# MCP Server Setup

Each server has its own setup steps. They are all independent — you can enable/disable any of them in `config/mcp_servers.json` without touching code.

---

## 1. Google Calendar (`calendar`)

**Transport:** stdio  
**Package:** `@nspady/google-calendar-mcp` (runs via `npx`)  
**Auth:** Google OAuth 2.0 (one-time browser flow)

### System requirement

Node.js 18+ must be installed. Verify with `node --version`.

### Google Cloud setup (one time)

1. Go to [console.cloud.google.com](https://console.cloud.google.com).
2. Create or select a project.
3. Navigate to **APIs & Services → Library**, search for **Google Calendar API**, enable it.
4. Go to **APIs & Services → OAuth consent screen**:
   - Choose **External** user type.
   - Fill in app name (anything, e.g. "Evening Concierge").
   - Add your Google account as a **test user**.
5. Go to **APIs & Services → Credentials → Create Credentials → OAuth 2.0 Client ID**:
   - Application type: **Desktop app**
   - Name: anything
6. Download the JSON file. Save it somewhere safe, e.g. `~/.config/evening-concierge/gcp_creds.json`.
7. Set the path in `.env`:
   ```
   GOOGLE_OAUTH_CREDENTIALS=/Users/you/.config/evening-concierge/gcp_creds.json
   ```

### First run — browser auth

The first time the Calendar MCP server starts, it will open a browser tab asking you to sign in with Google and grant read access to Calendar. After you approve:

- A token is cached locally by the MCP server.
- Subsequent runs reuse the cached token without prompting.

### What tools are exposed

The `ENABLED_TOOLS` env var in `config/mcp_servers.json` restricts the server to:

| Tool | What it does |
|---|---|
| `list-events` | List upcoming events in a date range |
| `search-events` | Search events by keyword |
| `get-freebusy` | Check free/busy slots |
| `get-current-time` | Get the current time (used for context) |

Write tools (`create-event`, `update-event`, `delete-event`) are never exposed.

### Disable it

Set `"enabled": false` for the `calendar` entry in `config/mcp_servers.json`.

---

## 2. Weather (`weather`)

**Transport:** stdio  
**Package:** `mcp-weather-server` (Python, Open-Meteo)  
**Auth:** None — Open-Meteo is free with no API key

### Install

```bash
pip install mcp-weather-server
```

### Configuration

No credentials needed. Just set your default city in `.env`:

```
DEFAULT_CITY=Mumbai
```

You can also change city at any time during a session by typing `city <name>` in the REPL.

### Troubleshooting

If the module name doesn't match (package naming on PyPI can vary), check with:

```bash
pip show mcp-weather-server
```

And update the `args` in `config/mcp_servers.json` if the module name differs.

### Disable it

Set `"enabled": false` for the `weather` entry in `config/mcp_servers.json`.

---

## 3. Swiggy Food (`swiggy_food`)

**Transport:** streamable-http  
**Auth:** Phone + OTP (Bearer token, cached to `.secrets/swiggy_food_token.json`)

### Prerequisites

1. Register at [mcp.swiggy.com](https://mcp.swiggy.com) as a developer.
2. Create an app and get the Food MCP endpoint URL from your dashboard.
3. Set in `.env`:
   ```
   SWIGGY_FOOD_MCP_URL=https://mcp.swiggy.com/food/mcp
   SWIGGY_PHONE=+91XXXXXXXXXX
   ```

> **Note:** The URL above is an assumption based on Swiggy's naming conventions. Use the exact URL from your Swiggy Builders dashboard.

### Auth flow (first run)

On first run (or when the cached token expires), the agent prompts interactively:

```
[swiggy_food] No cached token found. Starting interactive auth...
[Swiggy Auth] Requesting OTP for +919876543210 ...
  Enter the OTP you received: ______
```

After a successful OTP, the token is saved to `.secrets/swiggy_food_token.json` (gitignored). You won't be prompted again until the token expires.

### Re-authenticating

If you get a 401 error, delete the cached token and re-run:

```bash
rm .secrets/swiggy_food_token.json
python main.py
```

### What tools are exposed (and blocked)

The agent discovers all tools from the server automatically. Any tool whose name contains `place_order`, `checkout`, `add_to_cart`, or `confirm` is silently hidden from the LLM and hard-blocked at execution. See [safety.md](safety.md) for the full policy.

### Disable it

Set `"enabled": false` for the `swiggy_food` entry in `config/mcp_servers.json`.

---

## 4. Swiggy Dineout (`swiggy_dineout`)

**Transport:** streamable-http  
**Auth:** Phone + OTP (Bearer token, cached to `.secrets/swiggy_dineout_token.json`)

### Prerequisites

Same Swiggy Builders account as Food. Get the Dineout MCP endpoint URL from your dashboard.

```
SWIGGY_DINEOUT_MCP_URL=https://mcp.swiggy.com/dineout/mcp
SWIGGY_PHONE=+91XXXXXXXXXX   # same phone as food
```

### Auth flow

Same phone+OTP flow as `swiggy_food`. The token is cached separately in `.secrets/swiggy_dineout_token.json`.

### What tools are exposed (and blocked)

Tools containing `book`, `reserve`, or `confirm` in their name are blocked. Search and availability tools are exposed.

### Disable it

Set `"enabled": false` for the `swiggy_dineout` entry in `config/mcp_servers.json`.

---

## Enabling / disabling servers at runtime

You cannot hot-reload the config while the agent is running (restart required). But you can freely toggle `"enabled": true/false` in `config/mcp_servers.json` and restart:

```bash
# edit config/mcp_servers.json
python main.py
```
