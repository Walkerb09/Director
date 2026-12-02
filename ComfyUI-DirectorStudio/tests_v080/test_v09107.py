"""V0.9.107 🔭 in a 🎬 film, a shot that opens on a zoomed-in picture and asks for movement pulls back from it by itself
(the 🔭 box with the button only shows on the last planned shot's card, so in a film it could only ever help that one)."""
import json, sys, unittest
from pathlib import Path
HERE = Path(__file__).resolve().parent; sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent))
import test_v0975 as t75  # noqa: E402
import studio_film_v0936 as fm  # noqa: E402

OUTLINE = {'title': 'The Hug', 'logline': 'Grandpa comes to Maya.', 'shots': [
    {'seconds': 6, 'framing': 'medium', 'people': ['Maya', 'Grandpa'], 'place': None, 'beat': 'Grandpa walks in from the right and hugs Maya.', 'lines': []},
    {'seconds': 6, 'framing': 'medium', 'people': ['Maya', 'Grandpa'], 'place': None, 'join': 'cut', 'beat': 'They talk quietly.', 'lines': []}]}
SHOTS = [json.dumps({'direction': 'Maya smiles. Grandpa walks in from the right, crosses to her and hugs her tightly. By the end they hold the hug.'}),
         json.dumps({'direction': 'Maya and Grandpa talk quietly, smiling at each other, close together.'})]


class FilmPullsBack(t75.Zoomed):
    def film(self):
        self.s.setting(auto_block=False)
        req = self.s.film_request('Grandpa comes in and hugs Maya.', 12, opens_on=self.close)
        return self.s.film_from_reply(req, {'outline_reply': json.dumps(OUTLINE), 'model_id': 'm', 'shot_replies': SHOTS})

    def first_plan(self, r):
        n = r['plans'][0]
        return self.s.plan_record(self.s.state(), n['shot'], n['take'])

    def test_a_zoomed_opening_shot_that_moves_pulls_back(self):
        probe = self.s.plan('Maya smiles. Grandpa walks in from the right and hugs her.', people=t75.NAMES, start_frame=self.close)
        if not probe.get('zoomed'): self.skipTest('identity models could not find Maya on this machine')
        f = self.film(); r = self.s.plan_film(f, count=1)
        p = self.first_plan(r)
        self.assertEqual(p.get('film_camera'), 'pullback'); self.assertIn(fm.CAMERA_MOVES['pullback'], p['text'])
        self.assertFalse((p.get('spec') or {}).get('zoomed'), 'pulling back settles it')
        film = self.s.load_film(f['id']) if hasattr(self.s, 'load_film') else None
        warns = (film or r.get('film') or {}).get('warnings') or []
        self.assertTrue(any(w.startswith('🔭 Shot 1') for w in warns), warns)

    def test_not_when_you_chose_the_camera_or_turned_it_off(self):
        probe = self.s.plan('Maya smiles. Grandpa walks in from the right and hugs her.', people=t75.NAMES, start_frame=self.close)
        if not probe.get('zoomed'): self.skipTest('identity models could not find Maya on this machine')
        f = self.film(); f['shots'][0]['camera'] = 'push'
        p = self.first_plan(self.s.plan_film(f, count=1)); self.assertEqual(p.get('film_camera'), 'push')
        self.s.setting(film_zoom_pullback=False)
        f = self.film(); p = self.first_plan(self.s.plan_film(f, count=1)); self.assertIsNone(p.get('film_camera'))

    def test_the_setting_is_on_the_page(self):
        html = (HERE.parent / 'web' / 'index.html').read_text()
        self.assertIn('id="filmZoomPull"', html); self.assertIn("setv('film_zoom_pullback'", html)


if __name__ == '__main__':
    unittest.main()
