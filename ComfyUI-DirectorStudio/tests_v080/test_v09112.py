"""V0.9.112: low and high angle are camera words only and can be chosen in a film; a too-long prompt drops review notes and
scene context before your direction; carry-on shots on a built frame skip the auto pull-back; ✂ crop a reference picture
OpenCV made, from your original; an edited shot re-planned twice brings nothing old back."""
import sys, unittest
from pathlib import Path
HERE = Path(__file__).resolve().parent; ROOT = HERE.parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(ROOT))
import test_studio_v090 as v90  # noqa: E402
import studio_v080 as sv  # noqa: E402
import director_intent_v0739 as di  # noqa: E402
import studio_film_v0936 as fm  # noqa: E402
import studio_rewrite_v0913 as rw  # noqa: E402


class AngleWords(unittest.TestCase):
    def test_camera_words_only(self):
        f = lambda t: di.interpret(t).get('framing')
        for t in ('Low angle. Maya stands at the door.', 'Medium shot, low-angle: Maya stands.', 'Maya stands at the door, seen from below.',
                  'The camera sits low as Grandpa rises.', "A worm's-eye view of Grandpa."):
            self.assertEqual(f(t), 'low_angle', t)
        for t in ('High angle on Maya alone in the hall.', 'Shot from above, Maya lies on the bed.', "A bird's-eye view of the table."):
            self.assertEqual(f(t), 'high_angle', t)
        for t in ('Maya looks up at the sky.', 'Maya is looking up at Grandpa.', 'Maya is looking down at her phone.', 'Voices come from below.'):
            self.assertIsNone(f(t), t)


class FilmAngles(unittest.TestCase):
    def test_film_can_use_low_and_high(self):
        for a in ('low_angle', 'high_angle'):
            self.assertIn(a, rw.FRAMINGS); self.assertEqual(fm.angle_ok(a), a); self.assertEqual(fm._norm_framing(a.split('_')[0]), a)
            lead = fm.rw.FRAMING_WORDS[a] + ' of Maya'
            self.assertEqual(di.interpret(lead + '. Maya stands at the door.').get('framing'), a, 'the film shot is planned at that angle')
        self.assertIn('low_angle|high_angle', str(fm.outline_request('A short story.', 10, cast=[{'name': 'Maya', 'pronoun': 'she'}], places=[])))

    def test_page_pickers(self):
        h = (ROOT / 'web' / 'index.html').read_text()
        self.assertEqual(h.count("'two_shot','low_angle','high_angle','selfie'"), 2)
        self.assertIn('<option value="low_angle">One angle for the whole film: low angle', h)

    def test_pullback_skips_a_built_frame(self):
        t = (ROOT / 'studio_v080.py').read_text()
        self.assertIn("and not built and not s.get('camera')", t)


class FitBeforeYourDirection(v90.Base):
    def test_review_notes_go_before_your_direction(self):
        for i in range(3):
            p = self.s.plan(f'Maya waves {i}', people=['Maya'], mode='next'); v90.deliver_take(self.s, p, 'Duo01_take.mp4', counter=10 + i)
        self.s.sync()
        for i, sh in enumerate(sorted(self.s.state()['shots'])[:3]):
            self.s.review(sh, 1, 'REJECTED', f'Maya keeps turning her head away from the camera far too often in take {i}, please keep her facing forward.')
        text = 'Maya walks to the window and looks out.'
        full = self.s.plan(text, people=['Maya'], mode='next'); self.s.discard(full['shot'])
        lessons = sum(len(x) for x in self.s.lessons(self.s.state(), [self.ids['Maya']]).values())
        self.assertGreaterEqual(lessons, 2)
        for cut, want in ((500, 'only your newest review note of each kind was used'), (700, 'your review notes were left out')):
            old = sv.MAX_PROMPT; sv.MAX_PROMPT = len(full['prompt']) - cut      # the look's shorter wording alone isn't enough
            try: p = self.s.plan(text, people=['Maya'], mode='next')
            finally: sv.MAX_PROMPT = old
            self.assertIn('walks to the window and looks out', p['prompt'], 'your direction is all in')
            said = ' '.join(p.get('assumptions') or [])
            self.assertIn("To fit H3's limit, " + want, said); self.assertNotIn('leaves out its end', said)
            self.s.discard(p['shot'])


