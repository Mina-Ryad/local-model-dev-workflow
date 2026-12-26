"""Lets the local model check and document the finished app: a look at the design patterns, four documents, and comments.

Runs after build_screens.py and works through the plan's items with the builder "docs". Documents are checked against
the source: every file and class they name must exist. For comments the model only names a line and a text. This program
inserts them, so the code itself cannot change, and the app is compiled and tested afterwards.
A run that was stopped can be started again. New modules are documented at the next run. The comments come after the
backend: until then their item in the plan has the builder "later".
"""
import re
import sys
import textwrap
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from diagrams import BLOCK, drawings, program, with_pictures      # noqa: E402
from build_screens import LEAST_CONTEXT, SYSTEM, App, Stuck, keep_going, only_one, wait_for_model  # noqa: E402
from engine import AnswerError, EngineError, keep_awake, tokens   # noqa: E402
from library import Agent, json_answer                            # noqa: E402
from live import Live                                             # noqa: E402
from progress import Status                                       # noqa: E402
import keep_building                                             # noqa: E402
import save_to_git                                               # noqa: E402

ROUNDS = 3        # Versions of one document, or requests for one module's comments.
STRETCH = 15      # Lines of code without any comment before the model is asked again.
WIDTH = 100
WRITERS = dict(architecture='architecture-writer', highlevel='high-level-designer', lowlevel='low-level-designer', dataflow='data-flow-analyst')
CODE = ('.cpp', '.hpp', '.qml')

DOCUMENTS = {
    'architecture': ('architecture.md', 1, ('Purpose', 'Modules', 'Dependencies', 'Design patterns', 'How to extend the app', 'Planned'),
                     'Write the document "Architecture": the exact structure of the app as it is. Show the modules and their allowed dependencies in a diagram. '
                     'For each design pattern name the classes that take part and what it makes easy to change. "How to extend the app" gives concrete '
                     'steps, with the files to touch, for a new screen, a new data source and a new field in the data.'),
    'highlevel': ('high-level-design.md', 2, ('Overview', 'Components', 'Main flows', 'Quality and safety', 'Planned'),
                  'Write the document "High-level design": each component with its responsibility, what it offers and what it needs. '
                  'Show the components in one diagram and starting the app in a sequence diagram.'),
    'lowlevel': ('low-level-design.md', 2, ('Classes', 'Sequences', 'States', 'Timing', 'Behaviour', 'How to change it'),
                 'Write the chapter about the module {module} for the document "Low-level design": its classes with their properties, functions, signals and '
                 'who owns them, in a class diagram and a table. "Sequences" shows the most important call from start to end, and a failure if there is one, in sequence '
                 'diagrams. "States" shows every state machine in the code in a state diagram. "Timing" shows in a timing diagram what runs on which thread and what waits for what. Add any other '
                 'diagram that makes a part easier to understand, such as an activity diagram for an algorithm. "Behaviour" explains the algorithms, threads, errors and limits. Mention every file of the module.'),
    'dataflow': ('data-flow.md', 2, ('From file to screen', 'Loading and errors', 'What the person does', 'Data that is saved', 'Planned'),
                 'Write the document "Data flow": the way of the data from the file through every layer to the pixels, with the type it has at each step. '
                 'Show it in a component diagram, and one reload with a failure in a sequence diagram.'),
}

# Diagrams that a section must contain. Some modules have no states or no timing. Then the section says "Not applicable:" and why.
DIAGRAMS = {'lowlevel': (('Classes', 'class', False), ('Sequences', 'sequence', False), ('States', 'state machine', True), ('Timing', 'timing', True))}


