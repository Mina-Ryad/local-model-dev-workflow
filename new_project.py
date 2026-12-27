"""Creates a new project from the template: copies it, fills in the placeholders and makes the first commit.

    python new_project.py MyApp --owner "Your Name" --repository account/MyApp --purpose "Plans meals for a week." --into D:\\

It only writes into a folder that does not exist yet, and it never uses the network.
"""
import argparse
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

TEMPLATE = Path(__file__).resolve().parent / 'template'
SAME_EVERYWHERE = 'workflow'        # Reads the values from project.json, so newer versions can be copied over it.
LEFT_OUT = shutil.ignore_patterns('__pycache__', '.pytest_cache', 'build', 'runs', '.venv', 'toolchain', 'private')


def problem(values, target):
    """What is wrong with the values, or an empty text."""
    if not re.fullmatch(r'[A-Za-z][A-Za-z0-9]{1,39}', values['__APP_NAME__']):
        return 'The name needs 2 to 40 letters and digits without spaces, and begins with a letter. It is also the name of the program file.'
    if not re.fullmatch(r'[A-Za-z0-9-]+/[\w.-]+', values['__GITHUB_REPOSITORY__']):
        return 'The repository has the form account/name.'
    if any(re.search(r'["\\\n]|__[A-Z]', values[mark]) for mark in ('__OWNER__', '__APP_PURPOSE__')) or not all(v.strip() for v in values.values()):
        return 'The owner and the purpose need some text, without quotation marks, backslashes and line breaks.'
    if target.exists():
        return f'{target} already exists. Nothing was changed.'
    return ''


def fill(folder, values):
    for path in sorted(folder.rglob('*')):
        if path.is_file() and path.relative_to(folder).parts[0] != SAME_EVERYWHERE:
            old = new = path.read_bytes()
            for mark, value in values.items():
                new = new.replace(mark.encode(), value.encode('utf8'))
            if new != old:
                path.write_bytes(new)


def create(values, target):
    if wrong := problem(values, target):
        raise ValueError(wrong)
    shutil.copytree(TEMPLATE, target, ignore=LEFT_OUT)
    fill(target, values)
    json.loads((target / 'desktop-app/plan/project.json').read_text(encoding='utf8'))
    (target / 'private').mkdir()
    (target / 'private/words.txt').write_text('', encoding='utf8')


def git_knows_the_author():
    """Without a name and an address Git refuses the first commit. True without Git, which first_commit reports."""
    try:
        return all(subprocess.run(['git', 'var', who], capture_output=True).returncode == 0 for who in ('GIT_AUTHOR_IDENT', 'GIT_COMMITTER_IDENT'))
    except OSError:
        return True


def first_commit(target, name, repository):
    """The branches as desktop-app/docs/GIT.md describes them. Returns whether Git did it."""
    steps = (['init', '-q', '-b', 'main'], ['add', '--all'], ['commit', '-q', '-m', f'chore: Start {name} from the workflow template'],
             ['branch', 'development'], ['checkout', '-q', 'development'], ['remote', 'add', 'origin', f'https://github.com/{repository}.git'])
    try:
        for step in steps:
            subprocess.run(['git', *step], cwd=target, check=True, capture_output=True, text=True)
        return True
    except (OSError, subprocess.CalledProcessError) as reason:
        print('Git stopped:', (getattr(reason, 'stderr', '') or str(reason)).strip())
        return False


def main(arguments=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('name')
    parser.add_argument('--owner', required=True, help='who accepts versions')
    parser.add_argument('--repository', required=True, help='account/name on GitHub')
    parser.add_argument('--purpose', required=True, help='one sentence about the app')
    parser.add_argument('--into', type=Path, default=Path.cwd(), help='the folder that will hold the project folder')
    given = parser.parse_args(arguments)
    target = given.into / given.name
    if not git_knows_the_author():
        print('Git does not know your name and e-mail address yet, so nothing was created. Set them once, then start again:\n'
              '  git config --global user.name "Your Name"\n  git config --global user.email "you@example.com"')
        return 1
    try:
        create({'__APP_NAME__': given.name, '__OWNER__': given.owner, '__GITHUB_REPOSITORY__': given.repository, '__APP_PURPOSE__': given.purpose}, target)
    except ValueError as wrong:
        print(wrong)
        return 1
    print(f'Created {target}' + (' with a first commit on "main" and "development".' if first_commit(target, given.name, given.repository) else '.'))
    print('Go on with step 2 in docs/NEW_PROJECT.md.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
