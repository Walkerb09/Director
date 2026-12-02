"""V0.9.91 ✂ a direction too long for one shot is planned, not refused: sentences said twice once, then its END is left out
(the shot opens on the beginning), and the plan card says exactly what was left out. Before: DIRECTION_TOO_LONG (over 3500
characters) or DIRECTION_TOO_LONG_FOR_ONE_SHOT (the prompt with positions and references over 6800) stopped the plan."""
import sys, unittest
from pathlib import Path
HERE = Path(__file__).resolve().parent; ROOT = HERE.parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(ROOT))
import test_studio_v090 as v90
import studio_v080 as sv

BEAT = ('Maya walks slowly down the long hallway toward the window, her hand trailing along the wall, then she stops, turns to look '
        'back over her shoulder at Grandpa and smiles softly while the evening light catches her hair. ')


class Trim(unittest.TestCase):
    def test_short_is_untouched(self):
        self.assertEqual(sv.trim_direction('Maya waves.', 100), ('Maya waves.', ''))

    def test_said_twice_said_once(self):
        out, cut = sv.trim_direction(BEAT * 5 + 'Grandpa laughs.', 400)
        self.assertEqual(cut, ''); self.assertEqual(out.count('Maya walks'), 1); self.assertTrue(out.endswith('Grandpa laughs.'))

    def test_the_end_comes_off(self):
        text = ' '.join(f'Beat number {i}: Maya does something different here, slowly and carefully, for a while.' for i in range(40))
        out, cut = sv.trim_direction(text, 1000)
        self.assertLessEqual(len(out), 1000); self.assertTrue(out.startswith('Beat number 0')); self.assertIn('Beat number 39', cut)

    def test_one_endless_sentence(self):
        text = 'Maya walks in' + ''.join(f', then she does thing {i}' for i in range(300))
        out, cut = sv.trim_direction(text, 800)
        self.assertLessEqual(len(out), 800); self.assertTrue(cut.startswith('then she does thing') or cut.startswith('she does'), cut[:40])


class PlannedNotRefused(v90.Base):
    POS = {'start': [{'who': 'Maya', 'x': 0.3, 'y': 0.7, 'posture': 'standing', 'facing': 'camera'},
                     {'who': 'Grandpa', 'x': 0.7, 'y': 0.7, 'posture': 'sitting', 'facing': 'left'}],
           'end': [{'who': 'Maya', 'x': 0.6, 'y': 0.6, 'posture': 'standing', 'facing': 'away'},
                   {'who': 'Grandpa', 'x': 0.7, 'y': 0.7, 'posture': 'standing', 'facing': 'left'}]}

    def test_over_3500_characters(self):
        text = ' '.join(f'Beat {i}: Maya and Grandpa do something new together in the hallway, slowly, carefully and warmly.' for i in range(45))
        self.assertGreater(len(text), 3500)
        p = self.s.plan(text, people=['Maya', 'Grandpa'])
        self.assertEqual(p['action'], 'PLANNED') if 'action' in p else None
        self.assertTrue(any(a.startswith('✂ Your direction was more than one') for a in p['assumptions']), p['assumptions'])
        self.assertLessEqual(len(p['prompt']), sv.MAX_PROMPT)

    def test_too_long_with_positions_and_references(self):
        text = ' '.join(f'Beat {i}: Maya walks a little further down the hallway, glances at the lockers, and Grandpa watches her go.' for i in range(30))
        old = sv.MAX_PROMPT; sv.MAX_PROMPT = 4800                              # as if the references and positions filled the rest
        try: p = self.s.plan(text[:3400], people=['Maya', 'Grandpa'], positions=self.POS)
        finally: sv.MAX_PROMPT = old
        self.assertLessEqual(len(p['prompt']), 4800)
        notes = [a for a in p['assumptions'] if a.startswith('✂ Your direction')]
        self.assertTrue(notes, p['assumptions'])
        self.assertIn('Beat 0', p['prompt'])                                  # the beginning is kept


class CloseUpFilm(v90.Base):
    """🎥 V0.9.91 📷 Camera: one angle for the whole film can be a close-up."""
    def test_close_up(self):
        r = self.s.film_request('Grandpa reads the letter and smiles.', 20, angle='close_up')
        self.assertEqual(r['angle'], 'close_up')
        self.assertIn('"framing": "close_up" for EVERY shot', r['outline']['system'])
        self.assertIn('<option value="close_up">One angle for the whole film: close-up', (ROOT / 'web' / 'index.html').read_text())


import json
import test_film_angle_v0941 as _fa


class YourFramingInAOneAngleFilm(v90.Base):
    """🎥 V0.9.92 a shot you set to another framing in a one-angle film is filmed that way (it was planned wide regardless)."""
    OUTLINE = _fa.OneAngle.OUTLINE; BRIEF = _fa.OneAngle.BRIEF
    film = _fa.OneAngle.film

    def test_close_up_kept(self):
        req, f = self.film('wide')
        f['shots'][1]['framing'] = 'close_up'; f['shots'][1]['framing_set'] = True     # changed in the page after the film was written
        r = self.s.plan_film(f); st = self.s.state()
        pl = [self.s.plan_record(st, p['shot'], p['take']) for p in r['plans']]
        self.assertEqual(pl[1]['spec'].get('framing'), 'close_up', pl[1]['text'])
        self.assertTrue(pl[1]['text'].lower().startswith('close-up'))
        self.assertNotIn('film_angle', pl[1]); self.assertFalse(pl[1]['spec'].get('place_view'))
        self.assertTrue(pl[0].get('film_angle') == 'wide' and pl[2].get('film_angle') == 'wide')
        self.assertTrue(any(w.startswith('🎥 Shot 2: filmed as you set it (close up)') for w in r['film']['warnings']), r['film']['warnings'])


if __name__ == '__main__':
    unittest.main()
