"""V0.9.115 📥 drop a take's video to find the plan that made it (by the workflow ComfyUI saved inside it, else by its
fingerprint) and bring back one whose plan was undone, exactly as it was; 🎲 Seed + N: one more take with this take's seed + N."""
import sys, shutil, hashlib, unittest
from pathlib import Path
HERE = Path(__file__).resolve().parent; ROOT = HERE.parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(ROOT))
import test_studio_v090 as v90  # noqa: E402
import studio_v080 as sv  # noqa: E402


class DropATake(v90.Base):
    def made(self):
        p = self.s.plan('Maya waves at Grandpa.', people=['Maya', 'Grandpa'], mode='next')
        out = v90.deliver_take(self.s, p, 'Duo01_take.mp4'); self.s.sync(); return p, out

    def test_found_by_the_workflow_inside_the_video(self):
        p, out = self.made()
        copy = Path(self.s.root) / 'renamed_by_you.mp4'; shutil.copy(out, copy)       # the name changed: the workflow inside still says it
        ident = sv.take_identity(copy)
        self.assertEqual((ident['shot'], ident['take'], ident['seed']), (p['shot'], p['take'], p['seed']))
        hit = self.s.find_take(ident)
        self.assertEqual((hit['shot'], hit['take'], hit['seed'], hit['active']), (p['shot'], p['take'], p['seed'], True))
        self.assertEqual(hit['how'], 'the workflow saved inside the video')

    def test_found_by_fingerprint_without_a_workflow(self):
        p, out = self.made()
        hit = self.s.find_take({'sha256': hashlib.sha256(Path(out).read_bytes()).hexdigest()})
        self.assertEqual((hit['shot'], hit['take'], hit['how']), (p['shot'], p['take'], "the video's fingerprint"))

    def test_not_a_director_take(self):
        self.assertIsNone(self.s.find_take(sv.take_identity(v90.EV / 'Duo01_take.mp4')))
        self.assertIsNone(self.s.find_take({'slug': 'someone-else', 'shot': 1, 'take': 1, 'prefix': 'Studio_someone-else_S01_T01', 'sha256': 'x'}))

    def test_bring_back_an_undone_plan_exactly(self):
        p = self.s.plan('Maya waves at Grandpa.', people=['Maya', 'Grandpa'], mode='next')
        self.s.discard(p['shot'])
        ident = {'slug': self.s.state()['project']['slug'], 'shot': p['shot'], 'take': p['take'], 'prefix': p['prefix']}
        hit = self.s.find_take(ident); self.assertFalse(hit['active'])
        new = self.s.bring_back(p['shot'], p['take'])
        q = self.s.plan_record(self.s.state(), new, 1)
        self.assertEqual((q['seed'], q['prompt'], q['refs'], q['mode'], q['restored_from']), (p['seed'], p['prompt'], p['refs'], 'restored', [p['shot'], p['take']]))
        self.assertTrue((self.s.root / 'plans' / q['workflow_file']).is_file())


class SeedStep(v90.Base):
    def test_seed_plus_n_and_skips_used(self):
        p = self.s.plan('Maya waves.', people=['Maya'], mode='next')
        t2 = self.s.seed_step(p['shot'], p['take'], 5)
        q2 = self.s.plan_record(self.s.state(), p['shot'], t2)
        self.assertEqual((q2['seed'], q2['prompt'], q2['refs'], q2['seed_step'], q2['variant_of']), (p['seed'] + 5, p['prompt'], p['refs'], 5, p['take']))
        t3 = self.s.seed_step(p['shot'], p['take'], 5)                     # + 5 is taken now: the next one up
        self.assertEqual(self.s.plan_record(self.s.state(), p['shot'], t3)['seed'], p['seed'] + 6)
        with self.assertRaisesRegex(sv.StudioError, 'SEED_STEP_1_TO_1000000'): self.s.seed_step(p['shot'], p['take'], 0)
        page = {q['take']: q for sh in self.s.summary()['shots'] if sh['shot'] == p['shot'] for q in sh['plans']}
        self.assertEqual(page[t2]['seed'], p['seed'] + 5)


class Wiring(unittest.TestCase):
    def test_routes_and_page(self):
        r = (ROOT / 'studio_routes_v080.py').read_text(); h = (ROOT / 'web' / 'index.html').read_text()
        for x in ("@routes.post('/director/api/identify_take')", "@routes.post('/director/api/p/{slug}/seed_step')", "@routes.post('/director/api/p/{slug}/bring_back')"):
            self.assertIn(x, r)
        for x in ('async function restoreFromVideo(file)', "'🎲 Seed +'", "'data-shot':String(s.shot)"): self.assertIn(x, h)


if __name__ == '__main__':
    unittest.main()
