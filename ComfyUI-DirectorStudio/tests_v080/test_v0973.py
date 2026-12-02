"""V0.9.73 📐 relational placement: two people are described by how they stand to each other (order across the frame, side by
side at the same distance, or one behind the other), the first-frame picture the same way, and takes are checked for it."""
import sys, unittest
from pathlib import Path
HERE = Path(__file__).resolve().parent; sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent))
import studio_layout_v0973 as lay
import studio_positions_v0945 as pm
import studio_frame_v0969 as fr
import test_v0971 as t71

PRO = {'Maya': 'she', 'Grandpa': 'he'}.get
LAB = lambda n: f'<S> ({n})'
def row(who, x, y, **k): return {'who': who, 'x': x, 'y': y, 'posture': 'standing', 'facing': 'camera', **k}


class Words(unittest.TestCase):
    def setUp(self): pm.RELATIONAL = True
    def tearDown(self): pm.RELATIONAL = True

    def test_two_close_together_are_never_both_in_the_center(self):
        s = pm.sentence([row('Maya', .42, .75), row('Grandpa', .58, .76)], 'start', LAB, PRO)
        self.assertNotIn('in the center of the frame', s)
        self.assertIn('<S> (Maya) stands just left of the center of the frame', s); self.assertIn('<S> (Grandpa) stands just right of the center', s)
        self.assertIn('From left to right across the frame: <S> (Maya), then <S> (Grandpa).', s)
        self.assertIn('side by side at the same distance from the camera, the same size in the frame', s)

    def test_shoulders_nearly_touching(self):
        s = pm.sentence([row('Maya', .46, .8), row('Grandpa', .54, .8)], 'start', LAB, PRO)
        self.assertIn('shoulders nearly touch', s); self.assertIn('each face clearly separate', s)

    def test_one_behind_the_other(self):
        s = pm.sentence([row('Maya', .45, .85), row('Grandpa', .55, .45, posture='sitting', on='the couch')], 'start', LAB, PRO)
        self.assertIn('<S> (Maya) is closer to the camera and bigger in the frame', s)
        self.assertIn('<S> (Grandpa) is partly behind <S> (Maya), still clearly visible beside her, and smaller in the frame', s)
        s = pm.sentence([row('Maya', .25, .85), row('Grandpa', .75, .4)], 'end', LAB, PRO)
        self.assertIn('further back, behind and to the right of <S> (Maya)', s); self.assertTrue(s.startswith('By the end, '))

    def test_one_person_and_switched_off_are_as_before(self):
        one = pm.sentence([row('Maya', .5, .8)], 'start', LAB, PRO)
        self.assertEqual(one, 'At the start, <S> (Maya) stands in the center of the frame, in the foreground, close to the camera, facing the camera.')
        pm.RELATIONAL = False
        s = pm.sentence([row('Maya', .42, .75), row('Grandpa', .58, .76)], 'start', LAB, PRO)
        self.assertIn('They are about an arm\'s length apart.', s); self.assertNotIn('From left to right', s)

    def test_the_picture_binding(self):
        b = fr.bind_sentence([row('Maya', .45, .9, face=.12), row('Grandpa', .55, .9, face=.11)], LAB)
        self.assertTrue(b.startswith('In that first frame, <S> (Maya) is the person on the left, in the foreground'), b)
        self.assertIn('seen from the chest up', b); self.assertIn('They are side by side, at the same distance from the camera.', b)
        self.assertIn('<S> (Grandpa) is further back than <S> (Maya).', fr.bind_sentence([row('Maya', .3, .9), row('Grandpa', .7, .4)], LAB))
        self.assertIn('is the person in the center of the frame', fr.bind_sentence([row('Maya', .5, .9)], LAB), 'one person: as before')


class Check(unittest.TestCase):
    def setUp(self): pm.RELATIONAL = True

    def test_who_is_in_front(self):
        behind = [row('Maya', .45, .85), row('Grandpa', .55, .45)]
        self.assertIn("Grandpa isn't behind Maya", fr.judge(behind, {'Maya': {'x': .45, 'y': .8, 'h': .08}, 'Grandpa': {'x': .55, 'y': .8, 'h': .09}}, 'start')[0])
        self.assertIn('with Grandpa in front', lay.judge(behind, {'Maya': {'x': .45, 'y': .8, 'h': .05}, 'Grandpa': {'x': .55, 'y': .8, 'h': .1}}, 'at the start')[0])
        self.assertEqual(fr.judge(behind, {'Maya': {'x': .45, 'y': .9, 'h': .1}, 'Grandpa': {'x': .55, 'y': .5, 'h': .05}}, 'start'), [])

    def test_side_by_side_and_order_when_close(self):
        plane = [row('Maya', .3, .75), row('Grandpa', .7, .75)]
        self.assertIn('much further back', fr.judge(plane, {'Maya': {'x': .3, 'y': .8, 'h': .12}, 'Grandpa': {'x': .7, 'y': .6, 'h': .05}}, 'start')[0])
        self.assertEqual(fr.judge(plane, {'Maya': {'x': .3, 'y': .8, 'h': .1}, 'Grandpa': {'x': .7, 'y': .8, 'h': .09}}, 'start'), [])
        close = [row('Maya', .45, .8), row('Grandpa', .53, .8)]                     # too close for the old check (under 0.12)
        self.assertIn('swapped sides', fr.judge(close, {'Maya': {'x': .56, 'y': .8, 'h': .1}, 'Grandpa': {'x': .44, 'y': .8, 'h': .1}}, 'start')[0])
        self.assertEqual(fr.judge(close, {'Maya': {'x': .44, 'y': .8}, 'Grandpa': {'x': .56, 'y': .8}}, 'start'), [], 'no face sizes: only what can be judged')


