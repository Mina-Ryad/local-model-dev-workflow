---
name: qt-screen-model
description: Use when writing the C++ model behind a __APP_NAME__ screen.
---

# Screen models

- One `QObject` class per screen with `QML_ELEMENT`, a `REQUIRED` `workspace` property and one `changed()` signal for all derived values.
- Store the workspace in a `QPointer`. When it changes, disconnect the old one, connect `Workspace::snapshotChanged`, then rebuild.
- `rebuild()` reads `workspace->snapshot()` once and computes everything. Getters only return stored values.
- Do not mark a `QML_ELEMENT` class `final`. Qt derives from it.
- Thousands of records must stay fast. Build a `QHash` by id instead of searching a list for every row.
- Lists go to QML as a `QAbstractListModel` owned by the screen model and exposed as a `CONSTANT` pointer. Reuse a list model of `libs/ui` when the rows fit.
- In a list model: reset around every change, return an invalid `QVariant` for unknown roles, and never expose a role named `id` or `index`.
- Filters and selections are writable properties. Keep a selection valid after new data arrives, or clear it.
- Text for people comes from `tr()` with `%1`. Never build sentences from pieces. Word counts so that they fit 1 and many, such as "Problems: %1".
- Write `QStringLiteral("x")` or `QLatin1String("x")`. Plain string literals do not convert to `QString` here.
- Enums that QML compares use `enum class` with `Q_ENUM`.
- In a `switch` over an enum list every value and no `default`.
