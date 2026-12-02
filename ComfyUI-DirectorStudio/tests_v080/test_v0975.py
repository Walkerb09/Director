"""V0.9.75 🔭 zoomed-in opening pictures: when the opening picture shows people from the chest or shoulders up and the shot asks for
movement, the plan card says so and offers the two ways out that keep Clean Chain: the camera pulls back from your picture
(H3 makes the room while it generates), or the shot opens wider on a frame built from your empty place photo."""
import sys, unittest
from pathlib import Path
import cv2, numpy as np
HERE = Path(__file__).resolve().parent; sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent))
import test_v0971 as t71
import test_studio_v090 as v90
import studio_film_v0936 as fm

NAMES = ['Maya', 'Grandpa']


class Zoomed(v90.Base):
    picture = t71.InTheStudio.picture                                   # the V0.9.71 photo helper, without its tests

    def setUp(self):
        super().setUp(); self.s.setting(prompt_format='official')
        self.close = self.picture('maya_close.png', close=True, left=200)

    def empty_room(self):
        im = np.zeros((1080, 1920, 3), np.uint8); im[:] = (120, 128, 136)
        cv2.rectangle(im, (0, 700), (1920, 1080), (70, 80, 90), -1); cv2.rectangle(im, (300, 250), (620, 700), (40, 60, 90), -1)
        f = Path(self.tmp.name) / 'room.png'; cv2.imwrite(str(f), im)
        loc = next(iter(self.s.state()['locations'])); self.s.add_media(loc, f, attest_original=True); return loc

    def test_movement_from_a_zoomed_picture_is_pointed_out(self):
        p = self.s.plan('Maya smiles. Grandpa walks in from the right and hugs her.', people=NAMES, start_frame=self.close)
        z = p.get('zoomed')
        if z is None and not p['spec'].get('frame_fit'): self.skipTest('identity models could not find Maya on this machine')
        self.assertIn(z['tier'], ('close', 'chest')); self.assertTrue(any('Grandpa comes in' in w for w in z['why']), z)
        self.assertTrue(any(a.startswith('CHECK: 🔭 The opening picture is zoomed in') for a in p['assumptions']), p['assumptions'])
        self.assertEqual(z['pullback'], fm.CAMERA_MOVES['pullback']); self.assertEqual(z['start_frame'], self.close)
        self.assertNotIn('wide', z, 'no empty photo of the place: no built wide opening')
        self.assertIn('wide photo', z['wide_missing'])

    def test_pulling_back_settles_it(self):
        p = self.s.plan('Maya smiles. Grandpa walks in from the right and hugs her.', people=NAMES, start_frame=self.close)
        if not p.get('zoomed'): self.skipTest('identity models could not find Maya on this machine')
        q = self.s.plan(p['text'] + ' ' + p['zoomed']['pullback'], people=NAMES, start_frame=self.close, mode='retake', target_shot=p['shot'])
        self.assertIsNone(q.get('zoomed')); self.assertIn('pulls back', q['prompt']); self.assertEqual(q['shot'], p['shot'])

    def test_opening_wider_on_your_place_photo(self):
        loc = self.empty_room()
        p = self.s.plan('Maya walks to the window.', people=['Maya'], start_frame=self.close, background=loc)
        z = p.get('zoomed')
        if not z: self.skipTest('identity models could not find Maya on this machine')
        w = z.get('wide'); self.assertTrue(w, z); self.assertEqual(w['background'], loc)
        row = w['positions']['start'][0]; self.assertEqual((row['who'], row['y']), ('Maya', 0.72)); self.assertEqual(row['posture'], 'walking', 'from the words')
        R = self.s.state()['refs']
        self.assertNotEqual(R[self.close].get('input_name'), None)
        q = self.s.plan(p['text'], people=['Maya'], start_frame=None, background=w['background'], compose_start=True,
                        positions=w['positions'], mode='retake', target_shot=p['shot'])
        self.assertEqual(q['action'], 'PLANNED'); self.assertIsNone(q.get('zoomed'), 'the built frame is wide')
        self.assertEqual(self.s.state()['refs'][q['start_frame']].get('variant'), 'composed')

    def test_quiet_shots_and_wide_pictures_are_left_alone(self):
        p = self.s.plan('Maya smiles and says "hello".', people=['Maya'], start_frame=self.close)
        self.assertIsNone(p.get('zoomed'), 'a zoomed picture is fine for faces and talking')
        wide = self.picture('maya_wide.png', left=380)
        p = self.s.plan('Maya walks to the window.', people=['Maya'], start_frame=wide, mode='next')
        self.assertIsNone(p.get('zoomed'))
        self.s.setting(zoom_help=False)
        p = self.s.plan('Maya smiles. Grandpa walks in from the right.', people=NAMES, start_frame=self.close, mode='next')
        self.assertIsNone(p.get('zoomed'))

    def test_the_page_has_the_buttons(self):
        page = (HERE.parent / 'web' / 'index.html').read_text()
        for bit in ('function zoomBox(p)', '🔭 Pull back from the picture', "'🧩 Open wider on '+z.wide.place", 'compose_start:true, positions:z.wide.positions',
                    "mode:'retake', target_shot:p.shot", 'id="zoomHelp"'):
            self.assertIn(bit, page)


if __name__ == '__main__':
    unittest.main()