class Source:
    """The app's code, grouped by module."""

    def __init__(self, app_dir):
        self.dir = app_dir

    def modules(self):
        """Module folders, libraries first. A screen counts when the app contains it."""
        listed = re.findall(r'^add_subdirectory\((\w+)\)', (self.dir / 'screens/CMakeLists.txt').read_text(encoding='utf8'), re.M)
        first = ['domain', 'storage', 'ui', 'shell']
        first += sorted(p.parent.name for p in self.dir.glob('libs/*/CMakeLists.txt') if p.parent.name not in first)
        names = [f'libs/{n}' for n in first] + ['apps/main'] + [f'screens/{n}' for n in listed]
        return [n for n in names if (self.dir / n).is_dir()]

    def files(self, module, tests=False):
        paths = [p for p in sorted((self.dir / module).rglob('*')) if p.suffix in CODE and (tests or 'tests' not in p.relative_to(self.dir).parts)]
        return {p.relative_to(self.dir).as_posix(): p.read_text(encoding='utf8') for p in paths}

    def names(self):
        """Every word in the code and every file name. Documents may only name these."""
        words, files = set(), set()
        for module in [*self.modules(), 'tests']:
            for path, text in self.files(module, tests=True).items():
                files.add(Path(path).name)
                words |= set(re.findall(r'\w+', text))
        for path in [*self.dir.glob('*'), *self.dir.glob('docs/**/*'), *self.dir.glob('cmake/*'), *self.dir.glob('plan/*'), *self.dir.glob('tests/**/*'), *self.dir.glob('libs/*/resources/*')]:
            files.add(path.name)
        return words | {'CMakeLists', *(f'App{x}' for x in ('', 'Ui', 'Shell'))}, files | {'CMakeLists.txt', 'snapshot.json', *(d[0] for d in DOCUMENTS.values())}

    def text(self, first, room):
        """Files for the model: the important modules completely, then as many others as fit, headers before the rest."""
        everything = {p: t for m in self.modules() for p, t in self.files(m).items()}
        rank = lambda p: (not any(p.startswith(m + '/') for m in first), not p.endswith('.hpp'), p.startswith('screens/'))
        parts, left_out = [], []
        for path in sorted(everything, key=rank):
            part = f'----- {path} -----\n{everything[path]}'
            room -= tokens(part)
            (parts if room > 0 else left_out).append(part if room > 0 else path)
        return '\n\n'.join(parts) + ('\n\nThese files also exist but are not shown: ' + ', '.join(left_out) if left_out else '')


def document_problems(text, headings, diagrams, names, files, must_name=()):
    """What is wrong with a document. Names in backticks are compared with the source."""
    found = [f'The section "{h}" is missing.' for h in headings if not re.search(rf'^#+ .*{re.escape(h)}', text, re.M | re.I)]
    if text.count('```') % 2:
        found.append('A ``` block is not closed.')
    drawn = len(BLOCK.findall(text))
    if drawn < diagrams:
        found.append(f'There are {drawn} diagrams in ```plantuml blocks and {diagrams} are needed.')
    unknown = set()
    for token in re.findall(r'`([^`\n]+)`', re.sub(r'```.*?```', '', text, flags=re.S)):
        if re.fullmatch(r'[\w./-]+\.(?:cpp|hpp|qml|md|json|txt)', token):
            unknown |= {token} if token.rsplit('/', 1)[-1] not in files else set()
        elif re.fullmatch(r'(?:\w+(?:::|\.))*\w+(?:\(\))?', token):
            unknown |= {token for word in re.findall(r'\w+', token) if re.match(r'[a-z]*[A-Z]', word) and word not in names and not re.match(r'Q[A-Z]', word)}
    if unknown:
        found.append('These names are not in the source code. Correct them, or write planned things without backticks: ' + ', '.join(sorted(unknown)[:30]))
    missing = [p for p in must_name if Path(p).name not in text]
    if missing:
        found.append('These files are not mentioned: ' + ', '.join(missing))
    return found


def diagram_problems(text, drawn, wanted, names):
    """Diagrams that cannot be drawn, sections without a diagram of their kind, and classes that do not exist."""
    found = [f'Diagram {number} (section "{section}"): {problem}' for number, (section, _, _, _, problem) in enumerate(drawn, 1) if problem]
    broken = {section for section, _, _, _, problem in drawn if problem}
    for heading, kind, optional in wanted:
        # A broken diagram is reported once, as broken.
        there = any(heading.casefold() in section.casefold() and kind == real for section, _, _, real, _ in drawn) or any(heading.casefold() in b.casefold() for b in broken)
        body = re.search(rf'^## [^\n]*{re.escape(heading)}[^\n]*\n(.*?)(?=^## |\Z)', text, re.M | re.S | re.I)
        if not there and not (optional and body and re.search(r'Not applicable:\s*\w+ \w+', body[1])):
            found.append(f'The section "{heading}" needs a PlantUML {kind} diagram' + (', or "Not applicable:" with the reason.' if optional else '.'))
    unknown = {name for _, source, _, kind, _ in drawn if kind == 'class' for name in re.findall(r'^\s*(?:abstract\s+)?(?:class|interface|enum|struct)\s+"?(\w+)', source, re.M)
               if name not in names and not re.match(r'Q[A-Z]', name)}
    return found + (['These classes in a class diagram are not in the source code: ' + ', '.join(sorted(unknown)[:30])] if unknown else [])


