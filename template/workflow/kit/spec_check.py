"""A second look at a finished service that starts from the specification and not from the code.

One agent writes test cases for the sentences of the specification. It sees the header and the given test, but never the code,
so it cannot repeat a mistake of the code. The cases run against the finished service. Those that pass stay as
tests/NameSpecTest.cpp. A second agent decides for each case that fails whether the code or the case is wrong. It must quote the
sentence of the specification that decides, and a program checks that this sentence exists. A sentence that can be read in two
ways is written down for Claude.
"""
import json
import re

import analysis
import guard
from build_screens import REVIEW_ROUNDS, SYSTEM, Stuck, parse_files
from engine import AnswerError, TooLong
from library import Agent, json_answer

ROUNDS, MOST_FAILURES, LEAST_QUOTE = 3, 12, 12
CASE = re.compile(r'^(?://[^\n]*\n)*TEST(?:_F)?\((\w+),\s*(\w+)\)(?:[^\n]*\}|\s*\{\n.*?^\})\n*', re.M | re.S)
FAILED = re.compile(r'\[ +FAILED +\] (\w+)\.(\w+)|crashed or hung during the test (\w+)\.(\w+)')


def flat(text):
    return ' '.join(str(text).replace('`', '').replace('*', '').split())


def cases(text):
    """The test cases of a file: 'Suite.Name' and the whole text of the case."""
    return {f'{m[1]}.{m[2]}': m[0].rstrip() + '\n' for m in CASE.finditer(text)}


def switched_off(text, names):
    """The file with these cases switched off. Their helper functions stay in use, so the compiler does not complain."""
    return re.sub(r'^(TEST(?:_F)?\((\w+),\s*)(\w+)\)', lambda m: f'{m[1]}DISABLED_{m[3]})' if f'{m[2]}.{m[3]}' in names else m[0], text, flags=re.M)


def without(text, names):
    return CASE.sub(lambda m: '' if f'{m[1]}.{m[2]}' in names else m[0], text).rstrip() + '\n'


