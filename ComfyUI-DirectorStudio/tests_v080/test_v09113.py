"""V0.9.113 🔒 the single-shot lock: same angle as one of your pictures, or stay in its frame, for every shot planned in the
single-shot planner (like a 🔒 / 📷 film)."""
import sys, unittest
from pathlib import Path
HERE = Path(__file__).resolve().parent; ROOT = HERE.parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(ROOT))
import test_studio_v090 as v90  # noqa: E402
import studio_v080 as sv  # noqa: E402


class ShotLock(v90.Base):
    def pic(self): return self.s.start_frames()[0]['id']

    def rec(self, p): return self.s.plan_record(self.s.state(), p['shot'], p['take'])

    def plate_made(self, p):
        loc = self.rec(p).get('location')
        return bool(loc and (self.s.state()['locations'].get(loc) or {}).get('frame_of'))

    def test_stay_in_the_frame(self):
        p = self.s.plan('Maya stands up and smiles at Grandpa.', people=['Maya', 'Grandpa'], mode='next', lock={'picture': self.pic(), 'frame': True})
        said = ' '.join(p.get('assumptions') or []); spec = self.rec(p)['spec']
        self.assertEqual(self.rec(p).get('shot_lock'), {'picture': self.pic(), 'frame': True})
        if self.plate_made(p):
            self.assertIn('Locked to the frame of your picture', said)
            self.assertTrue(spec.get('place_view')); self.assertTrue(spec.get('frame_lock'))
            self.assertIn('The camera never moves and the frame never changes', p['prompt'])
        else:
            self.assertIn('mostly people', said)

    def test_same_angle_only_and_the_next_shot_too(self):
        for text in ('Maya walks to the window.', 'Grandpa follows her.'):
            p = self.s.plan(text, people=['Maya', 'Grandpa'], mode='next', lock={'picture': self.pic(), 'frame': False})
            spec = self.rec(p)['spec']
            self.assertFalse(spec.get('frame_lock'))
            if self.plate_made(p): self.assertTrue(spec.get('place_view'))
            self.assertNotIn('The camera never moves', p['prompt'])

    def test_your_camera_move_and_your_place_win(self):
        p = self.s.plan('Slow push in as Maya smiles at Grandpa.', people=['Maya', 'Grandpa'], mode='next', lock={'picture': self.pic(), 'frame': True})
        self.assertFalse(self.rec(p)['spec'].get('frame_lock'), 'a camera move you asked for is not locked still')
        lid = self.s.add_location('Kitchen', description='a small kitchen')
        q = self.s.plan('Maya pours tea.', people=['Maya'], mode='next', background=lid, lock={'picture': self.pic(), 'frame': False})
        self.assertEqual(self.rec(q).get('location'), lid)

    def test_off_and_bad_picture(self):
        p = self.s.plan('Maya waves.', people=['Maya'], mode='next')
        self.assertFalse(self.rec(p)['spec'].get('place_view')); self.assertIsNone(self.rec(p).get('shot_lock'))
        with self.assertRaisesRegex(sv.StudioError, 'LOCK_PICTURE_MUST_BE_ONE_OF_YOUR_ORIGINAL_STILLS'):
            self.s.plan('Maya waves.', people=['Maya'], mode='next', lock={'picture': 'nope', 'frame': True})


class Page(unittest.TestCase):
    def test_picker_and_body(self):
        h = (ROOT / 'web' / 'index.html').read_text()
        self.assertIn('<select id="shotLock"', h); self.assertIn('...posBody(), ...lockBody()};', h)
        self.assertIn("{'lock': b['lock']} if isinstance(b.get('lock'), dict)", (ROOT / 'studio_routes_v080.py').read_text())


if __name__ == '__main__':
    unittest.main()
