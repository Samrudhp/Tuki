"""
mcp_registry.py — Generic MCP multi-server registry.

Responsibilities
----------------
* Load and env-interpolate config/mcp_servers.json
* Connect to every enabled server (stdio or streamable-http)
* Discover tools via list_tools(), apply denylist filtering
* Flatten all tools into a single LangChain-compatible schema list
* Route and execute tool calls by prefixed name
* Gracefully tolerate per-server connection failures
* Shut down all sessions cleanly

The ONLY place transport-type branching exists is inside _open_session(),
which is a legitimate structural difference (stdio vs HTTP), not business logic.
Everywhere else the code works on the abstract RegistryState / ServerEntry types.
"""

from __future__ import annotations

import json
import logging
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from mcp import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client
from mcp.client.streamable_http import streamablehttp_client

from src.tool_policy import filter_tools, is_denylisted

logger = logging.getLogger(__name__)


# ── Data types ────────────────────────────────────────────────────────────────

@dataclass
class ServerEntry:
    """Holds everything we know about one connected MCP server."""
    name: str
    config: dict                  # raw config dict for this server
    session: ClientSession        # live MCP session
    tools: list                   # mcp.types.Tool objects (already filtered)
    # Context manager exit stack reference (held by RegistryState)


@dataclass
class RegistryState:
    """Aggregated state of all successfully connected servers."""
    servers: list[ServerEntry] = field(default_factory=list)
    # exit_stacks holds the async context managers so we can close them
    _exit_stacks: list[Any] = field(default_factory=list, repr=False)


# ── Config loading ────────────────────────────────────────────────────────────

_ENV_VAR_RE = re.compile(r"\$\{([^}]+)\}")


def _interpolate(value: str) -> str:
    """Replace ${VAR_NAME} placeholders with values from the environment."""
    def replacer(m: re.Match) -> str:
        var = m.group(1)
        resolved = os.environ.get(var, "")
        if not resolved:
            logger.warning("Config references env var '%s' which is not set.", var)
        return resolved

    return _ENV_VAR_RE.sub(replacer, value)


def _interpolate_dict(d: Any) -> Any:
    """Recursively interpolate env vars in a nested dict/list/str structure."""
    if isinstance(d, str):
        return _interpolate(d)
    if isinstance(d, dict):
        return {k: _interpolate_dict(v) for k, v in d.items()}
    if isinstance(d, list):
        return [_interpolate_dict(item) for item in d]
    return d


async def load_config(path: str | Path = "config/mcp_servers.json") -> dict:
    """
    Load the server registry JSON file and interpolate ${ENV_VAR} references.

    Returns the fully-resolved config dict.
    """
    config_path = Path(path)
    if not config_path.exists():
        raise FileNotFoundError(f"MCP config not found: {config_path.resolve()}")

    with config_path.open() as f:
        raw = json.load(f)

    resolved = _interpolate_dict(raw)
    logger.debug("Loaded config from %s: %d server(s) defined", config_path, len(resolved.get("servers", [])))
    return resolved


# ── Swiggy OAuth token helpers ────────────────────────────────────────────────

def _load_bearer_token(token_file: str) -> str | None:
    """
    Read a cached Bearer token from a JSON file.

    Expected format: {"access_token": "...", "token_type": "Bearer"}
    Returns None if the file doesn't exist or is malformed.
    """
    p = Path(token_file)
    if not p.exists():
        return None
    try:
        data = json.loads(p.read_text())
        return data.get("access_token")
    except Exception as exc:
        logger.warning("Could not read token file %s: %s", token_file, exc)
        return None


def _save_bearer_token(token_file: str, access_token: str) -> None:
    """Persist a Bearer token to disk for re-use across runs."""
    p = Path(token_file)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({"access_token": access_token, "token_type": "Bearer"}, indent=2))
    logger.info("Saved token to %s", token_file)


