"""V0.9.72 🖼 the 📍 setter shows each person as their cut-out (from the photo a built frame would use) instead of a dot, sized
against the person in your picture. Only a preview: positions work exactly as before and nothing is put into any frame."""
import json, sys, unittest
from pathlib import Path
import cv2
HERE = Path(__file__).resolve().parent; sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent))
import test_v0971 as t71


class Cutouts(t71.InTheStudio):
    def test_each_person_gets_a_cutout_sized_against_the_picture(self):
        sf = self.picture('maya.png', left=200)
        st = self.s.state(); refs_before = set(st['refs'])
        c = self.s.dot_cutouts(st, ['Maya', 'Grandpa'], sf)
        self.assertEqual(set(c['people']), {'Maya', 'Grandpa'})
        for n, poses in c['people'].items():
            k = poses['upright']
            im = cv2.imread(str(self.s.root / 'renders' / k['file']), cv2.IMREAD_UNCHANGED)
            self.assertEqual(im.shape[2], 4, 'a cut-out with see-through background')
            self.assertGreater((im[..., 3] == 0).mean(), 0.05); self.assertEqual((im.shape[1], im.shape[0]), (k['w'], k['h']))
            self.assertLessEqual(max(im.shape[:2]), 420, 'small: it is only for the page')
            self.assertTrue(0 < k['fh'] < 0.6 and 0 < k['fy'] < 1, k)
        self.assertTrue(c.get('frame_file'), 'the picture as H3 gets it, so the spots mean the same')
        self.assertTrue(c.get('ref') and c['ref']['y'] > c['horizon'], c)
        made = {k: (self.s.root / 'renders' / k).stat().st_mtime_ns for k in (v['upright']['file'] for v in c['people'].values())}
        again = self.s.dot_cutouts(self.s.state(), ['Maya', 'Grandpa'], sf)
        self.assertEqual(again['people'], c['people'])
        self.assertEqual(made, {k: (self.s.root / 'renders' / k).stat().st_mtime_ns for k in made}, 'made once, then kept')
        new = set(self.s.state()['refs']) - refs_before
        self.assertFalse([r for r in new if 'cut' in r], 'no cut-out becomes a reference: nothing goes into any frame')

    def test_only_when_asked_and_without_a_picture(self):
        g = self.s.positions_guess([{'text': 'Maya waits.', 'people': ['Maya']}])[0]
        self.assertNotIn('cutouts', g)
        g = self.s.positions_guess([{'text': '', 'people': ['Maya', 'Grandpa'], 'cutouts': True}])[0]
        self.assertIn('Maya', g['cutouts']['people']); self.assertNotIn('frame_file', g['cutouts'])
        self.assertEqual(g['cutouts']['horizon_from'], 'default')
        self.assertEqual(self.s.dot_cutouts(self.s.state(), ['Nobody'])['people'], {})

    def test_the_page_draws_cutouts(self):
        page = (HERE.parent / 'web' / 'index.html').read_text()
        for bit in ('function cutout(n, r, ghost)', 'cutouts:true', "fileUrl('render',k.file)", 'background(url, pic)', 'grab={dx:0,dy:0}'):
            self.assertIn(bit, page)


if __name__ == '__main__':
    unittest.main()
