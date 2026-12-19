"""Convert a delta into JSON Patch (RFC 6902) operations, like jsondiffpatch's jsonpatch formatter.

>>> from pyjsondiffpatch import diff
>>> from pyjsondiffpatch.formatters import jsonpatch
>>> jsonpatch.format(diff({"a": 1, "tags": ["x"]}, {"a": 2, "tags": ["x", "y"]}))
[{'op': 'replace', 'path': '/a', 'value': 2}, {'op': 'add', 'path': '/tags/1', 'value': 'y'}]
"""

from __future__ import annotations

from typing import Any, Dict, List

from .._diffpatcher import Delta
from .._moves import move_ops_from_position_deltas
from .._util import js_key_order

__all__ = ["format", "format_property_name"]

Operation = Dict[str, Any]


def format_property_name(name: Any) -> str:
    """Escape a property name for a JSON Pointer (``~`` -> ``~0``, ``/`` -> ``~1``)."""
    if not isinstance(name, str):
        return str(name)
    if "/" not in name and "~" not in name:
        return name
    return name.replace("~", "~0").replace("/", "~1")


def format(delta: Delta) -> List[Operation]:  # noqa: A001 - same name as jsondiffpatch
    """The JSON Patch operations equivalent to ``delta``.

    Raises ``ValueError`` for text diffs, which JSON Patch cannot express
    (create the DiffPatcher without ``text_diff``).
    """
    ops: List[Operation] = []
    stack: List[Dict[str, Any]] = [{"path": "", "delta": delta}]
    while stack:
        current = stack.pop()
        d = current["delta"]
        if not d:
            break
        path = current["path"]
        if isinstance(d, (list, tuple)):
            if len(d) == 1:
                ops.append({"op": "add", "path": path, "value": d[0]})
            if len(d) == 2:
                ops.append({"op": "replace", "path": path, "value": d[1]})
            if len(d) > 2 and d[2] == 0:
                ops.append({"op": "remove", "path": path})
            if len(d) > 2 and d[2] == 2:
                raise ValueError("JSONPatch (RFC 6902) doesn't support text diffs, disable the text_diff option")
        elif d.get("_t") == "a":
            deletes: List[int] = []
            index_delta: List[Dict[str, int]] = []
            inserts: List[Dict[str, Any]] = []
            updates: List[Dict[str, Any]] = []
            for raw_key in js_key_order(d):
                key = str(raw_key)
                if key == "_t":
                    continue
                item = d[raw_key]
                if key[:1] == "_":
                    index = int(key[1:])
                    if not item:
                        continue
                    if not isinstance(item, (list, tuple)):
                        updates.append({"to": index, "delta": item})
                    elif len(item) == 3:
                        if item[2] == 3:
                            index_delta.append({"from": index, "to": item[1]})
                        elif item[2] == 0:
                            deletes.append(index)
                else:
                    index = int(key)
                    if item:
                        if not isinstance(item, (list, tuple)):
                            updates.append({"to": index, "delta": item})
                        elif len(item) == 1:
                            inserts.append({"to": index, "value": item[0]})
                        elif len(item) == 2:
                            updates.append({"to": index, "delta": item})
                        elif len(item) == 3 and item[2] == 3:
                            raise ValueError(
                                "JSONPatch (RFC 6902) doesn't support text diffs, disable the text_diff option"
                            )
            inserts.sort(key=lambda i: i["to"])
            deletes.sort(reverse=True)
            for index in deletes:
                ops.append({"op": "remove", "path": f"{path}/{index}"})
                for move in index_delta:
                    if index < move["from"]:
                        move["from"] -= 1
            if index_delta:
                for insert in reversed(inserts):
                    for move in index_delta:
                        if insert["to"] < move["to"]:
                            move["to"] -= 1
                for move_op in move_ops_from_position_deltas(index_delta):
                    ops.append({"op": "move", "from": f"{path}/{move_op['from']}", "path": f"{path}/{move_op['to']}"})
            for insert in inserts:
                ops.append({"op": "add", "path": f"{path}/{insert['to']}", "value": insert["value"]})
            stack_updates = []
            for update in updates:
                item = update["delta"]
                if isinstance(item, (list, tuple)):
                    if len(item) == 2:
                        ops.append({"op": "replace", "path": f"{path}/{update['to']}", "value": item[1]})
                else:
                    stack_updates.append({"path": f"{path}/{update['to']}", "delta": item})
            stack.extend(reversed(stack_updates))
        else:
            for key in reversed(js_key_order(d)):
                stack.append({"path": f"{path}/{format_property_name(key)}", "delta": d[key]})
    return ops
