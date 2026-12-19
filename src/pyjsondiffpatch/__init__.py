"""Diff and patch JSON-like Python values, compatible with jsondiffpatch (JavaScript).

>>> from pyjsondiffpatch import diff, patch, unpatch
>>> left = {"name": "Ada", "langs": ["en", "fr"]}
>>> right = {"name": "Ada Lovelace", "langs": ["en", "fr", "it"]}
>>> delta = diff(left, right)
>>> delta
{'name': ['Ada', 'Ada Lovelace'], 'langs': {'2': ['it'], '_t': 'a'}}
>>> patch(clone(left), delta) == right
True
>>> unpatch(clone(right), delta) == left
True
"""

from __future__ import annotations

from typing import Any

from ._dates import date_reviver, revive_dates
from ._diffpatcher import Delta, DiffContext, DiffPatcher, PatchError, TextDiffUnavailableError
from ._util import clone

__all__ = [
    "Delta",
    "DiffContext",
    "DiffPatcher",
    "PatchError",
    "TextDiffUnavailableError",
    "clone",
    "create",
    "date_reviver",
    "diff",
    "patch",
    "reverse",
    "revive_dates",
    "unpatch",
]

__version__ = "0.1.0"

_default = DiffPatcher()


def create(**options: Any) -> DiffPatcher:
    """Create a :class:`DiffPatcher` with options (``object_hash``, ``text_diff``...)."""
    return DiffPatcher(**options)


def diff(left: Any, right: Any) -> Delta:
    """The delta that turns ``left`` into ``right``, or ``None`` when they are equal."""
    return _default.diff(left, right)


def patch(left: Any, delta: Delta) -> Any:
    """Apply ``delta`` to ``left`` (dicts and lists are changed in place) and return the result."""
    return _default.patch(left, delta)


def unpatch(right: Any, delta: Delta) -> Any:
    """Undo ``delta`` on ``right`` (dicts and lists are changed in place) and return the result."""
    return _default.unpatch(right, delta)


def reverse(delta: Delta) -> Delta:
    """The delta that undoes ``delta``."""
    return _default.reverse(delta)
