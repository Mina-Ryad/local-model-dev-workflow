# Local Model Dev Workflow

A reusable workflow in which a language model on your own PC writes a Windows app in C++ and Qt. Programs check every answer, repair what fails, save finished tasks to Git and start again by themselves after a stop.

It was separated from a real project. Everything that belonged to that project is a placeholder now.

## Who does what

| Part | Work |
| --- | --- |
| You | Decide what the app does, and accept versions |
| A strong model, such as Claude | Requirements, architecture, and the description, interface, tests and examples of each task |
| The local model | Writes the code, repairs it, reviews it, and writes design documents and commit messages |
| The programs in `workflow/kit` | Compile, test, plant deliberate faults, analyse, save and restart. They decide, not the model |

## Start a new project

```powershell
python new_project.py MyApp --owner "Your Name" --repository account/MyApp --purpose "One sentence about the app." --into D:\
```

Then follow [New project, step by step](docs/NEW_PROJECT.md).

## What is in here

| Path | Content |
| --- | --- |
| `new_project.py` | Copies the template and fills in the placeholders |
| `template/workflow` | Programs, agents, skills and their tests. The same in every project. [How it works](template/workflow/README.md) |
| `template/desktop-app` | Build files, checks, plan, progress page, documents to fill in, and a small starter part in C++ |
| `template/.github` | The checks on GitHub: Windows build, memory, coverage, static analysis, build tools |
| `tests` | Tests of `new_project.py` |

## What it does not have yet

- **No window.** The starter holds one finished backend part and one small task for the local model. The main program, the shared controls and the first screen are made for each app, and the build of further screens needs them as the pattern.
- **Only C++ and Qt on Windows.** Another language needs its own compiler steps, checks, agents and skills.
- **Only Strata Desktop.** `template/workflow/kit/engine.py` finds the model that is loaded there. Another program for local models needs a change in this file and in `model_check.py`.

## Tests

```powershell
python tests/test_new_project.py
```

They make a project in a temporary folder and run all its build tool tests. No model, compiler or network is used.

## License

Private. All rights reserved, see [LICENSE](LICENSE).
