"""V0.9.97 🌡 renders no longer come out colder than your original video. Phone videos are usually HDR (iPhone's default
HLG / Dolby Vision, BT.2020): they used to be read as if they were ordinary video, so the stills, the 3 s clip sent to H3
and the colour the render matched to were darker, greyer and COLDER than you see them. Now an HDR video is first turned
into a normal BT.709 copy that looks like your phone shows it, and everything is made from that; the render's warmth
correction can also reach further (9 -> 12)."""
import subprocess, sys, unittest
from pathlib import Path
import numpy as np
HERE = Path(__file__).resolve().parent; ROOT = HERE.parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(ROOT))
import test_studio_v090 as v90
import studio_v080 as sv
import studio_media_v080 as m
import studio_color_v0933 as sc

def warm_frames(d, n=72):
    import cv2
    d.mkdir(parents=True, exist_ok=True)
    fr = m.read_frames(v90.EV / 'TEST_take.mp4')[:n]
    for k, im in enumerate(fr):                     # a warm, lamp-lit look
        w = im.astype(np.float32); w[..., 2] *= 1.25; w[..., 1] *= 1.02; w[..., 0] *= 0.68
        cv2.imwrite(str(d / f'{k:04d}.png'), np.clip(w, 0, 255).astype(np.uint8))
    return d

def to_hlg(frames_dir, dst):
    """The same pictures as an iPhone-style HLG BT.2020 10-bit HEVC (SDR white at HDR's 203-nit reference white)."""
    subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-y', '-framerate', '24', '-i', str(frames_dir / '%04d.png'), '-vf',
                    'format=gbrpf32le,setparams=color_primaries=bt709:color_trc=bt709:colorspace=gbr:range=pc,zscale=t=linear:npl=203,'
                    'zscale=p=2020,zscale=t=arib-std-b67:m=2020_ncl:r=limited:npl=203,format=yuv420p10le',
                    '-c:v', 'libx265', '-x265-params', 'log-level=0:colorprim=bt2020:transfer=arib-std-b67:colormatrix=bt2020nc', str(dst)], check=True)
    return dst

def look(path):
    import cv2
    if str(path).endswith('.png'): return sc.lab_stats(cv2.imread(str(path)))
    return sc.mean_stats([s for s in sc.video_stats(path, step=12) if s])


class SdrView(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import tempfile
        cls.tmp = tempfile.TemporaryDirectory(); t = Path(cls.tmp.name)
        cls.frames = warm_frames(t / 'f'); cls.hdr = to_hlg(cls.frames, t / 'IMG_0001.mov')
        cls.want = sc.mean_stats([look(p) for p in sorted(cls.frames.glob('*.png'))[::12]])
    @classmethod
    def tearDownClass(cls): cls.tmp.cleanup()

    def test_hdr_was_read_cold_and_now_matches(self):
        self.assertTrue(m.is_hdr(self.hdr))
        old = look(self.hdr)                                         # how it used to be read
        self.assertLess(old['C'], self.want['C'] - 2.5, (old, self.want))   # greyer (BT.2020 colours read as BT.709)
        self.assertLess(old['b'], self.want['b'] - 2, (old, self.want))     # and colder
        out = m.sdr_view(self.hdr)
        self.assertNotEqual(out, self.hdr); self.assertTrue(out.is_file())
        self.assertFalse(m.is_hdr(out))
        new = look(out)
        for k, tol in (('L', 6), ('a', 2.5), ('b', 2.5), ('C', 3)):
            self.assertLess(abs(new[k] - self.want[k]), tol, (k, new, self.want))
        self.assertLess(abs(new['b'] - self.want['b']), abs(old['b'] - self.want['b']) + 0.01)
        self.assertEqual(m.probe(out)['frames'], m.probe(self.hdr)['frames'])
        t0 = out.stat().st_mtime_ns
        self.assertEqual(m.sdr_view(self.hdr), out); self.assertEqual(out.stat().st_mtime_ns, t0)   # made once
        self.assertEqual(sorted(p.name for p in self.hdr.parent.glob('IMG_0001.*')), ['IMG_0001.mov'])   # the original is never mistaken for the copy

    def test_ordinary_video_untouched(self):
        sdr = v90.EV / 'TEST_take.mp4'
        self.assertFalse(m.is_hdr(sdr)); self.assertEqual(m.sdr_view(sdr), sdr)


class Grade(unittest.TestCase):
    def test_warmth_reaches_further(self):
        cold = [{'L': 140, 'sdL': 30, 'a': 132, 'b': 136, 'C': 14}] * 48
        warm = {'L': 140, 'sdL': 30, 'a': 134, 'b': 150, 'C': 24}
        p = sc.plan(cold, 0, 48, target=warm)
        self.assertGreater(p[0]['tb'] - 128 - p[0]['kC'] * (136 - 128), 11.5)      # the full 12 toward warm (was capped at 9)
        self.assertEqual(sc.MAX_AB_SHIFT, 12.0); self.assertNotEqual(sc.VERSION, 'lab-steady-target-2-bt709')


class Upload(v90.Base):
    def test_hdr_upload_makes_warm_refs(self):
        import cv2
        frames = warm_frames(self.t / 'wf'); hdr = to_hlg(frames, self.t / 'phone_hdr.mov')
        want = sc.mean_stats([look(p) for p in sorted(frames.glob('*.png'))[::12]])
        lid = self.s.add_character('Lena', pronoun='she')
        self.s.add_media(lid, hdr, attest_original=True)
        st = self.s.state(); refs = [st['refs'][r] for r in st['characters'][lid]['refs']]
        clip = next(r for r in refs if r['kind'] == 'ref_clip')
        got = look(self.s.input_dir / clip['input_name'])
        self.assertLess(abs(got['b'] - want['b']), 3.5, (got, want))           # the clip H3 gets is as warm as your video
        self.assertLess(abs(got['C'] - want['C']), 4, (got, want))
        stills = [r for r in refs if r.get('variant') == 'raw' and r['kind'] in ('face', 'upper', 'full')]
        self.assertTrue(stills)
        for r in stills:
            s = sc.lab_stats(cv2.imread(str(self.s.input_dir / r['input_name'])))
            self.assertGreater(s['b'], want['b'] - 6, (r['kind'], s, want))
        self.assertEqual(len([o for o in self.s.originals() if o['owner'] == lid]), 1)     # still one original video (the copy is not listed)
        o = next(o for o in self.s.originals() if o['owner'] == lid); self.assertTrue(o['file'].endswith('.mov'))


if __name__ == '__main__':
    unittest.main()
