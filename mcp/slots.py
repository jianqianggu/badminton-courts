"""Filter published weekend court slots. Python standard library only."""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from typing import TypedDict

SGT = timezone(timedelta(hours=8))
WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
MONTHS = (
    "Jan",
    "Feb",
    "Mar",
    "Apr",
    "May",
    "Jun",
    "Jul",
    "Aug",
    "Sep",
    "Oct",
    "Nov",
    "Dec",
)
SPORTS = ("badminton", "tennis")


class PublicSlot(TypedDict):
    venue: str
    area: str
    mrt: str
    date: str
    weekday: str
    time: str
    courts: str
    rate: str
    book_url: str


def _normalize_sport(sport: str) -> str:
    if not isinstance(sport, str):
        raise ValueError("sport must be badminton, tennis, or all")
    key = sport.strip().casefold()
    if key not in {"badminton", "tennis", "all"}:
        raise ValueError("sport must be badminton, tennis, or all")
    return key


def _minutes(value: str, label: str) -> int:
    text = value.strip()
    if not re.fullmatch(r"\d{1,2}:\d{2}", text):
        raise ValueError(f"{label} must be HH:MM, for example 13:00")
    hour_text, minute_text = text.split(":")
    hour, minute = int(hour_text), int(minute_text)
    if hour > 23 or minute > 59:
        raise ValueError(f"{label} must be HH:MM, for example 13:00")
    return hour * 60 + minute


def _clock(hour: int, minute: int, *, always_minutes: bool) -> str:
    suffix = "am" if hour < 12 else "pm"
    hour12 = hour % 12 or 12
    if minute == 0 and not always_minutes:
        return f"{hour12}{suffix}"
    return f"{hour12}:{minute:02d}{suffix}"


def _time_range(start: str, end: str) -> str:
    start_h, start_m = divmod(_minutes(start, "start"), 60)
    end_h, end_m = divmod(_minutes(end, "end"), 60)
    return f"{_clock(start_h, start_m, always_minutes=False)}-{_clock(end_h, end_m, always_minutes=False)}"


def _weekday(iso_date: str) -> str:
    try:
        day = datetime.strptime(iso_date, "%Y-%m-%d").date()
    except ValueError as exc:
        raise ValueError(f"bad date {iso_date!r}") from exc
    return WEEKDAYS[day.weekday()]


def _format_checked(value: str) -> str:
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        stamp = datetime.fromisoformat(text)
    except ValueError as exc:
        raise ValueError(f"bad checked_at {value!r}") from exc
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=SGT)
    else:
        stamp = stamp.astimezone(SGT)
    clock = _clock(stamp.hour, stamp.minute, always_minutes=True)
    return f"{stamp.day} {MONTHS[stamp.month - 1]}, {clock}"


def _sport_rows(document: dict, sport: str) -> list[dict]:
    key = _normalize_sport(sport)
    names = SPORTS if key == "all" else (key,)
    rows: list[dict] = []
    for name in names:
        slots = document.get(name)
        if not isinstance(slots, list):
            raise ValueError(f"slots are missing a {name} list")
        for slot in slots:
            if not isinstance(slot, dict):
                raise ValueError(f"{name} contains a slot that is not an object")
            rows.append(slot)
    return rows


def _blank(value: str | None) -> bool:
    return value is None or not str(value).strip()


def _project(slot: dict) -> PublicSlot:
    try:
        return {
            "venue": slot["venue"],
            "area": slot["area"],
            "mrt": slot["mrt"],
            "date": slot["date"],
            "weekday": _weekday(slot["date"]),
            "time": _time_range(slot["start"], slot["end"]),
            "courts": slot.get("courts") or "",
            "rate": slot["rate"],
            "book_url": slot["book_url"],
        }
    except KeyError as exc:
        raise ValueError(f"slot is missing {exc.args[0]}") from exc


def select_slots(
    document: dict,
    *,
    sport: str = "badminton",
    mrt: str | None = None,
    start_after: str | None = None,
    date: str | None = None,
) -> list[PublicSlot]:
    """Slots starting at or after start_after. None means no cutoff.

    start_after is 24-hour HH:MM. 13:00 keeps 1pm slots and later.
    """
    rows = _sport_rows(document, sport)
    if not _blank(mrt):
        wanted = str(mrt).strip().casefold()
        rows = [slot for slot in rows if str(slot.get("mrt", "")).strip().casefold() == wanted]
    if not _blank(date):
        wanted_date = str(date).strip()
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", wanted_date):
            raise ValueError("date must be YYYY-MM-DD")
        _weekday(wanted_date)
        rows = [slot for slot in rows if slot.get("date") == wanted_date]
    if not _blank(start_after):
        cutoff = _minutes(str(start_after), "start_after")
        rows = [slot for slot in rows if _minutes(str(slot.get("start", "")), "start") >= cutoff]
    rows.sort(key=lambda slot: (str(slot.get("date")), str(slot.get("start")), str(slot.get("venue")).casefold()))
    return [_project(slot) for slot in rows]


def list_mrt_stations(document: dict, sport: str = "badminton") -> list[str]:
    found: list[str] = []
    seen: set[str] = set()
    for slot in _sport_rows(document, sport):
        station = str(slot.get("mrt", "")).strip()
        if not station:
            continue
        key = station.casefold()
        if key in seen:
            continue
        seen.add(key)
        found.append(station)
    found.sort(key=str.casefold)
    return found


def last_checked(document: dict) -> dict[str, str]:
    raw = document.get("checked_at")
    if not isinstance(raw, str) or not raw.strip():
        raise ValueError("slots.json has no checked_at")
    return {"checked_at": raw.strip(), "label": _format_checked(raw) + " SGT"}
