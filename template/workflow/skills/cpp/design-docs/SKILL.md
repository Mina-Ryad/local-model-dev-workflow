---
name: design-docs
description: Use when documenting the design of __APP_NAME__ from its source code.
---

# Design documents

- Describe the code as it is. Every file, class and function you name must appear in the supplied files, spelled the same way, in backticks.
- Put anything that does not exist yet in a section "Planned" and say that it is planned.
- Explain why a part exists and what depends on it. Do not retell the code line by line.
- Draw with PlantUML in ```plantuml blocks, without `@startuml` and `@enduml`. A program draws every diagram and refuses one with a mistake.
- Choose the kind that fits: component for structure and data, class for classes, sequence for a course of events, state for states, timing for threads, activity for an algorithm.
- Keep diagrams small, at most about 15 elements. Put names with spaces or special characters in double quotes. Do not use lines that begin with `!`, and no colours or skins.
- Name the design pattern where one is used, the classes that play its roles, and what it makes easy to change.
- Write for the owner of the app, who maintains it alone: plain English, short sentences, tables for lists of parts.
