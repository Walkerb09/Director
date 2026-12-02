"""V0.9.88 🎞 a lower-body reference clip came out as a thin black strip: the video was an upright phone video inside a wide
frame (black bars at the sides), and a hand / print taken for a face in a few frames cut 80% off the top. Now the bars are
cut off (clip and stills), only a real face (in much of the video) is cut off, and a cut that would leave a strip keeps the
clip whole instead."""
import sys, subprocess, unittest
from pathlib import Path
HERE = Path(__file__).resolve().parent; ROOT = HERE.parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(ROOT))
import numpy as np, cv2
import test_studio_v090 as v90
import studio_media_v080 as m
from studio_fixture import person_video
from test_v0987 import lying_clip


def pillarboxed(src, out, W=1920, H=1080):
    """The video as an upright picture inside a wide black frame (bars at the sides)."""
    subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-y', '-i', str(src), '-vf',
                    f'scale=-2:{H},pad={W}:{H}:(ow-iw)/2:0:black', '-c:v', 'libx264', '-pix_fmt', 'yuv420p', str(out)], check=True)
    return out


class Bars(unittest.TestCase):
    def test_found_and_cut(self):
        im = np.zeros((1080, 1920, 3), np.uint8); im[:, 656:1264] = 120
        box = m.bars_box([(0, im)])
        self.assertAlmostEqual(box[0], 656 / 1920, 2); self.assertAlmostEqual(box[2], 1264 / 1920, 2)
        self.assertEqual(m.crop_box(im, box).shape[1], 608)

    def test_no_bars_and_a_dark_corner_is_not_one(self):
        im = np.full((1080, 1920, 3), 90, np.uint8); self.assertIsNone(m.bars_box([(0, im)]))
        im[:, :300] = 0                                   # dark on one side only
        self.assertIsNone(m.bars_box([(0, im)]))


class FaceNowAndThen(unittest.TestCase):
    def frames(self, n=20):
        return [(i / 8, np.full((640, 360, 3), 100, np.uint8)) for i in range(n)]

    def test_a_hand_found_as_a_face_in_a_few_frames_cuts_nothing(self):
        old = m.faces
        try:
            m.faces = lambda im, _c=[0]: (_c.__setitem__(0, _c[0] + 1) or ([{'box': (100, 400, 80, 80), 'h': 0.12}] if _c[0] % 10 == 0 else []))
            out = m.lower_frames(self.frames())
        finally: m.faces = old
        self.assertEqual(m.lower_frames.crop_top, 0.0)
        self.assertTrue(all(im.shape[0] == 640 for _, im in out))           # whole frames, not cut below a 'face'


class StripClips(v90.Base):
    def test_pillarboxed_lower_body_clip_has_no_bars_and_no_strip(self):
        maya = self.ids['Maya']; before = set(self.s.state()['refs'])
        v = pillarboxed(lying_clip(self.t), self.t / 'boxed.mp4')
        self.s.add_media(maya, v, attest_original=True, kind='lower')
        st = self.s.state(); R = st['refs']; new = [r for r in R if r not in before]
        clip = next(r for r in new if R[r]['kind'] == 'ref_clip')
        meta = m.probe(self.s.input_dir / self.s.input_sub / R[clip]['file'])
        frames = m.sample_frames(self.s.input_dir / self.s.input_sub / R[clip]['file'], 6)
        self.assertIsNone(m.bars_box(frames), 'black bars left in the clip')
        h, w = frames[0][1].shape[:2]
        self.assertGreater(h / w, 1.2, f'not the upright picture: {w}x{h}')        # the picture, not a strip
        for r in new:
            if R[r]['kind'] == 'lower' and R[r].get('variant') == 'raw':
                im = m.load_image(self.s.input_dir / self.s.input_sub / R[r]['file'])
                self.assertIsNone(m.bars_box([(0, im)]), 'black bars left in a still')


class MovingABodyOnlyClip(v90.Base):
    """🦵 V0.9.89 picking other seconds for a body-only clip: a 'face' under a caption (a hand, a print) no longer stops it."""
    def test_other_seconds(self):
        import studio_text_v090 as tx
        maya = self.ids['Maya']; before = set(self.s.state()['refs'])
        self.s.add_media(maya, lying_clip(self.t, n=150), attest_original=True, kind='lower')
        R = self.s.state()['refs']; clip = next(r for r in R if r not in before and R[r]['kind'] == 'ref_clip')
        old = tx.clip_filter
        try:
            tx.clip_filter = lambda *a, **k: ('', True)              # as if a caption covered a 'face'
            nid = self.s.set_clip_start(clip, 2.0)
        finally: tx.clip_filter = old
        R = self.s.state()['refs']
        self.assertNotEqual(nid, clip); self.assertTrue(R[nid].get('no_face') and R[nid].get('lower'))


if __name__ == '__main__':
    unittest.main()
