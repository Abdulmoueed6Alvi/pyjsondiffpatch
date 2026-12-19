"""Unit tests for pyjsondiffpatch (these do not need Node.js)."""

from __future__ import annotations

import copy
import datetime as dt
import json
import re
from typing import Any, Optional

import pytest

import pyjsondiffpatch as jdp
from pyjsondiffpatch import DiffContext, DiffPatcher, PatchError, clone, diff, patch, reverse, unpatch
from pyjsondiffpatch.formatters import jsonpatch

try:
    import diff_match_patch  # noqa: F401

    HAVE_DMP = True
except ImportError:  # pragma: no cover
    HAVE_DMP = False


def roundtrip(left: Any, right: Any, dp: Optional[DiffPatcher] = None) -> Any:
    dp = dp or DiffPatcher()
    delta = dp.diff(left, right)
    assert dp.patch(copy.deepcopy(left), copy.deepcopy(delta)) == right
    assert dp.unpatch(copy.deepcopy(right), copy.deepcopy(delta)) == left
    assert dp.reverse(dp.reverse(delta)) == delta
    # deltas are plain JSON
    assert json.loads(json.dumps(delta)) == delta
    return delta


class TestDeltaFormat:
    def test_equal_values_have_no_delta(self) -> None:
        assert diff({"a": [1, {"b": 2}]}, {"a": [1, {"b": 2}]}) is None
        assert diff(1, 1.0) is None
        assert diff("x", "x") is None

    def test_added_modified_deleted(self) -> None:
        assert diff({}, {"a": 1}) == {"a": [1]}
        assert diff({"a": 1}, {"a": 2}) == {"a": [1, 2]}
        assert diff({"a": 1}, {}) == {"a": [1, 0, 0]}

    def test_types_are_not_mixed_up(self) -> None:
        assert diff(True, 1) == [True, 1]
        assert diff(0, False) == [0, False]
        assert diff(None, {}) == [None, {}]
        assert diff([], {}) == [[], {}]
        assert diff("1", 1) == ["1", 1]

    def test_nested(self) -> None:
        delta = roundtrip({"a": {"b": {"c": 1, "d": [1, 2]}}}, {"a": {"b": {"c": 2, "d": [1, 2, 3]}}})
        assert delta == {"a": {"b": {"c": [1, 2], "d": {"2": [3], "_t": "a"}}}}

    def test_array_insert_and_remove(self) -> None:
        assert roundtrip([1, 2, 3], [1, 2, 3, 4]) == {"3": [4], "_t": "a"}
        assert roundtrip([1, 2, 3], [1, 3]) == {"_t": "a", "_1": [2, 0, 0]}

    def test_array_move(self) -> None:
        assert roundtrip([1, 2, 3, 4, 5], [5, 1, 2, 3, 4]) == {"_t": "a", "_4": ["", 0, 3]}
        dp = DiffPatcher(include_value_on_move=True)
        assert roundtrip([1, 2, 3, 4, 5], [5, 1, 2, 3, 4], dp) == {"_t": "a", "_4": [5, 0, 3]}
        dp = DiffPatcher(detect_move=False)
        assert roundtrip([1, 2, 3, 4, 5], [5, 1, 2, 3, 4], dp) == {"0": [5], "_t": "a", "_4": [5, 0, 0]}

    def test_object_hash_matches_moved_objects(self) -> None:
        left = [{"id": 1, "name": "a"}, {"id": 2, "name": "b"}, {"id": 3, "name": "c"}]
        right = [{"id": 3, "name": "c"}, {"id": 1, "name": "A"}, {"id": 2, "name": "b"}]
        dp = DiffPatcher(object_hash=lambda obj, i: obj["id"])
        delta = roundtrip(left, right, dp)
        assert delta == {"1": {"name": ["a", "A"]}, "_t": "a", "_2": ["", 0, 3]}
        # without object_hash the objects are compared by position
        assert diff(left, right) == {
            "0": {"id": [1, 3], "name": ["a", "c"]},
            "1": {"id": [2, 1], "name": ["b", "A"]},
            "2": {"id": [3, 2], "name": ["c", "b"]},
            "_t": "a",
        }

    def test_key_order_matches_javascript(self) -> None:
        delta = diff({"b": 1, "10": 1, "a": 1, "2": 1}, {"b": 2, "10": 2, "a": 2, "2": 2})
        assert list(delta) == ["2", "10", "b", "a"]
        delta = diff([1, 2, 3, 4], [9, 2, 4, 5])
        assert json.dumps(delta) == '{"0": [9], "3": [5], "_t": "a", "_0": [1, 0, 0], "_2": [3, 0, 0]}'

    def test_tuples_are_arrays(self) -> None:
        assert diff((1, 2), [1, 2, 3]) == {"2": [3], "_t": "a"}
        assert patch((1, 2), {"2": [3], "_t": "a"}) == [1, 2, 3]


