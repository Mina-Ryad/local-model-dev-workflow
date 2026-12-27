"""Offline tests for the agent kit. No model, network or compiler is used."""
import argparse
import json
import os
import re
import sys
import tempfile
import threading
import unittest
import unittest.mock
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'kit'))
import build_screens                                             # noqa: E402
import keep_building                                             # noqa: E402
import guard                                                     # noqa: E402
import library                                                   # noqa: E402
import watch                                                     # noqa: E402
import analysis                                                  # noqa: E402
import diagrams                                                  # noqa: E402
import write_docs                                                # noqa: E402
from engine import AnswerError, Engine, EngineError, TooLong, tokens      # noqa: E402
from live import SAID, THOUGHT, Live                             # noqa: E402
from progress import Status                                      # noqa: E402


class Library(unittest.TestCase):
    def test_every_agent_loads_and_every_skill_is_used(self):
        self.assertEqual(library.check(), [])

    def test_instructions_contain_the_skills(self):
        for agent in library.agents():
            self.assertIn('\n# ', agent.instructions, agent.name)
            self.assertLess(tokens(agent.instructions), 3000, agent.name)

    def test_paths_and_commands_in_agents_exist(self):
        for path in [library.ROOT / 'workflow/README.md', *(p for area in library.AREAS for p in (library.AGENTS / area).glob('*.md')), *library.SKILLS.rglob('*.md')]:
            for mentioned in re.findall(r'`((?:workflow/|desktop-app/)[\w./-]+)`', path.read_text(encoding='utf8')):
                self.assertTrue((library.ROOT / mentioned).exists(), f'{path.name}: {mentioned}')

    def test_json_answer_finds_the_last_object(self):
        self.assertEqual(library.json_answer('First {"a": 1}\n```json\n{"b": {"c": [1]}}\n```'), {'b': {'c': [1]}})
        with self.assertRaises(ValueError):
            library.json_answer('{"cut": ')


class Files(unittest.TestCase):
    def test_reads_files_with_and_without_a_fence(self):
        answer = 'Sure.\n=== FILE: src/A.hpp ===\n```cpp\nint a;\n```\n=== END ===\n=== FILE: qml/B.qml ===\nItem {}\n=== END ==='
        self.assertEqual(build_screens.parse_files(answer), {'src/A.hpp': 'int a;\n', 'qml/B.qml': 'Item {}\n'})

    def test_an_unfinished_file_is_not_taken(self):
        self.assertEqual(build_screens.parse_files('=== FILE: src/A.hpp ===\nint a;'), {})

    def test_only_paths_of_the_screen_are_accepted(self):
        for path in ('src/NotesModel.hpp', 'src/NotesRowModel.cpp', 'qml/NotesRow.qml', 'tests/NotesModelTest.cpp', 'tests/tst_NotesPage.qml'):
            self.assertTrue(guard.allowed_path(path, 'Notes'), path)
        for path in ('../NotesModel.cpp', 'src/../../x.cpp', 'CMakeLists.txt', 'src/OtherModel.cpp', '/etc/x', 'C:/x.cpp', 'tests/x.py'):
            self.assertFalse(guard.allowed_path(path, 'Notes'), path)


class Guard(unittest.TestCase):
    OWN = {'src/NotesModel.hpp': ''}

    def refused(self, text, path='src/NotesModel.cpp'):
        return guard.problems(path, text, self.OWN, 'Notes')

    def test_normal_code_passes(self):
        self.assertEqual(self.refused('#include "NotesModel.hpp"\n#include <algorithm>\n#include <QPointer>\n'
                                      '#include <app/ui/Workspace.hpp>\n// system() is only mentioned here\nint f() { return 1; }\n'), [])
        self.assertEqual(self.refused('import QtQuick\nimport App.Ui\nimport App.Notes\nItem {}\n', 'qml/NotesPage.qml'), [])

    def test_code_that_reaches_outside_is_refused(self):
        for text in ('#include <QProcess>', '#include <cstdlib>', '#include "../../x.hpp"', '#define X system', 'void f() { system("x"); }',
                     'QFile f;', 'auto p = reinterpret_cast<int*>(1);', 'std::ofstream o;', '#include \\\n<QFile>', 'GTEST_SKIP();',
                     '#include <app/storage/SnapshotSource.hpp>', '??=include <QFile>', '%:include <QFile>', '__asm__("x");'):
            self.assertTrue(self.refused(text), text)

    def test_strings_cannot_hide_code_behind_a_fake_comment(self):
        self.assertTrue(self.refused('auto a = "/*"; system("x"); auto b = "*/";'))

    def test_pages_that_reach_outside_are_refused(self):
        for text in ('import Qt.labs.platform', 'import "../x"', 'Item { property var x: new XMLHttpRequest() }',
                     'Image { source: "https://example.com/a.png" }', 'Item { Component.onCompleted: Qt.openUrlExternally("x") }'):
            self.assertTrue(self.refused(text, 'qml/NotesPage.qml'), text)


    def test_text_that_could_be_read_as_html_is_refused(self):
        good = 'Text { textFormat: Text.PlainText; text: qsTr("a } b"); Behavior on opacity { NumberAnimation {} } }'
        self.assertEqual(self.refused(good, 'qml/NotesPage.qml'), [])
        self.assertEqual(self.refused('StatusLabel { text: "a" } ChoiceBox { model: 3 }', 'qml/NotesPage.qml'), [])
        for text in ('Text { text: "a" }', 'Label { text: "a" }', 'Button { contentItem: Text { text: "a" } }',
                     'Text { Item { property int textFormat: Text.PlainText } }', good.replace('Plain', 'Rich'), 'ComboBox { model: 3 }',
                     'Text { text: "textFormat: Text.PlainText" }'):
            self.assertTrue(self.refused(text, 'qml/NotesPage.qml'), text)
        self.assertEqual(self.refused('Text { text: "a" }', 'tests/tst_NotesPage.qml'), [])

    def test_a_function_that_does_not_exist_is_refused(self):
        text = 'TestCase { function rows() { return findChildren(page, "a") } }'
        self.assertIn('itemsNamed', self.refused(text, 'tests/tst_NotesPage.qml')[0])
        self.assertEqual(self.refused(text.replace('findChildren', 'itemsNamed'), 'tests/tst_NotesPage.qml'), [])

    def test_a_loop_that_an_older_qt_refuses_is_named(self):
        text = 'TestCase { function rows() { for (const child of page.children) use(child) } }'
        self.assertIn('older Qt', self.refused(text, 'tests/tst_NotesPage.qml')[0])
        self.assertEqual(self.refused(text.replace('page.children', 'names'), 'tests/tst_NotesPage.qml'), [])

    def test_a_check_that_cannot_fail_is_refused(self):
        self.assertTrue(self.refused('TEST(A, B) { EXPECT_TRUE(true); }', 'tests/NotesModelTest.cpp'))
        self.assertTrue(self.refused('TestCase { function test_a() { verify(true) } }', 'tests/tst_NotesPage.qml'))
        self.assertFalse(self.refused('TEST(A, B) { EXPECT_TRUE(ready); }', 'tests/NotesModelTest.cpp'))

    def test_counts_test_cases_and_checks(self):
        files = {'tests/NotesModelTest.cpp': 'TEST_F(A, B) { EXPECT_EQ(1, x); ASSERT_TRUE(y); }\n// TEST(C, D)',
                 'tests/tst_NotesPage.qml': 'function test_a_data() {}\nfunction test_a() { compare(a, 1); verify(b) }', 'src/NotesModel.cpp': 'verify(x)'}
        self.assertEqual(guard.strength(files), (2, 4))

    def test_faults_are_spread_and_change_one_line_each(self):
        code = '\n'.join(f'    if (a == {i}) return true;' for i in range(20))
        found = guard.faults({'src/NotesModel.cpp': '// a == b\n' + code, 'tests/NotesModelTest.cpp': 'a == b'}, 5)
        self.assertEqual([number for _, number, _, _ in found], [1, 6, 11, 15, 20])
        self.assertEqual(found[0][3], '    if (a != 0) return true;')


