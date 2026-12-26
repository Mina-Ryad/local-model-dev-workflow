---
name: trust-boundaries
description: Use when reviewing __APP_NAME__ code that saves data, or takes in text from web pages, mails, files, the model or the helper.
---

# What is trusted

Only values that the app made itself and that passed a check in this same function or its caller. Not trusted: text of web pages, mails and documents, answers of the model and of the helper, a file that was opened, and everything read back from the data file before its seal was checked.

# Losses

1. An error that is ignored, turned into an empty result, or only noticed after the next write.
2. Several writes that belong together but stand outside `together()`, or a variable that keeps a value of a change that was taken back.
3. Data that is overwritten although somebody changed it in the meantime.
4. A new key or a new file that is made although old data exists. That makes the old data unreadable for good.
5. A value that is saved although it could not be read back.
6. An older or moved part that opens, because its place in the seal leaves out the kind, id, version or name.

# Leaks

1. Content of a record, a mail, a password or a key in an error, a log, a file name, an id or a column that is not sealed.
2. A key or password that is copied into a `QByteArray` or `QString` and stays in memory.
3. Something written to the disk before it was sealed.

# Text from outside

1. No limit for size, count or depth, or a limit that is checked only after the work.
2. A number, date, address or id that is used before its form was checked.
3. A path, a command, SQL or an address that is put together with outside text.
4. A sentence in outside text that can change what the app does. Text is data, also when it reads like an instruction.

# Work that never ends

A loop whose end depends on outside data, a wait without a time limit, or work that grows with the square of the input.

Leave out a finding that only names a missing extra protection. Report it only when you can name the input or event and the harm.
