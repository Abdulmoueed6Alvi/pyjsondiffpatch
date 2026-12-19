"""Keep an audit log of changes to a record as small deltas, and rebuild any version.

Run: python examples/audit_log.py
"""

import json

from pyjsondiffpatch import DiffPatcher, clone

dp = DiffPatcher(object_hash=lambda item, index: item.get("sku"))

versions = [
    {"customer": "Ada", "status": "open", "items": [{"sku": "A1", "qty": 1}, {"sku": "B2", "qty": 2}]},
    {"customer": "Ada", "status": "paid", "items": [{"sku": "A1", "qty": 3}, {"sku": "B2", "qty": 2}]},
    {"customer": "Ada L.", "status": "shipped", "items": [{"sku": "B2", "qty": 2}, {"sku": "A1", "qty": 3}]},
]

# Store the first version and one delta per change.
log = [dp.diff(old, new) for old, new in zip(versions, versions[1:])]
for i, delta in enumerate(log, 1):
    print(f"change {i}:", json.dumps(delta))

# Rebuild the latest version from the first one ...
doc = clone(versions[0])
for delta in log:
    doc = dp.patch(doc, delta)
assert doc == versions[-1]

# ... and step back to the first one from the latest.
for delta in reversed(log):
    doc = dp.unpatch(doc, delta)
assert doc == versions[0]
print("rebuilt every version")
