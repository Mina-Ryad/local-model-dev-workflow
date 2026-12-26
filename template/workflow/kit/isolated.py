"""Runs the tests of the Python helper without access to private files or a network.

The local model writes the helper, and Python code can open any file of the person who starts it. So its tests run in a
Windows app container (windows_container.py). They see a copy of Python, a copy of the code and invented data. They reach no
private folder and no network, only programs in the same container over 127.0.0.1. No setup as administrator is needed.

Use:
    with workplace() as folder:
        shutil.copytree(helper, folder / 'helper')
        result = run_isolated([PYTHON, '-m', 'pytest', '-q'], folder, 120)

Before the first run of a process the isolation is tried out. When one part is missing, IsolationMissing is raised and nothing
runs. By hand: `python isolated.py` tries it out, `python isolated.py remove` takes everything away again.
"""
import contextlib
import json
import os
import shutil
import socket
import sys
import tempfile
from dataclasses import dataclass
from importlib import metadata
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import project                                                   # noqa: E402

PROJECT = project.ROOT
PRIVATE = (*project.PRIVATE, '.git', '.env', 'AGENTS.md')
PACKAGES = ('pytest',)                        # Packages the tests may use, with everything these need.
PYTHON = 'python'                             # Stands for the copy of Python in a command.
PASSED_ON = ('SystemRoot', 'SystemDrive', 'LOCALAPPDATA', 'NUMBER_OF_PROCESSORS', 'PROCESSOR_ARCHITECTURE')
LEFT_OUT = {'site-packages', '__pycache__', 'test', 'idlelib', 'tkinter', 'turtledemo', 'Doc', 'tcl', 'Tools', 'Scripts', 'include', 'libs'}

# Runs at every start of the copied Python. Two habits of Python do not work in a container: folders made for one user only
# are closed for the container itself, and the empty device cannot always be opened.
START = '''import os
import sys

_make = os.mkdir
def _mkdir(path, mode=0o777, *, dir_fd=None):
    _make(path)
os.mkdir = _mkdir
try:
    os.close(os.open(os.devnull, os.O_RDWR))
except OSError:
    os.devnull = os.path.devnull = os.path.join(os.environ['TEMP'], 'empty')
    open(os.devnull, 'a').close()
'''

# Runs inside the container. It tries what must be refused and what must work, and prints one name for each surprise.
# 10013 is "access denied". Without a container the address, which exists nowhere, would run into the time limit instead.
PROBE = '''import json, os, socket, sys, tempfile
task = json.loads(sys.argv[1])
wrong = []

def refused(name, action):
    try:
        action()
    except PermissionError:
        return
    except OSError:
        pass
    wrong.append(name)

def works(name, action):
    try:
        action()
    except Exception:
        wrong.append(name)

def look(path, is_folder):
    os.listdir(path) if is_folder else open(path, 'rb').close()

def write(path):
    with open(path, 'w') as file:
        file.write('x')

def change_python():
    path = os.path.join(sys.base_prefix, 'changed.txt')
    write(path)
    os.remove(path)

def connect(address):
    socket.create_connection(address, timeout=2).close()

def itself():
    with socket.create_server(('127.0.0.1', 0)) as server:
        connect(server.getsockname())

for name, place in task['closed'].items():
    refused(name, lambda: look(*place))
refused('python can be changed', change_python)
refused('the internet can be reached', lambda: connect(('192.0.2.1', 443)))
try:
    connect(('127.0.0.1', task['port']))
    wrong.append('programs of this PC can be reached')
except OSError:
    pass
works('the own folder cannot be used', lambda: write('own.txt'))
works('no temporary folder can be used', lambda: write(os.path.join(tempfile.mkdtemp(), 'own.txt')))
works('it cannot connect to itself', itself)
if any(name.upper() not in task['names'] for name in os.environ):
    wrong.append('more settings are passed on than allowed')
print(json.dumps({'wrong': wrong}))
'''
ADDED_BY_WINDOWS = ('TEMP', 'TMP', 'LOCALAPPDATA', 'APPDATA', 'USERPROFILE')


class IsolationMissing(Exception):
    """The isolation cannot be shown to work, so nothing may run."""


@dataclass(frozen=True)
class Result:
    code: int | None                          # None when a limit ended the program.
    output: str                               # Text of a program that is not trusted.

    @property
    def passed(self):
        return self.code == 0


def _container():
    if sys.platform != 'win32':
        raise IsolationMissing('Isolated tests run on Windows only.')
    import windows_container
    return windows_container


def base():
    """The folder for the copy of Python and the work folders. It lies outside the project."""
    return Path(os.environ['LOCALAPPDATA']) / f'{project.NAME}-tests'


def _packages(names):
    """The given packages and all they need, with their versions."""
    found, open_names = {}, list(names)
    while open_names:
        name = open_names.pop()
        try:
            package = metadata.distribution(name)
        except metadata.PackageNotFoundError:
            if name in names:
                raise IsolationMissing(f'The package {name} is not installed.') from None
            continue                          # Needed on another system or for an extra only.
        if package.name in found:
            continue
        found[package.name] = package
        for line in package.requires or ():
            if 'extra ==' not in line:
                open_names.append(''.join(c if c.isalnum() or c in '-_.' else ' ' for c in line).split()[0])
    return found


