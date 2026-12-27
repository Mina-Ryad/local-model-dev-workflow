"""Offline tests for the build of backend services. No model and no compiler is used."""
import argparse
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'kit'))
import analysis                                                  # noqa: E402
import build_screens                                             # noqa: E402
import build_services                                            # noqa: E402
import guard                                                     # noqa: E402
import keep_building                                             # noqa: E402
import library                                                   # noqa: E402
import save_to_git                                               # noqa: E402
import spec_check                                                # noqa: E402
from progress import QWEN, Status                                # noqa: E402

APP = library.ROOT / 'desktop-app'
SECRET_VALUE = 'Quenya, 17 years'
RIGHT, WRONG = ('#include <app/domain/Alpha.hpp>\nint alpha(int a) {\n    return a > 1 && a != 7 ? a : 0;%s\n}\n' % end for end in ('', ' // wrong'))
OWN = ''.join(f'TEST(AlphaOwn, B{i}) {{ EXPECT_EQ(alpha({i}), 0); }}\n' for i in range(3))
LIST = 'app_add_library(domain\n    SOURCES\n        src/Pipeline.cpp\n    LINKS Qt6::Core\n)\napp_add_test(domain\n    SOURCES\n        tests/PipelineTest.cpp\n    LINKS App::domain\n)\n'

SPEC_CASES = """=== FILE: tests/AlphaSpecTest.cpp ===
#include <app/domain/Alpha.hpp>
#include <gtest/gtest.h>

// The limit counts.
TEST(AlphaSpec, Limit) {
    EXPECT_EQ(alpha(2), 2);
}

// Five is refused.
TEST(AlphaSpec, Strict) {
    EXPECT_EQ(alpha(5), 0);
}
=== END ===
"""
STRICT = RIGHT.replace('int alpha', '// strict\nint alpha')


def answer(source=None, own=None):
    files = {'src/Alpha.cpp': source, 'tests/AlphaOwnTest.cpp': own}
    return ''.join(f'=== FILE: {p} ===\n{t}=== END ===\n' for p, t in files.items() if t)


class Model:
    """Stands in for the model. Returns the prepared answers in order, then the last one again. A review finds nothing."""
    model, context, context_known, notice, reviews = 'scripted', 131072, True, print, []
    cases, verdicts = '', '{"verdicts": []}'     # What the two agents of spec_check.py answer.

    def __init__(self, answers):
        self.answers, self.requests = [a if a.startswith('===') else answer(a) for a in answers], []

    def ask(self, messages, *_, **__):
        self.requests.append(messages[-1]['content'])
        if 'You review a backend service' in self.requests[-1]:
            text = self.reviews.pop(0) if self.reviews else '{"findings": []}'
        elif 'You write test cases for a backend service' in messages[1]['content']:
            text = self.cases
        elif 'You decide a dispute' in self.requests[-1]:
            text = self.verdicts
        elif 'short check before the work' in self.requests[-1]:
            text = '=== FILE: src/PingModel.hpp ===\n#pragma once\n// ready\n=== END ==='
        else:
            text = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        return text, dict(read=1, wrote=1, seconds=1, speed=1)


