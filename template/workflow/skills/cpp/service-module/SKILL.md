---
name: service-module
description: Use when writing or repairing a backend service of __APP_NAME__ in C++.
---

# Shape of a service

- `src/Name.cpp` starts with its own header. The public functions stand in `namespace app`, the parts in an unnamed namespace above them.
- One function does one step, and its name says which. Most have under 25 lines. More than 60 lines are refused, and 400 in a file.
- Plan the files first, each below 300 lines. Large word tables go into `src/NameWords.cpp`, a part with its own purpose into `src/NamePart.cpp` with `"NamePart.hpp"`. Move code, never copy it.
- Use what the included headers already offer. Do not write a second version.
- A limit or fixed number of the specification is a `constexpr` with a name. A list of words is one table in one place.
- Decide in the order of the specification, with early returns. The code then reads like the specification.
- Write a comment only where the reason is not visible in the code.

# Rules only calculate

Code with the profile `rules` gets everything as an argument and returns a value. It uses no files, network, threads, clock, random numbers, log or global state. The same input always gives the same result.

# The compiler accepts no warnings

| Situation | Write |
| --- | --- |
| Text in the code | `u"text"_s` after `using namespace Qt::StringLiterals;`, and `u'x'` for one character. A plain `"text"` does not compile |
| `size()` and `indexOf()` | They return `qsizetype`. Convert once with `static_cast<int>` where an `int` is needed |
| Loop over a container | `for (const Entry& entry : entries)`. A temporary list needs a name first |
| Loop with an index | Only when the index itself is needed. Otherwise a range-based `for` |
| Search in a list | `std::ranges::any_of`, `all_of`, `find` with a projection such as `&Entry::id`. Compare the result with `end()` |
| Pattern | `static const QRegularExpression` inside the function. `\w`, `\b` and `\d` only know letters such as `ü` with `UseUnicodePropertiesOption` |
| Joining texts | `path + u'.' + name` or `path + u"..."_s`. A plain `u"..."` after `+` does not compile with the older Qt on GitHub |
| Unusual character in a pattern | `\x{2018}`, never `\u2018`: `QRegularExpression` does not know the second form |
| Whole text in a pattern | `\A...\z`. `$` also fits before a line break at the end, and a pattern without both also fits a part of the text |
| Text to number | `toInt(&ok)`, and look at `ok`. Without it, wrong or too large text becomes 0 |
| JSON | `QJsonObject` has `value(name)`. `QJsonArray` has `at(index)` and no `value()`. A class with such a member needs `#include` for it in its own header, a forward declaration is not enough |
| Time zone | `QTimeZone::utc()` or `QTimeZone(seconds)` in a `QDateTime`, with `#include <QTimeZone>`. The forms with `Qt::UTC` and `Qt::OffsetFromUTC` do not compile |
| Perhaps no value | `std::optional`. Check it before `*`. Never use an empty text for "none" when empty is a possible value, such as the path of a problem |
| `std::expected` | `return std::unexpected(Problem{...});` |
| Points, months, percent | Whole numbers. Multiply first and divide once at the end. Put each product in brackets: `(a * b) + c` |
| Switch over an enum | Name every value and leave out `default` |

Before you answer, look up every name that you use: it is a constant, function or member that exists with exactly this spelling, and it stands above the place that uses it.

# Speed

A text from outside can have a million characters. Do not call a function that reads the whole text inside a loop over characters, do not search the whole text again for each word, and do not remove from the start of a list again and again.
