---
name: code-review
description: Use when reviewing a finished __APP_NAME__ slice.
---

# What to look for

1. Something the specification asks for is missing or different.
2. Wrong result: boundaries of filters, sorting, empty values, new data while something is selected.
3. A pointer or reference that outlives its object. A signal connected twice or never disconnected.
4. Text that misleads: a wrong count, a missing empty state, an action that does nothing.
5. Something that cannot be reached or understood by keyboard or screen reader.
6. Rules inside a page, a class with two jobs, or a dependency on another screen. Quote the line.
7. A test that would still pass if the feature were broken.

Do not report personal style, possible future needs, extra comments, or anything you cannot quote. Say when a problem happens. If you cannot describe a situation in which it goes wrong, leave it out.
