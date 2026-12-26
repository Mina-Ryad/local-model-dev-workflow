"""Accepts the newest version: moves "main" to it and gives it a version number. The rules are in desktop-app/docs/GIT.md.

Only a person starts this program. It asks before it changes anything, and it goes on only when GitHub's checks are green
for exactly the commit that becomes "main". It never forces a push and never deletes anything on GitHub. The version
also records the versions of all tools on this computer, so that it can be built again later.
"""
import importlib.metadata
import json
import platform
import re
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from library import ROOT                                         # noqa: E402
from project import NAME                                         # noqa: E402
from save_to_git import BRANCH, REPOSITORY, Git                  # noqa: E402

CHECKS = ('Windows build and tests', 'Memory, leaks and undefined behaviour', 'Test coverage', 'Static analysis', 'Build tool tests')
VERSION = re.compile(r'v(\d+)\.(\d+)\.(\d+)')
ADDRESS = f'https://github.com/{REPOSITORY}/actions'


class NotNow(Exception):
    """The version cannot be accepted. Nothing was changed. The text says why."""


class NoRedirect(urllib.request.HTTPRedirectHandler):
    """The sign-in is meant for one address, so it must not travel to another one."""

    def redirect_request(self, *_):
        return None


def sign_in(git):
    """The sign-in that Git already uses for GitHub. It stays in memory and is never shown or saved."""
    answer = git('-c', 'credential.interactive=false', 'credential', 'fill', text='protocol=https\nhost=github.com\n\n')
    found = re.search(r'^password=(.+)$', answer, re.M)
    if not found:
        raise NotNow('Git is not signed in to GitHub on this computer.')
    return found[1].strip()


def check_results(git, commit):
    """{name of the check: result} for one commit. A running check has the result 'running'."""
    request = urllib.request.Request(f'https://api.github.com/repos/{REPOSITORY}/commits/{commit}/check-runs?filter=latest&per_page=100',
                                     headers={'Authorization': f'Bearer {sign_in(git)}', 'Accept': 'application/vnd.github+json', 'User-Agent': 'git-accept'})
    try:
        with urllib.request.build_opener(NoRedirect).open(request, timeout=30) as reply:
            runs = json.loads(reply.read())['check_runs']
    except urllib.error.HTTPError as error:
        raise NotNow(f'GitHub did not show the checks (HTTP {error.code}).') from None
    except (OSError, ValueError, KeyError):
        raise NotNow('GitHub did not answer. Is the internet connected?') from None
    return {run['name']: run['conclusion'] if run['status'] == 'completed' else 'running' for run in runs if run['app']['slug'] == 'github-actions'}


def tool_versions(root=ROOT):
    """One line for each package that builds and tests the app on this computer."""
    lines = [f'Python {platform.python_version()} on {platform.platform()}', '', 'Python packages']
    lines += sorted({f'{d.metadata["Name"]} {d.version}' for d in importlib.metadata.distributions()}, key=str.lower)
    folder = root / 'toolchain/msys64/var/lib/pacman/local'
    # A folder is named after its package, such as mingw-w64-ucrt-x86_64-gcc-16.2.0-1.
    packages = [p.name.rsplit('-', 2) for p in folder.iterdir() if p.is_dir()] if folder.is_dir() else []
    if not packages:
        raise NotNow(f'The list of build tools was not found in {folder}.')
    return '\n'.join([*lines, '', 'MSYS2 packages', *sorted(f'{name} {version}-{release}' for name, version, release in packages)])


def number(version):
    return tuple(map(int, VERSION.fullmatch(version).groups()))


