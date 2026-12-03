"""V0.9.111 your trim wins: frames the Director set aside (it found a jump in the take) can be trimmed back in, the trim
check goes by the take's real length, and a refused trim says why."""
import sys, json, unittest
from pathlib import Path
HERE = Path(__file__).resolve().parent; ROOT = HERE.parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(ROOT))
import test_studio_v090 as v90  # noqa: E402
import studio_v080 as sv  # noqa: E402


class TrimBackIn(v90.Base):
    def take(self):
        p = self.s.plan('Maya waves', people=['Maya']); v90.deliver_take(self.s, p, 'Duo01_take.mp4'); self.s.sync(); self.s.analyze_pending()
        t = self.s._take(self.s.state(), p['shot'], 1)
        af = self.s.root / 'analysis' / t['analysis_file']; a = json.loads(af.read_text())
        return p['shot'], t, af, a

    def jump_at(self, af, a, f):
        n = a['frames']; segs = a['segments']
        seg = dict(segs[0]); seg2 = dict(segs[0])
        seg['frames'] = [0, f]; seg2['frames'] = [f, n]
        a['segments'] = [seg, seg2]; af.write_text(json.dumps(a))

    def test_frames_set_aside_can_be_trimmed_back_in(self):
        shot, t, af, a = self.take(); n = a['frames']
        self.jump_at(af, a, 30)                                              # the Director keeps only F30 onwards
        c = self.s.timeline()[0]; self.assertGreaterEqual(c['in'], 30, 'the auto cut stays inside the clean part')
        self.s.set_trim(shot, 1, 5, n - 10)
        c = self.s.timeline()[0]
        self.assertEqual((c['in'], c['out'], c['basis']), (5, n - 10, 'HUMAN'))
        self.assertIn('includes a jump the Director found at F30', c['why'])

    def test_the_real_length_and_past_the_end(self):
        shot, t, af, a = self.take(); n = a['frames']
        from unittest import mock
        real = sv.Studio._take
        def fewer(s, st, sh, tk):                                            # the file header counted fewer frames
            x = dict(real(s, st, sh, tk)); x['frames'] = n - 20; return x
        with mock.patch.object(sv.Studio, '_take', fewer):
            self.s.set_trim(shot, 1, 0, n)                                   # was TRIM_OUT_OF_RANGE
        self.assertEqual(self.s.timeline()[0]['out'], n)
        self.s.set_trim(shot, 1, 10, n + 500)                                # past the end = the end
        self.assertEqual((self.s.timeline()[0]['in'], self.s.timeline()[0]['out']), (10, n))

    def test_a_refusal_says_why(self):
        shot, t, af, a = self.take()
        with self.assertRaisesRegex(sv.StudioError, r'TRIM_OUT_OF_RANGE: the start F80 is not before the end F60 \(the take has frames 0–\d+\)'):
            self.s.set_trim(shot, 1, 80, 60)
        with self.assertRaisesRegex(sv.StudioError, 'TRIM_AT_LEAST_1_SECOND'):
            self.s.set_trim(shot, 1, 40, 50)


class Page(unittest.TestCase):
    def test_end_here_reaches_the_last_frame(self):
        self.assertIn("trim(span[0], f>=total-1? total : f)", (ROOT / 'web' / 'index.html').read_text())


if __name__ == '__main__':
    unittest.main()
