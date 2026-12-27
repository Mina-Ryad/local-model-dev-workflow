"""Offline tests for saving finished tasks. Git works on small repositories in a temporary folder."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'kit'))
import save_to_git as save                                       # noqa: E402

SECRET_TEXT = 'Led the invented motion project for Example Robotics during 2019'


class Saving(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root, self.remote = Path(folder.name) / 'work', Path(folder.name) / 'remote.git'
        self.root.mkdir()
        self.git = save.Git(self.root)
        self.git('init', '-q', '-b', 'main')
        self.git('init', '-q', '--bare', str(self.remote))
        for name, value in (('user.name', 'T'), ('user.email', 't@example.com'), ('core.autocrlf', 'false')):
            self.git('config', name, value)
        self.items = [dict(id='home', title='Home', does='Start', builder='claude', screen=True, done=True),
                      dict(id='notes', title='Notes', does='Compares', builder='local', screen=True), dict(id='settings', title='Settings', does='Theme', builder='local', screen=True)]
        self.put('desktop-app/plan/plan.json', json.dumps(dict(groups=[dict(items=self.items)])))
        self.put('desktop-app/screens/CMakeLists.txt', '# list\nadd_subdirectory(home)\n')
        self.put('.gitignore', 'private/\ndesktop-app/plan/runs/\n')
        self.put('private/facts.json', json.dumps(dict(a=[SECRET_TEXT], phone='+49 170 1234567')))
        self.git('add', '--', 'desktop-app', '.gitignore')
        self.git('commit', '-q', '-m', 'start')
        self.git('remote', 'add', 'origin', str(self.remote))
        self.git('push', '-q', 'origin', 'main')
        self.git('checkout', '-q', '-b', 'development')
        # Git swaps the address when it connects, so the check still sees the real one.
        self.git('remote', 'set-url', 'origin', f'https://github.com/{save.REPOSITORY}.git')
        real = save.Git.__call__

        def call(git, *a, **k):
            return real(git, '-c', f'url.{self.remote}.insteadOf=https://github.com/{save.REPOSITORY}.git', *a, **k) if a[0] == 'push' else real(git, *a, **k)
        save.Git.__call__ = call
        self.addCleanup(setattr, save.Git, '__call__', real)
        self.said, self.public = [], 'private'
        self.told = dict(summary='Add the Notes screen.', why='It was missing.', changes=['`NotesModel` compares.'])

    def put(self, path, text):
        (self.root / path).parent.mkdir(parents=True, exist_ok=True)
        (self.root / path).write_text(text, encoding='utf8', newline='\n')

    def finish(self, text='class NotesModel {};\n'):
        """Notes is finished, and the next screen is already in work."""
        self.put('desktop-app/screens/notes/src/NotesModel.hpp', text)
        self.put('desktop-app/screens/settings/src/SettingsModel.hpp', 'half')
        self.put('desktop-app/screens/CMakeLists.txt', '# list\nadd_subdirectory(home)\nadd_subdirectory(notes)\nadd_subdirectory(settings)\n')
        self.put('desktop-app/plan/runs/state.json', json.dumps(dict(items=dict(notes=dict(state='built', ended=5, tests=8, checks=30, faults=5, noticed=5), settings=dict(state='working')))))

    def look(self):
        return save.Saver(self.root, self.said.append, lambda *_: self.told, lambda: self.public).look()

    def test_a_finished_screen_is_committed_alone_with_details_and_pushed_once(self):
        self.finish()
        self.assertEqual(self.look(), '')
        self.assertEqual(self.git('show', '--name-only', '--format=').split(), ['desktop-app/screens/CMakeLists.txt', 'desktop-app/screens/notes/src/NotesModel.hpp'])
        self.assertNotIn('settings', self.git('show', 'HEAD:desktop-app/screens/CMakeLists.txt'))
        self.assertIn('settings', (self.root / 'desktop-app/screens/CMakeLists.txt').read_text(encoding='utf8'))
        text = self.git('log', '-1', '--format=%B')
        for words in ('feat(screens): Add the Notes screen\n\nIt was missing.', 'Changes:\n- `NotesModel` compares.', '8 test cases and 30', '5 of 5 deliberate', 'NotesModel.hpp (+1 -0)'):
            self.assertIn(' '.join(words.split()), ' '.join(text.split()))
        self.assertLessEqual(max(map(len, text.splitlines())), 80)
        self.assertEqual(self.git('--git-dir', str(self.remote), 'rev-parse', 'development'), self.git('rev-parse', 'HEAD'))
        head = self.git('rev-parse', 'HEAD')
        self.assertEqual((self.look(), self.git('rev-parse', 'HEAD')), ('', head))

    def test_a_finished_service_is_committed_without_the_next_one(self):
        listing = 'app_add_library(domain\n    SOURCES\n        src/Pipeline.cpp\n    LINKS Qt6::Core\n)\napp_add_test(domain\n    SOURCES\n        tests/PipelineTest.cpp\n    LINKS X\n)\n'
        path = 'desktop-app/libs/domain/CMakeLists.txt'
        self.items += [dict(id=i, name=i.title(), title=f'Rule {i}', does='x', builder='service') for i in ('score', 'size')]
        self.put('desktop-app/plan/plan.json', json.dumps(dict(groups=[dict(items=self.items)])))
        self.put(path, listing)
        self.git('add', '--', 'desktop-app')
        self.git('commit', '-q', '-m', 'service files')
        for name in ('Score', 'Size'):
            self.put(f'desktop-app/libs/domain/src/{name}.cpp', 'int a;\n')
            listing = save.listed(listing, name, 'domain', [f'src/{name}.cpp'], True)
        self.put(path, listing)
        self.put('desktop-app/plan/runs/state.json', json.dumps(dict(items=dict(
            score=dict(state='built', ended=5, tests=8, checks=30, remarks=0, serious=0, files=['libs/domain/src/Score.cpp']), size=dict(state='working')))))
        self.told = None
        self.assertEqual(self.look(), '')
        self.assertEqual(self.git('show', '--name-only', '--format=').split(), [path, 'desktop-app/libs/domain/src/Score.cpp'])
        saved = self.git('show', f'HEAD:{path}')
        self.assertIn('        include/app/domain/Score.hpp\n        src/Pipeline.cpp\n        src/Score.cpp\n', saved)
        self.assertNotIn('Size', saved)
        text = self.git('log', '-1', '--format=%B')
        for words in ('feat(domain): Add Rule score', 'for this service', 'hidden ones match', 'clang-tidy: 0'):
            self.assertIn(words, ' '.join(text.split()))

        # A second check that only added tests is a commit of its own, with the new file in the list.
        self.put('desktop-app/libs/domain/tests/ScoreSpecTest.cpp', 'int b;\n')
        self.put('desktop-app/plan/runs/state.json', json.dumps(dict(items=dict(
            score=dict(state='built', ended=5, changed=9, rechecked='tests', specified=12, contradicted=0, files=['libs/domain/src/Score.cpp', 'libs/domain/tests/ScoreSpecTest.cpp']),
            size=dict(state='working')))))
        self.assertEqual(self.look(), '')
        self.assertEqual(self.git('show', '--name-only', '--format=').split(), [path, 'desktop-app/libs/domain/tests/ScoreSpecTest.cpp'])
        self.assertNotIn('Size', self.git('show', f'HEAD:{path}'))
        text = self.git('log', '-1', '--format=%B')
        for words in ('test(domain): Test Rule score again', '12 tests were written from the specification'):
            self.assertIn(words, ' '.join(text.split()))

    def test_a_repair_is_saved_as_a_fix_also_for_a_screen_that_claude_built(self):
        self.finish()
        self.look()
        self.put('desktop-app/screens/home/src/HomeModel.hpp', 'class HomeModel {};\n')
        state = json.loads((self.root / 'desktop-app/plan/runs/state.json').read_text(encoding='utf8'))
        state['items']['home'] = dict(changed=9, repair='Test coverage')
        self.put('desktop-app/plan/runs/state.json', json.dumps(state))
        self.told = None
        self.assertEqual(self.look(), '')
        self.assertEqual(self.git('show', '--name-only', '--format=').split(), ['desktop-app/screens/home/src/HomeModel.hpp'])
        self.assertIn('fix(screens): Repair Home for GitHub\n\nRepair Home for GitHub: GitHub reported: Test coverage.', self.git('log', '-1', '--format=%B'))
        head = self.git('rev-parse', 'HEAD')
        self.assertEqual((self.look(), self.git('rev-parse', 'HEAD')), ('', head))

    def test_the_documentation_page_follows_and_its_failure_stops_nothing(self):
        self.put('desktop-app/docs/make_page.py', "open('made', 'a').write('x')\n")
        self.finish()
        self.assertEqual((self.look(), self.look()), ('', ''))
        self.assertEqual((self.root / 'desktop-app/made').read_text(encoding='utf8'), 'x')
        self.put('desktop-app/docs/make_page.py', "raise SystemExit('Doxygen stopped')\n")
        self.finish('class NotesModel { int a; };\n')
        (self.root / 'desktop-app/plan/runs/git.json').unlink()
        self.assertEqual(self.look(), '')
        self.assertIn('The documentation page was not renewed: Doxygen stopped', self.said)

    def test_private_data_is_never_committed_and_not_shown(self):
        for text in (f'// {SECRET_TEXT}\n', '// call 0170 / 123 45 67\n', '// someone@' + 'realmail.com\n', 'pass' + 'word = "hunter2hunter2"\n'):
            self.finish(text)
            head, problem = self.git('rev-parse', 'HEAD'), self.look()
            self.assertIn('NotesModel.hpp', problem)
            self.assertNotIn(text[3:].strip(), problem)
            self.assertEqual((self.git('rev-parse', 'HEAD'), self.git('diff', '--cached', '--name-only')), (head, ''))

    def test_a_missing_private_folder_stops_it(self):
        self.finish()
        (self.root / 'private/facts.json').unlink()
        (self.root / 'private').rmdir()
        self.assertIn('was not found', self.look())

    def test_words_that_the_owner_listed_stay_out(self):
        self.put('private/words.txt', 'Example Robotics\n\nC\n')
        head = self.git('rev-parse', 'HEAD')
        self.finish('// built at example robotics\n')
        problem = self.look()
        self.assertIn('words.txt', problem)
        self.assertNotIn('robotics', problem.lower())
        self.assertEqual(self.git('rev-parse', 'HEAD'), head)
        self.finish('// C code of Example Roboticsson\n')
        self.assertEqual(self.look(), '')

    def test_a_public_repository_or_another_branch_stops_it(self):
        self.finish()
        self.public = 'public'
        self.assertIn('public', self.look())
        self.assertEqual(self.git('--git-dir', str(self.remote), 'branch', '--format=%(refname:short)').split(), ['main'])
        self.git('checkout', '-q', '-b', 'other')
        self.assertIn('branch', self.look())

    def test_work_that_someone_staged_is_left_alone(self):
        self.finish()
        self.put('desktop-app/a.md', 'mine')
        self.git('add', '--', 'desktop-app/a.md')
        self.assertIn('staged', self.look())
        self.assertEqual(self.git('diff', '--cached', '--name-only').strip(), 'desktop-app/a.md')

    def test_a_message_without_the_model_is_still_detailed(self):
        self.told = None
        self.finish()
        self.look()
        self.assertIn('feat(screens): Add Notes\n\nNotes: Compares.\n\nChanges:\n- desktop-app/screens/', self.git('log', '-1', '--format=%B'))

    def test_statements_about_unknown_classes_are_left_out(self):
        class Fake:
            context = 100000

            def ask(self, *_):
                return json.dumps(dict(summary='Add it', why='For `TaskEngine`.', changes=['`NotesModel` compares.', '`TaskEngine` runs.'])), {}
        self.assertEqual(save.described(self.items[1], '+class NotesModel', Fake), dict(summary='Add it', why='', changes=['`NotesModel` compares.']))


if __name__ == '__main__':
    unittest.main()
