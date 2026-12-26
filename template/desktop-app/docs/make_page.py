"""Makes the documentation page with Doxygen: "__APP_NAME__ documentation.html" in the project folder.

Doxygen reads the C++ code and draws the diagrams of its classes, calls and folders. The documents of GROUPS and their
PlantUML pictures become pages beside it, with one overview of all diagrams. New code, documents and pictures appear by
themselves. The result is in the folder "documentation". Nothing in there is edited by hand.
"""
import html
import os
import re
import shutil
import subprocess
import sys
import tempfile
import webbrowser
from pathlib import Path

APP = Path(__file__).resolve().parents[1]
ROOT = APP.parent
PAGE, RESULT = ROOT / '__APP_NAME__ documentation.html', ROOT / 'documentation'
DIAGRAMS = APP / 'docs/design/diagrams'
# Name of the group, its files, and the ones that come first. Paths start at desktop-app.
GROUPS = [('Design', 'docs/design/*.md', ('architecture', 'high-level-design', 'low-level-design', 'data-flow')),
          ('Rules and plans', 'docs/*.md', ('PRODUCT', 'ARCHITECTURE', 'ADDING_A_SCREEN')),
          ('Interfaces', 'helper/*.md', ())]
SKIP = {'docs/design/README.md'}

FENCE = re.compile(r'^( *)(`{3,}|~{3,}).*?^ *\2`*[ \t]*$', re.M | re.S)
CODE = re.compile(r'(`+)(?!`).+?(?<!`)\1(?!`)', re.S)
LINK = re.compile(r'(!?)\[([^\]]*)\]\(([^)\s]+)\)')

# Added to Doxygen's own style. The PlantUML pictures need a white sheet in the dark theme too.
STYLE = '''
.sheet { display: block; background: #fff; border: 1px solid #c3cfc9; padding: 14px; text-align: center; }
.sheet:hover { border-color: #4d5f59; }
.sheet img { max-width: 100%; }
.gallery { display: grid; grid-template-columns: repeat(auto-fill, minmax(250px, 1fr)); gap: 24px 20px; margin: 20px 0; }
.gallery .sheet { height: 190px; }
.gallery .sheet img { width: 100%; height: 100%; object-fit: contain; }
.gallery p { margin: 8px 0 0; }
div.contents { max-width: 1200px; }
'''


class PageError(Exception):
    """The page cannot be made. The text says why and what to do."""


def program(folder, name):
    """A portable program in the folder tools, or an installed one."""
    own = ROOT / 'tools' / folder / (name + ('.exe' if os.name == 'nt' else ''))
    found = str(own) if own.is_file() else shutil.which(name)
    if not found:
        raise PageError(f'{name} was not found. It belongs in {own.parent}.')
    return found


class Pages:
    """Copies of the documents that Doxygen understands."""

    def __init__(self):
        self.files, self.figures, self.titles = {}, [], set()
        self.groups = []
        for title, pattern, first in GROUPS:
            files = [f for f in APP.glob(pattern) if f.relative_to(APP).as_posix() not in SKIP]
            files.sort(key=lambda f: (first.index(f.stem) if f.stem in first else len(first), f.name.lower()))
            self.groups.append((title, files))
            for file in files:
                self.files[os.path.normcase(file)] = 'doc_' + re.sub(r'\W+', '_', file.relative_to(APP).with_suffix('').as_posix()).lower()

    def picture(self, file, label):
        """A diagram that opens large, and its source."""
        source = file.with_suffix('.puml')
        code = f'\n<details><summary>PlantUML source</summary>\n\n```\n{source.read_text(encoding="utf8", errors="replace").strip()}\n```\n\n</details>\n' if source.is_file() else ''
        name = html.escape(file.name)
        return f'\n@htmlonly<a class="sheet" href="{name}"><img src="{name}" alt="{html.escape(label)}"></a>@endhtmlonly\n\n{html.escape(label)}. Click it to open it large.\n{code}'

    def link(self, match, file):
        shows, label, address = match.groups()
        if re.match(r'https?://', address):
            return match[0]
        target = Path(os.path.normpath(file.parent / address.partition('#')[0]))
        if shows and target.suffix == '.svg' and target.is_file():
            self.figures.append((target, label, self.files[os.path.normcase(file)]))
            return self.picture(target, label)
        page = self.files.get(os.path.normcase(target))
        if page:
            return f'<a href="{page}.html">{html.escape(label)}</a>'
        if target.suffix == '.puml' and target.is_file():
            return ''  # The picture shows its source itself.
        return html.escape(label) + ('' if target.exists() else ' (not written yet)')

    def copy(self, file):
        """The text for Doxygen. Its own commands and HTML in a document stay plain text, because the local model writes some."""
        text = file.read_text(encoding='utf-8-sig', errors='replace')
        kept = []

        def keep(markup):
            kept.append(markup)
            return f'\0{len(kept) - 1}\0'
        text = FENCE.sub(lambda m: keep(m[0]), text.replace('\0', ''))
        text = CODE.sub(lambda m: keep(m[0]), text)
        text = LINK.sub(lambda m: keep(self.link(m, file)), text)
        text = re.sub(r'(?<!\\)\\(?=[A-Za-z@])|@', lambda m: '\\' + m[0], text).replace('<', '&lt;')
        name = self.files[os.path.normcase(file)]
        title = re.search(r'^# +(.+)$', text, re.M)
        while '\0' in text:
            text = re.sub(r'\0(\d+)\0', lambda m: kept[int(m[1])], text)
        if not title:
            return f'# {file.stem} {{#{name}}}\n\n{text}'
        first = re.search(r'^# +(.+)$', text, re.M)
        words = first[1].strip()
        if words in self.titles:  # Two documents are called "Architecture".
            words += f' ({next(t for t, files in self.groups if file in files)})'
        self.titles.add(words)
        return f'# {words} {{#{name}}}\n{text[first.end():]}'

    def write(self, folder):
        for file in [f for _, files in self.groups for f in files]:
            (folder / f'{self.files[os.path.normcase(file)]}.md').write_text(self.copy(file), encoding='utf8')
        drawn = {f for f, _, _ in self.figures}
        self.figures += [(f, f.stem, '') for f in sorted(DIAGRAMS.glob('*.svg')) if f not in drawn]
        cards = ''.join(f'<div><a class="sheet" href="{html.escape(f.name)}"><img src="{html.escape(f.name)}" alt=""></a><p>'
                        + (f'<a href="{page}.html">{html.escape(label)}</a>' if page else html.escape(label)) + '</p></div>' for f, label, page in self.figures)
        heading = lambda words: f'@htmlonly<h2>{words}</h2>@endhtmlonly'  # A Markdown heading would become a line in the list of pages.
        text = ('# __APP_NAME__ documentation {#mainpage}\n\n'
                f'{heading("Design diagrams")}\n\nClick a picture to open it large. The line below it opens its document.\n\n'
                f'@htmlonly<div class="gallery">{cards}</div>@endhtmlonly\n\n'
                f'{heading("Diagrams from the code")}\n\nDoxygen draws these from the C++ code each time the page is made:\n\n'
                '- [Classes and what they inherit](inherits.html)\n- [All classes](annotated.html): each one has a class diagram and a diagram of the classes it uses\n'
                '- [Files and folders](files.html): each folder shows what it depends on\n\nThe page of a function shows what it calls and who calls it.\n\n')
        text = re.sub(r'\[([^\]]+)\]\((\w+\.html)\)', r'<a href="\2">\1</a>', text)
        for title, files in self.groups:
            text += heading(title) + '\n\n' + ''.join(f'- @subpage {self.files[os.path.normcase(f)]}\n' for f in files) + '\n'
        (folder / 'overview.md').write_text(text, encoding='utf8')


