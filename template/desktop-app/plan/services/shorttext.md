# Short text

Module `domain`, header `ShortText.hpp`. A row of a list has room for one line, so a longer text is shortened.

Examples: `libs/domain/tests/data/shorttext.json`. Their input is `text` and `most`, their result the short text.

A character here is one `QChar`. **The line** is the text as `simplified()`.

1. `most` is 0 or negative: the result is empty.
2. The line has at most `most` characters: the result is the line.
3. `most` is 1: the result is `…`.
4. Otherwise the result is a part of the line and `…`, together at most `most` characters. **The part** begins as the first `most - 1` characters of the line:
   - The character of the line right after the part is a space: the part stays as it is.
   - Otherwise, the part contains a space: it ends before its last space. The space itself is left out.
   - Otherwise the first word is too long for the row, and the part stays cut inside the word. When its last `QChar` is a high surrogate, this one is left out too, because half a character cannot be shown.
