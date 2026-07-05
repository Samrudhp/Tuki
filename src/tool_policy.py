"""
tool_policy.py — Denylist / allowlist enforcement for recommend-only safety.

Two layers of protection:
  1. Global denylist: any tool whose name contains one of GLOBAL_DENY_SUBSTRINGS
     is blocked, regardless of which server it came from.
  2. Per-server denylist_patterns: substring or simple regex patterns from the
     server's JSON config entry.

Both layers are checked at tool-discovery time (to hide blocked tools from the
LLM) AND at tool-execution time (as a final hard gate).
"""

from __future__ import annotations

import re
import logging

logger = logging.getLogger(__name__)

# ── Global safety net ────────────────────────────────────────────────────────
# Any tool name containing one of these substrings (case-insensitive) is
# blocked everywhere, no matter what server it belongs to.
# This is the belt-and-suspenders guard against accidentally invoking
# write/transactional tools through the LLM.
GLOBAL_DENY_SUBSTRINGS: list[str] = [
    "order",
    "checkout",
    "book",
    "reserve",
    "pay",
    "confirm",
    "cancel",
    "delete",
    "purchase",
    "buy",
    "submit",
]


def _matches_global_denylist(tool_name: str) -> bool:
    """Return True if the tool name hits the global denylist."""
    lower = tool_name.lower()
    return any(sub in lower for sub in GLOBAL_DENY_SUBSTRINGS)


def _matches_per_server_denylist(server_config: dict, tool_name: str) -> bool:
    """Return True if the tool name matches any of the server's denylist_patterns."""
    patterns: list[str] = server_config.get("denylist_patterns", [])
    lower = tool_name.lower()
    for pattern in patterns:
        try:
            if re.search(pattern, lower, re.IGNORECASE):
                return True
        except re.error:
            # Fallback to plain substring match if the pattern is invalid regex
            if pattern.lower() in lower:
                return True
    return False


def is_denylisted(server_config: dict, tool_name: str) -> bool:
    """
    Master check: returns True if a tool should be blocked.

    Checks both the global denylist and the per-server denylist_patterns.
    """
    if _matches_global_denylist(tool_name):
        logger.debug(
            "Tool '%s' blocked by global denylist (server: %s)",
            tool_name,
            server_config.get("name", "unknown"),
        )
        return True

    if _matches_per_server_denylist(server_config, tool_name):
        logger.debug(
            "Tool '%s' blocked by per-server denylist (server: %s)",
            tool_name,
            server_config.get("name", "unknown"),
        )
        return True

    return False


def filter_tools(server_config: dict, tools: list) -> list:
    """
    Return only the tools from *tools* that pass the denylist check.

    tools: list of mcp.types.Tool objects (have a .name attribute).
    """
    allowed = []
    for tool in tools:
        if is_denylisted(server_config, tool.name):
            logger.warning(
                "  ⚠  Hiding denylisted tool: [%s] %s",
                server_config.get("name", "?"),
                tool.name,
            )
        else:
            allowed.append(tool)
    return allowed


# ── Quick self-test ──────────────────────────────────────────────────────────
if __name__ == "__main__":
    import sys

    print("=== tool_policy self-test ===\n")

    fake_server = {
        "name": "swiggy_food",
        "denylist_patterns": ["place_order", "checkout", "add_to_cart"],
    }

    cases = [
        ("search_restaurants", False),
        ("get_restaurant_menu", False),
        ("place_order", True),       # per-server + global "order"
        ("checkout_cart", True),     # per-server + global "checkout"
        ("add_to_cart", True),       # per-server
        ("confirm_booking", True),   # global "confirm" + global "book"
        ("reserve_table", True),     # global "reserve"
        ("get_table_availability", False),
        ("list_events", False),
        ("delete_event", True),      # global "delete"
        ("pay_now", True),           # global "pay"
        ("get_freebusy", False),
    ]

    all_passed = True
    for tool_name, expected_blocked in cases:
        result = is_denylisted(fake_server, tool_name)
        status = "PASS" if result == expected_blocked else "FAIL"
        if status == "FAIL":
            all_passed = False
        print(f"  [{status}] '{tool_name}' → blocked={result} (expected={expected_blocked})")

    print()
    if all_passed:
        print("All checks passed ✓")
    else:
        print("Some checks FAILED ✗")
        sys.exit(1)
