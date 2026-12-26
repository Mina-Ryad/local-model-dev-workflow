"""Talks to the local model. Nothing here can reach another computer."""
import http.client
import json
import os
import re
import time
import urllib.error
import urllib.request
from contextlib import contextmanager
from pathlib import Path

OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))
CHARS_PER_TOKEN = 3.4        # Low on purpose, so that estimates leave room.
USUAL_CONTEXT = 131072       # Used when the server does not say how much it can read.
PATIENCE = 900               # Seconds to wait for a model that is being reloaded.


class EngineError(Exception):
    """The model is not available. The text is ready to show."""


class AnswerError(EngineError):
    """The model answered, but the answer is unusable. Asking again can help."""


class TooLong(EngineError):
    """The conversation does not fit into the context of the model."""


def tokens(text):
    return int(len(text) / CHARS_PER_TOKEN) + 1


def _get(url, key):
    request = urllib.request.Request(url, headers={'Authorization': 'Bearer ' + key} if key else {})
    with OPENER.open(request, timeout=6) as reply:
        return json.loads(reply.read().decode('utf8'))


@contextmanager
def keep_awake():
    """Windows does not go to sleep while the work runs. The display may still turn off."""
    if os.name != 'nt':
        yield
        return
    import ctypes
    state = ctypes.windll.kernel32.SetThreadExecutionState
    state(0x80000001)   # Stay on until told otherwise, system required.
    try:
        yield
    finally:
        state(0x80000000)


class Engine:
    """The model that Strata Desktop has loaded now."""

    def __init__(self, home=None):
        self.home = home or Path.home()
        self.notice = print
        self.hear = lambda kind, text: None   # Gets every piece of reasoning ('thought') and answer ('said'), then 'end'.
        self._connect()

    def _connect(self):
        self.url, self.key, model, config = self._find()
        self.model = model['id']
        try:
            properties = _get(self.url.removesuffix('/v1') + '/props', self.key)
        except (OSError, ValueError):
            properties = {}
        known = self._context(properties, model, config)
        self.context, self.context_known = known or USUAL_CONTEXT, bool(known)

    def _find(self):
        for file in sorted((self.home / '.strata/data/native-instances').glob('*.json')):
            try:
                config = json.loads(file.read_text(encoding='utf8'))
                if config.get('host', '127.0.0.1') != '127.0.0.1' or not config.get('port'):
                    continue
                url = f"http://127.0.0.1:{int(config['port'])}/v1"
                models = _get(url + '/models', config.get('api_key', ''))['data']
                if models and all(m.get('status', {}).get('value', 'loaded') == 'loaded' for m in models):
                    return url, config.get('api_key', ''), models[0], config
            except (OSError, ValueError, KeyError, TypeError, AttributeError):
                continue
        raise EngineError('No local model is loaded. Load one in Strata Desktop, then start again.')

    @staticmethod
    def _context(properties, model, config):
        """How many tokens fit in one conversation. None when nobody says."""
        settings = properties.get('default_generation_settings') if isinstance(properties, dict) else None
        for source in (settings, model, model.get('meta'), config):
            for name in ('n_ctx', 'context_length', 'max_context', 'context_window', 'max_model_len', 'ctx_size', 'num_ctx', 'context'):
                value = source.get(name) if isinstance(source, dict) else None
                if type(value) is int and value > 0:
                    return value
        return None

    def ask(self, messages, limit, effort='high', watch=lambda _: None, temperature=.15):
        """Returns (text, stats). Fails before sending when the conversation cannot fit."""
        used = sum(tokens(m['content']) for m in messages)
        if used + limit > self.context:
            raise TooLong(f'This step needs about {used + limit:,} tokens and the loaded model has {self.context:,}. '
                              'Load the model with a larger context.')
        lost_since = None
        while True:
            body = json.dumps(dict(model=self.model, messages=messages, temperature=temperature, max_tokens=limit, stream=True,
                                   stream_options=dict(include_usage=True), reasoning_effort=effort)).encode('utf8')
            headers = {'Content-Type': 'application/json', **({'Authorization': 'Bearer ' + self.key} if self.key else {})}
            try:
                return self._read(urllib.request.Request(self.url + '/chat/completions', data=body, headers=headers), watch, self.hear)
            except urllib.error.HTTPError as error:
                if error.code not in (401, 429, 503):
                    said = self._said(error)
                    kind = TooLong if error.code == 400 and re.search(r'context|too long', said) else EngineError
                    raise kind(f'The model refused the request (HTTP {error.code}). {said}'.strip()) from None
                # Strata makes a new key at every load, so an old key means that the model was loaded again.
                problem = 'The model was loaded again.' if error.code == 401 else 'The model is busy with another request.'
            except (OSError, http.client.HTTPException):
                problem = 'The connection to the model was lost.'
            lost_since = lost_since or time.monotonic()
            if time.monotonic() - lost_since > PATIENCE:
                raise EngineError(problem)
            self.notice(problem + ' Waiting for it to come back.')
            time.sleep(15)
            try:
                self._connect()   # After a reload the address can be a different one.
            except EngineError:
                pass

    @staticmethod
    def _said(error):
        try:
            return str(json.loads(error.read(4000))['error']['message'])[:200]
        except (OSError, ValueError, KeyError, TypeError):
            return ''

    @staticmethod
    def _read(request, watch, hear=lambda kind, text: None):
        start, first, text, usage, finish, thinking = time.monotonic(), None, [], {}, None, 0
        recent, unchecked, ended = '', 0, False
        with OPENER.open(request, timeout=1800) as reply:
            for raw in reply:
                line = raw.decode('utf8', errors='replace').strip()
                ended = ended or line == 'data: [DONE]'
                if not line.startswith('data:') or line == 'data: [DONE]':
                    continue
                item = json.loads(line[5:])
                if 'error' in item:
                    raise AnswerError('The model reported an error: ' + str(item['error'])[:160])
                usage = item.get('usage') or usage
                for choice in item.get('choices') or []:
                    delta = choice.get('delta') or {}
                    thought, said = delta.get('reasoning_content') or '', delta.get('content') or ''
                    if thought or said:
                        first = first or time.monotonic()
                    thinking += len(thought)
                    for kind, piece in (('thought', thought), ('said', said)):
                        if piece:
                            hear(kind, piece)
                    if said:
                        text.append(said)
                    recent, unchecked = (recent + thought + said)[-6000:], unchecked + len(thought) + len(said)
                    finish = choice.get('finish_reason') or finish
                if unchecked > 1500:
                    unchecked = 0
                    if len(recent) == 6000 and recent.count(recent[-200:]) >= 6:
                        raise AnswerError('The model started to repeat itself.')
                written, passed = sum(map(len, text)), time.monotonic() - (first or time.monotonic())
                # The server counts tokens only at the end, so the live speed is an estimate from the characters.
                pace = round((thinking + written) / CHARS_PER_TOKEN / passed, 1) if passed > 2 else None
                watch(dict(thinking=thinking, written=written, pace=pace))
        hear('end', '')
        if not ended and not finish:
            raise ConnectionError('The answer stopped in the middle.')
        end = time.monotonic()
        first = first or end
        made = usage.get('completion_tokens') or tokens(''.join(text))
        stats = dict(read=usage.get('prompt_tokens') or 0, wrote=made, seconds=round(end - start, 1),
                     wait=round(first - start, 1), speed=round(made / max(end - first, .001), 1))
        if finish == 'length':
            raise AnswerError('The answer was cut off at its length limit.')
        if not ''.join(text).strip():
            raise AnswerError('The model returned an empty answer.')
        return ''.join(text), stats
