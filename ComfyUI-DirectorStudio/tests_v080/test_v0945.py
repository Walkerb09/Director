"""V0.9.45 📍 the position setter, and cut-out body references when the shot has a place."""
import json, sys, unittest
from pathlib import Path
HERE = Path(__file__).resolve().parent; sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent))
import studio_positions_v0945 as pm
import studio_film_v0936 as fm

TWO = {'start': [{'who': 'Maya', 'x': 0.25, 'y': 0.8, 'posture': 'standing', 'facing': 'other'},
                 {'who': 'Grandpa', 'x': 0.75, 'y': 0.3, 'posture': 'lying_back', 'facing': 'camera'}],
       'end': [{'who': 'Maya', 'x': 0.6, 'y': 0.4, 'posture': 'kneeling', 'facing': 'other'},
               {'who': 'Grandpa', 'x': 0.7, 'y': 0.35, 'posture': 'sitting', 'facing': 'other'}]}

class Words(unittest.TestCase):
    def test_spots_become_exact_words(self):
        p = pm.clean(TWO, ['Maya', 'Grandpa'])
        pm.RELATIONAL = True                                     # 📐 V0.9.73 by relation: the order said, who is further back
        a, b = pm.for_h3(p, pronoun=lambda n: {'Maya': 'she', 'Grandpa': 'he'}[n])
        self.assertIn('From left to right across the frame: Maya, then Grandpa.', a)
        self.assertIn('Grandpa is further back, behind and to the right of Maya, and smaller in the frame', a)
        self.assertIn('They are far apart, across the room from each other.', a)
        pm.RELATIONAL = False                                    # switched off: the V0.9.45 words exactly
        try: a, b = pm.for_h3(p, pronoun=lambda n: {'Maya': 'she', 'Grandpa': 'he'}[n])
        finally: pm.RELATIONAL = True
        self.assertEqual(a, 'At the start, Maya stands on the left of the frame, in the foreground, close to the camera, facing Grandpa; '
                            'Grandpa lies on his back, face up toward the ceiling, on the right of the frame, in the background, far from the camera, '
                            'facing the camera. They are far apart, across the room from each other.')
        self.assertTrue(b.startswith('By the end, Maya kneels in the center of the frame, in the middle of the room, facing Grandpa'))
        self.assertIn('side by side, close enough to touch', b)
        self.assertIn(pm.QWEN_HEAD, pm.for_qwen(p)); self.assertIn('gets everyone to where they are by the end', pm.for_qwen(p))

    def test_only_people_in_the_shot_once_each_and_nothing_made_up(self):
        with self.assertRaisesRegex(pm.PositionsError, 'NOT_IN_THE_SHOT: Bob'): pm.clean({'start': [{'who': 'Bob'}]}, ['Maya'])
        with self.assertRaisesRegex(pm.PositionsError, 'POSTURE'): pm.clean({'start': [{'who': 'Maya', 'posture': 'flying'}]}, ['Maya'])
        with self.assertRaisesRegex(pm.PositionsError, 'FACING'): pm.clean({'start': [{'who': 'Maya', 'facing': 'up'}]}, ['Maya'])
        p = pm.clean({'start': [{'who': 'Maya', 'x': 7, 'y': -2}, {'who': 'Maya', 'x': 0.1}]}, ['Maya'])
        self.assertEqual(p['start'], [{'who': 'Maya', 'x': 1.0, 'y': 0.0, 'posture': 'standing', 'facing': ''}])
        self.assertIsNone(pm.clean({}, ['Maya'])); self.assertIsNone(pm.clean(None, ['Maya']))

    def test_a_film_shot_with_positions_is_written_from_them(self):
        o = {'title': 'T', 'shots': [{'beat': 'Maya waves.', 'people': ['Maya', 'Grandpa'], 'place': '', 'framing': 'wide', 'seconds_planned': 5, 'lines': []},
                                     {'beat': 'Maya hugs Grandpa.', 'people': ['Maya', 'Grandpa'], 'place': '', 'framing': 'medium', 'seconds_planned': 5,
                                      'lines': [], 'join': 'cut', 'positions': TWO}]}
        rs = fm.shot_requests(o, cast=[{'name': 'Maya', 'pronoun': 'she'}, {'name': 'Grandpa', 'pronoun': 'he'}])
        self.assertIn(pm.QWEN_HEAD, rs[1]['user']); self.assertNotIn('CUTS straight', rs[1]['user'], 'your positions say where they start')
        import studio_rewrite_v0913 as rw
        self.assertIn(rw.POSITIONS_RULE, rs[1]['system'])
        c = fm.clean_edited({'shots': [{'direction': 'Maya waves at him.', 'seconds': 5}, {'direction': 'Maya hugs Grandpa.', 'seconds': 5, 'positions': TWO}]})
        self.assertEqual(c[1]['positions'], TWO)


