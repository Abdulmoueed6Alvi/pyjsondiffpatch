"""Compare pyjsondiffpatch with jsondiffpatch, the JavaScript library it ports.

These tests run ``tests/js/compat.mjs`` with Node.js. They are skipped when
Node.js or the npm package are missing; install them with::

    cd tests/js && npm install

Set ``PYJSONDIFFPATCH_REQUIRE_JS=1`` to make a missing setup an error (CI does).
"""

from __future__ import annotations

import copy
import json
import os
import random
import shutil
import subprocess
from pathlib import Path
from typing import Any, Dict, List

import pytest

from pyjsondiffpatch import DiffPatcher
from pyjsondiffpatch._util import js_key_order
from pyjsondiffpatch.formatters import jsonpatch

JS_DIR = Path(__file__).parent / "js"
NODE = shutil.which("node")
HAVE_JS = NODE is not None and (JS_DIR / "node_modules" / "jsondiffpatch").is_dir()

try:
    import diff_match_patch  # noqa: F401

    HAVE_DMP = True
except ImportError:  # pragma: no cover
    HAVE_DMP = False

if not HAVE_JS:
    if os.environ.get("PYJSONDIFFPATCH_REQUIRE_JS"):
        raise RuntimeError("Node.js and tests/js/node_modules/jsondiffpatch are required")
    pytestmark = pytest.mark.skip(reason="Node.js or the jsondiffpatch npm package is not installed")


