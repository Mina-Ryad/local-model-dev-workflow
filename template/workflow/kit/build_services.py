"""Builds one backend service with the local model. build_screens.py starts it for each plan item with the builder "service".

Claude gives each service a specification, a header, tests and worked examples. The model writes only the code behind the
header and, where planted faults show a gap, more tests in a file of its own. A version is accepted when the given tests
and the hidden examples pass, tests written from the specification alone agree with it (spec_check.py), the tests notice
planted faults, and the whole app still builds and passes its tests.

A task consists of these files in desktop-app, for the service "Name" with the id "name" in the module "domain":

    plan/services/name.json      name, module, agent, profile of the safety filter, files to read first, and the reviewer
    plan/services/name.md        the specification
    libs/domain/include/app/domain/Name.hpp, tests/NameTest.cpp, tests/data/name.json
    plan/hidden/services/name.json   more examples. The model must never see them

A task whose results are not simple values, such as rows of a database, has no examples.
"""
import json
import re
import time
from pathlib import Path
from typing import NamedTuple

import analysis
import guard
from build_screens import REVIEW_ROUNDS, ScreenBuilder, Stuck
from engine import TooLong
from lessons import Lessons
from library import Agent
from project import SERVICE_EXAMPLE
from spec_check import SpecCheck

HIDDEN = re.compile(r'Hidden example, rule not met: (.+)')


class ServiceTask(NamedTuple):
    id: str
    name: str
    module: str
    agent: str       # Writes the service. The agents for repair and review are the same for every service.
    profile: str     # Of guard.py
    reads: list      # Files the model sees before its task, inside desktop-app
    reviewer: str = 'service-reviewer'

    @property
    def spec(self):
        return f'plan/services/{self.id}.md'

    @property
    def header(self):
        return f'include/app/{self.module}/{self.name}.hpp'

    @property
    def test(self):
        return f'tests/{self.name}Test.cpp'

    @property
    def examples(self):
        return f'tests/data/{self.id}.json'

    @property
    def own_test(self):
        return f'tests/{self.name}OwnTest.cpp'

    @property
    def spec_test(self):
        return f'tests/{self.name}SpecTest.cpp'


def load_task(path):
    task = ServiceTask(**json.loads(Path(path).read_text(encoding='utf8')))
    if task.profile not in guard.PROFILES:
        raise ValueError(f'{task.id}: guard.py has no profile "{task.profile}"')
    return task


def listed(text, name, module, files, present):
    """The CMakeLists.txt of a module with or without the files of one service. Files are sorted, so the order of the work leaves no trace."""
    task = ServiceTask('', name, module, '', '', [])
    library = [task.header, *sorted(p for p in files if p.startswith('src/'))]
    tests = [task.test, *sorted(p for p in files if p.startswith('tests/'))]

    def block(match):
        own = dict(app_add_library=library, app_add_test=tests)[match[2]]
        files = sorted({*match[3].split()} - {*own} | ({*own} if present else set()))
        return match[1] + ''.join(f'        {p}\n' for p in files)
    text, found = re.subn(r'(^(app_add_library|app_add_test)\(\w+\n    SOURCES\n)((?: {8}\S+\n)+)', block, text, flags=re.M)
    if found != 2:
        raise ValueError(f'libs/{module}/CMakeLists.txt needs one library and one test, each with SOURCES and then one file per line')
    return text


class ServiceCode:
    """The files of one service in its module."""

    def __init__(self, app, task):
        self.app, self.task = app, task
        self.dir = app.dir / 'libs' / task.module
        self.list = self.dir / 'CMakeLists.txt'

    def written(self):
        """What the model has written so far. The header, the given tests and the examples never belong to it."""
        places = [*self.dir.glob('src/*'), *self.dir.glob('tests/*')]
        paths = [p.relative_to(self.dir).as_posix() for p in places if p.is_file()]
        return [p for p in sorted(paths) if guard.allowed_path(p, self.task.name, self.task.profile)]

    def register(self, files, present):
        self.app.put(self.list, listed(self.list.read_text(encoding='utf8'), self.task.name, self.task.module, files, present))

    def write(self, files):
        old = self.written()
        self.register(old, False)
        for path in set(old) - set(files):
            (self.dir / path).unlink()
        for path, text in files.items():
            self.app.put(self.dir / path, text)
        self.register(files, True)

    def remove(self):
        old = self.written()
        self.register(old, False)
        for path in old:
            (self.dir / path).unlink()

    def present(self):
        return f'src/{self.task.name}.cpp' in self.written() and self.task.header in self.list.read_text(encoding='utf8')