def settings(folder, target):
    quoted = lambda paths: ' '.join(f'"{Path(p).as_posix()}"' for p in paths)
    dot = Path(program('graphviz/bin', 'dot'))
    pictures = [*DIAGRAMS.glob('*.svg')]
    return '\n'.join([(APP / 'docs/Doxyfile').read_text(encoding='utf8'),
                      f'INPUT = {quoted([folder / "overview.md", folder, *(APP / p for p in ("libs", "apps", "screens"))])}',
                      f'USE_MDFILE_AS_MAINPAGE = {quoted([folder / "overview.md"])}',
                      f'STRIP_FROM_PATH = {quoted([APP, folder])}',
                      f'STRIP_FROM_INC_PATH = {quoted(APP.glob("libs/*/include"))}',
                      f'INCLUDE_PATH = {quoted(APP.glob("libs/*/include"))}',
                      f'OUTPUT_DIRECTORY = {quoted([target])}', f'DOT_PATH = {quoted([dot.parent])}',
                      f'HTML_EXTRA_STYLESHEET = {quoted([folder / "page.css"])}', f'HTML_EXTRA_FILES = {quoted(pictures)}', ''])


def make():
    doxygen = program('doxygen', 'doxygen')
    with tempfile.TemporaryDirectory() as temporary:
        folder, target = Path(temporary) / 'pages', ROOT / 'documentation.new'
        folder.mkdir()
        shutil.rmtree(target, ignore_errors=True)
        target.mkdir()
        pages = Pages()
        pages.write(folder)
        (folder / 'page.css').write_text(STYLE, encoding='utf8')
        done = subprocess.run([doxygen, '-'], input=settings(folder, target).encode('utf8'), capture_output=True, cwd=APP)
        problems = done.stderr.decode('utf8', 'replace').strip()
        if done.returncode or not (target / 'index.html').is_file():
            raise PageError(f'Doxygen stopped. The old page is unchanged.\n{problems[-1500:]}')
    # The old page stays until the new one is complete.
    shutil.rmtree(RESULT, ignore_errors=True)
    if RESULT.exists():
        raise PageError(f'{RESULT} is in use. Close programs that have it open and try again.')
    target.replace(RESULT)
    PAGE.write_text('<!doctype html>\n<html lang="en">\n<meta charset="utf-8">\n<meta http-equiv="refresh" content="0; url=documentation/index.html">\n'
                    '<title>__APP_NAME__ documentation</title>\n<p><a href="documentation/index.html">Open the __APP_NAME__ documentation</a></p>\n</html>\n', encoding='utf8')
    print(f'{PAGE.name}: {len(pages.files)} documents, {len(pages.figures)} design diagrams, '
          f'{len(list(RESULT.glob("**/*.svg"))) - len(pages.figures)} pictures drawn from the code.')
    if problems:
        print(f'Doxygen has {len(re.findall(r"warning:", problems))} remarks:\n{problems[:3000]}')


def main():
    try:
        make()
    except PageError as error:
        sys.exit(str(error))
    if '--open' in sys.argv:
        webbrowser.open(PAGE.as_uri())


if __name__ == '__main__':
    main()
