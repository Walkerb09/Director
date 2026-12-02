"""V0.9.71 🚪 entrances and framing-true positions: someone who isn't in the frame when a shot starts is planned as coming in
(from your 📍 setting, the shot's words, or not being in the opening picture), from a side that is said or picked and kept,
at the size of whoever is there in a close frame; positions are worded for how tight the frame is; every take is checked."""
import sys, unittest
from pathlib import Path
import cv2, numpy as np
HERE = Path(__file__).resolve().parent; sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent))
import test_studio_v090 as v90
import studio_entrance_v0971 as ent
import studio_frame_v0969 as fr
import studio_positions_v0945 as pm
import studio_media_v080 as m
ORIG = HERE.parent / 'originals'
NAMES = ['Maya', 'Grandpa']
PRO = {'Maya': 'she', 'Grandpa': 'he'}
LAB = {'Maya': '<Subject 1> (Maya)', 'Grandpa': '<Subject 2> (Grandpa)'}


class Pure(unittest.TestCase):
    def test_who_comes_in_from_the_words(self):
        e = ent.from_text('Maya sits at the table, reading. Grandpa walks in from the right after 2 seconds and sets down a cup.', NAMES)
        self.assertEqual(e, [{'who': 'Grandpa', 'from': 'right', 'when': 'about 2 seconds into the shot'}])
        self.assertEqual(ent.from_text('Maya turns as Grandpa comes in through the door.', NAMES)[0]['from'], 'back')
        self.assertEqual(ent.from_text('Grandpa steps into the frame from frame left, halfway.', NAMES)[0], {'who': 'Grandpa', 'from': 'left', 'when': 'halfway through the shot'})
        self.assertEqual(ent.from_text('Maya enters.', NAMES)[0]['from'], None)
        for text in ('Grandpa returns to his chair. Maya laughs.', 'Maya says "Grandpa walks in every morning" and smiles.', 'Maya and Grandpa talk.'):
            self.assertEqual(ent.from_text(text, NAMES), [], text)

    def test_your_setting_in_the_positions(self):
        c = pm.clean({'start': [{'who': 'Maya', 'x': .5, 'y': .8}, {'who': 'Grandpa', 'x': .8, 'y': .8}], 'end': [{'who': 'Grandpa', 'x': .75, 'y': .8}],
                      'enters': [{'who': 'Grandpa', 'from': 'right'}]}, NAMES)
        self.assertEqual([r['who'] for r in c['start']], ['Maya'], 'someone who comes in has no start spot')
        self.assertEqual(c['enters'], [{'who': 'Grandpa', 'from': 'right'}]); self.assertEqual(c['end'][0]['who'], 'Grandpa')
        self.assertEqual(pm.clean({'enters': [{'who': 'Grandpa', 'from': 'auto'}]}, NAMES), {'enters': [{'who': 'Grandpa', 'from': None}]})
        self.assertIsNone(pm.clean({'enters': {'Grandpa': ''}}, NAMES), "'in the frame at the start' is no entrance")
        for bad in ({'enters': [{'who': 'Bob', 'from': 'left'}]}, {'enters': [{'who': 'Grandpa', 'from': 'up'}]}):
            with self.assertRaises(pm.PositionsError): pm.clean(bad, NAMES)
        q = pm.for_qwen(c); self.assertIn('Grandpa is NOT in the frame at the start', q); self.assertIn('At the start, Maya stands', q)
        self.assertIn('WHO COMES IN', pm.for_qwen({'enters': [{'who': 'Grandpa', 'from': 'back'}]}))

    def test_framing_and_squeezes(self):
        self.assertEqual([ent.tier(f) for f in (0.3, 0.15, 0.08, 0.04, 0.02)], ['close', 'chest', 'waist', 'knees', 'full'])
        self.assertEqual(ent.squeeze([0.15], 2), 'too_tight', 'two people seen from the chest up do not fit side by side in 9:16')
        self.assertEqual(ent.squeeze([0.11], 2), 'tight'); self.assertEqual(ent.squeeze([0.07], 2), 'roomy'); self.assertEqual(ent.squeeze([0.24], 1), 'tight')
        self.assertEqual(ent.framing([{'face': 0.16}])['tier'], 'chest')
        self.assertEqual(ent.framing([], None, 'close_up')['tier'], 'close'); self.assertIsNone(ent.framing([], None, 'new_angle'))
        self.assertIn('seen from the chest up', fr.where({'x': .5, 'y': .9, 'face': .15}))
        self.assertNotIn('seen from', fr.where({'x': .5, 'y': .9}), 'without a measured face, as before')
        two = [{'who': 'Maya', 'x': .3}, {'who': 'Grandpa', 'x': .7}]
        self.assertIn('shoulder to shoulder', ent.present_words(two, frame=ent.framing([{'face': .11}])))
        self.assertIn('a little behind', ent.present_words(two, frame=ent.framing([{'face': .2}])))
        self.assertEqual(ent.present_words(two, frame=ent.framing([{'face': .05}])), '', 'room enough: nothing to say')

    def test_the_side_is_picked_and_kept(self):
        self.assertEqual(ent.pick_side([{'who': 'Maya', 'x': .7}])[0], 'left')
        self.assertEqual(ent.pick_side([{'who': 'Maya', 'x': .3}])[0], 'right')
        self.assertEqual(ent.pick_side([{'who': 'Maya', 'x': .5}], {'left': .4, 'right': .05})[0], 'left', 'the picture has room on the left')
        r = ent.resolve([{'who': 'Grandpa', 'from': 'left'}], [{'who': 'Grandpa', 'from': 'right', 'when': 'halfway through the shot'}], [], NAMES)
        self.assertEqual((r[0]['from'], r[0]['how'], r[0]['when']), ('left', 'yours', 'halfway through the shot'), 'yours first, the text\'s timing kept')
        r = ent.resolve([], [], [{'who': 'Maya', 'x': .2}], NAMES, missing=['Grandpa'])
        self.assertEqual((r[0]['from'], r[0]['how'], r[0]['picked']), ('right', 'picture', True))

    def test_words_for_h3(self):
        pres = [{'who': 'Maya', 'x': .3, 'face': .1}]
        e = [{'who': 'Grandpa', 'from': 'right', 'when': None}]
        w = ent.words(e, pres, LAB.get, PRO.get, ent.framing(pres))
        self.assertIn('<Subject 2> (Grandpa) is not in the frame when the shot begins: he is off-screen, to the right of the frame.', w)
        self.assertIn('he walks into the frame from the right edge of the frame, while the camera stays where it is', w)
        self.assertIn('seen from the waist up, so he comes in just as close to the camera', w)
        self.assertIn('shifts a little toward the left to make room', w, 'tight: the person on screen makes room')
        w = ent.words(e, [{'who': 'Maya', 'x': .3, 'face': .2}], LAB.get, PRO.get, ent.framing([{'face': .2}]))
        self.assertIn('too tight for two people side by side', w); self.assertIn('a little behind her shoulder', w)
        w = ent.words(e, [{'who': 'Maya', 'x': .3}], LAB.get, PRO.get, None, end_set={'Grandpa'})
        self.assertNotIn('stops on', w, 'your end dot says where he stops')
        w = ent.words([{'who': 'Grandpa', 'from': 'back', 'when': None}], [{'who': 'Maya', 'x': .5}], LAB.get, PRO.get, None, lead=2.0)
        self.assertIn('After the first 2 seconds, he comes into view in the background', w)
        self.assertIn('nobody is in the frame yet', ent.words(e, [], LAB.get, PRO.get))

    def test_a_take_is_judged(self):
        e = [{'who': 'Grandpa', 'from': 'right'}]
        good = [(i, {'Maya': (.5, .9, .16)}) for i in range(4)] + [(i, {'Maya': (.4, .9, .16), 'Grandpa': (.78, .9, .15)}) for i in range(4, 9)]
        self.assertEqual(ent.judge(e, good, ['Maya'], close=True), [])
        early = [(i, {'Maya': (.5, .9, .16), 'Grandpa': (.7, .9, .15)}) for i in range(9)]
        self.assertIn('already in the frame', ent.judge(e, early, ['Maya'])[0])
        other = [(i, {'Maya': (.5, .9, .16)}) for i in range(4)] + [(i, {'Maya': (.6, .9, .16), 'Grandpa': (.2, .9, .07)}) for i in range(4, 9)]
        p = ent.judge(e, other, ['Maya'], close=True)
        self.assertTrue(any('came in on the left' in x for x in p)); self.assertTrue(any('much smaller than Maya' in x for x in p))
        self.assertFalse(any('smaller' in x for x in ent.judge(e, other, ['Maya'], close=False)), 'size only matters in a close frame')
        self.assertIn('never clearly comes into the frame', ent.judge(e, [(i, {'Maya': (.5, .9, .1)}) for i in range(9)], ['Maya'])[0])

    def test_a_wide_picture_leaves_room_on_the_entry_side(self):
        face = [[900, 300, 120, 150]]
        plain = fr.fit_rect(1920, 1080, face)
        for side in ('left', 'right'):
            r = fr.fit_rect(1920, 1080, face, room=side)
            self.assertGreaterEqual(r['free'][side], 0.3, side); self.assertEqual((r['outside'], r['bodies_cut']), ([], []))
            self.assertGreater(r['free'][side], plain['free'][side])
        edge = fr.fit_rect(1920, 1080, [[1650, 300, 120, 150]], room='right')
        self.assertEqual(edge['outside'], [], 'keeping the person whole comes first')
        self.assertTrue(fr.fit_rect(768, 1344, face)['free'], 'a picture used as it is says its free space too')


