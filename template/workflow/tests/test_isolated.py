"""The isolated runs of the Python helper. The container itself exists on Windows only, so a stand-in replaces it here."""
import importlib.util
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'kit'))
import isolated                                                   # noqa: E402

READY = sys.platform == 'win32' and (isolated.base() / 'python.json').is_file()


class NoContainer:
    """Runs a program without any protection. The check has to notice that."""

    def __init__(self):
        self.allowed = []

    def allow(self, folder, right):
        self.allowed.append((Path(folder), right, any(Path(folder).iterdir())))

    def run(self, command, folder, environment, seconds):
        done = subprocess.run(command, cwd=folder, env=environment, timeout=seconds, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        return done.returncode, done.stdout


class Answers(NoContainer):
    """A container whose program prints the given text."""

    def __init__(self, text, code=0):
        super().__init__()
        self.text, self.code = text, code

    def run(self, *_):
        return self.code, self.text.encode()


class Isolated(unittest.TestCase):
    def setUp(self):
        place = tempfile.TemporaryDirectory()
        self.addCleanup(place.cleanup)
        self.container = NoContainer()
        self.prepare = isolated.prepare
        for change in (mock.patch.dict(os.environ, {'LOCALAPPDATA': place.name, 'INVENTED_KEY': 'invented'}),
                       mock.patch.object(isolated, '_container', lambda: self.container),
                       mock.patch.object(isolated, 'prepare', lambda _: Path(sys.executable)),
                       mock.patch.object(isolated, '_checked', False)):
            change.start()
            self.addCleanup(change.stop)

    def test_the_check_notices_that_nothing_is_protected(self):
        problems = isolated.self_check()
        for expected in ('the project folder can be read', 'the home folder can be read', 'a file beside the work folder can be read',
                         'the internet can be reached', 'programs of this PC can be reached'):
            self.assertIn(expected, problems)
        self.assertNotIn('the own folder cannot be used', problems)
        self.assertNotIn('it cannot connect to itself', problems)

    def test_nothing_runs_when_the_check_finds_a_problem(self):
        with isolated.workplace() as folder:
            with self.assertRaises(isolated.IsolationMissing):
                isolated.run_isolated([isolated.PYTHON, '-c', 'open("ran.txt", "w")'], folder, 10)
            self.assertFalse((folder / 'ran.txt').exists())

    def test_an_unfinished_check_is_a_problem(self):
        for text, code in (('', 0), ('Traceback', 1), ('{"wrong": []}', 1), ('{}', 0), ('[]', 0)):
            with self.subTest(text=text, code=code):
                self.container = Answers(text, code)
                self.assertEqual(len(isolated.self_check()), 1)
        self.container = Answers('{"wrong": []}\r\n')
        self.assertEqual(isolated.self_check(), [])

    def test_runs_after_a_clean_check_and_checks_once(self):
        with mock.patch.object(isolated, 'self_check', return_value=[]) as check, isolated.workplace() as folder:
            result = isolated.run_isolated([isolated.PYTHON, '-c', 'print("é"); raise SystemExit(3)'], folder, 30)
            self.assertEqual((result.code, result.output, result.passed), (3, 'é\n', False))
            isolated.run_isolated([isolated.PYTHON, '-c', ''], folder, 30)
            check.assert_called_once()

    def test_settings_of_the_person_are_not_passed_on(self):
        with mock.patch.object(isolated, 'self_check', return_value=[]), isolated.workplace() as folder:
            result = isolated.run_isolated([isolated.PYTHON, '-c', 'import os; print("INVENTED_KEY" in os.environ)'], folder, 30)
        self.assertEqual(result.output, 'False\n')

    def test_only_its_own_folder_and_python_are_accepted(self):
        with mock.patch.object(isolated, 'self_check', return_value=[]), isolated.workplace() as folder:
            for command, place in (([isolated.PYTHON], isolated.PROJECT), ([isolated.PYTHON], folder.parent), (['cmd.exe'], folder)):
                with self.subTest(command=command, place=place), self.assertRaises(ValueError):
                    isolated.run_isolated(command, place, 10)

    def test_the_work_folder_is_opened_empty_and_deleted(self):
        with isolated.workplace() as folder:
            (folder / 'file.txt').write_text('x')
        self.assertEqual(self.container.allowed, [(folder, 'M', False)])
        self.assertFalse(folder.exists())

    @unittest.skipUnless(importlib.util.find_spec('pytest'), 'pytest is not installed')
    def test_the_copy_of_python_is_made_once_and_again_after_a_change(self):
        with tempfile.TemporaryDirectory() as place:
            for name in ('python.exe', 'Lib/os.py', 'Lib/site-packages/private.py', 'Lib/test/big.py'):
                (Path(place) / name).parent.mkdir(parents=True, exist_ok=True)
                (Path(place) / name).write_text('x')
            with mock.patch.object(sys, 'base_prefix', place), mock.patch.object(sys, '_base_executable', place + '/python.exe'):
                program = self.prepare(self.container, ('pytest',))
                library = program.parent / 'Lib' / 'site-packages'
                self.assertEqual(self.container.allowed, [(program.parent, 'RX', False)])
                self.assertTrue(program.is_file() and (library / 'pytest' / '__init__.py').is_file() and (library / 'pluggy').is_dir())
                self.assertFalse((library / 'private.py').exists() or (program.parent / 'Lib' / 'test').exists())
                self.prepare(self.container, ('pytest',))
                self.assertEqual(len(self.container.allowed), 1)
                with mock.patch.object(sys, 'version', 'another'):
                    self.prepare(self.container, ('pytest',))
                self.assertEqual(len(self.container.allowed), 2)

    def test_the_start_file_works(self):
        with tempfile.TemporaryDirectory() as place:
            code = isolated.START + 'import tempfile; print(oct(os.stat(tempfile.mkdtemp()).st_mode & 0o77))'
            settings = {**os.environ, 'TEMP': place, 'TMPDIR': place}
            done = subprocess.run([sys.executable, '-c', code], env=settings, capture_output=True, text=True)
            self.assertEqual((done.returncode, done.stderr), (0, ''))
            if sys.platform != 'win32':
                self.assertNotEqual(done.stdout.strip(), '0o0')     # Not closed for everyone but the owner any more.


@unittest.skipUnless(READY, 'Runs on Windows after `python isolated.py` has made the copy of Python.')
class InTheContainer(unittest.TestCase):
    def test_it_works(self):
        self.assertEqual(isolated.self_check(), [])

    def test_pytest_runs_with_temporary_folders(self):
        with isolated.workplace() as folder:
            (folder / 'test_it.py').write_text('def test_it(tmp_path, capfd):\n    (tmp_path / "a").write_text("x")\n    print("x")\n')
            result = isolated.run_isolated([isolated.PYTHON, '-m', 'pytest', '-q', '-p', 'no:cacheprovider'], folder, 60)
        self.assertTrue(result.passed, result.output)

    def test_limits_end_the_program(self):
        with isolated.workplace() as folder:
            for code in ('import time; time.sleep(60)', 'while True: print("x" * 1000)'):
                with self.subTest(code=code):
                    self.assertIsNone(isolated.run_isolated([isolated.PYTHON, '-c', code], folder, 5).code)

    def test_programs_it_started_end_with_it(self):
        late = 'import time; time.sleep(3); open("late.txt", "w")'
        with isolated.workplace() as folder:
            code = f'import subprocess, sys; subprocess.Popen([sys.executable, "-c", {late!r}]); print("started")'
            result = isolated.run_isolated([isolated.PYTHON, '-c', code], folder, 30)
            self.assertIn('started', result.output)
            time.sleep(5)
            self.assertFalse((folder / 'late.txt').exists())


if __name__ == '__main__':
    unittest.main()
