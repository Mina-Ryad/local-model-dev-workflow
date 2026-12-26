"""Builds the remaining tasks of the app with the local model, one conversation per task. This file knows the screens,
build_services.py the backend.

    build_screens.py                 continue with the next task
    build_screens.py --only activity build one task and stop
    build_screens.py --status        update the progress page and stop
    build_screens.py --review        accept a finished screen or ask for a change

Each screen passes the same steps: write the model, write the page, safety filter, compile, its own tests, the acceptance
checks that came with the specification, one review, deliberate faults that its tests must notice, final test, pictures.
Files are only kept in the app when every step passes. Otherwise they are set aside and the app stays as it was.
A run that was stopped or cut off can simply be started again.
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import analysis                                                  # noqa: E402
import guard                                                     # noqa: E402
from digest import digest                                        # noqa: E402
from project import NAME, PURPOSE, SCREEN_MATERIAL               # noqa: E402
from progress import Status                                     # noqa: E402
from engine import AnswerError, Engine, EngineError, TooLong, keep_awake, tokens  # noqa: E402
from lessons import Lessons, signature, solved              # noqa: E402
from live import Live                                            # noqa: E402
from library import ROOT, Agent, json_answer                     # noqa: E402

ATTEMPTS = 2         # Fresh starts. The second one knows how the first one failed.
BUILD_ROUNDS = 4     # Repairs in one attempt.
COMPILE_ROUNDS = 3   # Repairs of compiler errors that do not count. They are quick, and a fresh start would lose working code.
REVIEW_ROUNDS = 2    # Repairs after the review before the reviewed version is restored.
START_AGAIN = 75     # Exit code that asks the .bat file to start this program again.
# Messages of Windows about its own look. A page test prints hundreds of them, and they would hide the real failure.
# Lines that also appear in passing runs. They once sent a repair after the wrong cause.
NOISE = re.compile(r'OpenThemeData\(\) failed|keyToAscii|instance of an invalid type, type id|abstractitemmodel\.checkindex'
                   r'|^\[ +(RUN|OK) +\]')
# How GoogleTest prints the characters of a QString.
UTF16 = re.compile(r'\{ (2-byte object <[0-9A-F]{2}-[0-9A-F]{2}>(?:, )?)+ \}')
PAUSES = (60, 300, 900, 1800)   # Seconds before the work starts again after a failure.
MOST_REMARKS = 30    # Findings of the static analysis for one answer of the model.
LEAST_TESTS = 6      # Test cases of model and page together.
LEAST_CONTEXT = 80000   # Project files, one long answer and room for the next request.
SPARE = 'before the change'                                             # folder in plan/runs/<screen> while a change is on its way
CAUSES = dict(answer='the model gave no usable answer', format='the model did not keep to the file format', filter='the safety filter refused the code',
              compile='the code did not compile', tests='the tests failed', weakened='the tests were too few or were removed')
# The same first lines for every agent and screen, so the engine reads the project files only once.
SYSTEM = f'You work on {NAME}, a Windows app in C++23 and Qt 6. {PURPOSE} The project files come first, then your role and your task.'


class Stuck(Exception):
    """The task could not be finished. The text says why, for the person."""


def free_memory():
    """Free memory in GB, or None when it cannot be read."""
    try:
        import psutil
        return psutil.virtual_memory().available / 2**30
    except Exception:   # Any problem here only means a slower, safer build.
        return None


def jobs(free_gb, cores):
    """How many files to compile at once. The loaded model leaves little memory, and one Qt file needs up to 0.6 GB."""
    if free_gb is None:
        return max(1, cores // 4)
    return min(max(1, int((free_gb - 1.5) / .7)), cores)


def cause(problem):
    """The kind of a failure, to notice when the same one comes back."""
    for start, kind in (('The safety filter', 'filter'), ('The build failed', 'compile'), ('The tests failed', 'tests'), ('Your change removed', 'weakened'),
                        ('There are only', 'weakened'), ('No file was found', 'format'), ('These paths', 'format'), ('The model did not write', 'format')):
        if problem.startswith(start):
            return kind
    return 'answer'


def preflight(engine):
    """One small task before the first screen. Returns '' or what is wrong with the loaded model."""
    if engine.context_known and engine.context < LEAST_CONTEXT:
        return f'The loaded model has a context of {engine.context:,} tokens. Load it with at least {LEAST_CONTEXT:,}, better 128K.'
    wanted = {'src/PingModel.hpp': '#pragma once\n// ready\n'}
    ask = ('This is a short check before the work. Return exactly this file and nothing else:\n\n'
           '=== FILE: src/PingModel.hpp ===\n#pragma once\n// ready\n=== END ===')
    for _ in range(2):
        try:
            answer, _ = engine.ask([dict(role='system', content=SYSTEM), dict(role='user', content=ask)], 8000)
        except AnswerError:
            continue
        if parse_files(answer) == wanted:
            return ''
    return 'The loaded model does not return files in the needed file format, so no screen would succeed. Load another version or tell Claude.'


def wait_for_model(status, connect=Engine, minutes=15, tell=None):
    """The loaded model. Waits for it as long as it takes, so the build can start first. After some minutes a window asks for it."""
    end, told, asked = time.monotonic() + 60 * minutes, False, False
    while True:
        try:
            return connect()
        except EngineError:
            if time.monotonic() > end and not asked:
                asked = True
                (tell or alert)('No model is loaded. Please load it in Strata Desktop. The build then goes on by itself.')
            if not told:
                told = True
                status.step(None, 'The app is ready. Load the model in Strata Desktop now')
            time.sleep(10)


def parse_files(answer):
    """Files from an answer. A code fence around the content is tolerated."""
    files = {}
    for path, body in re.findall(r'^=== FILE: (\S+) ===[ \t]*\n(.*?)^=== END ===', answer.replace('\r\n', '\n'), re.S | re.M):
        body = re.sub(r'\A\s*```\w*\n|\n```\s*\Z', '', body)
        files[path.strip('`')] = body.strip('\n') + '\n'
    return files


class App:
    """The app's source tree and its compiler."""

    def __init__(self, root=ROOT):
        self.dir = root / 'desktop-app'
        self.build = self.dir / 'build/screens'
        self.env = {k: v for k, v in os.environ.items() if k != 'APP_SHOW_HIDDEN'}   # Hidden values must never reach the model.
        self.prefix = []
        bundled = root / 'toolchain/msys64/ucrt64'
        if os.name == 'nt':
            system = os.environ.get('SystemRoot', r'C:\Windows')
            self.env['PATH'] = os.pathsep.join([str(bundled / 'bin'), system + r'\System32', system])
            self.prefix = ['-DCMAKE_PREFIX_PATH=' + bundled.as_posix()]

    def screen(self, name):
        return self.dir / 'screens' / name.lower()

    def register(self, name, present):
        """Adds or removes the screen's line in screens/CMakeLists.txt."""
        path = self.dir / 'screens/CMakeLists.txt'
        line = f'add_subdirectory({name.lower()})'
        lines = [x for x in path.read_text(encoding='utf8').splitlines() if x.strip() != line]
        self.put(path, '\n'.join(lines + [line] * present) + '\n')

    def has(self, name):
        listed = (self.dir / 'screens/CMakeLists.txt').read_text(encoding='utf8').splitlines()
        return f'add_subdirectory({name.lower()})' in listed and self.screen(name).is_dir()

    def remove(self, name):
        self.register(name, False)
        shutil.rmtree(self.screen(name), ignore_errors=True)

    @staticmethod
    def put(path, text):
        """Writes only what changed, so the compiler repeats only what it must."""
        if not path.is_file() or path.read_bytes() != text.encode('utf8'):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding='utf8', newline='\n')

    def write(self, name, files):
        folder = self.screen(name)
        for old in [p for p in folder.rglob('*') if p.is_file()]:
            if old.relative_to(folder).as_posix() not in {*files, 'CMakeLists.txt'}:
                old.unlink()
        for path, text in files.items():
            self.put(folder / path, text)
        part = lambda prefix, test: '\n        '.join(sorted(p for p in files if p.startswith(prefix) and test(p)))
        self.put(
            folder / 'CMakeLists.txt',
            f'app_add_screen({name}\n    MODEL_SOURCES\n        {part("src/", lambda p: True)}\n'
            f'    QML\n        {part("qml/", lambda p: True)}\n'
            f'    TESTS tests/{name}ModelTest.cpp\n    QML_TESTS tests/tst_{name}Page.qml\n)\n')
        self.register(name, True)

    def run(self, command, timeout):
        flags = dict(creationflags=subprocess.CREATE_NO_WINDOW) if os.name == 'nt' else {}
        # Windows looks programs up in the caller's PATH, not in the one given here, so use the full path.
        program = shutil.which(command[0], path=self.env.get('PATH'))
        if not program:
            raise EngineError(f'{command[0]} was not found. The compiler should be in toolchain/msys64.')
        try:
            done = subprocess.run([program, *command[1:]], cwd=self.dir, env=self.env, capture_output=True, timeout=timeout, **flags)
        except subprocess.TimeoutExpired:
            return 1, 'The command did not finish in time.'
        except OSError as error:
            raise EngineError(f'{command[0]} could not be started: {error.strerror}') from None
        return done.returncode, (done.stdout + done.stderr).decode('utf8', errors='replace')

    def notices(self, name):
        """Whether the model tests of one screen fail now. None when the code does not even compile."""
        lower = name.lower()
        if self.make(f'app_{lower}_model_test')[0]:
            return None
        return self.run(['ctest', '--test-dir', str(self.build), '-R', f'^{lower}_model$'], 200)[0] != 0

    def picture(self, screen, target, dark):
        program = self.build / 'bin' / (f'{NAME}.exe' if os.name == 'nt' else NAME)
        target.parent.mkdir(parents=True, exist_ok=True)
        code, _ = self.run([str(program), '--check', str(target), '--screen', screen, *(['--dark'] if dark else [])], 60)
        return code == 0 and target.is_file()

    def make(self, target=''):
        parallel = str(jobs(free_memory(), os.cpu_count() or 4))
        return self.run(['cmake', '--build', str(self.build), '--parallel', parallel, *(['--target', target] if target else [])], 1800)

    def compile(self, name=None):
        """Builds the app. The small parts of one screen come first, because their errors are found sooner."""
        lower = name.lower() if name else ''
        return self.compile_targets(([f'app_{lower}_model_test', f'app_screen_{lower}_qml_test'] if name else []) + [''])

    def compile_targets(self, targets):
        """Builds these targets one after the other, up to the first error. '' means the whole app."""
        code, output = self.run(['cmake', '-S', '.', '-B', str(self.build), '-G', 'Ninja', '-DCMAKE_BUILD_TYPE=Debug',
                                 '-DAPP_WERROR=ON', '-DCMAKE_EXPORT_COMPILE_COMMANDS=ON', *self.prefix], 300)
        for target in targets:
            if code == 0:
                code, output = self.make(target)
        return code == 0, self.shorten(output, r'error|undefined reference|Warning:|FAILED') if output else ''

    def test(self, only=''):
        """Runs all tests, or only the test program with this name."""
        code, output = self.run(['ctest', '--test-dir', str(self.build), '--output-on-failure', *(['-R', f'^{only}$'] if only else [])], 600)
        return code == 0, crashed(output) + self.shorten(output, r'ASSERT|terminate called|FAIL|Failure|Failed|Exception|QWARN|Actual|Expected|^ +Input:|[Ww]hich is|qrc:|\.cpp:\d|\.qml:\d')

    def shorten(self, output, pattern):
        """The lines that explain a failure, with short paths, at most 90 of them."""
        lines = output.replace(self.dir.as_posix() + '/', '').replace(str(self.dir) + os.sep, '').splitlines()
        lines = [UTF16.sub(readable, line) for line in lines if not NOISE.search(line)]
        keep = sorted({j for i, line in enumerate(lines) if re.search(pattern, line) for j in range(i, i + 3) if j < len(lines)})
        picked = [lines[i][:900 if lines[i].startswith('  Input:') else 260] for i in keep if '/usr/bin/c++' not in lines[i] and 'g++.exe' not in lines[i]]
        return '\n'.join(picked[:90]) or '\n'.join(lines[-30:])


