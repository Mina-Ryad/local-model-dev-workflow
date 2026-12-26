"""Draws the PlantUML diagrams in a document. GitHub does not draw PlantUML, so each one is saved as an SVG picture and its source.

PlantUML runs without access to files or the internet, and lines with its own commands, such as !include, are refused,
because the local model writes the diagrams.
"""
import os
import re
import shutil
import subprocess
from pathlib import Path

BLOCK = re.compile(r'^```(?:plantuml|puml|uml)[ \t]*\n(.*?)^```[ \t]*$', re.M | re.S)
KINDS = dict(CLASS='class', SEQUENCE='sequence', STATE='state machine', TIMING='timing', ACTIVITY='activity', DESCRIPTION='component')


def program():
    """The installed PlantUML, or None."""
    local = Path(os.environ.get('LOCALAPPDATA', '')) / 'Programs/PlantUML/plantuml.exe'
    return str(local) if local.is_file() else shutil.which('plantuml')


def body(source):
    """The lines of a diagram without the first and last line that PlantUML needs."""
    return re.sub(r'^[ \t]*@(?:start|end)uml.*$', '', source, flags=re.M).strip('\n')


def draw(source):
    """Returns (picture, kind, problem). The kind comes from PlantUML itself."""
    if re.search(r'^\s*!', body(source), re.M):
        return '', '', 'Lines that begin with ! are not allowed.'
    flags = dict(creationflags=subprocess.CREATE_NO_WINDOW) if os.name == 'nt' else {}
    # Smetana is the layout that is built into PlantUML, so no other program is started.
    text = f'@startuml\n!pragma layout smetana\n{body(source)}\n@enduml\n'
    try:
        done = subprocess.run([program(), '-tsvg', '-pipe', '-charset', 'UTF-8'], input=text.encode('utf8'), capture_output=True, timeout=120,
                              env={**os.environ, 'PLANTUML_SECURITY_PROFILE': 'SANDBOX'}, **flags)
    except subprocess.TimeoutExpired:
        return '', '', 'Drawing it took too long. Make it smaller.'
    picture = done.stdout.decode('utf8', 'replace')
    kind = re.search(r'data-diagram-type="(\w+)"', picture[:2000])
    if done.returncode or not kind:
        error = done.stderr.decode('utf8', 'replace').split('\n')
        line = next((int(m[1]) - 3 for e in error if (m := re.search(r'Error line (\d+)', e))), -1)
        lines = body(source).split('\n')
        return '', '', 'PlantUML does not understand ' + (f'the line "{lines[line].strip()}".' if 0 <= line < len(lines) else 'it.')
    return picture, KINDS.get(kind[1], kind[1].lower()), ''


def drawings(text, draw=draw):
    """Every diagram of a document: [(section, source, picture, kind, problem)]."""
    found = []
    for block in BLOCK.finditer(text):
        headings = re.findall(r'^## +(.+)$', BLOCK.sub('', text[:block.start()]), re.M)
        found.append((headings[-1].strip() if headings else '', body(block[1]), *draw(block[1])))
    return found


def with_pictures(text, drawn, folder, prefix, link='diagrams/'):
    """Saves the pictures and their sources, and shows them in the document instead of the source."""
    folder.mkdir(parents=True, exist_ok=True)
    for old in folder.glob('*'):
        if re.fullmatch(re.escape(prefix) + r'-\d+\.(?:svg|puml)', old.name):
            old.unlink()
    number = 0

    def show(_):
        nonlocal number
        section, source, picture, kind, _problem = drawn[number]
        number += 1
        name = f'{prefix}-{number}'
        (folder / f'{name}.svg').write_text(picture, encoding='utf8', newline='\n')
        (folder / f'{name}.puml').write_text(f'@startuml\n{source}\n@enduml\n', encoding='utf8', newline='\n')
        label = f'{section}: {kind} diagram'.strip(': ').replace('[', '(').replace(']', ')')
        return f'![{label}]({link}{name}.svg)\n\n[Source of this diagram]({link}{name}.puml)'
    return BLOCK.sub(show, text)
