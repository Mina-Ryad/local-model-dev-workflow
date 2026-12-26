"""Writes down what the model thinks and answers, piece by piece. "watch.py" shows it in its own window.

The window is separate on purpose: marking text in a console stops the program behind it, and that must never be the build.
"""
import re
import time

THOUGHT, SAID = '\x02', '\x03'   # Mark where reasoning and answers begin. Removed from the model's own text.
CONTROL = re.compile(r'[\x00-\x08\x0b-\x1f\x7f-\x9f]')


class Live:
    def __init__(self, path):
        self.path, self.kind, self.waiting, self.saved = path, None, '', 0
        try:
            path.write_text('', encoding='utf8')
        except OSError:
            pass

    def add(self, kind, text):
        if kind == 'end':
            self.kind = None
            return self.save()
        if kind != self.kind:
            self.waiting += THOUGHT if kind == 'thought' else SAID
            self.kind = kind
        self.waiting += CONTROL.sub('', text)
        if time.monotonic() - self.saved > .3:
            self.save()

    def save(self):
        self.saved = time.monotonic()
        try:
            with open(self.path, 'a', encoding='utf8', newline='\n') as file:
                file.write(self.waiting)
            self.waiting = ''
        except OSError:   # Only the view would miss something. The build goes on.
            self.waiting = self.waiting[-100000:]
