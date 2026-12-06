#!/usr/bin/env python3
"""Check slot filters against data/latest.json. No network."""

from __future__ import annotations

import importlib.util
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "mcp"))

import slots  # noqa: E402


def load_build():
    spec = importlib.util.spec_from_file_location("court_build", ROOT / "scripts" / "build.py")
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def main() -> None:
    build = load_build()
    data = build.load_data()
    venues = build.load_venues()
    document = build.public_document(data, venues)

    assert all("mrt" in slot for slot in document["badminton"] + document["tennis"])
    assert build.resolve_mrt("Qifa Primary School Hall", venues) == "Clementi"
    assert build.resolve_mrt("Senja-Cashew Tennis Centre", venues) == "Bukit Panjang"
    assert build.resolve_mrt("Jurong Town Tennis", venues) == "Chinese Garden"
    assert build.resolve_mrt("Jurong West Tennis Centre", venues) == "Pioneer"
    assert build.resolve_mrt("Burghley", venues) == "Serangoon"
    try:
        build.resolve_mrt("Hall 2", {"Hall": "Alpha", "hall": "Beta"})
    except SystemExit as exc:
        assert exc.code == 2
    else:
        raise AssertionError("ambiguous stations should fail")
    try:
        build.resolve_mrt("Nowhere Hall", venues)
    except SystemExit as exc:
        assert exc.code == 2
    else:
        raise AssertionError("unknown venue should fail")

    supplied = dict(data["badminton"][0])
    supplied["mrt"] = "Labrador Park"
    assert build.enrich_slot(supplied, venues)["mrt"] == "Labrador Park"

    clementi = slots.select_slots(document, sport="badminton", mrt="clementi")
    assert clementi
    assert {slot["venue"] for slot in clementi} == {"Qifa Primary School Hall"}
    assert {slot["mrt"] for slot in clementi} == {"Clementi"}

    saturday = slots.select_slots(document, sport="badminton", date="2026-12-12")
    assert len(saturday) == 1
    assert saturday[0]["weekday"] == "Sat"
    assert saturday[0]["time"] == "3pm-6pm"
    assert saturday[0]["courts"] == "2 then 1"
    assert saturday[0]["rate"] == "peak"
    assert saturday[0]["book_url"].startswith("https://activesg.gov.sg/")

    evening = slots.select_slots(document, sport="badminton", start_after="18:00")
    assert [slot["time"] for slot in evening] == ["6pm-9pm", "6pm-9pm"]
    from_one = slots.select_slots(document, sport="badminton", start_after="13:00", date="2026-12-13")
    assert all(slot["weekday"] == "Sun" for slot in from_one)
    assert "12pm-3pm" not in [slot["time"] for slot in from_one]
    assert "1pm-3pm" in [slot["time"] for slot in from_one]

    assert len(slots.select_slots(document, sport="badminton")) == len(document["badminton"])
    assert slots.list_mrt_stations(document, "badminton") == [
        "Bukit Batok",
        "Clementi",
        "Jurong East",
    ]
    assert slots.list_mrt_stations(document, "tennis") == [
        "Bukit Panjang",
        "Chinese Garden",
        "Choa Chu Kang",
        "Pioneer",
        "Serangoon",
    ]
    checked = slots.last_checked(document)
    assert checked["checked_at"] == "2026-12-06T12:20:00+08:00"
    assert checked["label"] == "6 Dec, 12:20pm SGT"
    assert checked["label"] == build.format_checked(document["checked_at"]) + " SGT"

    later = dict(document)
    later["checked_at"] = "2026-12-07T09:05:00+08:00"
    assert build.availability_hash(document) == build.availability_hash(later)
    shifted = dict(document)
    shifted["badminton"] = []
    assert build.availability_hash(document) != build.availability_hash(shifted)

    try:
        slots.select_slots(document, sport="squash")
        raise AssertionError("unknown sport should fail")
    except ValueError:
        pass

    check_server()
    print("ok")


def check_server() -> None:
    try:
        import server as mcp_server
    except ImportError as exc:
        print(f"skip MCP server check: {exc}")
        return
    import asyncio

    tools = asyncio.run(mcp_server.server.list_tools())
    names = sorted(tool.name for tool in tools)
    assert names == ["get_weekend_slots", "last_checked", "list_mrt_stations"]
    for tool in tools:
        assert tool.annotations is not None
        assert tool.annotations.read_only_hint is True
    previous = os.environ.get("SLOTS_URL")
    try:
        os.environ["SLOTS_URL"] = "file:///etc/passwd"
        try:
            mcp_server.slots_url()
        except ValueError:
            pass
        else:
            raise AssertionError("file URL should be rejected")
        os.environ["SLOTS_URL"] = "https://user:pass@example.com/slots.json"
        try:
            mcp_server.slots_url()
        except ValueError:
            pass
        else:
            raise AssertionError("URL credentials should be rejected")
        os.environ["SLOTS_URL"] = mcp_server.DEFAULT_SLOTS_URL
        assert mcp_server.slots_url() == mcp_server.DEFAULT_SLOTS_URL
    finally:
        if previous is None:
            os.environ.pop("SLOTS_URL", None)
        else:
            os.environ["SLOTS_URL"] = previous


if __name__ == "__main__":
    main()
