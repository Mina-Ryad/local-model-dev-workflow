# Architecture

__APP_PURPOSE__ [PRODUCT.md](PRODUCT.md) describes the goal, and [CODING.md](CODING.md) the rules for code. The local model reads this document with every screen, so keep it short and true.

## Folders

```
apps/main         The program: reads options, creates the objects, opens the window. Planned
libs/domain       Records and rules. Qt Core only
libs/storage      Reads and saves data. The only place that knows file formats. Planned
libs/ui           Loaded data, navigation, theme, shared controls and list models. Planned
libs/shell        The main window and sidebar. Planned
screens/<name>    One screen: model, page and tests
tests             Tests of the assembled app, and helpers for module tests
cmake             Build helpers used by every module
```

Every module has the same layout: `include/app/<module>` for public headers, `src`, `qml`, `tests` and one `CMakeLists.txt`. Screens have no public headers.

The names in the code are the same in every project: the namespace is `app`, the CMake functions begin with `app_`, and the QML modules with `App.`. The build program relies on them. Only the program file carries the name of the product.

## Dependencies

```
domain <- storage <- ui <- shell
                      ^
                      screens/<name>
```

A module uses only the modules to its left. Screens never use each other. The window loads a screen by address, so it builds and runs without any of them.

[Add the modules of this app, what each one holds and what it may use.]

## Data flow

[From the source of the data to the screen, and from a click back to the data.]

## Design patterns

| Pattern | Where | What it makes easy |
| --- | --- | --- |
| Interface and implementation | A place where data comes from | Another place, without changing a screen |
| Observer | Loaded data and the screen models | A new screen updates itself |
| Model/View | The screen models and their pages | Rules are tested without a window |
| Dependency injection | The main program creates the objects and hands them over | Tests use stand-ins instead of files |

## Decisions

| Decision | Reason |
| --- | --- |
| One QML module per screen | A screen can be written, tested and removed on its own |
| `std::expected<T, Error>` for expected failures | Standard C++23, no hand-written result type |
| Results in `plan/acceptance` and `plan/hidden` | Whoever writes a part does not decide alone whether it is right |

## Safety rules

- Text from outside is always shown as plain text, never as HTML.
- Error messages name a file or a field, never the content of a field.
- [Which module may use the network, start programs or write files. All others may not.]
