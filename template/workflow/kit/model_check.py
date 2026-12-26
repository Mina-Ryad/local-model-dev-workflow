"""Measure the local model that is loaded now: real context, speed at each size, prompt reuse, two requests at once, review quality.

Talks only to 127.0.0.1. Sends public project source and the synthetic cases below, never private data.
Run it once per model. Each run is saved, and the last table compares every model measured so far.
"""
import argparse, json, random, re, sys, threading, time, urllib.error, urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
BASE = HERE.parents[1] / 'desktop-app'
OUT = BASE / 'plan/runs/model_check'
OPEN = urllib.request.build_opener(urllib.request.ProxyHandler({}))
try:
    import psutil
except ImportError:
    psutil = None

# (name, code, line of the planted defect or 0 when the code is correct)
CASES = [
 ('dangling view', 'QStringView label() {\n    QString text = QStringLiteral("ready");\n    return QStringView(text);\n}', 3),
 ('off by one', 'int total(const std::vector<int>& v) {\n    int sum = 0;\n    for (std::size_t i = 0; i <= v.size(); ++i)\n        sum += v[i];\n    return sum;\n}', 3),
 ('no virtual destructor', 'struct Port {\n    virtual int read() = 0;\n};\nstruct File : Port { std::string name; int read() override { return 1; } };\nvoid close(Port* p) { delete p; }', 5),
 ('inverted check', 'Result<int> parse(const QString& s) {\n    bool ok = false;\n    const int n = s.toInt(&ok);\n    if (ok) return fail(ErrorClass::MalformedInput);\n    return success(n);\n}', 4),
 ('erase in loop', 'void prune(std::vector<int>& v) {\n    for (auto it = v.begin(); it != v.end(); ++it)\n        if (*it < 0)\n            v.erase(it);\n}', 4),
 ('lost lock', 'void Log::append(Entry e) {\n    std::lock_guard<std::mutex>(m_mutex);\n    m_entries.push_back(std::move(e));\n}', 2),
 ('use after move', 'void add(std::vector<QString>& out, QString id) {\n    out.push_back(std::move(id));\n    qInfo() << "added" << id;\n}', 3),
 ('unsigned underflow', 'bool hasGap(const std::vector<int>& v) {\n    for (std::size_t i = 0; i < v.size() - 1; ++i)\n        if (v[i + 1] - v[i] > 1) return true;\n    return false;\n}', 2),
 ('correct sum', 'int total(const std::vector<int>& v) {\n    int sum = 0;\n    for (const int n : v)\n        sum += n;\n    return sum;\n}', 0),
 ('correct lock', 'void Log::append(Entry e) {\n    const std::lock_guard<std::mutex> guard(m_mutex);\n    m_entries.push_back(std::move(e));\n}', 0),
 ('correct parse', 'Result<int> parse(const QString& s) {\n    bool ok = false;\n    const int n = s.toInt(&ok);\n    if (!ok) return fail(ErrorClass::MalformedInput);\n    return success(n);\n}', 0),
 ('correct erase', 'void prune(std::vector<int>& v) {\n    v.erase(std::remove_if(v.begin(), v.end(), [](int n) { return n < 0; }), v.end());\n}', 0),
 ('correct destructor', 'struct Port {\n    virtual ~Port() = default;\n    virtual int read() = 0;\n};\nstruct File final : Port { int read() override { return 1; } };\nvoid close(std::unique_ptr<Port> p) { p.reset(); }', 0),
 ('correct gap', 'bool hasGap(const std::vector<int>& v) {\n    for (std::size_t i = 1; i < v.size(); ++i)\n        if (v[i] - v[i - 1] > 1) return true;\n    return false;\n}', 0),
]

def get(url, key=''):
    req = urllib.request.Request(url, headers={'Authorization': 'Bearer ' + key} if key else {})
    with OPEN.open(req, timeout=6) as r:
        return json.loads(r.read().decode('utf8'))

def find_engine():
    """The model loaded in Strata Desktop."""
    for f in sorted((Path.home() / '.strata/data/native-instances').glob('*.json')):
        try:
            cfg = json.loads(f.read_text(encoding='utf8'))
            if cfg.get('host', '127.0.0.1') != '127.0.0.1' or not cfg.get('port'):
                continue
            url = f"http://127.0.0.1:{int(cfg['port'])}/v1"
            data = get(url + '/models', cfg.get('api_key', ''))['data']
            if data and all(m.get('status', {}).get('value', 'loaded') == 'loaded' for m in data):
                return url, cfg.get('api_key', ''), data[0], data[0]['id']
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return None

def context_of(model):
    for source in (model, model.get('meta') or {}):
        for k in ('context_length', 'max_context', 'n_ctx', 'context_window', 'max_model_len', 'n_ctx_train'):
            if isinstance(source.get(k), int):
                return source[k]
    return 0