def maya_alone(out, left=380, close=False):
    """A wide photo of Maya alone (Grandpa isn't in it): close = her face fills much of the height."""
    a = m.load_image(ORIG / 'hallway_original_presenter_face.png')
    Hh = 900 if close else 450; CH = 1000 if close else 1400
    a = cv2.resize(a, (int(a.shape[1] * Hh / a.shape[0]), Hh))
    c = np.full((CH, left + a.shape[1] + 900, 3), 96, np.uint8)
    top = CH - Hh - (50 if close else 300)
    c[top:top + Hh, left:left + a.shape[1]] = a
    cv2.imwrite(str(out), c); return out


class InTheStudio(v90.Base):
    def picture(self, name, **kw):
        w = maya_alone(Path(self.tmp.name) / name, **kw)
        loc = next(iter(self.s.state()['locations']))
        ids = self.s.add_media(loc, w, attest_original=True); R = self.s.state()['refs']
        return next(r for r in ids if R[r].get('variant', 'raw') == 'raw')

    def test_someone_not_in_the_opening_picture_comes_in(self):
        self.s.setting(prompt_format='official'); sf = self.picture('maya.png')
        p = self.s.plan('Maya reads by the window. Grandpa walks in and sits beside her.', people=NAMES, start_frame=sf)
        ents = p['spec'].get('entrances') or []
        self.assertEqual([e['who'] for e in ents], ['Grandpa'], p['ref_choice'])
        self.assertIn('(Grandpa) is not in the frame when the shot begins', p['prompt'])
        self.assertIn('walks into the frame from the ' + ents[0]['from'] + ' edge of the frame', p['prompt']) if ents[0]['from'] != 'back' else None
        self.assertNotIn('is not in the first frame: he comes into the frame during the shot', p['prompt'], 'the old vague line is not repeated')
        self.assertTrue(any(x.startswith('🚪 Grandpa') for x in p['ref_choice']), p['ref_choice'])
        lay = p['spec'].get('picture_layout') or []
        if lay:                                              # the crop left room on his side
            R = self.s.state()['refs']; a = p['anchors'][0]
            fit = self.s._fit_info(self.s.state(), R[a].get('framed_of') or a, room=ents[0]['from'] if ents[0]['from'] in ('left', 'right') else 'either')
            self.assertGreaterEqual(fit['free'][ents[0]['from']] if ents[0]['from'] in ('left', 'right') else max(fit['free'].values()), 0.2)
            self.assertIsNone(p['spec'].get('start_sides'))
        again = self.s.plan('again', mode='retake', target_shot=p['shot'])
        self.assertEqual([(e['who'], e['from']) for e in again['spec']['entrances']], [(e['who'], e['from']) for e in ents], 'every take the same')
        off = self.s.plan('Maya reads by the window. Grandpa walks in and sits beside her.', people=NAMES, start_frame=sf, mode='next', _settings={'entrances': False})
        self.assertIsNone(off['spec'].get('entrances')); self.assertNotIn('is not in the frame when the shot begins', off['prompt'])

    def test_a_close_opening_picture_is_a_squeeze(self):
        self.s.setting(prompt_format='official'); sf = self.picture('maya_close.png', close=True, left=200)
        p = self.s.plan('Maya smiles. Grandpa leans in from the right.', people=NAMES, start_frame=sf)
        f = p['spec'].get('frame_fit')
        if not f: self.skipTest('identity models could not find Maya on this machine')
        self.assertIn(f['tier'], ('close', 'chest'))
        self.assertTrue(any('squeeze' in x for x in p['assumptions']), p['assumptions'])
        self.assertIn('as large in the frame as her', p['prompt'])

    def test_the_words_and_your_setting_without_a_picture(self):
        self.s.setting(prompt_format='official')
        p = self.s.plan('Maya waits by the door. Grandpa comes in from the left.', people=NAMES)
        e = p['spec']['entrances']; self.assertEqual((e[0]['who'], e[0]['from'], e[0]['how']), ('Grandpa', 'left', 'text'))
        self.assertIsNone(p['spec'].get('start_sides'), 'sides are not fixed when someone comes in')
        self.assertIn('from the left edge of the frame', p['prompt'])
        row = {'who': 'Maya', 'x': 0.5, 'y': 0.8, 'posture': 'standing', 'facing': 'camera'}
        q = self.s.plan('Maya and Grandpa share a joke', people=NAMES, mode='next',
                        positions={'start': [row, {**row, 'who': 'Grandpa', 'x': .8}], 'enters': [{'who': 'Grandpa', 'from': 'back'}]})
        self.assertEqual([r['who'] for r in q['spec']['positions']['start']], ['Maya'])
        self.assertEqual((q['spec']['entrances'][0]['from'], q['spec']['entrances'][0]['how']), ('back', 'yours'))
        self.assertIn('comes into view in the background', q['prompt']); self.assertNotIn('Grandpa) stands', q['prompt'])
        g = self.s.positions_guess([{'text': 'Maya waits. Grandpa walks in.', 'people': NAMES}])[0]
        self.assertEqual(g['positions']['enters'], [{'who': 'Grandpa', 'from': 'auto'}])
        self.assertEqual([r['who'] for r in g['positions']['start']], ['Maya']); self.assertNotIn('Grandpa', g['vague'])

    def test_a_take_is_checked_for_the_entrance(self):
        self.s.setting(prompt_format='official')
        p = self.s.plan('Maya waits by the door. Grandpa comes in from the right.', people=NAMES)
        st = self.s.state(); a = {'segments': [{'frames': [0, 124]}]}
        self.s._track = lambda st, path, cast, frames: [(i, {'Maya': (.5, .9, .1), 'Grandpa': (.2, .9, .1)}) for i in frames]
        probs, got = self.s.take_positions(st, p, 'x.mp4', a)
        self.assertTrue(any('already in the frame' in x for x in probs), probs)
        self.s._track = lambda st, path, cast, frames: [(i, {'Maya': (.5, .9, .1), **({'Grandpa': (.8, .9, .1)} if k > 4 else {})}) for k, i in enumerate(frames)]
        self.assertEqual(self.s.take_positions(st, p, 'x.mp4', a)[0], [])
        inferred = {**p, 'spec': {**p['spec'], 'entrances': [{**e, 'how': 'picture'} for e in p['spec']['entrances']]}}
        self.s._track = lambda st, path, cast, frames: [(i, {'Maya': (.5, .9, .1), 'Grandpa': (.2, .9, .1)}) for i in frames]
        self.assertEqual(self.s.take_positions(st, inferred, 'x.mp4', a)[0], [], 'only missing from the picture: worded, but not held against the take')
        self.s.setting(position_check=False)
        self.assertEqual(self.s.take_positions(self.s.state(), p, 'x.mp4', a)[0], [])


if __name__ == '__main__':
    unittest.main()