def crashed(output):
    """Names the tests that ended their program. GoogleTest prints no failure for them."""
    running, names = None, []
    for line in output.splitlines():
        if begins := re.search(r'\[ RUN +\] (\S+)', line):
            running = begins[1]
        elif re.search(r'\[ +(OK|FAILED|SKIPPED) +\]', line):
            running = None
        elif running and re.search(r'^Test time =|^The following tests FAILED|% tests passed|Test +#\d+:', line):
            names.append(running)
            running = None
    return ''.join(f'The program crashed or hung during the test {name}. No later test ran.\n' for name in names)


def readable(match):
    """The text of a QString that GoogleTest printed as bytes."""
    data = ''.join(low + high for low, high in re.findall(r'<(..)-(..)>', match[0]))
    return '"' + bytes.fromhex(data).decode('utf-16-le', 'replace') + '"'


class ScreenBuilder:
    """Writes, checks and repairs one screen. ServiceBuilder changes the steps that differ for backend code."""
    thing, profile, planted = 'screen', 'screen', 5      # planted: how many deliberate faults its tests have to notice
    first_step, reviewer = 'Writing the model', 'code-reviewer'

    def __init__(self, app, engine, status, item):
        self.app, self.engine, self.status = app, engine, status
        self.name, self.id = item['name'], item['id']
        spec = app.dir / 'plan/specs' / f'{self.id}.md'
        self.spec = spec.read_text(encoding='utf8') if spec.is_file() else 'No written specification. The current screen shows what is wanted.'
        self.folder = app.dir / 'plan/runs' / self.id
        self.lessons = Lessons(app.dir / 'plan/runs/lessons.json')
        checks = app.dir / 'plan/acceptance' / f'{self.id}.json'
        self.checks = checks.read_text(encoding='utf8') if checks.is_file() else ''
        self.builder, self.fixer = Agent('cpp', 'screen-builder'), Agent('cpp', 'build-fixer')
        self.files, self.messages, self.lesson, self.fixer_known = {}, [], '', False
        self.used = 0        # Tokens of the conversation so far. The server also keeps the reasoning, which the messages here do not show.
        self.most = (0, 0)   # Test cases and checks. Repairs may not shrink them.

    # Where the files stand. A service overrides these.

    def present(self):
        return self.app.has(self.name)

    def place(self, files):
        self.app.write(self.name, files)

    def withdraw(self):
        self.app.remove(self.name)

    def notices(self):
        """Whether the tests of this task fail now. None when the code does not compile."""
        return self.app.notices(self.name)

    def findings(self):
        return analysis.findings(self.app, self.name, self.files, lambda text: self.status.log(self.id, text))

    # Conversation

    def material(self):
        """What the model reads first. Identical for every screen, so the engine can reuse it."""
        return '\n\n'.join(f'----- {p} -----\n' + (self.app.dir / p).read_text(encoding='utf8') for p in SCREEN_MATERIAL)

    def opening(self, agent):
        """The start of every conversation: project files, role, specification, checks."""
        return (f'{self.material()}\n\n----- YOUR ROLE -----\n{agent.instructions}\n\n----- SPECIFICATION: {self.name} -----\n{self.spec}\n\n'
                f'----- ACCEPTANCE CHECKS -----\nThese run with the sample data after your own tests. You cannot change them.\n{self.checks}{self.experience()}\n\n')

    def experience(self):
        """What earlier tasks and earlier attempts at this one taught."""
        learned = self.lessons.text()
        learned = f'\n\n----- LESSONS FROM EARLIER {self.thing.upper()}S -----\nThese mistakes were made and solved before. Avoid them.\n{learned}' if learned else ''
        lesson = f'\n\nAn earlier attempt at this {self.thing} was given up. Plan so that this cannot happen again:\n{self.lesson}' if self.lesson else ''
        return learned + lesson

    def shrink(self, agent, text, always=False):
        """Starts a new conversation with the current files when the old one no longer fits."""
        needed = max(sum(tokens(m['content']) for m in self.messages), self.used + tokens(text)) + agent.answer_tokens
        if not self.files or needed <= self.engine.context and not always:
            return
        self.messages = [dict(role='system', content=SYSTEM),
                         dict(role='user', content=f'{self.opening(agent)}The {self.thing} as it is now:\n\n{self.listing()}\n\n{text}')]

    def listing(self):
        return '\n\n'.join(f'----- {p} -----\n{t}' for p, t in sorted(self.files.items()))

    def ask(self, agent, text):
        request, before, too_long = text, self.messages, False
        for number in (1, 2, 3):
            self.messages = [*before, dict(role='user', content=request)]
            self.shrink(agent, request, too_long)
            started = time.time()
            try:
                answer, stats = self.engine.ask(self.messages, agent.answer_tokens, agent.effort,
                                                lambda live: self.status.live(live, started), .4 if self.lesson else .15)
                break
            except TooLong:
                if too_long or number == 3 or not self.files:
                    raise
                too_long = True
            except AnswerError as problem:
                if number == 3:
                    raise Stuck(f'{problem} This happened three times in a row.') from None
                self.status.step(self.id, 'Asking again after an unusable answer')
                request = f'{text}\n\nYour last answer could not be used: {problem} Think briefly and return only the files asked for.'
        self.messages.append(dict(role='assistant', content=answer))
        self.used = stats['read'] + stats['wrote']
        self.status.spent(self.id, stats)
        self.save('conversation.json', json.dumps(self.messages, ensure_ascii=False, indent=1))
        return answer

    def save(self, name, text):
        self.folder.mkdir(parents=True, exist_ok=True)
        (self.folder / name).write_text(text, encoding='utf8', newline='\n')

    def take(self, answer):
        """Merges the returned files. Returns a message for the model when something is not acceptable."""
        new = parse_files(answer)
        if not new:
            return 'No file was found in your answer. Use the exact === FILE: path === and === END === lines.'
        wrong = [p for p in new if not guard.allowed_path(p, self.name, self.profile)]
        if wrong:
            return self.refusal(wrong)
        if any(re.search(r'NOLINT|qmllint disable', text) for text in new.values()):
            return 'Do not switch a check off with a comment. Correct the cause, or leave the code as it was.'
        self.files.update(analysis.formatted(self.app, new))
        return ''

    def refusal(self, wrong):
        return 'These paths are not part of a screen: ' + ', '.join(wrong)

    def missing(self):
        n = self.name
        needed = [f'src/{n}Model.hpp', f'src/{n}Model.cpp', f'tests/{n}ModelTest.cpp', f'qml/{n}Page.qml', f'tests/tst_{n}Page.qml']
        return [p for p in needed if p not in self.files]

    def start_conversation(self):
        self.files, self.most, self.fixer_known, self.used = {}, (0, 0), False, 0
        self.messages = [dict(role='system', content=SYSTEM)]
        self.status.step(self.id, self.first_step)

    def write_first_version(self):
        n = self.name
        self.start_conversation()
        problem = self.take(self.ask(self.builder, self.opening(self.builder) +
                                     f'Write src/{n}Model.hpp, src/{n}Model.cpp and tests/{n}ModelTest.cpp now. '
                                     'Add more src files only if the specification needs its own list model.'))
        self.status.step(self.id, 'Writing the page')
        problem = self.take(self.ask(self.builder, (problem + '\n' if problem else '') +
                                     f'Now write qml/{n}Page.qml and tests/tst_{n}Page.qml for that model.')) or problem
        if self.missing():
            self.take(self.ask(self.builder, f'{problem} Still missing: {", ".join(self.missing())}. Write them now.'))
        if self.missing():
            raise Stuck('The model did not write all files: ' + ', '.join(self.missing()))

    def verify(self):
        """Returns '' when the screen passes, or the output that explains the failure."""
        refused = [p for path, text in self.files.items() for p in guard.problems(path, text, self.files, self.name)]
        if refused:
            return 'The safety filter refused this code:\n' + '\n'.join(refused)
        cases, checks = guard.strength(self.files)
        if cases < LEAST_TESTS:
            return f'There are only {cases} test cases for the model and the page together. Cover every point of the specification, at least {LEAST_TESTS}.'
        if cases < self.most[0] or checks < .75 * self.most[1]:
            return (f'Your change removed tests. There were {self.most[0]} test cases with {self.most[1]} checks and now there are {cases} with {checks}. '
                    'Put them back and repair the cause instead.')
        self.most = max(cases, self.most[0]), max(checks, self.most[1])
        self.status.note(self.id, tests=cases, checks=checks)
        self.place(self.files)
        self.status.step(self.id, 'Compiling')
        passed, output = self.app.compile(self.name)
        if not passed:
            return 'The build failed:\n' + output
        self.status.step(self.id, 'Testing')
        passed, output = self.app.test()
        return '' if passed else 'The tests failed:\n' + output

    def repair(self, rounds):
        problem, last = self.verify(), None
        lesson = None   # The code problem to solve, with the files that had it.
        number = compiling = 0
        while problem:
            if cause(problem) in ('compile', 'tests', 'filter') and not lesson:
                lesson = problem, dict(self.files)
            if cause(problem) == 'compile' and problem != last and compiling < COMPILE_ROUNDS:
                compiling += 1
                step = f'Repairing a compiler error, {compiling} of {COMPILE_ROUNDS}'
            elif number < rounds:
                number += 1
                step = f'Repairing, {number} of {rounds}'
            else:
                raise Stuck(problem)
            self.status.problem(self.id, problem)
            self.status.step(self.id, step)
            hint = 'The result did not change. Your last idea was wrong, so look for a different cause.\n' if problem == last else ''
            refused = self.take(self.ask(self.fixer, self.fixer_role() + hint + problem))
            last, problem = problem, refused or self.verify()
            if lesson and solved(lesson[0], problem):
                self.lessons.add(self.name, *lesson, self.files)
                lesson = None

    def fixer_role(self):
        """The fixer's instructions, once per conversation."""
        known, self.fixer_known = self.fixer_known, True
        return '' if known else self.fixer.instructions + '\n\n'

    def review(self):
        """One independent look. Only findings with a real quote count."""
        self.status.step(self.id, 'Reviewing')
        reviewer = Agent('cpp', self.reviewer)
        messages = [dict(role='system', content=SYSTEM),
                    dict(role='user', content=f'{self.opening(reviewer)}The finished {self.thing}:\n\n{self.listing()}')]
        flat = lambda text: ' '.join(str(text).split())
        found = None
        for _ in range(2):      # An answer that cannot be read is no review, so ask once more.
            try:
                answer, stats = self.engine.ask(messages, reviewer.answer_tokens, reviewer.effort)
                self.status.spent(self.id, stats)
                found = json_answer(answer).get('findings')
            except (AnswerError, ValueError):
                continue
            if isinstance(found, list):
                break
            found = None
        real = [f for f in found or [] if isinstance(f, dict) and len(flat(f.get('quote', ''))) >= 4
                and flat(f['quote']) in flat(self.files.get(f.get('file'), '')) and f.get('problem')]
        self.save('review.json', json.dumps(dict(kept=real, dropped=len(found or []) - len(real), readable=found is not None), indent=1))
        return real

    def unnoticed(self):
        """Breaks the model in a few places. Returns the changes that no model test noticed."""
        self.status.step(self.id, 'Checking the tests with deliberate faults')
        tried, missed = 0, []
        planned = guard.faults(self.files, self.planted)
        for count, (path, number, old, new) in enumerate(planned, 1):
            self.status.part(count, len(planned))
            lines = self.files[path].split('\n')
            lines[number] = new
            self.place({**self.files, path: '\n'.join(lines)})
            noticed = self.notices()
            tried += noticed is not None
            if noticed is False:
                missed.append(f'- {path}: `{old.strip()}` was changed to `{new.strip()}`')
        self.place(self.files)
        self.status.note(self.id, faults=tried, noticed=tried - len(missed))
        self.save('faults.txt', '\n'.join(missed) + '\n')
        return missed

    def analyse(self):
        """Findings of clang-tidy and qmllint about the current files. None when they are not installed."""
        self.status.step(self.id, 'Analysing with clang-tidy')
        found = self.findings()
        if found is not None:
            self.status.note(self.id, remarks=len(found), serious=sum(f.serious for f in found))
            self.save('analysis.txt', '\n'.join(map(str, found)) + '\n')
        return found

    def correct(self):
        """Lets the model correct what the static analysis finds. A screen that works is never given up for this."""
        found = self.analyse()
        agent, first = Agent('cpp', 'analysis-fixer'), len(found or [])
        for _ in range(2):
            if not found:
                break
            before, most = dict(self.files), self.most
            self.status.step(self.id, 'Correcting what clang-tidy found')
            try:
                refused = self.take(self.ask(agent, f'{agent.instructions}\n\nThe {self.thing} passes its tests. The findings:\n' + '\n'.join(map(str, found[:MOST_REMARKS]))))
                if refused:
                    raise Stuck(refused)
                self.repair(REVIEW_ROUNDS)
            except Stuck:
                self.files, self.most = before, most
                if self.verify():
                    raise
                break
            found = self.analyse() or []
        if found is None:
            return ''
        self.status.note(self.id, corrected=max(0, first - len(found)))
        serious = sum(f.serious for f in found)
        return f'Static analysis: {len(found)} findings are open, {serious} of them possible mistakes' if found else ''

    def improve(self, findings, missed):
        """Gives review findings and unnoticed faults to the model once. Returns what stays open."""
        text = ''
        if findings:
            text += ('A reviewer reported these points. Fix those that are right, and add a test for each. '
                     'Ignore any that contradict the specification.\n' +
                     '\n'.join(f"- {f['file']}: `{f['quote']}` {f['problem']} Suggested: {f.get('fix', '')}" for f in findings) + '\n\n')
        if missed:
            text += ('Each change below broke the model on purpose, and your tests still passed. Add a test that notices it. '
                     'Leave one out if it cannot change the result.\n' + '\n'.join(missed))
        before, most = dict(self.files), self.most
        self.status.step(self.id, 'Improving after the review')
        try:
            refused = self.take(self.ask(self.fixer, f'{self.fixer_role()}The {self.thing} passes its tests. {text}'))
            if refused:
                raise Stuck(refused)
            self.repair(REVIEW_ROUNDS)
            return ''
        except Stuck:
            # The reviewed version worked. Keep it and leave the points for a person.
            self.files, self.most = before, most
            if self.verify():
                raise
            return f'Open review points: {len(findings) + len(missed)}'

    def build(self):
        self.first_working_version()
        note = self.polish()
        self.keep('files')
        self.status.note(self.id, pictures=self.take_pictures(self.folder))
        self.status.finish(self.id, note)

    def first_working_version(self):
        for number in range(1, ATTEMPTS + 1):
            self.status.note(self.id, attempt=number)
            try:
                self.write_first_version()
                self.repair(BUILD_ROUNDS)
                return
            except Stuck as problem:
                self.keep(f'attempt-{number}')
                if number == ATTEMPTS:
                    raise
                self.lesson = str(problem)[:2000]
                self.withdraw()
                self.status.step(self.id, 'Starting over with what was learned')

    def polish(self):
        """Review, deliberate faults and static analysis of a version that works. Returns what stays open."""
        findings, missed = self.review(), self.unnoticed()
        note = self.improve(findings, missed) if findings or missed else ''
        if not findings and not missed and self.verify():
            raise Stuck('The final test failed although nothing had changed.')
        return '. '.join(filter(None, (note, self.correct())))

    def take_pictures(self, folder, prefix=''):
        self.status.step(self.id, 'Taking pictures')
        return [name for name, dark in (('light', False), ('dark', True)) if self.app.picture(self.id, folder / f'{prefix}{name}.png', dark)]

    def restore(self):
        """Puts the screen back to the copy from before a change."""
        spare = self.folder / SPARE
        shutil.rmtree(self.app.screen(self.name), ignore_errors=True)
        shutil.copytree(spare, self.app.screen(self.name))
        shutil.rmtree(spare)

    def change(self, wish, repair=''):
        """Changes a finished screen the way a person asked for. It stays as it was when the change does not pass every check.

        repair names the checks on GitHub that failed, when the wish is their output and not the words of a person.
        """
        place, spare = self.app.screen(self.name), self.folder / SPARE
        shutil.rmtree(spare, ignore_errors=True)
        half = shutil.copytree(place, spare.with_suffix('.part'), dirs_exist_ok=True)
        half.rename(spare)                                            # a copy with the final name is always complete
        self.files = {p.relative_to(place).as_posix(): p.read_text(encoding='utf8') for p in sorted(place.rglob('*')) if p.suffix in ('.cpp', '.hpp', '.qml')}
        self.most, self.fixer_known, self.used = guard.strength(self.files), False, 0
        self.messages = [dict(role='system', content=SYSTEM)]
        self.status.step(self.id, 'Repairing what GitHub found' if repair else 'Changing the screen as you asked')
        agent, task = self.builder, (f'The person who uses the app looked at this screen and wishes:\n{wish}\n\n'
                                     'Change the screen accordingly and keep everything else. Add or adapt tests. Return only the files you change.')
        if repair:
            agent, task, self.fixer_known = self.fixer, f'{wish}\n\nRepair the cause and keep everything else. Return only the files you change.', True
        try:
            before = dict(self.files)
            refused = self.take(self.ask(agent, f'{self.opening(agent)}The screen as it is now:\n\n{self.listing()}\n\n{task}'))
            if refused:
                raise Stuck(refused)
            self.repair(REVIEW_ROUNDS)
            if repair:
                left = self.correct()      # GitHub refuses every finding, so a repair must not bring a new one.
                if self.files == before:
                    raise Stuck('The model changed nothing.')
                if left and 'Static analysis' in repair:
                    raise Stuck(left)
        except BaseException as problem:
            self.restore()
            if not isinstance(problem, Stuck):
                raise
            self.save('failed change.txt', f'{wish}\n\n{problem}\n')
            self.status.log(self.id, 'The repair for GitHub did not pass the checks here. Claude has to look at it' if repair else
                            'The change did not pass the checks. The screen is as it was')
            return False
        shutil.rmtree(spare)
        if self.status.item(self.id).get('done') and not repair:
            self.take_pictures(self.app.dir / 'plan/pictures', f'{self.id}-')
            self.status.uses_png(self.id)
        else:
            self.take_pictures(self.folder)
            self.keep('files')
        self.status.note(self.id, changed=time.time(), repair=repair)
        self.status.log(self.id, f'Repaired after GitHub reported: {repair}' if repair else 'Changed as you asked')
        return True

    def keep(self, name):
        """A copy of the current files in the run folder."""
        shutil.rmtree(self.folder / name, ignore_errors=True)
        for path, text in self.files.items():
            self.app.put(self.folder / name / path, text)

    def set_aside(self):
        """Keeps the unfinished files for inspection and takes the task out of the app."""
        if self.files:
            self.keep('unfinished')
        self.withdraw()


