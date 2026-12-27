# New project, step by step

## 1. Create it

Git needs your name and e-mail address first (`git config --global user.name` and `user.email`). Then run `new_project.py` as the [README](../README.md) shows. It makes the folder, fills in the placeholders and commits to `main` and `development`.

| Placeholder | Meaning | Example |
| --- | --- | --- |
| `__APP_NAME__` | Name of the app and its program file, without spaces | `MealPlan` |
| `__APP_PURPOSE__` | One sentence. The local model reads it with every task | `Plans meals for a week.` |
| `__OWNER__` | The person who accepts versions | `Alex Example` |
| `__GITHUB_REPOSITORY__` | Account and name on GitHub | `example/MealPlan` |

The agents and skills keep these marks. The build program fills them in when it reads them.

## 2. Prepare the PC

1. Double-click `Set up this PC.bat`. It needs Python 3.13 or newer and makes `.venv`.
2. The compiler and Qt belong in `toolchain\msys64`: install MSYS2 there. Then open its "UCRT64" window and run:

   ```bash
   pacman -Syu
   pacman -S --needed mingw-w64-ucrt-x86_64-{gcc,cmake,ninja,ccache,gtest,qt6-base,qt6-declarative,qt6-svg,qt6-tools}
   ```

   The first command can close the window. Open it again then, and run the second one.

   A project that already has them can share them:

   ```powershell
   New-Item -ItemType Junction -Path D:\MyApp\toolchain -Target D:\OtherApp\toolchain
   ```

3. PlantUML, Doxygen and Graphviz are only needed for the design documents and the documentation page. They are found on the PATH, PlantUML also in `%LOCALAPPDATA%\Programs\PlantUML`, and the other two in `tools\doxygen` and `tools\graphviz\bin` of the project.
4. Double-click `desktop-app\Build and open the app.bat`. All tests must pass.

## 3. Try the loop once

Load a model with at least 80,000 tokens of context in Strata Desktop and start `desktop-app\Build screens with local AI.bat`. The plan holds one small open task, `ShortText`. When it is finished, model, compiler, tests, review and planted faults work together. Remove it later if the app does not need it.

The build opens more windows: the live view, one that saves finished tasks and one that restarts the build after a failure. Until step 8 is done, the save window commits on your PC and says that nothing could be pushed. `desktop-app\Stop build.bat` ends the build and closes its windows within about two minutes. The save window and the restart window stay open for the next build. Close them by hand when you don't need them.

Only one build may use the model at a time. Stop the build of another project first.

## 4. Decide what the app is

Fill in `desktop-app/docs/PRODUCT.md` and `ARCHITECTURE.md`. This is work for you and a strong model. Everything the local model builds later follows from it.

## 5. Settings of the project

`desktop-app/plan/project.json` holds what the programs need to know:

| Field | Meaning |
| --- | --- |
| `name`, `purpose`, `owner`, `repository` | The placeholders from step 1 |
| `private_folders` | Folders whose texts must never reach GitHub. The save program compares every change with the `.json` files in them and with `private/words.txt`, and stops when a folder is missing |
| `screen_material` | Files the model reads before it writes a screen: the architecture, the shared headers and controls, and one or two finished screens as the pattern |
| `service_example` | A finished service as the pattern for new ones |
| `test_helpers` | Headers in `tests/support` that the model may include, for each profile in `workflow/kit/guard.py` |

## 6. Make the foundation

The window, the shared controls and the first screen are not in the template. A strong model writes them once. The programs expect these names:

- `apps/main` with the program `<name>.exe`. The option `--check picture.png --screen name [--dark]` saves a picture and ends.
- `libs/ui` as the QML module `App.Ui`, `libs/shell`, and each screen as `App.<Name>` made with `app_add_screen`.
- `tests/support/QmlTestMain.cpp`, which gives page tests their data. `app_add_screen` in `cmake/AppTargets.cmake` compiles it into every page test.

Then add the finished files to `screen_material`.

## 7. Describe tasks and let the model work

A task for a backend service consists of these files. `Percent` and `ShortText` show them:

| File in `desktop-app` | Content |
| --- | --- |
| `plan/plan.json` | The task with the builder `service`, and in `after` what must be finished first |
| `plan/services/name.md` and `.json` | The specification, and what the model reads |
| `libs/<module>/include/app/<module>/Name.hpp` | The interface |
| `libs/<module>/tests/NameTest.cpp` and `tests/data/name.json` | Tests and examples that the model sees |
| `plan/hidden/services/name.json` | More examples for the same rules. The model must never see them |

A screen has the builder `local`, a specification in `plan/specs`, and expected results in `plan/acceptance` and `plan/hidden`.

## 8. GitHub

Create a private repository with the name from step 1, then push both branches. The checks run on every push to `development`. One full run takes about 30 minutes of runner time, so watch the free minutes of the account. For fewer runs, remove `push` in `quality.yml` and start the checks by hand.

## Take over a newer workflow

Replace the folder `workflow` of the project with the one from the template, then run its tests. The settings stay in `project.json`.