class TestPatch:
    def test_patch_changes_in_place(self) -> None:
        left = {"a": [1, 2]}
        result = patch(left, {"a": {"2": [3], "_t": "a"}})
        assert result is left and left == {"a": [1, 2, 3]}

    def test_patch_none_delta(self) -> None:
        assert patch({"a": 1}, None) == {"a": 1}
        assert unpatch({"a": 1}, None) == {"a": 1}
        assert reverse(None) is None

    def test_patch_replaces_top_level(self) -> None:
        assert patch(1, [1, 2]) == 2
        assert patch(None, [{"a": 1}]) == {"a": 1}
        assert patch({"a": 1}, [{"a": 1}, 0, 0]) is None

    def test_patch_deltas_made_by_javascript(self) -> None:
        # From jsondiffpatch's documentation.
        left = {"name": "South America", "summary": "x", "countries": ["Argentina", "Brazil", "Chile", "Peru"]}
        delta = json.loads(
            '{"name": ["South America", "Sudamérica"], "countries": {"_t": "a", "_2": ["", 0, 3], "4": ["Uruguay"]}}'
        )
        assert patch(clone(left), delta) == {
            "name": "Sudamérica",
            "summary": "x",
            "countries": ["Chile", "Argentina", "Brazil", "Peru", "Uruguay"],
        }

    def test_invalid_deltas(self) -> None:
        with pytest.raises(PatchError):
            patch([1, 2], {"_t": "a", "_0": [1]})
        with pytest.raises(PatchError):
            patch({"a": 1}, {"_t": "a", "0": [1]})
        with pytest.raises(PatchError):
            patch({"a": 1}, {"a": [1, 2, 3, 4]})
        with pytest.raises(PatchError):
            patch({"a": 1}, 42)

    def test_objects_with_a_t_key_cannot_be_patched(self) -> None:
        # "_t" marks array deltas, so jsondiffpatch cannot patch an object whose
        # "_t" key changed; pyjsondiffpatch raises instead of corrupting the data.
        delta = diff({"_t": 1}, {"_t": 2})
        assert delta == {"_t": [1, 2]}
        with pytest.raises(PatchError):
            patch({"_t": 1}, delta)

    def test_unsafe_keys_are_ignored(self) -> None:
        assert patch({"a": 1}, {"__proto__": {"polluted": [True]}}) == {"a": 1}


class TestReverse:
    def test_reverse_kinds(self) -> None:
        assert reverse([1]) == [1, 0, 0]
        assert reverse([1, 2]) == [2, 1]
        assert reverse([1, 0, 0]) == [1]
        assert reverse({"_t": "a", "_4": ["", 0, 3]}) == {"_t": "a", "_0": ["", 4, 3]}

    def test_reverse_array_with_inserts_before_a_change(self) -> None:
        # jsondiffpatch 0.7.7 reverses this delta wrongly and its unpatch fails.
        left = ["a", True, {}, {}, 47, 8.0, [{"id": 6}, {"id": 7}]]
        right = ["b", True, {}, {}, "c", "d", [{"id": 7}, {"id": 8}]]
        delta = roundtrip(left, right)
        assert reverse(delta)["6"] == {"0": {"id": [7, 6]}, "1": {"id": [8, 7]}, "_t": "a"}


class TestOptions:
    def test_property_filter(self) -> None:
        seen = []

        def keep(name: Any, context: DiffContext) -> bool:
            seen.append((name, context.child_name))
            return not str(name).startswith("$")

        dp = DiffPatcher(property_filter=keep)
        assert dp.diff({"a": 1, "$tmp": 1, "x": {"$y": 1}}, {"a": 2, "$tmp": 2, "x": {"$y": 2}}) == {"a": [1, 2]}
        assert ("$y", "x") in seen

    def test_omit_removed_values(self) -> None:
        dp = DiffPatcher(omit_removed_values=True)
        assert dp.diff({"a": "long old value", "b": 1}, {"b": 2}) == {"a": [0, 0, 0], "b": [0, 2]}
        assert dp.patch({"a": "long old value", "b": 1}, dp.diff({"a": "long old value", "b": 1}, {"b": 2})) == {"b": 2}

    def test_clone_diff_values(self) -> None:
        left: dict = {}
        right = {"a": {"b": 1}}
        delta = DiffPatcher(clone_diff_values=True).diff(left, right)
        right["a"]["b"] = 2
        assert delta == {"a": [{"b": 1}]}
        calls = []
        DiffPatcher(clone_diff_values=lambda v: calls.append(v) or v).diff({}, {"a": [1]})
        assert calls == [[1]]

    def test_match_by_position(self) -> None:
        left = [{"a": 1}, {"b": 2}]
        right = [{"b": 2}, {"a": 1}]
        assert DiffPatcher(match_by_position=False).diff(left, right) == {
            "0": [{"b": 2}],
            "1": [{"a": 1}],
            "_t": "a",
            "_0": [{"a": 1}, 0, 0],
            "_1": [{"b": 2}, 0, 0],
        }
        roundtrip(left, right, DiffPatcher(match_by_position=True))