class SpecCheck:
    def __init__(self, builder):
        self.builder, self.app, self.status = builder, builder.app, builder.status
        self.path = builder.task.spec_test
        self.real, self.unclear = {}, []     # Cases that show a mistake of the code, and sentences that can be read in two ways.
        self.text = ''

    def findings(self):
        """Writes the cases, runs them, and keeps those that pass. Returns the mistakes in the code as findings of a review."""
        builder = self.builder
        builder.status.step(builder.id, 'Specification check: writing cases without seeing the code')
        self.text = self.written()
        if not self.text:
            builder.place(builder.files)
            return []
        failed = self.run()
        kept = without(self.text, failed) if failed is not None else ''
        verdicts = self.judged(failed) if failed else []
        if cases(kept):
            before = dict(builder.files), builder.most
            builder.files[self.path] = kept
            if builder.verify():      # For example a helper function that no case uses any more.
                builder.files, builder.most = before
        builder.place(builder.files)
        found = self.sorted_out(verdicts, failed or {})
        self.status.note(builder.id, specified=len(cases(self.text)), contradicted=len(self.real))
        builder.save('spec-check.json', json.dumps(dict(cases=len(cases(self.text)), ran=failed is not None, failed=failed, verdicts=verdicts,
                                                        mistakes=list(self.real), unclear=self.unclear), indent=1, ensure_ascii=False))
        return found

    # The cases

    def problem_of(self, text):
        """Why this file cannot be used, or ''."""
        name = self.builder.name
        named = cases(text)
        if not named or len(named) != len(re.findall(r'^\s*TEST', text, re.M)):
            return 'Write every case as TEST(Suite, Name) or TEST_F(Fixture, Name) and end it with } at the start of a line.'
        wrong = [n for n in named if not n.startswith(f'{name}Spec.') and not n.split('.')[1].startswith('Spec')]
        if wrong:
            return f'Name the suite {name}Spec. With the fixture of the given test, each name of a case starts with Spec. Wrong: {", ".join(wrong[:5])}'
        refused = guard.problems(self.path, text, {**self.builder.files, self.path: text}, name, self.builder.profile)
        if refused:
            return 'The safety filter refused this file:\n' + '\n'.join(refused)
        self.builder.place({**self.builder.files, self.path: text})
        passed, output = self.app.compile_targets([self.builder.target])
        return '' if passed else 'The file does not compile:\n' + output

    def written(self):
        """A file with cases that compiles, or ''. A service is not held up because this agent fails."""
        builder, agent = self.builder, Agent('cpp', 'spec-tester')
        messages, problem = [dict(role='system', content=SYSTEM), dict(role='user', content=f'{builder.opening(agent)}Write {self.path} now.')], ''
        for _ in range(ROUNDS):
            try:
                answer, stats = builder.engine.ask(messages, agent.answer_tokens, agent.effort)
            except AnswerError:
                continue
            except TooLong:
                break
            self.status.spent(builder.id, stats)
            text = parse_files(answer).get(self.path)
            problem = f'Return the one file {self.path} in the form that was described.'
            if text:
                text = analysis.formatted(self.app, {self.path: text})[self.path]
                problem = self.problem_of(text)
                if not problem:
                    return text
            messages = [*messages[:2], dict(role='assistant', content=answer), dict(role='user', content=f'{problem}\nReturn the whole corrected file.')]
        builder.save('spec-check.json', json.dumps(dict(cases=0, ran=False, problem=problem), indent=1, ensure_ascii=False))
        self.status.log(builder.id, 'No usable tests came from the specification alone')
        return ''

    def run(self):
        """The cases that fail, each with its output. None when the program does not run through."""
        failed = {}
        for _ in range(4):      # The output is shortened, so not all failures may be visible at once.
            self.builder.place({**self.builder.files, self.path: switched_off(self.text, failed)})
            if self.app.make(self.builder.target)[0]:
                return None
            self.status.step(self.builder.id, 'Specification check: running the cases')
            passed, output = self.app.test(self.builder.task.module)
            if passed:
                return failed
            new = dict.fromkeys(f'{m[1] or m[3]}.{m[2] or m[4]}' for m in FAILED.finditer(output))
            new = [n for n in new if n in cases(self.text) and n not in failed]
            if not new:
                return None
            failed |= {n: output[:6000] if len(new) == 1 else self.part(output, n) for n in new}
        return None

    @staticmethod
    def part(output, name):
        """The lines in front of the line that says that this case failed."""
        lines, before = output.splitlines(), []
        if f'during the test {name}.' in output:
            return 'The program crashed or hung in this case.'
        for line in lines:
            if re.search(r'\[ +FAILED +\]', line):
                if re.search(rf'\b{re.escape(name)}\b', line):
                    return '\n'.join(before[-14:])
                before = []
            else:
                before.append(line)
        return ''

    # The decision about each case that fails

    def judged(self, failed):
        builder, agent = self.builder, Agent('cpp', 'spec-judge')
        builder.status.step(builder.id, 'Specification check: judging the cases that fail')
        shown = '\n\n'.join(f'{cases(self.text)[n]}Its output:\n{output}' for n, output in list(failed.items())[:MOST_FAILURES])
        messages = [dict(role='system', content=SYSTEM),
                    dict(role='user', content=f'{builder.opening(agent)}The finished code:\n\n{builder.listing()}\n\nThese cases fail:\n\n{shown}')]
        for _ in range(2):
            try:
                answer, stats = builder.engine.ask(messages, agent.answer_tokens, agent.effort)
                self.status.spent(builder.id, stats)
                found = json_answer(answer).get('verdicts')
            except TooLong:
                break
            except (AnswerError, ValueError, AttributeError):
                continue
            if isinstance(found, list):
                return [v for v in found if isinstance(v, dict) and v.get('test') in failed]
        return []

    def sorted_out(self, verdicts, failed):
        """Only a verdict with a sentence that really stands in the specification counts."""
        builder, found = self.builder, []
        given = flat(builder.spec + '\n' + (builder.code.dir / builder.task.header).read_text(encoding='utf8').replace('///', ' ').replace('//', ' '))
        for verdict in verdicts:
            sentence, name = flat(verdict.get('sentence', '')), verdict['test']
            if len(sentence) < LEAST_QUOTE or sentence not in given or name in self.real:
                continue
            if verdict.get('wrong') == 'unclear':
                self.unclear.append(sentence)
            elif verdict.get('wrong') == 'code':
                self.real[name] = cases(self.text)[name]
                found.append(dict(file=f'src/{builder.name}.cpp', quote=sentence, fix=verdict.get('fix', ''),
                                  problem=f'This sentence of the specification is not met. {verdict.get("problem", "")} The test {name} shows it and is added for you:\n'
                                          f'{self.real[name]}'))
        return found

    def proof(self):
        """Adds the cases that showed a mistake and lets the model repair what still fails. Returns what stays open."""
        builder = self.builder
        open_points = [f'The specification can be read in two ways: "{s}"' for s in dict.fromkeys(self.unclear)]
        if self.real:
            before, most = dict(builder.files), builder.most
            head = builder.files.get(self.path) or without(self.text, cases(self.text))
            builder.files[self.path] = head.rstrip() + '\n\n' + '\n'.join(self.real.values())
            try:
                builder.repair(REVIEW_ROUNDS)
            except Stuck:
                builder.files, builder.most = before, most
                if builder.verify():
                    raise
                open_points.append('These cases from the specification still fail: ' + ', '.join(self.real))
        return '. '.join(open_points)
