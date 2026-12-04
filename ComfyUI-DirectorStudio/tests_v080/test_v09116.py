"""V0.9.116 🔁 Replace a person in your video with one of your characters: a run of shots that each follow ~3 s of your
video, with a motion clip of ONLY that person (by face; everyone else grey), the room from your video with the people taken
out, the view locked; or keep the other people in (as your characters, or unnamed)."""
import sys, unittest
from pathlib import Path
import numpy as np, cv2
HERE = Path(__file__).resolve().parent; ROOT = HERE.parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(ROOT))
import test_studio_v090 as v90  # noqa: E402
import test_v09114 as t114  # noqa: E402
import studio_v080 as sv  # noqa: E402
import studio_identity_v090 as idn  # noqa: E402
import studio_media_v080 as media  # noqa: E402


def grey_share(frame):
    g = np.array(media.NEUTRAL, np.float32)
    return float((np.abs(frame.astype(np.float32) - g).max(axis=2) < 12).mean())


def frames_of(path):
    cap = cv2.VideoCapture(str(path)); out = []
    while True:
        ok, f = cap.read()
        if not ok: break
        out.append(f)
    return out


@unittest.skipUnless(idn.available() and (t114.ORIG / 'hallway_original_presenter_face.png').is_file(), 'needs the face models and test pictures')
class ReplaceAPerson(v90.Base):
    def setUp(self):
        super().setUp()
        A, B = t114._person('hallway_original_presenter_face.png', 420), t114._person('grandpa_original_upper.png', 560)
        def script(t):               # 0-2.5 main alone, 2.5-4 only the other, 4-5.5 both, then main alone (the other: 30%)
            if t < 2.5: return [(A, 0.5 + 0.03 * np.sin(3 * t), 0.4)]
            if t < 4.0: return [(B, 0.5, 0.4)]
            if t < 5.5: return [(A, 0.27, 0.4), (B, 0.73, 0.45)]
            return [(A, 0.5 + 0.03 * np.sin(3 * t), 0.4)]
        v = Path(self.s.root) / 'mine.mp4'; t114.make_video(v, script, seconds=10.0)
        mid = self.s.add_motion(v, name='mine', attest=True)
        self.src = next(x['id'] for x in self.s.pose_sources() if x['kind'] == 'movement')

    def clip_of(self, shot):
        p = self.s.plan_record(self.s.state(), shot, 1); st = self.s.state()
        return p, self.s.input_dir / st['refs'][p['motion_clip']['ref']]['input_name']

    def test_only_that_person_moves_in_the_room_locked(self):
        r = self.s.replace_person(self.src, 'Maya', who='main', start=0, seconds=6.0)
        self.assertEqual(len(r['shots']), 2); self.assertIn('the other people are left out', r['notes'][0])
        st = self.s.state(); self.assertTrue(st['locations'][r['place']]['frame_of'].endswith('@0'))
        for i, sh in enumerate(r['shots']):
            p, clip = self.clip_of(sh['shot'])
            self.assertEqual(p['cast'], [self.ids['Maya']]); self.assertTrue(p['motion_clip'].get('person'))
            self.assertEqual(p['location'], r['place']); self.assertTrue(p['spec'].get('frame_lock'))
            self.assertAlmostEqual(p['motion_clip']['start'], i * 3.04, places=1)
            self.assertIn('does exactly what the person in the motion reference does', p['prompt'])
        _, c1 = self.clip_of(r['shots'][0]['shot']); f1 = frames_of(c1)
        self.assertGreater(grey_share(f1[int(2.8 * 24)]), 0.97, 'only the other person on screen: nothing of them in the clip')
        self.assertLess(grey_share(f1[int(1.0 * 24)]), 0.95, 'the main person is there')
        _, c2 = self.clip_of(r['shots'][1]['shot']); f2 = frames_of(c2)
        both = f2[int((5.0 - 3.04) * 24)]; w = both.shape[1]
        self.assertGreater(grey_share(both[:, int(0.55 * w):]), 0.97, 'the other person beside them is left out')
        self.assertLess(grey_share(both[:, :int(0.45 * w)]), 0.95, 'the main person on the left stays')

    def test_keep_the_others_in_as_your_character(self):
        r = self.s.replace_person(self.src, 'Maya', who='main', start=3.6, seconds=2.4, others='keep', others_as=['Grandpa'])
        p, clip = self.clip_of(r['shots'][0]['shot'])
        self.assertEqual(sorted(p['cast']), sorted([self.ids['Maya'], self.ids['Grandpa']]))
        self.assertNotIn('person', p['motion_clip'])
        self.assertIn('takes the place of the person on the left', p['prompt']); self.assertIn('Grandpa plays the other person', p['prompt'])
        self.assertIn('played by Grandpa', r['notes'][0])
        both = frames_of(clip)[int((4.75 - 3.6) * 24)]; w = both.shape[1]
        self.assertLess(grey_share(both[:, int(0.55 * w):]), 0.95, 'the other person moves in the clip too')

    def test_keep_unnamed_and_refusals(self):
        r = self.s.replace_person(self.src, 'Maya', start=3.6, seconds=2.4, others='keep')
        self.assertIn('as unnamed people', r['notes'][0])
        with self.assertRaisesRegex(sv.StudioError, 'REPLACE_PICK_ONE_OF_YOUR_CHARACTERS'): self.s.replace_person(self.src, 'Nobody')
        with self.assertRaisesRegex(sv.StudioError, 'REPLACE_OTHERS_AS_NEEDS_KEEP'): self.s.replace_person(self.src, 'Maya', others_as=['Grandpa'])
        with self.assertRaisesRegex(sv.StudioError, 'MOTION_CLIP_ONLY_FROM_YOUR_OWN_VIDEOS'): self.s.replace_person('mot:nope', 'Maya')


class Wiring(unittest.TestCase):
    def test_registered_and_page(self):
        self.assertIn('_rp.register(PromptServer.instance.routes', (ROOT / '__init__.py').read_text())
        h = (ROOT / 'web' / 'index.html').read_text()
        self.assertIn('id="replaceBox"', h); self.assertIn("/replace_person", h)


if __name__ == '__main__':
    unittest.main()
