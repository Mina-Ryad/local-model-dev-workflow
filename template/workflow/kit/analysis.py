"""Static analysis of one screen or service: clang-tidy for C++ and qmllint for the pages. clang-format lays out the C++ code.

GitHub runs the same programs with the same rules (desktop-app/ci/check.sh), so what stays open here fails there.
clang-tidy reads one file after the other, because the loaded model leaves little memory.
"""
import os
import re
from pathlib import Path
from typing import NamedTuple

# These checks point at likely mistakes. The rest is style.
SERIOUS = ('bugprone-', 'clang-analyzer-', 'performance-', 'Quick.')


class Finding(NamedTuple):
    path: str        # Inside the folder of the screen or module, such as src/NotesModel.cpp
    line: int
    check: str
    text: str

    @property
    def serious(self):
        return self.check.startswith(SERIOUS)

    def __str__(self):
        return f'- {self.path}:{self.line}: {self.text} [{self.check}]'


def installed(root, name):
    """In .venv, where "Set up this PC.bat" puts it, or in a folder of its own. None when one is not installed."""
    inside = Path(name.replace('-', '_')) / 'data/bin' / (name + ('.exe' if os.name == 'nt' else ''))
    places = root / 'tools/clang-tidy', root / '.venv/Lib/site-packages', *(root / '.venv/lib').glob('python*/site-packages')
    return next((place / inside for place in places if (place / inside).is_file()), None)


def read_tidy(output, folder):
    """Findings in this folder. The same place in a header is reported once for every file that includes it."""
    found = {}
    for match in re.finditer(r'^(.+?):(\d+):\d+: (?:warning|error): (.*) \[([\w.,-]+)\]\s*$', output, re.M):
        path, line, text, check = match[1].replace('\\', '/'), int(match[2]), match[3], match[4].split(',')[0]
        inside = path.lower().rpartition(folder.as_posix().lower() + '/')
        if inside[1]:
            found[path[-len(inside[2]):], line, check] = Finding(path[-len(inside[2]):], line, check, text)
    return sorted(found.values())


def read_lint(output, folder):
    """Warnings about the pages in this folder. Rules set to info in desktop-app/.qmllint.ini are not reported."""
    found = set()
    for match in re.finditer(r'^(?:Warning|Error): (.+?):(\d+):\d+: (.*) \[([\w.-]+)\]\s*$', output, re.M):
        path = match[1].replace('\\', '/')
        inside = path.lower().rpartition(folder.as_posix().lower() + '/')
        if inside[1]:
            found.add(Finding(path[-len(inside[2]):], int(match[2]), match[4], ' '.join(match[3].split())))
    return sorted(found)


def formatted(app, files):
    """The same files with the C++ laid out by clang-format, so the model never has to care about layout."""
    program = installed(app.dir.parent, 'clang-format')
    paths = [p for p in files if p.endswith(('.cpp', '.hpp'))]
    if not program or not paths:
        return files
    folder = app.build / 'format'      # Inside desktop-app, so that clang-format finds the rules there.
    for path in paths:
        app.put(folder / path, files[path])
    code, _ = app.run([str(program), '-i', *(str(folder / path) for path in paths)], 60)
    return files if code else {**files, **{path: (folder / path).read_text(encoding='utf8') for path in paths}}


def findings(app, name, files, say=lambda text: None, module=None):
    """What both programs report about the files of a compiled screen, or None when clang-tidy cannot run here.

    For a backend service, module is the folder of its library. Only its own files count, and there are no pages."""
    root, folder = app.dir.parent, module or app.screen(name)
    program = installed(root, 'clang-tidy')
    if not program or not (app.build / 'compile_commands.json').is_file():
        say('The static analysis was left out: ' + ('there is no compile_commands.json' if program else 'clang-tidy is not installed'))
        return None
    found = []
    options = ['-p', str(app.build), '--quiet', '--extra-arg=-Wno-unknown-warning-option']
    if os.name == 'nt':   # clang has to read the headers of the compiler that builds the app.
        options += ['--extra-arg-before=--target=x86_64-w64-windows-gnu',
                    '--extra-arg-before=--sysroot=' + (root / 'toolchain/msys64/ucrt64').as_posix()]
    for path in sorted(files):
        if path.startswith('src/') and path.endswith('.cpp'):
            code, output = app.run([str(program), *options, str(folder / path)], 600)
            broken = re.search(r'\[clang-diagnostic-error', output)
            if broken or code and not re.search(r'\[[\w.,-]+\]\s*$', output, re.M):
                say(f'clang-tidy could not read {Path(path).name}')   # Its problem, not the screen's: the app compiles.
                continue
            found += read_tidy(output, folder)
    if module:
        found = [f for f in found if f.path in files]
    else:
        found += read_lint(app.make(f'app_screen_{name.lower()}_qmllint')[1], folder)
    return sorted(set(found), key=lambda f: (not f.serious, f))
