"""Offline tests for the results of the checks on GitHub. The logs are shortened copies of real ones."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'kit'))
import github_results as results                                 # noqa: E402

SCREENS = {'activity', 'notes'}
RUNNER = '/home/runner/work/Example/Example/desktop-app/'
PAGE = f'''      Start  7: activity_page
 7/12 Test  #7: activity_page ....................***Failed    0.17 sec
PASS   : pages::ActivityPage::initTestCase()
FAIL!  : pages::ActivityPage::test_showsOnlyProblems() Uncaught exception: Type error
   Loc: [{RUNNER}screens/activity/tests/tst_ActivityPage.qml(39)]
      Start  8: notes_page
 8/12 Test  #8: notes_page .........................   Passed    0.17 sec
'''
APP = f'''12/12 Test #12: app ..............................***Failed    2.64 sec
[ RUN      ] AcceptanceTest.ModelsShowTheSampleDataAsSpecified
{RUNNER}tests/AcceptanceTest.cpp:99: Failure
Failed

ActivityModel, check 2: entries has 3 rows but must have 2
ActivityModel, check 3: entries, row 1: message is "Two" but must be "One"

[ RUN      ] AcceptanceTest.RulesHoldForHiddenData
{RUNNER}tests/AcceptanceTest.cpp:101: Failure
Failed
NotesModel, hidden check: this rule of the specification does not always hold: newest first
The check uses other data than the sample. Read the rule again and test it with your own data.
row 1 is "The disk is nearly full"

[  FAILED  ] AcceptanceTest.RulesHoldForHiddenData (116 ms)

92% tests passed, 1 tests failed out of 12
'''
LEAK = '''10/10 Test #10: activity_page ....................***Failed    0.49 sec
==843==ERROR: LeakSanitizer: detected memory leaks
Direct leak of 240 byte(s) in 1 object(s) allocated from:
    #0 0x7f60e20fd9c7 in malloc ../../../../src/libsanitizer/asan/asan_malloc_linux.cpp:69
    #1 0x7f60e1147c19 in QImageData::create(QSize const&, QImage::Format) (/lib/x86_64-linux-gnu/libQt6Gui.so.6+0x147c19) (BuildId: 500dda7095f4)
'''
LINT = f'''[1/9] Linting
{RUNNER}screens/notes/src/NotesModel.hpp:12:9: error: unused variable 'x' [bugprone-x,-warnings-as-errors]
{RUNNER}screens/notes/src/NotesModel.hpp:12:9: error: unused variable 'x' [bugprone-x,-warnings-as-errors]
{RUNNER}libs/web/src/Client.cpp:3:1: error: bad [bugprone-y,-warnings-as-errors]
'''
COVERAGE = '''screens/notes/src/NotesModel.cpp                  40      20    50%   12-14,20
screens/activity/src/ActivityModel.cpp        45      41    91%   21,23
TOTAL                                        629     594    88%
failed minimum line coverage (got 88.0%, minimum 90.0%)
'''


def log(text):
    """The text the way GitHub writes it, between the lines of its own steps."""
    lines = ['hello error: from another step', '##[group]Run bash desktop-app/ci/check.sh memory', *text.splitlines(),
             '##[error]Process completed with exit code 8.', 'error: after the check']
    return '\ufeff' + '\n'.join('2026-12-25T15:00:00.1234567Z ' + line for line in lines)


class Reading(unittest.TestCase):
    def read(self, text, check='Windows build and tests'):
        return {f.owner: f.text for f in results.read_failures(check, log(text), SCREENS)}

    def test_a_failed_page_test_names_its_screen_without_the_runner(self):
        found = self.read(PAGE)
        self.assertEqual(list(found), ['screens/activity'])
        self.assertIn('Type error\n   Loc: [screens/activity/tests/tst_ActivityPage.qml(39)]', found['screens/activity'])
        for noise in ('runner', 'another step', 'after the check', 'notes_page'):
            self.assertNotIn(noise, found['screens/activity'])

    def test_windows_paths_are_shortened_too(self):
        text = 'D:\\a\\Example\\Example\\desktop-app\\screens\\notes\\src\\NotesModel.cpp:3:1: error: bad'
        self.assertEqual(self.read(text), {'screens/notes': 'screens/notes/src/NotesModel.cpp:3:1: error: bad'})

    def test_acceptance_checks_belong_to_the_screen_they_name(self):
        found = self.read(APP)
        self.assertEqual(set(found), {'screens/activity', 'screens/notes'})
        self.assertIn('check 3: entries', found['screens/activity'])
        self.assertNotIn('ActivityModel', found['screens/notes'])

    def test_a_leak_inside_qt_is_not_given_to_the_model(self):
        self.assertEqual(list(self.read(LEAK)), [''])
        own = LEAK + f'    #2 0x7f60 in app::ActivityModel::load() {RUNNER}screens/activity/src/ActivityModel.cpp:31\n'
        self.assertIn('#2 in app::ActivityModel::load() screens/activity/src/ActivityModel.cpp:31', self.read(own)['screens/activity'])

    def test_findings_are_listed_once_and_sorted_by_part(self):
        found = self.read(LINT, 'Static analysis')
        self.assertEqual((set(found), found['screens/notes'].count('unused')), ({'screens/notes', 'libs/web'}, 1))

    def test_coverage_names_the_lines_that_no_test_reaches(self):
        self.assertEqual(self.read(COVERAGE, 'Test coverage'),
                         {'screens/notes': 'screens/notes/src/NotesModel.cpp: the tests reach 50% of the lines. Not reached: 12-14,20'})

    def test_an_unknown_failure_keeps_its_last_lines_and_no_owner(self):
        self.assertEqual(self.read('CMake could not find Qt'), {'': 'CMake could not find Qt'})


class Work(unittest.TestCase):
    """A small app folder and a GitHub that answers from memory."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.app = Path(folder.name) / 'desktop-app'
        self.runs = self.app / 'plan/runs'
        self.runs.mkdir(parents=True)
        for name in SCREENS:
            (self.app / 'screens' / name).mkdir(parents=True)
        self.put('plan/hidden/data.json', dict(activity=['The disk is nearly full', 'Known message'], rule='newest first'))
        self.put('plan/acceptance/notes.json', ['Known message'])
        self.jobs = [('Windows build and tests', 'failure', 'Run bash desktop-app/ci/check.sh windows', PAGE + APP), ('Test coverage', 'success', '', '')]
        self.run = dict(id=7, run_attempt=1, head_sha='c1', status='completed', conclusion='failure', html_url='https://github.com/x')
        self.now, self.asked = 0, []
        self.results = results.Results(self.app, self.answer, lambda: self.now)

    def put(self, path, value):
        (self.app / path).parent.mkdir(parents=True, exist_ok=True)
        (self.app / path).write_text(json.dumps(value), encoding='utf8')

    def answer(self, path):
        self.asked.append(path)
        if path.endswith('/logs'):
            return log(self.jobs[int(path.split('/')[2])][3])
        if '/jobs' in path:
            return json.dumps(dict(jobs=[dict(id=n, name=name, conclusion=end, steps=[dict(name=step, conclusion=end)])
                                         for n, (name, end, step, _) in enumerate(self.jobs)]))
        return json.dumps(dict(workflow_runs=[self.run] if self.run else []))

    def next_run(self, number, commit, conclusion='failure'):
        self.run = {**self.run, 'id': number, 'head_sha': commit, 'conclusion': conclusion}
        if conclusion == 'success':
            self.jobs = [(name, 'success', step, text) for name, _, step, text in self.jobs]
        return self.results.look(commit)

    def open(self, same=True):
        return results.open_repairs(self.app, lambda *_: same)


