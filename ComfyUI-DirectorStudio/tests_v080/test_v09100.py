"""V0.9.100 📍 automatic positions for film shots (the film writer's brain places everyone; the Director checks it), 🏠 the
room read once per place photo, ⏸ pause after the first shot, faces planned away aren't a fault, and the 🛠 Workshop's
golden staging check. The real film worker runs against a fake online brain (no torch, no GPU)."""
import contextlib, importlib.util, json, os, sys, tempfile, threading, unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock
sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_studio_v090 as v90  # noqa: E402
from studio_fixture import deliver_take  # noqa: E402
Base, sv = v90.Base, v90.sv
PKG = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PKG))
import studio_remote_llm_v0999 as rl  # noqa: E402
import studio_autoblock_v09100 as ab  # noqa: E402

OUTLINE = {'title': 'The Letter', 'logline': 'Maya tells Grandpa she got in.', 'shots': [
    {'seconds': 6, 'framing': 'wide', 'people': ['Maya', 'Grandpa'], 'place': 'Hallway', 'beat': 'Maya rushes in waving an envelope while Grandpa looks up from the bench.', 'lines': []},
    {'seconds': 6, 'framing': 'two shot', 'people': ['Maya', 'Grandpa'], 'place': 'Hallway', 'join': 'carry', 'beat': 'Maya hands Grandpa the envelope; he reads it.', 'lines': []},
    {'seconds': 6, 'framing': 'two shot', 'people': ['Maya', 'Grandpa'], 'place': 'Hallway', 'join': 'cut', 'beat': 'Grandpa stands and hugs her.', 'lines': []}]}
BLOCKING = {'shots': [
    {'n': 1, 'start': [{'who': 'Grandpa', 'side': 'right', 'depth': 'middle', 'posture': 'sitting', 'facing': 'camera', 'on': 'the bench'}],
     'enters': [{'who': 'Maya', 'from': 'left'}],
     'end': [{'who': 'Maya', 'side': 'left', 'depth': 'middle', 'posture': 'standing', 'facing': 'other'},
             {'who': 'Grandpa', 'side': 'right', 'depth': 'middle', 'posture': 'sitting', 'facing': 'other', 'on': 'the bench'}]},
    {'n': 2, 'start': [{'who': 'Maya', 'side': 'right', 'depth': 'front'}],                                 # wrong: it carries on
     'end': [{'who': 'Maya', 'side': 'left', 'depth': 'middle', 'facing': 'other'}, {'who': 'Grandpa', 'side': 'right', 'depth': 'middle', 'posture': 'sitting'}]},
    {'n': 3, 'start': [{'who': 'Maya', 'side': 'right', 'depth': 'middle'}, {'who': 'Grandpa', 'side': 'left', 'depth': 'middle'}],   # a swap
     'end': [{'who': 'Maya', 'side': 'center', 'depth': 'middle'}, {'who': 'Grandpa', 'side': 'center', 'depth': 'middle'}]}],
    'sets': {'Hallway': {'openings': [{'type': 'door', 'side': 'back'}], 'furniture': [{'what': 'bench', 'side': 'right', 'depth': 'middle'}], 'open': 'left'}}}
SEEN = []


class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        user = body['messages'][-1]['content']; SEEN.append(user)
        if 'Plan the film now' in user: reply = json.dumps(OUTLINE)
        elif 'Write the blocking' in user: reply = json.dumps(self.server.blocking)
        else: reply = json.dumps({'direction': 'Maya hands Grandpa the envelope. At once he opens it and reads, his eyes going wide. By the end he looks up at her.'})
        self.send_response(200); self.send_header('Content-Type', 'text/event-stream'); self.end_headers()
        for i in range(0, len(reply), 60):
            self.wfile.write(b'data: ' + json.dumps({'choices': [{'delta': {'content': reply[i:i + 60]}}]}).encode() + b'\n\n')
        self.wfile.write(b'data: [DONE]\n\n')


SRV = ThreadingHTTPServer(('127.0.0.1', 0), H); SRV.blocking = BLOCKING
threading.Thread(target=SRV.serve_forever, daemon=True).start()
URL = f'http://127.0.0.1:{SRV.server_address[1]}/v1'


