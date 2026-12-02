"""V0.9.109 a shot whose setup is just over the line plans instead of stopping on SHOT_SETTINGS_TOO_LONG_FOR_ONE_SHOT:
the Director plans up to 6950 characters (was 6800; sending already fits everything into H3's 7000), and before giving up
it cuts its own 📍 "on" details to their first part, which the plan card says. The error gives the real limit."""
import sys, unittest
from pathlib import Path
HERE = Path(__file__).resolve().parent; ROOT = HERE.parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(ROOT))
import test_studio_v090 as v90  # noqa: E402
import studio_v080 as sv  # noqa: E402

ON = "the director's chair, legs uncrossed, both feet planted flat on the floor, hands folded in her lap"
POS = {'start': [{'who': 'Maya', 'x': 0.3, 'y': 0.7, 'posture': 'sitting', 'facing': 'camera', 'on': ON},
                 {'who': 'Grandpa', 'x': 0.7, 'y': 0.7, 'posture': 'sitting', 'facing': 'left', 'on': 'the old bench by the window, one arm on its back rest'}],
       'end': [{'who': 'Maya', 'x': 0.35, 'y': 0.7, 'posture': 'sitting', 'facing': 'other', 'on': ON},
               {'who': 'Grandpa', 'x': 0.7, 'y': 0.7, 'posture': 'sitting', 'facing': 'left', 'on': 'the old bench by the window, one arm on its back rest'}]}


class JustOverTheLine(v90.Base):
    def test_the_limit_is_6950(self):
        self.assertEqual(sv.MAX_PROMPT, 6950)
        self.assertIn('/ 6950 characters', (ROOT / 'web' / 'index.html').read_text())

    def test_on_details_are_cut_before_giving_up(self):
        need = len(self.s.plan('Maya smiles at Grandpa.', people=['Maya', 'Grandpa'], positions=POS, mode='next')['prompt'])
        old = sv.MAX_PROMPT; p = None
        try:                                                  # tighter and tighter: general notes go first, then the "on" details
            for limit in range(need - 100, 900, -100):
                sv.MAX_PROMPT = limit
                p = self.s.plan('Maya smiles at Grandpa.', people=['Maya', 'Grandpa'], positions=POS, mode='next')
                if any('"on" details' in a for a in p['assumptions']): break
        finally: sv.MAX_PROMPT = old
        self.assertTrue(any('"on" details of Maya, Grandpa were cut' in a for a in p['assumptions']), p['assumptions'])
        self.assertLessEqual(len(p['prompt']), limit)
        self.assertNotIn('legs uncrossed', p['prompt']); self.assertIn("the director's chair", p['prompt'])
        self.assertIn('Maya smiles at Grandpa', p['prompt'], 'your direction is all in')

    def test_still_too_big_says_the_real_limit(self):
        old = sv.MAX_PROMPT; sv.MAX_PROMPT = 900
        try:
            with self.assertRaisesRegex(sv.StudioError, 'SHOT_SETTINGS_TOO_LONG_FOR_ONE_SHOT: .*sends at most 900 \\(H3 takes 7000\\).*"on" details'):
                self.s.plan('Maya waves.', people=['Maya', 'Grandpa'], positions=POS)
        finally: sv.MAX_PROMPT = old


if __name__ == '__main__':
    unittest.main()
