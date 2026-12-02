"""🌐 V0.9.99 the 🎬 film writer online: DeepSeek V4.1 (abliterated, uncensored) through Refuseless, chosen per project
(Settings > Film writer brain). Only the WRITER (the outline and each shot's prompt) goes online; renders, checks and
everything else stay on your GPU. Only the uncensored (abliterated) models are offered.

Privacy: the request text (your direction, names, the plan) goes to Refuseless. Pictures (your photos, an opening frame)
are NOT sent: each is replaced by a one-line note, so no photo of yours leaves the machine.
The key comes ONLY from the REFUSELESS_API_KEY environment variable (your Vast account) and is sent only to
REFUSELESS_URL; it is never written to a project, a request file, a backup or a log. Pure standard library."""
import json, os, time, urllib.error, urllib.request

URL = os.environ.get('REFUSELESS_URL', 'https://api.refuseless.com/v1')
MODELS = {
    'deepseek-v4.1-flash-abliterated': 'DeepSeek V4.1 Flash, uncensored (default)',
    'deepseek-v4.1-flash-abliterated-fast': 'DeepSeek V4.1 Flash, uncensored, fast',
}
DEFAULT = 'deepseek-v4.1-flash-abliterated'
BRAINS = ('qwen', 'deepseek')
MAX_TOKENS = int(os.environ.get('DIRECTOR_ONLINE_MAX_TOKENS', '32768'))
PICTURE_NOTE = '(a picture "{label}" goes with this step; it is not sent to the online writer, so plan from the text)'


def key():
    return os.environ.get('REFUSELESS_API_KEY', '')


def model_for(name):
    return name if name in MODELS else DEFAULT          # never a censored model, whatever the settings say


def status():
    return {'models': MODELS, 'default': DEFAULT, 'key_set': bool(key()), 'url': URL}


def to_messages(system, user, images=()):
    """The worker's request -> chat messages; pictures become notes (never uploaded)."""
    notes = [PICTURE_NOTE.format(label=label) for label, _ in (images or [])]
    text = ('\n'.join(notes) + '\n\n' if notes else '') + str(user or '')
    return [{'role': 'system', 'content': str(system or '')}, {'role': 'user', 'content': text}]


class Stop(Exception):
    """Raised by on_* callbacks to end a reply early (your ✋ note came in)."""


def stream(messages, *, model, think=False, max_tokens=None, on_text=None, on_think=None, should_stop=None,
           timeout=600, opener=None):
    """One reply, streamed. -> (answer, thoughts). should_stop() is checked as it streams (True: Stop is raised)."""
    k = key()
    if not k:
        raise RuntimeError('REFUSELESS_KEY_MISSING: the film writer is set to DeepSeek but REFUSELESS_API_KEY is not set '
                           '(add it to your Vast account\'s environment variables and start a new instance), or set the '
                           'writer back to Qwen in Settings')
    body = {'model': model_for(model), 'messages': messages, 'stream': True, 'temperature': 0.3,
            'max_tokens': int(max_tokens or MAX_TOKENS), 'reasoning_effort': 'high' if think else 'off'}
    req = urllib.request.Request(URL.rstrip('/') + '/chat/completions', data=json.dumps(body).encode(),
                                 headers={'Content-Type': 'application/json', 'Authorization': 'Bearer ' + k})
    answer, thoughts = [], []
    try:
        r = (opener or urllib.request.urlopen)(req, timeout=timeout)
    except urllib.error.HTTPError as e:
        why = {401: 'the Refuseless key was refused (check REFUSELESS_API_KEY)', 402: 'your Refuseless account is out of credits',
               403: 'the Refuseless key is not allowed this', 404: f'Refuseless does not know the model {body["model"]}',
               429: 'Refuseless says too many requests; wait a minute'}.get(e.code, f'HTTP {e.code}')
        raise RuntimeError(f'ONLINE_WRITER_FAILED: {why}') from None
    except (urllib.error.URLError, OSError) as e:
        raise RuntimeError(f'ONLINE_WRITER_UNREACHABLE: {e}') from None
    with r:
        for raw in r:
            line = raw.decode('utf-8', 'replace').strip()
            if not line.startswith('data:'):
                continue
            data = line[5:].strip()
            if data == '[DONE]':
                break
            try:
                ch = (json.loads(data).get('choices') or [{}])[0]
            except ValueError:
                continue
            d = ch.get('delta') or {}
            if d.get('reasoning_content'):
                thoughts.append(d['reasoning_content'])
                if on_think: on_think(d['reasoning_content'])
            if d.get('content'):
                answer.append(d['content'])
                if on_text: on_text(d['content'])
            if should_stop and should_stop():
                raise Stop()
    return ''.join(answer).strip(), ''.join(thoughts).strip()


def make_ask(req, *, report_live, poll, pending, say, notes_out, stats, notes_head, retries=3, sleep=time.sleep):
    """The film worker's ask(r) for the online writer: same requests, same ✋ notes (a note restarts the step with it,
    like the local Qwen), thinking streamed live and kept in the thinking log."""
    model = model_for((req.get('remote') or {}).get('model'))

    def ask(r):
        step = r.get('_step', '?')
        think = int(r.get('think_budget') or 0) > 0
        mine = []
        while True:
            extra = ('\n\n' + notes_head + ' '.join(f'({k + 1}) {x}' for k, x in enumerate(mine))) if mine else ''
            msgs = to_messages(r.get('system'), str(r.get('user') or '') + extra, r.get('images'))
            parts = {'think': [], 'text': []}
            def live(kind):
                def on(t):
                    parts[kind].append(t)
                    report_live(step, ('🧠 ' + ''.join(parts['think'])[-3000:] + '\n\n' if parts['think'] else '') + ''.join(parts['text']),
                                thinking=(kind == 'think'))
                return on
            try:
                for attempt in range(retries):
                    try:
                        answer, thoughts = stream(msgs, model=model, think=think, on_text=live('text'), on_think=live('think'),
                                                  should_stop=pending, max_tokens=MAX_TOKENS)
                        break
                    except RuntimeError as e:
                        if attempt == retries - 1 or 'UNREACHABLE' not in str(e): raise
                        sleep(5 * (attempt + 1))
            except Stop:
                c = poll()
                if c and c['kind'] == 'note' and c['text'].strip():
                    mine.append(' '.join(c['text'].split())); notes_out.append({'step': step, 'text': mine[-1]}); say(mine[-1])
                continue                                     # ⏩ (skip thinking) or a note: write this step again
            if think:
                stats.append({'step': step, 'thought_tokens': len(thoughts) // 4, 'cut': False, 'skipped': False, 'online': True})
                if req.get('think_log') and thoughts:
                    try:
                        with open(req['think_log'], 'a') as f: f.write(f'===== {step} (online writer)\n{thoughts}\n\n')
                    except OSError: pass
            return answer
    return ask
