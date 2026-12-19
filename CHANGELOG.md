# Changelog

All notable changes to this project are listed here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses
[Semantic Versioning](https://semver.org/).

## [0.1.0] - 2026-12-19

### Added

- First release: a Python port of jsondiffpatch 0.7.7 (JavaScript).
- `diff`, `patch`, `unpatch`, `reverse` and `clone`, and `DiffPatcher` with
  `object_hash`, `match_by_position`, `detect_move`, `include_value_on_move`,
  `text_diff`, `text_diff_min_length`, `property_filter`, `clone_diff_values`
  and `omit_removed_values`.
- Array diffs with LCS and move detection; text diffs with diff-match-patch.
- JSON Patch (RFC 6902) formatter.
- `revive_dates` / `date_reviver` for ISO 8601 dates in parsed JSON.
- Tests that compare deltas and results with jsondiffpatch itself under Node.js.

### Fixed (compared with jsondiffpatch)

- Reversing a list delta with several inserts before a changed item gives the
  right index, so `unpatch` works where jsondiffpatch 0.7.7 fails.

[0.1.0]: https://github.com/Abdulmoueed6Alvi/pyjsondiffpatch/releases/tag/v0.1.0
