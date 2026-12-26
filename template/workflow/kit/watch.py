"""Shows live how the local model reasons and answers. It only reads files, so it can be closed and opened at any time."""
import json
import os
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from live import SAID, THOUGHT                                   # noqa: E402

RUNS = Path(__file__).resolve().parents[2] / 'desktop-app/plan/runs'
GREY, BOLD, PLAIN = '\x1b[90m', '\x1b[1;36m', '\x1b[0m'


def bar(percent, width=30):
    full = round(width * percent / 100)
    return '[' + '#' * full + '-' * (width - full) + f'] {percent}%'


def summary(state, plan, now=None):
    """(headline, one line for the window title) from the progress file."""
    step, total = state.get('now') or {}, state.get('overall') or {}
    titles = {i['id']: i['title'] for g in plan['groups'] for i in g['items']}
    task = (titles[step['item']] + ': ' if step.get('item') in titles else '') + step.get('step', 'Waiting for the build to start')
    pace = step.get('pace') or state.get('speed')
    speed = f'{pace:.0f} tokens/s' if pace and not step.get('idle') else ''
    quiet = (now or time.time()) - state.get('updated', 0)
    health = 'NOT RUNNING' if not step or step.get('idle') else 'STOPPED?' if quiet > 2400 else 'OK'
    count = f"{total.get('built', 0)} of {total.get('total', 0)} tasks finished"
    if total.get('aside'):
        count += f", {total['aside']} set aside"
    parts = [health, bar(total.get('percent', 0)), count, speed]
    return f'{task}\n  ' + '   '.join(p for p in parts if p), ' | '.join(p for p in (health, f"{total.get('percent', 0)}%", speed, task) if p)


def paint(text):
    """Reasoning in grey, answers in the normal colour."""
    return text.replace(THOUGHT, f'\n{BOLD}The model is thinking{PLAIN}\n{GREY}').replace(SAID, f'{PLAIN}\n\n{BOLD}The model is answering{PLAIN}\n')


def read(path):
    try:
        return json.loads(path.read_text(encoding='utf8'))
    except (OSError, ValueError):
        return None


def follow(path, place):
    """New text since the last look. A shorter file means that a new run began."""
    try:
        size = path.stat().st_size
        if size < place:
            place = 0
        with open(path, 'rb') as file:
            file.seek(place)
            data = file.read()
    except OSError:
        return '', place
    whole = len(data)
    while whole and whole > len(data) - 4:   # A letter can be cut in the middle of its bytes.
        try:
            return data[:whole].decode('utf8'), place + whole
        except UnicodeDecodeError:
            whole -= 1
    return data.decode('utf8', errors='replace'), place + len(data)


def newest(path, me=None):
    """The mark of the newest window. Each start of the build opens one, and the older one then closes."""
    try:
        if me:
            path.write_text(me, encoding='utf8')
        return path.read_text(encoding='utf8')
    except OSError:
        return ''


def main():
    os.system('')   # Turns on colours in older Windows consoles.
    sys.stdout.reconfigure(encoding='utf8', errors='replace')
    plan = read(RUNS.parent / 'plan.json') or dict(groups=[])
    print('This window shows what the model thinks and writes. Closing it does not stop the build.')
    try:
        place = max(0, (RUNS / 'live.txt').stat().st_size - 4000)
    except OSError:
        place = 0
    shown, colour, state, me = None, PLAIN, {}, f'{os.getpid()} {time.time()}'
    newest(RUNS / 'watch', me)
    while newest(RUNS / 'watch') in (me, ''):
        state = read(RUNS / 'state.json') or state
        headline, title = summary(state, plan)
        sys.stdout.write(f'\x1b]0;{re.sub(r"[^ -~]", " ", title)}\x07')
        step = state.get('now') or {}
        if (step.get('item'), step.get('step')) != shown:
            shown = step.get('item'), step.get('step')
            print(f'{PLAIN}\n\n{BOLD}{time.strftime("%H:%M")}  {headline}{PLAIN}\n{colour}', end='')
        text, place = follow(RUNS / 'live.txt', place)
        if text:
            last = max(text.rfind(THOUGHT), text.rfind(SAID))
            colour = colour if last < 0 else GREY if text[last] == THOUGHT else PLAIN
            sys.stdout.write(paint(text))
        sys.stdout.flush()
        time.sleep(.4)


if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        pass