def builder_for(app, engine, status, item):
    """The builder for a task of the plan."""
    if item['builder'] == 'service':
        from build_services import ServiceBuilder    # It needs this module itself, so it is loaded late.
        return ServiceBuilder(app, engine, status, item)
    return ScreenBuilder(app, engine, status, item)


def only_one(path):
    """Holds a lock until the program ends, even if it is killed. None when another run has it."""
    path.parent.mkdir(parents=True, exist_ok=True)
    handle = open(path, 'a+')
    handle.seek(0)
    try:
        if os.name == 'nt':
            import msvcrt
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        handle.close()
        return None
    return handle


def recover(app, status):
    """Brings app and progress back together after a run that was killed or files that changed by hand."""
    for item in status.screens():
        if (app.dir / 'plan/runs' / item['id'] / SPARE).is_dir():
            ScreenBuilder(app, None, status, item).restore()
            status.log(item['id'], 'A change was cut off. The screen is as it was')
    for item in status.local_items():
        builder = builder_for(app, None, status, item)
        if item['builder'] == 'service' and builder.copy.is_file():
            builder.restore()
            status.log(item['id'], 'A second check was cut off. The service is as it was')
        state, present = status.of(item['id']).get('state'), builder.present()
        if state == 'working':
            builder.withdraw()
            status.interrupted(item['id'])
        elif present and state != 'built':
            status.finish(item['id'], 'Was already in the app')
        elif state == 'built' and not present:
            status.interrupted(item['id'])


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--only')
    parser.add_argument('--retry', action='store_true', help='also try screens that were set aside before')
    parser.add_argument('--status', action='store_true')
    parser.add_argument('--review', action='store_true')
    parser.add_argument('--yes', action='store_true', help='allow tests of model-written code without asking')
    arguments = parser.parse_args()

    app = App()
    lock = only_one(app.dir / 'plan/runs/lock')
    if not lock:
        print('Another build is already running. Its progress is in desktop-app/Development progress.html.')
        return 1
    status = Status(app.dir)
    recover(app, status)
    if arguments.status:
        status.write()
        return 0
    if arguments.review:
        status.say = lambda text: print('  ' + text)
        with keep_awake():
            return review_screens(app, status)
    if not arguments.yes:
        print('The local model writes code. Before it is compiled, a filter refuses code that uses files, network or programs.')
        print('Code that passes is then compiled and tested on this PC.')
        if input('Continue? Type y and press Enter: ').strip().lower() != 'y':
            return 0
        failed = [i['title'] for i in status.local_items() if status.of(i['id']).get('state') == 'stuck']
        if failed and not arguments.only:
            arguments.retry = input(f'Try again what was set aside ({", ".join(failed)})? y or n: ').strip().lower() == 'y'
    import keep_building   # These two need this module itself, so they are loaded late.
    import save_to_git
    (app.dir / 'plan/runs/stop').unlink(missing_ok=True)
    save_to_git.start_beside()
    keep_building.start_beside()
    status.say = lambda text: print(time.strftime('%H:%M  ') + text)
    with keep_awake():
        return keep_going(app, status, lambda: run(app, status, arguments))


