"""Commits and pushes each finished task to the branch "development". The rules are in desktop-app/docs/GIT.md.

Runs beside the build in its own window and looks at the progress file. It stages only the files of the finished task,
searches them for private data, and lets the local model describe them. The model never runs Git. This program never
forces a push, deletes anything, switches a branch or touches "main". It can be closed and started at any time.
It also fetches the results of the checks on GitHub (github_results.py), so that the build can repair what failed there.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import textwrap
import time
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_screens import only_one, tools                        # noqa: E402
from build_services import listed                                # noqa: E402
from engine import Engine, EngineError                           # noqa: E402
from library import ROOT, Agent, json_answer                     # noqa: E402
from project import NAME, PRIVATE, REPOSITORY                    # noqa: E402
from progress import QWEN                                        # noqa: E402

BRANCH = 'development'
APP = 'desktop-app/'
PLACES = (APP, '.github/', 'workflow/', 'README.md', 'LICENSE', 'AGENTS.md', '.gitignore', '.gitattributes')
KINDS = {'.cpp', '.hpp', '.qml', '.md', '.json', '.js', '.html', '.bat', '.py', '.txt', '.cmake', '.yml', '.svg', '.puml', '.webp', '.png', '.sh', '.ini', ''}
WORDS = 'private/words.txt'
SECRETS = re.compile(r'ghp_\w{20}|github_pat_\w{20}|\bsk-[\w-]{20}|AIza[\w-]{30}|ya29\.[\w-]{10}|GOCSPX-\w|-----BEGIN [A-Z ]*PRIVATE KEY|'
                     r'''(?i:password|secret|api_key|refresh_token)["']?\s*[:=]\s*["'](?!REPLACE)[^"'\s]{8,}["']''')
MAIL = re.compile(r'[\w.+-]+@(?!(?:[\w-]+\.)*(?:example|invalid|test)\b|example\.|users\.noreply\.github\.com)[\w-]+\.(?:com|net|org|de|nl|eu|io|eg|me|info|co)\b')
DIFF_CHARS = 120000


class Refused(Exception):
    """Nothing may be saved until a person has looked. The text says why and never shows a private value."""


class Git:
    def __init__(self, root=ROOT):
        self.root = root
        self.program = shutil.which('git') or r'C:\Program Files\Git\cmd\git.exe'

    def __call__(self, *arguments, text=None, check=True):
        flags = dict(creationflags=subprocess.CREATE_NO_WINDOW) if os.name == 'nt' else {}
        done = subprocess.run([self.program, *arguments], cwd=self.root, input=text.encode('utf8') if text is not None else None,
                              stdin=subprocess.DEVNULL if text is None else None, capture_output=True, timeout=600,
                              env={**os.environ, 'GIT_TERMINAL_PROMPT': '0'}, **flags)
        if check and done.returncode:
            raise subprocess.SubprocessError(f'git {arguments[0]}: ' + done.stderr.decode('utf8', 'replace').strip()[-400:])
        return done.stdout.decode('utf8', 'replace') if check else done.returncode


def private_texts(root):
    """Long texts, addresses and phone numbers from the private files."""
    missing = [place for place in PRIVATE if not (root / place).is_dir()]
    if missing:
        raise Refused(f'The private folder {missing[0]} was not found, so nothing can be compared with it.')
    files = [f for place in PRIVATE for f in (root / place).rglob('*.json')]
    texts, contacts = set(), set()

    def walk(value):
        if isinstance(value, dict):
            value = list(value.values())
        if isinstance(value, list):
            for part in value:
                walk(part)
        elif isinstance(value, str) and len(value.strip()) >= 40:
            texts.add(' '.join(value.split()))
    for file in files:
        raw = file.read_text(encoding='utf8', errors='replace')
        contacts |= set(re.findall(r'[\w.+-]+@[\w-]+\.[\w.]+\w', raw))
        contacts |= {re.sub(r'\D', '', p)[-8:] for p in re.findall(r'\+\d[\d ()/-]{8,}\d', raw)}
        try:
            walk(json.loads(raw))
        except ValueError:
            pass
    return texts, contacts


def private_words(root):
    """Names that the owner does not want to see in the program, such as companies. One for each line of a private file that may be missing."""
    file = root / WORDS
    words = [w.strip() for w in file.read_text(encoding='utf8').splitlines()] if file.is_file() else []
    return re.compile(r'(?<!\w)(?:' + '|'.join(map(re.escape, words)) + r')(?!\w)', re.I) if (words := [w for w in words if len(w) >= 3]) else None


def check_private(git, diff_arguments, places=PLACES):
    """Refuses a change with files from the wrong place, personal data or keys. The message names files, never values."""
    for path in git('diff', '--name-only', '--no-renames', '--diff-filter=d', '-z', *diff_arguments).split('\0'):
        if path and (not path.startswith(places) or Path(path).name != 'LICENSE' and Path(path).suffix.lower() not in KINDS):
            raise Refused(f'{path} is not a file that may go to GitHub.')
    texts, contacts = private_texts(git.root)
    words = private_words(git.root)
    file, added = '', {}
    for line in git('diff', '--no-renames', '--no-color', '-U0', *diff_arguments).splitlines():
        if line.startswith('+++ '):
            file = line[6:]
        elif line.startswith('+'):
            added.setdefault(file, []).append(line[1:])
    for file, lines in added.items():
        text = '\n'.join(lines)
        flat, digits = ' '.join(text.replace('\\n', ' ').replace('\\"', '"').split()), re.sub(r'[ ()/-]', '', text)
        if SECRETS.search(text):
            raise Refused(f'{file} seems to contain a password or key.')
        if MAIL.search(text) or any(c in (digits if c.isdigit() else text) for c in contacts if len(c) >= 8):
            raise Refused(f'{file} contains an e-mail address or phone number.')
        if any(t in flat for t in texts):
            raise Refused(f'{file} contains text from a private file.')
        if words and words.search(flat):
            raise Refused(f'{file} contains a word from {WORDS}.')


def visibility(opener=urllib.request.urlopen):
    """'private' or 'public', asked without signing in. Raises OSError without internet."""
    try:
        with opener(urllib.request.Request(f'https://api.github.com/repos/{REPOSITORY}', headers={'User-Agent': 'git-save'}), timeout=20) as reply:
            return 'public' if not json.loads(reply.read()).get('private') else 'private'
    except urllib.error.HTTPError as error:
        if error.code == 404:
            return 'private'
        raise OSError(f'GitHub answered with HTTP {error.code}') from None


# What is ready ----------------------------------------------------------------

def finished(plan, state, saved):
    """Finished tasks that are not saved yet: [(key, item, type and scope, paths)]."""
    ready = []
    for item in [i for g in plan['groups'] for i in g['items']]:
        record, name = state.get('items', {}).get(item['id'], {}), item['id']
        if item.get('screen') and record.get('repair') and f'{name}:{int(record["changed"])}' not in saved:
            ready.append((f'{name}:{int(record["changed"])}', dict(item, title=f'Repair {item["title"]} for GitHub', does=f'GitHub reported: {record["repair"]}'),
                          'fix(screens)', [f'{APP}screens/{name}']))
            continue
        if item.get('builder') not in QWEN:
            continue
        done = record.get('state') == 'built' or name == 'comments' and record.get('state') == 'stuck' and record.get('covers')
        key = f'{name}:{int(record.get("changed") or record.get("ended") or 0)}'
        if done and key not in saved:
            if item.get('screen'):
                ready.append((key, item, 'feat(screens)', [f'{APP}screens/{name}']))
            elif item['builder'] == 'service':
                if record.get('changed') and record.get('rechecked'):
                    kind, what = ('fix', 'Correct') if record['rechecked'] == 'code' else ('test', 'Test')
                    ready.append((key, dict(item, title=f'{what} {item["title"]} again', does='A second check with tests that were written from the specification alone'),
                                  f'{kind}({module_of(record)})', [APP + p for p in record['files']]))
                elif record.get('files'):     # Without them the service came with a commit of somebody else.
                    ready.append((key, item, f'feat({module_of(record)})', [APP + p for p in record['files']]))
            elif name == 'comments':
                ready.append((key, item, 'docs(code)', [APP + p for p in ('libs', 'apps', *(f'screens/{s}' for s in built_screens(plan, state)))]))
            else:
                ready.append((key, item, 'docs(design)', [APP + 'docs/design']))
        if item.get('done') and f'{name}:accepted' not in saved:
            ready.append((f'{name}:accepted', dict(item, title=f'Accept {item["title"]}'), 'docs(plan)', [APP + p for p in ('plan/plan.json', 'plan/plan.js', 'plan/pictures')]))
    return ready


def built_screens(plan, state):
    return [i['id'] for g in plan['groups'] for i in g['items'] if i.get('screen') and (i.get('done') or state.get('items', {}).get(i['id'], {}).get('state') == 'built')]


def screen_list(text, names):
    """screens/CMakeLists.txt with finished screens only, because the next one may already stand in the real file."""
    return ''.join(line for line in text.splitlines(True) if not (m := re.match(r'add_subdirectory\((\w+)\)', line)) or m[1] in names)


def module_of(record):
    """The module of a finished service. Its files are saved as libs/<module>/src/Name.cpp."""
    return record['files'][0].split('/')[1]


# The message ------------------------------------------------------------------

def message(head, item, record, stat, told):
    """The full commit message. told is the model's description, or None."""
    told = told if isinstance(told, dict) else {}
    line = lambda text: ' '.join(str(text).split())
    summary = line(told.get('summary') or '').rstrip('.')
    if not summary or len(f'{head}: {summary}') > 72:
        summary = item['title'] if item['title'].startswith(('Accept', 'Repair', 'Correct ', 'Test ')) else f'Add {item["title"]}'
    fill = lambda text, first='', rest='': textwrap.fill(line(text), 72, initial_indent=first, subsequent_indent=rest, break_long_words=False, break_on_hyphens=False)
    parts = [f'{head}: {summary}'[:72], fill(told.get('why') or f'{item["title"]}: {item["does"]}.')]
    points = [c for c in told.get('changes') or [] if isinstance(c, str) and c.strip()] or [f'{path} ({change})' for path, change in stat]
    parts.append('Changes:\n' + '\n'.join(fill(p, '- ', '  ') for p in points[:20]))
    checks = []
    if record.get('tests'):
        checks.append(f'The app builds without warnings. All tests pass, with {record["tests"]} test cases and {record["checks"]} checks for this {"service" if item.get("builder") == "service" else "screen"}')
    if item.get('builder') == 'service':
        checks.append('The given examples and the hidden ones match')
    if 'remarks' in record:
        programs = 'clang-tidy' if item.get('builder') == 'service' else 'clang-tidy and qmllint'
        checks.append(f'{programs}: {record.get("corrected", 0)} findings corrected, {record["remarks"]} left, {record["serious"]} of them possible mistakes')
    if record.get('specified'):
        checks.append(f'{record["specified"]} tests were written from the specification without seeing the code. {record.get("contradicted", 0)} of them showed a mistake')
    if record.get('faults'):
        checks.append(f'Its tests noticed {record["noticed"]} of {record["faults"]} deliberate faults')
    if item['id'] == 'comments' and record.get('covers'):
        checks.append('Only comment lines were added. The app was built and tested after each module: ' + ', '.join(record['covers']))
    elif item.get('builder') == 'docs' and not item['title'].startswith('Accept'):
        checks.append('A program compared the names in the text with the source code')
    if record.get('note'):
        checks.append(record['note'])
    if checks:
        parts.append('Checks:\n' + '\n'.join(fill(c, '- ', '  ') for c in checks))
    parts.append('Files:\n' + '\n'.join(f'- {path} ({change})' for path, change in stat[:40]) + (f'\n- and {len(stat) - 40} more' if len(stat) > 40 else ''))
    return '\n\n'.join(parts) + '\n'


