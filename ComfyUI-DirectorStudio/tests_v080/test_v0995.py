"""V0.9.95 🛠 the workshop: Qwen inside the Director. Chat, uploads (pictures, text, zips, videos), Qwen READs / SEARCHes
the Director's files and PROPOSES changes; nothing changes until Apply; a snapshot first, a check after (rolled back when it
fails), ↩ Undo, and set aside / reapply around updates. Qwen is kept loaded and gives the GPU back for H3 and other jobs."""
import io, json, os, stat, subprocess, sys, tempfile, textwrap, time, unittest, zipfile
from pathlib import Path
HERE = Path(__file__).resolve().parent; ROOT = HERE.parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(ROOT))
import studio_workshop_v0995 as ws

TARGET = 'tests_v080/_ws_scratch_target.py'


class Base(unittest.TestCase):
    def setUp(self):
        self.t = Path(tempfile.mkdtemp()); self.store = ws.Store(self.t)
        self.target = ROOT / TARGET
        self.target.write_text('def greet():\n    return "hello"\n\nVALUE = 1\n')

    def tearDown(self):
        for p in (self.target, ROOT / 'tests_v080/_ws_scratch_new.py'):
            if p.exists(): p.unlink()


class Parsing(Base):
    def test_tools_and_edits(self):
        r = ('I will look first.\n<<<READ studio_v080.py:10-40>>>\n<<<SEARCH def plan>>>\n'
             f'<<<EDIT {TARGET}\n<<<FIND\n    return "hello"\n===REPLACE\n    return "hi"\n>>>END\n'
             '<<<NEW tests_v080/_ws_scratch_new.py\nX = 2\n>>>END\nDone.')
        g = ws.parse(r)
        self.assertEqual(g['reads'], ['studio_v080.py:10-40']); self.assertEqual(g['searches'], ['def plan'])
        self.assertEqual(g['edits'][0], {'path': TARGET, 'find': '    return "hello"', 'replace': '    return "hi"'})
        self.assertEqual(g['edits'][1], {'path': 'tests_v080/_ws_scratch_new.py', 'new': 'X = 2\n'})
        self.assertNotIn('<<<', g['text']); self.assertIn('Done.', g['text'])
        self.assertEqual(ws.parse('<think>secret plan</think>Answer')['text'], 'Answer')

    def test_what_may_change(self):
        self.assertIsNotNone(ws.allowed('studio_v080.py')); self.assertIsNotNone(ws.allowed('web/index.html'))
        for bad in ('../etc/passwd', '/etc/passwd', 'studio_workshop_v0995.py', 'studio_workshop_worker_v0995.py', 'package_manifest.json',
                    'verify_package.py', 'models/x.safetensors', 'originals/a.png', '.env', 'my_token.txt'):
            self.assertIsNone(ws.allowed(bad), bad)
        self.assertIsNotNone(ws.readable('studio_workshop_v0995.py'))          # Qwen may read the workshop, not change it
        self.assertIn('studio_v080.py', ws.file_index())

    def test_read_and_search(self):
        r = ws.do_read(f'{TARGET}:1-2'); self.assertIn('    1| def greet():', r); self.assertIn('read 1-2', r)
        self.assertIn('no such file', ws.do_read('../../etc/passwd'))
        self.assertIn(f'{TARGET}:2:', ws.do_search(r'return "hello"'))
        self.assertIn('bad pattern', ws.do_search('('))


