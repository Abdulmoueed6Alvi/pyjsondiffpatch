"""The DiffPatcher: diff, patch, unpatch and reverse, ported from jsondiffpatch."""

from __future__ import annotations

import re
from typing import Any, Callable, Dict, List, Optional, Sequence, Union

from ._lcs import lcs
from ._util import JS_TYPEOF, MISSING, clone, js_key_order, js_len, js_ordered, kind, regexp_to_string, strict_equal

__all__ = ["DiffPatcher", "DiffContext", "Delta", "TextDiffUnavailableError", "PatchError"]

Delta = Any
"""A delta: a list for a change to one value, a dict for changes inside an object or array, or ``None``."""

ARRAY_MOVE = 3
TEXT_DIFF = 2
DEFAULT_MIN_LENGTH = 60
UNSAFE_KEYS = frozenset({"__proto__"})


class PatchError(ValueError):
    """A delta cannot be applied (or reversed)."""


class TextDiffUnavailableError(RuntimeError):
    """A text diff is needed but the ``diff-match-patch`` package is not installed."""


class DiffContext:
    """What a ``property_filter`` callback receives besides the property name.

    Attributes:
        left: the object being compared (left side).
        right: the object it is compared with (right side).
        parent: the context of the enclosing object, or ``None`` at the top.
        child_name: the property or index of this object in its parent, or ``None`` at the top.
    """

    __slots__ = ("left", "right", "parent", "child_name")

    def __init__(self, left: Any, right: Any, parent: Optional[DiffContext] = None, child_name: Any = None) -> None:
        self.left = left
        self.right = right
        self.parent = parent
        self.child_name = child_name

    def __repr__(self) -> str:
        return f"<DiffContext child_name={self.child_name!r}>"


class _TextDiff:
    def __init__(self) -> None:
        try:
            from diff_match_patch import diff_match_patch
        except ImportError as exc:  # pragma: no cover - depends on the environment
            raise TextDiffUnavailableError(
                "Text diffs need the diff-match-patch package: pip install 'pyjsondiffpatch[text]'"
            ) from exc
        self._dmp = diff_match_patch()

    def diff(self, text1: str, text2: str) -> str:
        dmp = self._dmp
        return str(dmp.patch_toText(dmp.patch_make(text1, text2)))

    def patch(self, text: str, patch_text: str) -> str:
        dmp = self._dmp
        result, applied = dmp.patch_apply(dmp.patch_fromText(patch_text), text)
        if not all(applied):
            raise PatchError("text patch failed")
        return str(result)


def _reverse_text_delta(delta: str) -> str:
    header = re.compile(r"^@@ +-(\d+),(\d+) +\+(\d+),(\d+) +@@$")
    lines = delta.split("\n")
    for i, line in enumerate(lines):
        start = line[:1]
        if start == "@":
            m = header.match(line)
            if m:
                lines[i] = f"@@ -{m.group(3)},{m.group(4)} +{m.group(1)},{m.group(2)} @@"
        elif start == "+":
            lines[i] = "-" + lines[i][1:]
            if i > 0 and lines[i - 1][:1] == "+":
                lines[i], lines[i - 1] = lines[i - 1], lines[i]
        elif start == "-":
            lines[i] = "+" + lines[i][1:]
    return "\n".join(lines)


class _MatchContext:
    __slots__ = ("object_hash", "match_by_position", "hash_cache1", "hash_cache2")

    def __init__(self, object_hash: Optional[Callable[[Any, int], Any]], match_by_position: Optional[bool]) -> None:
        self.object_hash = object_hash
        self.match_by_position = match_by_position
        self.hash_cache1: Dict[int, Any] = {}
        self.hash_cache2: Dict[int, Any] = {}


def _arrays_have_match_by_ref(array1: Sequence[Any], array2: Sequence[Any]) -> bool:
    for i1, v1 in enumerate(array1):
        for i2, v2 in enumerate(array2):
            if i1 != i2 and strict_equal(v1, v2):
                return True
    return False