class Watch(threading.Thread):
    """Lowest free RAM and total disk reads on the whole computer while a request runs."""
    def __init__(self):
        super().__init__(daemon=True)
        self.done, self.low = threading.Event(), None
        self.start_bytes = psutil.disk_io_counters().read_bytes if psutil else 0
    def run(self):
        while psutil and not self.done.is_set():
            free = psutil.virtual_memory().available / 2**30
            self.low = free if self.low is None else min(self.low, free)
            self.done.wait(.5)
    def stop(self):
        self.done.set()
        if self.is_alive():
            self.join(2)
        read = (psutil.disk_io_counters().read_bytes - self.start_bytes) / 2**20 if psutil else None
        return dict(free_ram_gb=round(self.low, 1) if self.low is not None else None, disk_read_mb=round(read) if read is not None else None)

def ask(engine, prompt, limit=4000):
    url, key, model, _ = engine
    body = json.dumps(dict(model=model['id'], messages=[dict(role='user', content=prompt)], temperature=.15, max_tokens=limit,
                           stream=True, stream_options=dict(include_usage=True), reasoning_effort='high')).encode()
    head = {'Content-Type': 'application/json'}
    if key:
        head['Authorization'] = 'Bearer ' + key
    start, first, text, usage, finish = time.monotonic(), None, [], {}, None
    with OPEN.open(urllib.request.Request(url + '/chat/completions', data=body, headers=head), timeout=1800) as r:
        for raw in r:
            line = raw.decode('utf8', errors='replace').strip()
            if not line.startswith('data:') or line == 'data: [DONE]':
                continue
            item = json.loads(line[5:])
            if 'error' in item:
                raise ValueError(str(item['error'])[:200])
            for c in item.get('choices') or []:
                d = c.get('delta') or {}
                if (d.get('reasoning_content') or d.get('content')) and first is None:
                    first = time.monotonic()
                text.append(d.get('content') or '')
                finish = c.get('finish_reason') or finish
            usage = item.get('usage') or usage
    end = time.monotonic()
    first = first or end
    made = usage.get('completion_tokens') or 0
    return dict(text=''.join(text), prompt=usage.get('prompt_tokens'), made=made, wait=round(first - start, 1), total=round(end - start, 1),
                speed=round((made - 1) / (end - first), 1) if made > 20 and end > first else None, finish=finish,
                cached=(usage.get('prompt_tokens_details') or {}).get('cached_tokens'))

def filler():
    """Public project source as reading material. Repeated when a larger prompt is needed."""
    files = sorted(p for folder in ('docs', 'libs', 'screens', 'cmake', 'plan/specs') for p in (BASE / folder).rglob('*')
                   if p.suffix in ('.hpp', '.cpp', '.qml', '.md', '.cmake'))
    return '\n\n'.join(p.read_text(encoding='utf8', errors='replace') for p in files)

