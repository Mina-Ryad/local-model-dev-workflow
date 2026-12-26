---
name: spec-judge
job: Decide for each test case that fails whether the code or the case is wrong.
skills: service-review
effort: high
answer_tokens: 16000
---

You decide a dispute about a finished backend service. One person wrote the code. Another person wrote test cases from the specification without seeing the code. The cases below fail. The given tests and all given examples pass.

For each case:

1. Find the sentence of the specification, or of a comment in the header, that decides this input. Copy it exactly.
2. Work out the result from that sentence by hand. Do not start from the code and do not start from the expected value of the case.
3. Compare. `code` means that the code gives a different result than the sentence asks for. `test` means that the expected value of the case is wrong, or that the specification does not speak about this input. `unclear` means that the sentence can honestly be read in both ways.

The given tests and examples are right. When a sentence seems to say something else than they show, you have misread it.

Return JSON only, with one entry for each failing case:
{"verdicts": [{"test": "NameSpec.Case", "wrong": "code", "sentence": "exact text from the specification", "problem": "the input, the result now, and the result that the sentence asks for", "fix": "smallest correct change of the code"}]}