class Fetching(Work):
    def test_a_red_run_is_saved_without_hidden_data(self):
        self.assertEqual(self.results.look('c1'), 'GitHub: red. screens/activity, screens/notes')
        saved = (self.runs / 'github.json').read_text(encoding='utf8')
        self.assertIn('does not always hold: newest first', saved)
        self.assertNotIn('nearly full', saved)

    def test_keys_and_addresses_are_left_out(self):
        text = results.safe('a\nmail me@' + 'somewhere.com\ntoken ghp_' + 'a' * 30 + '\nKnown message', results.hidden_texts(self.app))
        self.assertEqual(text, 'a\n(a line was left out)\nKnown message')

    def test_nothing_is_fetched_without_the_hidden_data_to_compare_with(self):
        (self.app / 'plan/hidden/data.json').unlink()
        with self.assertRaises(OSError):
            self.results.look('c1')
        self.assertFalse((self.runs / 'github.json').exists())

    def test_it_waits_for_the_run_and_does_not_ask_too_often(self):
        self.run['status'] = 'in_progress'
        self.assertEqual((self.results.look('c1'), self.results.look('c1'), len(self.asked)), ('', '', 1))
        self.now += results.SOON
        self.results.look('c1')
        self.now += results.PATIENCE                    # No result for a long time: it asks less often.
        self.results.look('c1')
        self.now += results.SOON
        self.results.look('c1')
        self.assertEqual(len(self.asked), 3)

    def test_a_green_result_is_final_and_a_red_one_can_change(self):
        self.results.look('c1')
        self.now += results.LATER
        self.run['run_attempt'] = 2                     # Somebody started the run again by hand.
        self.assertEqual(self.next_run(7, 'c1', 'success'), 'GitHub: all checks are green.')
        count = len(self.asked)
        self.now += results.LATER
        self.results.look('c1')
        self.assertEqual(len(self.asked), count)

    def test_a_failed_installation_is_for_claude(self):
        self.jobs = [('Static analysis', 'failure', 'Install the compiler, Qt and the tools', 'x')]
        self.results.look('c1')
        self.assertEqual((self.open(), results.for_claude(self.app)[0][0]), ([], 'Static analysis'))
        self.assertFalse([path for path in self.asked if path.endswith('/logs')])