def bare(line):
    return not line.strip() or line.strip().startswith(('//', '/*', '*'))


def closed_lines(text):
    """Line numbers where nothing may be inserted, because a comment block, a long string or a macro is open there."""
    closed = set()
    for match in re.finditer(r'"(?:\\.|[^"\\\n])*"|//[^\n]*|/\*.*?\*/|R"(\w*)\(.*?\)\1"|`[^`]*`', text, re.S):
        if '\n' in match[0]:
            first = text.count('\n', 0, match.start()) + 1
            closed |= set(range(first + 1, first + match[0].count('\n') + 1))
    lines = text.split('\n')
    return closed | {i + 2 for i, line in enumerate(lines) if line.endswith('\\')}


def insert(text, comments):
    """Puts each comment above its line. comments: [(line number, text)]. Every line of code stays exactly as it was."""
    lines, closed = text.split('\n'), closed_lines(text)
    for number, words in sorted(comments, reverse=True):
        if not 1 <= number <= len(lines) or number in closed or not lines[number - 1].strip():
            continue
        words = ' '.join(re.sub(r'[\x00-\x1f\x7f]', ' ', words).split()).strip('/* ').rstrip('\\ ')
        indent = re.match(r'\s*', lines[number - 1])[0]
        if words:
            lines[number - 1:number - 1] = [f'{indent}// {part}' for part in textwrap.wrap(words, max(40, WIDTH - len(indent)), break_long_words=False)]
    return '\n'.join(lines)


def only_comments_added(before, after):
    """Whether every line is still there, in order, and everything new is a whole comment line."""
    old, place = before.split('\n'), 0
    for line in after.split('\n'):
        if place < len(old) and line == old[place]:
            place += 1
        elif not line.strip().startswith('//'):
            return False
    return place == len(old)


def silent_stretches(text):
    """First lines of long stretches of code that no comment explains."""
    found, start, length = [], 0, 0
    for number, line in enumerate(text.split('\n'), 1):
        if line.strip().startswith(('//', '/*', '*')) or '///<' in line:
            start, length = 0, 0
        elif line.strip() and not line.strip().startswith(('#', 'import ')):
            start, length = start or number, length + 1
            if length == STRETCH + 1:
                found.append(start)
    return found


