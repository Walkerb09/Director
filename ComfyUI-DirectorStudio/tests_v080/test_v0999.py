"""V0.9.99 🌐 the 🎬 film writer online: DeepSeek V4.1 (uncensored) through Refuseless, per project. Here a fake
Refuseless (OpenAI-style, streamed) stands in; the real film worker runs against it, and no torch is ever imported."""
import contextlib, importlib.util, json, os, sys, tempfile, threading, unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock
sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_studio_v090 as v90  # noqa: E402
Base, sv = v90.Base, v90.sv
PKG = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PKG))
import studio_remote_llm_v0999 as rl  # noqa: E402
import studio_film_v0936 as fm  # noqa: E402

SEEN = []


class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        SEEN.append({'auth': self.headers.get('Authorization'), 'body': body})
        user = body['messages'][-1]['content']
        if self.server.code:
            self.send_response(self.server.code); self.end_headers(); self.wfile.write(b'{}'); return
        reply = ('\n\n' + json.dumps(v90.MakeAFilm.OUTLINE)) if 'Plan the film now' in user else json.dumps({'direction': v90.MakeAFilm.SHOT2})
        chunks = ([{'choices': [{'delta': {'reasoning_content': 'Who stands where? '}}]}] if body.get('reasoning_effort') == 'high' else [])
        chunks += [{'choices': [{'delta': {'content': reply[i:i + 40]}}]} for i in range(0, len(reply), 40)]
        self.send_response(200); self.send_header('Content-Type', 'text/event-stream'); self.end_headers()
        for c in chunks: self.wfile.write(b'data: ' + json.dumps(c).encode() + b'\n\n')
        self.wfile.write(b'data: [DONE]\n\n')


def serve():
    s = ThreadingHTTPServer(('127.0.0.1', 0), H); s.code = 0
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return s, f'http://127.0.0.1:{s.server_address[1]}/v1'


SRV, URL = serve()


