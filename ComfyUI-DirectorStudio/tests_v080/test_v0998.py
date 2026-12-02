"""V0.9.98 🎞 motion context length for extensions: an extension take starts on the last 22 (default), 39 or 56 frames
of YOUR original video (pinned picture and sound, never denoised, cut off in the movie). More of your real motion carries
on into the new footage; the extra frames are generated on top, so the new part stays as long."""
import json, sys, unittest
from pathlib import Path
HERE = Path(__file__).resolve().parent; ROOT = HERE.parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(ROOT))
import test_studio_v090 as v90
import studio_v080 as sv
import studio_media_v080 as m
import comfy_graph_v0739 as cg
from studio_fixture import deliver_take


class MotionContext(v90.Base):
    def extend(self, text='she turns and walks away down the hallway'):
        o = next(x for x in self.s.originals() if x['owner'] == self.ids['Maya'])
        return self.s.extend(o['source_sha256'], text)

    def test_default_is_unchanged(self):
        self.s.setting(prompt_format='official')
        p = self.extend(); st = self.s.state()
        self.assertEqual(m.probe(self.s.input_dir / st['refs'][p['anchors'][0]]['input_name'])['frames'], 22)
        self.assertIsNone(p.get('anchor_frames') if p.get('anchor_frames') != 22 else None)
        self.assertEqual(p['frames'], 124); self.assertIn('Its first second is already given', p['prompt'])

    def test_longer_context(self):
        self.s.setting(prompt_format='official', extend_context=39)
        p = self.extend(); st = self.s.state()
        A = st['refs'][p['anchors'][0]]
        self.assertEqual(A['kind'], 'anchor_clip'); self.assertEqual(A['frames'], 39)
        self.assertEqual(m.probe(self.s.input_dir / A['input_name'])['frames'], 39)          # your real footage, 39 frames
        self.assertTrue(A['input_name'].endswith('_end39.mp4'))
        self.assertEqual(p['anchor_frames'], 39); self.assertEqual(p['frames'], 124 + 17)     # the new part stays as long
        self.assertIn('Its first 1.6 seconds are already given', p['prompt'])
        api = cg.to_api_prompt(json.loads((self.s.root / 'plans' / p['workflow_file']).read_text()))
        guide = [v for v in api.values() if v['class_type'] == 'MiniMaxH3AddGuide']; self.assertEqual(len(guide), 1)
        self.assertEqual(api[api[guide[0]['inputs']['image'][0]]['inputs']['video'][0]]['inputs']['file'], A['input_name'])
        deliver_take(self.s, p, 'Duo01_take.mp4'); self.s.sync(); self.s.analyze_pending()
        tl = self.s.timeline(); self.assertEqual(tl[1]['in'], 39)                              # the movie cuts all 39 off
        self.assertIn('pinned last 1.6 s', tl[1]['why'])
        # back to 22: its own (cached) 22-frame anchor, not the 39 one
        self.s.setting(extend_context=22); q = self.s.plan('again', mode='retake', target_shot=p['shot'])
        self.assertEqual(self.s.state()['refs'][q['anchors'][0]].get('frames', 22), 22)
        self.assertEqual(q['frames'], 124); self.assertIn('Its first second', q['prompt'])
        self.s.setting(extend_context=56); r = self.s.plan('again', mode='retake', target_shot=p['shot'])
        self.assertEqual(r['frames'], 124 + 34); self.assertIn('2.3 seconds', r['prompt'])
        self.assertEqual(m.probe(self.s.input_dir / self.s.state()['refs'][r['anchors'][0]]['input_name'])['frames'], 56)

    def test_bad_values_and_ui(self):
        for bad in (5, 30, 100):
            with self.assertRaisesRegex(sv.StudioError, 'EXTEND_CONTEXT'): self.s.setting(extend_context=bad)
        html = (ROOT / 'web' / 'index.html').read_text()
        self.assertIn('id="extendContext"', html); self.assertIn("setv('extend_context'", html)
        self.assertEqual(m.ANCHOR_CHOICES, (22, 39, 56))
        self.assertTrue(all((n - 5) % 17 == 0 for n in m.ANCHOR_CHOICES))            # H3's 17k+5 frame grid


if __name__ == '__main__':
    unittest.main()