class Project(unittest.TestCase):
    def test_the_project_file_is_complete_and_its_files_exist(self):
        import project
        for path in (*project.SCREEN_MATERIAL, *project.SERVICE_EXAMPLE):
            self.assertTrue((library.ROOT / 'desktop-app' / path).is_file(), path)
        self.assertEqual(set(project.HELPERS), {*guard.PROFILES})

    def test_agents_get_the_name_of_the_project(self):
        import project
        with unittest.mock.patch.object(project, 'NAME', 'Example'):
            self.assertIn('Example', library.Agent('cpp', 'service-builder').instructions)
            self.assertNotIn('__APP_NAME__', library.Agent('cpp', 'service-builder').instructions)


class Plan(unittest.TestCase):
    APP = library.ROOT / 'desktop-app'

    def test_every_open_screen_has_a_specification_and_checks_that_fit_it(self):
        for item in [i for i in Status.local(json.loads((self.APP / 'plan/plan.json').read_text(encoding='utf8'))) if i.get('screen')]:
            spec = (self.APP / f'plan/specs/{item["id"]}.md').read_text(encoding='utf8')
            checks = json.loads((self.APP / f'plan/acceptance/{item["id"]}.json').read_text(encoding='utf8'))
            for step in [*checks['steps'], checks['empty']]:
                for name in [*step.get('set', {}), *step.get('expect', {}), *step.get('rows', {})]:
                    self.assertIn(f'`{name}`', spec, item['id'])
            for name in checks['page']:
                self.assertIn(f'`{name}`', spec, item['id'])

    def test_the_progress_page_has_the_current_plan(self):
        plan = json.loads((self.APP / 'plan/plan.json').read_text(encoding='utf8'))
        script = (self.APP / 'plan/plan.js').read_text(encoding='utf8')
        self.assertEqual(json.loads(script.removeprefix('showPlan(').rstrip().removesuffix(')')), plan)
        for item in [i for g in plan['groups'] for i in g['items'] if i.get('screen') and i.get('done')]:
            for theme in ('light', 'dark'):
                self.assertTrue((self.APP / f'plan/pictures/{item["id"]}-{theme}.{item.get("picture", "webp")}').is_file(), item['id'])


def fake_draw(source):
    """Tells the kind from the text, so that these tests run without PlantUML."""
    kind = next((k for words, k in (('wrong', ''), ('class ', 'class'), ('[*]', 'state machine'), ('->', 'sequence')) if words in source and '[a]' not in source), 'component')
    return ('<svg/>', kind, '') if kind else ('', '', 'PlantUML does not understand it.')


class Documentation(unittest.TestCase):
    CODE = '#include <QString>\n\nint add(int a) {\n    if (a > 1)\n        return 1;\n    return a;\n}\n'

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.dir = Path(folder.name) / 'desktop-app'
        for path, text in {'plan/plan.json': json.dumps(dict(groups=[dict(title='G', result='', items=[
                               dict(id=i, title=i, builder='docs') for i in ('architecture', 'comments')])])),
                           'screens/CMakeLists.txt': 'add_subdirectory(home)\n', 'screens/home/src/HomeModel.cpp': self.CODE,
                           'docs/ARCHITECTURE.md': 'A', 'docs/PRODUCT.md': 'P', 'plan/runs/x': ''}.items():
            (self.dir / path).parent.mkdir(parents=True, exist_ok=True)
            (self.dir / path).write_text(text, encoding='utf8')
        self.passes = True
        self.app = argparse.Namespace(dir=self.dir, put=build_screens.App.put, compile=lambda: (self.passes, 'broken'), test=lambda: (True, ''))

    def work(self, *answers):
        self.asked, answers = [], iter(answers)
        engine = argparse.Namespace(model='m', context=131072)
        engine.ask = lambda messages, *_: (self.asked.append(messages[-1]['content']), (next(answers), dict(read=1, wrote=1, seconds=1, speed=1)))[1]
        status = Status(self.dir)
        with unittest.mock.patch.object(write_docs, 'program', lambda: 'plantuml'), unittest.mock.patch.object(
                write_docs.Writer, 'drawings', staticmethod(lambda text: diagrams.drawings(text, fake_draw))):
            write_docs.run(self.app, status, lambda: engine)
        return {i: status.of(i).get('state') for i in ('architecture', 'comments')}

    GOOD = ('# A\n## Purpose\n## Modules\n## Dependencies\n```plantuml\n[a] --> [b]\n```\n## Design patterns\n## How to extend the app\n`HomeModel.cpp`\n## Planned\n')
    NOTES = json.dumps(dict(comments=[dict(file='screens/home/src/HomeModel.cpp', line=3, text='Adds\ncarefully. \\'),
                                      dict(file='screens/home/src/HomeModel.cpp', line=4, text='Large numbers stop here.'), dict(file='other.cpp', line=1, text='x')]))

    def test_a_long_step_without_the_model_shows_how_far_it_is(self):
        status = Status(self.dir)
        status.step('notes', 'Checking the tests with deliberate faults')
        status.part(3, 5)
        self.assertEqual(status.state['now']['part'], [3, 5])
        status.step('notes', 'Testing')
        self.assertNotIn('part', status.state['now'])

    def test_a_document_with_invented_names_is_corrected_and_comments_leave_the_code_alone(self):
        self.assertEqual(self.work(self.GOOD + '`TaskEngine`', self.GOOD, self.NOTES), dict(architecture='built', comments='built'))
        self.assertIn('TaskEngine', self.asked[1].split('PROBLEMS')[1])
        saved = (self.dir / 'docs/design/architecture.md').read_text(encoding='utf8')
        self.assertIn('![Dependencies: component diagram](diagrams/architecture-1.svg)', saved)
        self.assertNotIn('```', saved)
        self.assertEqual((self.dir / 'docs/design/diagrams/architecture-1.puml').read_text(encoding='utf8'), '@startuml\n[a] --> [b]\n@enduml\n')
        text = (self.dir / 'screens/home/src/HomeModel.cpp').read_text(encoding='utf8')
        self.assertIn('\n// Adds carefully.\nint add(int a) {\n    // Large numbers stop here.\n    if (a > 1)\n', text)
        self.assertTrue(write_docs.only_comments_added(self.CODE, text))
        self.assertFalse(write_docs.only_comments_added(self.CODE, text.replace('a > 1', 'a > 2')))
        self.work()                                                # nothing left to do, so the model is not asked
        self.assertEqual(self.asked, [])

    def test_the_low_level_design_needs_each_kind_of_diagram_or_a_reason(self):
        def problems(text):
            return write_docs.diagram_problems(text, diagrams.drawings(text, fake_draw), write_docs.DIAGRAMS['lowlevel'], {'HomeModel'})
        self.assertEqual(problems(self.CHAPTER), [])
        self.assertIn('TaskEngine', problems(self.CHAPTER.replace('class HomeModel', 'class TaskEngine'))[0])
        self.assertIn('States', problems(self.CHAPTER.replace('[*] --> Idle', 'A -> B : x'))[0])
        self.assertIn('Timing', problems(self.CHAPTER.replace('Not applicable: ', ''))[0])
        self.assertIn('Classes', problems(self.CHAPTER.replace('```plantuml\nclass HomeModel\n```', 'Not applicable: no classes'))[0])
        broken = problems(self.CHAPTER.replace('[*] --> Idle', 'wrong'))
        self.assertEqual((len(broken), 'Diagram 3 (section "States")' in broken[0]), (1, True))

    CHAPTER = ('# M\n## Classes\n```plantuml\nclass HomeModel\n```\n## Sequences\n```plantuml\nA -> B : x\n```\n## States\n```plantuml\n[*] --> Idle\n```\n'
               '## Timing\nNot applicable: Everything runs in one call.\n## Behaviour\nHomeModel.cpp\n## How to change it\n')

    def test_commands_in_a_diagram_are_refused_before_plantuml_runs(self):
        for line in ('!include /etc/passwd', '  !includeurl https://example.com/x', '!pragma x'):
            self.assertIn('not allowed', diagrams.draw(f'class A\n{line}\n')[2])

    def test_one_bad_chapter_does_not_cost_the_others(self):
        plan = json.loads((self.dir / 'plan/plan.json').read_text(encoding='utf8'))
        plan['groups'][0]['items'] = [dict(id='lowlevel', title='l', builder='docs')]
        (self.dir / 'plan/plan.json').write_text(json.dumps(plan), encoding='utf8')
        (self.dir / 'libs/domain').mkdir(parents=True)
        (self.dir / 'libs/domain/Pipeline.hpp').write_text('class Pipeline;\n', encoding='utf8')
        self.work('bad', 'bad', 'bad', self.CHAPTER.replace('class HomeModel', 'class add'))
        text = (self.dir / 'docs/design/low-level-design.md').read_text(encoding='utf8')
        self.assertIn('This chapter is missing', text)
        self.assertIn('## Behaviour\nHomeModel.cpp', text)
        self.assertEqual(Status(self.dir).of('lowlevel')['state'], 'stuck')

    def test_the_pattern_check_reports_only_real_quotes_and_changes_nothing(self):
        plan = json.loads((self.dir / 'plan/plan.json').read_text(encoding='utf8'))
        plan['groups'][0]['items'] = [dict(id='patterns', title='p', builder='docs')]
        (self.dir / 'plan/plan.json').write_text(json.dumps(plan), encoding='utf8')
        path = 'screens/home/src/HomeModel.cpp'
        self.work('no json', json.dumps(dict(findings=[dict(file=path, quote='if (a > 1)', problem='Real', fix='Table'), dict(file=path, quote='not there', problem='Invented')])))
        report = (self.dir / 'docs/design/pattern-review.md').read_text(encoding='utf8')
        self.assertIn('Real **Proposal:** Table', report)
        self.assertNotIn('Invented', report)
        self.assertEqual((self.dir / path).read_text(encoding='utf8'), self.CODE)
        (self.dir / 'libs/ui').mkdir(parents=True)
        (self.dir / 'libs/ui/New.hpp').write_text('class New;\n', encoding='utf8')
        self.work(json.dumps(dict(findings=[])))     # Only the added module is read. The earlier findings stay.
        self.assertEqual(len(self.asked), 1)
        report = (self.dir / 'docs/design/pattern-review.md').read_text(encoding='utf8')
        self.assertIn('Real **Proposal:** Table', report)
        self.assertIn('## libs/ui\n\nNothing found.', report)

    def test_a_document_that_somebody_else_took_is_left_alone(self):
        plan = json.loads((self.dir / 'plan/plan.json').read_text(encoding='utf8'))
        plan['groups'][0]['items'][0]['builder'] = 'claude'
        current = Status(self.dir)
        with unittest.mock.patch.object(write_docs, 'program', lambda: 'plantuml'), unittest.mock.patch.object(
                write_docs, 'wait_for_model', lambda *_: ((self.dir / 'plan/plan.json').write_text(json.dumps(plan), encoding='utf8'),
                                                          argparse.Namespace(model='m', context=131072))[1]), unittest.mock.patch.object(
                write_docs.Writer, 'build', lambda writer, covered: self.done.append(writer.id) or []):
            self.done = []
            write_docs.run(self.app, current)
        self.assertEqual(self.done, ['comments'])

    def test_every_document_has_its_own_agent_and_the_page_knows_it(self):
        page = (library.ROOT / 'desktop-app/Development progress.html').read_text(encoding='utf8')
        self.assertEqual(set(write_docs.WRITERS), set(write_docs.DOCUMENTS))
        for task, agent in write_docs.WRITERS.items():
            self.assertIn(f"{task}: '{agent}'", page)
            library.Agent('cpp', agent)

    def test_comments_that_break_the_build_are_taken_out(self):
        self.passes = False
        self.assertEqual(self.work(self.GOOD, self.NOTES)['comments'], 'stuck')
        self.assertEqual((self.dir / 'screens/home/src/HomeModel.cpp').read_text(encoding='utf8'), self.CODE)

    def test_nothing_is_inserted_into_long_strings_or_macros(self):
        code = 'auto a = R"(one\ntwo\n)";\n#define X \\\n  1\n/* a\n b */\nint c;'
        self.assertEqual(write_docs.insert(code, [(n, 'no') for n in (2, 3, 5, 7)]), code)
        self.assertEqual(write_docs.insert(code, [(8, 'yes')]), code.replace('int c;', '// yes\nint c;'))

    def test_long_code_without_a_comment_is_noticed(self):
        self.assertEqual(write_docs.silent_stretches('int a;\n' * 16), [1])
        self.assertEqual(write_docs.silent_stretches('int a;\n' * 10 + '// b\n' + 'int a;\n' * 10), [])