def described(item, diff, connect=Engine):
    """The local model's description, or None. Statements about classes that are not in the change are left out."""
    try:
        agent, engine = Agent('cpp', 'change-describer'), connect()
        engine.notice = lambda _: None
        answer, _ = engine.ask([dict(role='system', content=agent.instructions),
                                dict(role='user', content=f'Task: {item["title"]}. {item["does"]}.\n\n{diff[:DIFF_CHARS]}')], agent.answer_tokens, agent.effort)
        told = json_answer(answer)
    except (EngineError, ValueError, OSError):
        return None
    known = lambda text: all(word in diff for word in re.findall(r'\b[A-Z][a-z]+(?:[A-Z][a-z]+)+\b', str(text)))
    told['changes'] = [c for c in told.get('changes') or [] if known(c)] if isinstance(told.get('changes'), list) else []
    for part in ('summary', 'why'):
        if not isinstance(told.get(part), str) or not known(told[part]):
            told[part] = ''
    return told


# Saving -----------------------------------------------------------------------

class Saver:
    def __init__(self, root=ROOT, say=print, describe=described, visible=visibility):
        self.git, self.say, self.describe, self.visible = Git(root), say, describe, visible
        self.app = root / 'desktop-app'
        self.file = self.app / 'plan/runs/git.json'
        try:
            self.memory = json.loads(self.file.read_text(encoding='utf8'))
        except (OSError, ValueError):
            self.memory = {}
        self.memory.setdefault('saved', [])

    def note(self, **facts):
        self.memory.update(facts, at=time.time())
        self.file.write_text(json.dumps(self.memory, indent=1), encoding='utf8')

    def commit(self, item, head, paths, record, names):
        """One commit with only these paths. False when they contain nothing new."""
        git = self.git
        if git('diff', '--cached', '--quiet', check=False):
            raise Refused('Other changes are already staged. Commit or unstage them first.')
        try:
            git('add', '--', *[p for p in paths if (git.root / p).exists()])
            if item.get('screen') and head.startswith('feat'):
                listing = f'{APP}screens/CMakeLists.txt'
                text = screen_list((git.root / listing).read_text(encoding='utf8'), names)
                self.stage(listing, text)
            if item.get('builder') == 'service' and head.startswith(('feat', 'fix', 'test')):
                # The real list may already name the next service, so this one is added to the list of the last commit.
                module = module_of(record)
                listing, inside = f'{APP}libs/{module}/CMakeLists.txt', [p.split('/', 2)[2] for p in record['files']]
                self.stage(listing, listed(git('show', f'HEAD:{listing}'), item['name'], module, inside, True))
            if not git('diff', '--cached', '--quiet', check=False):
                return False
            check_private(git, ['--cached'])
            stat = [(p, f'+{a} -{d}') for a, d, p in (line.split('\t') for line in git('diff', '--cached', '--no-renames', '--numstat').splitlines())]
            told = None if head == 'docs(plan)' else self.describe(item, git('diff', '--cached', '--no-color'))
            text = message(head, item, record, stat, told)
            if SECRETS.search(text) or MAIL.search(text):
                text = message(head, item, record, stat, None)
            git('commit', '-F', '-', text=text)
            return True
        except BaseException:
            git('reset', '-q', check=False)    # Only empties the staging area. The files stay as they are.
            raise

    def stage(self, path, text):
        """Stages a file with this text. The real file stays as it is."""
        git = self.git
        git('update-index', '--cacheinfo', '100644,' + git('hash-object', '-w', '--stdin', text=text).strip() + ',' + path)

    def push(self):
        """Pushes new commits after a last look at all of them. Returns whether anything was sent."""
        git = self.git
        known = not git('rev-parse', '--verify', '--quiet', f'refs/remotes/origin/{BRANCH}', check=False)
        base = f'origin/{BRANCH}' if known else 'origin/main'
        if not known and git('rev-parse', '--verify', '--quiet', 'refs/remotes/origin/main', check=False):
            raise Refused('The commits are only on this PC. Create the repository on GitHub and push "main" and "development" once.')
        if git('rev-list', '--count', f'{base}..{BRANCH}').strip() == '0':
            return False
        if not re.fullmatch(rf'(?:https://(?:[\w-]+@)?github\.com/|git@github\.com:){REPOSITORY}(?:\.git)?', git('remote', 'get-url', '--push', 'origin').strip()):
            raise Refused('The address of the repository is not the expected one.')
        if self.visible() != 'private':
            raise Refused('The repository on GitHub is public. Make it private first.')
        for commit in git('rev-list', f'{base}..{BRANCH}').split():
            check_private(git, [f'{commit}^', commit])
        git('push', 'origin', f'refs/heads/{BRANCH}:refs/heads/{BRANCH}')
        return True

    def renew_page(self):
        """Makes the documentation page from the new state. A failure only gives a line here, and the old page stays."""
        maker = self.app / 'docs/make_page.py'
        if not maker.is_file():
            return
        flags = dict(creationflags=subprocess.CREATE_NO_WINDOW | subprocess.BELOW_NORMAL_PRIORITY_CLASS) if os.name == 'nt' else {}
        try:
            done = subprocess.run([sys.executable, '-I', '-B', str(maker)], cwd=self.app, stdin=subprocess.DEVNULL, capture_output=True, timeout=900, **flags)
            words = (done.stderr if done.returncode else done.stdout).decode('utf8', 'replace').strip().split('\n')[0]
        except (OSError, subprocess.SubprocessError) as problem:
            done, words = None, str(problem)
        self.say('Documentation page renewed.' if done and not done.returncode else f'The documentation page was not renewed: {words[:300]}')

    def look(self):
        """One round: commit what is finished, then push. A problem is noted and tried again at the next round."""
        try:
            if self.git('symbolic-ref', '--short', 'HEAD').strip() != BRANCH:
                raise Refused(f'The current branch is not "{BRANCH}".')
            plan = json.loads((self.app / 'plan/plan.json').read_text(encoding='utf8'))
            state = json.loads((self.app / 'plan/runs/state.json').read_text(encoding='utf8'))
            tasks = finished(plan, state, self.memory['saved'])
            for key, item, head, paths in tasks:
                done = self.commit(item, head, paths, state['items'].get(item['id'], {}), built_screens(plan, state))
                self.note(saved=[*self.memory['saved'], key])
                if done:
                    self.say('Committed: ' + self.git('log', '-1', '--format=%s').strip())
            if self.push():
                self.say('Pushed to GitHub.')
                self.note(pushed=self.git('rev-parse', BRANCH).strip())
            if self.memory.get('problem'):
                self.note(problem='')
            if tasks:
                self.renew_page()
            return ''
        except (Refused, OSError, ValueError, subprocess.SubprocessError) as problem:
            if str(problem) != self.memory.get('problem'):
                self.say(f'Not saved: {problem}')
                self.note(problem=str(problem))
            return str(problem)


