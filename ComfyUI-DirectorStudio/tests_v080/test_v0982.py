"""V0.9.82 ✂ a prompt over H3's limit loses nothing first: the summary's copy of sentences the detailed description
already has (the start positions were written in both) goes, then the positions are said in fewer words (the same
places); only then the ✨ enhancer's general notes and the notes from earlier takes."""
import sys, unittest
from pathlib import Path
HERE = Path(__file__).resolve().parent; sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent))
import test_studio_v090 as v90
import studio_v080 as sv

D = ("Maya walks slowly down the hallway toward Grandpa, glancing at the lockers as she passes, then stops beside him near the right wall. "
     "Grandpa turns his head to her, smiles warmly and rests a hand on her shoulder while she looks up at him, a little nervous, then laughs. ") * 4
POS = {'start': [{'who': 'Maya', 'x': .3, 'y': .8, 'posture': 'standing', 'facing': 'right'}, {'who': 'Grandpa', 'x': .7, 'y': .6, 'posture': 'standing', 'facing': 'left'}],
       'end': [{'who': 'Maya', 'x': .6, 'y': .7, 'posture': 'standing', 'facing': 'right'}, {'who': 'Grandpa', 'x': .72, 'y': .68, 'posture': 'standing', 'facing': 'left'}]}


class Unit(unittest.TestCase):
    def test_the_summary_copy_goes(self):
        pos = 'At the start, <Subject 2> (Maya) stands on the left of the frame, in the foreground, close to the camera, facing the camera.'
        pr = f'subject_definitions:\nx\n\nsummary:\nA shot. {pos}\n\nretention_analysis:\ny\n\ndetailed_description:\nReal. {pos} She waves.'
        out, n = sv.Studio._summary_without_repeats(pr)
        self.assertEqual(n, 1); self.assertIn('summary:\nA shot.\n\n', out); self.assertEqual(out.count(pos), 1)
        self.assertEqual(sv.Studio._summary_without_repeats('no sections here'), ('no sections here', 0))

    def test_fewer_words_same_places(self):
        t = ('<Subject 2> (Maya) stands on the left of the frame, in the foreground, close to the camera, turned to the side, in profile, '
             'looking toward the right of the frame, so we see the side of her face. From left to right across the frame: A, then B.')
        self.assertEqual(sv.Studio._shorter_positions(t), '<Subject 2> (Maya) stands on the left of the frame, in the foreground, in profile, '
                                                          'facing right. From left to right: A, then B.')


class InAShot(v90.Base):
    def test_1100_characters_with_positions_and_a_motion_clip_plan(self):
        self.s.setting(prompt_format='official', faces_per_person=3)
        src = next(x for x in self.s.pose_sources() if x['kind'] == 'original')
        p = self.s.plan(D[:1100], people=['Maya', 'Grandpa'], positions=POS, pose={'source': 'clip:' + src['id']},
                        _extra={'film': 'f1', 'film_shot': 2, 'scene_context': 'Just before this shot, in the film: Maya found Grandpa by the lockers. ' * 3})
        self.assertLessEqual(len(p['prompt']), sv.MAX_PROMPT)
        self.assertIn('The walk is natural and alive', p['prompt'], 'the enhancer notes did not need to go')
        self.assertEqual(p['prompt'].count('At the start, <Subject 2> (Maya)'), 1)
        self.assertIn('By the end, <Subject 2> (Maya)', p['prompt'])


if __name__ == '__main__':
    unittest.main()
