"""V0.9.101 📍 placement fixes in the Studio: the opening picture's face count reaches the checks, and every correction is
kept with the film as a countable row. (The rules themselves are tested in test_golden_staging, which the Workshop runs.)"""
import sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_studio_v090 as v90  # noqa: E402
Base = v90.Base


class PlacementFixes(Base):
    def test_the_opening_picture_says_how_many_faces_it_has(self):
        sf = (self.s.start_frames(self.s.state()) or [None])[0]
        if not sf: self.skipTest('no start picture in the fixture')
        m = self.s.dots_from_picture(self.s.state(), sf['id'], ['Maya', 'Grandpa'])
        if m is None: self.skipTest('face models not available')
        self.assertIn('faces', m); self.assertGreaterEqual(m['faces'], len(m['at']))
        req = self.s.film_request('Maya tells Grandpa she got into college.', 24, opens_on=sf['id'], pictures_dir=tempfile.mkdtemp(dir=self.t))
        self.assertIn('faces', req['blocking']['measured'])

    def test_corrections_are_kept_with_the_film(self):
        req = {'blocking': {'set_keys': {}}}
        film = {'shots': [{'n': 1, 'direction': 'x'}], 'warnings': []}
        rows = [{'shot': 1, 'who': 'Maya', 'field': 'start', 'was': 'right, front', 'now': 'left, middle', 'why': 'carry'}]
        self.s._apply_blocking(film, req, {'blocking': {'positions': {}, 'warnings': ['w'], 'corrections': rows}})
        self.assertEqual(film['auto_corrections'], rows); self.assertIn('w', film['warnings'])


if __name__ == '__main__':
    unittest.main()