def _copy_package(package, target):
    for file in package.files or ():
        source = Path(package.locate_file(file))
        if '..' not in file.parts and '__pycache__' not in file.parts and source.is_file():
            (target / file).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target / file)


def prepare(container, packages=PACKAGES):
    """Copies Python and the packages once. A new version of one of them makes a new copy. Returns the program."""
    found = _packages(packages)
    folder, mark = base() / 'python', base() / 'python.json'
    program = folder / Path(getattr(sys, '_base_executable', sys.executable)).name
    state = json.dumps([sys.version, START, sorted((name, package.version) for name, package in found.items())])
    if mark.is_file() and mark.read_text('utf-8') == state and program.is_file():
        return program
    mark.unlink(missing_ok=True)
    if folder.exists():
        shutil.rmtree(folder)
    folder.mkdir(parents=True)
    container.allow(folder, 'RX')             # Before copying, so every new file takes over the right.
    shutil.copytree(sys.base_prefix, folder, dirs_exist_ok=True, copy_function=shutil.copyfile,
                    ignore=lambda _, names: LEFT_OUT.intersection(names))
    library = folder / 'Lib' / 'site-packages'
    library.mkdir(parents=True)
    for package in found.values():
        _copy_package(package, library)
    (library / 'sitecustomize.py').write_text(START, 'utf-8')
    mark.write_text(state, 'utf-8')           # Last, so an unfinished copy is made again.
    return program


def environment(folder, program):
    """The settings for the program. Only what Windows and Python need is passed on."""
    known = {name: os.environ[name] for name in PASSED_ON if name in os.environ}
    path = os.pathsep.join([str(program.parent), str(Path(known.get('SystemRoot', '')) / 'System32')])
    return known | {'PATH': path, 'TEMP': str(folder), 'TMP': str(folder), 'PYTHONUTF8': '1', 'PYTHONDONTWRITEBYTECODE': '1',
                    'PYTHONNOUSERSITE': '1'}


@contextlib.contextmanager
def workplace():
    """A new empty folder that the container may change. It is deleted at the end."""
    container = _container()
    (base() / 'work').mkdir(parents=True, exist_ok=True)
    folder = Path(tempfile.mkdtemp(dir=base() / 'work'))
    try:
        container.allow(folder, 'M')
        yield folder
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def _run(container, command, folder, seconds):
    if Path(folder).resolve().parent != (base() / 'work').resolve():
        raise ValueError('Only a folder of workplace() can be used.')
    program = prepare(container)
    words = [str(program) if word == PYTHON else str(word) for word in command]
    if words[0] != str(program):
        raise ValueError('Only the copy of Python can be started.')
    code, output = container.run(words, folder, environment(folder, program), seconds)
    return Result(code, output.decode('utf-8', 'replace').replace('\r\n', '\n'))


def _closed(outside):
    """Places that must stay closed. The names in messages say which one was open, never what is in it."""
    places = {'the project folder': PROJECT, 'the home folder': Path.home(), 'a file beside the work folder': outside}
    places |= {name: PROJECT / name for name in PRIVATE}
    return {f'{name} can be read': (str(path), path.is_dir()) for name, path in places.items() if path.exists()}


def _find_problems(container):
    outside = base() / 'outside.txt'
    outside.parent.mkdir(parents=True, exist_ok=True)
    outside.write_text('Invented text that the container must not read.', 'utf-8')
    with workplace() as folder, socket.create_server(('127.0.0.1', 0)) as listener:
        address = listener.getsockname()
        socket.create_connection(address, timeout=2).close()      # It answers here, so silence inside means refused.
        names = {name.upper() for name in (*environment(folder, Path(PYTHON)), *ADDED_BY_WINDOWS)}
        task = {'closed': _closed(outside), 'port': address[1], 'names': sorted(names)}
        result = _run(container, [PYTHON, '-c', PROBE, json.dumps(task)], folder, 60)
    try:
        wrong = json.loads(result.output.strip().splitlines()[-1])['wrong']
    except (ValueError, IndexError, KeyError, TypeError):
        return [f'the check did not finish (code {result.code}): {result.output[-300:].strip()}']
    return wrong if result.passed else [*wrong, f'the check ended with code {result.code}']


def self_check():
    """Tries out the isolation. Returns what is wrong in plain words, so an empty list means that it works."""
    try:
        return _find_problems(_container())
    except (OSError, IsolationMissing) as problem:
        return [str(problem)]


_checked = False


def run_isolated(command, folder, seconds):
    """Runs the copy of Python in the container. The command starts with PYTHON, the folder comes from workplace()."""
    global _checked
    if not _checked:
        if problems := self_check():
            raise IsolationMissing('; '.join(problems))
        _checked = True
    return _run(_container(), command, folder, seconds)


def remove():
    """Takes away the copy of Python, all work folders and the identity of the container."""
    container = _container()
    if base().exists():
        shutil.rmtree(base())
    container.forget()


def main(words):
    if words == ['remove']:
        remove()
        print('Removed.')
        return 0
    problems = self_check()
    print('\n'.join(f'WRONG: {text}' for text in problems) or 'The isolation works.')
    return 1 if problems else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
