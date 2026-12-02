"""V0.9.41 📷 One angle for the whole film: every shot from the same fixed, static camera. Cuts between angles made H3 lose
who is where; with one angle the planner tells the story inside one frame, and every step keeps that angle."""
import json, sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_studio_v090 as v90  # noqa: E402
Base = v90.Base
PKG = Path(__file__).resolve().parents[1]

class OneAngle(Base):
    OUTLINE = v90.MakeAFilm.OUTLINE
    BRIEF = 'Maya tells Grandpa she got into college; he is speechless, then proud.'
    def film(self, angle):
        req = self.s.film_request(self.BRIEF, 20, angle=angle)
        res = {'outline_reply': json.dumps(self.OUTLINE), 'model_id': 'Qwen/Qwen3-VL-8B-Instruct',
               'shot_replies': [json.dumps({'direction': 'Maya rushes in from the left waving an envelope. At once Grandpa looks up and straightens. By the end Maya stops beside him, grinning.'}),
                                json.dumps({'direction': v90.MakeAFilm.SHOT2}),
                                json.dumps({'direction': "Grandpa's jaw drops. At once his eyes fill with tears. By the end he laughs, shaking his head."})]}
        return req, self.s.film_from_reply(req, res)

    def test_the_planner_is_told_one_angle_instead_of_varying(self):
        import studio_film_v0936 as fm
        vary = self.s.film_request(self.BRIEF, 20)
        self.assertIn('vary the framing', vary['outline']['system']); self.assertIsNone(vary['angle'])
        one = self.s.film_request(self.BRIEF, 20, angle='wide')
        sysm = one['outline']['system']
        self.assertNotIn('vary the framing', sysm); self.assertIn('ONE CAMERA ANGLE for the whole film', sysm)
        self.assertIn('"framing": "wide" for EVERY shot', sysm); self.assertEqual(one['angle'], 'wide')
        for bad in ('over_shoulder', 'drone'):
            with self.assertRaisesRegex(v90.sv.StudioError, 'FILM_ANGLE_WIDE_MEDIUM_TWO_SHOT_OR_CLOSE_UP'): self.s.film_request(self.BRIEF, 20, angle=bad)
        self.assertEqual(fm.angle_ok('vary'), None); self.assertEqual(fm.angle_ok(''), None)

    def test_every_shot_keeps_the_angle_and_a_still_camera(self):
        import studio_film_v0936 as fm
        req, f = self.film('medium')
        self.assertEqual(f['angle'], 'medium')
        self.assertEqual([s['framing'] for s in f['shots']], ['medium'] * 3, "whatever Qwen wrote, every shot is the film's one angle")
        o = fm.check_outline(json.dumps(self.OUTLINE), names=['Maya', 'Grandpa'], places=['Hallway'], total=20, angle='medium')
        reqs = fm.shot_requests(o, cast=[{'name': 'Maya'}, {'name': 'Grandpa'}], angle='medium')
        import studio_rewrite_v0913 as rw
        self.assertTrue(all(rw.CAMERA_CHOSEN in r['system'] and rw.CAMERA_FREE not in r['system'] for r in reqs), 'no camera moves written')
        self.assertTrue(all(rw.FRAMING_MOTION['medium'] in r['user'] for r in reqs))
        r = self.s.plan_film(f)
        st = self.s.state(); pl = [self.s.plan_record(st, p['shot'], p['take']) for p in r['plans']]
        self.assertEqual(len(pl), 3)
        self.assertTrue(all(p['spec'].get('move') == 'static' for p in pl), 'the camera stays static in every planned shot')
        self.assertTrue(all('medium shot' in p['text'] for p in pl))
        g = self.s.film_rewrite_request(f, [2])
        self.assertIn(rw.CAMERA_CHOSEN, g['shots_only'][0]['system'], 'a ✍ rewrite keeps the one angle too')

    def test_varying_angles_is_unchanged(self):
        req, f = self.film(None)
        self.assertIsNone(f.get('angle')); self.assertEqual([s['framing'] for s in f['shots']], ['wide', 'close_up', 'close_up'])
        r = self.s.plan_film(f); st = self.s.state()
        self.assertTrue(all(self.s.plan_record(st, p['shot'], p['take'])['spec'].get('move') != 'static' for p in r['plans']))

    def test_the_thinking_checks_the_one_angle(self):
        import studio_thinking_v0939 as th
        self.assertIn('framings vary', th.check_for('outline')); self.assertNotIn('ONE fixed camera angle', th.check_for('outline'))
        one = th.check_for('outline', 'wide')
        self.assertIn('ONE fixed camera angle', one); self.assertNotIn('framings vary', one)
        self.assertIs(th.check_for(2, 'wide'), th.SHOT_CHECK)

    def test_the_page_has_the_choice(self):
        html = (PKG / 'web' / 'index.html').read_text()
        for v in ('wide', 'medium', 'two_shot', 'close_up'): self.assertIn(f'<option value="{v}">One angle for the whole film', html)
        self.assertIn("angle:($('#filmAngle')||{}).value||null", html)

if __name__ == '__main__': unittest.main()
