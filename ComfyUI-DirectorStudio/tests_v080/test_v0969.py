"""V0.9.69 📐 picture-true positions: the picture a shot opens on is cropped to H3's frame around its people (not a blind
centre crop), read (who is where in it), told to H3, and held against your 📍 dots and the shot's text; every take is
measured against the positions asked."""
import json, sys, tempfile, unittest
from pathlib import Path
import cv2, numpy as np
HERE = Path(__file__).resolve().parent; sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent))
import test_studio_v090 as v90
import studio_v080 as sv
import studio_frame_v0969 as fr
import studio_media_v080 as m
import comfy_graph_v0739 as cg
ORIG = HERE.parent / 'originals'


def both(out, swap=False, left=520, right=90, gap=20):
    """A WIDE photo with Maya and Grandpa standing right of its middle: a blind centre crop to the frame cuts Grandpa's face
    off; the crop around the people keeps them both."""
    a = m.load_image(ORIG / 'hallway_original_presenter_face.png'); b = m.load_image(ORIG / 'grandpa_original_upper.png')
    Hh, CH = 450, 1400
    a = cv2.resize(a, (int(a.shape[1] * Hh / a.shape[0]), Hh)); b = cv2.resize(b, (int(b.shape[1] * Hh / b.shape[0]), Hh), interpolation=cv2.INTER_CUBIC)
    L, R = (b, a) if swap else (a, b)
    c = np.full((CH, left + L.shape[1] + gap + R.shape[1] + right, 3), 96, np.uint8)
    c[CH - Hh - 300:CH - 300, left:left + L.shape[1]] = L; c[CH - Hh - 300:CH - 300, left + L.shape[1] + gap:left + L.shape[1] + gap + R.shape[1]] = R
    cv2.imwrite(str(out), c); return out