def start_beside(program=__file__):
    """Opens the save window, or that of another program. A second one closes by itself."""
    if os.name == 'nt' and (ROOT / '.git').exists():
        window = subprocess.STARTUPINFO()
        window.dwFlags, window.wShowWindow = subprocess.STARTF_USESHOWWINDOW, 7      # minimised, without taking the keyboard
        subprocess.Popen([sys.executable, '-I', '-B', '-u', program], creationflags=subprocess.CREATE_NEW_CONSOLE, startupinfo=window)


def main():
    lock = only_one(ROOT / 'desktop-app/plan/runs/git-lock')
    if not lock:
        return 0
    if os.name == 'nt':
        os.system(f'title {NAME} - saving to GitHub')
    print('Finished tasks are committed to "development" and pushed to GitHub. Closing this window does not stop the build.')
    import github_results   # Needs this module itself, so it is loaded late.
    say = lambda text: print(time.strftime('%H:%M  ') + text)
    saver, results, started_with = Saver(say=say), github_results.Results(ROOT / 'desktop-app'), tools()
    while tools() == started_with:
        problem = saver.look()
        try:
            pushed = not saver.git('rev-parse', '--verify', '--quiet', f'refs/remotes/origin/{BRANCH}', check=False)
            news = results.look(saver.git('rev-parse', f'origin/{BRANCH}').strip()) if pushed else ''
            if news:
                say(news)
            if github_results.wake_build(results.app):
                say('The build starts again to repair what GitHub found.')
        except (OSError, ValueError, KeyError, subprocess.SubprocessError) as reason:
            say(f'The results on GitHub could not be read: {reason}')
        time.sleep(300 if problem else 30)
    lock.close()       # The programs were updated. A new window goes on with them.
    start_beside()


if __name__ == '__main__':
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        pass
