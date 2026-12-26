"""Records progress and feeds "desktop-app/Development progress.html", which reads the status file every few seconds."""
import json
import re
import time

# How far one screen is when a step begins. Rough on purpose: a repair or a fresh start can take it back.
SHARES = ((r'Writing the model', .05), (r'Writing the rules', .1), (r'Writing the page', .2), (r'Compiling', .35), (r'Testing$|Repairing', .5), (r'Reviewing', .65),
          (r'Checking the tests', .75), (r'Improving', .8), (r'Analysing|Correcting what', .9), (r'Taking pictures', .95), (r'(Writing|Correcting) the document', .4),
          (r'(Explaining|Testing|Checking) the (code|explained|design)', .5))


QWEN = ('local', 'service', 'docs')   # The kinds of tasks in plan.json that the local model does.


class Status:
    def __init__(self, app_dir):
        self.dir = app_dir
        self.plan = json.loads((app_dir / 'plan/plan.json').read_text(encoding='utf8'))
        self.folder = app_dir / 'plan/runs'
        self.folder.mkdir(parents=True, exist_ok=True)
        self.file = self.folder / 'state.json'
        self.write_plan_script()
        try:
            self.state = json.loads(self.file.read_text(encoding='utf8'))
        except (OSError, ValueError):
            self.state = {}
        self.state.setdefault('items', {})
        self.state.setdefault('log', [])
        self.last_live = 0
        self.say = lambda text: None

    # Plan --------------------------------------------------------------------

    def write_plan_script(self):
        """The page may not read JSON files itself, so the plan is also kept as a small script."""
        script = f'showPlan({json.dumps(self.plan, ensure_ascii=False, separators=(",", ":"))})\n'
        copy = self.dir / 'plan/plan.js'
        if not copy.is_file() or copy.read_text(encoding='utf8') != script:
            copy.write_text(script, encoding='utf8', newline='\n')

    def save_plan(self):
        (self.dir / 'plan/plan.json').write_text(json.dumps(self.plan, indent=1, ensure_ascii=False) + '\n', encoding='utf8', newline='\n')
        self.write_plan_script()

    def item(self, name):
        return next(i for g in self.plan['groups'] for i in g['items'] if i['id'] == name)

    def screens(self):
        return [i for g in self.plan['groups'] for i in g['items'] if i.get('screen')]

    def uses_png(self, name):
        """Pictures taken on this PC are PNG files. An older WebP picture is replaced."""
        self.item(name)['picture'] = 'png'
        for theme in ('light', 'dark'):
            (self.dir / f'plan/pictures/{name}-{theme}.webp').unlink(missing_ok=True)
        self.save_plan()

    def accept(self, name):
        """A person looked at the screen and is content with it."""
        for theme in ('light', 'dark'):
            picture = self.folder / name / f'{theme}.png'
            if picture.is_file():
                target = self.dir / f'plan/pictures/{name}-{theme}.png'
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(picture.read_bytes())
        self.item(name)['done'] = True
        self.uses_png(name)
        self.log(name, 'Accepted')

    # What to build next -----------------------------------------------------

    @staticmethod
    def local(plan):
        """Screens and backend services."""
        return [i for group in plan['groups'] for i in group['items'] if i.get('builder') in ('local', 'service') and not i.get('done')]

    def local_items(self):
        return self.local(self.plan)

    def ready(self, item):
        """Whether everything the task needs is finished. Tasks of Claude have their state in the plan."""
        items = {i['id']: i for g in self.plan['groups'] for i in g['items']}
        finished = lambda i: i.get('done') or (i.get('work') or self.state['items'].get(i['id'], {})).get('state') in ('built', 'done')
        return all(finished(items[needed]) for needed in item.get('after') or [] if needed in items)

    def waiting(self, only=None, retry=False):
        """Tasks for the local model that can start now, in plan order. One that was set aside gets a second chance after the others."""
        items = self.local_items()
        if only:
            items = [i for i in items if i['id'] == only]
            if not items:
                raise SystemExit(f'"{only}" is not a planned screen that still needs building.')
            return items
        items = [i for i in items if self.ready(i)]
        fresh = [i for i in items if self.of(i['id']).get('state') not in ('built', 'stuck')]
        return fresh + [i for i in items if self.of(i['id']).get('state') == 'stuck' and (retry or not self.of(i['id']).get('second'))]

    def of(self, item):
        return self.state['items'].setdefault(item, {}) if item else {}

    # Progress ----------------------------------------------------------------

    def engine(self, model, context):
        self.state['engine'] = dict(model=model, context=context)
        self.write()

    def start(self, item):
        self.state['items'][item] = dict(state='working', started=time.time(), read=0, wrote=0, model_seconds=0, repairs=0)
        self.log(item, 'Started')

    def step(self, item, text):
        self.state['now'] = dict(item=item, step=text, since=time.time())
        if item:
            self.of(item)['step'] = text
            self.of(item)['repairs'] = self.of(item).get('repairs', 0) + text.startswith('Repairing')
        self.log(item, text)

    def part(self, number, of):
        """How far a long step without the model is, so that the page shows a sign of life."""
        self.state['now']['part'] = [number, of]
        self.write()

    def live(self, counts, started):
        if time.time() - self.last_live < 1 or 'now' not in self.state:
            return
        self.last_live = time.time()
        self.state['now'].update(counts, answering=started)
        self.write()

    def spent(self, item, stats):
        record = self.of(item)
        for key, value in (('read', stats['read']), ('wrote', stats['wrote']), ('model_seconds', stats['seconds'])):
            record[key] = round(record.get(key, 0) + value, 1)
        self.state['speed'] = stats['speed']
        self.write()

    def problem(self, item, text):
        self.of(item)['problem'] = text[:1500]
        self.write()

    def note(self, item, **facts):
        self.of(item).update(facts)
        self.write()

    def finish(self, item, note=''):
        record = self.of(item)
        record.pop('problem', None)
        record.update(state='built', ended=time.time(), step='', note=note)
        self.log(item, 'Built and tested' + (f'. {note}' if note else ''))

    def stuck(self, item, text):
        self.of(item).update(state='stuck', ended=time.time(), step='', problem=text[:1500])
        self.log(item, 'Set aside')

    def interrupted(self, item):
        self.state['items'].pop(item, None)
        self.log(item, 'Stopped before it was finished')

    def idle(self, text):
        self.state['now'] = dict(item=None, step=text, since=time.time(), idle=True)
        self.log(None, text)

    def log(self, item, text):
        title = next((i.get('title', item) for g in self.plan['groups'] for i in g['items'] if i['id'] == item), None)
        self.say(f'{title}: {text}' if title else text)
        self.state['log'] = ([dict(at=time.time(), item=item, text=text)] + self.state['log'])[:40]
        self.write()

    def overall(self):
        """The queue of the local model in numbers, for the progress bar."""
        items = [i for g in self.plan['groups'] for i in g['items'] if i.get('builder') in QWEN and not i.get('done')]
        states = [self.state['items'].get(i['id'], {}) for i in items]
        built, aside = (sum(s.get('state') == kind for s in states) for kind in ('built', 'stuck'))
        step = next((s.get('step') or '' for s in states if s.get('state') == 'working'), '')
        share = next((part for words, part in SHARES if re.match(words, step)), 0)
        return dict(total=len(items), built=built, aside=aside, percent=round(100 * (built + aside + share) / len(items)) if items else 100)

    # Output ------------------------------------------------------------------

    def write(self):
        self.state['updated'] = time.time()
        self.state['overall'] = self.overall()
        self._replace(self.file, json.dumps(self.state, indent=1))
        # "<" is escaped so that compiler output can never close the script element.
        data = json.dumps(self.state).replace('<', '\\u003c')
        self._replace(self.folder / 'status.js', f'showState({data})\n')

    @staticmethod
    def _replace(path, text):
        temporary = path.with_suffix('.tmp')
        temporary.write_text(text, encoding='utf8')
        for _ in range(5):
            try:
                temporary.replace(path)
                return
            except PermissionError:   # The browser is reading the old file at this moment.
                time.sleep(.05)