class Pure(unittest.TestCase):
    def test_the_crop_keeps_the_people(self):
        r = fr.fit_rect(1766, 900, [[700, 288, 48, 70], [1000, 45, 72, 111]])
        x0, _, cw, ch = r['rect']; self.assertEqual((cw, ch), (514, 900)); self.assertEqual(r['outside'], [])
        self.assertTrue(x0 <= 700 and x0 + cw >= 1072, 'both faces are in the frame')
        blind = (1766 - 514) // 2                                           # the centre crop the node made
        r = fr.fit_rect(1766, 900, [[150, 288, 48, 70], [420, 45, 72, 111]])
        self.assertLess(r['rect'][0], 150); self.assertGreater(blind, 420 + 72, 'a centre crop had cut both of them out')
        r = fr.fit_rect(1766, 900, [[100, 288, 48, 70], [1500, 45, 72, 111]])     # too far apart for one 9:16 frame
        self.assertEqual(len(r['outside']), 1)
        self.assertTrue(fr.fit_rect(720, 1280, [])['as_is'], 'a 9:16 phone picture is used as it is')
        self.assertTrue(fr.fit_rect(768, 1344, [])['as_is'])
        r = fr.fit_rect(600, 1600, [[250, 900, 80, 100]])                    # taller than the frame: the crop follows the face
        self.assertTrue(r['rect'][1] <= 900 and r['rect'][1] + r['rect'][3] >= 1000)
        self.assertEqual(fr.fit_image(np.zeros((900, 1766, 3), np.uint8), [600, 0, 514, 900]).shape[:2], (1344, 768))

    def test_words(self):
        rows = [{'who': 'Grandpa', 'x': 0.75, 'y': 0.5}, {'who': 'Maya', 'x': 0.25, 'y': 0.9}]
        s = fr.bind_sentence(rows, lambda n: f'<S> ({n})')
        # 📐 V0.9.73 two people: by order and relation
        self.assertTrue(s.startswith('In that first frame, <S> (Maya) is the person on the left, in the foreground'), s)
        self.assertIn('<S> (Grandpa) is the person on the right, in the middle of the room.', s)

    def test_dots_against_the_picture(self):
        seen = [{'who': 'Maya', 'x': 0.25, 'y': 0.9}, {'who': 'Grandpa', 'x': 0.75, 'y': 0.9}]
        same = [{'who': 'Maya', 'x': 0.32, 'y': 0.8, 'posture': 'sitting', 'facing': 'other'}, {'who': 'Grandpa', 'x': 0.7, 'y': 0.85, 'posture': 'standing', 'facing': ''}]
        d = fr.differences(same, seen); self.assertEqual((d['moves'], d['crossing']), ([], False))
        sn = fr.snap(same, seen); self.assertEqual((sn[0]['x'], sn[0]['posture']), (0.25, 'sitting'))
        swapped = [{'who': 'Maya', 'x': 0.75, 'y': 0.9, 'posture': 'standing', 'facing': ''}, {'who': 'Grandpa', 'x': 0.25, 'y': 0.9, 'posture': 'standing', 'facing': ''}]
        d = fr.differences(swapped, seen); self.assertTrue(d['crossing']); self.assertEqual(len(d['moves']), 2)
        self.assertEqual(len(fr.text_side_clashes('Maya stands on the right while Grandpa watches.', seen)), 1)
        self.assertEqual(fr.text_side_clashes('Maya stands on the left. Grandpa is on the right.', seen), [])

    def test_a_take_is_judged(self):
        asked = [{'who': 'Maya', 'x': 0.25, 'y': 0.9, 'posture': 'standing', 'facing': ''}, {'who': 'Grandpa', 'x': 0.75, 'y': 0.9, 'posture': 'standing', 'facing': ''}]
        self.assertEqual(fr.judge(asked, {'Maya': {'x': 0.3, 'y': 0.85}, 'Grandpa': {'x': 0.7, 'y': 0.9}}, 'start'), [])
        w = fr.judge(asked, {'Maya': {'x': 0.7, 'y': 0.9}, 'Grandpa': {'x': 0.3, 'y': 0.9}}, 'end')
        self.assertEqual(len(w), 1); self.assertIn('swapped sides', w[0])
        w = fr.judge(asked, {'Maya': {'x': 0.6, 'y': 0.9}}, 'start'); self.assertIn('Maya is in the center of the frame (asked: on the left', w[0])
        w = fr.judge(asked, {'Maya': {'x': 0.25, 'y': 0.2}}, 'start'); self.assertIn('in the background (asked: in the foreground)', w[0])
        self.assertEqual(fr.judge(asked, {}, 'start'), [], 'nobody recognised: nothing is claimed')
        away = [{**asked[0], 'facing': 'away'}]
        self.assertEqual(fr.judge(away, {'Maya': {'x': 0.9, 'y': 0.9}}, 'start'), [])


