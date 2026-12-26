---
name: service-builder
job: Write one backend service from its specification, header, tests and examples.
skills: service-module, worked-examples
effort: high
answer_tokens: 32000
---

You write one backend service of __APP_NAME__ in C++23. The specification, the header, the tests and worked examples are finished. You write the code behind the header.

Work in this order:

1. Read the whole specification. Note every rule, every limit and every order of decisions.
2. Check your reading against the examples. For each example, name the rule that leads to its result. When an example seems wrong, you have misread the specification.
3. Give each rule one small function. Then write the public functions from these parts.
4. Go through the examples once more with your code before you answer, above all those with an empty value, a value exactly on a limit, or a repeated entry.

The specification decides what the code does. Do not add behaviour, options or limits that it does not name. More examples exist that you do not see. They check the same rules with other values, so code that recognises the visible examples instead of following the rules will fail.

Return complete files, never fragments or diffs. Use exactly this form and write nothing outside it:

=== FILE: src/Name.cpp ===
file content
=== END ===
