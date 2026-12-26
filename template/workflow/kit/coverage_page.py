"""Puts the LCOV report of the test coverage into the project folder. "<name> test coverage.html" opens it.

GitHub measures with gcov, makes the report with LCOV (desktop-app/ci/check.sh coverage) and prints it, packed, into its log.
The save window finds it there with github_results.py and calls this file, so the PC compiles nothing for it.
The folder "coverage" is replaced each time. Nothing in there is edited by hand.
"""
import base64
import io
import re
import shutil
import sys
import tarfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from project import NAME                                         # noqa: E402

MARK = 'coverage-data: '
PAGE, FOLDER = f'{NAME} test coverage.html', 'coverage'
OPENER = f'''<!doctype html>
<html lang="en">
<meta charset="utf-8">
<meta http-equiv="refresh" content="0; url={FOLDER}/index.html">
<title>{NAME} test coverage</title>
<p><a href="{FOLDER}/index.html">Open the test coverage report</a></p>
</html>
'''


def measured(log):
    """The packed report in the log of the coverage check, or None when that run made none."""
    parts = re.findall(re.escape(MARK) + r'([\w+/=]+)\s*$', log, re.M)
    return base64.b64decode(''.join(parts)) if parts else None


def make(root, packed):
    """Unpacks the report beside the old one and swaps them. The old report stays when anything is wrong with the new one."""
    folder, new = root / FOLDER, root / 'coverage.part'
    if folder.exists() and not (folder / 'gcov.css').is_file():
        raise OSError(f'The folder "{FOLDER}" holds something else, so it stays as it is.')
    shutil.rmtree(new, ignore_errors=True)
    try:
        with tarfile.open(fileobj=io.BytesIO(packed), mode='r:gz') as pack:
            pack.extractall(new, filter='data')      # Refuses paths outside the folder, links and devices.
        if not all((new / FOLDER / name).is_file() for name in ('index.html', 'gcov.css')):
            raise OSError('The report is not complete.')
        shutil.rmtree(folder, ignore_errors=True)
        shutil.copytree(new / FOLDER, folder, dirs_exist_ok=True)
        (root / PAGE).write_text(OPENER, encoding='utf8', newline='\n')
    finally:
        shutil.rmtree(new, ignore_errors=True)