class InTheStudio(v90.Base):
    def picture(self, **kw):
        d = Path(self.tmp.name); w = both(d / f"both_{len(kw)}_{kw.get('swap', 0)}.png", **kw)
        loc = next(iter(self.s.state()['locations']))
        ids = self.s.add_media(loc, w, attest_original=True); R = self.s.state()['refs']
        return next(r for r in ids if R[r].get('variant', 'raw') == 'raw')

    def test_a_wide_picture_is_fitted_read_and_told_to_h3(self):
        self.s.setting(prompt_format='official'); sf = self.picture()
        p = self.s.plan('Maya and Grandpa talk', people=['Maya', 'Grandpa'], start_frame=sf)
        R = self.s.state()['refs']; a = p['anchors'][0]
        self.assertEqual(p['start_frame'], sf, 'the shot still opens on YOUR picture')
        self.assertEqual((R[a]['variant'], R[a]['framed_of']), ('framed', sf)); self.assertIn('CROPPED_TO_THE_FRAME', R[a]['provenance'])
        im = cv2.imread(str(self.s.input_dir / R[a]['input_name'])); self.assertEqual(im.shape[:2], (fr.H, fr.W))
        lay = p['spec'].get('picture_layout') or []
        if len(lay) < 2: self.skipTest('identity models could not tell on this machine')
        self.assertEqual([r['who'] for r in lay], ['Maya', 'Grandpa'])
        self.assertRegex(p['prompt'], r'In that first frame, <Subject \d> \(Maya\) is the person on the left')
        self.assertRegex(p['prompt'], r'<Subject \d> \(Grandpa\) is the person on the right')
        self.assertTrue(any(x.startswith('📐 your opening picture is ') for x in p['ref_choice']), p['ref_choice'])
        self.assertEqual(p['start_pic'], R[a]['input_name'])
        api = cg.to_api_prompt(json.loads((self.s.root / 'plans' / p['workflow_file']).read_text()))
        gi = next(v for v in api.values() if v['class_type'] == 'MiniMaxH3AddGuide')['inputs']
        self.assertEqual(api[gi['image'][0]]['inputs']['image'], R[a]['input_name'], 'H3 is given the fitted frame')
        self.assertNotIn(a, [x['id'] for x in self.s.start_frames()], 'the fitted copy is not offered as a picture of its own')
        rt = self.s.plan('again', mode='retake', target_shot=p['shot']); self.assertEqual((rt['start_frame'], rt['anchors']), (sf, [a]))
        # the 📍 setter reads the same frame H3 gets
        g = self.s.positions_guess([{'text': 'Maya and Grandpa talk', 'people': ['Maya', 'Grandpa'], 'picture': sf}])[0]
        self.assertAlmostEqual(g['picture']['at']['Maya']['x'], lay[0]['x'], places=2)
        # off: the picture goes in as it is, as before
        q = self.s.plan('Maya and Grandpa talk', people=['Maya', 'Grandpa'], start_frame=sf, mode='next', _settings={'fit_pictures': False})
        self.assertEqual(q['anchors'], [sf]); self.assertNotIn('In that first frame', q['prompt'])

    def test_dots_and_text_are_held_against_the_picture(self):
        self.s.setting(prompt_format='official'); sf = self.picture()
        lay = self.s.plan('Maya and Grandpa talk', people=['Maya', 'Grandpa'], start_frame=sf)['spec'].get('picture_layout') or []
        if len(lay) < 2: self.skipTest('identity models could not tell on this machine')
        row = lambda who, x: {'who': who, 'x': x, 'y': 0.85, 'posture': 'standing', 'facing': 'other'}
        # dots that agree: the picture's exact spot, no lead-in
        p = self.s.plan('Maya and Grandpa talk', people=['Maya', 'Grandpa'], start_frame=sf, mode='next',
                        positions={'start': [row('Maya', min(0.4, lay[0]['x'] + 0.1)), row('Grandpa', max(0.6, lay[1]['x'] - 0.1))]})
        self.assertIsNone(p['spec'].get('lead_in')); self.assertEqual(p['spec']['positions']['start'][0]['x'], lay[0]['x'])
        self.assertTrue(any('agree with the opening picture' in x for x in p['ref_choice']))
        # dots on the other sides: frame 0 is the picture, so a lead-in is added and the crossing is called out
        p = self.s.plan('Maya and Grandpa talk', people=['Maya', 'Grandpa'], start_frame=sf, mode='next',
                        positions={'start': [row('Maya', 0.8), row('Grandpa', 0.2)]})
        self.assertEqual(p['spec'].get('lead_in'), 2.5); self.assertIn('After the first 2.5 seconds, ', p['prompt'])
        self.assertTrue(any('CROSS' in x for x in p['assumptions']), p['assumptions'])
        self.assertEqual(p['spec']['positions']['start'][0]['x'], 0.8, 'your dots stay yours')
        # a lead-in you set yourself is kept
        p = self.s.plan('Maya and Grandpa talk', people=['Maya', 'Grandpa'], start_frame=sf, mode='next', positions={'start': [row('Maya', 0.5), row('Grandpa', 0.9)]},
                        _extra={'lead_in': 1.0})
        self.assertEqual(p['spec'].get('lead_in'), 1.0)
        # the text against the picture
        p = self.s.plan('Maya stands on the right and Grandpa listens', people=['Maya', 'Grandpa'], start_frame=sf, mode='next')
        self.assertTrue(any('the text puts Maya on the right' in x for x in p['assumptions']), p['assumptions'])

    def test_every_take_is_measured_against_the_positions(self):
        p = self.shoot('Maya and Grandpa talk', people=['Maya', 'Grandpa'])
        st = self.s.state(); t = st['shots'][p['shot']]['takes'][0]
        a = json.loads((self.s.root / 'analysis' / t['analysis']['file']).read_text()) if isinstance(t.get('analysis'), dict) and t['analysis'].get('file') else None
        f = self.s.take_path(t)
        lo = 0
        seen = self.s._people_at(st, f, p['cast'], [lo + 4 * k for k in range(5)])
        if len(seen) < 2: self.skipTest('the two people are not both recognised in this take on this machine')
        row = lambda who, x: {'who': who, 'x': x, 'y': seen[who]['y'], 'posture': 'standing', 'facing': 'other'}
        good = self.shoot('they keep talking', people=['Maya', 'Grandpa'], positions={'start': [row('Maya', seen['Maya']['x']), row('Grandpa', seen['Grandpa']['x'])]})
        t2 = self.s.state()['shots'][good['shot']]['takes'][0]
        self.assertFalse([c for c in t2['analysis']['checks'] if c.startswith('POSITIONS')], t2['analysis']['checks'])
        bad = self.shoot('they keep talking', people=['Maya', 'Grandpa'], positions={'start': [row('Maya', seen['Grandpa']['x']), row('Grandpa', seen['Maya']['x'])]})
        t3 = self.s.state()['shots'][bad['shot']]['takes'][0]
        pc = [c for c in t3['analysis']['checks'] if c.startswith('POSITIONS: ')]
        self.assertTrue(pc and 'swapped sides' in pc[0], t3['analysis']['checks'])
        import studio_rank_v0911 as rk
        self.assertLess(rk.features({'frames': 124, 'checks': pc})['problems'], 0, 'a misplaced take ranks lower')
        self.s.setting(position_check=False)
        off = self.shoot('they keep talking', people=['Maya', 'Grandpa'], positions={'start': [row('Maya', seen['Grandpa']['x']), row('Grandpa', seen['Maya']['x'])]})
        self.assertFalse([c for c in self.s.state()['shots'][off['shot']]['takes'][0]['analysis']['checks'] if c.startswith('POSITIONS')])

    def test_sides_are_fixed_when_nothing_says_them(self):
        self.s.setting(prompt_format='official')
        p = self.s.plan('Maya and Grandpa laugh together', people=['Maya', 'Grandpa'])
        self.assertEqual(p['spec'].get('start_sides'), ['Maya', 'Grandpa'])
        self.assertRegex(p['prompt'], r'At the start, <Subject \d> \(Maya\) is on the left of the frame and <Subject \d> \(Grandpa\) is on the right of the frame\.')
        self.assertTrue(any("doesn't say who is on which side" in x for x in p['ref_choice']))
        again = self.s.plan('again', mode='retake', target_shot=p['shot']); self.assertEqual(again['spec'].get('start_sides'), ['Maya', 'Grandpa'])
        # what the shot says is kept: Grandpa on the left puts Maya on the right
        q = self.s.plan('Grandpa stands on the left and Maya listens', people=['Maya', 'Grandpa'], mode='revise', target_shot=p['shot'])
        self.assertEqual(q['spec'].get('start_sides'), ['Grandpa', 'Maya'])
        for text, why in (('Maya is on the left and Grandpa is on the right, talking', 'the text says both sides'),
                          ('Maya waits; Grandpa walks in and hugs her', 'someone comes in during the shot')):
            r = self.s.plan(text, people=['Maya', 'Grandpa'], mode='revise', target_shot=p['shot']); self.assertIsNone(r['spec'].get('start_sides'), why)
        row = lambda who, x: {'who': who, 'x': x, 'y': 0.8, 'posture': 'standing', 'facing': 'other'}
        r = self.s.plan('Maya and Grandpa laugh', people=['Maya', 'Grandpa'], mode='revise', target_shot=p['shot'], positions={'start': [row('Maya', 0.7), row('Grandpa', 0.3)]})
        self.assertIsNone(r['spec'].get('start_sides'), 'your dots decide')
        self.assertIsNone(self.s.plan('Maya smiles', people=['Maya'], mode='next')['spec'].get('start_sides'), 'one person: nothing to fix')
        off = self.s.plan('Maya and Grandpa laugh together', people=['Maya', 'Grandpa'], mode='revise', target_shot=p['shot'], _settings={'fix_sides': False})
        self.assertIsNone(off['spec'].get('start_sides'))


if __name__ == '__main__':
    unittest.main()