class ProposeApplyUndo(Base):
    def test_propose(self):
        p = ws.propose([{'path': TARGET, 'find': '    return "hello"', 'replace': '    return "hi"'}])
        self.assertTrue(p['ok']); self.assertIn('-    return "hello"', p['files'][0]['diff']); self.assertIn('+    return "hi"', p['files'][0]['diff'])
        self.assertEqual(self.target.read_text().count('hello'), 1, 'a proposal changes nothing')
        bad = ws.propose([{'path': TARGET, 'find': 'nope', 'replace': 'x'}]); self.assertFalse(bad['ok']); self.assertIn('not in the file', bad['files'][0]['why'])
        self.target.write_text('A = 1\nA = 1\n')
        twice = ws.propose([{'path': TARGET, 'find': 'A = 1', 'replace': 'A = 2'}]); self.assertIn('2 times', twice['files'][0]['why'])
        prot = ws.propose([{'path': 'package_manifest.json', 'find': '{', 'replace': '['}]); self.assertFalse(prot['ok'])

    def test_apply_check_undo(self):
        p = ws.propose([{'path': TARGET, 'find': '    return "hello"', 'replace': '    return "hi"'},
                        {'path': 'tests_v080/_ws_scratch_new.py', 'new': 'X = 2\n'}])
        rec = ws.apply(self.store, p)
        self.assertIn('return "hi"', self.target.read_text()); self.assertTrue((ROOT / 'tests_v080/_ws_scratch_new.py').exists())
        self.assertTrue(rec['restart']); self.assertEqual(len(self.store.changes()), 1)
        ws.undo(self.store, rec['id'])
        self.assertIn('return "hello"', self.target.read_text()); self.assertFalse((ROOT / 'tests_v080/_ws_scratch_new.py').exists())
        with self.assertRaisesRegex(ValueError, 'ALREADY_UNDONE'): ws.undo(self.store, rec['id'])

    def test_a_change_that_breaks_python_is_rolled_back(self):
        p = ws.propose([{'path': TARGET, 'find': '    return "hello"', 'replace': '    return "hi"(('}])
        with self.assertRaisesRegex(ValueError, 'CHANGE_FAILED_ITS_CHECK'): ws.apply(self.store, p)
        self.assertIn('return "hello"', self.target.read_text()); self.assertEqual(self.store.changes(), [])

    def test_stale_proposal_and_later_change(self):
        p = ws.propose([{'path': TARGET, 'find': 'VALUE = 1', 'replace': 'VALUE = 2'}])
        self.target.write_text(self.target.read_text().replace('VALUE = 1', 'VALUE = 9'))
        with self.assertRaisesRegex(ValueError, 'PROPOSAL_NO_LONGER_FITS'): ws.apply(self.store, p)
        r1 = ws.apply(self.store, ws.propose([{'path': TARGET, 'find': 'VALUE = 9', 'replace': 'VALUE = 2'}]))
        ws.apply(self.store, ws.propose([{'path': TARGET, 'find': 'VALUE = 2', 'replace': 'VALUE = 3'}]))
        with self.assertRaisesRegex(ValueError, 'CHANGED_SINCE'): ws.undo(self.store, r1['id'])

    def test_set_aside_for_an_update_and_reapply(self):
        ws.apply(self.store, ws.propose([{'path': TARGET, 'find': 'VALUE = 1', 'replace': 'VALUE = 2'}]))
        ws.apply(self.store, ws.propose([{'path': TARGET, 'find': '    return "hello"', 'replace': '    return "hey"'}]))
        self.assertEqual(ws.revert_all(self.store), [TARGET])
        self.assertEqual(self.target.read_text(), 'def greet():\n    return "hello"\n\nVALUE = 1\n')
        res = ws.reapply(self.store); self.assertEqual([r for _, r in res], ['ok', 'ok'])
        self.assertIn('VALUE = 2', self.target.read_text()); self.assertIn('"hey"', self.target.read_text())
        # the update changed the line: that change no longer fits, the other still does
        ws.revert_all(self.store); self.target.write_text(self.target.read_text().replace('VALUE = 1', 'COUNT = 1'))
        res = dict(ws.reapply(self.store)); self.assertEqual(sorted(v == 'ok' for v in res.values()), [False, True])

    def test_command_line(self):
        r = subprocess.run([sys.executable, str(ROOT / 'studio_workshop_v0995.py'), '--projects', str(self.t), '--list'], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        ws.apply(self.store, ws.propose([{'path': TARGET, 'find': 'VALUE = 1', 'replace': 'VALUE = 2'}]))
        r = subprocess.run([sys.executable, str(ROOT / 'studio_workshop_v0995.py'), '--projects', str(self.t), '--revert-all'], capture_output=True, text=True)
        self.assertIn('WORKSHOP_REVERTED 1 file(s)', r.stdout, r.stderr); self.assertIn('VALUE = 1', self.target.read_text())
        r = subprocess.run([sys.executable, str(ROOT / 'studio_workshop_v0995.py'), '--projects', str(self.t), '--reapply'], capture_output=True, text=True)
        self.assertIn('WORKSHOP_REAPPLIED 1 of 1', r.stdout, r.stderr)


class Uploads(Base):
    def test_text_image_zip_video(self):
        a = ws.add_upload(self.store, 'error.log', b'Traceback (most recent call last):\n  boom\n')
        self.assertEqual(a['kind'], 'text'); self.assertIn('boom', a['text'])
        import numpy as np, cv2
        ok, png = cv2.imencode('.png', np.zeros((20, 20, 3), np.uint8))
        im = ws.add_upload(self.store, 'shot.png', png.tobytes()); self.assertEqual(im['kind'], 'image')
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, 'w') as z:
            z.writestr('game/scripts/main.gml', 'show_debug_message("hi");'); z.writestr('../evil.txt', 'no'); z.writestr('/abs.txt', 'no')
        zp = ws.add_upload(self.store, 'game.zip', buf.getvalue())
        self.assertEqual(zp['files'], [f"upload:{zp['id']}/unzipped/game/scripts/main.gml"])
        self.assertFalse((self.store.root / 'uploads' / 'evil.txt').exists())
        self.assertIn('show_debug_message', ws.do_read(zp['files'][0], self.store))
        self.assertIn('no such file', ws.do_read(f"upload:{zp['id']}/../../chats", self.store))
        v = self.t / 'v.mp4'
        subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-y', '-f', 'lavfi', '-i', 'testsrc=size=160x284:rate=12:duration=2', '-pix_fmt', 'yuv420p', str(v)], check=True)
        vd = ws.add_upload(self.store, 'clip.mp4', v.read_bytes()); self.assertEqual(vd['kind'], 'video'); self.assertGreaterEqual(len(vd.get('frames') or []), 3)
        sent, images, att = ws.user_message(self.store, 'look at these', [a['id'], im['id'], zp['id'], vd['id']])
        self.assertIn('boom', sent); self.assertIn('main.gml', sent); self.assertEqual(len(images), ws.MAX_IMAGES)   # 1 picture + 5 of 6 frames
        self.assertEqual([x['kind'] for x in att], ['text', 'image', 'zip', 'video'])
        self.assertEqual(ws.safe_name('../../a b?.png'), 'a b_.png')


