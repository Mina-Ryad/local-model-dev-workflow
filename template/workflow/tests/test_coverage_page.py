"""Offline tests for taking the LCOV report out of a log."""
import base64
import io
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'kit'))
import coverage_page as coverage                                 # noqa: E402
import github_results                                            # noqa: E402

GOOD = {'coverage/index.html': 'new', 'coverage/gcov.css': 'c', 'coverage/libs/web/src/index.html': 'web'}


def packed(files):
    store = io.BytesIO()
    with tarfile.open(fileobj=store, mode='w:gz') as pack:
        for name, text in files.items():
            entry = tarfile.TarInfo(name)
            entry.size = len(text)
            pack.addfile(entry, io.BytesIO(text.encode()))
    return store.getvalue()


def log(data):
    text = base64.b64encode(data).decode()
    lines = ['before', *(coverage.MARK + text[i:i + 60] for i in range(0, len(text), 60)), 'TOTAL 90%']
    return '\r\n'.join('2026-12-25T15:00:00.1234567Z ' + line for line in lines)


class Report(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name) / 'project'
        (self.root / 'desktop-app').mkdir(parents=True)

    def renew(self, text, conclusion='success'):
        results = github_results.Results(self.root / 'desktop-app', lambda path: text)
        return results.renew_coverage([dict(id=1, name='Test coverage', steps=[dict(name='Run bash desktop-app/ci/check.sh coverage', conclusion=conclusion)])])

    def files(self):
        return {p.relative_to(self.root).as_posix(): p.read_text(encoding='utf8') for p in self.root.rglob('*') if p.is_file()}

    def test_a_new_report_replaces_the_old_one_completely(self):
        self.assertEqual(self.renew(log(packed({**GOOD, 'coverage/old.html': 'old'}))), ' Coverage report renewed.')
        self.assertEqual(self.renew(log(packed(GOOD))), ' Coverage report renewed.')
        self.assertEqual(self.files(), {**GOOD, coverage.PAGE: coverage.OPENER})

    def test_a_run_without_a_measurement_changes_nothing(self):
        self.assertEqual((self.renew(log(packed(GOOD)), 'skipped'), self.renew('the tests failed before')), ('', ''))
        self.assertEqual(self.files(), {})

    def test_a_broken_report_leaves_the_old_one(self):
        self.renew(log(packed(GOOD)))
        before = self.files()
        for wrong in (b'no archive', packed(GOOD)[:60], packed({'coverage/index.html': 'x'}), packed({**GOOD, '../../outside.html': 'x'})):
            self.assertIn('was not renewed', self.renew(log(wrong)))
            self.assertEqual(self.files(), before)
        self.assertFalse((self.root.parent / 'outside.html').exists())

    def test_a_folder_with_other_files_is_never_replaced(self):
        (self.root / 'coverage').mkdir()
        (self.root / 'coverage/mine.txt').write_text('mine', encoding='utf8')
        self.assertIn('was not renewed', self.renew(log(packed(GOOD))))
        self.assertEqual(self.files(), {'coverage/mine.txt': 'mine'})


if __name__ == '__main__':
    unittest.main()