async def _acquire_swiggy_token(server_config: dict) -> str | None:
    """
    Interactive phone+OTP OAuth flow for Swiggy MCP servers.

    ASSUMPTION (documented in README): Swiggy's auth endpoint follows:
      POST https://mcp.swiggy.com/auth/otp/send   {"phone": "..."}
      POST https://mcp.swiggy.com/auth/otp/verify  {"phone": "...", "otp": "..."}
    and returns {"access_token": "..."}.

    If the exact URLs differ per Swiggy's docs, update only this function
    and the token_file path in config/mcp_servers.json.  No other code changes.
    """
    import httpx  # local import — only needed for HTTP transport servers

    phone = os.environ.get("SWIGGY_PHONE", "").strip()
    if not phone:
        print(
            "\n[Swiggy Auth] SWIGGY_PHONE is not set in .env. "
            "Please enter your phone number (with country code, e.g. +919876543210):"
        )
        phone = input("  Phone: ").strip()

    base_url = server_config.get("url", "").rstrip("/")
    # Derive auth base from MCP URL:  https://mcp.swiggy.com/food/mcp → https://mcp.swiggy.com
    auth_base = "/".join(base_url.split("/")[:3])  # e.g. https://mcp.swiggy.com

    async with httpx.AsyncClient() as client:
        # Step 1 — request OTP
        print(f"\n[Swiggy Auth] Requesting OTP for {phone} ...")
        try:
            resp = await client.post(
                f"{auth_base}/auth/otp/send",
                json={"phone": phone},
                timeout=15,
            )
            resp.raise_for_status()
        except Exception as exc:
            logger.error("Failed to send OTP: %s", exc)
            print(f"  ✗ Could not send OTP: {exc}")
            return None

        # Step 2 — prompt user and verify
        otp = input("  Enter the OTP you received: ").strip()
        try:
            resp = await client.post(
                f"{auth_base}/auth/otp/verify",
                json={"phone": phone, "otp": otp},
                timeout=15,
            )
            resp.raise_for_status()
            data = resp.json()
            token = data.get("access_token")
            if not token:
                logger.error("OTP verify response missing access_token: %s", data)
                return None
            return token
        except Exception as exc:
            logger.error("OTP verification failed: %s", exc)
            print(f"  ✗ OTP verification failed: {exc}")
            return None


# ── Session opening ────────────────────────────────────────────────────────────

async def _open_session(
    server_config: dict,
    exit_stacks: list,
) -> ClientSession | None:
    """
    Open a ClientSession for one server based on its transport type.

    This is the ONLY function that branches on transport type — a legitimate
    structural difference.  All business logic lives elsewhere.

    Returns None (and logs a warning) if the connection fails, so the caller
    can skip this server without crashing the whole registry.
    """
    transport = server_config.get("transport", "stdio")
    name = server_config.get("name", "unknown")

    try:
        if transport == "stdio":
            return await _open_stdio_session(server_config, exit_stacks)
        elif transport in ("streamable-http", "sse"):
            return await _open_http_session(server_config, exit_stacks)
        else:
            logger.error("Unknown transport '%s' for server '%s'", transport, name)
            return None
    except Exception as exc:
        logger.error("Failed to connect to server '%s': %s", name, exc, exc_info=True)
        return None


async def _open_stdio_session(server_config: dict, exit_stacks: list) -> ClientSession:
    """Open a stdio-transport MCP session."""
    command = server_config["command"]
    args = server_config.get("args", [])
    # Merge current env with server-specific overrides
    env = {**os.environ, **server_config.get("env", {})}

    params = StdioServerParameters(command=command, args=args, env=env)
    # stdio_client is an async context manager that yields (read, write) streams
    cm = stdio_client(params)
    read, write = await cm.__aenter__()
    exit_stacks.append(cm)

    session = ClientSession(read, write)
    session_cm = session  # ClientSession itself is an async context manager
    await session_cm.__aenter__()
    exit_stacks.append(session_cm)

    await session.initialize()
    return session


async def _open_http_session(server_config: dict, exit_stacks: list) -> ClientSession:
    """Open a streamable-http MCP session, handling Bearer token auth."""
    url = server_config.get("url", "")
    if not url:
        raise ValueError(f"Server '{server_config.get('name')}' is missing 'url' in config.")

    # Resolve Bearer token
    headers: dict[str, str] = {}
    if server_config.get("auth") == "oauth_token_file":
        token_file = server_config.get("token_file", "")
        token = _load_bearer_token(token_file) if token_file else None

        if not token:
            print(
                f"\n[{server_config['name']}] No cached token found at '{token_file}'."
                " Starting interactive auth..."
            )
            token = await _acquire_swiggy_token(server_config)
            if token and token_file:
                _save_bearer_token(token_file, token)

        if token:
            headers["Authorization"] = f"Bearer {token}"
        else:
            raise RuntimeError(
                f"Could not obtain auth token for server '{server_config.get('name')}'."
            )

    cm = streamablehttp_client(url, headers=headers)
    read, write, _ = await cm.__aenter__()
    exit_stacks.append(cm)

    session = ClientSession(read, write)
    await session.__aenter__()
    exit_stacks.append(session)

    await session.initialize()
    return session


# ── Registry construction ─────────────────────────────────────────────────────