class Turns(Base):
    def test_reads_then_proposes(self):
        c = self.store.new_chat()
        replies = iter([f'Let me look.\n<<<READ {TARGET}>>>',
                        f'Here is the fix.\n<<<EDIT {TARGET}\n<<<FIND\n    return "hello"\n===REPLACE\n    return "hi there"\n>>>END\nRestart ComfyUI and try it.'])
        seen = []
        def ask(msgs, cb): seen.append(msgs); r = next(replies); cb(r); return r
        m = ws.turn(self.store, c['id'], 'Make greet say hi there', [], ask=ask)
        self.assertEqual(len(seen), 2); self.assertIn('def greet():', seen[1][-1]['text'])          # the file came back to Qwen
        self.assertTrue(seen[0][0]['text'].startswith("You are the Director Studio's workshop assistant")); self.assertIn('studio_v080.py', seen[0][0]['text'])
        self.assertTrue(m['proposal']['ok']); self.assertEqual(m['tools'], [f'READ {TARGET}']); self.assertIn('Restart ComfyUI', m['text'])
        page = ws.chat_for_page(self.store.chat(c['id']))
        self.assertEqual([x['role'] for x in page['messages']], ['user', 'assistant'])
        self.assertEqual(self.store.chat(c['id'])['title'], 'Make greet say hi there')
        rec = ws.apply_from_chat(self.store, c['id'], m['proposal']['id'])
        self.assertIn('hi there', self.target.read_text()); self.assertEqual(self.store.chat(c['id'])['messages'][-1]['proposal']['state'], 'applied')
        with self.assertRaisesRegex(ValueError, 'ALREADY_APPLIED'): ws.apply_from_chat(self.store, c['id'], m['proposal']['id'])

    def test_tool_rounds_are_capped(self):
        c = self.store.new_chat(); n = [0]
        def ask(msgs, cb): n[0] += 1; return '<<<SEARCH greet>>>'
        ws.turn(self.store, c['id'], 'loop', [], ask=ask)
        self.assertEqual(n[0], ws.MAX_TOOL_ROUNDS + 1)

    def test_history_keeps_the_newest_and_only_its_pictures(self):
        c = {'messages': [{'role': 'user', 'text': 'x' * 50000, 'images': ['/a.png']}, {'role': 'assistant', 'text': 'y' * 50000},
                          {'role': 'user', 'text': 'newest', 'images': ['/b.png']}]}
        h = ws.history_messages(c)
        self.assertEqual(h[-1]['images'], ['/b.png']); self.assertEqual(len(h), 2)


