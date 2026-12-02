"""V0.9.78 ✂ a prompt over H3's limit is fitted before it is refused (the ✨ enhancer's general notes go first, then the
notes from earlier takes; never your words or positions), and the 🎞 motion clip preview is served like every reference."""
import sys, unittest
from pathlib import Path
HERE = Path(__file__).resolve().parent; sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent))
import test_studio_v090 as v90
import studio_v080 as sv

D = ("Maya walks slowly down the hallway toward Grandpa, glancing at the lockers as she passes, then stops beside him near the right wall. "
     "Grandpa turns his head to her, smiles warmly and rests a hand on her shoulder while she looks up at him, a little nervous, then laughs. ") * 4
POS = {'start': [{'who': 'Maya', 'x': .3, 'y': .8, 'posture': 'standing', 'facing': 'right'}, {'who': 'Grandpa', 'x': .7, 'y': .6, 'posture': 'standing', 'facing': 'left'}],
       'end': [{'who': 'Maya', 'x': .6, 'y': .7, 'posture': 'standing', 'facing': 'right'}, {'who': 'Grandpa', 'x': .72, 'y': .68, 'posture': 'standing', 'facing': 'left'}]}


class Fit(v90.Base):
    def test_an_edited_film_shot_with_positions_still_plans(self):
        self.s.setting(prompt_format='official')
        p = self.s.plan('Medium two-shot of Maya and Grandpa. ' + D, people=['Maya', 'Grandpa'],
                        _extra={'film': 'f1', 'film_shot': 2, 'scene_context': 'Just before this shot, in the film: ' + 'x ' * 200})
        q = self.s.plan(p['text'], mode='retake', target_shot=p['shot'], people=['Maya', 'Grandpa'], positions=POS)
        self.assertLessEqual(len(q['prompt']), sv.MAX_PROMPT)
        self.assertIn('By the end, <Subject 2> (Maya)', q['prompt'], 'your positions are all in')
        self.assertEqual(q['prompt'].count('Grandpa turns his head to her'), 4, 'your words are all in')
        self.assertTrue(any(a.startswith('✂') for a in q['assumptions']), q['assumptions'])

    def test_a_short_prompt_is_untouched(self):
        p = self.s.plan('Maya waves', people=['Maya'])
        self.assertFalse(any(a.startswith('✂') for a in p['assumptions']))
        st = self.s.state()
        same, dropped = self.s._fit_prompt(st, p['spec'], p['location'], p['background'], p['prompt'], 7000)
        self.assertEqual((same, dropped), (p['prompt'], ''))

    def test_notes_from_earlier_takes_go_after_the_enhancer(self):
        st = self.s.state(); st['settings']['enhance'] = False
        pr = 'A shot. Unlike earlier takes the filmmaker rejected: no stiff walk. As in earlier takes the filmmaker liked: warm light. Ends.'
        out, dropped = self.s._fit_prompt(st, {'actions': []}, None, None, pr, 20)
        self.assertEqual(out, 'A shot. Ends.'); self.assertIn('earlier takes', dropped)

    def test_the_preview_is_a_reference_file(self):
        src = next(x for x in self.s.pose_sources() if x['kind'] == 'original')
        r = self.s.motion_clip_preview({'source': src['id'], 'start': 0, 'face': 'cover'})
        self.assertTrue(r['file'].startswith('motion_') and r['file'].endswith('_c.mp4'))
        self.assertTrue((self.s.input_dir / self.s.input_sub / r['file']).is_file(), 'where the file route serves references from')
        self.assertEqual(r['url'], f"/director/api/p/{self.s.root.name}/file/ref/{r['file']}")


if __name__ == '__main__':
    unittest.main()
