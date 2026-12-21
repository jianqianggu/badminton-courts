#!/usr/bin/env python3
"""Build the weekend-courts page from data/latest.json.

Python 3 standard library only. Output is deterministic: the same
availability data always produces the same docs/index.html and
docs/slots.json, except for the visible "Last checked" line and the
checked_at field, which follow checked_at.

Nearest MRT stations come from data/venues.json when a slot has no mrt.
The page embeds a sha256 of that published availability with checked_at
removed, so a station change counts and a newer check time does not:

    python3 scripts/build.py
    python3 scripts/build.py --check-changed

--check-changed is read-only. It exits 0 when that hash differs from the
hash in docs/index.html (availability changed, or the page is missing).
It exits 1 when the hashes match, so a newer checked_at would only change
the timestamp. It exits 2 on usage or data errors.

Run --check-changed before rebuilding. A rebuild rewrites the hash, and
the check would then report no difference.
"""

from __future__ import annotations

import hashlib
import html
import json
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent.parent
DATA_PATH = ROOT / "data" / "latest.json"
VENUES_PATH = ROOT / "data" / "venues.json"
DOCS = ROOT / "docs"
INDEX_PATH = DOCS / "index.html"
SLOTS_PATH = DOCS / "slots.json"
NOJEKYLL_PATH = DOCS / ".nojekyll"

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
SPORTS = (("badminton", "Badminton"), ("tennis", "Tennis"))
SLOT_FIELDS = (
    "system",
    "venue",
    "area",
    "date",
    "start",
    "end",
    "courts",
    "rate",
    "book_url",
)
SENSITIVE_KEY = re.compile(
    r"cookie|session|token|password|passwd|secret|authorization|"
    r"credential|api[_-]?key|account",
    re.IGNORECASE,
)
HASH_RE = re.compile(r"<!-- availability-sha256:([0-9a-f]{64}) -->")
TIME_RE = re.compile(r"^(?:[01]\d|2[0-3]):[0-5]\d$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

CSS = """
:root { color-scheme: light; }
* { box-sizing: border-box; }
html { -webkit-text-size-adjust: 100%; text-size-adjust: 100%; }
body {
  margin: 0;
  background: #f3f1ec;
  color: #1b1915;
  font-family: system-ui, -apple-system, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
  font-size: 18px;
  line-height: 1.4;
  padding-left: env(safe-area-inset-left);
  padding-right: env(safe-area-inset-right);
}
main {
  max-width: 640px;
  margin: 0 auto;
  padding: 16px 16px calc(32px + env(safe-area-inset-bottom));
}
h1, h2, h3, p { overflow-wrap: break-word; }
h1 {
  margin: 14px 0 4px;
  font-size: 1.7rem;
  line-height: 1.15;
  letter-spacing: -0.02em;
}
h2 {
  margin: 0 0 10px;
  font-size: 1.45rem;
  line-height: 1.2;
}
h3 {
  margin: 16px 0 8px;
  font-size: 1.12rem;
  line-height: 1.3;
}
.checked {
  margin: 0;
  padding: 14px 16px;
  background: #e5f3eb;
  color: #0c291c;
  border: 2px solid #1d6b45;
  border-radius: 14px;
  font-size: 1.35rem;
  font-weight: 700;
  line-height: 1.25;
}
.when, .source { margin: 0; color: #2f2a24; }
.when { margin-top: 2px; font-size: 1.08rem; font-weight: 700; }
.source { margin-top: 10px; font-size: 1rem; white-space: pre-wrap; }
.note {
  margin: 12px 0 0;
  padding: 12px 14px;
  background: #fff8e6;
  color: #2a2416;
  border: 1px solid #e2c98a;
  border-radius: 12px;
  white-space: pre-wrap;
}
.jumps { display: flex; gap: 8px; margin: 16px 0 8px; }
.jumps a {
  flex: 1 1 0;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-height: 48px;
  padding: 10px 12px;
  background: #fff;
  color: #0d3d28;
  border: 1px solid #cfc8bc;
  border-radius: 12px;
  font-weight: 700;
  text-decoration: none;
}
.sport { margin-top: 22px; padding-top: 4px; }
.sport + .sport { border-top: 2px solid #ddd6ca; padding-top: 18px; }
.slot {
  margin: 0 0 10px;
  padding: 12px 14px;
  background: #fff;
  border: 1px solid #ddd6ca;
  border-radius: 14px;
}
.topline {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px 12px;
}
.place { flex: 1 1 12rem; min-width: 0; }
.venue { margin: 0; font-size: 1.16rem; font-weight: 700; line-height: 1.25; }
.area { margin: 2px 0 0; color: #2f2a24; }
.mrt { margin: 2px 0 0; font-weight: 700; }
.filters {
  margin: 16px 0 4px;
  padding: 12px;
  background: #fff;
  border: 1px solid #ddd6ca;
  border-radius: 14px;
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.noscript { margin: 0; color: #2f2a24; }
.field { display: flex; flex-direction: column; gap: 4px; font-weight: 700; }
.field span { font-size: 0.98rem; }
select, .clear { font: inherit; color: #1b1915; }
select {
  min-height: 48px;
  width: 100%;
  background: #fff;
  border: 1px solid #8a8175;
  border-radius: 12px;
  padding: 8px 12px;
}
.toggle { display: flex; flex-wrap: wrap; gap: 8px; }
.toggle label {
  flex: 1 1 100%;
  min-height: 48px;
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  padding: 8px 10px;
  background: #fff;
  color: #0d3d28;
  border: 1px solid #8a8175;
  border-radius: 12px;
  font-weight: 700;
}
.toggle input { width: 1.15rem; height: 1.15rem; accent-color: #0b5a36; }
.toggle label:has(input:checked) {
  background: #0b5a36;
  color: #fff;
  border-color: #0b5a36;
}
.toggle label:focus-within, select:focus-visible, .clear:focus-visible {
  outline: 3px solid #0b5a36;
  outline-offset: 2px;
}
.clear {
  width: 100%;
  min-height: 48px;
  font-weight: 700;
  color: #0d3d28;
  background: #fff;
  border: 2px solid #0b5a36;
  border-radius: 12px;
}
.data-link { margin: 22px 0 0; }
.data-link a { color: #0d3d28; font-weight: 700; }
[hidden] { display: none !important; }
.book {
  flex: 0 0 auto;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-height: 48px;
  min-width: 84px;
  padding: 12px 18px;
  background: #0b5a36;
  color: #fff;
  border-radius: 12px;
  font-size: 1.05rem;
  font-weight: 700;
  text-decoration: none;
}
.book:visited { color: #fff; }
.book:hover { background: #094a2d; }
.book:active { background: #073c24; }
.meta { margin: 8px 0 0; font-size: 1.08rem; color: #1b1915; }
.meta strong { font-size: 1.16rem; }
.rate-peak { color: #6a2c0b; font-weight: 700; }
.rate-off { color: #08522e; font-weight: 700; }
.empty {
  margin: 0 0 10px;
  padding: 14px 16px;
  background: #fff;
  color: #2f2a24;
  border: 1px dashed #c8c0b2;
  border-radius: 14px;
}
a:focus-visible, .book:focus-visible {
  outline: 3px solid #0b5a36;
  outline-offset: 2px;
}
"""

SCRIPT = r"""
(function () {
  var mrt = document.getElementById("mrt");
  var from = document.getElementById("from");
  var clearBtn = document.getElementById("clear");
  var sports = document.querySelectorAll('input[name="sport"]');
  if (!mrt || !from || !clearBtn) return;

  function sportValue() {
    var chosen = "all";
    for (var i = 0; i < sports.length; i++) {
      if (sports[i].checked) chosen = sports[i].value;
    }
    return chosen;
  }

  function apply() {
    var station = mrt.value;
    var earliest = from.value;
    var sport = sportValue();
    var sections = document.querySelectorAll(".sport");
    var days, day, slots, slot, visible, empty, i, j;
    for (i = 0; i < sections.length; i++) {
      sections[i].hidden = sport !== "all" && sections[i].id !== sport;
    }
    slots = document.querySelectorAll(".slot");
    for (i = 0; i < slots.length; i++) {
      slot = slots[i];
      slot.hidden = (sport !== "all" && slot.getAttribute("data-sport") !== sport)
        || (station && slot.getAttribute("data-mrt") !== station)
        || (earliest && slot.getAttribute("data-start") < earliest);
    }
    days = document.querySelectorAll(".day");
    for (i = 0; i < days.length; i++) {
      day = days[i];
      slots = day.querySelectorAll(".slot");
      if (!slots.length) continue;
      visible = false;
      for (j = 0; j < slots.length; j++) {
        if (!slots[j].hidden) visible = true;
      }
      empty = day.querySelector(".filter-empty");
      if (!visible) {
        if (!empty) {
          empty = document.createElement("p");
          empty.className = "empty filter-empty";
          empty.textContent = "No 2-hour afternoon blocks";
          day.appendChild(empty);
        }
        empty.hidden = false;
      } else if (empty) {
        empty.hidden = true;
      }
    }
  }

  function clearFilters() {
    mrt.value = "";
    from.value = "12:00";
    for (var i = 0; i < sports.length; i++) {
      sports[i].checked = sports[i].value === "all";
    }
    apply();
  }

  mrt.addEventListener("change", apply);
  from.addEventListener("change", apply);
  for (var n = 0; n < sports.length; n++) sports[n].addEventListener("change", apply);
  clearBtn.addEventListener("click", clearFilters);
  var jumps = document.querySelectorAll(".jumps a");
  for (n = 0; n < jumps.length; n++) {
    jumps[n].addEventListener("click", function () {
      var id = this.getAttribute("href").slice(1);
      var radio = document.querySelector('input[name="sport"][value="' + id + '"]');
      if (!radio) return;
      radio.checked = true;
      apply();
    });
  }
  apply();
})();
"""


def die(message: str) -> None:
    print(f"error: {message}", file=sys.stderr)
    raise SystemExit(2)


def availability_hash(data: dict) -> str:
    """Hash of the published availability with checked_at removed."""
    payload = {key: value for key, value in data.items() if key != "checked_at"}
    blob = json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def reject_sensitive(value: object, path: str = "$") -> None:
    if isinstance(value, dict):
        for key, child in value.items():
            if not isinstance(key, str) or SENSITIVE_KEY.search(key):
                die(f"refusing sensitive field {path}.{key}")
            reject_sensitive(child, f"{path}.{key}")
    elif isinstance(value, list):
        for index, child in enumerate(value):
            reject_sensitive(child, f"{path}[{index}]")


def parse_date(value: str, label: str):
    if not isinstance(value, str) or not DATE_RE.fullmatch(value):
        die(f"bad date in {label}: {value!r}")
    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except ValueError:
        die(f"bad date in {label}: {value!r}")


def format_day(value: str) -> str:
    day = parse_date(value, value)
    return f"{WEEKDAYS[day.weekday()]} {day.day} {MONTHS[day.month - 1]}"


def parse_hhmm(value: str, label: str) -> tuple[int, int]:
    if not isinstance(value, str) or not TIME_RE.fullmatch(value):
        die(f"bad time in {label}: {value!r}")
    hour, minute = value.split(":")
    return int(hour), int(minute)


def format_clock(hour: int, minute: int, *, always_minutes: bool) -> str:
    suffix = "am" if hour < 12 else "pm"
    hour12 = hour % 12 or 12
    if minute == 0 and not always_minutes:
        return f"{hour12}{suffix}"
    return f"{hour12}:{minute:02d}{suffix}"


def format_range(start: str, end: str) -> str:
    start_h, start_m = parse_hhmm(start, "start")
    end_h, end_m = parse_hhmm(end, "end")
    left = format_clock(start_h, start_m, always_minutes=False)
    right = format_clock(end_h, end_m, always_minutes=False)
    return f"{left}-{right}"


def format_checked(value: str) -> str:
    if not isinstance(value, str) or not value.strip():
        die("checked_at must be an ISO datetime")
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        stamp = datetime.fromisoformat(text)
    except ValueError:
        die(f"bad checked_at: {value!r}")
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=SGT)
    else:
        stamp = stamp.astimezone(SGT)
    clock = format_clock(stamp.hour, stamp.minute, always_minutes=True)
    return f"{stamp.day} {MONTHS[stamp.month - 1]}, {clock}"


