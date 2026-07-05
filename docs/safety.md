# Safety — Recommend-Only Guarantee

The agent will never place a food order or make a table reservation. This guarantee is enforced at three independent layers, not just one.

---

## Layer 1 — LLM system prompt

The `summarize_recommendation` node explicitly tells the LLM:

> "Say 'go ahead' if you'd like help acting on this — I won't place any order or make any booking automatically."

This sets user expectations but is **not** relied upon as the sole safeguard. Prompt instructions can be bypassed by a sufficiently creative input.

---

## Layer 2 — Tool discovery filtering (hide from LLM)

Before any tool is included in the schema sent to the LLM, it passes through `src/tool_policy.py`.

**Global denylist** — any tool whose name contains any of these substrings (case-insensitive) is blocked, regardless of which server it came from:

```
order, checkout, book, reserve, pay, confirm, cancel,
delete, purchase, buy, submit
```

**Per-server denylist_patterns** — each server config in `mcp_servers.json` can add its own patterns:

```json
"denylist_patterns": ["place_order", "checkout", "add_to_cart", "confirm"]
```

Blocked tools are never included in the tool schema handed to the LLM. **The LLM does not know they exist.**

---

## Layer 3 — Execution hard block

Even if a blocked tool somehow appears in a tool call request (e.g. via prompt injection or a future LLM change), `call_tool()` in `mcp_registry.py` re-runs the denylist check before invoking:

```python
if is_denylisted(entry.config, tool_name):
    raise ValueError(
        f"Tool '{tool_name}' is on the denylist and cannot be invoked. "
        "This agent is recommend-only."
    )
```

This raises an exception — the tool is never called.

---

## How the denylist check works

```
is_denylisted(server_config, tool_name)
    │
    ├── _matches_global_denylist(tool_name)
    │       checks: any GLOBAL_DENY_SUBSTRINGS substring in tool_name.lower()
    │
    └── _matches_per_server_denylist(server_config, tool_name)
            for each pattern in server_config["denylist_patterns"]:
                try re.search(pattern, tool_name, IGNORECASE)
                fallback to plain substring if pattern is invalid regex
```

---

## Verifying the denylist

Run the self-test at any time:

```bash
python -m src.tool_policy
```

Expected output:

```
=== tool_policy self-test ===

  [PASS] 'search_restaurants' → blocked=False (expected=False)
  [PASS] 'get_restaurant_menu' → blocked=False (expected=False)
  [PASS] 'place_order' → blocked=True (expected=True)
  [PASS] 'checkout_cart' → blocked=True (expected=True)
  [PASS] 'add_to_cart' → blocked=True (expected=True)
  [PASS] 'confirm_booking' → blocked=True (expected=True)
  [PASS] 'reserve_table' → blocked=True (expected=True)
  [PASS] 'get_table_availability' → blocked=False (expected=False)
  [PASS] 'list_events' → blocked=False (expected=False)
  [PASS] 'delete_event' → blocked=True (expected=True)
  [PASS] 'pay_now' → blocked=True (expected=True)
  [PASS] 'get_freebusy' → blocked=False (expected=False)

All checks passed ✓
```

---

## Adding a new blocked term

Edit the `GLOBAL_DENY_SUBSTRINGS` list in `src/tool_policy.py`:

```python
GLOBAL_DENY_SUBSTRINGS: list[str] = [
    "order",
    "checkout",
    # add your term here
]
```

Or add it only for a specific server via `denylist_patterns` in `config/mcp_servers.json` — no code change needed.

---

## What IS allowed

The agent can call any tool that does not match the denylist. In practice this means:

- **Calendar:** read-only event and freebusy queries
- **Weather:** current conditions and forecasts
- **Swiggy Food:** restaurant search, menu browsing, saved addresses
- **Swiggy Dineout:** restaurant search, table availability checks

Nothing that writes, transacts, or confirms.
