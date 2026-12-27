# Add a screen

Copy a finished screen as the pattern. For a screen named Notes:

1. Create `screens/notes` with this content.

   ```
   CMakeLists.txt
   src/NotesModel.hpp and NotesModel.cpp
   qml/NotesPage.qml
   tests/NotesModelTest.cpp and tst_NotesPage.qml
   ```

2. Write `CMakeLists.txt`.

   ```cmake
   app_add_screen(Notes
       MODEL_SOURCES
           src/NotesModel.cpp
           src/NotesModel.hpp
       QML qml/NotesPage.qml
       TESTS tests/NotesModelTest.cpp
       QML_TESTS tests/tst_NotesPage.qml
   )
   ```

3. Add `add_subdirectory(notes)` to `screens/CMakeLists.txt`.

4. Write the expected results for the sample data in `plan/acceptance/notes.json`. The app test compares them with the screen. It also wants checks with other data in `plan/hidden/notes.json`, which the local model never sees.

The sidebar lists the screens and finds the page by its name, `<Name>Page.qml`. To remove a screen, delete its folder and its line.

## Rules for a screen

- The page has two required properties: `workspace` and `navigation`.
- The model has a required `workspace` property and rebuilds itself on `snapshotChanged()`. Settings is the exception: it shows display choices, so its model takes `navigation`.
- Rules that other screens could need go in `libs/domain`. List models used by two screens go in `libs/ui`.
- Handle an empty snapshot and a missing record. Say what is missing and what to do next.
- Colors, sizes and spacing come from `Theme`.