class CropFromYourOriginal(v90.Base):
    def face(self):
        st = self.s.state(); c = st['characters'][self.ids['Maya']]
        rid = next(r for r in c['refs'] if st['refs'][r]['kind'] == 'face' and st['refs'][r].get('variant', 'raw') == 'raw')
        return rid, c['refs'].index(rid)

    def test_crop_grows_from_the_original_and_undo_brings_it_back(self):
        rid, pos = self.face()
        src = self.s.crop_source(rid)
        self.assertEqual(src['from'], 'original'); self.assertTrue(src['image'].startswith('data:image/jpeg;base64,'))
        self.assertIsNotNone(src['box'], 'the current picture is found in your original')
        x, y, w, h = src['box']
        big = [max(0, x - 20), max(0, y - 20), min(src['w'] - max(0, x - 20), w + 40), min(src['h'] - max(0, y - 20), h + 40)]
        nid = self.s.crop_ref(rid, big)
        st = self.s.state(); c = st['characters'][self.ids['Maya']]
        self.assertEqual(c['refs'][pos], nid, 'the crop takes the old picture\'s place'); self.assertNotIn(rid, c['refs'])
        n = st['refs'][nid]; self.assertEqual((n['kind'], n['crop_box'], n['cropped_from'], n['chosen']), ('face', big, 'original', 'you'))
        self.assertIn(n['sha256'], self.s.known_originals(), 'a crop of your original is yours (Clean-Chain)')
        self.s.undo(); c = self.s.state()['characters'][self.ids['Maya']]
        self.assertEqual(c['refs'][pos], rid); self.assertNotIn(nid, c['refs'])

    def test_too_small_and_not_croppable(self):
        rid, _ = self.face()
        with self.assertRaisesRegex(sv.StudioError, 'CROP_TOO_SMALL'): self.s.crop_ref(rid, [0, 0, 40, 40])
        st = self.s.state()
        clip = next((r for r, x in st['refs'].items() if x['kind'] == 'ref_clip' and not x.get('removed')), None)
        if clip:
            with self.assertRaisesRegex(sv.StudioError, 'ONLY_A_FACE_BODY_OR_ROOM_PICTURE_CAN_BE_CROPPED'): self.s.crop_source(clip)

    def test_page(self):
        h = (ROOT / 'web' / 'index.html').read_text()
        self.assertIn('async function cropRef(r)', h); self.assertIn("onclick:()=>cropRef(r)},'✂')", h)
        self.assertIn("@routes.post('/director/api/p/{slug}/ref/{rid}/crop')", (ROOT / 'studio_routes_v080.py').read_text())


class EditedTwiceStaysNew(v90.Base):
    def test_nothing_old_comes_back(self):
        a = self.s.plan('Maya looks at Grandpa and says "I need to go."', mode='next', people=['Maya', 'Grandpa'], emotions={'Maya': ('smile', 'normal')})
        b = self.s.plan('Maya picks up her bag.', mode='retake', target_shot=a['shot'], people=['Maya', 'Grandpa'], new_words=True)
        c = self.s.plan('Maya leaves the room without a word.', mode='retake', target_shot=a['shot'], people=['Maya', 'Grandpa'], new_words=True)
        self.assertEqual(c['shot'], a['shot'])
        for gone in ('I need to go', 'picks up her bag', 'looks at Grandpa'): self.assertNotIn(gone, c['prompt'])
        spec = self.s.plan_record(self.s.state(), c['shot'], c['take'])['spec']
        for k in ('emotion', 'emotions', 'prop', 'react'): self.assertFalse(spec.get(k), k)
        self.assertEqual(spec.get('dialogue'), [])


if __name__ == '__main__':
    unittest.main()
