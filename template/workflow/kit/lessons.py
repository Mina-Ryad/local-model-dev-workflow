"""Remembers how earlier screens solved a problem, so that later screens do not repeat it."""
import difflib
import json
import re

START = dict(filter='The safety filter', build='The build failed', tests='The tests failed')
IMPORTANT = (r'\berror:', r'(?:Model|Page), ', r'FAIL!|\bActual\b|is not |Cannot |: Failure')


# What CTest says about a whole test program. It differs from run to run and explains nothing.
PROGRAM = re.compile(r'(?:\d+/\d+ )?Test\s+#\d+: (\w+) \.*\s*(?:\*\*\*\s*)?\w.*')


def signature(problem):
    """The first line that says what went wrong, without folder, line number and test duration."""
    lines = [' '.join(line.split()) for line in problem.splitlines()[1:]] or [problem]
    line = next((l for pattern in IMPORTANT for l in lines if re.search(pattern, l)), lines[0])
    line = PROGRAM.sub(r'\1 failed', line)
    line = re.sub(r'\s*\(\d+ ms\)|\s+[\d.]+ sec\b', '', line)
    return re.sub(r'\S*?([\w.]+\.(?:cpp|hpp|qml))(?::\d+)+', r'\1', line)[:200]


def failed_tests(problem):
    """Names of the failed test functions, and of the test programs they are in."""
    functions = set(re.findall(r'\[\s+FAILED\s+\] (\w[\w/]*\.[\w/]+)', problem)) | set(re.findall(r'FAIL!\s*: ([\w:]+)', problem))
    programs = {m[1] for line in problem.splitlines() if (m := PROGRAM.search(line)) and 'Passed' not in line}
    return functions, programs


def solved(problem, now):
    """Whether a repair really solved a problem. Something else failing first proves nothing."""
    if not now:
        return True
    kind, new = (next((k for k in ('filter', 'build', 'tests') if text.startswith(START[k])), '') for text in (problem, now))
    if kind == 'tests':
        (functions, programs), (still, running) = failed_tests(problem), failed_tests(now)
        if new != 'tests' or not functions | programs:
            return False
        # Without names on both sides, a program that still fails may still have the old mistake.
        return not functions & still if functions and still else not programs & running
    if kind == 'build':
        old = signature(problem)
        return new == 'tests' or new == 'build' and all(old != signature('\n' + line) for line in now.splitlines()[1:])
    return new in ('build', 'tests')


class Lessons:
    """The newest lessons first, one per problem."""

    def __init__(self, path):
        self.path = path
        try:
            self.items = [x for x in json.loads(path.read_text(encoding='utf8')) if isinstance(x, dict) and x.get('problem') and self.useful(x['problem'])]
        except (OSError, ValueError, TypeError):
            self.items = []

    @staticmethod
    def useful(name):
        """Only a message with a cause can help later. "documents_page failed" cannot."""
        return not PROGRAM.search(name) and not re.fullmatch(r'\w+ failed', name)

    def add(self, screen, problem, before, after):
        name, changed = signature(problem), []
        if not self.useful(name):
            return
        # When the message names a file of the screen, only that file matters.
        named = [path for path in after if path.rpartition('/')[2] in name and before.get(path) != after[path]]
        for path in named or sorted(after):
            old, new = before.get(path, '').splitlines(), after[path].splitlines()
            changed += [line[0] + ' ' + line[1:].strip()[:160] for line in difflib.unified_diff(old, new, n=0, lineterm='')
                        if line[:1] in '+-' and line[:3] not in ('+++', '---') and line[1:].strip()]
        if not changed:
            return
        # The same mistake on another screen has another file name.
        same = lambda text: re.sub(r'\b[A-Z]\w*(?=(?:Model|Page)\b)', '', text)
        self.items = [x for x in self.items if same(x['problem']) != same(name)]
        self.items = [dict(screen=screen, problem=name, changed=changed[:6]), *self.items][:30]
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self.items, ensure_ascii=False, indent=1), encoding='utf8')

    def text(self, limit=8):
        return '\n'.join(f'- {x["problem"]}\n  Solved in {x["screen"]} by:\n' + '\n'.join('    ' + c for c in x['changed']) for x in self.items[:limit])