DDG = ('<a class="result__a" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fdocs.comfy.org%2Fnodes">ComfyUI <b>nodes</b></a>'
       '<a class="result__snippet" href="x">How custom nodes register routes.</a>'
       '<a class="result__a" href="https://example.org/b">Second</a>')
PAGE = b'<html><head><title>Docs</title><script>evil()</script></head><body><nav>menu</nav><p>Routes use aiohttp.</p></body></html>'


class Web(Base):
    def fake_get(self, url, timeout=20):
        self.urls.append(url)
        if 'duckduckgo' in url: return DDG.encode(), 'text/html', url
        return PAGE, 'text/html; charset=utf-8', url

    def setUp(self):
        super().setUp(); self.urls = []
        self.env = {k: os.environ.pop(k) for k in ('BRAVE_API_KEY', 'TAVILY_API_KEY') if k in os.environ}

    def tearDown(self):
        os.environ.update(self.env); super().tearDown()

    def test_search_and_fetch(self):
        r = ws.tool_web('comfyui custom node routes', get=self.fake_get)
        self.assertIn(ws.WEB_NOTICE, r); self.assertIn('https://docs.comfy.org/nodes', r); self.assertIn('How custom nodes register', r)
        f = ws.tool_fetch('https://docs.comfy.org/nodes', get=self.fake_get)
        self.assertIn('Routes use aiohttp.', f); self.assertNotIn('evil()', f); self.assertNotIn('menu', f); self.assertIn('== Docs', f)

    def test_private_addresses_are_refused(self):
        for u in ('http://127.0.0.1:8188/director/api/workshop/status', 'http://localhost:8188/', 'http://169.254.169.254/latest/meta-data',
                  'http://10.0.0.5/', 'file:///etc/passwd', 'ftp://example.org/x'):
            with self.assertRaises(ValueError, msg=u): ws.check_url(u)
            self.assertIn("couldn't read it", ws.tool_fetch(u))

    def test_parse_and_turn(self):
        g = ws.parse('<<<WEB h3 ref2va prompt guide>>>\n<<<FETCH https://example.org/a>>>')
        self.assertEqual(g['webs'], ['h3 ref2va prompt guide']); self.assertEqual(g['fetches'], ['https://example.org/a'])
        c = self.store.new_chat(); replies = iter(['<<<WEB comfyui routes>>>\n<<<FETCH https://docs.comfy.org/nodes>>>', 'They use aiohttp routes.'])
        seen = []
        def ask(msgs, cb): seen.append(msgs); return next(replies)
        m = ws.turn(self.store, c['id'], 'how do routes work?', [], ask=ask, web_get=self.fake_get)
        self.assertIn('<<<WEB search words>>>', seen[0][0]['text']); self.assertIn('never put the person', seen[0][0]['text'])
        self.assertIn('Routes use aiohttp.', seen[1][-1]['text']); self.assertEqual(m['tools'], ['🌐 comfyui routes', '🌐 https://docs.comfy.org/nodes'])

    def test_switched_off(self):
        c = self.store.new_chat(); replies = iter(['<<<WEB anything>>>', 'ok'])
        seen = []
        def ask(msgs, cb): seen.append(msgs); return next(replies)
        ws.turn(self.store, c['id'], 'hi', [], ask=ask, web=False, web_get=self.fake_get)
        self.assertNotIn('<<<WEB', seen[0][0]['text']); self.assertIn('switched off', seen[0][0]['text'])
        self.assertEqual(self.urls, []); self.assertIn('switched off for this chat', seen[1][-1]['text'])


