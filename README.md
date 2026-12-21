# ActiveSG Badminton Crawler MCP | GitHub Pages

Open badminton and tennis courts in Singapore for the coming weekend. The page lists public venues, times, nearest MRT stations, and booking links. GitHub Pages serves `docs/` from `main`, including `https://jianqianggu.github.io/badminton-courts/slots.json`.

Do not put cookies, session tokens, login details, or account names in `data/`.

## Update the page

1. Replace `data/latest.json`. It has `checked_at`, `weekend`, `badminton`, and `tennis`, plus optional `onepa_note` and `source_note`. Each slot has `system`, `venue`, `area`, `date`, `start`, `end`, `courts`, `rate`, and `book_url`. `mrt` is optional.
2. Keep nearest stations in `data/venues.json` (`venue name` to station). The build fills `mrt` from that table when a slot omits it. A shorter name such as `Burghley` matches `Burghley Tennis Centre`. Slots whose `date` is not in the `weekend` array are dropped, so a past date cannot stay on the page after the weekend rolls over.
3. Before rebuilding, check whether availability changed. The check ignores `checked_at` and includes the resolved stations:

   ```bash
   python3 scripts/build.py --check-changed
   ```

   Exit 0 means the slots or stations changed. Exit 1 means only the check time would change. `scripts/publish_check` is the same check.
4. If the check exits 0, rebuild, then commit and push `data/` and `docs/` only:

   ```bash
   python3 scripts/build.py
   git add data/ docs/
   git commit -m "Update weekend court availability"
   git push
   ```

If the check exits 1, do not rebuild and do not commit. Rebuilding would change only the check time.

The page has an MRT dropdown, a start-time selector from 12pm to 9pm, a sport toggle, and Clear. Those filters use a small inline script. With JavaScript off, every slot is still listed.

## MCP server

The server is read-only. It fetches the public `slots.json` over stdio MCP and does not send account data. `SLOTS_URL` overrides the Pages URL.

```bash
python3 -m pip install -r mcp/requirements.txt
python3 mcp/test_filter.py
python3 mcp/server.py
```

`python3 mcp/server.py` waits for an MCP client. The official Python SDK's high-level server is `MCPServer` (named FastMCP in mcp 1.x). Cursor or Claude Desktop config:

```json
{
  "mcpServers": {
    "badminton-courts": {
      "command": "python3",
      "args": ["/absolute/path/to/badminton-courts/mcp/server.py"],
      "env": {
        "SLOTS_URL": "https://jianqianggu.github.io/badminton-courts/slots.json"
      }
    }
  }
}
```

`SLOTS_URL` is optional. Tools:

- `get_weekend_slots(sport="badminton", mrt=None, start_after=None, date=None)` returns venue, area, mrt, date, weekday, time, courts, rate, and book_url. `start_after` is 24-hour `HH:MM`; `13:00` means 1pm or later. Omit it for every time.
- `list_mrt_stations(sport="badminton")`
- `last_checked()`
