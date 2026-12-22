"""Protect daily energy counters against implausible drops.

The daily statistics sensors are ``total_increasing``. Home Assistant treats
every decrease of such a sensor as a meter reset and counts the new value
again from zero. A single bad API answer (an empty range, a missing hourly
record, a ``0`` during an outage) would therefore be counted twice in the
Energy Dashboard.

The integration itself defines when a daily counter legitimately resets:
at local midnight (see ``api.client.today_range``). Every value is tagged
with the local day it belongs to, so the rule can be exact:

* a value for a newer day is always accepted (that is the real reset),
* within the same day the counter never decreases; a lower value is
  ignored and the last value is kept,
* a value for an older day (a late answer) is ignored.

This module has no Home Assistant imports so it can be unit tested alone.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True)
class GuardResult:
    """Outcome of one guard step."""

    value: float | None
    day: date | None
    held: bool  # True when the raw value was rejected and the last one kept


def guard_daily_counter(
    raw: float | int | str | None,
    raw_day: date | None,
    last_value: float | None,
    last_day: date | None,
) -> GuardResult:
    """Return the value a daily ``total_increasing`` counter should report."""
    try:
        value = float(raw) if raw is not None else None
    except (TypeError, ValueError):
        value = None

    # No usable reading: keep the last value of the same day, otherwise unknown.
    if value is None or raw_day is None:
        if last_day is not None and (raw_day is None or raw_day == last_day):
            return GuardResult(last_value, last_day, held=last_value is not None)
        return GuardResult(None, raw_day, held=False)

    # Nothing known yet, or a new day: accept as is (the legitimate reset).
    if last_value is None or last_day is None or raw_day > last_day:
        return GuardResult(value, raw_day, held=False)

    # Late answer for a day that is already over: ignore it.
    if raw_day < last_day:
        return GuardResult(last_value, last_day, held=True)

    # Same day: never go down.
    if value < last_value:
        return GuardResult(last_value, last_day, held=True)
    return GuardResult(value, raw_day, held=False)


def guard_lifetime_counter(raw: float | int | str | None, last: float | None) -> float | None:
    """Return the value a lifetime ``total_increasing`` counter should report.

    The API sends ``-1`` when a counter is not available. A missing,
    negative or lower value keeps the last one: a lifetime meter never
    resets, and a single bad reading must not be counted as a reset.
    """
    try:
        value = float(raw) if raw is not None else None
    except (TypeError, ValueError):
        value = None
    if value is None or value < 0:
        return last
    if last is not None and value < last:
        return last
    return value
