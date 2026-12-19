# pyjsondiffpatch

Diff and patch JSON-like Python data: dicts, lists, strings, numbers. It finds
what changed between two values, gives you a small **delta**, and can apply
that delta (`patch`), undo it (`unpatch`) or turn it around (`reverse`).
Items that moved inside lists are detected as moves, not as delete + add.

It is a Python port of [jsondiffpatch](https://github.com/benjamine/jsondiffpatch),
the popular JavaScript library, and it uses **the same delta format**. A
delta made in Python can be applied, reversed or shown as a visual diff by
jsondiffpatch in the browser, and a delta from JavaScript works in Python.

```sh
pip install pyjsondiffpatch
pip install "pyjsondiffpatch[text]"   # optional: smart diffs for long strings
```

No required dependencies. Python 3.9+. Fully typed.

## Quick start

```python
from pyjsondiffpatch import diff, patch, unpatch, reverse, clone

left = {"name": "South America", "countries": ["Argentina", "Brazil", "Chile", "Peru"]}
right = {"name": "Sudamérica", "countries": ["Chile", "Argentina", "Brazil", "Peru", "Uruguay"]}

delta = diff(left, right)
# {'name': ['South America', 'Sudamérica'],
#  'countries': {'4': ['Uruguay'], '_t': 'a', '_2': ['', 0, 3]}}

patch(clone(left), delta) == right     # True
unpatch(clone(right), delta) == left   # True
reverse(delta)                         # the delta from right to left
```

`diff` returns `None` when the values are equal. Like jsondiffpatch, `patch`
and `unpatch` change dicts and lists in place, so pass `clone(value)` when
you want to keep the original.

## Delta format

The format is jsondiffpatch's, and it is plain JSON:

| Change | Delta |
| --- | --- |
| added | `[new_value]` |
| modified | `[old_value, new_value]` |
| deleted | `[old_value, 0, 0]` |
| inside an object | `{"key": <delta>, ...}` |
| inside a list | `{"_t": "a", "3": <delta at new index>, "_1": <delta at old index>}` |
| moved in a list | `"_<old index>": ["", <new index>, 3]` |
| text diff | `[<unified diff text>, 0, 2]` |

See jsondiffpatch's [delta format documentation](https://github.com/benjamine/jsondiffpatch/blob/master/docs/deltas.md)
for the details.

## Matching objects in lists

To tell which objects in two lists are "the same" object, give an
`object_hash`. Without it, objects are matched by position.

```python
from pyjsondiffpatch import DiffPatcher

dp = DiffPatcher(object_hash=lambda item, index: item.get("id"))

dp.diff(
    [{"id": 1, "name": "a"}, {"id": 2, "name": "b"}, {"id": 3, "name": "c"}],
    [{"id": 3, "name": "c"}, {"id": 1, "name": "A"}, {"id": 2, "name": "b"}],
)
# {'1': {'name': ['a', 'A']}, '_t': 'a', '_2': ['', 0, 3]}   item 3 moved, item 1 renamed
```

## Options

```python
DiffPatcher(
    object_hash=None,            # fn(item, index) -> key, to match objects in lists
    match_by_position=None,      # match objects by position when there is no object_hash
    detect_move=True,            # detect items that moved inside lists
    include_value_on_move=False, # keep the moved value in move deltas
    text_diff=False,             # line/character diffs for long strings (needs the [text] extra)
    text_diff_min_length=60,     # shorter strings are replaced whole
    property_filter=None,        # fn(name, context) -> False to ignore a property
    clone_diff_values=False,     # copy values into the delta (True or a copy function)
    omit_removed_values=False,   # smaller deltas without old values (cannot be reversed)
)
```

`property_filter` gets the property name and a `DiffContext` with `left`,
`right`, `parent` and `child_name`, so you can ignore, for example, every
property that starts with `$`, or one property only at a given place.

## Text diffs

With `text_diff=True`, strings of 60 characters or more get a compact text
diff (made with [diff-match-patch](https://pypi.org/project/diff-match-patch/))
instead of being stored whole:

```python
long_text = "The quick brown fox jumps over the lazy dog. Pack my box with five dozen liquor jugs."
dp = DiffPatcher(text_diff=True)
dp.diff(long_text, long_text.replace("lazy", "sleepy"))
# ['@@ -32,11 +32,13 @@\n the \n-laz\n+sleep\n y do\n', 0, 2]
```

## JSON Patch (RFC 6902)

Turn a delta into standard JSON Patch operations:

```python
from pyjsondiffpatch import diff
from pyjsondiffpatch.formatters import jsonpatch

jsonpatch.format(diff({"a": 1, "b": [1, 2, 3]}, {"a": 2, "b": [3, 1, 2, 4]}))
# [{'op': 'replace', 'path': '/a', 'value': 2},
#  {'op': 'move', 'from': '/b/2', 'path': '/b/0'},
#  {'op': 'add', 'path': '/b/3', 'value': 4}]
```

The operations can be applied with any JSON Patch library (the tests check
them with [jsonpatch](https://pypi.org/project/jsonpatch/)). Text diffs cannot
be expressed in JSON Patch, so leave `text_diff` off when you need this.

## Showing a diff in the browser

Because the delta format is the same, jsondiffpatch's visual HTML formatter
can display deltas made in Python. [`examples/browser_viewer.html`](examples/browser_viewer.html)
loads a `delta.json` and `left.json` written by Python and renders them. See
also [`examples/audit_log.py`](examples/audit_log.py), which stores a record's
history as deltas and rebuilds any version.

## Dates, patterns and other values

- `datetime` and `date` values are compared by value. JSON has no dates, so
  `revive_dates(json.loads(text))` turns ISO 8601 strings back into datetimes,
  like jsondiffpatch's `dateReviver`.
- Compiled regular expressions are compared like JavaScript RegExps.
- Tuples are treated as lists. Other objects (sets, custom classes) are compared
  with `==` and replaced whole when they differ. Functions raise `TypeError`.

## Compatibility with jsondiffpatch

pyjsondiffpatch follows jsondiffpatch 0.7.7. Its tests run jsondiffpatch itself
under Node.js on hundreds of random documents, with every option, and check
that the delta (including the order of its keys, so the JSON text is the
same), the reversed delta, the patched and unpatched values and the JSON Patch
operations are all identical. They also check that deltas made in Python are
applied correctly by jsondiffpatch.

Differences:

- **A fix:** jsondiffpatch sometimes reverses list deltas wrongly when items
  were inserted before a changed item, and its `unpatch` then fails.
  pyjsondiffpatch computes the reversed index correctly.
- Objects with a `_t` key cannot be patched (that key marks list deltas). jsondiffpatch
  silently produces wrong data; pyjsondiffpatch raises `PatchError`.
- Text diffs are identical for text in the Basic Multilingual Plane. For text with
  emoji or other characters beyond it, positions are counted differently
  (code points instead of UTF-16 units). The deltas still apply on both sides,
  as long as there are not hundreds of such characters before a change.
- Python `True`/`False` are not numbers here: `diff(True, 1)` is `[True, 1]`,
  as in JavaScript.

## Development

```sh
pip install -e ".[dev]"
pytest                                   # unit tests
(cd tests/js && npm install) && pytest   # plus the comparison with jsondiffpatch
ruff check . && ruff format --check . && mypy
```

## License

MIT, © 2026 Abdul Moueed Alvi. pyjsondiffpatch is a port of jsondiffpatch by
Benjamin Eidelman, also MIT licensed; both notices are in [LICENSE](LICENSE).
