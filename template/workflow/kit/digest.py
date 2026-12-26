"""One short text about a whole run, so that nobody has to read conversations and logs."""
WORDS = dict(built='built, needs a look', stuck='set aside', working='in work')
LINES = 120


def digest(plan, state, lessons):
    engine, now = state.get('engine') or {}, state.get('now') or {}
    out = ['# Digest of the screen build', '', f'Model: {engine.get("model", "none yet")}, context {engine.get("context", "?")}, {round(state.get("speed") or 0)} tokens per second',
           f'Last step: {str(now.get("step", "none")).splitlines()[0] if now.get("step") else "none"}']
    for item in [i for g in plan['groups'] for i in g['items']]:
        r = state.get('items', {}).get(item['id']) or {}
        if not r.get('state'):
            continue
        facts = [WORDS.get(r['state'], r['state'])]
        facts += [f'cause: {r["cause"]}'] if r['state'] == 'stuck' and r.get('cause') else []
        facts += [f'{word}: {r[key]}' for key, word in (('attempt', 'attempts'), ('repairs', 'repairs'), ('tests', 'test cases')) if r.get(key)]
        facts += [f'clang-tidy: {r["remarks"]} open, {r["serious"]} serious'] if 'remarks' in r else []
        facts += [f'faults noticed: {r.get("noticed", 0)} of {r["faults"]}'] if r.get('faults') else []
        facts += [f'{round((r["ended"] - r["started"]) / 60)} min'] if r.get('ended') and 'started' in r else []
        facts += [f'tokens written: {round(r["wrote"])}'] if r.get('wrote') else []
        out += ['', f'## {item["title"]}', ', '.join(facts) + (f'. {r["note"]}' if r.get('note') else '')]
        if r.get('problem') and r['state'] != 'built':
            out += ['    ' + line[:200] for line in r['problem'].splitlines()[:8]]
    if lessons:
        out += ['', '## Lessons', *lessons.splitlines()]
    return '\n'.join(out[:LINES]) + '\n'
