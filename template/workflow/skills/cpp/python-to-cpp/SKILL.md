---
name: python-to-cpp
description: Use when porting a __APP_NAME__ Python module to C++.
---

# Porting

- List the public functions first. Each gets one C++ function with the same meaning.
- The recorded results are the specification. Match them exactly, including order, rounding and empty cases.
- Python details that change results: `strip()` removes all Unicode spaces, `lower()` differs from `casefold()`, `sorted()` is stable, `round()` rounds halves to even, `//` rounds down, `dict` keeps insertion order, and slices never fail.
- `re` becomes `QRegularExpression`. Turn on `UseUnicodePropertiesOption` when the pattern has `\w`, `\b` or `\s`. Check greedy matching and the meaning of `$`.
- JSON hashes need the same key order, separators and escaping as `json.dumps` in the Python source.
- A raised exception becomes `std::unexpected` with an error kind. No exceptions cross a public function.
- Time, files, network and storage arrive as interfaces, so tests use fakes.
- Load the recorded cases from the test resource and compare all of them in one parameterized test. Name the case in the failure message.
