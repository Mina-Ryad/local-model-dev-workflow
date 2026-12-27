---
name: python-helper
description: Use when writing the Python helper program of __APP_NAME__.
---

# The helper program

- One request in, then progress messages, then exactly one result or one error. Every message carries the id of its request and the version of the format.
- One module for each request type, with one function that takes checked data and returns a result. A table connects the names of requests to these functions.
- Check every field of a request before doing anything. Answer an unknown type or version with an error, never with a guess.
- Every step has a time limit. After a failure the browser is closed and files that are half written are removed.
- Never send or change anything outside the app unless the request carries the approval from the C++ app for exactly this action. Never repeat it.
- Messages and logs name fields, never their content.
- Tests run without network and without a real browser: pages come from local files, and Word files are opened again and compared.