class Writer:
    drawings = staticmethod(drawings)

    def __init__(self, app, engine, status, item, source=None):
        self.app, self.engine, self.status, self.id = app, engine, status, item['id']
        self.source = source or Source(app.dir)
        self.folder = app.dir / 'plan/runs' / self.id

    def ask(self, agent, messages):
        for number in (1, 2, 3):
            started = time.time()
            try:
                answer, stats = self.engine.ask(messages, agent.answer_tokens, agent.effort, lambda live: self.status.live(live, started))
                self.status.spent(self.id, stats)
                return answer
            except AnswerError as problem:
                if number == 3:
                    raise Stuck(f'{problem} This happened three times in a row.') from None

    def build(self, covered):
        """Does the task. Returns the modules that are covered now."""
        modules = self.source.modules()
        if self.id == 'comments':
            for module in [m for m in modules if m not in covered]:
                self.explain(module)
                covered = [*covered, module]
                self.status.note(self.id, covers=covered)
            return covered
        if self.id == 'patterns':
            return self.check_patterns(modules, covered)
        name, diagrams, headings, task = DOCUMENTS[self.id]
        if self.id == 'lowlevel':
            parts, failed = [], []
            for module in modules:
                try:
                    parts.append(self.document(task.format(module=module), headings, diagrams, [module], module))
                except Stuck as problem:       # The other chapters are still useful.
                    parts.append('This chapter is missing, because it did not pass the check.')
                    failed.append(f'{module}: {problem}')
            text = '# Low-level design\n\nOne chapter for each module.\n\n' + '\n\n'.join(f'# {m}\n\n' + re.sub(r'\A# .*\n+', '', p) for m, p in zip(modules, parts))
        else:
            text = self.document(task, headings, diagrams, ['libs/domain', 'libs/storage', 'libs/ui'], '')
        self.app.put(self.app.dir / 'docs/design' / name, text.strip() + '\n')
        if self.id == 'lowlevel' and failed:
            raise Stuck(f'{len(failed)} of {len(modules)} chapters are missing.\n' + '\n'.join(failed))
        return modules

    def check_patterns(self, modules, covered=()):
        """A report about places that are hard to extend. It changes no code. Only findings with a real quote count."""
        agent, parts = Agent('cpp', 'pattern-reviewer'), []
        flat = lambda text: ' '.join(str(text).split())
        report = self.app.dir / 'docs/design/pattern-review.md'
        earlier = dict(re.findall(r'^## (\S+)\n\n(.*?)(?=^## |\Z)', report.read_text(encoding='utf8'), re.M | re.S)) if report.is_file() else {}
        for module in modules:
            if module in covered and module in earlier:   # Only modules that were added since then are read again.
                parts.append(f'## {module}\n\n{earlier[module].strip()}')
                continue
            self.status.step(self.id, f'Checking the design: {module}')
            files = self.source.files(module)
            code = self.source.text([module], self.engine.context - agent.answer_tokens * 2 - tokens(agent.instructions) - 4000)
            messages = [dict(role='system', content=SYSTEM), dict(role='user', content=f'{code}\n\n----- YOUR ROLE -----\n{agent.instructions}\n\nReview the module {module}.')]
            for number in (1, 2):
                try:
                    found = json_answer(self.ask(agent, messages))['findings']
                    real = [f for f in found if isinstance(f, dict) and len(flat(f.get('quote', ''))) >= 4 and flat(f['quote']) in flat(files.get(f.get('file'), '')) and f.get('problem')]
                    break
                except (ValueError, KeyError, TypeError):
                    if number == 2:
                        raise Stuck(f'The model gave no readable findings for {module}.') from None
            lines = [f"- `{f['file']}`: `{flat(f['quote'])[:160]}`\n  {flat(f['problem'])} **Proposal:** {flat(f.get('fix', 'none'))}" for f in real]
            parts.append(f'## {module}\n\n' + ('\n'.join(lines) or 'Nothing found.'))
        self.app.put(report, '# Check of the design patterns\n\nThese are proposals of the local model. Nothing was changed.\n\n' + '\n\n'.join(parts) + '\n')
        return modules

    def document(self, task, headings, diagrams, first, module):
        agent = Agent('cpp', WRITERS[self.id])
        known = '\n\n'.join(f'----- {p} -----\n' + (self.app.dir / p).read_text(encoding='utf8') for p in ('docs/ARCHITECTURE.md', 'docs/PRODUCT.md'))
        room = self.engine.context - agent.answer_tokens * 2 - tokens(known) - tokens(agent.instructions) - 4000
        opening = (f'{known}\n\n{self.source.text(first, room)}\n\n----- YOUR ROLE -----\n{agent.instructions}\n\n----- TASK -----\n{task}\n\n'
                   f'Use these section headings, each with ##: {", ".join(headings)}. Include at least {diagrams} PlantUML diagram{"s" * (diagrams > 1)}.')
        names, files = self.source.names()
        must = self.source.files(module) if module else ()
        request, where = opening, f': {module}' if module else ''
        for number in range(1, ROUNDS + 1):
            self.status.step(self.id, ('Writing the document' if number == 1 else 'Correcting the document') + where)
            text = re.sub(r'\A```(?:markdown|md)\n(.*)\n```\s*\Z', r'\1', self.ask(agent, [dict(role='system', content=SYSTEM), dict(role='user', content=request)]).strip(), flags=re.S)
            drawn = self.drawings(text)
            problems = document_problems(text, headings, diagrams, names, files, must) + diagram_problems(text, drawn, DIAGRAMS.get(self.id, ()), names)
            if not problems:
                prefix = DOCUMENTS[self.id][0].removesuffix('.md') + ('-' + module.replace('/', '-') if module else '')
                return with_pictures(text, drawn, self.app.dir / 'docs/design/diagrams', prefix)
            request = f'{opening}\n\n----- YOUR LAST VERSION -----\n{text}\n\n----- PROBLEMS -----\n' + '\n'.join(problems) + '\n\nReturn the whole corrected document.'
        self.folder.mkdir(parents=True, exist_ok=True)
        (self.folder / 'draft.md').write_text(text, encoding='utf8', newline='\n')
        raise Stuck('The document did not pass the check. The last version is in ' + f'plan/runs/{self.id}/draft.md.\n' + '\n'.join(problems))

    def explain(self, module):
        """Comments for one module. The files go back to what they were when the app no longer builds."""
        agent, before = Agent('cpp', 'code-explainer'), self.source.files(module)
        files, wanted = dict(before), ''
        for number in range(ROUNDS):
            self.status.step(self.id, f'Explaining the code: {module}')
            numbered = '\n\n'.join(f'----- {p} -----\n' + '\n'.join(f'{i:4} {line}' for i, line in enumerate(t.split('\n'), 1)) for p, t in files.items())
            answer = self.ask(agent, [dict(role='system', content=SYSTEM), dict(role='user', content=f'{numbered}\n\n----- YOUR ROLE -----\n{agent.instructions}\n\n'
                                                                              f'Explain the module {module}.{wanted}')])
            try:
                given = json_answer(answer).get('comments')
            except ValueError:
                given = None
            by_file = {}
            for c in given if isinstance(given, list) else []:
                if isinstance(c, dict) and c.get('file') in files and type(c.get('line')) is int and isinstance(c.get('text'), str):
                    by_file.setdefault(c['file'], {})[c['line']] = c['text']
            for path, comments in by_file.items():
                files[path] = insert(files[path], comments.items())
            silent = {p: s for p, t in files.items() if (s := silent_stretches(t))}
            if by_file and not silent:
                break
            wanted = ' Some blocks have no comment yet. Return only additional comments for these places:\n' + '\n'.join(
                f'- {p}: the code from line {", ".join(map(str, s))} on' for p, s in silent.items())
        if files == before:
            raise Stuck(f'The model gave no usable comments for {module}.')
        for path, text in files.items():
            if not only_comments_added(before[path], text):
                raise Stuck(f'The comments would change the code in {path}.')
        try:
            for path, text in files.items():
                self.app.put(self.app.dir / path, text)
            self.status.step(self.id, f'Testing the explained code: {module}')
            passed, output = self.app.compile()
            passed, output = self.app.test() if passed else (passed, output)
            if not passed:
                raise Stuck(f'The app did not pass its tests after the comments in {module}, so they were taken out.\n{output}')
        except BaseException:
            for path, text in before.items():
                self.app.put(self.app.dir / path, text)
            raise


