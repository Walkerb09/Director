"""V0.9.105 📍 "on" (what someone sits / leans / lies on, and how) holds up to 120 characters and is cut after a whole part,
never mid-word: the automatic positions, pasted positions, dots you set, and the words H3 gets."""
import json, sys, unittest
from pathlib import Path
PKG = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PKG))
import studio_positions_v0945 as pm  # noqa: E402
import studio_autoblock_v09100 as ab  # noqa: E402

LONG = "the director's chair, legs uncrossed, both feet planted flat on the floor, hands folded in her lap, shoulders relaxed and back straight"
MID = "the director's chair, legs uncrossed, both feet planted flat on the floor"


class LongerOn(unittest.TestCase):
    def test_kept_whole_up_to_120_and_cut_after_a_part(self):
        self.assertEqual(pm.short_on(MID), MID)
        self.assertEqual(pm.short_on(LONG), "the director's chair, legs uncrossed, both feet planted flat on the floor, hands folded in her lap")
        self.assertLessEqual(len(pm.short_on('x' * 300)), pm.ON_MAX)
        self.assertFalse(pm.short_on('word ' * 40).endswith('wor'))

    def test_everywhere_it_comes_in(self):
        c = pm.clean({'start': [{'who': 'Dyana', 'x': .5, 'y': .6, 'posture': 'sitting', 'on': MID}]}, ['Dyana'])
        self.assertEqual(c['start'][0]['on'], MID)
        self.assertIn('sits on ' + MID, pm.for_h3(c, pronoun=lambda n: 'she')[0])
        outline = {'title': 'T', 'shots': [{'framing': 'medium', 'people': ['Dyana'], 'place': None, 'beat': 'x', 'lines': []}]}
        r = ab.check_blocking(json.dumps({'shots': [{'n': 1, 'start': [{'who': 'Dyana', 'side': 'center', 'posture': 'sitting', 'on': MID}]}]}), outline)
        self.assertEqual(r['positions'][1]['start'][0]['on'], MID)
        p = ab.from_paste({'start': [{'who': 'Dyana', 'x': .5, 'y': .6, 'posture': 'sitting', 'on': MID}]}, ['Dyana'])
        self.assertEqual(p['start'][0]['on'], MID)
        self.assertIn("maxlength:'120'", (PKG / 'web' / 'index.html').read_text())


if __name__ == '__main__':
    unittest.main()
