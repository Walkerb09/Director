"""V0.9.90 🎞 reference clips: a full 3 s (a clip around a still near the video's end was cut short, down to about 1 s), and
no smearing (delogo filled in every 'text' area found anywhere in the video for the whole clip: on skin, fabric or a bed
sheet read as text, that blurred most of the picture). Only real captions are filled in now."""
import sys, subprocess, tempfile, unittest
from pathlib import Path
HERE = Path(__file__).resolve().parent; ROOT = HERE.parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(ROOT))
import studio_text_v090 as tx
import studio_media_v080 as m


class OnlyRealCaptions(unittest.TestCase):
    W, H = 720, 1280

    def test_a_caption_seen_again_and_again_is_filled_in(self):
        cap = [(200, 950, 320, 50)] * 12
        flt, covers = tx.clip_filter(cap, [], self.W, self.H)
        self.assertIn('delogo', flt); self.assertFalse(covers)

    def test_text_found_once_here_and_there_is_left_alone(self):
        spots = [(40 + 60 * i, 100 + 90 * i, 50, 30) for i in range(10)]          # one each, all over the picture
        self.assertEqual(tx.clip_filter(spots, [], self.W, self.H)[0], '')

    def test_most_of_the_picture_is_never_smeared(self):
        big = [(0, 0, 700, 600), (0, 620, 700, 600)] * 4                        # skin / fabric read as text
        self.assertEqual(tx.clip_filter(big, [], self.W, self.H)[0], '')

    def test_body_only_keeps_only_text_shaped_areas(self):
        tall = [(300, 300, 40, 120)] * 6
        self.assertNotEqual(tx.clip_filter(tall, [], self.W, self.H)[0], '')
        self.assertEqual(tx.clip_filter(tall, [], self.W, self.H, body_only=True)[0], '')


class AlwaysThreeSeconds(unittest.TestCase):
    def test_starting_near_the_end_moves_back(self):
        with tempfile.TemporaryDirectory() as t:
            t = Path(t); src = t / 'v.mp4'
            subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-y', '-f', 'lavfi', '-i', 'testsrc=size=320x568:rate=30:duration=6',
                            '-c:v', 'libx264', '-pix_fmt', 'yuv420p', str(src)], check=True)
            c = m.make_ref_clip(src, t / 'c.mp4', start=5.6)
            self.assertAlmostEqual(c['seconds'], m.REF_CLIP_SECONDS, 2)
            self.assertLess(c['start'], 3.0)
            self.assertGreaterEqual(int(m.probe(t / 'c.mp4').get('frames') or 0), m.REF_CLIP_FRAMES - 1)


if __name__ == '__main__':
    unittest.main()
