"""V0.9.68 ✂ split a clip and remove pieces (the middle, the end), ▶ playable previews of takes the browser can't play,
🩺 the machine check, quieter ☁ cloud backup."""
import json, subprocess, sys, tempfile, unittest, zipfile
from pathlib import Path
HERE = Path(__file__).resolve().parent; sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent))
import test_studio_v090 as v90
import studio_v080 as sv
import studio_preview_v0968 as pv


class Pieces(unittest.TestCase):
    def test_pieces_of(self):
        runs, view = sv.pieces_of(10, 110, [40, 70], [[40, 70]])
        self.assertEqual(runs, [[10, 40], [70, 110]])
        self.assertEqual([p['removed'] for p in view], [False, True, False])
        runs, _ = sv.pieces_of(10, 110, [40, 70], [])
        self.assertEqual(runs, [[10, 110]], 'splits alone change nothing: kept neighbours join')
        runs, _ = sv.pieces_of(10, 110, [40, 5, 200], [[40, 110]])
        self.assertEqual(runs, [[10, 40]], 'splits outside the clip are ignored; removing the end = an earlier end')

    def test_expand_keeps_jl_audio_on_the_outer_ends(self):
        c = {'in': 10, 'out': 110, 'a_in': 4, 'a_out': 116, 'pieces': [[10, 40], [70, 110]]}
        a, b = sv.expand_pieces([c])
        self.assertEqual((a['in'], a['out'], a.get('a_in'), a.get('a_out')), (10, 40, 4, None))
        self.assertEqual((b['in'], b['out'], b.get('a_in'), b.get('a_out')), (70, 110, None, 116))


class InTheStudio(v90.Base):
    def test_cut_out_the_middle_and_undo_it(self):
        self.shoot('The woman walks towards the camera')
        c = self.s.timeline()[0]; lo, hi = c['in'], c['out']
        mid_a, mid_b = lo + 30, lo + 60
        self.s.set_cuts(1, 1, [mid_a, mid_b], [[mid_a, mid_b]])
        c2 = self.s.timeline()[0]
        self.assertEqual(c2['pieces'], [[lo, mid_a], [mid_b, hi]])
        self.assertEqual((c2['in'], c2['out']), (lo, hi))
        self.assertIn('✂ your cuts (2 pieces)', c2['why'])
        self.assertEqual(self.s.summary()['movie_frames'], (hi - lo) - (mid_b - mid_a))
        dec = json.loads((self.s.root.parent / '_decisions' / f'{self.s.root.name}.json').read_text()) \
            if (self.s.root.parent / '_decisions' / f'{self.s.root.name}.json').is_file() else None
        self.assertEqual(self.s.undo(), 'CUTS_SET')
        self.assertNotIn('pieces', self.s.timeline()[0], 'Undo puts the whole clip back')
        self.assertIsNotNone(dec)

    def test_rules(self):
        self.shoot('The woman walks towards the camera')
        c = self.s.timeline()[0]; lo, hi = c['in'], c['out']
        with self.assertRaisesRegex(sv.StudioError, 'NOTHING_LEFT'): self.s.set_cuts(1, 1, [], [[lo, hi]])
        with self.assertRaisesRegex(sv.StudioError, 'PIECE_SHORTER_THAN_1_SECOND'): self.s.set_cuts(1, 1, [lo + 10, lo + 40], [[lo + 10, lo + 40]])
        with self.assertRaisesRegex(sv.StudioError, 'CUTS_OUT_OF_RANGE'): self.s.set_cuts(1, 1, [9999], [])
        self.s.set_cuts(1, 1, [hi - 30], [[hi - 30, hi]])                           # cutting off the end works like a trim
        self.assertEqual(self.s.timeline()[0]['out'], hi - 30)

    def test_render_and_export_use_the_pieces(self):
        self.shoot('The woman walks towards the camera')
        c = self.s.timeline()[0]; lo, hi = c['in'], c['out']
        self.s.set_cuts(1, 1, [lo + 30, lo + 60], [[lo + 30, lo + 60]])
        r = self.s.render()
        n = int(subprocess.run(['ffprobe', '-v', 'error', '-count_frames', '-select_streams', 'v:0', '-show_entries', 'stream=nb_read_frames',
                                '-of', 'csv=p=0', r['path']], capture_output=True, text=True).stdout.strip())
        self.assertEqual(n, (hi - lo) - 30)
        import studio_export_v090 as ex
        z = self.t / 'edit.zip'; res = ex.export_package(self.s, z)
        self.assertEqual(res['clips'], 2); self.assertEqual(res['frames'], (hi - lo) - 30)

    def test_cuts_travel_in_the_decisions_file(self):
        import studio_decisions_v0942 as dc
        self.shoot('The woman walks towards the camera')
        c = self.s.timeline()[0]; lo = c['in']
        self.s.set_cuts(1, 1, [lo + 30, lo + 60], [[lo + 30, lo + 60]])
        d = dc.project_decisions(self.s)
        row = d['shots'][0]['takes'][0]
        self.assertEqual(row['cuts']['removed'], [[lo + 30, lo + 60]])
        self.s.undo()
        rep = dc.merge(self.s, d, apply=True)
        self.assertTrue(any('✂' in x for x in rep['added']), rep)
        self.assertEqual(self.s.timeline()[0]['pieces'][1][0], lo + 60)


