#!/usr/bin/env python3
"""Compute the standup data window per requirement A: America/New_York,
midnight boundaries, no 9 AM rule. Standalone (stdlib only) so it is both
callable from standup.sh and unit-testable directly.

    python3 scripts/_standup-cutoff.py [--arg TOKEN] [--now ISO8601] [--json]

--arg is the raw first CLI token passed to standup.sh: absent, a day name/
abbreviation, a positive integer, or a YYYY-MM-DD date. Anything else is not
an error — it is blocker text, and the tool falls back to the default window
and reports arg_consumed: false.

--now overrides "now" (falls back to $STANDUP_NOW, then the real clock).
"""

import argparse
import json
import os
import sys
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

EASTERN = ZoneInfo("America/New_York")
UTC = ZoneInfo("UTC")

DAY_ALIASES = {
    "mon": "monday", "monday": "monday",
    "tue": "tuesday", "tues": "tuesday", "tuesday": "tuesday",
    "wed": "wednesday", "wednesday": "wednesday",
    "thu": "thursday", "thur": "thursday", "thurs": "thursday", "thursday": "thursday",
    "fri": "friday", "friday": "friday",
    "sat": "saturday", "saturday": "saturday",
    "sun": "sunday", "sunday": "sunday",
}

WEEKDAY_INDEX = {
    "monday": 0, "tuesday": 1, "wednesday": 2, "thursday": 3,
    "friday": 4, "saturday": 5, "sunday": 6,
}


def midnight(d):
    """00:00 Eastern on date `d`, as a tz-aware datetime."""
    return datetime(d.year, d.month, d.day, 0, 0, 0, tzinfo=EASTERN)


def previous_working_day(today):
    """The most recent Mon-Fri strictly before `today` (a date)."""
    weekday = today.weekday()
    if weekday == 0:       # Monday -> Friday
        delta = 3
    elif weekday == 5:     # Saturday -> Friday
        delta = 1
    elif weekday == 6:     # Sunday -> Friday
        delta = 2
    else:                  # Tue-Fri -> yesterday
        delta = 1
    return today - timedelta(days=delta)


def most_recent_weekday_before(today, target_weekday):
    """The most recent date with `target_weekday` strictly before `today`."""
    delta = (today.weekday() - target_weekday) % 7
    if delta == 0:
        delta = 7
    return today - timedelta(days=delta)


def resolve_arg(token, today):
    """Classify the raw first token against `today` (an Eastern date).

    Returns (kind, start_date) for a recognized token, or (None, None) when
    the token is not a cutoff argument at all (i.e. it is blocker text).
    """
    if not token:
        return "default", previous_working_day(today)

    lower = token.lower()
    if lower in DAY_ALIASES:
        day_name = DAY_ALIASES[lower]
        occurrence = most_recent_weekday_before(today, WEEKDAY_INDEX[day_name])
        return "day", occurrence + timedelta(days=1)

    if token.isdigit() and int(token) > 0:
        return "number", today - timedelta(days=int(token))

    try:
        iso_date = datetime.strptime(token, "%Y-%m-%d").date()
        return "iso-date", iso_date
    except ValueError:
        pass

    return None, None


def compute_window(now, arg):
    """`now` must be a tz-aware datetime already in Eastern time."""
    today = now.date()
    kind, start_date = resolve_arg(arg, today)
    arg_consumed = kind is not None
    if kind is None:
        kind = "default"
        start_date = previous_working_day(today)

    if start_date > today:
        start_date = today

    window_start = midnight(start_date)
    window_end = now

    covers_dates = []
    d = start_date
    while d <= today:
        covers_dates.append(d)
        d += timedelta(days=1)

    covers_parts = [f"{d.strftime('%a %b')} {d.day}" for d in covers_dates]
    covers_parts[-1] += " (today, so far)"
    covers = ", ".join(covers_parts)

    if (today - start_date).days == 1:
        header_hint = "yesterday"
    else:
        header_hint = f"since {start_date.strftime('%A')}"

    return {
        "window_start": window_start,
        "window_end": window_end,
        "covers": covers,
        "header_hint": header_hint,
        "arg_consumed": arg_consumed,
        "arg_kind": kind,
    }


def parse_now(value):
    if value is None:
        value = os.environ.get("STANDUP_NOW")
    if value is None:
        return datetime.now(tz=EASTERN)
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    dt = datetime.fromisoformat(text)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=EASTERN)
    return dt.astimezone(EASTERN)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--arg", default=None, help="raw first CLI token, or absent")
    ap.add_argument("--now", default=None, help="ISO8601 instant overriding the clock")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    now = parse_now(args.now)
    result = compute_window(now, args.arg)

    window_start = result["window_start"]
    window_end = result["window_end"]
    window_start_epoch = int(window_start.timestamp())

    if args.json:
        payload = {
            "window_start": window_start.isoformat(),
            "window_end": window_end.isoformat(),
            "window_start_epoch": window_start_epoch,
            "covers": result["covers"],
            "header_hint": result["header_hint"],
            "arg_consumed": result["arg_consumed"],
            "arg_kind": result["arg_kind"],
        }
        print(json.dumps(payload))
        return

    cutoff_iso_utc = window_start.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    print(f"Window start: {window_start.isoformat()}")
    print(f"Window end:   {window_end.isoformat()}")
    print(f"Covers:       {result['covers']}")
    print(f"Header hint:  {result['header_hint']}")
    print(f"Cutoff ISO:   {cutoff_iso_utc}")
    print(f"Cutoff epoch: {window_start_epoch}")


if __name__ == "__main__":
    sys.exit(main())
