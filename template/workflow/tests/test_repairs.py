"""What the model learns from a failure, and how many repairs it gets."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'kit'))
import build_screens                                              # noqa: E402

RUN = """1/2 Test #1: domain ...........***Exception: Exit code 0xc0000602
[ RUN      ] Wording.Accepts
[       OK ] Wording.Accepts (0 ms)
[ RUN      ] Wording.Refuses
ASSERT: "!isEmpty()" in file qlist.h, line 10
2/2 Test #2: storage ........   Passed    0.17 sec
50% tests passed, 1 tests failed out of 2
"""


class Quiet:
    def __init__(self):
        self.steps = []

    def step(self, _, text):
        self.steps.append(text)

    def problem(self, *_):
        pass


class Repairs(unittest.TestCase):
    def repair(self, *problems):
        """Runs the repair with these results of the build, one after the other. The last one stays."""
        builder = object.__new__(build_screens.ScreenBuilder)
        left = list(problems)
        builder.id, builder.name, builder.files, builder.status, builder.fixer = 'a', 'A', {}, Quiet(), None
        builder.lessons = type('None_', (), dict(add=lambda *_: None))()
        builder.verify = lambda: left.pop(0) if len(left) > 1 else left[0]
        builder.ask, builder.take, builder.fixer_role = lambda *_: '', lambda _: '', lambda: ''
        try:
            builder.repair(2)
            return builder.status.steps, True
        except build_screens.Stuck:
            return builder.status.steps, False

    def test_compiler_errors_do_not_use_up_the_repairs(self):
        steps, solved = self.repair('The build failed:\n1', 'The build failed:\n2', 'The tests failed:\n1', 'The tests failed:\n2', '')
        self.assertTrue(solved)
        self.assertEqual(steps, ['Repairing a compiler error, 1 of 3', 'Repairing a compiler error, 2 of 3', 'Repairing, 1 of 2', 'Repairing, 2 of 2'])

    def test_an_unchanged_compiler_error_counts(self):
        steps, solved = self.repair('The build failed:\n1')
        self.assertFalse(solved)
        self.assertEqual(steps, ['Repairing a compiler error, 1 of 3', 'Repairing, 1 of 2', 'Repairing, 2 of 2'])

    def test_it_ends_when_each_error_is_a_new_one(self):
        steps, solved = self.repair(*(f'The build failed:\n{n}' for n in range(20)))
        self.assertFalse(solved)
        self.assertEqual(len(steps), build_screens.COMPILE_ROUNDS + 2)

    def test_a_crash_names_its_test(self):
        self.assertEqual(build_screens.crashed(RUN), 'The program crashed or hung during the test Wording.Refuses. No later test ran.\n')

    def test_an_ordinary_failure_is_no_crash(self):
        self.assertEqual(build_screens.crashed('[ RUN      ] A.B\nx.cpp:1: Failure\n[  FAILED  ] A.B (0 ms)\n1/1 Test #1: a ...***Failed\nTest time = 0.8 sec\n'), '')


if __name__ == '__main__':
    unittest.main()
