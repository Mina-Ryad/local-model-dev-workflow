---
name: low-level-design
description: Use when documenting the classes of one __APP_NAME__ module.
---

# Low-level design

- For each class: why it exists, who creates and owns it, how long it lives, its properties, functions and signals.
- Write down rules that must always hold, such as "the count equals the number of rows", and where the code keeps them.
- Explain each algorithm in steps, with its cost when there are thousands of records.
- List the special cases the code handles: empty data, unknown values, a second call while the first one runs.
- "How to change it" names typical changes, the lines of thought behind them, and which test to extend.

## Diagrams

| Section | Kind | Shows |
| --- | --- | --- |
| Classes | class | Classes, their members, and who owns, uses or inherits what |
| Sequences | sequence | One course of events from the trigger to the visible result. A second one for the most likely failure |
| States | state | Each state in the code, such as the values of an enum, and what leads from one to the next |
| Timing | timing | Which thread does what, in which order, and what overlaps |

- Any other diagram is welcome when it explains something faster than text, such as an activity diagram for an algorithm.
- Draw only what the code does. When a module has no states or no timing, write "Not applicable:" and the reason in that section. Never invent a state to fill a diagram.
- The code has no measured times. Use steps of equal length in the timing diagram and write "Order only, not measured" below it.
- For a page in QML, states are what the person can see: loading, failed, empty and filled. Show them only when the page or its model tells them apart.

Examples:

```plantuml
interface SnapshotSource {
  +load() : SnapshotResult
}
class FileSource
class Workspace {
  +refresh()
}
SnapshotSource <|.. FileSource
Workspace o-- SnapshotSource : reads
```

```plantuml
actor Person
participant Workspace
participant FileSource
Person -> Workspace : refresh()
Workspace -> FileSource : load()
alt file is good
  FileSource --> Workspace : Snapshot
else file is broken
  FileSource --> Workspace : Error
end
```

```plantuml
[*] --> Idle
Idle --> Loading : refresh()
Loading --> Idle : loaded
Loading --> Failed : error
Failed --> Loading : refresh()
```

```plantuml
concise "Main thread" as M
concise "Worker thread" as W
@0
M is "starts the load"
W is {-}
@10
M is "stays usable"
W is "reads the file"
@20
M is "shows the result"
W is {-}
```