def sized(text, tokens, salt):
    want = int(tokens * 4.2)
    return f'Run {salt}.\n' + (text * (want // max(len(text), 1) + 1))[:want]

def context_test(engine, limit, text, rows):
    for size in (3000, 16000, 32000, 64000, 110000):
        if limit and size + 5000 > limit:
            print(f'  {size:>7,} tokens: skipped, larger than the loaded context ({limit:,})')
            continue
        codes = [str(random.randint(100000, 999999)) for _ in range(3)]
        body = sized(text, size, codes[0][::-1])
        for share, code, name in ((.9, codes[2], 'gamma'), (.5, codes[1], 'beta'), (.1, codes[0], 'alpha')):
            at = int(len(body) * share)
            body = body[:at] + f'\n[[The {name} code is {code}.]]\n' + body[at:]
        watch = Watch(); watch.start()
        try:
            r = ask(engine, body + '\n\nThree codes named alpha, beta and gamma are hidden in the text above. Reply with the three codes only. '
                    'Then write a 150 word summary of what the text is about.', 3000)
        except (OSError, ValueError) as err:
            watch.stop()
            print(f'  {size:>7,} tokens: failed ({str(err)[:90]})')
            rows.append(dict(size=size, error=str(err)[:200]))
            break
        row = dict(size=size, prompt=r['prompt'], wait=r['wait'], speed=r['speed'], found=sum(c in r['text'] for c in codes), **watch.stop())
        rows.append(row)
        print(f"  {r['prompt'] or size:>7,} tokens: first word after {row['wait']} s, writes {row['speed']} tok/s, found {row['found']}/3 codes, "
              f"lowest free RAM {row['free_ram_gb']} GB, disk read {row['disk_read_mb']} MB")

def reuse_test(engine, limit, text):
    size = 12000 if not limit or limit > 20000 else 4000
    shared = sized(text, size, random.randint(1000, 9999))
    a = ask(engine, shared + '\n\nIn one sentence, what is this text about?', 800)
    b = ask(engine, shared + '\n\nName one rule stated in this text, in one sentence.', 800)
    print(f"  same {size:,}-token start, new question: {a['wait']} s, then {b['wait']} s (cached tokens reported: {b['cached']})")
    return dict(first=a['wait'], second=b['wait'], cached=b['cached'])

def parallel_test(engine):
    jobs = [f'Job {random.randint(1000, 9999)}. Write a C++20 function that {goal}, then explain it in 120 words.' for goal in
            ('merges two sorted vectors', 'counts words in a string', 'finds the median of a vector', 'reverses a linked list')]
    start = time.monotonic(); one = [ask(engine, j, 1200) for j in jobs[:2]]; serial = time.monotonic() - start
    got, bad = [], []
    def run(j):
        try:
            got.append(ask(engine, j, 1200))
        except (OSError, ValueError) as err:
            bad.append(str(err)[:80])
    start = time.monotonic()
    crew = [threading.Thread(target=run, args=(j,)) for j in jobs[2:]]
    for t in crew: t.start()
    for t in crew: t.join()
    both = time.monotonic() - start
    if bad or not both or not serial:
        print('  two at once: refused by the engine (' + '; '.join(bad) + ')')
        return dict(refused=bad)
    a, b = sum(r['made'] for r in one) / serial, sum(r['made'] for r in got) / both
    print(f'  one after another: {a:.1f} tok/s in total. Two at once: {b:.1f} tok/s in total. Slowest first word {max(r["wait"] for r in got)} s')
    return dict(serial=round(a, 1), together=round(b, 1), slowest_wait=max(r['wait'] for r in got))

def read_answer(text):
    found = re.findall(r'\{[^{}]*\}', text)
    try:
        item = json.loads(found[-1]) if found else None
        return bool(item['defect']), int(item.get('line') or 0)
    except (ValueError, KeyError, TypeError):
        return None

def quality_test(engine, repeats):
    score = dict(caught=0, missed=0, false_alarm=0, cleared=0, unreadable=0, seconds=0.0)
    for n in range(repeats):
        for name, code, line in CASES:
            shown = '\n'.join(f'{i}: {row}' for i, row in enumerate(code.split('\n'), 1))
            r = ask(engine, f'Review {n + 1}. Does this C++20 code contain a real defect (undefined behaviour or wrong result)? Helpers and '
                    f'members that are not shown exist and work. Style does not count.\n{shown}\n\n'
                    'Reply with JSON only: {"defect": true or false, "line": number or 0, "reason": "short"}', 6000)
            score['seconds'] += r['total']
            verdict = read_answer(r['text'])
            if verdict is None: result = 'unreadable'
            elif line: result = 'caught' if verdict[0] and abs(verdict[1] - line) <= 1 else 'missed'
            else: result = 'false_alarm' if verdict[0] else 'cleared'
            score[result] += 1
            print(f'  {name}: {result.replace("_", " ")}')
    score['seconds'] = round(score['seconds'])
    return score

def table():
    runs = {}
    for f in sorted(OUT.glob('*.json')):
        d = json.loads(f.read_text(encoding='utf8'))
        runs[d['model']] = d
    print('\nAll models measured so far (latest run of each)')
    for name, d in runs.items():
        q, rows = d.get('quality') or {}, [r for r in d['context'] if r.get('speed')]
        speeds = ', '.join(f"{(r['prompt'] or r['size']) // 1000}K {r['speed']}" for r in rows)
        bugs, clean = q.get('caught', 0) + q.get('missed', 0), q.get('false_alarm', 0) + q.get('cleared', 0)
        print(f"  {name}\n    writing speed in tok/s by prompt size: {speeds}\n    real defects caught {q.get('caught')}/{bugs}, "
              f"false alarms {q.get('false_alarm')}/{clean}, unreadable {q.get('unreadable')}, review time {q.get('seconds')} s")

def main():
    p = argparse.ArgumentParser()
    p.add_argument('--repeats', type=int, default=2)
    p.add_argument('--quick', action='store_true', help='skip the review quality cases')
    args = p.parse_args()
    engine = find_engine()
    if not engine:
        sys.exit('No local model answered. Load a model in Strata Desktop, wait until it is ready, then run this again.')
    limit, text = context_of(engine[2]), filler()
    print(f'Model: {engine[3]}\nContext reported by the engine: {limit or "not reported"}\nLeave Strata chat idle until this finishes.\n')
    result = dict(model=engine[3], context_reported=limit, time=time.time(), context=[])
    print('1. Large prompts'); context_test(engine, limit, text, result['context'])
    print('2. Reusing a shared start'); result['reuse'] = reuse_test(engine, limit, text)
    print('3. Two requests at once'); result['parallel'] = parallel_test(engine)
    if not args.quick:
        print('4. Review quality on code with known answers'); result['quality'] = quality_test(engine, args.repeats)
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / (re.sub(r'[^A-Za-z0-9._-]', '_', engine[3]) + f'-{int(time.time())}.json')
    path.write_text(json.dumps(result, indent=1), encoding='utf8')
    table()
    print('\nSaved to', path)

if __name__ == '__main__':
    main()