def _js_typeof(value: Any) -> str:
    """JavaScript's typeof, where null is an "object"."""
    return "object" if value is None else JS_TYPEOF[kind(value)]


def _match_items(array1: Sequence[Any], array2: Sequence[Any], index1: int, index2: int, ctx: _MatchContext) -> bool:
    value1 = array1[index1]
    value2 = array2[index2]
    if strict_equal(value1, value2):
        return True
    if _js_typeof(value1) != "object" or _js_typeof(value2) != "object":
        return False
    object_hash = ctx.object_hash
    if object_hash is None:
        return bool(ctx.match_by_position) and index1 == index2
    if index1 in ctx.hash_cache1:
        hash1 = ctx.hash_cache1[index1]
    else:
        hash1 = ctx.hash_cache1[index1] = object_hash(value1, index1)
    if hash1 is None:
        return False
    if index2 in ctx.hash_cache2:
        hash2 = ctx.hash_cache2[index2]
    else:
        hash2 = ctx.hash_cache2[index2] = object_hash(value2, index2)
    if hash2 is None:
        return False
    return strict_equal(hash1, hash2)


class DiffPatcher:
    """Computes and applies deltas between JSON-like values (dicts, lists, strings, numbers...).

    Deltas use jsondiffpatch's format, so they can be exchanged with the
    JavaScript library: a delta made here can be applied, reversed or
    visualized by jsondiffpatch, and the other way round.

    Args:
        object_hash: ``fn(item, index)`` returning a key that identifies an
            object inside an array (for example ``lambda o, i: o.get("id")``),
            so moved or edited items are matched instead of replaced. Return
            ``None`` when an item has no key.
        match_by_position: When ``object_hash`` is not given, match objects in
            arrays by position. By default this is decided per array, as
            jsondiffpatch does.
        detect_move: Detect items that moved inside arrays. Default ``True``.
        include_value_on_move: Keep the moved item's value in move deltas.
            Default ``False`` (smaller deltas).
        text_diff: Make line/character diffs for long strings, with
            diff-match-patch (``pip install 'pyjsondiffpatch[text]'``). Default
            ``False``, like the default jsondiffpatch entry point.
        text_diff_min_length: Strings shorter than this (in UTF-16 units, as in
            JavaScript) are replaced whole. Default 60.
        property_filter: ``fn(name, context)`` returning ``False`` for object
            properties that should be ignored. ``context`` is a :class:`DiffContext`.
        clone_diff_values: Copy values put in the delta, so later changes to
            the inputs do not change the delta. ``True`` or a copy function.
        omit_removed_values: Leave old values out of the delta (``0`` in their
            place). Deltas get smaller but cannot be reversed or unpatched.
    """

    def __init__(
        self,
        *,
        object_hash: Optional[Callable[[Any, int], Any]] = None,
        match_by_position: Optional[bool] = None,
        detect_move: bool = True,
        include_value_on_move: bool = False,
        text_diff: bool = False,
        text_diff_min_length: int = DEFAULT_MIN_LENGTH,
        property_filter: Optional[Callable[[Any, DiffContext], bool]] = None,
        clone_diff_values: Union[bool, Callable[[Any], Any]] = False,
        omit_removed_values: bool = False,
    ) -> None:
        self.object_hash = object_hash
        self.match_by_position = match_by_position
        self.detect_move = detect_move
        self.include_value_on_move = include_value_on_move
        self.text_diff = text_diff
        self.text_diff_min_length = text_diff_min_length or DEFAULT_MIN_LENGTH
        self.property_filter = property_filter
        self.clone_diff_values = clone_diff_values
        self.omit_removed_values = omit_removed_values
        self._text: Optional[_TextDiff] = None

    def __repr__(self) -> str:
        return f"<DiffPatcher detect_move={self.detect_move} text_diff={self.text_diff}>"

    # -- public API ------------------------------------------------------------

    def diff(self, left: Any, right: Any) -> Delta:
        """The delta that turns ``left`` into ``right``, or ``None`` when they are equal."""
        result = self._diff(left, right, None, None)
        return None if result is MISSING else result

    def patch(self, left: Any, delta: Delta) -> Any:
        """Apply ``delta`` to ``left`` and return the result.

        Like jsondiffpatch, dicts and lists inside ``left`` are changed in
        place. Pass ``clone(left)`` to keep the original.
        """
        if delta is None:
            return left
        result = self._patch(left, delta)
        return None if result is MISSING else result

    def reverse(self, delta: Delta) -> Delta:
        """The delta that undoes ``delta``."""
        if delta is None:
            return None
        result = self._reverse(delta, None)
        return None if result is MISSING else result

    def unpatch(self, right: Any, delta: Delta) -> Any:
        """Undo ``delta`` on ``right`` (changes dicts and lists in place, like :meth:`patch`)."""
        return self.patch(right, self.reverse(delta))

    @staticmethod
    def clone(value: Any) -> Any:
        """A deep copy of a JSON-like value."""
        return clone(value)

    # -- diff --------------------------------------------------------------------

    def _text_diff(self) -> _TextDiff:
        if self._text is None:
            self._text = _TextDiff()
        return self._text

    def _prepare(self, result: List[Any]) -> List[Any]:
        """jsondiffpatch's prepareDeltaResult for a leaf delta."""
        if self.omit_removed_values and len(result) > 1 and (len(result) == 2 or result[2] in (0, ARRAY_MOVE)):
            result[0] = 0
        if self.clone_diff_values:
            copy = self.clone_diff_values if callable(self.clone_diff_values) else clone
            for i in (0, 1):
                if i < len(result) and JS_TYPEOF[kind(result[i])] == "object" and result[i] is not None:
                    result[i] = copy(result[i])
        return result

    def _diff(self, left: Any, right: Any, parent: Optional[DiffContext], name: Any) -> Delta:
        if left is not MISSING and right is not MISSING and strict_equal(left, right):
            return MISSING
        if left is MISSING:
            if right is MISSING:
                return MISSING
            if callable(right) and not isinstance(right, type):
                raise TypeError("functions are not supported")
            return self._prepare([right])
        if right is MISSING:
            return self._prepare([left, 0, 0])
        if callable(left) and kind(left) == "other" or callable(right) and kind(right) == "other":
            raise TypeError("functions are not supported")

        lk, rk = kind(left), kind(right)
        lt, rt = JS_TYPEOF[lk], JS_TYPEOF[rk]
        if lt != rt:
            return self._prepare([left, right])
        if lt in ("boolean", "number"):
            return self._prepare([left, right])
        if (lk == "array") != (rk == "array"):
            return self._prepare([left, right])
        if lk == "regexp":
            if rk == "regexp":
                return self._prepare([regexp_to_string(left), regexp_to_string(right)])
            return self._prepare([left, right])
        # dates
        if lk == "date":
            if rk == "date":
                if left == right and type(left) is type(right):
                    return MISSING
                return self._prepare([left, right])
            return self._prepare([left, right])
        if rk == "date":
            return self._prepare([left, right])
        # texts
        if lt == "string":
            if js_len(left) < self.text_diff_min_length or js_len(right) < self.text_diff_min_length:
                return self._prepare([left, right])
            if not self.text_diff:
                return self._prepare([left, right])
            return self._prepare([self._text_diff().diff(left, right), 0, TEXT_DIFF])
        if lk == "other" or rk == "other":
            return MISSING if left == right else self._prepare([left, right])
        context = DiffContext(left, right, parent, name)
        if lk == "object":
            return self._diff_objects(left, right, context)
        return self._diff_arrays(left, right, context)

    def _diff_objects(self, left: Dict[Any, Any], right: Dict[Any, Any], context: DiffContext) -> Delta:
        children: List[Any] = []
        property_filter = self.property_filter
        for name in left:
            if property_filter is not None and not property_filter(name, context):
                continue
            children.append((name, left[name], right.get(name, MISSING)))
        for name in right:
            if property_filter is not None and not property_filter(name, context):
                continue
            if name not in left:
                children.append((name, MISSING, right[name]))
        if not children:
            return MISSING
        result: Optional[Dict[Any, Any]] = None
        for name, lv, rv in children:
            child = self._diff(lv, rv, context, name)
            if child is MISSING:
                continue
            if result is None:
                result = {}
            result[name] = child
        return MISSING if result is None else js_ordered(result)

    def _diff_arrays(self, array1: Sequence[Any], array2: Sequence[Any], context: DiffContext) -> Delta:
        ctx = _MatchContext(self.object_hash, self.match_by_position)
        len1, len2 = len(array1), len(array2)
        children: List[Any] = []  # (index2, left item, right item)
        if len1 > 0 and len2 > 0 and ctx.object_hash is None and not isinstance(ctx.match_by_position, bool):
            ctx.match_by_position = not _arrays_have_match_by_ref(array1, array2)

        common_head = 0
        while common_head < len1 and common_head < len2 and _match_items(array1, array2, common_head, common_head, ctx):
            children.append((common_head, array1[common_head], array2[common_head]))
            common_head += 1
        common_tail = 0
        while (
            common_tail + common_head < len1
            and common_tail + common_head < len2
            and _match_items(array1, array2, len1 - 1 - common_tail, len2 - 1 - common_tail, ctx)
        ):
            i1, i2 = len1 - 1 - common_tail, len2 - 1 - common_tail
            children.append((i2, array1[i1], array2[i2]))
            common_tail += 1

        result: Optional[Dict[str, Any]] = None
        if common_head + common_tail == len1:
            if len1 != len2:
                # a block of items was added
                result = {"_t": "a"}
                for index in range(common_head, len2 - common_tail):
                    result[str(index)] = self._prepare([array2[index]])
            return self._collect_array(result, children, context)
        if common_head + common_tail == len2:
            # a block of items was removed
            result = {"_t": "a"}
            for index in range(common_head, len1 - common_tail):
                result[f"_{index}"] = self._prepare([array1[index], 0, 0])
            return self._collect_array(result, children, context)

        ctx.hash_cache1 = {}
        ctx.hash_cache2 = {}
        trimmed1 = list(array1[common_head : len1 - common_tail])
        trimmed2 = list(array2[common_head : len2 - common_tail])
        indices1, indices2 = lcs(trimmed1, trimmed2, _match_items, ctx)
        in_seq1 = set(indices1)
        pos_in_seq2 = {v: i for i, v in enumerate(indices2)}
        removed_items: List[int] = []
        result = {"_t": "a"}
        for index in range(common_head, len1 - common_tail):
            if index - common_head not in in_seq1:
                result[f"_{index}"] = self._prepare([array1[index], 0, 0])
                removed_items.append(index)

        for index in range(common_head, len2 - common_tail):
            seq_pos = pos_in_seq2.get(index - common_head)
            if seq_pos is None:
                is_move = False
                if self.detect_move and removed_items:
                    for k, index1 in enumerate(removed_items):
                        item = result.get(f"_{index1}")
                        if item and _match_items(trimmed1, trimmed2, index1 - common_head, index - common_head, ctx):
                            item[1:3] = [index, ARRAY_MOVE]
                            if not self.include_value_on_move:
                                item[0] = ""
                            children.append((index, array1[index1], array2[index]))
                            del removed_items[k]
                            is_move = True
                            break
                if not is_move:
                    result[str(index)] = self._prepare([array2[index]])
            else:
                index1 = indices1[seq_pos] + common_head
                index2 = indices2[seq_pos] + common_head
                children.append((index2, array1[index1], array2[index2]))
        return self._collect_array(result, children, context)

    def _collect_array(self, result: Optional[Dict[str, Any]], children: List[Any], context: DiffContext) -> Delta:
        for index, lv, rv in children:
            child = self._diff(lv, rv, context, index)
            if child is MISSING:
                continue
            if result is None:
                result = {}
            result[str(index)] = child
        if result is None:
            return MISSING
        result["_t"] = "a"
        return js_ordered(result)

    # -- patch ---------------------------------------------------------------

    def _patch(self, left: Any, delta: Delta) -> Any:
        if delta is None or delta is MISSING:
            return left
        if isinstance(delta, (list, tuple)):
            n = len(delta)
            if n == 1:
                return delta[0]
            if n == 2:
                if kind(left) == "regexp" and isinstance(delta[1], str):
                    m = re.match(r"^/(.*)/([gimyus]+)$", delta[1], re.DOTALL)
                    if m and m.group(1):
                        flags = 0
                        flags |= re.IGNORECASE if "i" in m.group(2) else 0
                        flags |= re.MULTILINE if "m" in m.group(2) else 0
                        flags |= re.DOTALL if "s" in m.group(2) else 0
                        return re.compile(m.group(1), flags)
                return delta[1]
            if n == 3 and delta[2] == 0 and not isinstance(delta[2], bool):
                return MISSING
            if n == 3 and delta[2] == TEXT_DIFF and not isinstance(delta[2], bool):
                if not isinstance(left, str):
                    raise PatchError("a text diff can only be applied to a string")
                return self._text_diff().patch(left, delta[0])
            raise PatchError(f"cannot apply delta {delta!r}")
        if not isinstance(delta, dict):
            raise PatchError(f"invalid delta: {delta!r}")
        if delta.get("_t") == "a":
            return self._patch_array(left, delta)
        if delta.get("_t"):
            raise PatchError(f"unknown delta type: {delta['_t']!r}")
        return self._patch_object(left, delta)

    def _patch_object(self, left: Any, delta: Dict[Any, Any]) -> Any:
        is_dict = isinstance(left, dict)
        results = []
        for name in js_key_order(delta):
            if name in UNSAFE_KEYS:
                continue
            left_value = left.get(name, MISSING) if is_dict else MISSING
            results.append((name, self._patch(left_value, delta[name])))
        if not results or not is_dict:
            return left
        for name, value in results:
            if value is MISSING:
                left.pop(name, None)
            elif name not in left or not strict_equal(left[name], value):
                left[name] = value
        return left

    def _patch_array(self, left: Any, delta: Dict[Any, Any]) -> Any:
        if isinstance(left, tuple):
            left = list(left)
        if not isinstance(left, list):
            raise PatchError("an array delta can only be applied to a list")
        array = left
        to_remove: List[int] = []
        to_insert: List[Any] = []
        to_modify: List[Any] = []
        items = {str(k): v for k, v in delta.items()}
        for key in js_key_order(items):
            if key == "_t":
                continue
            item = items[key]
            if key[0] == "_":
                if isinstance(item, (list, tuple)) and len(item) == 3 and item[2] in (0, ARRAY_MOVE):
                    to_remove.append(int(key[1:]))
                else:
                    kind_of = item[2] if isinstance(item, (list, tuple)) and len(item) > 2 else None
                    raise PatchError(
                        f"only removal or move can be applied at original array indices, invalid diff type: {kind_of}"
                    )
            elif isinstance(item, (list, tuple)) and len(item) == 1:
                to_insert.append((int(key), item[0]))
            else:
                to_modify.append((int(key), item))

        to_remove.sort()
        for index1 in reversed(to_remove):
            item = items.get(f"_{index1}")
            removed = array.pop(index1) if index1 < len(array) else MISSING
            if item is not None and item[2] == ARRAY_MOVE:
                to_insert.append((item[1], removed))
        to_insert.sort(key=lambda pair: pair[0])
        for index, value in to_insert:
            array.insert(index, None if value is MISSING else value)
        for index, item_delta in to_modify:
            current = array[index] if 0 <= index < len(array) else MISSING
            value = self._patch(current, item_delta)
            while len(array) <= index:
                array.append(None)
            array[index] = None if value is MISSING else value
        return array

    # -- reverse ---------------------------------------------------------------

    def _reverse(self, delta: Delta, child_name: Optional[str]) -> Delta:
        if delta is None or delta is MISSING:
            return MISSING
        if isinstance(delta, (list, tuple)):
            n = len(delta)
            if n == 1:
                return [delta[0], 0, 0]
            if n == 2:
                return [delta[1], delta[0]]
            if n == 3 and delta[2] == 0 and not isinstance(delta[2], bool):
                return [delta[0]]
            if n == 3 and delta[2] == TEXT_DIFF:
                return [_reverse_text_delta(delta[0]), 0, TEXT_DIFF]
            if n == 3 and delta[2] == ARRAY_MOVE and child_name is not None:
                return [delta[0], int(child_name[1:]), ARRAY_MOVE]
            raise PatchError(f"cannot reverse delta {delta!r}")
        if not isinstance(delta, dict):
            raise PatchError(f"invalid delta: {delta!r}")
        if delta.get("_t") == "a":
            return self._reverse_array(delta)
        result: Dict[Any, Any] = {}
        for name in js_key_order(delta):
            if name in UNSAFE_KEYS:
                continue
            child = self._reverse(delta[name], None)
            if child is not MISSING:
                result[name] = child
        return result

    def _reverse_array(self, delta: Dict[Any, Any]) -> Delta:
        items = {str(k): v for k, v in delta.items()}
        result: Dict[str, Any] = {"_t": "a"}
        for name in js_key_order(items):
            if name == "_t":
                continue
            item = items[name]
            new_name: Optional[str] = None
            if isinstance(item, (list, tuple)) and len(item) == 3 and item[2] == ARRAY_MOVE:
                if name[0] != "_":
                    raise PatchError(f"a move must be at an original index, not {name!r}")
                new_name = f"_{item[1]}"
                child = [item[0], int(name[1:]), ARRAY_MOVE]
            else:
                child = self._reverse(item, name)
            if new_name is None:
                new_name = str(_reverse_array_delta_index(items, name, child))
            result[new_name] = child
        return js_ordered(result)