async def connect_all(config: dict) -> RegistryState:
    """
    Connect to all enabled servers in the config and discover their tools.

    Per-server failures are caught and logged; they do NOT abort the startup.
    Returns a RegistryState with only the successfully connected servers.
    """
    state = RegistryState()

    for srv_cfg in config.get("servers", []):
        name = srv_cfg.get("name", "?")

        if not srv_cfg.get("enabled", True):
            logger.info("Server '%s' is disabled — skipping.", name)
            print(f"  ⊘  {name}: disabled in config")
            continue

        print(f"  ⟳  Connecting to '{name}' ({srv_cfg.get('transport', 'stdio')}) ...", end=" ", flush=True)

        session = await _open_session(srv_cfg, state._exit_stacks)
        if session is None:
            print("FAILED ✗")
            continue

        try:
            result = await session.list_tools()
            raw_tools = result.tools
        except Exception as exc:
            logger.error("list_tools() failed for '%s': %s", name, exc)
            print(f"CONNECTED but list_tools failed ✗ ({exc})")
            continue

        allowed_tools = filter_tools(srv_cfg, raw_tools)
        entry = ServerEntry(name=name, config=srv_cfg, session=session, tools=allowed_tools)
        state.servers.append(entry)

        blocked = len(raw_tools) - len(allowed_tools)
        blocked_note = f", {blocked} hidden by denylist" if blocked else ""
        print(f"OK ✓  ({len(allowed_tools)} tools available{blocked_note})")
        for t in allowed_tools:
            logger.debug("    • %s__%s", name, t.name)

    return state


# ── Tool schema for LangChain / Groq function-calling ────────────────────────

def get_llm_tool_schema(registry_state: RegistryState) -> list[dict]:
    """
    Flatten all servers' tools into one list of dicts compatible with
    LangChain's tool-calling interface.

    Tool names are prefixed as  <server_name>__<tool_name>  to:
      - avoid collisions between servers
      - make server routing unambiguous when calling back
    """
    schemas = []
    for entry in registry_state.servers:
        for tool in entry.tools:
            # mcp.types.Tool has: name, description, inputSchema (JSON Schema dict)
            prefixed_name = f"{entry.name}__{tool.name}"
            schema: dict = {
                "name": prefixed_name,
                "description": (
                    f"[{entry.name}] {tool.description or ''}"
                ).strip(),
                "parameters": tool.inputSchema or {"type": "object", "properties": {}},
            }
            schemas.append(schema)
    return schemas


# ── Tool execution ────────────────────────────────────────────────────────────

async def call_tool(
    registry_state: RegistryState,
    prefixed_tool_name: str,
    arguments: dict,
) -> Any:
    """
    Execute a tool by its prefixed name (e.g. 'calendar__list-events').

    Safety gates (both checked before invoking):
      1. Tool must be known in the registry (not just LLM hallucination).
      2. Tool must pass is_denylisted() — final hard block.

    Returns the raw tool result content.
    Raises ValueError for unknown/denylisted tools.
    """
    # Parse prefix
    parts = prefixed_tool_name.split("__", 1)
    if len(parts) != 2:
        raise ValueError(
            f"Invalid prefixed tool name '{prefixed_tool_name}'. "
            "Expected format: <server_name>__<tool_name>"
        )
    server_name, tool_name = parts

    # Find the server entry
    entry = next((e for e in registry_state.servers if e.name == server_name), None)
    if entry is None:
        raise ValueError(
            f"Server '{server_name}' is not connected. "
            f"Known servers: {[e.name for e in registry_state.servers]}"
        )

    # Final denylist check — belt-and-suspenders even if the LLM somehow
    # bypassed the hidden-tool filtering
    if is_denylisted(entry.config, tool_name):
        raise ValueError(
            f"Tool '{tool_name}' on server '{server_name}' is on the denylist "
            "and cannot be invoked. This agent is recommend-only."
        )

    # Verify the tool actually exists in our discovered list
    known_names = {t.name for t in entry.tools}
    if tool_name not in known_names:
        raise ValueError(
            f"Tool '{tool_name}' not found on server '{server_name}'. "
            f"Available: {sorted(known_names)}"
        )

    logger.info("Calling tool: %s (args=%s)", prefixed_tool_name, list(arguments.keys()))
    result = await entry.session.call_tool(tool_name, arguments=arguments)
    return result.content


# ── Shutdown ──────────────────────────────────────────────────────────────────

async def close_all(registry_state: RegistryState) -> None:
    """
    Gracefully close all MCP sessions and transports in reverse order.
    Errors during cleanup are logged but not re-raised.
    """
    for cm in reversed(registry_state._exit_stacks):
        try:
            await cm.__aexit__(None, None, None)
        except Exception as exc:
            logger.debug("Error during session cleanup: %s", exc)
    registry_state._exit_stacks.clear()
    registry_state.servers.clear()
    logger.info("All MCP sessions closed.")