class AutoPositions(Base):
    def setUp(self):
        super().setUp(); SEEN.clear(); SRV.blocking = BLOCKING
        self.env = mock.patch.dict(os.environ, {'REFUSELESS_API_KEY': 'rk-test'}); self.env.start()
        self.url = mock.patch.object(rl, 'URL', URL); self.url.start()

    def tearDown(self):
        self.url.stop(); self.env.stop(); super().tearDown()

    def run_worker(self, req):
        d = Path(tempfile.mkdtemp(dir=self.t))
        req = {**req, 'package_dir': str(PKG), 'progress': str(d / 'p.json'), 'partial': str(d / 'part.json')}
        (d / 'req.json').write_text(json.dumps(req))
        spec = importlib.util.spec_from_file_location('fw_block', str(PKG / 'studio_film_worker_v0936.py')); w = importlib.util.module_from_spec(spec); spec.loader.exec_module(w)
        old = sys.modules.get('torch'), sys.argv
        sys.modules['torch'] = None
        sys.argv = ['w', str(d / 'req.json'), str(d / 'out.json')]
        try:
            with contextlib.redirect_stdout(open(os.devnull, 'w')): w.main()
        finally:
            if old[0] is None: sys.modules.pop('torch', None)
            else: sys.modules['torch'] = old[0]
            sys.argv = old[1]
        return json.loads((d / 'out.json').read_text())

    def write_film(self):
        self.s.setting(film_brain='deepseek')
        req = self.s.film_request('Maya tells Grandpa she got into college; he is speechless, then hugs her.', 24, pictures_dir=tempfile.mkdtemp(dir=self.t))
        out = self.run_worker(req)
        return req, out, self.s.film_from_reply(req, out)

    def test_the_whole_film_is_placed_and_checked_before_shots_are_written(self):
        req, out, film = self.write_film()
        self.assertIn('blocking', req); self.assertEqual(req['blocking']['need_read'], ['Hallway'])
        blk = [u for u in SEEN if 'Write the blocking' in u]
        self.assertEqual(len(blk), 1, 'one request for the whole film')
        self.assertIn('Hallway: no room notes', blk[0])
        i_block = SEEN.index(blk[0]); shots = [u for u in SEEN[i_block + 1:]]
        self.assertTrue(shots and all('THE DIRECTOR SET WHERE EVERYONE IS' in u or 'comes in' in u.lower() for u in shots),
                        'every shot is written from its positions')
        p1, p2, p3 = (film['shots'][k]['positions'] for k in range(3))
        self.assertEqual(p1['enters'], [{'who': 'Maya', 'from': 'left'}])
        s2 = {r['who']: r for r in p2['start']}
        self.assertEqual((s2['Maya']['x'], s2['Grandpa']['x'], s2['Grandpa']['posture']), (0.3, 0.7, 'sitting'), '🔗 carry: from the end of shot 1')
        s3 = {r['who']: r for r in p3['start']}
        self.assertLess(s3['Maya']['x'], s3['Grandpa']['x'], '✂ the swap was put back')
        self.assertTrue(all(sh.get('positions_auto') == ab.sig(sh['positions']) for sh in film['shots']))
        self.assertEqual(film['auto_positions'], 3)
        self.assertTrue(any('corrected by the Director' in w for w in film['warnings']))
        self.assertEqual(self.s.set_facts(), {}, "the online brain never saw the photo: its room notes aren't kept")

    def test_the_blocking_thinks_with_the_plan(self):
        self.s.setting(film_brain='deepseek', film_writer='think_plan')
        req = self.s.film_request('Maya tells Grandpa she got into college.', 24, pictures_dir=tempfile.mkdtemp(dir=self.t))
        self.assertTrue(req.get('think'))
        bodies = []
        orig = H.do_POST
        def spy(h):
            n = int(h.headers['Content-Length']); raw = h.rfile.read(n); bodies.append(json.loads(raw))
            import io; h.rfile = io.BytesIO(raw); h.headers.replace_header('Content-Length', str(n)); return orig(h)
        with mock.patch.object(H, 'do_POST', spy): self.run_worker(req)
        eff = [(('blocking' if 'Write the blocking' in b['messages'][-1]['content'] else 'plan' if 'Plan the film now' in b['messages'][-1]['content'] else 'shot'),
                b.get('reasoning_effort')) for b in bodies]
        self.assertIn(('plan', 'high'), eff); self.assertIn(('blocking', 'high'), eff)
        self.assertTrue(all(e == 'off' for k, e in eff if k == 'shot'))

    def test_planned_shots_know_their_dots_are_automatic_until_you_move_one(self):
        _, _, film = self.write_film()
        r = self.s.plan_film(film, count=1)
        p = self.s.plan_record(self.s.state(), r['plans'][0]['shot'], r['plans'][0]['take'])
        self.assertTrue(p.get('auto_positions')); self.assertTrue((p['spec'].get('positions') or {}).get('enters'))
        moved = json.loads(json.dumps(film)); moved['shots'][0]['positions']['start'][0]['x'] = 0.9
        self.assertFalse(self.s._auto_dots(moved, {'n': 1, 'positions': moved['shots'][0]['positions']}), 'moved: they are yours')
        self.assertTrue(self.s._auto_dots(film, {'n': 1, 'positions': film['shots'][0]['positions']}))

    def test_off_in_settings_and_a_bad_answer_never_breaks_the_film(self):
        self.s.setting(auto_block=False)
        self.assertNotIn('blocking', self.s.film_request('Maya and Grandpa talk.', 24))
        self.s.setting(auto_block=True)
        SRV.blocking = 'I cannot do JSON today'
        _, out, film = self.write_film()
        self.assertTrue(film['shots'] and all(len(sh['direction']) > 8 for sh in film['shots']))
        self.assertTrue(any('could not be read' in w for w in film['warnings']))
        self.assertFalse(any(sh.get('positions_auto') for sh in film['shots']))

    def test_rooms_are_read_once_by_qwen_and_kept(self):
        d = tempfile.mkdtemp(dir=self.t)
        req = self.s.film_request('Maya tells Grandpa she got into college.', 24, pictures_dir=d)    # Qwen on this GPU
        b = req['blocking']
        self.assertEqual(b['unread'], ['Hallway']); self.assertTrue(any(l.startswith('The place, Hallway') for l, _ in b['pictures']))
        self.assertNotIn('need_read', b)
        res = {'blocking': {'positions': {}, 'warnings': [], 'sets': BLOCKING['sets']}}
        self.s._apply_blocking({'shots': []}, req, res)
        facts = self.s.set_facts(); self.assertEqual(len(facts), 1)
        self.assertEqual(list(facts.values())[0]['openings'], [{'type': 'door', 'side': 'back', 'depth': 'back'}])   # V0.9.101 doors have a depth
        b2 = self.s.film_request('Maya tells Grandpa she got into college.', 24, pictures_dir=tempfile.mkdtemp(dir=self.t))['blocking']
        self.assertEqual(b2['unread'], []); self.assertIn('Hallway', b2['sets'])
        self.assertIn('a door at the back', ab.set_text('Hallway', b2['sets']['Hallway']))
        self.assertIsNone(self.s.set_read_request(tempfile.mkdtemp(dir=self.t)), 'nothing left to read')

    def test_online_brain_gets_rooms_read_by_qwen_first(self):
        self.s.setting(film_brain='deepseek')
        sr = self.s.set_read_request(tempfile.mkdtemp(dir=self.t))
        self.assertEqual(len(sr['sets_only']), 1); self.assertNotIn('remote', sr)
        self.assertTrue(Path(sr['sets_only'][0]['images'][0][1]).is_file())
        n = self.s.record_sets(sr, {'set_replies': ['```json\n{"openings": [{"type": "doorway", "side": "left"}], "open": "center"}\n```']})
        self.assertEqual(n, 1)
        b = self.s.film_request('Maya and Grandpa talk.', 24, pictures_dir=tempfile.mkdtemp(dir=self.t))['blocking']
        self.assertNotIn('need_read', b); self.assertNotIn('pictures', b, 'the online brain gets no photos')
        self.assertEqual(b['sets']['Hallway']['openings'][0]['side'], 'left')
        routes = (PKG / 'studio_routes_v080.py').read_text()
        self.assertIn("sv.read_rooms(s, d, prog, port_fn, _queue_busy)", routes)

    def test_pause_after_the_first_shot(self):
        from test_studio_v081 import fake_comfy
        sent = []; op = fake_comfy(sent=sent)
        self.s.storyboard(['Maya and Grandpa stand together', 'they keep talking', 'Maya waves goodbye'])
        self.s.start_chain(pause_first=True)
        self.assertTrue(self.s.state()['chain']['pause_first'])
        self.assertEqual(self.s.chain_step('http://x', opener=op), 'sent')
        deliver_take(self.s, self.s.plan_record(self.s.state(), 1, 1), 'Duo01_take.mp4'); self.s.sync(); self.s.analyze_pending()
        self.assertEqual(self.s.chain_step('http://x', opener=op), 'waiting_for_you')
        self.s.review(1, 1, 'ACCEPTED')
        self.assertEqual(self.s.chain_step('http://x', opener=op), 'sent')
        deliver_take(self.s, self.s.plan_record(self.s.state(), 2, 1), 'Shot02_take.mp4'); self.s.sync(); self.s.analyze_pending()
        self.assertEqual(self.s.chain_step('http://x', opener=op), 'sent', 'after the first shot it runs on its own')
        self.assertEqual(len(sent), 3)

    def test_page_and_workshop(self):
        html = (PKG / 'web' / 'index.html').read_text()
        for x in ('id="autoBlock"', "setv('auto_block'", 'id="chainPause"', 'pause_first:pause', "p.stage==='blocking'", '📍 auto positions'):
            self.assertIn(x, html)
        import studio_workshop_v0995 as wsh
        self.assertIsNone(wsh.allowed('tests_v080/golden_staging.json')); self.assertIsNone(wsh.allowed('tests_v080/test_golden_staging.py'))
        self.assertIn('test_golden_staging', (PKG / 'studio_workshop_v0995.py').read_text())


if __name__ == '__main__':
    unittest.main()
