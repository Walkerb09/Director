"""V0.9.42 ⬇ Export / ⬆ Import of your editing decisions."""
import asyncio, json, os, shutil, sys, tempfile, unittest
from pathlib import Path
HERE = Path(__file__).resolve().parent; sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent))
os.environ.setdefault('DIRECTOR_SELFCHECK_DELAY', '3600')
import studio_v080 as sv
import studio_backup_v090 as bk
import studio_decisions_v0942 as dc
from studio_fixture import new_studio, deliver_take


class Decisions(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        """Instance A: two shots with a take each, backed up (with takes) BEFORE you decide anything."""
        cls.tmpc = tempfile.TemporaryDirectory(); t = Path(cls.tmpc.name)
        s, _ = new_studio(t)
        for text, clip in (('The woman walks towards the camera', 'Duo01_take.mp4'), ('The old man smiles', 'Shot02_take.mp4')):
            p = s.plan(text); deliver_take(s, p, clip); s.sync()
        cls.backup = t / 'before.zip'; bk.make_backup(s, cls.backup, with_takes=True)

    @classmethod
    def tearDownClass(cls): cls.tmpc.cleanup()

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup); self.t = t = Path(self.tmp.name)
        shutil.copytree(Path(self.tmpc.name), t, dirs_exist_ok=True)
        os.environ['DIRECTOR_SAVED_ROOT'] = str(t / 'qwen_queue')
        self.a = sv.Studio(t / 'proj', t / 'ComfyUI')

    def decide_on_a(self):
        a = self.a
        a.review(1, 1, 'ACCEPTED', 'her walk is natural'); a.review(2, 1, 'REJECTED', 'he looks away')
        a.set_trim(1, 1, 6, 60); a.remember(1, 1, 'she is holding the cup'); a.exclude(2)
        a._save_film({'id': 'abc123', 'title': 'Maya\'s Call', 'shots': [{'n': 1, 'text': 'Maya answers the phone'}]})
        return dc.export_all([a], 'v0942')

    def instance_b(self, name='b'):
        """Another (fresh) instance with the backup from before your decisions restored."""
        root = self.t / name; comfy = root / 'ComfyUI'; (comfy / 'input').mkdir(parents=True); (comfy / 'output').mkdir()
        b, _ = bk.restore_backup(self.backup, root / 'projects', comfy_root=comfy, new_slug='proj')
        return b

    def test_export_has_your_decisions_and_no_media(self):
        data = self.decide_on_a()
        self.assertEqual(data['schema'], dc.SCHEMA); p = data['projects'][0]
        self.assertEqual(p['slug'], 'proj')
        r1 = p['shots'][0]['takes'][0]; r2 = p['shots'][1]['takes'][0]
        self.assertEqual((r1['decision'], r1['note']), ('ACCEPTED', 'her walk is natural'))
        self.assertEqual((r2['decision'], r2['note']), ('REJECTED', 'he looks away'))
        self.assertEqual((r1['trim']['in'], r1['trim']['out']), (6, 60)); self.assertEqual(r1['remember'], ['she is holding the cup'])
        self.assertTrue(r1['prompt']); self.assertEqual(r1['text'], 'The woman walks towards the camera')
        self.assertTrue(p['shots'][1]['left_out']); self.assertEqual([f['id'] for f in p['films']], ['abc123'])
        self.assertEqual({x['name'] for x in p['people']}, {'Maya', 'Grandpa'})
        text = json.dumps(data)
        for bad in ('.png"', 'base64', 'data:image'): self.assertNotIn(bad, text)
        self.assertLess(len(text), 200_000)
        self.assertNotIn('check', r1)                                  # Qwen's checks are its opinion, not your decision
        auto = json.loads((self.a.root.parent / '_decisions' / 'proj.json').read_text())   # kept up to date by itself
        self.assertEqual(auto['projects'][0]['shots'][0]['takes'][0]['decision'], 'ACCEPTED')

    def test_check_changes_nothing_then_import_adds_everything_once(self):
        data = dc.read(json.dumps(self.decide_on_a())); b = self.instance_b(); before = len(b.state()['events'])
        rep = dc.merge(b, data['projects'][0], apply=False)
        self.assertEqual(len(b.state()['events']), before)
        self.assertTrue(any('kept' in x for x in rep['added'])); self.assertTrue(any('left out' in x for x in rep['added']))
        rep = dc.merge(b, data['projects'][0], apply=True); st = b.state()
        t1 = st['shots'][1]['takes'][0]; t2 = st['shots'][2]['takes'][0]
        self.assertEqual((t1['status'], t1['note']), ('ACCEPTED', 'her walk is natural'))
        self.assertEqual(t2['status'], 'REJECTED'); self.assertEqual(st['trims']['1:1'], {'in': 6, 'out': 60})
        self.assertEqual(t1['remember'], ['she is holding the cup']); self.assertIn(2, st['excluded'])
        self.assertTrue((b.root / 'films' / 'abc123.json').is_file()); self.assertEqual(b.last_film()['id'], 'abc123')
        again = dc.merge(b, data['projects'][0], apply=True)          # importing twice adds nothing
        self.assertEqual(again['added'], []); self.assertEqual(len(b.state()['events']), len(st['events']))

    def test_your_decision_here_is_never_overwritten(self):
        data = self.decide_on_a(); b = self.instance_b()
        b.review(1, 1, 'REJECTED', 'not this one')
        rep = dc.merge(b, data['projects'][0], apply=True)
        t1 = b.state()['shots'][1]['takes'][0]
        self.assertEqual((t1['status'], t1['note']), ('REJECTED', 'not this one'))
        self.assertTrue(any('shot 1 take 1' in x and 'stays' in x for x in rep['kept_yours']))

    def test_a_different_video_or_missing_take_is_listed_not_guessed(self):
        data = self.decide_on_a(); p = data['projects'][0]
        p['shots'][0]['takes'][0]['video']['sha256'] = '0' * 64
        p['shots'].append({'shot': 9, 'left_out': False, 'takes': [{'take': 1, 'decision': 'ACCEPTED', 'video': {'file': 'x.mp4', 'sha256': '1' * 64}}]})
        b = self.instance_b(); rep = dc.merge(b, p, apply=True); st = b.state()
        self.assertEqual(st['shots'][1]['takes'][0]['status'], 'CAPTURED')
        self.assertTrue(any('shot 1 take 1' in x for x in rep['different'])); self.assertTrue(any('shot 9 take 1' in x for x in rep['not_here']))
        self.assertEqual(st['shots'][2]['takes'][0]['status'], 'REJECTED')           # the rest still lands

    def test_settings_only_when_you_ask(self):
        self.a.setting(pacing='snappy'); data = self.decide_on_a(); b = self.instance_b()
        rep = dc.merge(b, data['projects'][0], apply=True)
        self.assertIn('pacing', rep['settings_differ']); self.assertEqual(b.state()['settings']['pacing'], 'natural')
        dc.merge(b, data['projects'][0], apply=True, settings=True); self.assertEqual(b.state()['settings']['pacing'], 'snappy')

    def test_not_a_decisions_file(self):
        for raw in (b'{}', b'not json', json.dumps({'schema': dc.SCHEMA, 'projects': [{'slug': '../x'}]}).encode()):
            with self.assertRaises(dc.DecisionsError): dc.read(raw)

    def test_backups_now_carry_films(self):
        self.decide_on_a(); z = self.t / 'after.zip'; bk.make_backup(self.a, z)
        self.assertIn('project/films/abc123.json', bk.read_manifest(z)['files'])

    def test_routes_export_import_and_apply_on_restore(self):
        """Through the page's routes: export from A; on B (which only has another project) the file's project is kept
        aside, and applied when you restore its backup."""
        from aiohttp import web, FormData
        from aiohttp.test_utils import TestServer, TestClient
        import studio_routes_v080 as R
        self.decide_on_a()
        rootb = self.t / 'B'; comfy = rootb / 'ComfyUI'; (comfy / 'input').mkdir(parents=True); (comfy / 'output').mkdir()
        (rootb / 'projects').mkdir()
        async def go():
            ra = web.RouteTableDef(); R.register(ra, projects_root=self.a.root.parent, comfy_root=self.t / 'ComfyUI', port_fn=lambda: 1)
            rb = web.RouteTableDef(); R.register(rb, projects_root=rootb / 'projects', comfy_root=comfy, port_fn=lambda: 1)
            appa = web.Application(); appa.add_routes(ra); appb = web.Application(); appb.add_routes(rb)
            async with TestClient(TestServer(appa)) as ca, TestClient(TestServer(appb)) as cb:
                r = await ca.get('/director/api/decisions/export'); self.assertEqual(r.status, 200)
                self.assertIn('attachment', r.headers['Content-Disposition']); raw = await r.read()
                async def imp(apply):
                    fd = FormData(); fd.add_field('file', raw, filename='d.json'); fd.add_field('apply', '1' if apply else '0')
                    x = await cb.post('/director/api/decisions/import', data=fd); return x.status, await x.json()
                st1, j1 = await imp(False)
                self.assertEqual(st1, 200); self.assertEqual(j1['not_here'][0]['slug'], 'proj'); self.assertEqual(j1['not_here'][0]['kept'], 1)
                self.assertFalse((rootb / 'projects' / '_decisions_pending' / 'proj.json').exists())
                st2, j2 = await imp(True); self.assertTrue((rootb / 'projects' / '_decisions_pending' / 'proj.json').is_file())
                fd = FormData(); fd.add_field('file', self.backup.read_bytes(), filename='b.zip')
                x = await cb.post('/director/api/restore', data=fd); j3 = await x.json()
                self.assertEqual(x.status, 200, j3)
                bad = FormData(); bad.add_field('file', b'{"schema": "nope"}', filename='x.json'); bad.add_field('apply', '1')
                y = await cb.post('/director/api/decisions/import', data=bad)
                return j3, y.status, await y.json()
        j3, bad_status, bad = asyncio.run(go())
        self.assertTrue(any('decisions were applied' in n for n in j3['notes']), j3['notes'])
        b = sv.Studio(rootb / 'projects' / 'hallway_walk', comfy)      # restored under the name it was made with
        self.assertEqual(b.state()['shots'][1]['takes'][0]['status'], 'ACCEPTED')
        self.assertFalse((rootb / 'projects' / '_decisions_pending' / 'proj.json').exists())
        self.assertEqual(bad_status, 422); self.assertIn('NOT_A_DECISIONS_FILE', bad['error'])


if __name__ == '__main__':
    unittest.main()
