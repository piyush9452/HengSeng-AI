from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta

import pandas as pd


def utcnow() -> datetime:
    """Naive UTC timestamp (all DB timestamps are naive UTC)."""
    return datetime.now(UTC).replace(tzinfo=None)


def to_utc_naive(value) -> datetime | None:
    """Parse ISO strings / epoch seconds / datetimes into naive UTC."""
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        dt = value
    elif isinstance(value, int | float):
        ts = float(value)
        if ts > 1e12:  # milliseconds
            ts /= 1000.0
        dt = datetime.fromtimestamp(ts, UTC)
    else:
        try:
            dt = pd.Timestamp(str(value)).to_pydatetime()
        except (ValueError, TypeError):
            return None
    if dt.tzinfo is not None:
        dt = dt.astimezone(UTC).replace(tzinfo=None)
    return dt


def information_date(ts: datetime, close_time_utc: str) -> date:
    """Calendar date of the first market close at or after ``ts``.

    A post published before the exchange's close on day D can inform the
    close of day D; anything published after the close informs D+1. This is
    the anchor used to join text-derived features to prices without
    look-ahead bias (weekends/holidays are rolled forward later).
    """
    hh, mm = (int(x) for x in close_time_utc.split(":"))
    close_today = datetime.combine(ts.date(), time(hh, mm))
    return ts.date() if ts < close_today else ts.date() + timedelta(days=1)


def next_business_day(d: date) -> date:
    nd = d + timedelta(days=1)
    while nd.weekday() >= 5:
        nd += timedelta(days=1)
    return nd