class Recovery(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        app = self.root / 'desktop-app'
        (app / 'screens').mkdir(parents=True)
        (app / 'plan').mkdir()
        (app / 'screens/CMakeLists.txt').write_text('add_subdirectory(home)\n', encoding='utf8')
        items = [dict(id=i, name=i.upper(), title=i, builder='local') for i in ('a', 'b', 'c')]
        (app / 'plan/plan.json').write_text(json.dumps(dict(groups=[dict(title='G', result='', items=items)])), encoding='utf8')
        self.app, self.status = build_screens.App(self.root), Status(app)

    def test_a_killed_run_is_cleaned_up_and_finished_work_is_kept(self):
        for name in ('A', 'B'):
            self.app.write(name, {f'src/{name}Model.cpp': 'x'})
        self.status.start('a')
        self.status.start('c')
        self.status.finish('c')
        build_screens.recover(self.app, self.status)
        self.assertEqual([self.status.of(i).get('state') for i in 'abc'], [None, 'built', None])
        self.assertEqual((self.app.has('A'), self.app.has('B')), (False, True))

    def test_only_changed_files_are_written_and_old_ones_removed(self):
        self.app.write('A', {'src/AModel.cpp': 'one', 'src/ARowModel.cpp': 'two'})
        file = self.app.screen('A') / 'src/AModel.cpp'
        before = file.stat().st_mtime_ns
        self.app.write('A', {'src/AModel.cpp': 'one'})
        self.assertEqual(file.stat().st_mtime_ns, before)
        self.assertFalse((self.app.screen('A') / 'src/ARowModel.cpp').exists())

    def test_two_runs_cannot_work_at_the_same_time(self):
        lock = build_screens.only_one(self.root / 'lock')
        self.assertIsNone(build_screens.only_one(self.root / 'lock'))
        lock.close()
        again = build_screens.only_one(self.root / 'lock')
        self.assertIsNotNone(again)
        again.close()


class Model(unittest.TestCase):
    """The engine against a small server on this computer."""

    def start(self, *streams, properties=None, model=None):
        calls = []

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def reply(self, body, code=200):
                self.send_response(code)
                self.send_header('Content-Length', str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                self.reply(json.dumps(properties or {} if self.path == '/props' else dict(data=[model or dict(id='m')])).encode())

            def do_POST(self):
                calls.append(json.loads(self.rfile.read(int(self.headers['Content-Length']))))
                stream = streams[len(calls) - 1]
                if isinstance(stream, int):
                    return self.reply(b'{"error": {"message": "too long"}}', stream)
                self.reply(''.join(f'data: {x if isinstance(x, str) else json.dumps(x)}\n\n' for x in stream).encode())

        server = HTTPServer(('127.0.0.1', 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        instances = Path(folder.name) / '.strata/data/native-instances'
        instances.mkdir(parents=True)
        (instances / 'a.json').write_text(json.dumps(dict(port=server.server_port)), encoding='utf8')
        engine = Engine(Path(folder.name))
        engine.notice = lambda _: None
        return engine

    @staticmethod
    def says(text, finish='stop'):
        return [dict(choices=[dict(delta=dict(content=text), finish_reason=finish)]), '[DONE]']

    def ask(self, engine, limit=100):
        return engine.ask([dict(role='user', content='hello')], limit)[0]

    def test_reads_the_context_from_the_server_or_assumes_the_usual_one(self):
        self.assertEqual(self.start(properties=dict(default_generation_settings=dict(n_ctx=65536))).context, 65536)
        self.assertEqual(self.start(model=dict(id='m', meta=dict(n_ctx=40000))).context, 40000)
        engine = self.start()
        self.assertEqual((engine.context, engine.context_known), (131072, False))

    def test_reasoning_and_answer_can_be_followed_live(self):
        engine, heard, counts = self.start([dict(choices=[dict(delta=dict(reasoning_content='Hm. '))]), *self.says('Yes')]), [], []
        engine.hear = lambda kind, text: heard.append((kind, text))
        engine.ask([dict(role='user', content='hello')], 100, watch=counts.append)
        self.assertEqual(heard, [('thought', 'Hm. '), ('said', 'Yes'), ('end', '')])
        self.assertEqual((counts[-1]['thinking'], counts[-1]['written']), (4, 3))

    def test_unusable_answers_differ_from_a_missing_model(self):
        for stream, words in ((self.says('half', 'length'), 'cut off'), (self.says(' '), 'empty'), (self.says('the same words again and ' * 900), 'repeat')):
            with self.assertRaises(AnswerError) as caught:
                self.ask(self.start(stream))
            self.assertIn(words, str(caught.exception))
        with self.assertRaises(EngineError) as caught:
            self.ask(self.start(400))
        self.assertNotIsInstance(caught.exception, AnswerError)
        self.assertIn('too long', str(caught.exception))
        self.assertIsInstance(caught.exception, TooLong)
        with self.assertRaises(EngineError):
            self.ask(self.start(properties=dict(default_generation_settings=dict(n_ctx=50))))

    def test_a_model_that_was_loaded_again_has_a_new_key(self):
        wait, build_screens.time.sleep = build_screens.time.sleep, lambda _: None
        self.addCleanup(setattr, build_screens.time, 'sleep', wait)
        engine = self.start(401, self.says('whole'))
        file = next(engine.home.rglob('a.json'))
        file.write_text(json.dumps(json.loads(file.read_text(encoding='utf8')) | dict(api_key='new')), encoding='utf8')
        self.assertEqual((self.ask(engine), engine.key), ('whole', 'new'))

    def test_a_lost_connection_is_tried_again(self):
        wait, build_screens.time.sleep = build_screens.time.sleep, lambda _: None
        self.addCleanup(setattr, build_screens.time, 'sleep', wait)
        self.assertEqual(self.ask(self.start([dict(choices=[dict(delta=dict(content='half'))])], self.says('whole'))), 'whole')


class Work(unittest.TestCase):
    """A small app folder with stand-ins for compiler and model."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.dir = self.root / 'desktop-app'
        for path in ('screens', 'plan/specs', 'plan/acceptance', 'plan/pictures'):
            (self.dir / path).mkdir(parents=True)
        (self.dir / 'screens/CMakeLists.txt').write_text('add_subdirectory(home)\n', encoding='utf8')
        items = [dict(id=i, name=i.upper(), title=i, builder='local', screen=True) for i in ('a', 'b', 'c')]
        (self.dir / 'plan/plan.json').write_text(json.dumps(dict(groups=[dict(title='G', result='', items=items)])), encoding='utf8')
        for i in 'abc':
            (self.dir / f'plan/specs/{i}.md').write_text(f'spec {i}', encoding='utf8')
        self.calls = []
        self.app = build_screens.App(self.root)
        self.app.run = self.run_command
        self.failing = ''
        self.status = Status(self.dir)
        material, build_screens.ScreenBuilder.material = build_screens.ScreenBuilder.material, lambda _: 'PROJECT FILES'
        self.addCleanup(setattr, build_screens.ScreenBuilder, 'material', material)
        sleep, build_screens.time.sleep = build_screens.time.sleep, lambda _: None
        self.addCleanup(setattr, build_screens.time, 'sleep', sleep)

    def run_command(self, command, timeout):
        self.calls.append(' '.join(map(str, command)))
        return (1, 'x.cpp:3:1: error: broken') if self.failing and self.failing in self.calls[-1] else (0, '')

    def arguments(self, **change):
        return argparse.Namespace(**{**dict(only=None, retry=False), **change})


GOOD = {'src/AModel.hpp': 'int a;\n', 'src/AModel.cpp': '#include "AModel.hpp"\nint a = 1;\n', 'qml/APage.qml': 'Item {}\n',
        'tests/AModelTest.cpp': ''.join(f'TEST(A, B{i}) {{ EXPECT_EQ(a, 1); }}\n' for i in range(4)),
        'tests/tst_APage.qml': 'function test_a() { compare(1, a) }\nfunction test_b() { compare(1, a) }\n'}


def answer(files):
    return ''.join(f'=== FILE: {p} ===\n{t}=== END ===\n' for p, t in files.items())


class StaticAnalysis(Work):
    TIDY = ('D:/x/screens/a/src/AModel.cpp:3:5: error: \'v\' used after it was moved [bugprone-use-after-move,-warnings-as-errors]\n   3 | x\n'
            'D:\\x\\screens\\a\\src\\AModel.hpp:9:1: warning: add a comma [readability-trailing-comma]\n'
            'D:/x/libs/ui/B.hpp:1:1: error: other module [bugprone-x]\nD:/x/screens/a/src/AModel.hpp:9:1: note: here\n')

    def test_only_findings_in_the_screen_count_and_mistakes_come_first(self):
        found = analysis.read_tidy(self.TIDY * 2, Path('D:/x/screens/a'))
        self.assertEqual([(f.path, f.line, f.serious) for f in found], [('src/AModel.cpp', 3, True), ('src/AModel.hpp', 9, False)])
        self.assertEqual(str(found[0]), "- src/AModel.cpp:3: 'v' used after it was moved [bugprone-use-after-move]")
        lint = ('Info: D:/x/screens/a/qml/APage.qml:1:2: Unqualified access [unqualified]\n'
                'Warning: D:/x/screens/a/qml/APage.qml:2:5: Detected width [Quick.layout-positioning]\n'
                'Warning: D:/x/libs/ui/B.qml:3:5: Other module [import]\n')
        self.assertEqual([(f.path, f.line, f.serious) for f in analysis.read_lint(lint, Path('D:/x/screens/a'))], [('qml/APage.qml', 2, True)])

    def test_layout_is_corrected_without_the_model(self):
        self.assertEqual(analysis.formatted(self.app, GOOD), GOOD)
        original, analysis.installed = analysis.installed, lambda *_: 'clang-format'
        self.addCleanup(setattr, analysis, 'installed', original)

        def layout(command, timeout):
            for path in command[2:]:
                Path(path).write_text('laid out\n', encoding='utf8')
            return 0, ''
        self.app.run = layout
        files = analysis.formatted(self.app, GOOD)
        self.assertEqual({p for p in files if files[p] != GOOD[p]}, {'src/AModel.hpp', 'src/AModel.cpp', 'tests/AModelTest.cpp'})
        self.app.run = lambda *_: (1, 'broken')
        self.assertEqual(analysis.formatted(self.app, GOOD), GOOD)

    def test_a_check_cannot_be_switched_off(self):
        builder = build_screens.ScreenBuilder(self.app, Replies(), self.status, self.status.local_items()[0])
        builder.files = dict(GOOD)
        self.assertIn('switch a check off', builder.take(answer({'src/AModel.cpp': 'int a = 1; // NOLINT\n'})))
        self.assertEqual(builder.files, GOOD)

    def test_without_clang_tidy_a_screen_is_built_as_before(self):
        self.assertIsNone(analysis.findings(self.app, 'A', GOOD))

    def correct(self, rounds, answers, breaks=''):
        """Runs the correction with prepared findings. Returns the note, the files and how often the model was asked."""
        engine, rounds = Replies(*answers), iter(rounds)
        builder = build_screens.ScreenBuilder(self.app, engine, self.status, self.status.local_items()[0])
        builder.files, builder.messages = dict(GOOD), [dict(role='system', content='s')]
        original, analysis.findings = analysis.findings, lambda *_: next(rounds)
        self.addCleanup(setattr, analysis, 'findings', original)
        self.app.compile = lambda name=None: (not breaks or breaks not in (self.dir / 'screens/a/src/AModel.cpp').read_text(encoding='utf8'), 'AModel.cpp:1:9: error: broken')
        return builder.correct(), builder.files, len(engine.seen)

    MISTAKE, STYLE = analysis.Finding('src/AModel.cpp', 1, 'bugprone-x', 'wrong'), analysis.Finding('src/AModel.cpp', 1, 'readability-x', 'ugly')
    CHANGED = {'src/AModel.cpp': GOOD['src/AModel.cpp'] + '// better\n'}

    def test_findings_are_corrected_and_checked_again(self):
        note, files, asked = self.correct([[self.MISTAKE, self.STYLE], []], [answer(self.CHANGED)])
        self.assertEqual((note, asked, 'better' in files['src/AModel.cpp']), ('', 1, True))
        self.assertEqual((self.status.of('a')['remarks'], self.status.of('a')['corrected']), (0, 2))

    def test_findings_get_two_tries(self):
        note, _, asked = self.correct([[self.MISTAKE, self.STYLE]] * 3, [answer(self.CHANGED)] * 3)
        self.assertEqual((note, asked), ('Static analysis: 2 findings are open, 1 of them possible mistakes', 2))

    def test_a_working_screen_is_kept_when_a_correction_breaks_it(self):
        bad = answer({'src/AModel.cpp': GOOD['src/AModel.cpp'] + 'broken\n'})
        note, files, _ = self.correct([[self.MISTAKE]], [bad] * 3, breaks='broken')
        self.assertIn('1 of them possible', note)
        self.assertEqual(files, GOOD)


class LongConversations(Work):
    def builder(self, *answers, used=0):
        engine = Replies(*answers)
        sent, ask = [], engine.ask
        engine.ask = lambda messages, *a, **k: (sent.append(len(messages)), ask(messages))[1]
        builder = build_screens.ScreenBuilder(self.app, engine, self.status, self.status.local_items()[0])
        builder.files, builder.used = dict(GOOD), used
        builder.messages = [dict(role='system', content='s'), dict(role='user', content='u'), dict(role='assistant', content='a')]
        return builder, sent

    def test_the_count_of_the_server_includes_the_reasoning(self):
        for used, messages in ((60000, 4), (110000, 2)):
            builder, sent = self.builder(answer(GOOD), used=used)
            builder.ask(builder.fixer, 'repair')
            self.assertEqual((sent, builder.used), ([messages], 2))

    def test_a_refused_length_starts_a_new_conversation_once(self):
        builder, sent = self.builder(TooLong('exceeds the context'), answer(GOOD))
        self.assertIn('AModel', builder.ask(builder.fixer, 'repair'))
        self.assertEqual(sent, [4, 2])
        builder, sent = self.builder(TooLong('exceeds the context'))
        with self.assertRaises(TooLong):
            builder.ask(builder.fixer, 'repair')
        self.assertEqual(sent, [4, 2])

    def test_messages_of_windows_do_not_hide_the_failure(self):
        noise = 'QWARN  : pages::A::test_a() OpenThemeData() failed for theme 0 (BUTTON). (The handle is invalid.)\n'
        text = self.app.shorten(noise * 300 + 'FAIL!  : pages::A::test_a() Uncaught exception: x is not defined\n' + noise, 'FAIL|QWARN')
        self.assertEqual(text, 'FAIL!  : pages::A::test_a() Uncaught exception: x is not defined')

    def test_a_failed_comparison_is_readable_and_stands_alone(self):
        text = self.app.shorten('A.cpp:9: Failure\nExpected equality of these values:\n  model.id()\n'
                                '    Which is: { 2-byte object <31-00>, 2-byte object <39-00> }\n'
                                '  "20"\n    Which is: { 2-byte object <32-00>, 2-byte object <30-00> }\n\n'
                                '[  FAILED  ] A.Sorts (0 ms)\n[ RUN      ] A.IsAModel\n'
                                'Trying to construct an instance of an invalid type, type id: 4097\n[       OK ] A.IsAModel (0 ms)\n',
                                r'Failure|Expected|[Ww]hich is|FAIL')
        self.assertIn('Which is: "19"', text)
        self.assertIn('Which is: "20"', text)
        self.assertNotIn('IsAModel', text)
        self.assertNotIn('invalid type', text)


class GoingOn(Work):
    def go(self, *results):
        results, waits, told, start = list(results), [], [], self.app.dir / 'plan/runs/start'
        start.parent.mkdir(parents=True, exist_ok=True)
        start.write_text('from an earlier time')

        def wait(seconds):
            self.assertFalse(start.exists())
            waits.append(seconds)
            if seconds == 20 and waits.count(20) == 2:
                start.write_text('')

        def work():
            result = results.pop(0)
            if isinstance(result, BaseException):
                raise result
            return result
        code = build_screens.keep_going(self.app, self.status, work, wait, told.append)
        self.assertFalse(start.exists())
        return code, waits, told

    def test_a_failure_starts_the_work_again(self):
        self.assertEqual(self.go(EngineError('gone'), ValueError('odd'), 0), (0, [60, 300], []))

    def test_a_failure_that_stays_is_shown_and_waits_for_a_start(self):
        code, waits, told = self.go(*[EngineError('gone')] * 5)
        self.assertEqual((code, waits, told), (build_screens.START_AGAIN, [*build_screens.PAUSES, 20, 20], ['gone']))
        self.assertEqual(self.status.state['now']['step'], 'gone')

    def test_updated_tools_and_a_stop_by_hand_are_not_failures(self):
        self.assertEqual(self.go(build_screens.START_AGAIN), (build_screens.START_AGAIN, [], []))
        self.assertEqual(self.go(KeyboardInterrupt()), (1, [], []))

    def test_an_end_without_success_is_shown(self):
        self.status.idle('Two screens failed')
        self.assertEqual(self.go(1), (build_screens.START_AGAIN, [20, 20], ['Two screens failed']))


class KeptGoing(Work):
    """The watcher beside the build."""
    PROGRAMS = [(1, rf'cmd /c ""{library.ROOT}\desktop-app\Start build without asking.bat" "'),
                (2, rf'"..\.venv\Scripts\python.exe" -u "{library.ROOT}\desktop-app\..\workflow\kit\build_screens.py" --yes'),
                (3, rf'python.exe {library.ROOT}\workflow\kit\save_to_git.py'), (4, r'python.exe C:\else\watch.py'),
                (5, r'python.exe -u "C:\Another\desktop-app\..\workflow\kit\build_screens.py" --yes')]

    def setUp(self):
        super().setUp()
        self.runs = self.app.dir / 'plan/runs'
        self.runs.mkdir(parents=True, exist_ok=True)
        self.item = next(i['id'] for g in keep_building.read(self.app.dir / 'plan/plan.json')['groups'] for i in g['items'] if i.get('builder') == 'local')
        self.state(dict(step='Writing the model'))
        self.did, self.told, self.time = [], [], (self.runs / 'state.json').stat().st_mtime
        self.keeper = keep_building.Keeper(self.app.dir, lambda: self.did.append('start'), lambda: self.PROGRAMS, self.did.append, self.told.append, lambda: self.time)
        self.keeper.running = lambda: False

    def state(self, now, **items):
        (self.runs / 'state.json').write_text(json.dumps(dict(now=now, items={k: dict(state=v) for k, v in items.items()})), encoding='utf8')

    def looks(self, count=2):
        return [self.keeper.look() for _ in range(count)][-1]

    def test_a_build_that_is_gone_starts_again_with_its_old_windows_closed(self):
        self.assertEqual(self.looks(1), '')
        self.assertIn('Started again (1 of 3)', self.looks(1))
        self.assertEqual(self.did, [1, 2, 'start'])

    def test_a_build_without_a_sign_of_life_is_ended(self):
        self.keeper.running = lambda: True
        self.assertEqual(self.looks(), '')
        self.time += keep_building.QUIET + 1
        self.assertIn('no sign of life', self.looks(1))
        self.assertEqual(self.did, [1, 2, 'start'])

    def test_a_build_that_waits_for_somebody_is_left_alone(self):
        self.keeper.running = lambda: True
        self.time += 9 * keep_building.QUIET
        for now in (dict(step='Two screens failed', idle=True), dict(step='The app is ready. Load the model in Strata Desktop now')):
            self.state(now)
            os.utime(self.runs / 'state.json', (0, 0))
            self.assertEqual((self.looks(), self.did), ('', []))

    def test_the_same_failure_is_not_started_for_ever(self):
        self.looks(12)
        self.assertEqual((self.did.count('start'), len(self.told)), (3, 1))
        self.keeper.states = lambda state: dict(a='built', b=None)   # One more task is finished, so this is a new failure.
        self.looks()
        self.assertEqual(self.did.count('start'), 4)

    def test_a_request_starts_it_after_the_limit(self):
        self.looks(12)
        (self.runs / 'start').write_text('')
        self.assertIn('Asked to start', self.looks(1))
        self.assertFalse((self.runs / 'start').exists())

    def test_a_stop_on_purpose_stays(self):
        (self.runs / 'stop').write_text('')
        self.keeper.running = lambda: True
        self.assertIn('as asked', self.looks(1))
        self.keeper.running = lambda: False
        self.assertEqual((self.looks(4), self.did), ('', [1, 2]))

    def test_a_stop_after_the_end_closes_the_windows_once(self):
        items = [i['id'] for g in self.keeper.plan['groups'] for i in g['items'] if i.get('builder') in ('local', 'docs')]
        self.state({}, **dict.fromkeys(items, 'built'))
        self.assertEqual((self.looks(), self.did), ('', []))
        (self.runs / 'stop').write_text('')
        self.assertIn('windows of the build were closed', self.looks(1))
        self.assertEqual((self.looks(3), self.did), ('', [1, 2]))

    def test_the_start_files_name_their_programs_with_the_full_path(self):
        for name in ('Build screens with local AI.bat', 'Watch the model think.bat'):
            for line in (library.ROOT / 'desktop-app' / name).read_text(encoding='utf8').splitlines():
                if '.py"' in line:
                    self.assertRegex(line.replace('%~dp0', str(library.ROOT) + '\\desktop-app\\'), keep_building.OURS)

    def test_finished_work_is_left_alone(self):
        items = [i['id'] for g in self.keeper.plan['groups'] for i in g['items'] if i.get('builder') in ('local', 'docs')]
        self.state({}, **dict.fromkeys(items, 'built'))
        self.assertEqual((self.looks(), self.did), ('', []))

    def test_the_lock_tells_whether_a_build_runs(self):
        keeper = keep_building.Keeper(self.app.dir, None)
        self.assertFalse(keeper.running())
        lock = build_screens.only_one(self.runs / 'lock')
        self.assertTrue(keeper.running())
        lock.close()

    def test_a_missing_model_is_waited_for(self):
        told, answers = [], [EngineError('none'), EngineError('none'), 'engine']

        def connect():
            answer = answers.pop(0)
            if isinstance(answer, Exception):
                raise answer
            return answer
        with unittest.mock.patch.object(build_screens.time, 'sleep'):
            self.assertEqual(build_screens.wait_for_model(self.status, connect, -1, told.append), 'engine')
        self.assertEqual(len(told), 1)


class Builds(Work):
    def test_parallel_jobs_follow_the_free_memory(self):
        self.assertEqual([build_screens.jobs(free, 16) for free in (21.0, 5.0, 1.0, None)], [16, 5, 1, 4])

    def test_a_screen_is_compiled_from_small_to_large(self):
        self.assertEqual(self.app.compile('A'), (True, ''))
        targets = [c.partition('--target ')[2] for c in self.calls if '--build' in c]
        self.assertEqual(targets, ['app_a_model_test', 'app_screen_a_qml_test', ''])
        self.assertTrue(all('--parallel' in c for c in self.calls if '--build' in c))
        self.assertIn('-DAPP_WERROR=ON', self.calls[0])
        self.calls.clear()
        self.failing = 'app_a_model_test'
        self.assertFalse(self.app.compile('A')[0])
        self.assertEqual(sum('--build' in c for c in self.calls), 1)

    def test_the_app_is_built_before_a_model_is_needed(self):
        tries = []

        def connect():
            tries.append(len(self.calls))
            if len(tries) < 3:
                raise EngineError('No local model is loaded.')
            return Replies()
        plan = self.status.plan['groups'][0]['items']
        plan.clear()
        self.assertEqual(build_screens.run(self.app, self.status, self.arguments(), connect), 0)
        self.assertTrue(any('ctest' in c for c in self.calls[:tries[0]]))
        self.assertEqual(len(tries), 3)


class Replies:
    """Stands in for the model. Returns the prepared answers in order, then the last one again."""
    model, context, context_known, notice = 'scripted', 131072, True, print
    PING = '=== FILE: src/PingModel.hpp ===\n#pragma once\n// ready\n=== END ==='

    def __init__(self, *answers, context=131072):
        self.answers, self.context, self.seen = list(answers) or [self.PING], context, []

    def ask(self, messages, *_, **__):
        self.seen.append(messages[-1]['content'])
        answer = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        if isinstance(answer, Exception):
            raise answer
        return answer, dict(read=1, wrote=1, seconds=1, speed=1)


class BeforeTheWork(Work):
    def test_preflight_wants_one_exact_file(self):
        self.assertEqual(build_screens.preflight(Replies()), '')
        self.assertIn('file format', build_screens.preflight(Replies('Sure, here is the file.')))
        self.assertIn('context', build_screens.preflight(Replies(context=40000)))
        self.assertEqual(build_screens.preflight(Replies(AnswerError('cut off'), Replies.PING)), '')

    def test_causes_are_told_apart(self):
        for text, cause in (('The build failed:\nx', 'compile'), ('The tests failed:\nx', 'tests'), ('The safety filter refused this code:\nx', 'filter'),
                            ('Your change removed tests. There', 'weakened'), ('There are only 2 test cases', 'weakened'), ('No file was found in your answer.', 'format'),
                            ('The model did not write all files: x', 'format'), ('The model started to repeat itself. This happened three times in a row.', 'answer')):
            self.assertEqual(build_screens.cause(text), cause, text)

    def outcomes(self, *results):
        """Runs the queue with prepared results per screen. Returns the screens that were started."""
        started, results = [], list(results)

        def build(builder):
            started.append(builder.id)
            result = results.pop(0)
            if result:
                raise build_screens.Stuck(result)
            builder.status.finish(builder.id)
        original, build_screens.ScreenBuilder.build = build_screens.ScreenBuilder.build, build
        self.addCleanup(setattr, build_screens.ScreenBuilder, 'build', original)
        code = build_screens.run(self.app, self.status, self.arguments(), Replies)
        return started, code

    def test_two_equal_failures_stop_the_run(self):
        self.assertEqual(self.outcomes('No file was found in your answer.', 'No file was found in your answer.', ''), (['a', 'b'], 1))
        self.assertIn('same reason', self.status.state['now']['step'])

    def test_updated_tools_are_used_from_the_next_screen_on(self):
        versions = iter(['old', 'old', 'new'])
        original, build_screens.tools = build_screens.tools, lambda: next(versions)
        self.addCleanup(setattr, build_screens, 'tools', original)
        self.assertEqual(self.outcomes('', ''), (['a'], build_screens.START_AGAIN))
        self.assertEqual(self.ids_waiting(), ['b', 'c'])

    def test_a_task_that_somebody_else_took_is_left_out(self):
        path = self.dir / 'plan/plan.json'
        path.write_text(path.read_text(encoding='utf8').replace('"local"', '"claude"', 1), encoding='utf8')
        self.assertEqual(self.outcomes('', ''), (['b', 'c'], 0))

    def ids_waiting(self):
        return [i['id'] for i in Status(self.dir).waiting()]

    def test_different_failures_and_a_success_do_not_stop_the_run(self):
        first, second = ('The build failed:\na.cpp:1:1: error: ' + x for x in ('one', 'two'))
        self.assertEqual(self.outcomes(first, second, first, '', first, second)[0], ['a', 'b', 'c', 'a', 'b', 'c'])
        self.assertEqual(self.ids_waiting(), [])


class Learning(Work):
    ERROR = 'The build failed:\nscreens/a/src/AModel.cpp:32:75: error: no member named count\n  32 | x.count'

    def lessons(self):
        return build_screens.Lessons(self.dir / 'plan/runs/lessons.json')

    def test_a_solved_problem_becomes_a_lesson(self):
        lessons = self.lessons()
        lessons.add('A', self.ERROR, {'src/AModel.cpp': 'a\nx.count();\n'}, {'src/AModel.cpp': 'a\nx.size();\n'})
        text = self.lessons().text()
        self.assertIn('AModel.cpp: error: no member named count', text)
        self.assertNotIn('screens/a', text)
        self.assertIn('- x.count();', text)
        self.assertIn('+ x.size();', text)

    def test_equal_problems_are_one_lesson_and_the_list_stays_short(self):
        lessons = self.lessons()
        for n in range(10):
            lessons.add('A', f'The build failed:\nAModel.cpp:{n}:1: error: problem {n}', {}, {'src/AModel.cpp': f'fix {n}'})
        lessons.add('B', 'The build failed:\nBModel.cpp:7:1: error: problem 9', {}, {'src/BModel.cpp': 'better fix'})
        text = lessons.text()
        self.assertEqual(text.count('Solved in'), 8)
        self.assertEqual(text.count('problem 9'), 1)
        self.assertLess(text.index('better fix'), text.index('fix 8'))

    PAGE = 'The tests failed:\n11/12 Test #11: documents_page ...................***Failed    {} sec\n'

    def test_the_duration_does_not_make_a_failure_new(self):
        first, second = self.PAGE.format('0.42'), self.PAGE.format('0.39')
        self.assertEqual(build_screens.signature(first), build_screens.signature(second))
        self.assertFalse(build_screens.solved(first, second))
        fail = '[  FAILED  ] ModelTest.Counts ({} ms)\n'
        self.assertFalse(build_screens.solved('The tests failed:\n' + fail.format(3), 'The tests failed:\n' + fail.format(5)))

    def test_only_a_test_that_passes_is_solved(self):
        fail = 'FAIL!  : pages::DocumentsPage::{}() Compared values are not the same\n'
        first = self.PAGE.format('0.4') + fail.format('test_a')
        self.assertTrue(build_screens.solved(first, ''))
        self.assertTrue(build_screens.solved(first, self.PAGE.format('0.4') + fail.format('test_b')))
        self.assertFalse(build_screens.solved(first, self.PAGE.format('0.4') + fail.format('test_a').replace('same', 'equal')))
        self.assertFalse(build_screens.solved(first, self.PAGE.format('0.4')))   # It crashed before it could say more.
        self.assertFalse(build_screens.solved(first, 'The build failed:\na.cpp:1:1: error: x'))

    def test_a_compiler_error_is_solved_when_it_is_gone(self):
        both = 'The build failed:\na.cpp:1:1: error: one\na.cpp:9:1: error: two'
        self.assertFalse(build_screens.solved(self.ERROR, 'The build failed:\na.cpp:1:1: error: x\n' + self.ERROR.splitlines()[1]))
        self.assertTrue(build_screens.solved(self.ERROR, both))
        self.assertTrue(build_screens.solved(self.ERROR, self.PAGE.format(1)))

    def test_a_failure_without_a_cause_teaches_nothing(self):
        lessons = self.lessons()
        lessons.add('A', self.PAGE.format('0.4'), {}, {'qml/APage.qml': 'x'})
        self.assertEqual(lessons.items, [])
        path = self.dir / 'plan/runs/lessons.json'
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps([dict(screen='A', problem='11/12 Test #11: documents_page ...................***Failed 0.42 sec', changed=['+ x'])]), encoding='utf8')
        self.assertEqual(self.lessons().items, [])

    def test_a_broken_file_starts_empty(self):
        path = self.dir / 'plan/runs/lessons.json'
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text('{oops', encoding='utf8')
        self.assertEqual(self.lessons().text(), '')

    def test_acceptance_messages_name_the_real_difference(self):
        text = 'The tests failed:\n/x/AcceptanceTest.cpp:104: Failure\nFailed\nNotesModel, check 2: total is "8" but must be "8 notes"'
        self.assertEqual(build_screens.signature(text), 'NotesModel, check 2: total is "8" but must be "8 notes"')

    def test_a_repair_teaches_the_next_screen(self):
        broken = {**GOOD, 'src/AModel.cpp': 'int a = broken;\n'}
        engine = Replies(answer(broken), answer({'src/AModel.cpp': GOOD['src/AModel.cpp']}))
        builder = build_screens.ScreenBuilder(self.app, engine, self.status, self.status.local_items()[0])
        self.app.compile = lambda name=None: ('broken' not in (self.dir / 'screens/a/src/AModel.cpp').read_text(encoding='utf8'), 'AModel.cpp:1:9: error: broken')
        builder.write_first_version = lambda: builder.files.update(broken)
        builder.messages = [dict(role='system', content='s')]
        engine.answers.pop(0)
        builder.write_first_version()
        builder.repair(2)
        later = build_screens.ScreenBuilder(self.app, engine, self.status, self.status.local_items()[1])
        self.assertIn('error: broken', later.opening(later.builder))
        self.assertIn('+ int a = 1;', later.opening(later.builder))


    def test_a_lesson_shows_the_file_with_the_mistake(self):
        lessons = self.lessons()
        lessons.add('A', self.ERROR, {'src/AModel.cpp': 'x.count();\n', 'tests/AModelTest.cpp': 'old\n' * 9},
                    {'src/AModel.cpp': 'x.size();\n', 'tests/AModelTest.cpp': 'new\n' * 9})
        self.assertIn('+ x.size();', lessons.text())
        self.assertNotIn('new', lessons.text())

    def test_a_detour_is_not_a_lesson(self):
        """The first repair only removes tests. The lesson belongs to the second one, which solves the error."""
        broken = {**GOOD, 'src/AModel.cpp': 'int a = broken;\n'}
        fewer = {'tests/AModelTest.cpp': 'TEST(A, B) { EXPECT_EQ(a, 1); }\n'}
        engine = Replies(answer(fewer), answer({p: GOOD[p] for p in ('src/AModel.cpp', 'tests/AModelTest.cpp')}))
        builder = build_screens.ScreenBuilder(self.app, engine, self.status, self.status.local_items()[0])
        self.app.compile = lambda name=None: ('broken' not in (self.dir / 'screens/a/src/AModel.cpp').read_text(encoding='utf8'), 'AModel.cpp:1:9: error: broken')
        builder.files, builder.messages = dict(broken), [dict(role='system', content='s')]
        builder.repair(3)
        items = self.lessons().items
        self.assertEqual([(x['problem'], x['changed'][0]) for x in items], [('AModel.cpp: error: broken', '- int a = broken;')])


class Wishes(Work):
    def setUp(self):
        super().setUp()
        self.app.write('A', GOOD)
        self.status.start('a')
        self.status.finish('a')
        for theme in ('light', 'dark'):
            (self.dir / 'plan/runs/a').mkdir(parents=True, exist_ok=True)
            (self.dir / f'plan/runs/a/{theme}.png').write_bytes(theme.encode())
        self.app.picture = lambda screen, target, dark: bool(target.parent.mkdir(parents=True, exist_ok=True) or target.write_bytes(b'new'))
        self.item = self.status.local_items()[0]

    def files(self):
        return {p.relative_to(self.dir).as_posix(): p.read_bytes() for p in (self.dir / 'screens').rglob('*') if p.is_file()}

    def test_accepting_marks_the_screen_as_done_and_keeps_its_pictures(self):
        self.status.accept('a')
        plan = json.loads((self.dir / 'plan/plan.json').read_text(encoding='utf8'))
        self.assertEqual(plan['groups'][0]['items'][0]['done'], True)
        self.assertIn('"done":true', (self.dir / 'plan/plan.js').read_text(encoding='utf8'))
        self.assertEqual((self.dir / 'plan/pictures/a-dark.png').read_bytes(), b'dark')
        self.assertEqual([i['id'] for i in Status(self.dir).waiting()], ['b', 'c'])

    def test_a_wish_reaches_the_model_unchanged(self):
        engine = Replies(answer({'qml/APage.qml': 'Item { width: 2 }\n'}))
        wish = 'Größer, "bitte"\nund ruhig'
        self.assertTrue(build_screens.ScreenBuilder(self.app, engine, self.status, self.item).change(wish))
        self.assertIn(wish, engine.seen[0])
        self.assertIn('int a = 1;', engine.seen[0])
        self.assertIn(b'width: 2', self.files()['screens/a/qml/APage.qml'])
        self.assertEqual((self.dir / 'plan/runs/a/light.png').read_bytes(), b'new')

    def test_a_change_keeps_the_old_screen_when_it_fails(self):
        before = self.files()
        for wrong in ({'qml/APage.qml': 'import QtNetwork\nItem {}\n'}, {'tests/AModelTest.cpp': 'TEST(A, B) { EXPECT_EQ(a, 1); }\n'}):
            builder = build_screens.ScreenBuilder(self.app, Replies(answer(wrong)), self.status, self.item)
            self.assertFalse(builder.change('Make it blue'))
            self.assertEqual(self.files(), before)
        self.assertEqual(self.status.of('a')['state'], 'built')
        self.assertEqual((self.dir / 'plan/runs/a/light.png').read_bytes(), b'light')

    def test_a_change_that_was_cut_off_is_taken_back_at_the_next_start(self):
        before = self.files()
        builder = build_screens.ScreenBuilder(self.app, Replies(answer({'qml/APage.qml': 'Item { width: 9 }\n'})), self.status, self.item)
        class PowerCut(BaseException):
            pass
        def cut(*_):
            raise PowerCut
        self.app.compile = builder.restore = cut                      # the PC stops while it compiles, so nothing after that runs
        with self.assertRaises(PowerCut):
            builder.change('Wider')
        self.assertNotEqual(self.files(), before)
        build_screens.recover(self.app, self.status)
        self.assertEqual(self.files(), before)
        self.app.write('A', {**GOOD, 'qml/APage.qml': 'Item { width: 7 }\n'})
        build_screens.recover(self.app, self.status)                  # and only once
        self.assertNotEqual(self.files(), before)

    def test_a_changed_screen_that_was_accepted_gets_new_pictures(self):
        self.status.accept('a')
        builder = build_screens.ScreenBuilder(self.app, Replies(answer({'qml/APage.qml': 'Item { width: 3 }\n'})), self.status, self.status.item('a'))
        self.assertTrue(builder.change('Wider'))
        self.assertEqual((self.dir / 'plan/pictures/a-light.png').read_bytes(), b'new')

    def test_a_repair_for_github_is_told_apart_from_a_wish(self):
        engine = Replies(answer({'qml/APage.qml': 'Item { width: 4 }\n'}))
        builder = build_screens.ScreenBuilder(self.app, engine, self.status, self.item)
        builder.correct = lambda: ''
        self.assertTrue(builder.change('OUTPUT OF GITHUB', 'Test coverage'))
        self.assertIn('OUTPUT OF GITHUB', engine.seen[0])
        self.assertNotIn('The person who uses the app', engine.seen[0])
        self.assertEqual(self.status.of('a')['repair'], 'Test coverage')

    def test_a_repair_that_changes_nothing_or_leaves_findings_does_not_count(self):
        before = self.files()
        for text, left in ((GOOD['qml/APage.qml'], ''), ('Item { width: 5 }\n', '1 finding is open')):
            builder = build_screens.ScreenBuilder(self.app, Replies(answer({'qml/APage.qml': text})), self.status, self.item)
            builder.correct = lambda left=left: left
            self.assertFalse(builder.change('x', 'Static analysis'))
            self.assertEqual(self.files(), before)


class Summary(Work):
    def test_the_digest_is_short_and_complete(self):
        items = [dict(id=f's{n}', name=f'S{n}', title=f'Screen {n}', builder='local') for n in range(7)]
        records = {i['id']: dict(state='stuck', cause='compile', attempt=2, repairs=8, started=0, ended=1800, wrote=9000, problem='line\n' * 60) for i in items}
        records['s0'] = dict(state='built', attempt=1, repairs=1, started=0, ended=600, wrote=5000, tests=9, faults=5, noticed=4, note='Open review points: 1')
        state = dict(items=records, engine=dict(model='Qwen', context=131072), speed=27.4, now=dict(step='Done'))
        text = build_screens.digest(dict(groups=[dict(items=items)]), state, 'lesson\n' * 90)
        self.assertLessEqual(len(text.splitlines()), 120)
        for n in range(7):
            self.assertIn(f'Screen {n}', text)
        self.assertEqual(text.count('compile'), 6)
        self.assertIn('30 min', text)
        self.assertIn('4 of 5', text)
        self.assertIn('attempts: 2', text)


class Progress(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        root = Path(self.folder.name)
        (root / 'plan').mkdir()
        items = [dict(id=i, title=i, builder=b, done=d) for i, b, d in (('a', 'local', True), ('b', 'local', False), ('c', 'local', False), ('d', 'later', False))]
        (root / 'plan/plan.json').write_text(json.dumps(dict(groups=[dict(title='G', result='', items=items)])), encoding='utf8')
        self.root, self.status = root, Status(root)

    def ids(self, **options):
        return [i['id'] for i in Status(self.root).waiting(**options)]

    def test_skips_finished_and_set_aside_screens_after_a_restart(self):
        self.assertEqual(self.ids(), ['b', 'c'])
        self.status.start('b')
        self.status.finish('b')
        self.status.start('c')
        self.status.stuck('c', 'reason')
        self.assertEqual(self.ids(), ['c'])
        self.status.note('c', second=True)
        self.assertEqual(self.ids(), [])
        self.assertEqual(self.ids(retry=True), ['c'])

    def test_a_second_chance_comes_after_the_others(self):
        self.status.start('b')
        self.status.stuck('b', 'reason')
        self.assertEqual(self.ids(), ['c', 'b'])

    def test_an_interrupted_screen_starts_again(self):
        self.status.start('b')
        self.status.interrupted('b')
        self.assertEqual(self.ids(), ['b', 'c'])

    def test_the_bar_counts_finished_screens_and_the_current_step(self):
        self.assertEqual(self.status.overall(), dict(total=2, built=0, aside=0, percent=0))
        self.status.start('b')
        self.status.step('b', 'Testing')
        self.assertEqual(self.status.overall()['percent'], 25)
        self.status.finish('b')
        self.assertEqual(self.status.overall(), dict(total=2, built=1, aside=0, percent=50))

    def test_the_live_window_gets_every_piece_once_and_no_control_codes(self):
        path = self.root / 'plan/runs/live.txt'
        live = Live(path)
        live.add('thought', 'caf\u00e9 \x1b[2J')
        first, place = watch.follow(path, 0)
        live.add('said', 'code')
        live.add('end', '')
        rest, place = watch.follow(path, place)
        self.assertEqual(first + rest, f'{THOUGHT}caf\u00e9 [2J{SAID}code')
        self.assertEqual(watch.follow(path, place), ('', place))
        Live(path)                                                 # a new run starts a new file
        self.assertEqual(watch.follow(path, place), ('', 0))

    def test_the_live_headline_names_task_speed_and_progress(self):
        self.status.start('b')
        self.status.step('b', 'Compiling')
        self.status.state['speed'] = 31.4
        headline, title = watch.summary(self.status.state, self.status.plan)
        for words in ('b: Compiling', 'OK', '18%', '0 of 2 tasks finished', '31 tokens/s'):
            self.assertIn(words, headline)
        self.assertNotIn('\n', title)
        self.status.idle('Finished')
        self.assertIn('NOT RUNNING', watch.summary(self.status.state, self.status.plan)[0])

    def test_compiler_output_cannot_break_out_of_the_page(self):
        self.status.start('b')
        self.status.stuck('b', '</script><script>alert(1)</script>')
        self.assertNotIn('</script>', (self.root / 'plan/runs/status.js').read_text(encoding='utf8'))


if __name__ == '__main__':
    unittest.main()