def keep_going(app, status, work, wait=time.sleep, tell=None):
    """Starts the work again by itself after a failure. Only when that does not help, it shows a window and waits.

    While it waits, the file plan/runs/start starts it again with the current tools. That also works from outside while the PC is locked.
    """
    tell, left, start = tell or alert, list(PAUSES), app.dir / 'plan/runs/start'
    start.unlink(missing_ok=True)

    def wait_for_start(problem):
        status.idle(problem)
        tell(problem)
        print('This window waits for Claude to start the work again. Leave it open.')
        try:
            while not start.exists():
                wait(20)
        except KeyboardInterrupt:
            return 1
        start.unlink(missing_ok=True)
        return START_AGAIN

    while True:
        finished = sum(i.get('state') == 'built' for i in status.state['items'].values())
        try:
            code = work()
            return code if code in (0, START_AGAIN) else wait_for_start(status.state['now']['step'])
        except KeyboardInterrupt:
            status.idle('Stopped by you. The unfinished work starts again next time.')
            return 1
        except Exception as error:
            if not isinstance(error, EngineError):
                traceback.print_exc()
            problem = str(error) or type(error).__name__
        if sum(i.get('state') == 'built' for i in status.state['items'].values()) > finished:
            left = list(PAUSES)   # It got further, so this is a new problem.
        if not left:
            return wait_for_start(problem)
        pause = left.pop(0)
        status.idle(f'Stopped, and starts again by itself in {pause // 60} min. {problem}')
        try:
            wait(pause)
        except KeyboardInterrupt:
            status.idle('Stopped by you.')
            return 1
        recover(app, status)


