"""Longest common subsequence, as jsondiffpatch computes it (same tie breaking)."""

from __future__ import annotations

from typing import Any, Callable, List, Sequence, Tuple

MatchFn = Callable[[Sequence[Any], Sequence[Any], int, int, Any], bool]


def lcs(array1: Sequence[Any], array2: Sequence[Any], match: MatchFn, context: Any) -> Tuple[List[int], List[int]]:
    """Return the matched indices in ``array1`` and ``array2``."""
    len1, len2 = len(array1), len(array2)
    matrix = [[0] * (len2 + 1) for _ in range(len1 + 1)]
    for x in range(1, len1 + 1):
        row, before = matrix[x], matrix[x - 1]
        for y in range(1, len2 + 1):
            if match(array1, array2, x - 1, y - 1, context):
                row[y] = before[y - 1] + 1
            else:
                row[y] = max(before[y], row[y - 1])

    indices1: List[int] = []
    indices2: List[int] = []
    i1, i2 = len1, len2
    while i1 != 0 and i2 != 0:
        if match(array1, array2, i1 - 1, i2 - 1, context):
            indices1.append(i1 - 1)
            indices2.append(i2 - 1)
            i1 -= 1
            i2 -= 1
        elif matrix[i1][i2 - 1] > matrix[i1 - 1][i2]:
            i2 -= 1
        else:
            i1 -= 1
    indices1.reverse()
    indices2.reverse()
    return indices1, indices2
