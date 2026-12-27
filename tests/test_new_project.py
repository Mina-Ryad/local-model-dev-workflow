"""Offline tests: a project made from the template is complete, and its own tests pass."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import new_project                                               # noqa: E402

VALUES = {'__APP_NAME__': 'MealPlan', '__OWNER__': 'Alex Example', '__GITHUB_REPOSITORY__': 'example/MealPlan', '__APP_PURPOSE__': 'Plans meals for a week.'}


class NewProject(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.target = Path(folder.name) / 'MealPlan'

    def test_no_placeholder_is_left(self):
        new_project.create(VALUES, self.target)
        left = [p.relative_to(self.target).as_posix() for p in self.target.rglob('*') if p.is_file() and p.relative_to(self.target).parts[0] != 'workflow'
                and any(mark.encode() in p.read_bytes() for mark in VALUES)]
        self.assertEqual(left, [])
        self.assertEqual(json.loads((self.target / 'desktop-app/plan/project.json').read_text(encoding='utf8'))['repository'], 'example/MealPlan')

    def test_the_tests_of_the_new_project_pass(self):
        new_project.create(VALUES, self.target)
        running = {p.name: subprocess.Popen([sys.executable, '-B', str(p)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
                   for p in (self.target / 'workflow/tests').glob('test_*.py')}
        self.assertGreater(len(running), 5)
        for name, program in running.items():
            output, _ = program.communicate(timeout=300)
            self.assertEqual(program.returncode, 0, f'{name}\n{output[-3000:]}')

    def test_wrong_values_and_existing_folders_are_refused(self):
        for mark, value in (('__APP_NAME__', 'My App'), ('__APP_NAME__', '1App'), ('__GITHUB_REPOSITORY__', 'MealPlan'), ('__APP_PURPOSE__', 'Says "hi"'), ('__OWNER__', ' ')):
            with self.assertRaises(ValueError):
                new_project.create({**VALUES, mark: value}, self.target)
            self.assertFalse(self.target.exists())
        self.target.mkdir()
        with self.assertRaises(ValueError):
            new_project.create(VALUES, self.target)

    def test_nothing_is_created_while_git_does_not_know_the_author(self):
        with unittest.mock.patch.object(new_project, 'git_knows_the_author', return_value=False):
            self.assertEqual(new_project.main(['MealPlan', '--owner', 'Alex', '--repository', 'example/MealPlan', '--purpose', 'Plans meals.', '--into', str(self.target.parent)]), 1)
        self.assertFalse(self.target.exists())
        without = {'GIT_CONFIG_GLOBAL': os.devnull, 'GIT_CONFIG_NOSYSTEM': '1', 'GIT_CONFIG_COUNT': '1', 'GIT_CONFIG_KEY_0': 'user.useConfigOnly', 'GIT_CONFIG_VALUE_0': 'true'}
        kept = {k: v for k, v in os.environ.items() if not k.startswith('GIT_') and k != 'EMAIL'}
        with unittest.mock.patch.dict('os.environ', {**kept, **without}, clear=True):
            self.assertFalse(new_project.git_knows_the_author())

    def test_the_first_commit_holds_no_private_file(self):
        new_project.create(VALUES, self.target)
        (self.target / 'private/words.txt').write_text('Secret Name', encoding='utf8')
        names = {'GIT_AUTHOR_NAME': 'T', 'GIT_AUTHOR_EMAIL': 't@example.com', 'GIT_COMMITTER_NAME': 'T', 'GIT_COMMITTER_EMAIL': 't@example.com'}
        with unittest.mock.patch.dict('os.environ', names):
            self.assertTrue(new_project.first_commit(self.target, 'MealPlan', 'example/MealPlan'))
        files = subprocess.run(['git', 'ls-files'], cwd=self.target, capture_output=True, text=True, check=True).stdout.split('\n')
        self.assertIn('desktop-app/plan/project.json', files)
        self.assertIn('workflow/kit/build_screens.py', files)
        self.assertEqual([f for f in files if f.startswith('private')], [])


if __name__ == '__main__':
    unittest.main()