class OnlineWriter(Base):
    def setUp(self):
        super().setUp(); SEEN.clear(); SRV.code = 0
        self.env = mock.patch.dict(os.environ, {'REFUSELESS_API_KEY': 'rk-secret'}); self.env.start()
        self.url = mock.patch.object(rl, 'URL', URL); self.url.start()

    def tearDown(self):
        self.url.stop(); self.env.stop(); super().tearDown()

    def run_worker(self, req):
        d = Path(tempfile.mkdtemp(dir=self.t))
        req = {**req, 'package_dir': str(PKG), 'progress': str(d / 'p.json'), 'partial': str(d / 'part.json'), 'think_log': str(d / 'thinking.txt')}
        (d / 'req.json').write_text(json.dumps(req))
        spec = importlib.util.spec_from_file_location('fw_online', str(PKG / 'studio_film_worker_v0936.py')); w = importlib.util.module_from_spec(spec); spec.loader.exec_module(w)
        old = sys.modules.get('torch'), sys.argv
        sys.modules['torch'] = None                     # importing torch would fail: the online writer never loads a model
        sys.argv = ['w', str(d / 'req.json'), str(d / 'out.json')]
        try:
            with contextlib.redirect_stdout(open(os.devnull, 'w')): w.main()
        finally:
            if old[0] is None: sys.modules.pop('torch', None)
            else: sys.modules['torch'] = old[0]
            sys.argv = old[1]
        return json.loads((d / 'out.json').read_text()), (d / 'req.json').read_text(), d

    def test_setting_is_per_project_and_uncensored_only(self):
        self.assertEqual(self.s.film_request('Maya and Grandpa talk.', 24).get('remote'), None)        # default: Qwen, unchanged
        self.s.setting(film_brain='deepseek')
        req = self.s.film_request('Maya and Grandpa talk.', 24)
        self.assertEqual(req['remote'], {'provider': 'refuseless', 'model': 'deepseek-v4.1-flash-abliterated'})
        self.s.setting(film_brain_model='deepseek-v4.1-flash-abliterated-fast')
        self.assertEqual(self.s.film_request('Maya and Grandpa talk.', 24)['remote']['model'], 'deepseek-v4.1-flash-abliterated-fast')
        for bad in ('deepseek-v4.1-flash-fast', 'gpt-x', ''):
            with self.assertRaisesRegex(sv.StudioError, 'FILM_BRAIN_MODEL'): self.s.setting(film_brain_model=bad)
        with self.assertRaisesRegex(sv.StudioError, 'FILM_BRAIN_QWEN_OR_DEEPSEEK'): self.s.setting(film_brain='gpt')
        self.assertEqual(rl.model_for('deepseek-v4.1-flash-fast'), rl.DEFAULT)                     # a censored id never gets through
        self.assertTrue(all('abliterated' in k for k in rl.MODELS))
        self.assertIn('online_writer', self.s.summary()); self.assertTrue(self.s.summary()['online_writer']['key_set'])
        self.assertNotIn('rk-secret', json.dumps(self.s.state(), default=str))

    def test_the_film_is_written_online(self):
        self.s.setting(film_brain='deepseek')
        req = self.s.film_request('Maya tells Grandpa she got into college; he is speechless, then proud.', 24)
        out, req_file, d = self.run_worker(req)
        self.assertEqual(json.loads(out['outline_reply'])['title'], 'The Letter')
        self.assertTrue(out['shot_replies'] and all('direction' in json.loads(x) for x in out['shot_replies']))
        self.assertNotIn('rk-secret', req_file)                                                   # the key is never in the request file
        self.assertTrue(SEEN and all(x['auth'] == 'Bearer rk-secret' for x in SEEN))
        b = SEEN[0]['body']
        self.assertEqual(b['model'], 'deepseek-v4.1-flash-abliterated'); self.assertTrue(b['stream'])
        self.assertEqual(b['reasoning_effort'], 'off'); self.assertEqual(b['max_tokens'], rl.MAX_TOKENS)
        self.assertNotIn('image', json.dumps(b))                                                  # no picture ever sent
        res = self.s.film_from_reply(req, out)
        self.assertGreaterEqual(len(res['shots']), 1)

    def test_thinking_follows_the_film_writer_setting(self):
        self.s.setting(film_brain='deepseek', film_writer='think_plan', auto_block=False)   # V0.9.100: the 📍 blocking step thinks too (test_v09100)
        req = self.s.film_request('Maya tells Grandpa she got into college.', 24)
        self.assertTrue(req.get('think'))
        out, _, d = self.run_worker(req)
        self.assertEqual(SEEN[0]['body']['reasoning_effort'], 'high')                            # the plan thinks
        self.assertTrue(all(x['body']['reasoning_effort'] == 'off' for x in SEEN[1:]))            # the shots don't (think_plan)
        self.assertIn('Who stands where?', (d / 'thinking.txt').read_text())
        self.assertEqual(json.loads(out['outline_reply'])['title'], 'The Letter')

    def test_pictures_become_notes(self):
        msgs = rl.to_messages('sys', 'Plan it', [('your photo of Maya', '/x/maya.png')])
        self.assertEqual(len(msgs), 2); self.assertIsInstance(msgs[1]['content'], str)
        self.assertIn('not sent to the online writer', msgs[1]['content']); self.assertNotIn('/x/maya.png', json.dumps(msgs))

    def test_run_uses_no_gpu_and_reports_errors(self):
        self.s.setting(film_brain='deepseek')
        req = self.s.film_request('Maya and Grandpa talk.', 24)
        calls = []
        import studio_workshop_v0995 as wsh
        with mock.patch.dict(os.environ, {'DIRECTOR_FILM_FAKE': '', 'REFUSELESS_URL': URL}), \
             mock.patch.object(wsh, 'release_gpu', lambda *a: calls.append(a)):
            os.environ.pop('DIRECTOR_FILM_FAKE', None)
            out = fm.run(req, qwen_python='/no/such/qwen/python', busy=lambda: True, timeout=120)   # busy is ignored online
        self.assertEqual(json.loads(out['outline_reply'])['title'], 'The Letter'); self.assertEqual(calls, [])
        with mock.patch.dict(os.environ, {'REFUSELESS_API_KEY': ''}):
            with self.assertRaisesRegex(RuntimeError, 'REFUSELESS_KEY_MISSING'): fm.run(req, qwen_python='/x', timeout=30)
        SRV.code = 402
        with self.assertRaisesRegex(RuntimeError, 'out of credits'):
            rl.stream([{'role': 'user', 'content': 'x'}], model=rl.DEFAULT)

    def test_page_and_routes(self):
        html = (PKG / 'web' / 'index.html').read_text()
        self.assertIn('id="filmBrain"', html); self.assertIn("setv('film_brain'", html); self.assertIn('photos are not sent', html)
        routes = (PKG / 'studio_routes_v080.py').read_text()
        self.assertEqual(routes.count("and not req.get('remote')") + routes.count("and not rq.get('remote')"), 2)   # no GPU wait online


if __name__ == '__main__':
    unittest.main()