class Repairing(Work):
    def test_a_repair_is_tried_once_for_each_result_and_twice_in_all(self):
        self.results.look('c1')
        for number in (1, 2):
            first = next(r for r in self.open() if r.owner == 'screens/activity')
            self.assertEqual('earlier repair' in first.text, number == 2)
            results.tried(self.app, first, True)
            self.assertNotIn('screens/activity', [r.owner for r in self.open()])
            self.assertNotIn('screens/activity', [owner for owner, _ in results.for_claude(self.app)])     # It waits for GitHub.
            self.next_run(7 + number, f'c{1 + number}')
        self.assertEqual([r.owner for r in self.open()], ['screens/notes'])
        self.assertEqual([owner for owner, _ in results.for_claude(self.app)], ['screens/activity'])
        self.next_run(20, 'c20', 'success')
        self.open()
        self.jobs[0] = (*self.jobs[0][:1], 'failure', *self.jobs[0][2:])
        self.next_run(21, 'c21')                        # After a green run, a new failure gets new tries.
        self.assertEqual(len(self.open()), 2)

    def test_a_repair_that_failed_here_goes_to_claude(self):
        self.results.look('c1')
        results.tried(self.app, self.open()[0], False)
        self.assertEqual([owner for owner, _ in results.for_claude(self.app)], ['screens/activity'])
        self.next_run(8, 'c2')
        self.assertEqual([r.owner for r in self.open()], ['screens/notes'])

    def test_a_screen_that_changed_since_then_is_left_alone(self):
        self.results.look('c1')
        self.assertEqual(self.open(same=False), [])

    def test_a_build_that_ended_is_started_once_and_never_after_a_stop(self):
        same = lambda *_: True
        self.results.look('c1')
        (self.runs / 'stop').write_text('', encoding='utf8')
        self.assertFalse(results.wake_build(self.app, same))
        (self.runs / 'stop').unlink()
        lock = results.only_one(self.runs / 'lock')
        self.assertFalse(results.wake_build(self.app, same))     # The build runs already.
        lock.close()
        self.assertEqual((results.wake_build(self.app, same), (self.runs / 'start').exists(), results.wake_build(self.app, same)), (True, True, False))


if __name__ == '__main__':
    unittest.main()
