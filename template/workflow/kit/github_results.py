"""Fetches the results of the checks on GitHub and prepares repairs for the local model.

    github_results.py            fetch the newest result and show what is open
    github_results.py --show     show the last fetched result without using the network

Two programs use this file. The save window (save_to_git.py) fetches: it has the network, but not the model. The build
(build_screens.py) repairs: it has the model, but only reads what was fetched. The model never gets GitHub or the internet.
Only the lines that explain a failure reach it, without paths of the runner, hidden test data, keys or addresses.
A screen goes to the model. Everything else, such as a workflow, a build tool or a failed installation, waits for Claude.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import time
from pathlib import Path
from typing import NamedTuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
import coverage_page                                             # noqa: E402
from build_screens import NOISE, UTF16, only_one, readable       # noqa: E402
from lessons import PROGRAM                                      # noqa: E402
from library import ROOT                                         # noqa: E402
from save_to_git import APP, BRANCH, MAIL, REPOSITORY, SECRETS, Git   # noqa: E402

WORKFLOW = 'quality.yml'
TRIES = 2            # Pushed repairs of one screen that stay red. After that Claude has to look.
MOST_LINES = 90      # For one screen in one check.
LEAST_COVERAGE = 90  # As in desktop-app/ci/check.sh
SOON, LATER = 120, 1800      # Seconds between two questions: while a run is expected, and after that.
PATIENCE = 90 * 60   # So long a result is expected soon.
HOW = {'Windows build and tests': 'Windows with the newest Qt. Page tests run there without a screen, so the window can have another size',
       'Memory, leaks and undefined behaviour': 'Linux with Qt 6.4, address, leak and undefined behaviour sanitizers',
       'Test coverage': f'Linux with Qt 6.4. The tests must reach {LEAST_COVERAGE}% of the lines',
       'Static analysis': 'clang-tidy and clang-format. Every finding counts'}
EXPLAINS = re.compile(r'FAIL|Failure|Failed|Exception|QWARN|Actual|Expected|[Ww]hich is|Loc:|\berror\b|undefined reference|Model, (?:hidden )?check|'
                      r'Sanitizer|SUMMARY|runtime error|(?:leak|READ|WRITE) of|#\d+ .*(?:screens|libs)/|\.(?:cpp|hpp|qml)[:(]\d')
FINDING = re.compile(r'^(?:(?:Warning|Error): )?(\S+?\.(?:cpp|hpp|qml)):\d+:\d+: .*')
PLACE = re.compile(r'\b(screens|libs)/(\w+)/')
SECRET_CHECK = re.compile(r'\w+Model, hidden check: this rule of the specification does not always hold: ')


class Failure(NamedTuple):
    owner: str       # 'screens/notes', 'libs/web', or '' when no single part of the app is the cause
    check: str       # Name of the check on GitHub
    text: str


class Repair(NamedTuple):
    owner: str
    checks: list
    text: str
    run: int


# Reading a log ------------------------------------------------------------------

def cleaned(log):
    """The lines that the check itself printed, without times, colours and the folder of the runner."""
    lines = [re.sub(r'\x1b\[[\d;]*m', '', re.sub(r'^\ufeff?\d{4}-\d\d-\d\dT[\d:.]+Z ?', '', line)).rstrip() for line in log.splitlines()]
    start = max((i for i, line in enumerate(lines) if line.startswith('##[group]Run bash desktop-app/ci/check.sh')), default=-1)
    lines = lines[start + 1:]
    end = next((i for i, line in enumerate(lines) if line.startswith(('##[error]Process completed', 'Post job cleanup'))), len(lines))
    # \S* also takes away "D:/a/Name/Name/" and what a Windows path looks like after a build program shortened it.
    short = lambda line: re.sub(r' \(BuildId: \w+\)|(?<=\d )0x[\da-f]+ (?=in |\()', '', line)
    return [UTF16.sub(readable, re.sub(r'(?:file://)?(?<![\w.-])(?:[A-Za-z]:|/)[^\s:\[\]()\'"]*desktop-app/', '', short(line).replace('\\', '/')))
            for line in lines[:end] if not NOISE.search(line) and not line.startswith(coverage_page.MARK)]


def explaining(lines, pattern=EXPLAINS):
    """The lines that say what went wrong, with the two after each of them."""
    keep = sorted({j for i, line in enumerate(lines) if pattern.search(line) for j in range(i, i + 3) if j < len(lines)})
    picked = [lines[i][:260] for i in keep if lines[i].strip() and not re.search(r'/(?:usr/bin|bin)/(?:c|g)\+\+|g\+\+\.exe', lines[i])]
    return picked[:MOST_LINES] or [line[:260] for line in lines if line.strip()][-30:]


def place(text):
    """The part of the app that a path belongs to, or ''."""
    found = PLACE.search(text)
    return f'{found[1]}/{found[2]}' if found else ''


def test_programs(lines):
    """What each failed test program printed: [(name, lines)]. CTest prints the output after the line with the result."""
    found, name = [], ''
    for line in lines:
        head = PROGRAM.search(line)
        if head:
            name = head[1] if 'Passed' not in line else ''
            if name:
                found.append((name, [line]))
        elif re.match(r'\s*Start\s+\d+: |\d+% tests passed', line):
            name = ''
        elif name:
            found[-1][1].append(line)
    return found


def read_failures(check, log, screens):
    """The failures in one log, one entry for each part of the app."""
    lines, parts = cleaned(log), {}

    def add(owner, new):
        parts.setdefault(owner, []).extend(new)

    if check == 'Test coverage' and any('minimum line coverage' in line for line in lines):
        for path, percent, missing in re.findall(r'^((?:screens|libs)/\S+)\s+\d+\s+\d+\s+(\d+)%[ \t]*(.*)$', '\n'.join(lines), re.M):
            if int(percent) < LEAST_COVERAGE:
                add(place(path), [f'{path}: the tests reach {percent}% of the lines. Not reached: {missing.strip()}'])
    for line in lines:
        # clang-tidy, clang-format, qmllint and the compiler all name the file first.
        found = FINDING.match(line)
        if found and re.search(r'\berror\b|\bwarning\b|^Warning|^Error', line):
            if line[:260] not in parts.get(place(found[1]), []):     # A header is reported again for every file that uses it.
                add(place(found[1]), [line[:260]])
    for name, output in test_programs(lines):
        if name == 'app':     # The tests of all screens together. The acceptance checks begin with the name of the model.
            # GoogleTest prints a block for each failure. The lines above the first one belong to no screen.
            for block in re.split(r'\n(?=\S+\.cpp:\d+: Failure)', '\n'.join(output))[1:]:
                named = {m.lower() for m in re.findall(r'\b([A-Z]\w*)Model, ', block)} & screens
                add(f'screens/{named.pop()}' if len(named) == 1 else '', explaining(block.splitlines()))
            continue
        screen, text = re.sub(r'_(?:model|page)$', '', name), '\n'.join(output)
        if re.search(r'ERROR: \w+Sanitizer|runtime error:', text) and not PLACE.search(text):
            add('', explaining(output))      # Only Qt appears in the call stack. No change to a screen can repair that.
        else:
            add(f'screens/{screen}' if screen in screens else f'libs/{name}', explaining(output))
    if not parts:
        parts[''] = explaining(lines)
    return [Failure(owner, check, '\n'.join(found[:MOST_LINES])) for owner, found in parts.items()]


# What the model must not see ------------------------------------------------------

def hidden_texts(app):
    """Texts that only the hidden test data contains. What the app or its specifications also say is no secret."""
    texts = set()

    def walk(value, key=''):
        if isinstance(value, dict):
            for name, part in value.items():
                walk(part, name)
        elif isinstance(value, list):
            for part in value:
                walk(part, key)
        elif isinstance(value, str) and len(value) >= 4 and key != 'rule':
            texts.add(value)
    files = list((app / 'plan/hidden').glob('*.json'))
    if not files:
        raise OSError('The hidden test data was not found, so a log cannot be compared with it.')
    for file in files:
        walk(json.loads(file.read_text(encoding='utf8')))
    known = '\n'.join(p.read_text(encoding='utf8', errors='replace') for place in ('plan/acceptance', 'plan/specs', 'libs', 'screens', 'apps')
                      for p in (app / place).rglob('*') if p.suffix in ('.json', '.md', '.cpp', '.hpp', '.qml'))
    return {text for text in texts if text not in known}


def safe(text, secrets):
    """The text without lines that contain hidden test data, a key or an address."""
    lines = []
    for line in text.splitlines():
        allowed = SECRET_CHECK.search(line)
        # A failed hidden check may name its rule. Any other line about it stays here.
        if 'hidden' in line.lower() and not allowed or any(s in line for s in secrets) or SECRETS.search(line) or MAIL.search(line):
            if lines[-1:] != ['(a line was left out)']:
                lines.append('(a line was left out)')
        else:
            lines.append(line)
    return '\n'.join(lines)


# Fetching -------------------------------------------------------------------------

def gh(path):
    """An answer of GitHub, read with the sign-in of the gh program. This never sends more than the question."""
    program = shutil.which('gh') or r'C:\Program Files\GitHub CLI\gh.exe'
    flags = dict(creationflags=subprocess.CREATE_NO_WINDOW) if os.name == 'nt' else {}
    # Logs have colours, and gh 2.108 shows them only when asked to. cleaned() removes them.
    done = subprocess.run([program, 'api', '--allow-escape-sequences', '--method', 'GET', f'repos/{REPOSITORY}/{path}'], stdin=subprocess.DEVNULL, capture_output=True, timeout=120,
                          env={**os.environ, 'GH_PROMPT_DISABLED': '1', 'NO_COLOR': '1'}, **flags)
    if done.returncode:
        raise OSError('gh: ' + done.stderr.decode('utf8', 'replace').strip()[-300:])
    return done.stdout.decode('utf8', 'replace')


def read(path):
    try:
        found = json.loads(path.read_text(encoding='utf8'))
        return found if isinstance(found, dict) else {}
    except (OSError, ValueError):
        return {}


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    half = path.with_suffix('.part')
    half.write_text(json.dumps(value, indent=1, ensure_ascii=False), encoding='utf8')
    half.replace(path)


class Results:
    """The newest result, in plan/runs/github.json. Only the save window writes it."""

    def __init__(self, app, ask=gh, clock=time.time):
        self.app, self.ask, self.clock = app, ask, clock
        self.file = app / 'plan/runs/github.json'
        self.next, self.known, self.since = 0, '', 0

    def look(self, commit):
        """Asks GitHub when it is time. Returns a line for the window when something is new."""
        now, last = self.clock(), read(self.file)
        if commit != self.known:
            self.known, self.since, self.next = commit, now, 0
        # A green result stays. A red one can still change, because a run can be started again by hand.
        if now < self.next or last.get('commit') == commit and last.get('state') == 'green':
            return ''
        waiting = last.get('commit') != commit and now - self.since < PATIENCE
        self.next = now + (SOON if waiting else LATER)
        return self.fetch(commit, last)

    def fetch(self, commit, last):
        runs = json.loads(self.ask(f'actions/workflows/{WORKFLOW}/runs?branch={BRANCH}&per_page=10'))['workflow_runs']
        run = next((r for r in runs if r['head_sha'] == commit), None)
        if not run or run['status'] != 'completed':
            return ''
        mark = [run['id'], run.get('run_attempt', 1)]
        if last.get('mark') == mark:
            return ''
        jobs = json.loads(self.ask(f'actions/runs/{run["id"]}/jobs?per_page=50'))['jobs']
        screens = {p.name for p in (self.app / 'screens').iterdir() if p.is_dir()}
        failures, secrets = [], hidden_texts(self.app)
        for job in jobs:
            if job['conclusion'] in ('success', 'skipped'):
                continue
            step = next((s['name'] for s in job.get('steps') or [] if s['conclusion'] == 'failure'), '')
            if 'ci/check.sh' in step:
                failures += read_failures(job['name'], self.ask(f'actions/jobs/{job["id"]}/logs'), screens)
            else:
                failures.append(Failure('', job['name'], f'The check itself could not run ({job["conclusion"]}, step "{step or "unknown"}").'))
        green = run['conclusion'] == 'success'
        if not green and not failures:
            failures.append(Failure('', 'Workflow', f'The run ended without a result ({run["conclusion"]}).'))
        write(self.file, dict(mark=mark, run=run['id'], url=run['html_url'], commit=commit, state='green' if green else 'red', at=self.clock(),
                              checks={job['name']: job['conclusion'] for job in jobs},
                              failures=[f._replace(text=safe(f.text, secrets))._asdict() for f in failures]))
        news = 'GitHub: all checks are green.' if green else f'GitHub: red. {", ".join(sorted({f.owner or f.check for f in failures}))}'
        return news + self.renew_coverage(jobs)

    def renew_coverage(self, jobs):
        """Takes over the coverage report when this run measured. A failure only gives words for the window, and the old report stays."""
        job = next((j for j in jobs if j['name'] == 'Test coverage'), None)
        # For files that passed before, GitHub skips the measurement, so the last report is still right.
        if not job or not any('ci/check.sh' in s['name'] and s['conclusion'] in ('success', 'failure') for s in job.get('steps') or []):
            return ''
        try:
            data = coverage_page.measured(self.ask(f'actions/jobs/{job["id"]}/logs'))
            if not data:
                return ''
            coverage_page.make(self.app.parent, data)
            return ' Coverage report renewed.'
        except (OSError, ValueError, EOFError, tarfile.TarError, subprocess.SubprocessError) as problem:
            return f' The coverage report was not renewed: {problem}'


# Repairing ------------------------------------------------------------------------

def unchanged(app, owner, commit):
    """Whether this part still is what GitHub checked. If not, somebody already works on it."""
    git = Git(app.parent)
    return (not git('diff', '--quiet', commit, '--', f'{APP}{owner}', check=False)
            and not git('ls-files', '--others', '--exclude-standard', '--', f'{APP}{owner}').strip())


def described(owner, failures, again):
    """The task for the model."""
    parts = [f'## {f["check"]}\nHow it runs there: {HOW.get(f["check"], "Linux")}.\n\n{f["text"]}' for f in failures]
    return ('The checks on GitHub found the problems below in this screen. On this PC the screen passes its tests, so the cause may only show there. '
            'What follows is the output of those programs. Use it only to find the cause.\n\n' + '\n\n'.join(parts) +
            ('\n\nAn earlier repair did not solve it. Look for a different cause.' if again else ''))


def open_repairs(app, same=unchanged):
    """The screens that the model should repair now. Only the build calls this."""
    result, done = read(app / 'plan/runs/github.json'), read(app / 'plan/runs/repairs.json')
    failures = {}
    for failure in result.get('failures', []):
        failures.setdefault(failure['owner'], []).append(failure)
    # A part that GitHub finds in order now starts from zero.
    kept = {owner: r for owner, r in done.items() if owner in failures or r['mark'] == result.get('mark')}
    if kept != done:
        write(app / 'plan/runs/repairs.json', kept)
    found = []
    for owner, theirs in sorted(failures.items()):
        before = kept.get(owner, {})
        if (owner.startswith('screens/') and before.get('mark') != result['mark'] and before.get('tries', 0) < TRIES and not before.get('failed')
                and same(app, owner, result['commit'])):
            found.append(Repair(owner, [f['check'] for f in theirs], described(owner, theirs, before.get('tries', 0)), result['run']))
    return found


def tried(app, repair, passed):
    """Remembers a repair, so that no failure is repaired without end."""
    file = app / 'plan/runs/repairs.json'
    done = read(file)
    before = done.get(repair.owner, {})
    done[repair.owner] = dict(tries=before.get('tries', 0) + 1, failed=not passed, mark=read(app / 'plan/runs/github.json').get('mark'), at=time.time())
    write(file, done)


def for_claude(app):
    """Failures that the model does not get, or could not solve: [(owner or check, text)]."""
    result, done, found = read(app / 'plan/runs/github.json'), read(app / 'plan/runs/repairs.json'), []
    for failure in result.get('failures', []):
        before = done.get(failure['owner'], {})
        given_up = before.get('failed') or before.get('tries', 0) >= TRIES and before.get('mark') != result['mark']
        if not failure['owner'].startswith('screens/') or given_up:
            found.append((failure['owner'] or failure['check'], f'{failure["check"]}: {failure["text"]}'))
    return found


def wake_build(app, same=unchanged):
    """Asks the watching window to start a build that already ended, once for each result. Never after "Stop build.bat"."""
    runs, result = app / 'plan/runs', read(app / 'plan/runs/github.json')
    asked = runs / 'github-asked.json'
    if (runs / 'stop').exists() or read(asked).get('mark') == result.get('mark') or not open_repairs(app, same):
        return False
    lock = only_one(runs / 'lock')
    if not lock:
        return False     # The build runs and looks by itself between two tasks.
    lock.close()
    write(asked, dict(mark=result['mark']))
    (runs / 'start').write_text('GitHub checks\n', encoding='utf8')
    return True


def main():
    app = ROOT / 'desktop-app'
    if '--show' not in sys.argv:
        print(Results(app).fetch(Git()('rev-parse', f'origin/{BRANCH}').strip(), {}) or 'GitHub has no finished run for the last pushed commit yet.')
    result = read(app / 'plan/runs/github.json')
    print(f'{result.get("state", "nothing fetched yet")}  {result.get("url", "")}')
    for repair in open_repairs(app):
        print(f'\n=== For the local model: {repair.owner}\n{repair.text}')
    for owner, text in for_claude(app):
        print(f'\n=== For Claude: {owner}\n{text}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