class Previews(unittest.TestCase):
    def test_10_bit_take_gets_an_8_bit_preview_and_stays_untouched(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d); src = d / 'take.mp4'
            subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'lavfi', '-i', 'testsrc=size=128x224:rate=24:duration=1', '-f', 'lavfi',
                            '-i', 'sine=frequency=440:duration=1', '-c:v', 'libx264', '-pix_fmt', 'yuv420p10le', '-c:a', 'aac', '-shortest', str(src)], check=True)
            before = src.read_bytes()
            self.assertFalse(pv.playable(src))
            out = pv.preview_for(src, d / 'prev', sha='ab' * 32)
            self.assertNotEqual(out, src); self.assertEqual(pv.probe(out), ('h264', 'yuv420p'))
            self.assertEqual(src.read_bytes(), before, 'the take is never changed')
            self.assertEqual(pv.preview_for(src, d / 'prev', sha='ab' * 32), out, 'made once, then reused')
            ok8 = d / 'ok.mp4'
            subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'lavfi', '-i', 'testsrc=size=128x224:rate=24:duration=1', '-c:v', 'libx264',
                            '-pix_fmt', 'yuv420p', str(ok8)], check=True)
            self.assertEqual(pv.preview_for(ok8, d / 'prev'), ok8, 'a take that plays is sent as it is')


if __name__ == '__main__':
    unittest.main()


class Machine(unittest.TestCase):
    def run_with(self, readings, busy=False, load={'tflops': 400.0}):
        import studio_machine_v0968 as mc
        it = iter(readings)
        orig = (mc.snapshot, mc._load, mc.time.sleep)
        last = [readings[-1]]
        def snap():
            try: last[0] = next(it)
            except StopIteration: pass
            return dict(last[0])
        mc.snapshot = snap; mc._load = lambda s, stop: load; mc.time.sleep = lambda x: None
        try: return mc.gpu_check(busy=busy, seconds=8)
        finally: mc.snapshot, mc._load, mc.time.sleep = orig

    def test_the_bad_machine_of_9_november_is_flagged(self):
        r = {'name': 'RTX PRO 6000', 'clocks.sm': 650.0, 'clocks.max.sm': 3090.0, 'power.draw': 600.0, 'power.limit': 600.0, 'temperature.gpu': 40.0, 'utilization.gpu': 100.0}
        out = self.run_with([r] * 12)
        self.assertEqual(len(out['warnings']), 1, out)
        self.assertIn('held back', out['warnings'][0]); self.assertIn('power reading or power delivery is off', out['warnings'][0])

    def test_a_healthy_machine_is_quiet(self):
        r = {'name': 'RTX PRO 6000', 'clocks.sm': 2400.0, 'clocks.max.sm': 3090.0, 'power.draw': 590.0, 'power.limit': 600.0, 'temperature.gpu': 74.0, 'utilization.gpu': 100.0}
        self.assertEqual(self.run_with([r] * 12)['warnings'], [])

    def test_during_a_take_nothing_extra_runs(self):
        import studio_machine_v0968 as mc
        r = {'name': 'x', 'clocks.sm': 2400.0, 'clocks.max.sm': 3090.0, 'power.draw': 590.0, 'power.limit': 600.0, 'temperature.gpu': 74.0, 'utilization.gpu': 99.0}
        called = []
        out = self.run_with([r] * 12, busy=True, load=None)
        self.assertEqual(out['mode'], 'during your take'); self.assertNotIn('tflops', out)

    def test_slow_disk(self):
        import studio_machine_v0968 as mc
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / 'm.bin'; f.write_bytes(b'\0' * (8 << 20))
            out = mc.disk_check(f, gb=0.0078125)
            self.assertIsNotNone(out['gbs'])
            orig = mc.SLOW_DISK_GBS; mc.SLOW_DISK_GBS = 10 ** 6
            try: self.assertIn('disk is slow', mc.disk_check(f, gb=0.0078125)['warnings'][0])
            finally: mc.SLOW_DISK_GBS = orig


class QuieterCloud(v90.Base):
    def test_the_repo_is_checked_once_an_hour_not_every_round(self):
        import os, test_v0966 as c66, studio_cloud_v0966 as cl
        os.environ['HF_TOKEN'] = 'hf_test'; self.addCleanup(os.environ.pop, 'HF_TOKEN', None)
        store = {}; calls = []; now = [1_800_000_000.0]
        class Hub(c66.FakeHub):
            def create_repo(self, *a, **k): calls.append('create'); return super().create_repo(*a, **k)
        projects = self.s.root.parent
        c = cl.Cloud(projects, make_backup=lambda slug, dest, takes: __import__('studio_backup_v090').make_backup(sv.Studio(projects / slug, self.t / 'ComfyUI'), dest, with_takes=takes),
                     api_factory=lambda t: Hub(store), clock=lambda: now[0])
        c.set_config(enabled=True)
        c.backup_round(); self.s.add_character('Extra', pronoun='they'); now[0] += 900; c.backup_round()
        self.assertEqual(calls.count('create'), 1)
        now[0] += 3700; self.s.add_character('Extra2', pronoun='they'); c.backup_round()
        self.assertEqual(calls.count('create'), 2, 'checked again after an hour')
