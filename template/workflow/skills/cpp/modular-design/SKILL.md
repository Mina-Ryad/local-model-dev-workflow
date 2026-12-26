---
name: modular-design
description: Use when writing or reviewing __APP_NAME__ code that has to stay easy to extend.
---

# Modular design

- One class has one job. The model decides, the list model holds rows, the page shows. A page contains no rules.
- Split a page into a second QML file, or a model into a second class, when a part has its own data and purpose.
- Depend on interfaces and public headers, never on another screen. Everything a class needs is handed to it from outside.
- Keep rules in small pure functions in an unnamed namespace. They are easy to test, reuse and move to `libs/domain` later.
- Put choices that will grow, such as filters, sort orders or states, in one table or one enum, so that a new one is added in one place.

Use the pattern that is already in the code when its situation comes up:

| Situation | Pattern |
| --- | --- |
| Rows for QML | Model/View with `QAbstractListModel` |
| Something changed | Observer with signals and slots |
| Data from a replaceable place | Interface plus implementation, like `SnapshotSource` |
| Several ways to do one step | Strategy: a table of functions or a small interface |
| Filter or sort without copying rows | Proxy with `QSortFilterProxyModel` |

Name the situation before you add a pattern. Without one, a plain function is the better design. Do not add empty hooks, unused interfaces or settings for features that do not exist.