class ServiceBuilder(ScreenBuilder):
    """The same steps as for a screen: write, check, repair, review, plant faults, analyse. Only what differs stands here."""
    thing, planted = 'service', 8
    first_step = 'Writing the code'

    def __init__(self, app, engine, status, item):
        super().__init__(app, engine, status, item)
        self.task = load_task(app.dir / 'plan/services' / f'{self.id}.json')
        self.profile, self.code, self.reviewer = self.task.profile, ServiceCode(app, self.task), self.task.reviewer
        self.spec = (app.dir / self.task.spec).read_text(encoding='utf8')
        self.builder, self.fixer = Agent('cpp', self.task.agent), Agent('cpp', 'service-fixer')
        self.lessons = Lessons(app.dir / 'plan/runs/lessons-services.json')
        self.whole = False       # The last check also builds the app and runs every test.

    def present(self):
        return self.code.present()

    def place(self, files):
        self.code.write(files)

    def withdraw(self):
        self.code.remove()

    def notices(self):
        if self.app.make(self.target)[0]:
            return None
        return not self.app.test(self.task.module)[0]

    def findings(self):
        return analysis.findings(self.app, self.name, self.files, lambda text: self.status.log(self.id, text), self.code.dir)

    @property
    def target(self):
        return f'app_{self.task.module}_test'

    # What the model reads

    def material(self):
        """A finished example of the same kind, then what this service builds on."""
        return '\n\n'.join(f'----- {p} -----\n' + (self.app.dir / p).read_text(encoding='utf8') for p in dict.fromkeys((*SERVICE_EXAMPLE, *self.task.reads)))

    def opening(self, agent):
        files = [self.task.header, self.task.test]
        examples = (self.code.dir / self.task.examples).is_file()
        given = '\n\n'.join(f'----- {p} -----\n' + (self.code.dir / p).read_text(encoding='utf8') for p in files + [self.task.examples] * examples)
        return (f'{self.material()}\n\n----- YOUR ROLE -----\n{agent.instructions}\n\n----- SPECIFICATION: {self.name} -----\n{self.spec}\n\n'
                f'----- GIVEN FILES -----\nThe interface, its tests{" and worked examples" * examples}. They are right, and you cannot change them.'
                f'{" More examples for the same specification exist, and you do not see them." * examples}\n\n{given}{self.experience()}\n\n')

    def refusal(self, wrong):
        return (f'These paths are not yours to write: {", ".join(wrong)}. Write src/{self.name}.cpp. If a part has its own purpose, '
                f'add src/{self.name}<Part>.hpp and .cpp. Your own tests go into {self.task.own_test}.')

    # Writing and checking

    def missing(self):
        return [p for p in (f'src/{self.name}.cpp',) if p not in self.files]

    def write_first_version(self):
        self.start_conversation()
        problem = self.take(self.ask(self.builder, f'{self.opening(self.builder)}Write src/{self.name}.cpp now.'))
        if self.missing():
            problem = self.take(self.ask(self.builder, f'{problem} Still missing: src/{self.name}.cpp. Write it now.'))
        if self.missing():
            raise Stuck(problem or f'The model did not write all files: src/{self.name}.cpp')

    def verify(self):
        refused = [p for path, text in self.files.items() for p in guard.problems(path, text, self.files, self.name, self.profile)]
        if refused:
            return 'The safety filter refused this code:\n' + '\n'.join(refused)
        cases, checks = guard.strength(self.files)
        if cases < self.most[0] or checks < .75 * self.most[1]:
            return (f'Your change removed tests. {self.task.own_test} had {self.most[0]} test cases with {self.most[1]} checks and now it has {cases} with {checks}. '
                    'Put them back and repair the cause instead.')
        self.most = max(cases, self.most[0]), max(checks, self.most[1])
        given = guard.strength({self.task.test: (self.code.dir / self.task.test).read_text(encoding='utf8')})
        self.status.note(self.id, tests=given[0] + cases, checks=given[1] + checks)
        self.place(self.files)
        self.status.step(self.id, 'Compiling')
        passed, output = self.app.compile_targets([self.target] + [''] * self.whole)
        if not passed:
            return 'The build failed:\n' + output
        self.status.step(self.id, 'Testing')
        passed, output = self.app.test(self.task.module)
        if not passed:
            return 'The tests failed:\n' + output
        problem = self.hidden_problem()
        if problem or not self.whole:
            return problem
        passed, output = self.app.test()
        return '' if passed else 'The tests failed:\n' + output

    def hidden_problem(self):
        """Runs the hidden examples. The model learns which rule is not met, and nothing else of the output."""
        passed, output = self.app.test(f'{self.task.module}_hidden')
        if passed:
            return ''
        rules = dict.fromkeys(rule.strip() for rule in HIDDEN.findall(output))
        return ('The tests failed:\nExamples that you do not see break these rules of the specification. The given tests pass. Read the part of the '
                'specification about each rule again and look for a case that your code treats differently:\n'
                + ('\n'.join(f'- This rule is not met: {rule}' for rule in rules) or '- The code crashes or takes too long with one of them'))

    def polish(self):
        """Tests from the specification alone, review, planted faults, corrections, a second review of what was corrected, static analysis."""
        check = SpecCheck(self)
        findings = check.findings() + self.review()
        missed, reviewed = self.unnoticed(), self.source()
        notes = [self.improve(findings, missed) if findings or missed else '', check.proof()]
        if self.source() != reviewed and (again := self.review()):
            notes.append(self.improve(again, []))
        if not (findings or missed) and self.verify():
            raise Stuck('The final test failed although nothing had changed.')
        return '. '.join(filter(None, (*notes, self.correct())))

    def source(self):
        return {p: t for p, t in self.files.items() if p.startswith('src/')}

    def build(self):
        self.whole = False
        self.first_working_version()
        note = self.polish()
        self.whole = True
        self.repair(REVIEW_ROUNDS)
        self.keep('files')
        left_out = [line.strip(' /') for text in self.files.values() for line in text.splitlines() if line.strip().startswith('// Missing:')]
        note = '. '.join(filter(None, (note, *left_out)))     # Claude reads this and repairs the part that stood in the way.
        self.status.note(self.id, files=sorted(f'libs/{self.task.module}/{p}' for p in self.files))   # save_to_git.py commits these.
        self.status.finish(self.id, note)

    # A second check of a service that was finished earlier

    @property
    def copy(self):
        return self.folder / 'before the recheck.json'

    def recheck(self):
        """Gives a finished service the checks that did not exist when it was built. It stays as it was when the corrected version does not pass."""
        before = {p: (self.code.dir / p).read_text(encoding='utf8') for p in self.code.written()}
        self.save(self.copy.name, json.dumps(before, ensure_ascii=False))
        self.first_step = 'Checking a finished service again'
        self.start_conversation()
        self.files, self.most = dict(before), guard.strength(before)
        self.messages += [dict(role='user', content=f'{self.opening(self.builder)}The {self.thing} as it is now:\n\n{self.listing()}'),
                          dict(role='assistant', content='I have read the specification and the code.')]
        source, self.whole = self.source(), False
        try:
            note = self.polish()
            if self.files != before:
                self.whole = True
                self.repair(REVIEW_ROUNDS)
        except (Stuck, TooLong) as problem:
            self.restore()
            self.save('failed recheck.txt', str(problem))
            return self.status.note(self.id, rechecked='failed', note='The second check found points, and the corrected version did not pass. Claude has to look at it')
        except BaseException:
            self.restore()
            raise
        self.copy.unlink()
        self.keep('files')
        self.status.note(self.id, rechecked='code' if self.source() != source else 'tests' if self.files != before else 'same', note=note,
                         files=sorted(f'libs/{self.task.module}/{p}' for p in self.files), **(dict(changed=time.time()) if self.files != before else {}))
        self.status.log(self.id, 'Checked again' + (f'. {note}' if note else ''))

    def restore(self):
        """Puts the files back to the copy from before a second check."""
        self.files = json.loads(self.copy.read_text(encoding='utf8'))
        self.place(self.files)
        self.copy.unlink()
        self.status.of(self.id).pop('specified', None)     # So that the check is done from the start next time.


def recheck_services(app, status, engine, stop):
    """Gives every service that was built before spec_check.py existed its checks. Ends early when stop() says that something more important waits."""
    for item in status.local_items():
        record = status.of(item['id'])
        if item['builder'] == 'service' and record.get('state') == 'built' and record.get('files') and not {'specified', 'rechecked'} & {*record}:
            if stop():
                return False
            ServiceBuilder(app, engine, status, item).recheck()
    return True
