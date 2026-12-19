"""Turning ISO 8601 date strings back into datetimes, like jsondiffpatch's dateReviver."""

from __future__ import annotations

import datetime as _dt
import re
from typing import Any

__all__ = ["date_reviver", "revive_dates"]

_ISO = re.compile(r"^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})(?:\.(\d*))?(Z|([+-])(\d{2}):(\d{2}))$")


def date_reviver(value: Any) -> Any:
    """Return an aware UTC :class:`datetime.datetime` for an ISO 8601 string, otherwise ``value``.

    Like jsondiffpatch's ``dateReviver``, the time zone offset is ignored and
    the time is read as UTC, and only millisecond precision is kept.

    >>> date_reviver("2024-05-01T10:30:00.250Z")
    datetime.datetime(2024, 5, 1, 10, 30, 0, 250000, tzinfo=datetime.timezone.utc)
    >>> date_reviver("hello")
    'hello'
    """
    if not isinstance(value, str):
        return value
    m = _ISO.match(value)
    if not m:
        return value
    year, month, day, hour, minute, second = (int(m.group(i)) for i in range(1, 7))
    millis = int(m.group(7)) if m.group(7) else 0
    try:
        base = _dt.datetime(year, month, day, tzinfo=_dt.timezone.utc)
    except ValueError:
        return value
    return base + _dt.timedelta(hours=hour, minutes=minute, seconds=second, milliseconds=millis)


def revive_dates(value: Any) -> Any:
    """Apply :func:`date_reviver` to every string inside ``value`` (dicts and lists are rebuilt).

    Use it on parsed JSON: ``revive_dates(json.loads(text))``.
    """
    if isinstance(value, dict):
        return {k: revive_dates(v) for k, v in value.items()}
    if isinstance(value, list):
        return [revive_dates(v) for v in value]
    return date_reviver(value)