def clean_book_url(value: str, label: str) -> str:
    if not isinstance(value, str):
        die(f"{label} must be a string")
    url = value.strip()
    parts = urlsplit(url)
    if parts.scheme not in {"http", "https"} or not parts.netloc:
        die(f"{label} must be an http(s) URL")
    if parts.username or parts.password:
        die(f"{label} must not include login details")
    if parts.query and SENSITIVE_KEY.search(parts.query):
        die(f"{label} contains a sensitive query parameter")
    return url


def require_text(slot: dict, key: str, label: str, *, allow_empty: bool = False) -> str:
    value = slot.get(key)
    if not isinstance(value, str):
        die(f"{label}.{key} must be a string")
    if not allow_empty and not value.strip():
        die(f"{label}.{key} is empty")
    return value.strip()


def validate(data: dict) -> None:
    if not isinstance(data, dict):
        die("latest.json must be a JSON object")
    reject_sensitive(data)
    format_checked(data.get("checked_at"))
    weekend = data.get("weekend")
    if not isinstance(weekend, list) or not weekend:
        die("weekend must be a non-empty list of dates")
    for index, day in enumerate(weekend):
        parse_date(day, f"weekend[{index}]")
    for key in ("onepa_note", "source_note"):
        if key in data and data[key] is not None and not isinstance(data[key], str):
            die(f"{key} must be a string")
    for sport, _title in SPORTS:
        slots = data.get(sport)
        if not isinstance(slots, list):
            die(f"{sport} must be a list")
        for index, slot in enumerate(slots):
            label = f"{sport}[{index}]"
            if not isinstance(slot, dict):
                die(f"{label} must be an object")
            for key in SLOT_FIELDS:
                if key not in slot:
                    die(f"{label} missing {key}")
            require_text(slot, "system", label)
            require_text(slot, "venue", label)
            require_text(slot, "area", label)
            require_text(slot, "rate", label)
            require_text(slot, "courts", label, allow_empty=True)
            if "mrt" in slot and not isinstance(slot["mrt"], str):
                die(f"{label}.mrt must be a string")
            parse_date(slot.get("date"), f"{label}.date")
            parse_hhmm(slot.get("start"), f"{label}.start")
            parse_hhmm(slot.get("end"), f"{label}.end")
            clean_book_url(slot.get("book_url"), f"{label}.book_url")


