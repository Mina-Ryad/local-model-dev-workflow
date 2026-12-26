---
name: spec-tests
description: Use when writing test cases for a __APP_NAME__ service from its specification alone.
---

# Where mistakes hide

Look for each of these in the specification, and write a case where a sentence decides the result:

1. **Limits.** For "at least 80", the values 79, 80 and 81. For a maximum length or number: exactly the maximum and one more.
2. **Order of checks.** An input that breaks two rules at once. Only the order in the specification says which answer comes.
3. **Order of results.** Two entries that are equal in the first criterion, given in the wrong order. Entries that are equal in everything keep their order.
4. **Nothing.** An empty list, an empty text, only spaces, a value that is not set.
5. **Twice.** The same entry two times, the same change asked for again, two entries that differ only in case or spaces.
6. **Pointing to nothing.** An id that does not exist, or that belongs to another kind of entry.
7. **What must stay.** When a change is refused, nothing else may have changed. When one entry changes, the entries next to it stay as they were.
8. **Time.** A day exactly on the limit, a time in another time zone, a start after the end, a clock that went back.
9. **Text of strangers.** Umlauts, `ß`, a line break inside a phrase, a very long word, `<b>`, an address that only looks like the right one.
10. **Exceptions.** For every "unless", "except" and "only when": one case for each side.

# Form

- Include the header of the service and `<gtest/gtest.h>`. Use the same helpers and the same way to make inputs as the given test. Copy a small helper into an unnamed namespace when you need it, and use every helper that you write.
- `TEST(NameSpec, SaysWhatTheSentenceSays)`. When the given test uses a fixture, write `TEST_F(ItsFixture, SpecSaysWhatTheSentenceSays)`.
- Above each case stands the sentence that decides it, as a comment: `// "At least 80 points" includes 80.`
- One case shows one sentence. Build the smallest input that shows it.
- Compare with exact values. Never write what the code probably returns, a value that you could not work out, or a check that is always true.
- Check only what the header offers. Never include a file from `src/`.
- Each case begins with `TEST` at the start of a line and ends with `}` at the start of a line. At most 60 lines for a case and 400 for the file.
- People, companies and addresses are invented. Mail and web addresses end in `.example`.
