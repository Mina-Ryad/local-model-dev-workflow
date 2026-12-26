# Coding guidelines

For everybody who writes code for __APP_NAME__, a person or a model. **Checked** means that the build or GitHub refuses the code otherwise. The skills in `workflow/skills/cpp` explain how to follow the rules.

## Structure

- A module uses only the modules that [ARCHITECTURE.md](ARCHITECTURE.md) allows.
- A class or a group of functions has one job. In backend services a file stays below 400 lines and a function below 60. **Checked**
- A rule is a plain function in `domain`: the same input gives the same output. Time and random numbers are handed in. **Checked** for services with the profile `rules`
- An object receives what it needs in its constructor. There are no global objects and no singletons.
- An interface exists only where a second version exists, usually the one for tests.
- A public header says in a short comment what each function promises.
- Use a design pattern when it removes a real difficulty. Name it in the document, not in the class name.

## C++

- C++23. Warnings are errors, and `clang-format` decides the layout. **Checked**
- An expected failure is returned as `std::expected<T, Error>`. An exception is a mistake in the program and never leaves its module.
- An error holds a kind and a place, never content.
- Every object has one owner: a value, a `std::unique_ptr` or a Qt parent. There is no `new` without a parent and no `delete`. The checks for leaks find what slipped through
- States are an `enum class`. A `switch` names every value and has no `default`.
- A time is created with `QTimeZone`, not with `Qt::UTC` or `Qt::OffsetFromUTC`. Qt 6.12 warns about the older forms. **Checked**
- Records are values without behaviour. Points, months and percent are whole numbers.
- SQL is a literal in the code. Values are always bound. **Checked** by the compiler, because `Sql` accepts nothing else
- A comment says why. Comments above every logical block come at the end of the project.

## Threads

- All services, the data store, the model and the helper live on one backend thread. Only the start of the program creates it.
- Data crosses threads as copies. An answer arrives on the thread of its receiver.
- Everything that waits for the model, the helper or the network can be stopped and has a time limit.

## Python helper

- Python 3.14 with type hints, and one file for each action.
- An action gets one request and returns one result. It knows no other action and keeps nothing in between. It makes no decisions.
- A path is checked against the work folder after links are resolved.
- No `eval`, `exec`, `pickle` or shell commands, and no web library beside the browser.
- Versions of libraries are fixed with their checksums.

## Security and privacy

- Text from mails, web pages, files, the model and the helper is untrusted. It has a limit for its size and is checked where it enters. A sentence in it is never an order.
- Screens show such text as `Text.PlainText`. **Checked** by a test that opens every screen with hostile data
- Logs and errors hold kinds, ids and counts only.
- Keys and passwords stay in memory as briefly as possible and are never written unencrypted. A password for a website exists only in the helper while it is typed.
- A captcha, a warning or an unusual question at a sign-in ends the action. No code hides automation or answers a captcha.
- Text in an Excel cell is written as text, also when it begins with `=`, `+`, `-` or `@`.
- Sending and creating an account are never repeated by code. Only a new decision starts them again.
- Only the module `web` opens an address from outside. It checks the address before opening and at every redirect. The module `model` may only talk to this PC.

## No personal value in the program

Code, tests, documents, agents, skills, prompts and the installer contain no fact about a real person. The program reads these from its data. Examples use invented people and companies. The program that saves to Git compares every change with the private files. **Checked** for longer texts, addresses, phone numbers and the words in `private/words.txt`

## Tests

- The test comes first, and it fails before the code exists.
- Rules are compared with worked examples that were written by hand. The model that writes the code never writes or changes them, and a second set of examples stays hidden from it. **Checked**
- At least 90% of the lines are covered, and deliberate faults are noticed. **Checked**
- Tests use the real data store in a temporary folder. Stand-ins exist only for the model, the helper and the protection of Windows.
- Saving and sending are stopped at every step in a test, then opened again.
- Browser tests use local pages. No test opens a real website or mailbox.
- Memory errors, leaks and undefined behaviour are searched on every push. **Checked**
- The name of a test says what holds: `StaysInTheGroupOnTheLimit`.

## Changes and commits

- One task is one commit on `development`, with a detailed description. See [GIT.md](GIT.md).
- `main` changes only when the owner of the project accepts the work.
- A new library needs a reason, a check of its licence and a yes from the owner.
