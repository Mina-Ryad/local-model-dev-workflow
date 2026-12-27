"""Watches the build from outside. Starts it again when its program is gone or hangs, without using the model or the network.

A failure that the build notices is handled by the build itself (keep_going). This window is for what it cannot notice.
"""
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import save_to_git                                               # noqa: E402
from build_screens import alert, only_one, tools                 # noqa: E402
from project import NAME, ROOT                                         # noqa: E402
from progress import QWEN                                        # noqa: E402

START = ROOT / 'desktop-app/Start build without asking.bat'
QUIET = 45 * 60      # Seconds without any sign of life. A request to the model may take 30 minutes.
MOST_STARTS = 3      # Starts without one more finished task. After that a person or Claude has to look.
# Only the programs of this project. The start files name them with the full path, because another project can run at the same time.
OURS = re.compile(r'(?<!\w)' + re.escape(str(ROOT)) + r'\\desktop-app\\(?:\.\.\\workflow\\kit\\(?:build_screens|write_docs|watch)\.py|'
                  r'(?:Start build without asking|Build screens with local AI|Watch the model think)\.bat)', re.I)


def read(path):
    try:
        return json.loads(path.read_text(encoding='utf8'))
    except (OSError, ValueError):
        return {}


def programs():
    """Command windows and Python programs, as (process id, command line)."""
    look = ("Get-CimInstance Win32_Process -Filter \"Name='python.exe' OR Name='cmd.exe'\" | "
            "Select-Object ProcessId,CommandLine | ConvertTo-Json -Compress")
    text = subprocess.run(['powershell', '-NoProfile', '-Command', look], capture_output=True, text=True, timeout=60).stdout
    found = json.loads(text or '[]')
    return [(p['ProcessId'], p['CommandLine'] or '') for p in (found if isinstance(found, list) else [found])]


def end(number):
    subprocess.run(['taskkill', '/F', '/PID', str(number)], capture_output=True)


class Keeper:
    def __init__(self, app, start, listing=programs, close=end, tell=alert, clock=time.time, say=print):
        self.runs, self.plan_file, self.plan = app / 'plan/runs', app / 'plan/plan.json', read(app / 'plan/plan.json')
        self.start_file, self.listing, self.close, self.tell, self.clock, self.say = start, listing, close, tell, clock, say
        self.tidied = False  # Whether the windows were closed after the file "stop" appeared.
        self.absent = 0      # Looks in a row without a build. One look can fall between two of its programs.

    def running(self):
        lock = only_one(self.runs / 'lock')
        if lock:
            lock.close()
        return not lock

    def states(self, state):
        """The state of each task that this build does. A task that still waits for another one is left out."""
        everything = {i['id']: i for g in self.plan.get('groups', []) for i in g['items']}
        found = lambda i: state.get('items', {}).get(i, {}).get('state')
        finished = lambda i: i.get('done') or (i.get('work') or {}).get('state', found(i['id'])) in ('built', 'done')
        items = [i['id'] for i in everything.values() if i.get('builder') in QWEN
                 and all(finished(everything[needed]) for needed in i.get('after') or [] if needed in everything)]
        return {i: state.get('items', {}).get(i, {}).get('state') for i in items}

    def hangs(self, state):
        now = state.get('now') or {}
        if now.get('idle') or 'Load the model' in now.get('step', ''):
            return False     # It waits for a person or for Claude, and says so.
        signs = [p.stat().st_mtime for p in (self.runs / 'state.json', self.runs / 'live.txt') if p.exists()]
        return bool(signs) and self.clock() - max(signs) > QUIET

    def look(self):
        """One look. Returns what was done, or an empty text."""
        state, asked, held = read(self.runs / 'state.json'), (self.runs / 'start').exists(), (self.runs / 'stop').exists()
        self.plan = read(self.plan_file) or self.plan     # Claude may have finished a task, so that others can start.
        states, now = self.states(state), state.get('now') or {}
        self.tidied = self.tidied and held
        if self.running():
            self.absent = 0
            if held:
                self.stop_programs()
                self.tidied = True
                return 'The build was stopped, as asked'
            return self.again(states, 'The build gave no sign of life') if self.hangs(state) else ''
        self.absent += 1
        if held and not asked and self.absent >= 2 and not self.tidied:
            self.tidied = True     # The build had ended before. Its windows wait for a key and would stay open.
            return 'The windows of the build were closed, as asked' if self.stop_programs() else ''
        if self.absent < 2 or not state or held and not asked:
            return ''
        if asked:
            (self.runs / 'keeper.json').unlink(missing_ok=True)
            (self.runs / 'start').unlink()
            return self.again(states, 'Asked to start')
        if now.get('step', '').startswith('Stopped by you') or all(s in ('built', 'stuck') for s in states.values()):
            return ''
        return self.again(states, 'The build was gone')

    def stop_programs(self):
        """Ends the programs of the build and closes their windows. Returns how many there were."""
        found = [number for number, line in self.listing() if OURS.search(line)]
        for number in found:
            self.close(number)
        return len(found)

    def again(self, states, reason):
        built, known = sum(s == 'built' for s in states.values()), read(self.runs / 'keeper.json')
        starts = known.get('starts', 0) if known.get('built') == built else 0
        if starts >= MOST_STARTS:
            if not known.get('told'):
                self.note(built, starts, told=True)
                self.tell(f'{reason}, also after {starts} new starts. Claude has to look at it.')
            return ''
        self.stop_programs()
        self.note(built, starts + 1)
        self.absent = 0
        self.start_file()
        return f'{reason}. Started again ({starts + 1} of {MOST_STARTS})'

    def note(self, built, starts, told=False):
        known = read(self.runs / 'keeper.json')
        log = [*known.get('log', []), dict(at=self.clock(), starts=starts, told=told)][-20:]
        (self.runs / 'keeper.json').write_text(json.dumps(dict(built=built, starts=starts, told=told, log=log), indent=1), encoding='utf8')


def start_beside():
    save_to_git.start_beside(__file__)


def main():
    lock = only_one(ROOT / 'desktop-app/plan/runs/keeper-lock')
    if not lock:
        return 0
    if os.name == 'nt':
        os.system(f'title {NAME} - keeps the build running')
    print('This window starts the build again when it is gone or hangs. To stop the build on purpose, use "Stop build.bat".')
    keeper, started_with = Keeper(ROOT / 'desktop-app', lambda: os.startfile(START)), tools()
    while tools() == started_with:
        try:
            done = keeper.look()
            if done:
                print(time.strftime('%H:%M  ') + done)
        except (OSError, ValueError, subprocess.SubprocessError) as problem:
            print(time.strftime('%H:%M  ') + f'This look failed: {problem}')
        time.sleep(60)
    lock.close()       # The programs were updated. A new window goes on with them.
    start_beside()


if __name__ == '__main__':
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        pass
