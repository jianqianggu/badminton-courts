#!/usr/bin/env python3
"""Read-only MCP server for public weekend court slots.

Speaks MCP over stdio. Fetches the published slots.json and never sends
cookies, tokens, or login details. Set SLOTS_URL to use a different http(s)
address; the default is the GitHub Pages file.

The official Python SDK calls this high-level server MCPServer. In mcp 1.x
the same class was named FastMCP.
"""

from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit

from mcp.server.mcpserver import MCPServer
from mcp_types import ToolAnnotations

sys.path.insert(0, str(Path(__file__).resolve().parent))
import slots  # noqa: E402

DEFAULT_SLOTS_URL = "https://jianqianggu.github.io/badminton-courts/slots.json"
MAX_BYTES = 2_000_000
READ_ONLY = ToolAnnotations(read_only_hint=True, open_world_hint=True)

server = MCPServer(
    name="badminton-courts",
    title="ActiveSG Badminton Crawler",
    instructions=(
        "Read-only public weekend badminton and tennis availability in Singapore. "
        "Results come from the published slots.json. "
        "Do not request or repeat account names, cookies, or login details."
    ),
)


def slots_url() -> str:
    url = os.environ.get("SLOTS_URL", DEFAULT_SLOTS_URL).strip() or DEFAULT_SLOTS_URL
    parts = urlsplit(url)
    if parts.scheme not in {"http", "https"} or not parts.netloc:
        raise ValueError("SLOTS_URL must be an http(s) URL")
    if parts.username or parts.password:
        raise ValueError("SLOTS_URL must not include login details")
    return url


def fetch_document() -> dict:
    request = urllib.request.Request(
        slots_url(),
        headers={
            "Accept": "application/json",
            "User-Agent": "badminton-courts-mcp/1.0",
        },
        method="GET",
    )
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            status = getattr(response, "status", 200)
            if status >= 400:
                raise RuntimeError(f"slots.json returned HTTP {status}")
            payload = response.read(MAX_BYTES + 1)
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"slots.json returned HTTP {exc.code}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError("Could not fetch slots.json") from exc
    if len(payload) > MAX_BYTES:
        raise RuntimeError("slots.json is too large")
    try:
        document = json.loads(payload.decode("utf-8"))
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise RuntimeError("slots.json is not UTF-8 JSON") from exc
    if not isinstance(document, dict):
        raise RuntimeError("slots.json must be a JSON object")
    return document


@server.tool(annotations=READ_ONLY)
def get_weekend_slots(
    sport: str = "badminton",
    mrt: str | None = None,
    start_after: str | None = None,
    date: str | None = None,
) -> list[dict]:
    """Return open weekend slots.

    sport is badminton (default), tennis, or all.
    mrt is the nearest station, for example Clementi. Omit it for every station.
    start_after is 24-hour HH:MM. 13:00 keeps slots that start at 1pm or later.
    Omit start_after for every time. date is YYYY-MM-DD; omit it for the whole weekend.
    """
    return slots.select_slots(
        fetch_document(),
        sport=sport,
        mrt=mrt,
        start_after=start_after,
        date=date,
    )


@server.tool(annotations=READ_ONLY)
def list_mrt_stations(sport: str = "badminton") -> list[str]:
    """List nearest MRT stations that currently have slots for one sport."""
    return slots.list_mrt_stations(fetch_document(), sport)


@server.tool(annotations=READ_ONLY)
def last_checked() -> dict:
    """Return when the published availability was last checked, in Singapore time."""
    return slots.last_checked(fetch_document())


if __name__ == "__main__":
    server.run(transport="stdio")