def load_data() -> dict:
    if not DATA_PATH.is_file():
        die(f"missing {DATA_PATH.relative_to(ROOT)}")
    try:
        data = json.loads(DATA_PATH.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        die(f"latest.json is not valid JSON ({exc})")
    except UnicodeError as exc:
        die(f"latest.json must be UTF-8 ({exc})")
    validate(data)
    return data


def load_venues() -> dict[str, str]:
    if not VENUES_PATH.is_file():
        die(f"missing {VENUES_PATH.relative_to(ROOT)}")
    try:
        raw = json.loads(VENUES_PATH.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        die(f"venues.json is not valid JSON ({exc})")
    except UnicodeError as exc:
        die(f"venues.json must be UTF-8 ({exc})")
    if not isinstance(raw, dict) or not raw:
        die("venues.json must map venue names to MRT stations")
    reject_sensitive(raw)
    lookup: dict[str, str] = {}
    seen: set[str] = set()
    for key, value in raw.items():
        if not isinstance(key, str) or not isinstance(value, str):
            die("venues.json entries must be strings")
        name = key.strip()
        station = value.strip()
        if not name or not station:
            die("venues.json has an empty venue or station")
        folded = name.casefold()
        if folded in seen:
            die(f"duplicate venue in venues.json: {name}")
        seen.add(folded)
        lookup[name] = station
    return lookup


def _prefix_at_boundary(key: str, venue: str) -> bool:
    if not venue.startswith(key):
        return False
    if len(venue) == len(key):
        return True
    return not venue[len(key)].isalnum()


def resolve_mrt(venue: str, venues: dict[str, str]) -> str:
    if venue in venues:
        return venues[venue]
    folded = venue.casefold()
    for key, station in venues.items():
        if key.casefold() == folded:
            return station
    matches: list[tuple[int, str]] = []
    for key, station in venues.items():
        if _prefix_at_boundary(key.casefold(), folded):
            matches.append((len(key), station))
    if not matches:
        die(f"no MRT station for venue {venue!r}; add it to data/venues.json")
    matches.sort(key=lambda item: item[0], reverse=True)
    best_len = matches[0][0]
    stations = {station for length, station in matches if length == best_len}
    if len(stations) != 1:
        die(f"ambiguous MRT station for venue {venue!r}")
    return next(iter(stations))


def enrich_slot(slot: dict, venues: dict[str, str]) -> dict:
    venue = slot["venue"].strip()
    supplied = slot.get("mrt")
    if isinstance(supplied, str) and supplied.strip():
        station = supplied.strip()
    else:
        station = resolve_mrt(venue, venues)
    return {
        "system": slot["system"].strip(),
        "venue": venue,
        "area": slot["area"].strip(),
        "mrt": station,
        "date": slot["date"],
        "start": slot["start"],
        "end": slot["end"],
        "courts": slot["courts"].strip(),
        "rate": slot["rate"].strip(),
        "book_url": clean_book_url(slot["book_url"], "book_url"),
    }


def public_document(data: dict, venues: dict[str, str]) -> dict:
    """Availability that the page and slots.json publish."""
    document: dict = {
        "checked_at": data["checked_at"],
        "weekend": list(data["weekend"]),
    }
    for key in ("source_note", "onepa_note"):
        value = data.get(key)
        if isinstance(value, str) and value.strip():
            document[key] = value
    weekend = set(data["weekend"])
    document["badminton"] = [
        enrich_slot(slot, venues) for slot in data["badminton"] if slot["date"] in weekend
    ]
    document["tennis"] = [
        enrich_slot(slot, venues) for slot in data["tennis"] if slot["date"] in weekend
    ]
    return document


def unique(items: list[str]) -> list[str]:
    seen: set[str] = set()
    ordered: list[str] = []
    for item in items:
        if item not in seen:
            seen.add(item)
            ordered.append(item)
    return ordered


def slot_sort_key(slot: dict) -> tuple:
    return (
        slot["start"],
        slot["end"],
        slot["venue"].strip().casefold(),
        slot["area"].strip().casefold(),
        slot["mrt"].strip().casefold(),
        slot["system"].strip().casefold(),
        slot["book_url"].strip(),
        slot["courts"].strip().casefold(),
        slot["rate"].strip().casefold(),
    )


def days_for(weekend: list[str], slots: list[dict]) -> list[str]:
    """Show only the weekend dates. Slots outside that list are not published."""
    del slots
    return unique(weekend)


def rate_html(rate: str) -> str:
    text = html.escape(rate.strip())
    if rate.strip() == "peak":
        kind = "peak"
    elif rate.strip() == "non-peak":
        kind = "off"
    else:
        kind = "other"
    return f'<span class="rate rate-{kind}">{text}</span>'


def meta_html(slot: dict) -> str:
    clock = html.escape(format_range(slot["start"], slot["end"]))
    parts = [f"<strong>{clock}</strong>", rate_html(slot["rate"])]
    courts = slot["courts"].strip()
    if courts:
        parts.insert(1, "Courts: " + html.escape(courts))
    return " · ".join(parts)


def render_slot(slot: dict, day_text: str, sport: str) -> str:
    venue = slot["venue"].strip()
    area = slot["area"].strip()
    station = slot["mrt"].strip()
    clock = format_range(slot["start"], slot["end"])
    href = html.escape(clean_book_url(slot["book_url"], "book_url"), quote=True)
    label = html.escape(f"Book {venue}, {station}, {day_text}, {clock}", quote=True)
    attrs = " ".join(
        [
            'class="slot"',
            f'data-sport="{html.escape(sport, quote=True)}"',
            f'data-mrt="{html.escape(station, quote=True)}"',
            f'data-start="{html.escape(slot["start"], quote=True)}"',
            f'data-date="{html.escape(slot["date"], quote=True)}"',
        ]
    )
    return "\n".join(
        [
            f"<article {attrs}>",
            '<div class="topline">',
            '<div class="place">',
            f'<p class="venue">{html.escape(venue)}</p>',
            f'<p class="area">{html.escape(area)}</p>',
            f'<p class="mrt">MRT: {html.escape(station)}</p>',
            "</div>",
            f'<a class="book" href="{href}" aria-label="{label}">Book</a>',
            "</div>",
            f'<p class="meta">{meta_html(slot)}</p>',
            "</article>",
        ]
    )


def render_sport(sport: str, title: str, data: dict) -> str:
    slots = data[sport]
    grouped: dict[str, list[dict]] = {}
    for slot in slots:
        grouped.setdefault(slot["date"], []).append(slot)
    for items in grouped.values():
        items.sort(key=slot_sort_key)
    lines = [
        f'<section class="sport" id="{html.escape(sport)}">',
        f"<h2>{html.escape(title)}</h2>",
    ]
    for day in days_for(data["weekend"], slots):
        day_text = format_day(day)
        lines.append('<section class="day">')
        lines.append(f"<h3>{html.escape(day_text)}</h3>")
        day_slots = grouped.get(day, [])
        if not day_slots:
            lines.append('<p class="empty">No 2-hour afternoon blocks</p>')
        else:
            lines.extend(render_slot(slot, day_text, sport) for slot in day_slots)
        lines.append("</section>")
    lines.append("</section>")
    return "\n".join(lines)


def render_filters(data: dict) -> str:
    seen: set[str] = set()
    stations: list[str] = []
    for sport, _title in SPORTS:
        for slot in data[sport]:
            station = slot["mrt"].strip()
            folded = station.casefold()
            if folded not in seen:
                seen.add(folded)
                stations.append(station)
    stations.sort(key=str.casefold)
    mrt_options = ['<option value="">All stations</option>']
    for station in stations:
        escaped = html.escape(station, quote=True)
        mrt_options.append(f'<option value="{escaped}">{html.escape(station)}</option>')
    time_options = []
    for hour in range(12, 22):
        value = f"{hour:02d}:00"
        label = format_clock(hour, 0, always_minutes=False)
        selected = " selected" if hour == 12 else ""
        time_options.append(f'<option value="{value}"{selected}>{label}</option>')
    return "\n".join(
        [
            '<div class="filters">',
            '<noscript><p class="noscript">JavaScript is off, so these filters stay unused. Every open slot is listed below.</p></noscript>',
            '<div class="toggle" role="radiogroup" aria-label="Sport">',
            '<label><input type="radio" name="sport" value="all" checked> <span>All</span></label>',
            '<label><input type="radio" name="sport" value="badminton"> <span>Badminton</span></label>',
            '<label><input type="radio" name="sport" value="tennis"> <span>Tennis</span></label>',
            "</div>",
            '<label class="field" for="mrt"><span>MRT station</span>',
            f'<select id="mrt">{"".join(mrt_options)}</select>',
            "</label>",
            '<label class="field" for="from"><span>Start time from</span>',
            f'<select id="from">{"".join(time_options)}</select>',
            "</label>",
            '<button type="button" class="clear" id="clear">Clear</button>',
            "</div>",
        ]
    )


def optional_paragraph(class_name: str, value: object) -> str:
    if not isinstance(value, str) or not value.strip():
        return ""
    return f'<p class="{class_name}">{html.escape(value.strip())}</p>'


def render(data: dict) -> str:
    digest = availability_hash(data)
    checked = html.escape(format_checked(data["checked_at"]))
    weekend_days = unique(data["weekend"])
    when = " · ".join(["Singapore", *(format_day(day) for day in weekend_days)])
    note = optional_paragraph("note", data.get("onepa_note"))
    source = optional_paragraph("source", data.get("source_note"))
    jumps = "\n".join(
        f'<a href="#{html.escape(sport)}">{html.escape(title)}</a>'
        for sport, title in SPORTS
    )
    sports = "\n".join(render_sport(sport, title, data) for sport, title in SPORTS)
    filters = render_filters(data)
    header_bits = [
        f'<p class="checked">Last checked: {checked} SGT</p>',
        "<h1>Open courts this weekend</h1>",
        f'<p class="when">{html.escape(when)}</p>',
    ]
    if source:
        header_bits.append(source)
    if note:
        header_bits.append(note)
    header = "\n".join(header_bits)
    return f"""<!DOCTYPE html>
<!-- availability-sha256:{digest} -->
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="theme-color" content="#f3f1ec">
<meta name="format-detection" content="telephone=no">
<title>Weekend courts in Singapore</title>
<style>
{CSS}
</style>
</head>
<body>
<main>
<header>
{header}
</header>
{filters}
<nav class="jumps" aria-label="Sports">
{jumps}
</nav>
{sports}
<p class="data-link"><a href="slots.json">slots.json</a></p>
</main>
<script>
{SCRIPT}
</script>
</body>
</html>
"""


def embedded_hash(page: str) -> str | None:
    match = HASH_RE.search(page)
    if match is None:
        return None
    return match.group(1)


def check_changed(data: dict) -> int:
    new_hash = availability_hash(data)
    if not INDEX_PATH.is_file():
        print("availability changed (docs/index.html is missing)")
        return 0
    try:
        current = embedded_hash(INDEX_PATH.read_text(encoding="utf-8"))
    except UnicodeError:
        print("availability changed (docs/index.html is not valid UTF-8)")
        return 0
    if current is None:
        print("availability changed (docs/index.html has no availability hash)")
        return 0
    if current != new_hash:
        print("availability changed")
        return 0
    print("availability unchanged (only checked_at would change)")
    return 1


def write_site(document: dict) -> None:
    DOCS.mkdir(parents=True, exist_ok=True)
    INDEX_PATH.write_text(render(document), encoding="utf-8", newline="\n")
    SLOTS_PATH.write_text(
        json.dumps(document, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    NOJEKYLL_PATH.write_bytes(b"")
    print(f"wrote {INDEX_PATH.relative_to(ROOT)}")
    print(f"wrote {SLOTS_PATH.relative_to(ROOT)}")
    print(f"wrote {NOJEKYLL_PATH.relative_to(ROOT)}")


def main(argv: list[str] | None = None) -> int:
    if argv is None:
        argv = sys.argv[1:]
    if len(argv) > 1 or (argv and argv[0] != "--check-changed"):
        print("usage: python3 scripts/build.py [--check-changed]", file=sys.stderr)
        return 2
    document = public_document(load_data(), load_venues())
    if argv == ["--check-changed"]:
        return check_changed(document)
    write_site(document)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