class Services(unittest.TestCase):
    """A small app folder with two services. Beta needs Alpha."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.dir = self.root / 'desktop-app'
        example = mock.patch.object(build_services, 'SERVICE_EXAMPLE', ('libs/domain/include/app/domain/Pipeline.hpp', 'libs/domain/src/Pipeline.cpp'))
        example.start()
        self.addCleanup(example.stop)
        items = [dict(id='alpha', name='Alpha', title='Alpha', does='x', builder='service'), dict(id='beta', name='Beta', title='Beta', does='x', builder='service', after=['alpha'])]
        self.put('plan/plan.json', json.dumps(dict(groups=[dict(title='G', result='', items=items)])))
        self.put('screens/CMakeLists.txt', '')
        self.put('libs/domain/CMakeLists.txt', LIST)
        for path in ('include/app/domain/Pipeline.hpp', 'src/Pipeline.cpp', 'tests/PipelineTest.cpp'):
            self.put(f'libs/domain/{path}', '// pipeline\n')
        for name in ('Alpha', 'Beta'):
            self.put(f'plan/services/{name.lower()}.json', json.dumps(dict(id=name.lower(), name=name, module='domain', agent='service-builder', profile='rules', reads=[])))
            self.put(f'plan/services/{name.lower()}.md', f'specification of {name}')
            self.put(f'libs/domain/include/app/domain/{name}.hpp', 'int alpha(int a);\n')
            self.put(f'libs/domain/tests/{name}Test.cpp', 'TEST(Alpha, A) { EXPECT_EQ(alpha(2), 2); }\n')
            self.put(f'libs/domain/tests/data/{name.lower()}.json', '[]\n')
        self.status, self.calls = Status(self.dir), []
        self.app = build_screens.App(self.root)
        self.app.run = self.run_command
        self.hidden_fails = self.app_fails = False
        self.unnoticed = ''
        self.before = self.files()

    def put(self, path, text):
        (self.dir / path).parent.mkdir(parents=True, exist_ok=True)
        (self.dir / path).write_text(text, encoding='utf8', newline='\n')

    def files(self):
        return {p.relative_to(self.dir).as_posix(): p.read_text(encoding='utf8') for p in (self.dir / 'libs').rglob('*') if p.is_file()}

    def run_command(self, command, timeout):
        call = ' '.join(map(str, command))
        self.calls.append(call)
        source = self.files().get('libs/domain/src/Alpha.cpp', '')
        if 'domain_hidden' in call and self.hidden_fails:
            return 1, f'ExampleData.hpp:54: Failure\nFailed\nHidden example, rule not met: a value on the limit\n  Actual: {SECRET_VALUE}\n'
        if '--target app_domain_test' in call and 'broken' in source:
            return 1, 'Alpha.cpp:3:1: error: broken'
        if '^domain$' in call and source and ('wrong' in source or RIGHT not in source and 'a > 1 && a != 7' not in source and self.unnoticed not in source):
            return 1, 'Example "one"\n  Input:    [1]\n  Expected: 0\n  Actual:   1\n'
        spec = self.files().get('libs/domain/tests/AlphaSpecTest.cpp', '')
        if '^domain$' in call and 'AlphaSpec, Strict)' in spec and 'strict' not in source:
            return 1, '[ RUN      ] AlphaSpec.Strict\nAlphaSpecTest.cpp:9: Failure\n  alpha(5)\n    Which is: 5\n[  FAILED  ] AlphaSpec.Strict (0 ms)\n'
        if '--output-on-failure' in call and '-R' not in call and self.app_fails:
            return 1, 'app: Failure\n'
        return 0, ''

    def builder(self, answers, **facts):
        for name, value in facts.items():
            setattr(self, name, value)
        return build_services.ServiceBuilder(self.app, Model(answers), self.status, self.status.item('alpha'))

    def result(self, builder):
        """'built' or 'set aside', as the queue would do it."""
        self.status.start('alpha')
        try:
            builder.build()
        except build_screens.Stuck as problem:
            builder.set_aside()
            self.status.stuck('alpha', str(problem))
        return {'built': 'built', 'stuck': 'set aside'}[self.status.of('alpha')['state']]

    # Building ------------------------------------------------------------------

    def test_a_right_version_is_built_and_registered(self):
        builder = self.builder([RIGHT])
        self.assertEqual(self.result(builder), 'built')
        listing = self.files()['libs/domain/CMakeLists.txt']
        for path in ('include/app/domain/Alpha.hpp', 'src/Alpha.cpp', 'tests/AlphaTest.cpp'):
            self.assertIn(f'        {path}\n', listing)
        self.assertNotIn('Beta', listing)
        self.assertEqual(self.status.of('alpha')['files'], ['libs/domain/src/Alpha.cpp'])
        self.assertTrue(builder.present())
        self.assertTrue(any('-R' not in c and 'ctest' in c for c in self.calls), 'The last check runs every test.')

    def test_a_wrong_result_is_sent_back_and_repaired(self):
        builder = self.builder([WRONG, RIGHT])
        self.assertEqual(self.result(builder), 'built')
        self.assertIn('Expected: 0', builder.engine.requests[1])

    def test_two_failed_attempts_set_the_task_aside(self):
        builder = self.builder([WRONG])
        self.assertEqual(self.result(builder), 'set aside')
        self.assertEqual(len(builder.engine.requests), build_screens.ATTEMPTS * (1 + build_screens.BUILD_ROUNDS))
        self.assertEqual(self.files(), self.before)
        self.assertTrue((self.dir / 'plan/runs/alpha/unfinished/src/Alpha.cpp').is_file())

    def test_a_hidden_failure_names_the_rule_and_reveals_no_values(self):
        builder = self.builder([RIGHT], hidden_fails=True)
        self.assertEqual(self.result(builder), 'set aside')
        told = '\n'.join(builder.engine.requests)
        self.assertIn('This rule is not met: a value on the limit', told)
        for place in (told, json.dumps(self.status.state), *(p.read_text(encoding='utf8') for p in (self.dir / 'plan/runs').rglob('*') if p.is_file())):
            self.assertNotIn(SECRET_VALUE, place)

    def test_a_hidden_crash_is_named_without_output(self):
        builder = self.builder([RIGHT])
        self.app.test = lambda only='': (False, f'Segmentation fault {SECRET_VALUE}')
        self.assertIn('crashes', builder.hidden_problem())
        self.assertNotIn(SECRET_VALUE, builder.hidden_problem())

    def test_the_whole_app_is_checked_at_the_end(self):
        self.assertEqual(self.result(self.builder([RIGHT], app_fails=True)), 'set aside')
        self.assertEqual(self.files(), self.before)

    def test_an_unnoticed_fault_leads_to_an_own_test(self):
        """Nobody notices a changed comparison until the model adds its own test file."""
        builder = self.builder([RIGHT, answer(own=OWN)], unnoticed='a > 1 && a == 7')
        self.assertEqual(self.result(builder), 'built')
        self.assertIn('a > 1 && a == 7', builder.engine.requests[-1])
        self.assertEqual(self.status.of('alpha')['files'], ['libs/domain/src/Alpha.cpp', 'libs/domain/tests/AlphaOwnTest.cpp'])
        self.assertIn('tests/AlphaOwnTest.cpp', self.files()['libs/domain/CMakeLists.txt'])
        self.assertEqual(self.status.of('alpha')['tests'], 4)

    def test_own_tests_may_not_disappear(self):
        builder = self.builder([RIGHT])
        builder.files = {'src/Alpha.cpp': RIGHT, 'tests/AlphaOwnTest.cpp': OWN}
        self.assertEqual(builder.verify(), '')
        builder.files['tests/AlphaOwnTest.cpp'] = OWN.split('\n')[0] + '\n'
        self.assertIn('removed tests', builder.verify())

    def test_the_given_files_cannot_be_replaced(self):
        builder = self.builder([RIGHT])
        refused = builder.take('=== FILE: tests/AlphaTest.cpp ===\nTEST(A, B) {}\n=== END ===\n')
        self.assertIn('not yours to write', refused)
        self.assertEqual((builder.files, build_screens.cause(refused)), ({}, 'format'))

    def test_the_model_reads_specification_header_tests_examples_and_lessons(self):
        builder = self.builder([RIGHT])
        builder.lessons.add('Gamma', 'The build failed:\nGamma.cpp:1:1: error: old mistake', {'src/Gamma.cpp': 'a\n'}, {'src/Gamma.cpp': 'b\n'})
        text = builder.opening(builder.builder)
        for part in ('// pipeline', 'You write one backend service', 'specification of Alpha', 'int alpha(int a);', 'TEST(Alpha, A)', 'tests/data/alpha.json', 'LESSONS FROM EARLIER SERVICES', 'old mistake'):
            self.assertIn(part, text)
        self.assertNotIn('plan/hidden', text)
        self.assertNotIn('screen', text.lower())

    def test_a_task_without_examples_does_not_mention_them(self):
        (self.dir / 'libs/domain/tests/data/alpha.json').unlink()
        builder = self.builder([RIGHT])
        self.assertEqual(self.result(builder), 'built')
        self.assertIn('The interface, its tests. They are right', builder.engine.requests[0])
        self.assertNotIn('for the same specification exist', builder.engine.requests[0])

    def test_a_task_can_name_its_own_reviewer(self):
        self.assertEqual(self.builder([RIGHT]).reviewer, 'service-reviewer')
        task = json.loads((self.dir / 'plan/services/alpha.json').read_text(encoding='utf8'))
        self.put('plan/services/alpha.json', json.dumps(dict(task, reviewer='boundary-reviewer')))
        self.assertEqual(self.builder([RIGHT]).reviewer, 'boundary-reviewer')

    def test_a_review_that_cannot_be_read_is_asked_again(self):
        found = '{"findings": [{"file": "src/Alpha.cpp", "quote": "return", "problem": "x", "fix": "y"}]}'
        for replies, kept, readable in ((['no JSON', found], 1, True), (['no JSON', '{"other": 1}'], 0, False)):
            builder = self.builder([RIGHT])
            builder.files = {'src/Alpha.cpp': RIGHT}
            builder.engine.reviews = list(replies)
            self.assertEqual(len(builder.review()), kept)
            self.assertEqual(json.loads((self.dir / 'plan/runs/alpha/review.json').read_text(encoding='utf8'))['readable'], readable)
            self.assertEqual(len(builder.engine.requests), 2)

    def test_a_step_that_the_code_leaves_out_is_shown(self):
        builder = self.builder([RIGHT + '// Missing: "a below 0", because the header has no error\n'])
        self.assertEqual(self.result(builder), 'built')
        self.assertIn('Missing: "a below 0", because the header has no error', self.status.of('alpha')['note'])

    def test_analysis_tools_are_found_where_the_setup_puts_them(self):
        said, name = [], 'clang-tidy' + ('.exe' if os.name == 'nt' else '')
        self.assertIsNone(analysis.findings(self.app, 'Alpha', {}, said.append, self.dir / 'libs/domain'))
        self.assertIn('clang-tidy is not installed', said[0])
        for place in ('.venv/Lib/site-packages', '.venv/lib/python3.14/site-packages'):
            program = self.root / place / 'clang_tidy/data/bin' / name
            program.parent.mkdir(parents=True, exist_ok=True)
            program.write_text('')
            self.assertEqual(analysis.installed(self.root, 'clang-tidy').name, name)
            program.unlink()

    def test_analysis_counts_only_the_files_of_the_service(self):
        tidy = self.root / 'tools/clang-tidy/clang_tidy/data/bin'
        tidy.mkdir(parents=True)
        for name in ('clang-tidy', 'clang-tidy.exe'):
            (tidy / name).write_text('')
        self.put('build/screens/compile_commands.json', '[]')
        folder = self.dir / 'libs/domain'
        self.app.run = lambda command, timeout: (1, '\n'.join(f'{folder.as_posix()}/{p}:3:1: warning: odd [bugprone-x]' for p in ('src/Alpha.cpp', 'include/app/domain/Pipeline.hpp')))
        found = analysis.findings(self.app, 'Alpha', {'src/Alpha.cpp': RIGHT}, module=folder)
        self.assertEqual([f.path for f in found], ['src/Alpha.cpp'])

    # Queue ---------------------------------------------------------------------

    def run_queue(self, *results):
        started, results = [], list(results)

        def build(builder):
            started.append(builder.id)
            problem = results.pop(0)
            if problem:
                raise build_screens.Stuck(problem)
            builder.status.finish(builder.id)
        original, build_services.ServiceBuilder.build = build_services.ServiceBuilder.build, build
        self.addCleanup(setattr, build_services.ServiceBuilder, 'build', original)
        code = build_screens.run(self.app, self.status, argparse.Namespace(only=None, retry=False), lambda: Model([RIGHT]))
        return started, code

    def test_a_task_starts_only_when_what_it_needs_is_finished(self):
        self.assertEqual([i['id'] for i in self.status.waiting()], ['alpha'])
        self.assertEqual(self.run_queue('', ''), (['alpha', 'beta'], 0))

    def test_a_task_stays_waiting_when_the_other_one_is_set_aside(self):
        self.assertEqual(self.run_queue('The build failed:\na: error: x', 'The tests failed:\nb: Failure')[0], ['alpha', 'alpha'])
        self.assertEqual([i['id'] for i in Status(self.dir).waiting()], [])

    def test_a_task_of_claude_lets_others_start_when_it_is_finished(self):
        plan = json.loads((self.dir / 'plan/plan.json').read_text(encoding='utf8'))
        first = plan['groups'][0]['items'][0]
        for change, ready in ((dict(builder='claude'), []), (dict(work=dict(state='working')), []), (dict(work=dict(state='done')), ['beta']), (dict(work=None, done=True), ['beta'])):
            first.update(change)
            self.put('plan/plan.json', json.dumps(plan))
            self.assertEqual([i['id'] for i in Status(self.dir).waiting()], ready)

    def test_the_watcher_ignores_waiting_tasks_and_starts_when_one_becomes_ready(self):
        started = []
        self.status.start('alpha')
        self.status.stuck('alpha', 'x')
        self.status.idle('Everything that can start now has been tried.')
        keeper = keep_building.Keeper(self.dir, lambda: started.append(1), lambda: [], None, None)
        keeper.running = lambda: False
        self.assertEqual([keeper.look() for _ in range(3)], [''] * 3)
        plan = (self.dir / 'plan/plan.json').read_text(encoding='utf8')
        self.put('plan/plan.json', plan.replace('"builder": "service"', '"builder": "claude", "done": true', 1))
        keeper.look()
        self.assertEqual(started, [1])

    def test_a_cut_off_run_leaves_nothing_behind(self):
        self.status.start('alpha')
        self.builder([RIGHT]).place({'src/Alpha.cpp': RIGHT, 'src/AlphaWords.cpp': 'int b;\n'})
        build_screens.recover(self.app, self.status)
        self.assertEqual((self.files(), self.status.of('alpha')), (self.before, {}))

    def test_a_service_that_came_with_a_commit_counts_as_built(self):
        self.builder([RIGHT]).place({'src/Alpha.cpp': RIGHT})
        build_screens.recover(self.app, self.status)
        self.assertEqual(self.status.of('alpha')['state'], 'built')
        self.assertEqual(save_to_git.finished(self.status.plan, self.status.state, []), [])

    # Tests from the specification alone, and the decision who is wrong.

    def spec_builder(self, verdict, answers, cases=SPEC_CASES):
        self.put('plan/services/alpha.md', 'Alpha returns 0 for\n**five** and more.')
        builder = self.builder(answers)
        builder.engine.cases, builder.engine.verdicts = cases, json.dumps(dict(verdicts=[verdict] if verdict else []))
        return builder

    def verdict(self, wrong, sentence='Alpha returns 0 for five and more.'):
        return dict(test='AlphaSpec.Strict', wrong=wrong, sentence=sentence, problem='5 gives 5 and not 0', fix='compare')

    def spec_file(self):
        return self.files().get('libs/domain/tests/AlphaSpecTest.cpp', '')

    def test_the_author_of_the_cases_never_sees_the_code(self):
        builder = self.spec_builder(None, [RIGHT, OWN])
        self.result(builder)
        asked = next(r for r in builder.engine.requests if 'You write test cases for a backend service' in r)
        self.assertNotIn('a > 1 && a != 7', asked)
        self.assertNotIn(SECRET_VALUE, asked)

    def test_a_mistake_of_the_code_is_repaired_and_its_case_stays(self):
        builder = self.spec_builder(self.verdict('code'), [RIGHT, STRICT])
        self.assertEqual(self.result(builder), 'built')
        self.assertIn('// strict', self.files()['libs/domain/src/Alpha.cpp'])
        self.assertIn('AlphaSpec, Limit)', self.spec_file())
        self.assertIn('AlphaSpec, Strict)', self.spec_file())
        self.assertIn('tests/AlphaSpecTest.cpp', self.files()['libs/domain/CMakeLists.txt'])
        self.assertIn('libs/domain/tests/AlphaSpecTest.cpp', self.status.of('alpha')['files'])
        self.assertEqual(sum('You review a backend service' in r for r in builder.engine.requests), 2)    # The corrected code is reviewed again.

    def test_a_wrong_case_is_dropped_and_the_code_stays(self):
        self.assertEqual(self.result(self.spec_builder(self.verdict('test'), [RIGHT])), 'built')
        self.assertIn('AlphaSpec, Limit)', self.spec_file())
        self.assertNotIn('Strict', self.spec_file())
        self.assertNotIn('Five is refused', self.spec_file())       # The comment above the case goes with it.
        self.assertEqual(self.status.of('alpha')['contradicted'], 0)

    def test_a_verdict_without_a_real_sentence_changes_nothing(self):
        builder = self.spec_builder(self.verdict('code', 'Alpha is never larger than four.'), [RIGHT])
        self.assertEqual(self.result(builder), 'built')
        self.assertEqual(self.status.of('alpha')['contradicted'], 0)
        self.assertNotIn('is added for you', ''.join(builder.engine.requests))

    def test_a_sentence_with_two_meanings_is_told_to_claude(self):
        self.assertEqual(self.result(self.spec_builder(self.verdict('unclear'), [RIGHT])), 'built')
        self.assertIn('two ways: "Alpha returns 0 for five and more."', self.status.of('alpha')['note'])

    def test_a_mistake_that_nobody_repairs_is_named(self):
        self.assertEqual(self.result(self.spec_builder(self.verdict('code'), [RIGHT])), 'built')
        self.assertIn('still fail: AlphaSpec.Strict', self.status.of('alpha')['note'])
        self.assertNotIn('Strict', self.spec_file())

    def test_unusable_cases_do_not_hold_up_the_service(self):
        for cases in ('', SPEC_CASES.replace('AlphaSpec,', 'Other,'), SPEC_CASES.replace('#include <gtest/gtest.h>', '#include <fstream>')):
            with self.subTest(cases[:60]):
                self.assertEqual(self.result(self.spec_builder(None, [RIGHT], cases)), 'built')
                self.assertEqual(self.spec_file(), '')

    # A second check of what was finished before these tests existed

    def finished_before(self, verdict, answers):
        """Alpha was built without the cases from the specification."""
        self.result(self.builder([RIGHT]))
        self.status.of('alpha').pop('specified', None)
        self.put('plan/services/alpha.md', 'Alpha returns 0 for\n**five** and more.')
        model = Model(answers)
        model.cases, model.verdicts = SPEC_CASES, json.dumps(dict(verdicts=[verdict]))
        return model

    def recheck(self, model, stop=lambda: False):
        return build_services.recheck_services(self.app, self.status, model, stop)

    def test_a_finished_service_is_checked_again_once(self):
        model = self.finished_before(self.verdict('code'), [STRICT])
        self.assertTrue(self.recheck(model))
        record = self.status.of('alpha')
        self.assertEqual((record['state'], record['rechecked']), ('built', 'code'))
        self.assertIn('// strict', self.files()['libs/domain/src/Alpha.cpp'])
        self.assertIn('AlphaSpec, Strict)', self.spec_file())
        self.assertIn('changed', record)
        asked = len(model.requests)
        self.recheck(model)
        self.assertEqual(len(model.requests), asked)

    def test_a_finished_service_with_good_code_only_gets_the_tests(self):
        self.recheck(self.finished_before(self.verdict('test'), [RIGHT]))
        self.assertEqual(self.status.of('alpha')['rechecked'], 'tests')
        self.assertEqual(self.files()['libs/domain/src/Alpha.cpp'], RIGHT)

    def test_a_correction_that_breaks_the_app_is_taken_back(self):
        model = self.finished_before(self.verdict('test'), [RIGHT])
        before, self.app_fails = self.files(), True
        self.recheck(model)
        self.assertEqual(self.files(), before)
        self.assertEqual((self.status.of('alpha')['state'], self.status.of('alpha')['rechecked']), ('built', 'failed'))

    def test_a_second_check_that_was_cut_off_leaves_nothing_behind(self):
        model, before = self.finished_before(self.verdict('test'), [RIGHT]), self.files()
        builder = build_services.ServiceBuilder(self.app, model, self.status, self.status.item('alpha'))
        builder.polish = lambda: (builder.place({'src/Alpha.cpp': 'half'}), (_ for _ in ()).throw(KeyboardInterrupt()))
        builder.restore = lambda: None      # As if the PC had been switched off.
        with self.assertRaises(KeyboardInterrupt):
            builder.recheck()
        self.assertNotEqual(self.files(), before)
        build_screens.recover(self.app, self.status)
        self.assertEqual(self.files(), before)
        self.assertEqual(self.status.of('alpha')['state'], 'built')
        self.assertFalse(builder.copy.exists())

    def test_new_tasks_come_before_the_second_check(self):
        model = self.finished_before(self.verdict('code'), [STRICT])
        self.assertFalse(self.recheck(model, lambda: True))
        self.assertEqual(model.requests, [])

    def test_a_crash_is_a_case_that_fails(self):
        self.assertEqual(spec_check.FAILED.search('The program crashed or hung during the test AlphaSpec.Strict. No later').groups()[2:], ('AlphaSpec', 'Strict'))


class RulesFilter(unittest.TestCase):
    def found(self, text, path='src/Requirements.cpp'):
        return guard.problems(path, text, {'src/RequirementsWords.hpp': ''}, 'Requirements', 'rules')

    def test_rules_may_not_open_files(self):
        self.assertEqual(len(self.found('#include <QFile>\n')), 1)

    def test_rules_may_use_regular_expressions_and_their_own_parts(self):
        self.assertEqual(self.found('#include <QRegularExpression>\n#include <app/domain/Snapshot.hpp>\n#include "RequirementsWords.hpp"\n#include <optional>\n'), [])

    def test_rules_have_no_clock_threads_log_or_screen(self):
        for text in ('auto d = QDate::currentDate();', 'std::thread t;', 'QTimer t;', 'qDebug() << 1;', '#include <app/ui/Workspace.hpp>', '#include <thread>'):
            self.assertEqual(len(self.found(text + '\n')), 1, text)
        self.assertEqual(self.found('const auto text = u"a thread of printf"_s;\n'), [])

    def test_a_plain_text_is_not_joined_with_plus(self):
        self.assertEqual(len(self.found('auto path = parent + u"." + name;\n')), 1)
        self.assertEqual(len(self.found('auto path = u"a" + name;\n')), 1)
        self.assertEqual(self.found('auto path = parent + u"."_s + u\'.\' + name;\n'), [])

    def test_a_rule_may_use_a_fixed_time_zone_but_not_the_one_of_the_computer(self):
        self.assertEqual(self.found('#include <QTimeZone>\nauto zone = QTimeZone::utc();\n'), [])
        self.assertEqual(len(self.found('auto zone = QTimeZone::systemTimeZone();\n')), 1)

    def test_the_header_and_examples_cannot_be_written(self):
        for path in ('include/app/domain/Requirements.hpp', 'tests/data/requirements.json', 'tests/RequirementsTest.cpp', 'src/Coverage.cpp', 'CMakeLists.txt', 'src/../src/Requirements.cpp'):
            self.assertFalse(guard.allowed_path(path, 'Requirements', 'rules'), path)
        for path in ('src/Requirements.cpp', 'src/RequirementsWords.hpp', 'src/RequirementsWords.cpp', 'tests/RequirementsOwnTest.cpp'):
            self.assertTrue(guard.allowed_path(path, 'Requirements', 'rules'), path)

    def test_long_functions_and_files_are_named(self):
        function = 'int f(int a,\n      int b) {\n' + '    a += b;\n' * 56 + '    return a;\n}\n'
        self.assertEqual(self.found('namespace {\n\n' + function + '\n} // namespace\n'), [])
        self.assertIn('line 3 has 61 lines', self.found('namespace {\n\n' + function.replace('    return', '    a += b;\n    return') + '\n} // namespace\n')[0])
        self.assertEqual(self.found('int a;\n' * 400), [])
        self.assertIn('401 lines', self.found('int a;\n' * 401)[0])


class StorageFilter(unittest.TestCase):
    def found(self, text, path='src/SealedRows.cpp'):
        with mock.patch.dict(guard.PROFILES, storage=guard.PROFILES['storage']._replace(helpers={'StoreTables.hpp'})):
            return guard.problems(path, text, {}, 'SealedRows', 'storage')

    def test_the_store_uses_the_parts_around_it(self):
        self.assertEqual(self.found('#include <QCryptographicHash>\n#include <app/storage/Database.hpp>\n#include <app/domain/Records.hpp>\n#include "StoreTables.hpp"\n'
                                    'auto a = database.write("DELETE FROM files WHERE name = ?", {name});\n'), [])

    def test_only_the_given_parts_touch_the_file_the_keys_and_sqlite(self):
        for text in ('#include <sqlite3.h>', '#include <openssl/evp.h>', '#include <QFile>', '#include <QSqlQuery>', 'sqlite3_exec(db);', 'EVP_sha256();',
                     'auto d = Database::open(path);', 'auto p = accountProtector();', 'qDebug() << key;'):
            self.assertEqual(len(self.found(text + '\n')), 1, text)

    def test_commands_that_change_the_file_itself_are_refused(self):
        for text in ('"PRAGMA synchronous = OFF"', '"attach database \'x\' as y"', '"DROP TABLE records"', '"VACUUM"'):
            self.assertEqual(len(self.found(f'auto a = database.write({text}, {{}});\n')), 1, text)


class PlannedServices(unittest.TestCase):
    """The tasks that are really in the plan."""

    def test_every_service_has_all_its_files(self):
        plan = json.loads((APP / 'plan/plan.json').read_text(encoding='utf8'))
        items = [i for g in plan['groups'] for i in g['items'] if i.get('builder') == 'service']
        described = sorted(p.stem for p in (APP / 'plan/services').glob('*.json'))
        self.assertLessEqual({i['id'] for i in items}, set(described))
        written = {f'src/{build_services.load_task(p).name}.cpp' for p in (APP / 'plan/services').glob('*.json')}   # These come with the task before.
        for name in described:
            task = build_services.load_task(APP / f'plan/services/{name}.json')
            module = APP / 'libs' / task.module
            self.assertEqual(task.id, name)
            library.Agent('cpp', task.agent), library.Agent('cpp', task.reviewer)
            for path in (APP / task.spec, module / task.header, module / task.test, *(APP / p for p in task.reads if p.partition(f'{task.module}/')[2] not in written)):
                self.assertTrue(path.is_file(), path)
            self.assertEqual((module / task.examples).is_file(), (APP / f'plan/hidden/services/{name}.json').is_file(), 'Examples come with hidden ones.')
            for i in items:
                self.assertTrue(i['id'] != name or i['name'] == task.name)
            listing = (module / 'CMakeLists.txt').read_text(encoding='utf8')
            self.assertIn(f'        {task.test}\n', build_services.listed(listing, task.name, task.module, [f'src/{task.name}.cpp'], True))

    def test_no_name_starts_with_the_name_of_another_service(self):
        names = [build_services.load_task(p).name for p in (APP / 'plan/services').glob('*.json')]
        self.assertEqual([(a, b) for a in names for b in names if a != b and b.startswith(a)], [])

    def test_visible_and_hidden_examples_are_different_and_complete(self):
        for path in (APP / 'plan/hidden/services').glob('*.json'):
            hidden, seen = (json.loads(p.read_text(encoding='utf8')) for p in (path, next((APP / 'libs').glob(f'*/tests/data/{path.name}'))))
            for case in hidden + seen:
                self.assertTrue(case['rule'] and 'input' in case and 'expected' in case, case)
            shown = [(c.get('call'), c['input']) for c in seen]
            self.assertEqual([c['rule'] for c in hidden if (c.get('call'), c['input']) in shown], [], path.name)

    def test_the_kinds_of_tasks_are_known_everywhere(self):
        page = (APP / 'Development progress.html').read_text(encoding='utf8')
        self.assertIn('const QWEN = [' + ', '.join(f"'{k}'" for k in QWEN) + ']', page)


if __name__ == '__main__':
    unittest.main()