def _reverse_array_delta_index(delta: Dict[str, Any], index: str, item_delta: Any) -> Union[int, str]:
    """Where an item of the new array was in the old one, for reversing an array delta.

    jsondiffpatch adjusts the index while walking the delta and can get it
    wrong when several items were inserted before it (its unpatch then fails).
    This computes it directly: items that were not inserted or moved keep
    their order, so the k-th of them in the new array is the k-th old item
    that was not removed or moved away.
    """
    if index[0] == "_":
        return int(index[1:])
    if isinstance(item_delta, list) and len(item_delta) > 2 and item_delta[2] == 0:
        return f"_{index}"
    new_index = int(index)
    removed = set()
    targets = set()
    for key, item in delta.items():
        if key == "_t" or not isinstance(item, (list, tuple)):
            continue
        if key[0] == "_":
            if len(item) > 2 and item[2] in (0, ARRAY_MOVE):
                removed.add(int(key[1:]))
            if len(item) > 2 and item[2] == ARRAY_MOVE:
                if item[1] == new_index:
                    return int(key[1:])
                targets.add(item[1])
        elif len(item) == 1:
            targets.add(int(key))
    remaining = new_index - sum(1 for t in targets if t < new_index)
    old_index = 0
    while True:
        if old_index not in removed:
            if remaining == 0:
                return old_index
            remaining -= 1
        old_index += 1
