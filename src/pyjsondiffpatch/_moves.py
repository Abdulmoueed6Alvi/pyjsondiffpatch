"""Turn array position deltas into a sequence of single moves (for JSON Patch)."""

from __future__ import annotations

from typing import Dict, List, Optional, Tuple

Move = Dict[str, int]


def move_ops_from_position_deltas(index_delta: List[Move]) -> List[Move]:
    """Moves that, applied one after another, take each item from ``from`` to ``to``."""
    ops: List[Move] = []
    pending = [dict(d) for d in index_delta]
    extra_count = 0
    while pending:
        nxt, extra = _pick_next_move(pending)
        if nxt["from"] != nxt["to"]:
            ops.append({"from": nxt["from"], "to": nxt["to"]})
            for delta in pending:
                if nxt["from"] == delta["from"]:
                    raise ValueError("trying to move the same item twice")
                if nxt["from"] < delta["from"]:
                    delta["from"] -= 1
                if nxt["to"] <= delta["from"]:
                    delta["from"] += 1
        if extra is not None:
            extra_count += 1
            if extra_count > 100:
                raise ValueError("failed to apply all array moves")
            pending.append(extra)
    return ops


def _pick_next_move(deltas: List[Move]) -> Tuple[Move, Optional[Move]]:
    if not deltas:
        raise ValueError("no more moves to make")
    if len(deltas) == 1:
        return deltas.pop(0), None

    leftmost_to, leftmost_to_i = deltas[0], -1
    rightmost_to, rightmost_to_i = deltas[0], -1
    for i, move in enumerate(deltas):
        if leftmost_to_i < 0 or move["to"] < leftmost_to["to"]:
            leftmost_to, leftmost_to_i = move, i
        if rightmost_to_i < 0 or move["to"] > rightmost_to["to"]:
            rightmost_to, rightmost_to_i = move, i

    leftmost_from, leftmost_from_i = deltas[0], -1
    rightmost_from, rightmost_from_i = deltas[0], -1
    for i, move in enumerate(deltas):
        if i != leftmost_to_i and (leftmost_from_i < 0 or move["from"] < leftmost_from["from"]):
            leftmost_from, leftmost_from_i = move, i
        if i != rightmost_to_i and (rightmost_from_i < 0 or move["from"] > rightmost_from["from"]):
            rightmost_from, rightmost_from_i = move, i

    if (
        leftmost_from_i < 0
        or leftmost_to["to"] < leftmost_from["from"]
        or (leftmost_to["to"] < leftmost_to["from"] and leftmost_to["to"] == leftmost_from["from"])
    ):
        return deltas.pop(leftmost_to_i), None
    if (
        rightmost_from_i < 0
        or rightmost_to["to"] > rightmost_from["from"]
        or (rightmost_to["to"] > rightmost_to["from"] and rightmost_to["to"] == rightmost_from["from"])
    ):
        return deltas.pop(rightmost_to_i), None

    move = deltas.pop(leftmost_from_i)
    future_shift = sum((-1 if m["to"] < move["to"] else 0) + (1 if m["from"] < move["to"] else 0) for m in deltas)
    corrected_to = move["to"] + future_shift
    return {"from": move["from"], "to": corrected_to}, {"from": corrected_to, "to": move["to"]}
