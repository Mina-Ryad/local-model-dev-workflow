"""Offline tests for accepting a version. Git works on small repositories in a temporary folder."""
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'kit'))
import accept                                                    # noqa: E402
from save_to_git import Git                                      # noqa: E402

GREEN = dict.fromkeys(accept.CHECKS, 'success')


class Accepting(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root, self.remote = Path(folder.name) / 'work', Path(folder.name) / 'remote.git'
        self.root.mkdir()
        self.git = Git(self.root)
        self.git('init', '-q', '-b', 'main')
        self.git('init', '-q', '--bare', str(self.remote))
        for name, value in (('user.name', 'T'), ('user.email', 't@example.com'), ('commit.gpgsign', 'false'), ('tag.gpgsign', 'false')):
            self.git('config', name, value)
        self.git('remote', 'add', 'origin', str(self.remote))
        self.commit('start')
        self.git('push', '-q', 'origin', 'main')
        self.git('checkout', '-q', '-b', 'development')
        self.new = self.commit('feat: Add one')
        self.git('push', '-q', 'origin', 'development')
        self.old = self.git('rev-parse', 'main').strip()
        self.said, self.results = [], [GREEN]

    def commit(self, title):
        self.git('commit', '-q', '--allow-empty', '-m', title)
        return self.git('rev-parse', 'HEAD').strip()

    def there(self, name):
        return self.git('--git-dir', str(self.remote), 'rev-parse', '--verify', '--quiet', name + '^{commit}').strip()

    def run_with(self, *answers):
        answers, results = iter(answers), iter(self.results)
        last = [None]

        def look(_, commit):
            self.assertEqual(commit, self.git('rev-parse', 'origin/development').strip())
            last[0] = next(results, last[0])
            return last[0]
        accept.Acceptance(self.git, lambda text: self.said.append(text) or next(answers), self.said.append, look, lambda: '# gcc 16.2').run()

    def refused(self, words, *answers):
        with self.assertRaises(accept.NotNow) as stopped:
            self.run_with(*answers)
        self.assertIn(words, str(stopped.exception))
        self.assertEqual(self.there('main'), self.old)
        self.assertEqual(self.git('tag'), '')

    def test_a_green_version_becomes_main_with_a_number_and_the_tools(self):
        self.run_with('', 'accept')
        self.assertEqual((self.there('main'), self.there('v0.1.0'), self.git('rev-parse', 'main').strip()), (self.new,) * 3)
        text = self.git('for-each-ref', '--format=%(contents)', 'refs/tags/v0.1.0')
        self.assertIn('- feat: Add one', text)
        self.assertIn('# gcc 16.2', text)
        self.assertEqual(self.git('symbolic-ref', '--short', 'HEAD').strip(), 'development')

    def test_the_next_number_is_higher(self):
        self.run_with('', 'accept')
        self.commit('fix: Repair two')
        self.git('push', '-q', 'origin', 'development')
        self.run_with('v0.1.0', 'nonsense', '0.1.1', 'accept')
        self.assertEqual(self.there('main'), self.there('v0.1.1'))
        self.assertIn('Last version: v0.1.0. Press Enter for v0.2.0', ''.join(self.said))

    def test_a_check_that_is_not_green_stops_it(self):
        for result in ('failure', 'running', 'cancelled', None):
            self.results = [{**GREEN, 'Test coverage': result}]
            self.refused(f'Test coverage: {result or "missing"}')
        self.results = [{}]
        self.refused('Build tool tests: missing')
        self.results = [{**GREEN, 'Something new': 'failure'}]
        self.refused('Something new: failure')

    def test_a_check_that_turns_red_before_the_answer_stops_it(self):
        self.results = [GREEN, {**GREEN, 'Static analysis': 'failure'}]
        self.refused('Static analysis: failure', '', 'accept')

    def test_only_the_word_accept_counts(self):
        for answer in ('', 'y', 'no'):
            self.refused('did not type accept', '', answer)

    def test_nothing_new_and_a_main_of_its_own_are_refused(self):
        self.git('push', '-q', 'origin', 'development:main')
        self.old = self.new
        self.refused('already holds the newest')
        self.git('checkout', '-q', 'main')
        self.old = self.commit('by hand')
        self.git('push', '-q', '--force', 'origin', 'main')
        self.refused('straight line')

    def test_commits_that_are_only_here_stay_out_and_are_named(self):
        self.commit('feat: Not pushed')
        self.run_with('', 'accept')
        self.assertEqual(self.there('main'), self.new)
        self.assertIn('Not part of it: 1 commits', ''.join(self.said))

    def test_a_refused_push_leaves_no_number_behind(self):
        hook = self.remote / 'hooks/pre-receive'
        hook.write_text('#!/bin/sh\nexit 1\n', encoding='utf8', newline='\n')
        hook.chmod(0o755)
        with self.assertRaises(accept.subprocess.SubprocessError):
            self.run_with('', 'accept')
        self.assertEqual((self.there('main'), self.git('tag')), (self.old, ''))

    def test_tools_are_listed_and_a_missing_list_is_reported(self):
        for name in ('mingw-w64-ucrt-x86_64-gcc-16.2.0-1', 'bash-5.3.20-3'):
            (self.root / 'toolchain/msys64/var/lib/pacman/local' / name).mkdir(parents=True)
        text = accept.tool_versions(self.root)
        self.assertIn('bash 5.3.20-3\nmingw-w64-ucrt-x86_64-gcc 16.2.0-1', text)
        with self.assertRaises(accept.NotNow):
            accept.tool_versions(self.root / 'empty')

    def test_the_sign_in_is_never_shown(self):
        answer = accept.json.dumps(dict(check_runs=[dict(name='A', status='completed', conclusion='success', app=dict(slug='github-actions')),
                                                    dict(name='B', status='in_progress', conclusion=None, app=dict(slug='github-actions')),
                                                    dict(name='C', status='completed', conclusion='success', app=dict(slug='other'))])).encode()
        opened = unittest.mock.MagicMock()
        opened.open.return_value.__enter__.return_value.read.return_value = answer
        with unittest.mock.patch.object(accept.urllib.request, 'build_opener', return_value=opened):
            git = lambda *_, **__: 'username=x\npassword=invented\n'
            self.assertEqual(accept.check_results(git, 'abc'), dict(A='success', B='running'))
            self.assertEqual(opened.open.call_args[0][0].get_header('Authorization'), 'Bearer invented')
            opened.open.side_effect = OSError('invented')
            with self.assertRaises(accept.NotNow) as stopped:
                accept.check_results(git, 'abc')
        self.assertNotIn('invented', str(stopped.exception))
        with self.assertRaises(accept.NotNow):
            accept.sign_in(lambda *_, **__: '')


if __name__ == '__main__':
    unittest.main()