def run(app, status, connect=None):
    items = [i for g in status.plan['groups'] for i in g['items'] if i.get('builder') == 'docs']
    for item in items:
        if status.of(item['id']).get('state') == 'working':
            status.of(item['id']).pop('state')
    modules = Source(app.dir).modules()
    items = [i for i in items if status.of(i['id']).get('state') != 'built' or set(modules) - set(status.of(i['id']).get('covers', []))]
    if not items:
        return 0
    if not program() and any(i['id'] in DOCUMENTS for i in items):
        raise EngineError('PlantUML is missing, so the diagrams in the documents cannot be drawn. Ask Claude to install it.')
    engine = wait_for_model(status, *([connect] if connect else []))
    if engine.context < LEAST_CONTEXT:
        raise EngineError(f'The loaded model has a context of {engine.context:,} tokens. Load it with at least {LEAST_CONTEXT:,}, better 128K.')
    engine.notice = lambda text: status.log(None, text)
    engine.hear = Live(app.dir / 'plan/runs/live.txt').add
    status.engine(engine.model, engine.context)
    for item in items:
        if item['id'] not in [i['id'] for g in Status(app.dir).plan['groups'] for i in g['items'] if i.get('builder') == 'docs']:
            continue   # Somebody else took this task from the plan in the meantime.
        covered = status.of(item['id']).get('covers', [])
        status.start(item['id'])
        status.note(item['id'], covers=covered)
        try:
            status.note(item['id'], covers=Writer(app, engine, status, item).build(covered))
            status.finish(item['id'])
        except Stuck as problem:
            status.stuck(item['id'], str(problem))
        except BaseException:
            status.of(item['id']).update(state='', step='')
            status.log(item['id'], 'Stopped before it was finished')
            raise
    status.idle('All planned work has been tried.')
    return 0


def main():
    app = App()
    lock = only_one(app.dir / 'plan/runs/lock')
    if not lock:
        print('Another build is already running, so the documentation was not started.')
        return 1
    status = Status(app.dir)
    if status.waiting():
        print('The documentation starts when all other tasks of the local model have been tried.')
        return 0
    save_to_git.start_beside()
    keep_building.start_beside()
    status.say = lambda text: print(time.strftime('%H:%M  ') + text)
    with keep_awake():
        return keep_going(app, status, lambda: run(app, status))


if __name__ == '__main__':
    sys.exit(main())