FAKE_WORKER = textwrap.dedent('''\
    #!{py}
    import json, sys
    print(json.dumps({{"event": "ready"}}), flush=True)
    for line in sys.stdin:
        r = json.loads(line)
        if r.get("cmd") == "quit": break
        for piece in ["Hel", "lo"]: print(json.dumps({{"id": r["id"], "delta": piece}}), flush=True)
        print(json.dumps({{"id": r["id"], "done": True, "reply": "Hello"}}), flush=True)
    ''')


class KeptLoaded(unittest.TestCase):
    def test_loads_answers_streams_and_gives_the_gpu_back(self):
        d = Path(tempfile.mkdtemp()); fake = d / 'fakepython'; fake.write_text(FAKE_WORKER.format(py=sys.executable)); fake.chmod(0o755)
        b = ws.Brain(); s = b.start(fake, 'fake/model', wait_ready=20)
        self.assertEqual(s['state'], 'ready')
        parts = []; self.assertEqual(b.ask([{'role': 'user', 'text': 'hi'}], parts.append), 'Hello'); self.assertEqual(parts, ['Hel', 'lo'])
        old = ws.BRAIN; ws.BRAIN = b
        try: ws.release_gpu('H3')
        finally: ws.BRAIN = old
        self.assertEqual(b.state, 'off'); self.assertIn('H3', b.reason)
        with self.assertRaisesRegex(RuntimeError, 'NOT_LOADED'): b.ask([{'role': 'user', 'text': 'hi'}])
        ws.release_gpu('nothing loaded')                                   # no-op when off

    def test_idle_unload(self):
        d = Path(tempfile.mkdtemp()); fake = d / 'fakepython'; fake.write_text(FAKE_WORKER.format(py=sys.executable)); fake.chmod(0o755)
        b = ws.Brain(); b.start(fake, 'fake/model', wait_ready=20); b.last = time.time() - ws.IDLE_MINUTES * 60 - 5
        b.idle_check(); self.assertEqual(b.state, 'off')


class Wired(unittest.TestCase):
    def test_hooks_and_routes(self):
        for f, n in (('studio_v080.py', 2), ('studio_rewrite_v0913.py', 2), ('studio_check_v0915.py', 1), ('studio_film_v0936.py', 1)):
            self.assertEqual((ROOT / f).read_text().count('_wsh.release_gpu('), n, f)
        r = (ROOT / 'studio_routes_v080.py').read_text()
        for route in ('/workshop/status', '/workshop/start', '/workshop/say', '/workshop/upload', '/workshop/apply', '/workshop/undo', '/workshop/reapply'):
            self.assertIn(route, r)
        self.assertIn('_ws.revert_all(_ws.Store(projects_root))', r)                    # the in-page updater sets changes aside
        h = (ROOT / 'web' / 'index.html').read_text()
        self.assertIn('id="wsBox"', h); self.assertIn("'✓ Apply this change'", h); self.assertIn('id="wsWeb"', h)
        self.assertIn("web=b.get('web', True) is not False", r)


if __name__ == '__main__':
    unittest.main()
