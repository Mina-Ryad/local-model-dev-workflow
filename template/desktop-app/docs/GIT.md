# Working with Git

Rules for everyone who changes this project: __OWNER__, Claude, and the programs that work with the local model. They follow common practice, adapted to one owner and an automatic builder.

## Branches

| Branch | Content | Who changes it |
| --- | --- | --- |
| `main` | Accepted work that builds and passes all tests | Only after __OWNER__ accepts it |
| `development` | Finished tasks, one commit for each | The save program, Claude |

- `main` moves forward by fast-forward, and only through `Accept this version.bat`. The history stays one straight line.
- The pull request from `development` to `main` shows what waits for acceptance. Do not use its merge button: once a version is accepted, GitHub marks it as merged by itself.
- An experiment gets its own short branch from `development`, such as `try/new-parser`, and is deleted afterwards.
- Every accepted version gets a tag, such as `v0.2.0`.

## Commits

- One commit holds one logical change that works on its own. A repair, a feature and a tidy-up are three commits.
- Build and test before committing. Look at `git diff --cached` and run `git diff --check`.
- Name the files when staging. Never use `git add .` or `git commit -a` here, because private files lie beside the code.

## Messages

```
type(scope): Summary in the imperative mood

Why the change was made and what was different before.

Changes:
- What this commit contains, point by point

Checks:
- What was built and tested, with the result
```

- Every message has a detailed description. A summary alone is not enough.
- The summary has about 50 characters and never more than 72. The text is wrapped at 72.
- Types: `feat` for a new feature, `fix` for a repair, and `docs`, `test`, `refactor`, `perf`, `build` or `chore`. The scope is a part of the project, such as `screens` or `kit`.
- A change that breaks something that others use gets `!` before the colon and a line `BREAKING CHANGE: what to do`.

## Rebase and history

- Rebase only commits that have never been pushed. After a push, repair a mistake with `git revert`, which adds a new commit.
- Never force a push to `main` or `development`.

## Private data

- Private data and passwords never enter Git. `.gitignore` allows only named folders, and the save program searches every change for personal data.
- If a password or key was pushed, make it invalid first. Deleting it from the history comes second, because copies may exist.
- The repository on GitHub stays private.

## Checks on GitHub

GitHub checks every push to `development`. Files that passed before keep their result, so a change of texts alone needs no new build. The checks are a clean Windows build with all tests and `qmllint`, memory errors, leaks and undefined behaviour, at least 90% test coverage, static analysis with `clang-format` and `clang-tidy`, and the tests of the build tools in `workflow/tests`. `main` moves forward only when all five checks are green and __OWNER__ accepts. The checks are in `desktop-app/ci/check.sh`.

`__APP_NAME__ test coverage.html` in the project folder opens the LCOV report in the folder `coverage`: lines, functions and branches of each file, measured with gcov. The save program renews it after each run that measured the coverage, from the log on GitHub (`workflow/kit/coverage_page.py`). Files that did not change since the last green run are not measured again, so the report keeps its date. The 90% limit is measured with gcovr, which counts templates once for each use, so its number can differ a little from the report.

## Accepting a version

__OWNER__ starts `desktop-app/Accept this version.bat`. It asks GitHub for the results of the newest commit on `development` and goes on only when all five checks are green. It shows what is new, proposes the next version number and waits for the word `accept`. Then it moves `main` and adds the tag in one step. It never forces a push.

The tag also lists the versions of all tools on the computer: Python, its packages and the MSYS2 packages with the compiler and Qt. `git show v0.1.0` shows them, so an old version can be built again with the same tools. To ask GitHub for the results, the program uses the sign-in that Git already has. It sends it only to `api.github.com` and does not show or save it.

## Saving automatically

`workflow/kit/save_to_git.py` runs beside the build. After each finished task it commits only the files of that task to `development` and pushes them. A fixed program does this, not the model. The local model only writes the description. It never forces, deletes, switches a branch or touches `main`. If it finds private data or a public repository, it stops and says why. Short names, such as companies, can be listed in `private/words.txt`, one for each line. The file stays on the PC.

## Sources

- [Pro Git: Contributing to a Project](https://git-scm.com/book/en/v2/Distributed-Git-Contributing-to-a-Project)
- [Pro Git: Rebasing](https://git-scm.com/book/en/v2/Git-Branching-Rebasing)
- [Conventional Commits 1.0.0](https://raw.githubusercontent.com/conventional-commits/conventionalcommits.org/refs/heads/master/content/v1.0.0/index.md)
- [GitHub: Removing sensitive data from a repository](https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/removing-sensitive-data-from-a-repository)

Branch names, the straight history and the save program are decisions of this project.
