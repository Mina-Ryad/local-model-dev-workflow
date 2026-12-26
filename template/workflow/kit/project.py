"""What belongs to one project only. The other programs read it here, so they stay the same in every project.

The values stand in desktop-app/plan/project.json. docs/NEW_PROJECT.md in the workflow repository explains each of them.
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FILE = ROOT / 'desktop-app/plan/project.json'
_values = json.loads(FILE.read_text(encoding='utf8'))

NAME = _values['name']                                  # Also the name of the program file.
PURPOSE = _values['purpose']                            # One sentence. The model reads it with every task.
OWNER = _values['owner']                                # The person who accepts versions.
REPOSITORY = _values['repository']                      # owner/name on GitHub.
PRIVATE = tuple(_values['private_folders'])             # Their texts must never reach GitHub. Paths from the project folder.
SCREEN_MATERIAL = tuple(_values['screen_material'])     # Files that the model reads before it writes a screen.
SERVICE_EXAMPLE = tuple(_values['service_example'])     # A finished service as the pattern for new ones.
HELPERS = {profile: frozenset(names) for profile, names in _values['test_helpers'].items()}     # For each profile in guard.py


def filled(text):
    """Agents and skills name the project with these marks, so that their files need no change."""
    for mark, value in (('__APP_NAME__', NAME), ('__APP_PURPOSE__', PURPOSE), ('__OWNER__', OWNER)):
        text = text.replace(mark, value)
    return text
