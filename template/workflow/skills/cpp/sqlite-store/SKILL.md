---
name: sqlite-store
description: Use when writing or repairing code of __APP_NAME__ that reads or saves the encrypted data store.
---

# The parts

| Part | What it does | Never |
| --- | --- | --- |
| `Database` | Opens the file, runs commands, saves together or not at all | A second connection, `sqlite3_...` or a file class in your code |
| `RecordCipher` | Seals and opens content for one place | An unsealed value in a table, a place that leaves out a part |
| `StoreTables.hpp` | The tables | Another table or column |
| `writeRecord()`, `readRecord()` | A record as JSON and back | JSON for a record written by hand |

# Commands

- A command is a literal in the call: `database.write("DELETE FROM records WHERE kind = ? AND id = ?", {kind, id})`. Text that is put together does not compile. Each value is a `?`.
- Values are `qint64`, `QString` or `QByteArray`. Write `qint64{most}` for an `int`. A list of rows comes with `ORDER BY`.
- Insert or replace in one step with `INSERT ... ON CONFLICT (...) DO UPDATE SET x = excluded.x`. Never use `REPLACE`: it removes the old row first, and its links go with it.
- `read()` gives each row to a function. Copy what you need out of the row. A `Row` is not valid after the function returns.
- No `PRAGMA`, `ATTACH` or `VACUUM`. `Database` has a function for what is allowed.

# Errors

Every function returns `StoreResult`. Look at each result before the next step:

```cpp
if (const auto saved = database.write(...); !saved)
    return std::unexpected(saved.error());
```

- A `StoreResult<void>` can be returned as it is: `if (auto saved = ...; !saved) return saved;`
- A new error is `return failed(StoreErrorKind::Damaged, where);`. `where` names a record or a field. It never holds the content of a field, because it goes into logs.
- The function for `read()` cannot return an error. Keep the first one in a variable outside, do nothing for the rows after it, and look at the result of `read()` first and at your variable second.
- "There is no such row" is `std::nullopt`, not an error, unless the specification says so.
- Never catch an error only to go on, and never replace `Damaged` or `KeyLost` by an empty result. The app would show an empty list and save it over the real data.

# Together

- Everything that belongs to one change runs inside one `database.together([&]() -> StoreResult<void> { ... })`. It takes all of it back when the function returns an error.
- Do not call `together()` inside another one. `readTogether()` may stand inside both: it then belongs to the outer one.
- A link to a missing record is found when `together()` ends. Do not look for it yourself.
- Variables outside may hold values of a change that was taken back. Return them only after `together()` succeeded.

# Whole files

- Windows cannot move or remove an open file. A `Database`, `SealedRows` or store closes its file when it is destroyed. Let a function of its own do that work and return plain values. Move or discard the file after it.
- Every error on the way discards the unfinished file. The final name comes last.

# What the compiler and clang-tidy ask for

| Situation | Write |
| --- | --- |
| Lambda without parameters | `[&] -> StoreResult<void> { ... }`, without empty brackets |
| A result that is returned at the end | `auto json`, not `const auto json`, so that it can be moved |
| An object of a class that cannot be copied, such as `Secret`, `Database` or `SealedRows` | `std::move(key)`. The variable must not be `const`, and it is not used again |
| A class with a private constructor, in its own `open()` | `return std::unique_ptr<SqliteStore>(new SqliteStore(std::move(*rows)));`. `std::make_unique` cannot call it |
| A value inside `StoreResult<std::optional<T>>` | `**result` or `(*result)->field`, after both checks |
| A bitwise or numeric place in a seal | `QByteArray::number(version)` |
