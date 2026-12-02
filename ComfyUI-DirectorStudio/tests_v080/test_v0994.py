"""V0.9.94 📱 Selfie framing: the person holds the phone at arm's length, a little above eye level, looks into the lens; the
framing moves with the arm (face and shoulders, or a high angle down the whole body); handheld, never a tripod.
For one shot (write "selfie" / "films herself" in the direction, or pick 📱 selfie on a film shot) and for a whole film
(🎬 Make a film → 📷 Camera → One angle for the whole film: 📱 selfie)."""
import json, sys, unittest
from pathlib import Path
HERE = Path(__file__).resolve().parent; ROOT = HERE.parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(ROOT))
import test_studio_v090 as v90
import test_film_angle_v0941 as _fa
import studio_film_v0936 as fm
import studio_rewrite_v0913 as rw
import studio_prompts_v094 as sp
import director_intent_v0739 as di


class Words(unittest.TestCase):
    def test_found_in_a_direction(self):
        for t in ('A selfie video of Maya in the hallway.', 'Maya films herself talking about her day.', 'Maya holds the phone out and waves.',
                  'Maya vlogging in her room.'):
            self.assertEqual(di.interpret(t)['framing'], 'selfie', t)

    def test_everywhere_a_framing_lives(self):
        self.assertIn('selfie', rw.FRAMINGS); self.assertIn('selfie', fm.ANGLES); self.assertIn('selfie', sp.FRAMING)
        self.assertEqual(fm._norm_framing('selfie'), 'selfie'); self.assertEqual(fm._norm_framing('vlog'), 'selfie')
        self.assertIn("arm's length", sp.FRAMING['selfie'].format(who='Maya'))
        r = fm.outline_request('Maya tells her friends about her day.', 20, cast=[{'name': 'Maya'}], places=[], angle='selfie')
        self.assertIn('SELFIE for the whole film', r['system']); self.assertNotIn('ONE CAMERA ANGLE', r['system'])
        html = (ROOT / 'web' / 'index.html').read_text()
        self.assertIn('<option value="selfie">One angle for the whole film: 📱 selfie', html)


class SelfieShot(v90.Base):
    def test_one_shot(self):
        p = self.s.plan('A selfie video: Maya holds the phone out and tells the camera about her day, smiling.', people=['Maya'])
        self.assertEqual(p['spec'].get('framing'), 'selfie', p['spec'])
        self.assertIn("holds the phone out at arm's length", p['prompt']); self.assertIn('Maya', p['prompt'])


class SelfieFilm(v90.Base):
    OUTLINE = _fa.OneAngle.OUTLINE; BRIEF = _fa.OneAngle.BRIEF
    film = _fa.OneAngle.film

    def test_whole_film(self):
        req, f = self.film('selfie')
        self.assertEqual(req['angle'], 'selfie'); self.assertTrue(all(s['framing'] == 'selfie' for s in f['shots']))
        r = self.s.plan_film(f); st = self.s.state()
        for p in r['plans']:
            pl = self.s.plan_record(st, p['shot'], p['take'])
            self.assertEqual(pl['spec'].get('framing'), 'selfie', pl['text'])
            self.assertIn(fm.CAMERA_SELFIE, pl['text']); self.assertNotIn(fm.CAMERA_STILL, pl['text'])
            self.assertFalse(pl['spec'].get('place_view'))


if __name__ == '__main__':
    unittest.main()
