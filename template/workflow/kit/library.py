"""Loads agents and skills and checks that they fit together. Run it directly to check all of them."""
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from project import ROOT, filled                                 # noqa: E402

AGENTS, SKILLS = ROOT / 'workflow/agents', ROOT / 'workflow/skills'
AREAS = ('cpp',)     # One folder of agents and one of skills for each kind of work.


def _parts(path):
    match = re.fullmatch(r'---\n(.*?)\n---\n+(.*)', path.read_text(encoding='utf8').replace('\r\n', '\n'), re.S)
    if not match:
        raise ValueError(f'{path.name}: the header between --- lines is missing')
    header = dict(line.split(': ', 1) for line in match[1].split('\n'))
    return header, match[2].strip()


class Agent:
    """One role: its instructions plus the text of every skill it lists."""

    def __init__(self, area, name, root=ROOT):
        header, body = _parts(root / 'workflow/agents' / area / f'{name}.md')
        if header['name'] != name:
            raise ValueError(f'{name}: file name and name differ')
        self.name, self.job, self.area = name, header['job'], area
        self.effort, self.answer_tokens = header['effort'], int(header['answer_tokens'])
        self.skills = [s.strip() for s in header['skills'].split(',')]
        texts = []
        for skill in self.skills:
            skill_header, text = _parts(root / 'workflow/skills' / area / skill / 'SKILL.md')
            if skill_header['name'] != skill or not skill_header.get('description'):
                raise ValueError(f'{skill}: the skill header is incomplete')
            texts.append(text)
        self.instructions = filled('\n\n'.join([body, *texts]))


def agents(root=ROOT):
    return [Agent(area, path.stem, root) for area in AREAS for path in sorted((root / 'workflow/agents' / area).glob('*.md'))]


def check(root=ROOT):
    """Returns a list of problems. Empty means every agent loads and every skill is used."""
    problems, used = [], set()
    for area in AREAS:
        for path in sorted((root / 'workflow/agents' / area).glob('*.md')):
            try:
                agent = Agent(area, path.stem, root)
            except (OSError, ValueError, KeyError) as error:
                problems.append(f'{path.stem}: {error}')
                continue
            used |= {(area, s) for s in agent.skills}
            if agent.effort not in ('high', 'xhigh'):
                problems.append(f'{agent.name}: effort must be high or xhigh')
        for folder in sorted((root / 'workflow/skills' / area).iterdir()):
            if (area, folder.name) not in used:
                problems.append(f'{folder.name}: no agent uses this skill')
    return problems


def json_answer(text):
    """The last complete JSON object in an answer, with or without a code fence."""
    decoder, found = json.JSONDecoder(), None
    position = text.find('{')
    while position >= 0:
        try:
            value, end = decoder.raw_decode(text, position)
            if isinstance(value, dict):
                found = value
            position = text.find('{', end)
        except ValueError:
            position = text.find('{', position + 1)
    if found is None:
        raise ValueError('The answer contains no JSON object.')
    return found


if __name__ == '__main__':
    for problem in check():
        print('PROBLEM', problem)
    for agent in agents():
        print(f'{agent.area:7} {agent.name:22} {", ".join(agent.skills)}')
    sys.exit(bool(check()))
