"""V0.9.89 🎞 the clip scrubber: your original phone video (.mov, HEVC, 10-bit) is sent to the page as a copy the browser can
play and seek (it showed nothing, so scrubbing did nothing); and moving a body-only clip to other seconds no longer stops on
CAPTIONS_COVER_THE_FACE (tested in test_v0988)."""
import sys, subprocess, tempfile, unittest
from pathlib import Path
HERE = Path(__file__).resolve().parent; ROOT = HERE.parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(ROOT))
import studio_preview_v0968 as pv


class ScrubberVideo(unittest.TestCase):
    def test_a_mov_is_sent_as_a_playable_mp4(self):
        with tempfile.TemporaryDirectory() as t:
            t = Path(t); src = t / 'phone.mov'
            subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-y', '-f', 'lavfi', '-i', 'testsrc=size=320x568:rate=24:duration=4',
                            '-c:v', 'libx264', '-pix_fmt', 'yuv420p', str(src)], check=True)
            self.assertEqual(pv.preview_for(src, t / 'prev'), src)              # a take: as it is when its picture plays
            out = pv.preview_for(src, t / 'prev', None, True)                   # the scrubber: always a copy the browser takes
            self.assertEqual(out.suffix, '.mp4'); self.assertNotEqual(out, src)
            self.assertIn(pv.probe(out), pv.PLAYABLE)

    def test_the_route_uses_it_for_your_uploads(self):
        src = (ROOT / 'studio_routes_v080.py').read_text()
        self.assertIn("request.match_info['kind'] == 'upload'", src)


if __name__ == '__main__':
    unittest.main()
