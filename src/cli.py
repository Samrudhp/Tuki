"""
cli.py — Evening Concierge REPL entrypoint.

Startup sequence:
  1. Load .env
  2. Load and interpolate config/mcp_servers.json
  3. Connect to all enabled MCP servers (failures are non-fatal)
  4. Compile the LangGraph agent
  5. Enter REPL loop

Type 'quit' or 'exit' (or press Ctrl+C) to exit cleanly.
"""

from __future__ import annotations

import asyncio
import logging
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

# Load .env before any other src imports so env vars are available at import time
load_dotenv()

from src.mcp_registry import close_all, connect_all, load_config
from src.agent_graph import build_graph

# ── Logging setup ─────────────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.WARNING,          # Keep console clean; set DEBUG via LOG_LEVEL env var
    format="%(levelname)s [%(name)s] %(message)s",
)
_log_level = os.environ.get("LOG_LEVEL", "WARNING").upper()
logging.getLogger().setLevel(_log_level)
logger = logging.getLogger(__name__)

# Silence overly verbose third-party loggers unless user wants DEBUG
for _noisy in ("httpx", "httpcore", "mcp", "asyncio"):
    logging.getLogger(_noisy).setLevel(logging.WARNING)


# ── Banner ────────────────────────────────────────────────────────────────────

BANNER = r"""
  ╔══════════════════════════════════════════════════╗
  ║        🌆  Evening Concierge  🌆                 ║
  ║   Powered by Groq · LangGraph · MCP              ║
  ╚══════════════════════════════════════════════════╝
  Type your question (e.g. "what should I do tonight?")
  Type 'quit' or 'exit' to leave.
"""


# ── Helpers ───────────────────────────────────────────────────────────────────

def _ask_city() -> str:
    default = os.environ.get("DEFAULT_CITY", "")
    if default:
        return default
    city = input("  Which city are you in? (for weather lookup): ").strip()
    return city or "Mumbai"


# ── Main async loop ───────────────────────────────────────────────────────────

async def run() -> None:
    print(BANNER)

    # ── Config & connections ──────────────────────────────────────────────────
    config_path = Path("config/mcp_servers.json")
    print(f"Loading MCP server config from {config_path} ...\n")
    try:
        config = await load_config(config_path)
    except FileNotFoundError as exc:
        print(f"\n✗  {exc}")
        print("   Make sure you're running from the project root (evening-concierge/).")
        sys.exit(1)

    print("Connecting to MCP servers:\n")
    registry = await connect_all(config)

    connected = len(registry.servers)
    total = sum(1 for s in config.get("servers", []) if s.get("enabled", True))

    if connected == 0:
        print(
            "\n⚠  No MCP servers connected. The agent will run in LLM-only mode "
            "(no real-time calendar, weather, or food data)."
        )
    else:
        print(f"\n✓  {connected}/{total} server(s) online.\n")

    # ── Compile graph ─────────────────────────────────────────────────────────
    print("Compiling LangGraph agent ...", end=" ", flush=True)
    try:
        graph = build_graph(registry)
        print("done ✓\n")
    except Exception as exc:
        print(f"\n✗  Failed to build graph: {exc}")
        await close_all(registry)
        sys.exit(1)

    # ── Ask city once ─────────────────────────────────────────────────────────
    city = _ask_city()
    print(f"\n  City set to: {city}\n")

    # ── REPL ──────────────────────────────────────────────────────────────────
    print("Ready! Ask me what you should do this evening.\n")
    try:
        while True:
            try:
                query = input("You: ").strip()
            except EOFError:
                break

            if not query:
                continue

            if query.lower() in ("quit", "exit", "q", "bye"):
                print("\nGoodnight! 🌙")
                break

            # Handle special commands
            if query.lower() == "tools":
                _print_available_tools(registry)
                continue

            if query.lower().startswith("city "):
                city = query[5:].strip()
                print(f"  City updated to: {city}\n")
                continue

            # Run the graph
            print("\n  ⟳  Thinking ...\n")
            initial_state = {
                "user_query": query,
                "city": city,
            }
            try:
                result = await graph.ainvoke(initial_state)
                recommendation = result.get("final_recommendation", "[No recommendation generated]")
                decision = result.get("decision", "?")
                print(f"  [{decision.upper()}]\n")
                print(f"  {recommendation}\n")
            except Exception as exc:
                logger.error("Graph execution error: %s", exc, exc_info=True)
                print(f"\n  ✗  Something went wrong: {exc}\n")

            print()  # blank line for readability

    except KeyboardInterrupt:
        print("\n\nInterrupted. Shutting down...")

    finally:
        print("Closing MCP sessions ...", end=" ", flush=True)
        await close_all(registry)
        print("done.")


def _print_available_tools(registry) -> None:
    """Debug helper: print all available (non-denylisted) tools."""
    if not registry.servers:
        print("  (no servers connected)\n")
        return
    print("\n  Available tools:\n")
    for entry in registry.servers:
        print(f"    [{entry.name}]")
        for tool in entry.tools:
            print(f"      • {entry.name}__{tool.name}")
    print()


# ── Sync entrypoint ───────────────────────────────────────────────────────────

def main() -> None:
    asyncio.run(run())


if __name__ == "__main__":
    main()