def run_js(scenarios: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Run scenarios in JavaScript.

    jsondiffpatch caches its text-diff engine globally once any instance uses
    it, so scenarios with and without text diffs run in separate processes.
    """
    with_text = [i for i, s in enumerate(scenarios) if (s.get("options") or {}).get("text_diff")]
    without = [i for i, s in enumerate(scenarios) if i not in set(with_text)]
    results: List[Any] = [None] * len(scenarios)
    for group in (without, with_text):
        if group:
            for i, res in zip(group, _run_js([scenarios[i] for i in group])):
                results[i] = res
    return results


def _run_js(scenarios: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    assert NODE is not None
    proc = subprocess.run(
        [NODE, str(JS_DIR / "compat.mjs")],
        input=json.dumps(scenarios),
        capture_output=True,
        text=True,
        cwd=JS_DIR,
        check=True,
    )
    return json.loads(proc.stdout)  # type: ignore[no-any-return]


def make_patcher(options: Dict[str, Any]) -> DiffPatcher:
    kwargs: Dict[str, Any] = {}
    if "object_hash_key" in options:
        key = options["object_hash_key"]
        kwargs["object_hash"] = lambda obj, index: obj.get(key) if isinstance(obj, dict) else None
    if options.get("object_hash_index"):
        kwargs["object_hash"] = lambda obj, index: f"$$index:{index}"
    if "match_by_position" in options:
        kwargs["match_by_position"] = options["match_by_position"]
    if "detect_move" in options:
        kwargs["detect_move"] = options["detect_move"]
    if "include_value_on_move" in options:
        kwargs["include_value_on_move"] = options["include_value_on_move"]
    if options.get("text_diff"):
        kwargs["text_diff"] = True
    if "text_diff_min_length" in options:
        kwargs["text_diff_min_length"] = options["text_diff_min_length"]
    if "exclude" in options:
        names = set(options["exclude"])
        kwargs["property_filter"] = lambda name, context: name not in names
    if options.get("omit_removed_values"):
        kwargs["omit_removed_values"] = True
    return DiffPatcher(**kwargs)


# -- random documents and edits ------------------------------------------------

WORDS = ["alpha", "beta", "gamma", "δέλτα", "東京", "café", "naïve", "x", "", "a/b", "c~d", "10", "2", "_t", "id"]
# Object keys. jsondiffpatch cannot patch objects that have a "_t" key (it marks
# array deltas), so that key is left out here and tested on its own.
KEYS = [w for w in WORDS if w != "_t"] + ["k1", "k2", "k3", "nested"]
LONG_TEXT = (
    "The quick brown fox jumps over the lazy dog. Pack my box with five dozen liquor jugs. "
    "How vexingly quick daft zebras jump! Sphinx of black quartz, judge my vow. "
)


def rand_scalar(rng: random.Random) -> Any:
    r = rng.random()
    if r < 0.2:
        return rng.randint(-5, 50)
    if r < 0.3:
        return round(rng.uniform(-10, 10), 3)
    if r < 0.4:
        return rng.choice([True, False])
    if r < 0.45:
        return None
    if r < 0.55:
        return LONG_TEXT[: rng.randint(40, len(LONG_TEXT))]
    return rng.choice(WORDS)


def rand_value(rng: random.Random, depth: int, next_id: List[int]) -> Any:
    r = rng.random()
    if depth > 3 or r < 0.5:
        return rand_scalar(rng)
    if r < 0.75:
        return [rand_value(rng, depth + 1, next_id) for _ in range(rng.randint(0, 7))]
    if r < 0.85:  # array of objects with ids
        items = []
        for _ in range(rng.randint(0, 6)):
            next_id[0] += 1
            items.append({"id": next_id[0], "name": rng.choice(WORDS), "v": rand_scalar(rng)})
        return items
    obj = {}
    for _ in range(rng.randint(0, 6)):
        obj[rng.choice(KEYS)] = rand_value(rng, depth + 1, next_id)
    return obj


def mutate(rng: random.Random, value: Any, next_id: List[int], depth: int = 0) -> Any:
    if isinstance(value, dict):
        out = {}
        keys = list(value)
        for k in keys:
            r = rng.random()
            if r < 0.15:
                continue  # removed
            if r < 0.5:
                out[k] = mutate(rng, value[k], next_id, depth + 1)
            else:
                out[k] = value[k]
        if rng.random() < 0.4:
            out[rng.choice(KEYS + ["new1", "new2"])] = rand_value(rng, depth + 1, next_id)
        return out
    if isinstance(value, list):
        items = [mutate(rng, v, next_id, depth + 1) if rng.random() < 0.3 else v for v in value]
        for _ in range(rng.randint(0, 3)):
            op = rng.random()
            if op < 0.3 and items:
                del items[rng.randrange(len(items))]
            elif op < 0.6:
                items.insert(rng.randint(0, len(items)), rand_value(rng, depth + 1, next_id))
            elif items:
                item = items.pop(rng.randrange(len(items)))
                items.insert(rng.randint(0, len(items)), item)
        return items
    if isinstance(value, str) and len(value) > 30 and rng.random() < 0.7:
        cut = rng.randrange(len(value))
        return value[:cut] + rng.choice([" brave new ", "", "!", " lazy "]) + value[cut + 5 :]
    if rng.random() < 0.6:
        return rand_scalar(rng)
    return value


OPTION_SETS: List[Dict[str, Any]] = [
    {},
    {"object_hash_key": "id"},
    {"object_hash_key": "id", "include_value_on_move": True},
    {"detect_move": False},
    {"object_hash_key": "id", "detect_move": False},
    {"match_by_position": True},
    {"match_by_position": False},
    {"object_hash_index": True},
    {"exclude": ["k2", "_t"]},
    {"omit_removed_values": True, "object_hash_key": "id"},
]
if HAVE_DMP:
    OPTION_SETS += [{"text_diff": True}, {"text_diff": True, "text_diff_min_length": 20, "object_hash_key": "id"}]


def make_scenarios(count: int, seed: int) -> List[Dict[str, Any]]:
    rng = random.Random(seed)
    scenarios = []
    for i in range(count):
        next_id = [0]
        left = rand_value(rng, 0, next_id)
        if rng.random() < 0.7:
            left = {"root": left, "list": rand_value(rng, 2, next_id), "objs": rand_value(rng, 3, next_id)}
        right = mutate(rng, copy.deepcopy(left), next_id)
        scenarios.append({"left": left, "right": right, "options": OPTION_SETS[i % len(OPTION_SETS)]})
    return scenarios


HANDPICKED: List[Dict[str, Any]] = [
    {"left": [1, 2, 3, 4, 5], "right": [5, 1, 2, 3, 4]},
    {"left": [1, 2, 3, 4, 5, 6, 7], "right": [7, 3, 1, 6, 2, 5, 4]},
    {"left": ["a", "b", "c", "d"], "right": ["d", "c", "b", "a"]},
    {"left": [1, 2, 3], "right": [1, 2, 3, 4, 5]},
    {"left": [1, 2, 3, 4, 5], "right": [1, 5]},
    {
        "left": [{"id": 1, "v": 1}, {"id": 2, "v": 2}, {"id": 3}],
        "right": [{"id": 3}, {"id": 1, "v": 9}],
        "options": {"object_hash_key": "id"},
    },
    {"left": [{"a": 1}, {"b": 2}], "right": [{"a": 2}, {"b": 2}, {"c": 3}]},
    {"left": [None, {"a": 1}], "right": [{"b": 1}, {"a": 1}]},
    {"left": {"a/b": 1, "c~d": [1, 2]}, "right": {"a/b": 2, "c~d": [2, 1]}},
    {"left": {"10": 1, "2": 2, "b": 3, "a": 4}, "right": {"10": 0, "2": 0, "b": 0, "a": 0, "1": 9}},
    {"left": 1, "right": "1"},
    {"left": True, "right": 1},
    {"left": [], "right": {}},
    {"left": None, "right": {"a": None}},
    {"left": {"x": [1, [2, [3, 4]]]}, "right": {"x": [1, [2, [4, 3, 5]]]}},
    {"left": LONG_TEXT, "right": LONG_TEXT.replace("lazy", "sleepy"), "options": {"text_diff": True}},
    {
        "left": {"t": LONG_TEXT * 3},
        "right": {"t": (LONG_TEXT * 3).replace("box", "crate")},
        "options": {"text_diff": True},
    },
    {"left": "short", "right": "shorter", "options": {"text_diff": True}},
]


def py_results(s: Dict[str, Any]) -> Dict[str, Any]:
    try:
        return _py_results(s)
    except Exception as exc:  # noqa: BLE001 - compared with the JavaScript error
        return {"error": repr(exc)}


def _py_results(s: Dict[str, Any]) -> Dict[str, Any]:
    options = s.get("options") or {}
    dp = make_patcher(options)
    res: Dict[str, Any] = {}
    delta = dp.diff(copy.deepcopy(s["left"]), copy.deepcopy(s["right"]))
    res["delta"] = delta
    if delta is not None:
        if not options.get("omit_removed_values"):
            res["reverse"] = dp.reverse(copy.deepcopy(delta))
            res["unpatched"] = dp.unpatch(copy.deepcopy(s["right"]), copy.deepcopy(delta))
        res["patched"] = dp.patch(copy.deepcopy(s["left"]), copy.deepcopy(delta))
        try:
            res["jsonpatch"] = jsonpatch.format(copy.deepcopy(delta))
        except ValueError:
            res["jsonpatch_error"] = True
    return res


def js_like(value: Any) -> Any:
    """Order every dict the way JavaScript orders object keys."""
    if isinstance(value, dict):
        return {k: js_like(value[k]) for k in js_key_order(value)}
    if isinstance(value, list):
        return [js_like(v) for v in value]
    return value


def check(scenarios: List[Dict[str, Any]]) -> None:
    scenarios = [s for s in scenarios if HAVE_DMP or not (s.get("options") or {}).get("text_diff")]
    js_results = run_js(scenarios)
    mismatches = []
    fixed: List[int] = []
    for i, (s, js) in enumerate(zip(scenarios, js_results)):
        py = py_results(s)
        if "error" in js and "error" not in py and py.get("unpatched") == s["left"]:
            # jsondiffpatch failed to unpatch (wrong reversed index); we did not.
            if js.get("delta") != py["delta"]:
                mismatches.append((i, "delta", s, py["delta"], js.get("delta")))
            fixed.append(i)
            continue
        if "error" in js or "error" in py:
            mismatches.append((i, "error", s, py.get("error"), js.get("error")))
            continue
        for key in ("delta", "reverse", "patched", "unpatched", "jsonpatch", "jsonpatch_error"):
            if py.get(key) != js.get(key):
                if (
                    key in ("reverse", "unpatched")
                    and js.get("unpatched") != s["left"]
                    and py["unpatched"] == s["left"]
                ):
                    # jsondiffpatch reversed this array delta wrongly (its unpatch
                    # does not give the original back); pyjsondiffpatch fixes that.
                    fixed.append(i)
                    continue
                mismatches.append((i, key, s, py.get(key), js.get(key)))
                break
        else:
            # Same key order too, so the JSON text is identical. JavaScript also
            # reorders integer-like keys inside the values a delta carries.
            py_json = json.dumps(js_like(py["delta"]), ensure_ascii=False, separators=(",", ":"))
            if js["delta_json"] != "null" and py_json != js["delta_json"]:
                mismatches.append((i, "delta key order", s, py_json, js["delta_json"]))
    assert not mismatches, mismatches[:3]
    # Only a few scenarios should hit the jsondiffpatch reverse bug.
    assert len(fixed) <= max(2, len(scenarios) // 10), fixed


def test_handpicked() -> None:
    check(HANDPICKED)


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_random_documents(seed: int) -> None:
    check(make_scenarios(240, seed))


def test_python_deltas_apply_in_javascript() -> None:
    scenarios = make_scenarios(120, 9)
    scenarios = [s for s in scenarios if HAVE_DMP or not (s.get("options") or {}).get("text_diff")]
    for s in scenarios:
        s["foreign_delta"] = make_patcher(s.get("options") or {}).diff(s["left"], s["right"])
    js_results = run_js([s for s in scenarios])
    for s, js in zip(scenarios, js_results):
        if s["foreign_delta"] is None:
            continue
        assert js["foreign_patched"] == s["right"] or (s["options"] or {}).get("omit_removed_values")
        if "foreign_unpatched" in js:
            assert js["foreign_unpatched"] == s["left"]


def test_roundtrip_property() -> None:
    """patch(left, diff(left, right)) == right and unpatch gives left back, for every option set."""
    for s in make_scenarios(400, 42):
        options = s.get("options") or {}
        if options.get("exclude") or (options.get("text_diff") and not HAVE_DMP):
            continue
        dp = make_patcher(options)
        delta = dp.diff(s["left"], s["right"])
        assert dp.patch(copy.deepcopy(s["left"]), copy.deepcopy(delta)) == s["right"]
        if not options.get("omit_removed_values"):
            assert dp.unpatch(copy.deepcopy(s["right"]), copy.deepcopy(delta)) == s["left"]
            assert dp.reverse(dp.reverse(delta)) == delta