class TestOtherTypes:
    def test_dates(self) -> None:
        a = dt.datetime(2024, 1, 1, tzinfo=dt.timezone.utc)
        b = dt.datetime(2024, 1, 2, tzinfo=dt.timezone.utc)
        assert diff({"d": a}, {"d": a.replace()}) is None
        assert diff({"d": a}, {"d": b}) == {"d": [a, b]}
        assert diff({"d": a}, {"d": "2024"}) == {"d": [a, "2024"]}

    def test_date_reviver(self) -> None:
        assert jdp.revive_dates({"a": ["2024-01-02T03:04:05.678Z", "x"]}) == {
            "a": [dt.datetime(2024, 1, 2, 3, 4, 5, 678000, tzinfo=dt.timezone.utc), "x"]
        }
        assert jdp.date_reviver("2024-13-45T00:00:00Z") == "2024-13-45T00:00:00Z"

    def test_regexps(self) -> None:
        delta = diff({"r": re.compile("a+", re.I)}, {"r": re.compile("b+")})
        assert delta == {"r": ["/a+/i", "/b+/"]}
        patched = patch({"r": re.compile("a+")}, {"r": ["/a+/", "/c+/gi"]})
        assert patched["r"].pattern == "c+" and patched["r"].flags & re.I

    def test_functions_are_not_supported(self) -> None:
        with pytest.raises(TypeError):
            diff({}, {"f": lambda: 1})

    def test_other_objects_compare_by_value(self) -> None:
        assert diff({"x": {1, 2}}, {"x": {1, 2}}) is None
        assert diff({"x": {1, 2}}, {"x": {3}}) == {"x": [{1, 2}, {3}]}

    def test_clone(self) -> None:
        value = {"a": [1, {"b": dt.date(2024, 1, 1)}], "r": re.compile("x")}
        copied = clone(value)
        assert copied == value and copied["a"] is not value["a"] and copied["a"][1] is not value["a"][1]


@pytest.mark.skipif(not HAVE_DMP, reason="diff-match-patch is not installed")
class TestTextDiffs:
    TEXT = "The quick brown fox jumps over the lazy dog. Pack my box with five dozen liquor jugs."

    def test_text_diff(self) -> None:
        dp = DiffPatcher(text_diff=True)
        delta = roundtrip({"t": self.TEXT}, {"t": self.TEXT.replace("lazy", "sleepy")}, dp)
        assert delta == {"t": ["@@ -32,11 +32,13 @@\n the \n-laz\n+sleep\n y do\n", 0, 2]}

    def test_short_strings_are_replaced(self) -> None:
        dp = DiffPatcher(text_diff=True)
        assert dp.diff("short", "shorter") == ["short", "shorter"]
        assert DiffPatcher(text_diff=True, text_diff_min_length=3).diff("short", "shorter")[2] == 2

    def test_failed_text_patch(self) -> None:
        dp = DiffPatcher(text_diff=True)
        delta = dp.diff(self.TEXT, self.TEXT.replace("lazy", "sleepy"))
        with pytest.raises(PatchError):
            dp.patch("0123456789" * 9, delta)

    def test_text_diffs_are_off_by_default(self) -> None:
        assert diff(self.TEXT, self.TEXT + "!") == [self.TEXT, self.TEXT + "!"]


class TestJsonPatch:
    def test_format(self) -> None:
        left = {"a": 1, "b": [1, 2, 3], "c": {"d/e": "x", "f~g": 1}, "gone": True}
        right = {"a": 2, "b": [3, 1, 2, 4], "c": {"d/e": "y", "f~g": 1}, "new": None}
        ops = jsonpatch.format(diff(left, right))
        assert ops == [
            {"op": "replace", "path": "/a", "value": 2},
            {"op": "move", "from": "/b/2", "path": "/b/0"},
            {"op": "add", "path": "/b/3", "value": 4},
            {"op": "replace", "path": "/c/d~1e", "value": "y"},
            {"op": "remove", "path": "/gone"},
            {"op": "add", "path": "/new", "value": None},
        ]

    def test_text_diffs_are_rejected(self) -> None:
        with pytest.raises(ValueError):
            jsonpatch.format({"t": ["@@ -1 +1 @@", 0, 2]})

    def test_ops_apply_with_the_jsonpatch_package(self) -> None:
        jp = pytest.importorskip("jsonpatch")
        import random

        rng = random.Random(5)
        for _ in range(300):
            left = [rng.randint(0, 9) for _ in range(rng.randint(0, 8))]
            right = rng.sample(left, len(left)) + [rng.randint(0, 9) for _ in range(rng.randint(0, 3))]
            if rng.random() < 0.5 and right:
                del right[rng.randrange(len(right))]
            doc = {"x": left, "y": {"z": list(left)}}
            new = {"x": right, "y": {"z": right[::-1]}}
            ops = jsonpatch.format(diff(doc, new))
            assert jp.apply_patch(doc, ops) == new, (doc, new, ops)