def alert(text):
    """A window in front of all others, in a process of its own, so nothing waits for the click."""
    if os.name != 'nt':
        return
    show = 'import ctypes, sys; ctypes.windll.user32.MessageBoxW(0, sys.argv[1], sys.argv[2] + " build needs a look", 0x50030)'
    subprocess.Popen([sys.executable, '-I', '-c', show, text[:600], NAME], creationflags=subprocess.CREATE_NO_WINDOW)


def write_digest(app, status):
    lessons = '\n'.join(filter(None, (Lessons(app.dir / f'plan/runs/{name}').text() for name in ('lessons.json', 'lessons-services.json'))))
    (app.dir / 'plan/runs/digest.md').write_text(digest(status.plan, status.state, lessons), encoding='utf8', newline='\n')


def review_screens(app, status, connect=Engine, ask=input):
    """A small menu: accept a finished screen or describe what should be different."""
    while True:
        screens = [i for i in status.screens() if app.has(i['name'])]
        print('\nFinished screens:')
        for number, item in enumerate(screens, 1):
            print(f'  {number}  {item["title"]}' + ('' if item.get('done') else '   (needs your look)'))
        choice = ask('Number of the screen, or Enter to finish: ').strip()
        if not choice:
            return 0
        if not choice.isdigit() or not 1 <= int(choice) <= len(screens):
            continue
        item = screens[int(choice) - 1]
        what = ask(f'{item["title"]}: a = accept, c = change something, Enter = back: ').strip().lower()
        if what == 'a' and not item.get('done'):
            status.accept(item['id'])
            print(f'{item["title"]} is accepted.')
        elif what == 'c':
            wish = ask('What should be different? Describe it in your own words: ').strip()
            if wish:
                try:
                    engine = connect()
                    engine.notice = lambda text: status.log(None, text)
                    print('This takes a few minutes. Follow it on the progress page.')
                    changed = ScreenBuilder(app, engine, status, item).change(wish)
                    print('Done. Look at the new picture on the progress page.' if changed else 'The change did not pass the checks, so the screen is as it was.')
                    status.idle('The change is finished.' if changed else 'The change was not possible.')
                except EngineError as problem:
                    status.idle(str(problem))


