---
name: service-review
description: Use when reviewing a finished backend service of __APP_NAME__.
---

# What to look for

1. A rule of the specification that the code leaves out, or does in another order.
2. A value on the limit, an empty list or text, the same entry twice, an entry that points to nothing.
3. Text: another case, an umlaut, `ß`, a line break inside a phrase, two kinds of dash, a word that only contains the term.
4. Numbers: a conversion such as `toInt()` whose failure is not looked at, so that wrong text counts as 0, rounding, a division before a multiplication, a division by zero, an `int` that is too small.
5. Data that is trusted although the specification says to check it. When in doubt, the app must rather ask the person than count something as proven.
6. Behaviour that the specification does not name, or a value that only fits one of the examples.
7. Work that grows with the square of the text length.
8. Two rules that are broken at once: the answer must be the one that the order of the specification gives.
9. A refused change that has already altered something, or a changed entry that takes others with it.
10. Lists: equal entries must keep the order that the specification names, and no result may depend on the order in a hash.
11. Time: a value exactly on the last day, another time zone, a start after the end.

Do not report personal style, possible future needs, extra comments, or anything you cannot quote. Give one input for each finding and check with the code that it really goes wrong. If you cannot find such an input, leave the finding out. A finding that rests on what a function of Qt or C++ does needs a line of the given tests or the documented behaviour as proof. `fromString()` of a date or time, for example, returns an invalid value for a day or hour that does not exist.