class Acceptance:
    def __init__(self, git, ask=input, say=print, results=check_results, tools=tool_versions):
        self.git, self.ask, self.say, self.results, self.tools = git, ask, say, results, tools

    def run(self):
        git, say = self.git, self.say
        git('fetch', '--quiet', '--tags', 'origin', 'main', BRANCH)
        new, old = (git('rev-parse', f'refs/remotes/origin/{b}').strip() for b in (BRANCH, 'main'))
        if new == old:
            raise NotNow('"main" already holds the newest version.')
        if git('merge-base', '--is-ancestor', old, new, check=False):
            raise NotNow('"main" contains something that "development" does not have. It cannot move forward in a straight line.')
        self.need_green(new)
        titles = git('log', '--first-parent', '--format=- %s', f'{old}..{new}').splitlines()
        say(f'All {len(CHECKS)} checks are green for {new[:7]}. New since the last accepted version, {len(titles)} commits:\n')
        say('\n'.join(titles[:25]) + (f'\n- and {len(titles) - 25} more' if len(titles) > 25 else ''))
        waiting = git('rev-list', '--count', f'{new}..refs/heads/{BRANCH}').strip()
        if waiting != '0':
            say(f'\nNot part of it: {waiting} commits on this computer that are not on GitHub yet.')
        version = self.choose_version()
        if self.ask(f'\nType  accept  to make this the new "main" with the number {version}: ').strip().lower() != 'accept':
            raise NotNow('You did not type accept.')
        self.need_green(new)               # A person may have waited long before answering.
        self.publish(version, new, titles)
        say(f'\nDone. "main" is now {version} ({new[:7]}).')

    def need_green(self, commit):
        results = self.results(self.git, commit)
        wrong = {name: results.get(name) or 'missing' for name in CHECKS if results.get(name) != 'success'}
        wrong |= {name: result for name, result in results.items() if name not in CHECKS and result not in ('success', 'skipped', 'neutral')}
        if wrong:
            raise NotNow(f'Not every check is green for {commit[:7]}:\n' + '\n'.join(f'- {name}: {result}' for name, result in wrong.items()) + f'\nLook at {ADDRESS}')

    def choose_version(self):
        known = [t for t in self.git('tag', '--list', 'v*').split() if VERSION.fullmatch(t)]
        last = max(known, key=number, default=None)
        major, minor, _ = number(last) if last else (0, 0, 0)
        proposal = f'v{major}.{minor + 1}.0'
        while True:
            answer = self.ask(f'\nLast version: {last or "none"}. Press Enter for {proposal}, or type another number: ').strip() or proposal
            answer = answer if answer.startswith('v') else 'v' + answer
            if VERSION.fullmatch(answer) and (not last or number(answer) > number(last)):
                return answer
            self.say(f'Please use a form such as {proposal}, higher than the last version.')

    def publish(self, version, new, titles):
        """Moves "main" and adds the version in one step: GitHub takes both or neither."""
        git = self.git
        text = f'{NAME} {version}\n\n' + '\n'.join(titles) + '\n\nTools on the computer where it was accepted\n\n' + self.tools() + '\n'
        git('tag', '--annotate', '--cleanup=verbatim', '-F', '-', version, new, text=text)
        try:
            git('push', '--atomic', 'origin', f'{new}:refs/heads/main', f'refs/tags/{version}')
        except BaseException:
            git('tag', '--delete', version, check=False)     # It exists only here, and the next try needs the number.
            raise
        # The local "main" follows, unless it is open or holds something of its own.
        if git('symbolic-ref', '--quiet', 'HEAD', check=False) or git('symbolic-ref', '--quiet', 'HEAD').strip() != 'refs/heads/main':
            if not git('merge-base', '--is-ancestor', 'refs/heads/main', new, check=False):
                git('update-ref', 'refs/heads/main', new)


def main():
    if '--tools' in sys.argv:
        print(tool_versions())
        return 0
    try:
        Acceptance(Git()).run()
        return 0
    except NotNow as reason:
        print(f'\nNothing was accepted. {reason}')
    except subprocess.TimeoutExpired:
        print('\nGit did not answer in time. Start this program again. It shows whether "main" has moved.')
    except (OSError, subprocess.SubprocessError) as problem:
        print(f'\nNothing was accepted. {problem}')
    except (KeyboardInterrupt, EOFError):
        print('\nStopped.')
    return 1


if __name__ == '__main__':
    sys.exit(main())
