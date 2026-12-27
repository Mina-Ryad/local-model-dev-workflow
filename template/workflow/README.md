# Agents

Agents and skills name the project with marks such as `__APP_NAME__`. `kit/project.py` fills them from `desktop-app/plan/project.json`, so this whole folder stays the same in every project.

An agent is one role for the local model: a short instruction plus the skills it lists. Agents live in `workflow/agents`, skills in `workflow/skills`. The programs in `workflow/kit` load both, send the work and check every answer with code.

## Building the Windows app

Double-click `Build screens with local AI.bat` in `desktop-app`. It builds the app, waits until a model is loaded in Strata Desktop, checks the model with a small task and then works through the screens. Progress appears in `Development progress.html` beside it.

| Agent | Work | Checked by |
| --- | --- | --- |
| screen-builder | Writes a screen: model, page, tests | Safety filter, compiler, its own tests, the results in `plan/acceptance` |
| build-fixer | Repairs what the compiler, tests or reviewer found | The same checks again. Tests may not disappear |
| analysis-fixer | Corrects what clang-tidy and qmllint found | Compiler and tests again, then a second analysis |
| code-reviewer | Reviews the finished screen once, without seeing how it was made | Findings count only with an exact quote |
| pattern-reviewer | Reports what would be hard to extend, for every module | Findings count only with an exact quote. It changes nothing |
| architecture-writer | Modules, dependencies, design patterns | Every file and class it names must exist. Sections and diagrams are required |
| high-level-designer | Components and how they work together | The same |
| low-level-designer | The classes of each module | The same, and it must mention every file |
| data-flow-analyst | The way of the data from file to screen | The same |
| code-explainer | Explains every logical block with a comment | It only names lines and texts. A program inserts them, then the app is compiled and tested |
| change-describer | Describes a finished change for its commit message | Statements about classes that are not in the change are left out |
| helper-builder | Writes request types of the Python helper program | Planned. No program uses it yet |
| service-builder | Writes a backend service behind a finished header | Safety filter for rules, compiler, the given tests and examples, hidden examples |
| service-fixer | Repairs what the compiler, tests or reviewer found in a service | The same checks again |
| service-reviewer | Compares a finished service with its specification, sentence by sentence | Findings count only with an exact quote |
| spec-tester | Writes test cases from the specification without seeing the code | Safety filter, compiler. Cases that fail go to the spec-judge |
| spec-judge | Decides for each failing case whether the code or the case is wrong | It must quote the sentence of the specification, and a program looks it up |
| storage-builder | Writes one part of the encrypted data store behind a finished header | Like service-builder, with a safety filter that keeps files, keys and SQLite out of reach |
| boundary-reviewer | Looks for lost data and leaks in code that saves data or takes in text from outside | Findings count only with an exact quote |
| service-porter | Ports a Python service to C++ | No program uses it. It is for a project that replaces a Python program |

### Backend services

The same program builds a task with the builder `service` (`workflow/kit/build_services.py`). Claude writes the specification, header, tests and examples of each service first. They stand in `desktop-app/plan/services` and in the module, and the model cannot change them.

- The model writes only `src/Name*.cpp`, `src/Name*.hpp` and more tests in `tests/NameOwnTest.cpp`.
- The filter profile `rules` in `guard.py` allows calculating only: no files, network, threads, clock or log. A function has at most 60 lines, a file 400.
- A second set of examples in `desktop-app/plan/hidden/services` never reaches the model. It only hears which rule is not met.
- `spec_check.py`: an agent that never sees the code writes test cases from the specification. Those that pass stay as `tests/NameSpecTest.cpp`. For each one that fails, a second agent decides who is wrong and must quote the sentence that says so. A sentence with two meanings is written into the note of the task, for Claude.
- After a correction the service is reviewed a second time.
- When nothing else waits, services that were finished before these checks existed get them, one after the other. A corrected version counts only when the whole app still passes. Otherwise the old one stays.
- Up to eight planted faults per service, fewer for a small one. At the end the whole app is built and all its tests run.
- A task waits until the tasks in its field `after` are finished. The files of a service that was set aside leave the module again.

### All tasks

After the review, small faults are put into the model on purpose. The screen's own tests must notice them. A screen gets four repairs, then one fresh start that knows what went wrong, then it is set aside. A lost connection waits up to 15 minutes. A run that was stopped can be started again.

- After the review, `clang-tidy` (rules in `desktop-app/.clang-tidy`) and `qmllint` (rules in `desktop-app/.qmllint.ini`) read the screen, and the model gets two tries to correct the findings. GitHub checks the same rules, so what stays open is reported. `clang-format` lays out each C++ file without the model. A screen that passes its tests is never set aside for a finding.
- Compile jobs follow the free memory, because the loaded model leaves little of it.
- A solved mistake becomes a lesson that later screens see (`plan/runs/lessons.json`).
- Two screens that fail for the same reason stop the run.
- `plan/runs/digest.md` sums up the whole run on one page. Read it before the conversations.

When all screens have been tried, `write_docs.py` starts by itself. It checks the design patterns, and writes the design documents in `desktop-app/docs/design`. New modules are added at the next run. The comments in the code come after the backend: change the builder of the item `comments` in `plan.json` from `later` to `docs` then.

The build can be updated while it runs. It notices changed programs between two screens and goes on with the new version. A lesson is saved only when the failed test passes afterwards.

`save_to_git.py` runs beside the build. It commits each finished task to the branch `development` and pushes it. The rules are in `desktop-app/docs/GIT.md`.

`Watch the model think.bat` opens by itself and shows the model's reasoning and answers live. Closing it does not stop the build. The progress page shows the status, the speed, the current task, a progress bar and the queue.

`Review finished screens.bat` lets you accept a screen or describe what should be different. A change passes the same checks as a new screen. If it fails, the screen stays as it was.

## Isolated tests of the Python helper

The local model writes the helper program, and Python code can open any file of the person who starts it. So its tests run in a Windows app container: `isolated.py` with `windows_container.py`. They see a copy of Python in `%LOCALAPPDATA%\<name of the app>-tests`, a copy of the code and invented data, but no private folder and no network. Nothing has to be set up by an administrator. Limits of time, memory, output and number of processes end a program that runs away.

`.venv\Scripts\python.exe -B workflow\kit\isolated.py` tries out every protection and says which one is missing. The same check runs before the first test. With `remove` at the end it deletes the copy and the container again.

What it does not cover: Windows itself and `C:\Program Files` can be read, and a browser has not been tried in it. Text and files from such a run are treated as outside data.

## Testing a model

Load a model in Strata Desktop and start `Test the local model.bat` in `desktop-app`. It measures speed with prompts up to 110,000 tokens, disk use, two requests at once, and how many planted mistakes the model finds. Run it once per model to compare them.

## Changing an agent or skill

Edit the file, then run the checks from the project folder:

```powershell
.venv\Scripts\python.exe -I -B workflow\kit\library.py
.venv\Scripts\python.exe -I -B workflow\tests\test_kit.py
```
