"""V0.9.96 ✂ re-editing a shot with everything set up again (📍 start and end positions, opening and end pictures, the
movement clip, several people) no longer stops on DIRECTION_TOO_LONG_FOR_ONE_SHOT: the prompt is squeezed further first
(a sentence said twice anywhere is said once; the look and faithful-to-references lines in their short form), and when the
shot's setup alone is over H3's limit the error says so and what to turn off (it is not your direction)."""
import sys, unittest
from pathlib import Path
HERE = Path(__file__).resolve().parent; ROOT = HERE.parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(ROOT))
import test_studio_v090 as v90
import studio_v080 as sv

POS = {'start': [{'who': 'Maya', 'x': 0.3, 'y': 0.7, 'posture': 'standing', 'facing': 'camera'}, {'who': 'Grandpa', 'x': 0.7, 'y': 0.7, 'posture': 'sitting', 'facing': 'left'}],
       'end': [{'who': 'Maya', 'x': 0.6, 'y': 0.6, 'posture': 'standing', 'facing': 'away'}, {'who': 'Grandpa', 'x': 0.7, 'y': 0.7, 'posture': 'standing', 'facing': 'left'}]}
BEAT = ('Maya walks over to Grandpa by the window, sits beside him and says "I got in!" He looks at her, stunned, then pulls her '
        'into a hug, laughing, and they hold each other as the light fades. ')


class Squeeze(unittest.TestCase):
    def test_repeats_and_style(self):
        p = 'Action: Maya walks in slowly and looks around the room. Maya walks in slowly and looks around the room. She smiles.'
        out, n = sv.Studio._without_repeats(p)
        self.assertEqual(n, 1); self.assertEqual(out.count('Maya walks in slowly'), 1); self.assertIn('She smiles.', out)
        self.assertEqual(sv.Studio._without_repeats('Short. Short.'), ('Short. Short.', 0))      # short bits are never touched
        long = 'x ' + sv.REAL_STYLE + ' ' + sv.FAITHFUL
        short = sv.Studio._short_style(long)
        self.assertLess(len(short), len(long) - 400); self.assertIn('Live-action photography of real people', short)


class ReEdit(v90.Base):
    def test_everything_set_up_again_fits(self):
        st = self.s.state(); sfs = self.s.start_frames(st)
        kw = dict(people=['Maya', 'Grandpa'], positions=POS, start_frame=sfs[0]['id'], end_frame=sfs[1]['id'])
        old = sv.MAX_PROMPT; sv.MAX_PROMPT = 5200                     # as if the setup filled the rest
        try:
            p = self.s.plan(BEAT * 12, **kw)
            p2 = self.s.plan(p['text'], target_shot=p['shot'], mode='revise', **kw)      # ✎ Edit, everything set up again
        finally: sv.MAX_PROMPT = old
        for x in (p, p2):
            self.assertLessEqual(len(x['prompt']), 5200)
            self.assertTrue(any('said the same thing twice' in a for a in x['assumptions']), x['assumptions'])

    def test_setup_alone_too_big_says_so(self):
        old = sv.MAX_PROMPT; sv.MAX_PROMPT = 900
        try:
            with self.assertRaisesRegex(sv.StudioError, 'SHOT_SETTINGS_TOO_LONG_FOR_ONE_SHOT: .*end positions'):
                self.s.plan('Maya waves.', people=['Maya', 'Grandpa'], positions=POS)
        finally: sv.MAX_PROMPT = old


if __name__ == '__main__':
    unittest.main()