class OffCenterAndFacing(unittest.TestCase):
    def setUp(self): pm.RELATIONAL = True

    def test_a_shot_near_the_right_wall(self):
        """Two people, one behind the other, close to the right wall in the middle ground, looking to the side: H3 put them in
        the middle facing the camera. The words now anchor them to that edge, name the open side, and say profile."""
        rows = [row('Maya', .74, .62, facing='left', on='against the right wall'), row('Grandpa', .8, .48, facing='left')]
        s = pm.sentence(rows, 'start', LAB, PRO)
        self.assertIn('Both of them are on the right side of the frame, toward its right edge, not in the middle; the left part of the frame is open', s)
        self.assertIn('turned to the side, in profile, looking toward the left of the frame, so we see the side of her face', s)
        self.assertIn('<S> (Grandpa) is partly behind <S> (Maya)', s)
        seen = {'Maya': {'x': .5, 'y': .7, 'h': .08, 'yaw': 0.01}, 'Grandpa': {'x': .52, 'y': .55, 'h': .05, 'yaw': -0.02}}
        p = fr.judge(rows, seen, 'start')
        self.assertTrue(any('Maya is in the center of the frame (asked: on the right' in x for x in p), p)
        self.assertTrue(any('Maya faces the camera (asked: in profile, looking to the left' in x for x in p), p)

    def test_one_person_off_center(self):
        self.assertIn('<S> (Maya) is on the left side of the frame, close to its left edge, not in the middle; the right part of the frame is open',
                      pm.sentence([row('Maya', .15, .8)], 'start', LAB, PRO))
        self.assertNotIn('part of the frame is open', pm.sentence([row('Maya', .3, .8), row('Grandpa', .7, .8)], 'start', LAB, PRO))

    def test_which_way_faces_point(self):
        # the face finder's points: box, right eye, left eye, nose, mouth; the nose's offset between the eyes
        self.assertAlmostEqual(lay.yaw([0, 0, 50, 60, 10, 20, 40, 20, 25, 35, 15, 45, 35, 45]), 0.0)
        self.assertLess(lay.yaw([0, 0, 50, 60, 10, 20, 30, 20, 12, 35, 0, 0, 0, 0]), -0.16, 'nose toward the left of the frame')
        self.assertIsNone(lay.yaw([0, 0, 50, 60])); self.assertIsNone(lay.yaw(None))
        asked = [row('Maya', .3, .8, facing='right'), row('Grandpa', .7, .8, facing='camera')]
        self.assertEqual(lay.judge_facing(asked, {'Maya': {'yaw': .3}, 'Grandpa': {'yaw': .02}}, 'at the start'), [])
        p = lay.judge_facing(asked, {'Maya': {'yaw': -.3}, 'Grandpa': {'yaw': .5}}, 'at the start')
        self.assertEqual(p, ['at the start Maya looks to the left of the frame (asked: to the right)', 'at the start Grandpa is turned to the side (asked: facing the camera)'])
        self.assertEqual(lay.judge_facing([row('Maya', .3, .8, facing='other')], {'Maya': {'yaw': 0.0}}, 'at the start'), [], 'facing the other person: not judged')
        self.assertEqual(lay.judge_facing(asked, {'Maya': {}, 'Grandpa': {}}, 'at the start'), [], 'no face points: nothing judged')


class InTheStudio(t71.InTheStudio):
    def test_the_setting_reaches_every_wording(self):
        self.s.setting(prompt_format='official')
        two = [{'who': 'Maya', 'x': .42, 'y': .8, 'posture': 'standing', 'facing': 'camera'}, {'who': 'Grandpa', 'x': .58, 'y': .8, 'posture': 'standing', 'facing': 'camera'}]
        p = self.s.plan('Maya and Grandpa smile at the camera.', people=['Maya', 'Grandpa'], positions={'start': two})
        self.assertIn('From left to right across the frame:', p['prompt'])
        self.s.setting(relational_layout=False)
        q = self.s.plan('Maya and Grandpa smile at the camera.', people=['Maya', 'Grandpa'], positions={'start': two}, mode='next')
        self.assertNotIn('From left to right across the frame:', q['prompt'])
        self.s.setting(relational_layout=True); self.s.state()
        self.assertTrue(pm.RELATIONAL)


if __name__ == '__main__':
    unittest.main()