def tools():
    """A fingerprint of these programs, to notice an update while a build runs."""
    return {p.name: p.read_bytes() for p in Path(__file__).resolve().parent.glob('*.py')}


def repair_from_github(app, status, engine):
    """Lets the model repair the screens that failed on GitHub. The save window fetched the results, this only reads them."""
    import github_results   # Needs this module itself, so it is loaded late.
    for repair in github_results.open_repairs(app.dir):
        item = next((i for i in status.screens() if repair.owner == f'screens/{i["id"]}' and app.has(i['name'])), None)
        if not item:
            continue
        try:
            passed = ScreenBuilder(app, engine, status, item).change(repair.text, ', '.join(repair.checks))
        except TooLong:
            passed = False
        github_results.tried(app.dir, repair, passed)


def run(app, status, arguments, connect=Engine):
    started_with = tools()
    # The first build is the largest one. It needs no model, and without one it has all the memory.
    status.step(None, 'Building the app before the first task')
    passed, output = app.compile()
    passed, output = app.test() if passed else (passed, output)
    if not passed:
        raise EngineError('The app does not build before any new task. Nothing was changed.\n' + output[:1500])
    engine = wait_for_model(status, connect)
    engine.notice = lambda text: status.log(None, text)
    engine.hear = Live(app.dir / 'plan/runs/live.txt').add
    status.engine(engine.model, engine.context)
    print(f'Model: {engine.model}, ' + (f'{engine.context:,} tokens of context' if engine.context_known else 'context size unknown'))
    status.step(None, 'Checking the model with a small task')
    problem = preflight(engine)
    if problem:
        raise EngineError(problem)
    last = None
    queue = status.waiting(arguments.only, arguments.retry)
    for item in queue:   # Grows when a task is set aside for the first time, and when a finished one lets others start.
        if tools() != started_with:
            status.idle('The build tools were updated. The build goes on with the new version.')
            return START_AGAIN
        if item['id'] not in [i['id'] for i in Status(app.dir).local_items()]:
            continue   # Somebody else took this task from the plan in the meantime.
        repair_from_github(app, status, engine)
        builder = builder_for(app, engine, status, item)
        earlier = status.of(item['id'])
        again = earlier.get('state') == 'stuck'
        if again:
            builder.lesson, last = earlier.get('problem', ''), None
        status.start(item['id'])
        try:
            builder.build()
            write_digest(app, status)
            last = None
            status.plan = Status(app.dir).plan
            if not arguments.only:
                known = [i['id'] for i in queue]
                queue += [i for i in status.waiting(retry=arguments.retry) if i['id'] not in known]
        except (Stuck, TooLong) as problem:   # A task that is too long for the model must not hold up the others.
            builder.set_aside()
            kind = cause(str(problem))
            status.note(item['id'], cause=kind, second=again)
            status.stuck(item['id'], str(problem))
            write_digest(app, status)
            # Different mistakes say nothing about the next task. The same one twice does.
            same = (kind, '' if kind in ('answer', 'format', 'weakened') else signature(str(problem)))
            if same == last:
                status.idle(f'Stopped, because two tasks failed for the same reason: {CAUSES[kind]}')
                return 1
            last = same
            if not again:
                queue.append(item)
        except BaseException:
            builder.set_aside()
            status.interrupted(item['id'])
            raise
    repair_from_github(app, status, engine)
    if not arguments.only:
        from build_services import recheck_services
        if not recheck_services(app, status, engine, lambda: tools() != started_with or Status(app.dir).waiting()):
            status.idle('New tasks or new build tools have arrived. The build goes on with them.')
            return START_AGAIN
    status.idle('Everything that can start now has been tried.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
