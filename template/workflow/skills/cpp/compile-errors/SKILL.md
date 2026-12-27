---
name: compile-errors
description: Use when a __APP_NAME__ build or test run failed.
---

# Reading a failure

Fix the first error in the first file, then look again.

| Message | Usual cause |
| --- | --- |
| `QString(const char*)` is private | Use `QStringLiteral` or `tr` |
| cannot derive from `final` base | Remove `final` from a `QML_ELEMENT` class |
| undefined reference to `vtable` | `Q_OBJECT` is missing, or a declared function has no body |
| no matching function for `connect` | Signal and slot arguments differ |
| `X is not a type` in QML | Missing import, or the file name does not match the type |
| `Required property x was not initialized` | The role name differs from the `required property` name |
| `Binding loop detected` | Two sizes depend on each other. Set one with `Layout.preferred*` or `implicit*` |
| `Cannot read property of null` | The page used an object before it existed. Guard it or pass it as required |
| QSignalSpy wait returned false | The signal came before the wait began. Create the spy first |

# Messages of the app test

| Message | What to do |
| --- | --- |
| `NotesModel, check 2: total is "8" but must be "8 notes"` | Step 2 of the acceptance checks. Correct the model |
| `there is no property x`, `has no role x` | Use the name from the specification |
| `this text sticks out at the side` | Give the text `Layout.fillWidth` and wrap or elide it. Avoid fixed widths that do not fit 620 pixels |
| `needs an Accessible.name` | Name the control |
| `cannot be reached with the Tab key` | Remove `focusPolicy: Qt.NoFocus` or set `activeFocusOnTab: true` |
| `is too slow` | Rebuild once per snapshot. Look up records in a `QHash`, not in nested loops |

The app test also opens every screen in both themes and fails on any QML warning.
