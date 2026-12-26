---
name: pattern-review
description: Use when judging whether __APP_NAME__ code can grow.
---

# What makes code hard to extend

Think of three changes that are likely here: one more kind of row, one more filter, one more source of data. For each, count the places that must change. More than two is a finding.

1. A class with two jobs, or a page that decides something.
2. The same rule or list in two places.
3. A direct dependency on a concrete class where the app already has an interface, or on another screen.
4. A chain of conditions over a kind that will grow.
5. A pattern that costs more than it gives: an interface with one user, a hook that nobody calls.

Do not ask for a pattern because it is well known. Name the change that it makes easier. Leave out style, naming and speed.
