"""What the owner fetches for each options-clone replay session, read from the restored journal. Read-only.

    python scripts/replay_fetch_list.py --raw <restored> --session YYYY-MM-DD [--session ...] [--out FILE]

The SIP fetch of docs/replay-extraction.md §3.4 needs, per session, the names production traded that day, and the
marks helper (quantdesk-options-clone `scripts/replay_marks.py`) needs daily bars for the names whose levels production
built itself. Both are in the session's `names` row of `data/live/options_journal.jsonl`, the same row the converter
reads. This writes them to one JSON file for the owner's fetch loop (default `<raw>/fetch-list.json`):

    {"sessions": {"YYYY-MM-DD": {
        "bars":  ["<ROOT>", ..., "SPY"],          1-minute SIP bars, 04:00 to 16:05 New York of the session
        "daily": ["<ROOT>", ...],                 1Day SIP bars, adjustment=split, daily_start .. daily_end
        "daily_start": "YYYY-MM-DD", "daily_end": "YYYY-MM-DD",
        "edition_copy": true | false}}}

`daily` holds the names whose `level_source` is not `edition`, the names the marks helper must mark. When the session
has no edition copy (`<raw>/editions/<date>.json` absent) it holds every name, so the bars are at hand; but the
converter refuses an `edition` name without a copy (`edition_missing`, QD-DEC-0003 rule 1 declares no fallback), so
such a session is flagged on standard output (`edition_names_without_copy`) before anything is fetched. The daily window
is production's: 420 calendar days before the session to the day before it.

The output holds symbols and stays in the owner's folder. Standard output carries one JSON line per session with counts
or a code (`no_journal_rows`, `no_names_row`), never a symbol. Exit 0 when every session is listed, 1 when one is not,
2 on usage. No credential, environment variable or network is touched.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import extract_replay_inputs as x

DAILY_DAYS = (
    420  # the runner's `prepare` loads 420 calendar days of daily bars (quantdesk-options-clone replay_marks.py)
)
INDEX = "SPY"


def session_list(rows: Sequence[Mapping[str, Any]], session: dt.date, has_edition: bool) -> dict[str, Any]:
    names_row = next((r for r in rows if r.get("event") == "names"), None)
    if names_row is None or not isinstance(names_row.get("names"), list):
        raise x.Skip("no_names_row")
    names = sorted({str(n) for n in names_row["names"]})
    source = {str(k): str(v) for k, v in (names_row.get("level_source") or {}).items()}
    daily = names if not has_edition else [n for n in names if source.get(n) != "edition"]
    return {
        "bars": [*[n for n in names if n != INDEX], INDEX],
        "daily": daily,
        "daily_start": (session - dt.timedelta(days=DAILY_DAYS)).isoformat(),
        "daily_end": (session - dt.timedelta(days=1)).isoformat(),
        "edition_copy": has_edition,
        "edition_names": sum(1 for n in names if source.get(n) == "edition"),
    }


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="replay_fetch_list", add_help=True)
    ap.add_argument("--raw", type=Path, required=True, help="the restored folder the converter reads")
    ap.add_argument("--session", action="append", required=True, type=dt.date.fromisoformat)
    ap.add_argument("--out", type=Path, help="default: <raw>/fetch-list.json")
    try:
        args = ap.parse_args(argv)
    except SystemExit:
        return 2
    raw: Path = args.raw
    journal = x.read_jsonl(raw / "data" / "live" / "options_journal.jsonl")
    listed: dict[str, Any] = {}
    worst = 0
    for session in sorted(set(args.session)):
        day = session.isoformat()
        try:
            rows = x.clone_session_rows(journal, session)
            if not rows:
                raise x.Skip("no_journal_rows")
            entry = session_list(rows, session, (raw / "editions" / f"{day}.json").is_file())
        except x.Skip as e:
            print(json.dumps({"event": "session_unlisted", "session": day, "code": e.code}), flush=True)
            worst = 1
            continue
        listed[day] = entry
        counts = {"bars": len(entry["bars"]), "daily": len(entry["daily"]), "edition_copy": entry["edition_copy"]}
        if entry["edition_names"] and not entry["edition_copy"]:
            # the converter will refuse this session (edition_missing): say so now, by count only
            print(
                json.dumps(
                    {
                        "event": "session_unlisted",
                        "session": day,
                        "code": "edition_names_without_copy",
                        "edition_names": entry["edition_names"],
                    }
                ),
                flush=True,
            )
            worst = 1
        print(json.dumps({"event": "session_listed", "session": day, **counts}), flush=True)
    out: Path = args.out or raw / "fetch-list.json"
    out.write_text(json.dumps({"sessions": listed}, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    return worst


if __name__ == "__main__":
    raise SystemExit(main())
