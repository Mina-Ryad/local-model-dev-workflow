---
name: worked-examples
description: Use when a __APP_NAME__ service is checked with worked examples, planted faults or its own tests.
---

# Reading a failure

- `Example "rule"` with `Input`, `Expected` and `Actual`: `Expected` is right. Follow the input through the code by hand until the first step whose result differs.
- `This rule is not met: ...` comes from an example that you do not see. The visible ones pass, so your code is right for them and wrong for a case next to them. Find the sentence of the specification and think of other inputs for it: empty, exactly on the limit, one more, one less, twice, in another order, in German, over two lines, with another kind of space or dash. Repair the rule itself.
- Several examples fail at once: look for the smallest function that all of them use.
- `Timeout` or a crash: a loop that does not move on, an index outside the text, or work that repeats for each character.

Never write a value of an example into the code. Never treat one input specially.

# Your own tests

The given tests stay as they are. Write your own only when you are asked for a test that notices a certain change, or for a point of the reviewer. They go into `tests/NameOwnTest.cpp`:

- Include `<app/domain/Name.hpp>` and `<gtest/gtest.h>`. Tests may use plain text such as `"C++"`.
- Name the suite `NameOwn`, and the test after what it shows: `TEST(ScoreOwn, StaysInTheGroupOnTheLimit)`.
- One test shows one rule with an exact expected value, taken from the specification and not from what the code returns now.
- To notice a changed `>=`, use the value on the limit. To notice a changed `&&`, let exactly one side be false. To notice `!=`, use a case for each side.
- A change that cannot alter any result needs no test. Say nothing about it and leave it out.
