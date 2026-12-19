"""Small helpers that reproduce JavaScript behaviour jsondiffpatch relies on."""

from __future__ import annotations

import datetime as _dt
import math
import re
from typing import Any, Dict, Iterable, List

__all__ = ["MISSING", "js_len", "js_key_order", "kind", "strict_equal", "clone"]


class _Missing:
    """Stands for JavaScript's ``undefined``: a key that is not there."""

    __slots__ = ()

    def __repr__(self) -> str:
        return "MISSING"

    def __bool__(self) -> bool:
        return False


MISSING: Any = _Missing()

_PATTERN_TYPE = type(re.compile(""))


def js_len(text: str) -> int:
    """Length of ``text`` in UTF-16 code units, as JavaScript's ``String.length`` counts it."""
    return len(text) + sum(1 for ch in text if ord(ch) > 0xFFFF)


def _is_array_index(key: Any) -> bool:
    return (
        isinstance(key, str)
        and key.isdigit()
        and key.isascii()
        and (key == "0" or key[0] != "0")
        and int(key) < 4294967295
    )


def js_key_order(keys: Iterable[Any]) -> List[Any]:
    """Order keys the way JavaScript's ``Object.keys`` does: integer-like keys first, ascending."""
    keys = list(keys)
    numeric = sorted((k for k in keys if _is_array_index(k)), key=int)
    if not numeric:
        return keys
    return numeric + [k for k in keys if not _is_array_index(k)]


def js_ordered(obj: Dict[Any, Any]) -> Dict[Any, Any]:
    """A copy of ``obj`` with its keys in JavaScript order (only rebuilt when needed)."""
    order = js_key_order(obj)
    if order == list(obj):
        return obj
    return {k: obj[k] for k in order}


def kind(value: Any) -> str:
    """The JavaScript-style type of a JSON-like value.

    ``null``, ``boolean``, ``number``, ``string``, ``array``, ``object``,
    ``date``, ``regexp``, or ``other`` for anything else.
    """
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, (int, float)):
        return "number"
    if isinstance(value, str):
        return "string"
    if isinstance(value, (list, tuple)):
        return "array"
    if isinstance(value, dict):
        return "object"
    if isinstance(value, (_dt.datetime, _dt.date)):
        return "date"
    if isinstance(value, _PATTERN_TYPE):
        return "regexp"
    return "other"


# JavaScript's typeof for the kinds above: arrays, dates and regexps are "object".
JS_TYPEOF = {
    "null": "null",
    "boolean": "boolean",
    "number": "number",
    "string": "string",
    "array": "object",
    "object": "object",
    "date": "object",
    "regexp": "object",
    "other": "object",
}


def strict_equal(a: Any, b: Any) -> bool:
    """JavaScript's ``===``: primitives compare by value, containers by identity."""
    ka, kb = kind(a), kind(b)
    if ka in ("number", "string", "boolean", "null") or kb in ("number", "string", "boolean", "null"):
        if ka != kb:
            return False
        if ka == "number" and (math.isnan(a) or math.isnan(b)):
            return False
        return bool(a == b)
    return a is b


def regexp_to_string(pattern: Any) -> str:
    """Render a compiled pattern like JavaScript's ``RegExp.prototype.toString``."""
    flags = ""
    if pattern.flags & re.IGNORECASE:
        flags += "i"
    if pattern.flags & re.MULTILINE:
        flags += "m"
    if pattern.flags & re.DOTALL:
        flags += "s"
    return f"/{pattern.pattern}/{flags}"


def clone(value: Any) -> Any:
    """Deep copy of a JSON-like value (dicts, lists, dates and patterns), like jsondiffpatch's ``clone``."""
    k = kind(value)
    if k == "array":
        return [clone(v) for v in value]
    if k == "object":
        return {name: clone(v) for name, v in value.items()}
    if k == "date":
        return value.replace() if isinstance(value, _dt.datetime) else _dt.date(value.year, value.month, value.day)
    if k == "regexp":
        return re.compile(value.pattern, value.flags)
    return value
