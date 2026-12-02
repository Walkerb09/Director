"""V0.9.46: with one angle for the film, a cut keeps that angle; postures in the director's notes are kept exactly."""
import sys, unittest
from pathlib import Path
HERE = Path(__file__).resolve().parent; sys.path.insert(0, str(HERE.parent))
import studio_film_v0936 as fm
import studio_thinking_v0939 as th
import studio_rewrite_v0913 as rw

class OneAngleCuts(unittest.TestCase):
    def req(self, angle):
        return fm.outline_request('Maya waits, then sits down.', 20, cast=[{'name': 'Maya'}], places=[{'name': 'Hallway'}], angle=angle)['system']
    def test_a_cut_never_changes_the_one_angle(self):
        one = self.req('wide')
        self.assertIn(fm.CUT_ONE_ANGLE, one); self.assertNotIn('change the framing at every cut', one); self.assertNotIn('Change the framing at a skip', one)
        self.assertIn('ONE CAMERA ANGLE', one)
        vary = self.req(None)
        self.assertIn('change the framing at every cut', vary); self.assertNotIn(fm.CUT_ONE_ANGLE, vary)
    def test_the_thinking_checks_the_same(self):
        self.assertIn(th.ONE_ANGLE_JOIN, th.check_for('outline', 'wide')); self.assertNotIn(th.REFRAME, th.check_for('outline', 'wide'))
        self.assertIn(th.REFRAME, th.check_for('outline'))

class Postures(unittest.TestCase):
    def test_qwen_keeps_the_postures_the_director_gave(self):
        r = rw.build_request('Maya sits on the bench and reads.', mode='shot', cast=[{'name': 'Maya', 'pronoun': 'she'}])
        self.assertIn('Keep every POSTURE', r['system']); self.assertIn('never turn sitting into standing', r['system'])

if __name__ == '__main__':
    unittest.main()


sys.path.insert(0, str(HERE))
import test_studio_v090 as v90  # noqa: E402

class OneAngleViewpoint(v90.Base):
    OUTLINE = v90.MakeAFilm.OUTLINE; SHOT2 = v90.MakeAFilm.SHOT2
    def test_one_angle_shots_keep_the_place_photos_viewpoint_and_the_film_says_when_shot_1_opens_elsewhere(self):
        f = v90.MakeAFilm.film(self); f['angle'] = 'wide'
        for x in f['shots']: x['place'] = 'Hallway'
        f['shots'][0]['start_frame'] = self.s.start_frames()[0]['id']
        r = self.s.plan_film(f, count=3); self.assertIsNone(r['stopped'])
        st = self.s.state(); ps = [self.s.plan_record(st, x['shot'], x['take']) for x in r['plans']]
        for p in ps:
            self.assertTrue(p['spec'].get('place_view')); self.assertRegex(p['prompt'], r'from exactly the viewpoint of (<Picture 1>|the location reference image): the same camera position')
        self.assertTrue(any('Shot 1 opens on your picture' in w for w in r['film']['warnings']))
        g = v90.MakeAFilm.film(self)                     # no single angle: unchanged
        r2 = self.s.plan_film(g, count=1); p2 = self.s.plan_record(self.s.state(), r2['plans'][0]['shot'], r2['plans'][0]['take'])
        self.assertNotIn('place_view', p2['spec']); self.assertNotIn('exactly the viewpoint', p2['prompt'])

class OneAngleViewpointOfficial(OneAngleViewpoint):
    def setUp(self):
        super().setUp(); self.s.setting(prompt_format='official')
