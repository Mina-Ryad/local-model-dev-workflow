---
name: architecture-design
description: Use when documenting the modules and rules of __APP_NAME__.
---

# Architecture

- Read the dependencies from the includes, the imports and the CMake structure, not from what would be usual.
- For each module: its one purpose, its public headers, what it may use and what must never use it.
- For each pattern: the problem it solves here, the classes in their roles, and the file to add when the app grows.
- Give extension steps in the order in which a person does them, with the real file for each step and the test that shows it worked.
- Name weak spots honestly, such as a place that several features would have to change.
