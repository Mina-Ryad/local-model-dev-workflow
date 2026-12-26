---
name: static-analysis
description: Use when correcting findings of clang-tidy or qmllint in __APP_NAME__.
---

# Static analysis

The line number is where the program noticed the problem. The cause can be earlier.

| Check | Usual correction |
| --- | --- |
| `bugprone-use-after-move` | Read the value before `std::move`, or do not move |
| `bugprone-narrowing-conversions` | Choose one type for the whole calculation. Convert once with `static_cast` at the border |
| `bugprone-unchecked-optional-access` | Check the optional on the same path, or use `value_or` |
| `clang-analyzer-*` | Follow the reported path step by step. It shows how the bad value arises |
| `performance-unnecessary-copy-initialization`, `performance-for-range-copy` | `const auto&` |
| `readability-redundant-casting` | Remove the cast |
| `Quick.layout-positioning` | Inside a layout use `Layout.preferredWidth` or `implicitWidth`, not `width` |
| `unqualified` | Give the item an `id` and write `id.property`. In a delegate declare `required property` |

Layout is not your task. `clang-format` lays out every C++ file by itself.
