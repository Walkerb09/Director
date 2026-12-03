"""V0.9.114 🧑 video references know WHO is who: when one person is clearly the focus and someone else comes and goes, only
frames where the main person is recognised are used (never a frame of only the other person), no "which person?" question,
"just one person" means the main person (not the biggest face), left / middle / right is followed by face, and the 3 s clip
comes from a stretch without the other person."""
import sys, subprocess, tempfile, unittest
from pathlib import Path
import numpy as np, cv2
HERE = Path(__file__).resolve().parent; ROOT = HERE.parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(ROOT))
import studio_media_v080 as m  # noqa: E402
import studio_identity_v090 as idn  # noqa: E402

ORIG = ROOT / 'originals'
W, H, FPS = 720, 1280, 12


def _person(name, height):
    im = cv2.imread(str(ORIG / name)); s = height / im.shape[0]
    return cv2.resize(im, (int(im.shape[1] * s), height), interpolation=cv2.INTER_CUBIC)


def _put(canvas, im, cx, cy):
    h, w = im.shape[:2]; x0, y0 = int(cx * W - w / 2), int(cy * H - h / 2)
    x0, y0 = max(0, min(W - w, x0)), max(0, min(H - h, y0)); canvas[y0:y0 + h, x0:x0 + w] = im


def make_video(path, script, seconds=10.0):
    """script(t) -> [(image, cx, cy)] for the frame at t seconds."""
    with tempfile.TemporaryDirectory() as d:
        for i in range(int(seconds * FPS)):
            c = np.full((H, W, 3), 118, np.uint8)
            for im, cx, cy in script(i / FPS): _put(c, im, cx, cy)
            cv2.imwrite(f'{d}/f{i:04d}.png', c)
        subprocess.run(['ffmpeg', '-v', 'error', '-y', '-framerate', str(FPS), '-i', f'{d}/f%04d.png', '-c:v', 'libx264', '-pix_fmt', 'yuv420p',
                        str(path)], check=True)


@unittest.skipUnless(idn.available() and (ORIG / 'hallway_original_presenter_face.png').is_file(), 'needs the face models and test pictures')
class MainPersonInAVideo(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(); cls.d = Path(cls.tmp.name)
        cls.main = _person('hallway_original_presenter_face.png', 420); cls.other = _person('grandpa_original_upper.png', 560)
        cls.main_emb = idn.embed(cls.main)[0]['emb']; cls.other_emb = idn.embed(cls.other)[0]['emb']
        A, B = cls.main, cls.other

        def comes_and_goes(t):      # the main person; someone else walks in alone, stands beside them, then leaves
            if t < 2.5: return [(A, 0.5 + 0.03 * np.sin(3 * t), 0.4)]
            if t < 4.0: return [(B, 0.5, 0.4)]                          # only the other one (and BIGGER)
            if t < 7.0: return [(A, 0.27, 0.4), (B, 0.73, 0.45)]       # both: a quarter of the video, so it used to ask
            return [(A, 0.5 + 0.03 * np.sin(3 * t), 0.4)]
        cls.v1 = cls.d / 'comes_and_goes.mp4'; make_video(cls.v1, comes_and_goes, seconds=12.0)

        def swap(t):                # two people the whole time; halfway through they swap sides
            return [(A, 0.27, 0.4), (B, 0.73, 0.45)] if t < 5.0 else [(B, 0.27, 0.45), (A, 0.73, 0.4)]
        cls.v2 = cls.d / 'swap.mp4'; make_video(cls.v2, swap)

    @classmethod
    def tearDownClass(cls): cls.tmp.cleanup()

    def is_main(self, path):
        e = idn.embed(cv2.imread(str(path)))
        self.assertEqual(len(e), 1, path); return float(e[0]['emb'] @ self.main_emb) >= m.SAME_PERSON and float(e[0]['emb'] @ self.other_emb) < m.SAME_PERSON

    def faces_of(self, outs): return [o for o in outs if o['kind'] == 'face']

    def test_main_person_only_and_no_question(self):
        outs = m.extract_person_refs(self.v1, self.d / 'a', 'a', ignore_text=False)      # used to ask "which person?"
        self.assertTrue(self.faces_of(outs))
        for o in self.faces_of(outs) + [o for o in outs if o['kind'] == 'upper' and o['variant'] == 'raw']:
            self.assertTrue(self.is_main(o['path']), o['file'])
        ir = m.IDENTITY_REPORT
        self.assertGreater(max(ir['others']), 0); self.assertGreater(ir['skipped_someone_else'], 0)
        self.assertIsNotNone(ir.get('main_emb'))

    def test_just_one_person_means_the_main_one_not_the_biggest(self):
        outs = m.extract_person_refs(self.v1, self.d / 'b', 'b', who='only', ignore_text=False)
        for o in self.faces_of(outs): self.assertTrue(self.is_main(o['path']), o['file'])

    def test_left_is_followed_by_face_when_they_swap(self):
        outs = m.extract_person_refs(self.v2, self.d / 'c', 'c', who='left', ignore_text=False)
        for o in self.faces_of(outs): self.assertTrue(self.is_main(o['path']), f"{o['file']} at {o['time']} s")

    def test_clip_from_a_stretch_without_the_other_person(self):
        start, info = m.best_clip_start(self.v1, main_emb=self.main_emb)
        self.assertGreaterEqual(start, 7.0 - 0.3, info)              # the only 3 s without the other person: 7-12 s
        self.assertEqual(info['others'], 0); self.assertIn('nobody else in it', info['why'])


class Wiring(unittest.TestCase):
    def test_studio_uses_it(self):
        t = (ROOT / 'studio_v080.py').read_text()
        self.assertIn("media.best_clip_start(src, main_emb=media.IDENTITY_REPORT.get('main_emb'))", t)
        self.assertIn('🧑 Someone else is in', t)


if __name__ == '__main__':
    unittest.main()