import test_studio_v090 as v90  # noqa: E402

class InTheStudio(v90.Base):
    def test_positions_reach_h3_stop_the_carry_over_and_stay_on_a_retake(self):
        p = self.s.plan('Maya hugs Grandpa', people=['Maya', 'Grandpa'], positions=TWO)
        self.assertEqual(p['action'], 'PLANNED')
        self.assertIn('lies on his back, face up toward the ceiling', p['prompt']); self.assertIn('By the end,', p['prompt'])
        self.assertIn('At the start', p['positions_words']); self.assertEqual(p['spec']['positions']['start'][0]['who'], 'Maya')
        i_start, i_end = p['prompt'].index('At the start'), p['prompt'].index('By the end')
        self.assertLess(i_start, i_end)
        r = self.s.plan('Maya hugs Grandpa', mode='retake', people=['Maya', 'Grandpa'])
        self.assertEqual(r['spec'].get('positions'), p['spec']['positions'], 'a new take keeps where you set them')
        c = self.s.plan('Maya hugs Grandpa', mode='retake', people=['Maya', 'Grandpa'], positions={})
        self.assertNotIn('positions', c['spec']); self.assertNotIn('lies on his back', c['prompt'])   # V0.9.69: only the fixed sides remain
        with self.assertRaisesRegex(Exception, 'NOT_IN_THE_SHOT'):
            self.s.plan('Maya waves', people=['Maya'], positions={'start': [{'who': 'Grandpa'}]})

    def test_qwen_is_told_the_positions_when_it_rewrites(self):
        req, _ = self.s.rewrite_request('Maya hugs Grandpa', people=['Maya', 'Grandpa'], positions=TWO)
        u = json.dumps(req)
        self.assertIn('THE DIRECTOR SET WHERE EVERYONE IS', u); self.assertIn('lies on his back', u)

    def test_with_a_place_bodies_go_as_cut_outs_and_faces_stay_original(self):
        p = self.s.plan('Maya walks towards the camera', people=['Maya'])
        st = self.s.state(); R = st['refs']
        mine = [R[r] for r in p['refs'] if R[r]['owner'] == self.ids['Maya']]
        self.assertTrue(all(r['variant'] == 'clean' for r in mine if r['kind'] in ('full', 'upper')), [(r['kind'], r.get('variant')) for r in mine])
        self.assertTrue(any(r['kind'] == 'face' and r.get('variant', 'raw') == 'raw' for r in mine))
        self.assertTrue(any('cut-out full and upper-body refs' in w for w in p['ref_choice']), p['ref_choice'])
        self.s.setting(clean_refs='never')
        p2 = self.s.plan('Maya walks towards the camera', people=['Maya'], mode='next')
        self.assertTrue(any(R2.get('variant', 'raw') == 'raw' and R2['kind'] == 'full' for R2 in (self.s.state()['refs'][r] for r in p2['refs'])), 'never: originals')


if __name__ == '__main__':
    unittest.main()
