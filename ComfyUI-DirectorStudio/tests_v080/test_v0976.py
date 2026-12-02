"""V0.9.76 📚 the place library: photos of places kept across projects (and in the cloud backup), each checked for how well H3
can work in it (empty, wide, sharp, evenly lit, level); real photos only (Clean Chain); used in a project as a place."""
import json, os, sys, unittest
from pathlib import Path
import cv2, numpy as np
HERE = Path(__file__).resolve().parent; sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent))
import test_studio_v090 as v90
import test_v0966 as t66
import studio_library_v0976 as lib
import studio_cloud_v0966 as cl
ORIG = HERE.parent / 'originals'


def room(w=1920, h=1080, *, tilt=0.0, dark=False, blur=False):
    """A plain synthetic room: floor, back wall, a door and wall edges (strong vertical lines to read the camera's level)."""
    im = np.zeros((h, w, 3), np.uint8); im[:] = (40, 44, 48) if dark else (150, 156, 164)
    rng = np.random.default_rng(1); im = np.clip(im.astype(int) + rng.integers(-18, 18, im.shape), 0, 255).astype(np.uint8)
    cv2.rectangle(im, (0, int(h * .66)), (w, h), (25, 30, 35) if dark else (92, 100, 110), -1)
    for x in (int(w * .2), int(w * .5), int(w * .8)): cv2.line(im, (x, int(h * .08)), (x, int(h * .66)), (20, 20, 20), 6)
    cv2.rectangle(im, (int(w * .3), int(h * .2)), (int(w * .42), int(h * .66)), (60, 80, 120), -1)
    if tilt: im = cv2.warpAffine(im, cv2.getRotationMatrix2D((w / 2, h / 2), tilt, 1.12), (w, h), borderMode=cv2.BORDER_REFLECT)
    if blur: im = cv2.GaussianBlur(im, (0, 0), 9)
    return im


class Check(unittest.TestCase):
    def test_a_good_room(self):
        c = lib.check(room(), faces=[])
        self.assertEqual(c['verdict'], 'good', c); self.assertIn('nobody in it', c['good']); self.assertIn('camera level', c['good'])
        self.assertIn('wide: room on both sides of the 9:16 frame', c['good'])

    def test_what_makes_a_place_photo_worse(self):
        self.assertTrue(any('people in it' in x or 'person in it' in x for x in lib.check(room(), faces=[{}])['issues']))
        self.assertTrue(any('tall (portrait)' in x for x in lib.check(room(900, 1600), faces=[])['issues']))
        self.assertTrue(any('blurry' in x or 'soft' in x for x in lib.check(room(blur=True), faces=[])['issues']))
        self.assertTrue(any('dark' in x for x in lib.check(room(dark=True), faces=[])['issues']))
        t = lib.check(room(tilt=7), faces=[]); self.assertTrue(any('tilted' in x for x in t['issues']), t)
        self.assertTrue(any('small' in x for x in lib.check(room(640, 400), faces=[])['issues']))
        self.assertEqual(lib.check(room(), faces=[{}, {}])['verdict'], 'ok', 'people in it costs a lot, but a fine room stays usable')

    def test_a_real_photo_with_a_person(self):
        import studio_media_v080 as m
        im = m.load_image(ORIG / 'hallway_original_opening_full.png'); f = m.faces(im)
        c = lib.check(im, f)
        if f: self.assertTrue(any('in it' in x for x in c['issues']))

    def test_links_must_be_https(self):
        for bad in ('http://x.org/a.jpg', 'ftp://x/a.jpg', 'file:///etc/passwd', 'https://'):
            with self.assertRaises(lib.LibraryError): lib.fetch(bad, '/tmp')


class LinksAndStarters(unittest.TestCase):
    def test_a_photo_page_gives_its_full_size_file(self):
        wp = ('<img src="https://pd.w.org/2025/03/99667dd307003eed4.31303515-1024x683.jpg">'
              '<a href="https://pd.w.org/2025/03/99667dd307003eed4.31303515.jpg" download>Download</a>')
        self.assertEqual(lib.photo_on_page(wp), 'https://pd.w.org/2025/03/99667dd307003eed4.31303515.jpg')
        wm = '<a href="https://upload.wikimedia.org/wikipedia/commons/a/a5/Empty_office.jpg">Original file</a>'
        self.assertEqual(lib.photo_on_page(wm), 'https://upload.wikimedia.org/wikipedia/commons/a/a5/Empty_office.jpg')
        og = '<meta property="og:image" content="https://example.org/full.jpg">'
        self.assertEqual(lib.photo_on_page(og), 'https://example.org/full.jpg'); self.assertIsNone(lib.photo_on_page('<p>no photo</p>'))

    def test_the_starter_set(self):
        import tempfile
        self.assertEqual(len(lib.STARTERS), 12); self.assertTrue(all(u.startswith('https://wordpress.org/photos/photo/') for _, u, _ in lib.STARTERS))
        with tempfile.TemporaryDirectory() as td:
            L = lib.Library(td); n = [0]
            def fake(url, d):
                n[0] += 1
                if 'b7' in url or n[0] == 5: raise lib.LibraryError('NOT_A_PHOTO_LINK')
                f = Path(d) / f'p{n[0]}.png'; cv2.imwrite(str(f), room(1920 + n[0], 1080)); return f
            r = lib.add_starters(L, td, fake)
            self.assertEqual((len(r['added']), len(r['failed']), r['skipped']), (11, 1, []))
            e = L.list()[0]; self.assertEqual(e['license'], lib.STARTER_LICENSE); self.assertTrue(e['source'].startswith('https://wordpress.org/photos/photo/'))
            self.assertTrue(e['author'])
            r2 = lib.add_starters(L, td, fake); self.assertEqual(len(r2['skipped']), 11, 'already there: not downloaded again')


class InTheLibrary(v90.Base):
    def setUp(self):
        super().setUp(); self.lib = lib.Library(self.s.root.parent)
        self.f = self.t / 'hall.png'; cv2.imwrite(str(self.f), room())

    def test_add_list_use_remove(self):
        with self.assertRaises(lib.LibraryError): self.lib.add(self.f, name='Hall')               # not confirmed as a real photo
        e = self.lib.add(self.f, name='Long hallway', attest=True, license='CC0', source='test')
        self.assertEqual((e['name'], e['license'], e['check']['verdict']), ('Long hallway', 'CC0', 'good'))
        self.assertTrue(self.lib.add(self.f, name='Again', attest=True).get('already'), 'the same photo once')
        self.assertEqual([x['id'] for x in self.lib.list()], [e['id']])
        before = set(self.s.state()['locations'])
        u = self.lib.use(self.s, e['id'], name='Hallway')
        new = set(self.s.state()['locations']) - before; self.assertEqual(len(new), 1); L = self.s.state()['locations'][new.pop()]
        self.assertEqual(L['name'], 'Hallway (2)', 'this project already has a Hallway: a free name'); self.assertIn('from your place library', L.get('description', ''))
        self.assertTrue(any(self.s.state()['refs'][r]['kind'] == 'location' for r in L['refs']))
        self.lib.use(self.s, e['id'], location=u['location'])                                  # another photo of the same place: fine
        with self.assertRaises(lib.LibraryError): self.lib.use(self.s, e['id'], location='loc_nope')
        self.lib.remove(e['id']); self.assertEqual(self.lib.list(), [])
        self.assertIn(u['location'], self.s.state()['locations'], 'a project keeps its copy')
        for bad in ('notes.txt',):
            (self.t / bad).write_text('x')
            with self.assertRaises(lib.LibraryError): self.lib.add(self.t / bad, name='x', attest=True)


class InTheCloud(t66.CloudBackup):
    def test_the_library_goes_up_once_and_comes_back(self):
        L = lib.Library(self.projects); f = self.t / 'hall.png'; cv2.imwrite(str(f), room())
        e = L.add(f, name='Hall', attest=True)
        self.c.set_config(enabled=True); self.c.backup_round()
        self.assertIn(f"library/places/{e['file']}", self.files()); self.assertIn('library/index.json', self.files())
        self.now[0] += 60; self.c.backup_round()
        self.assertEqual(sum('Place library' in m for h in self.hubs for m in h.commits), 1, 'unchanged: not sent again')
        fresh = self.t / 'fresh'; fresh.mkdir()
        c2 = cl.Cloud(fresh, make_backup=None, decisions_file=None, api_factory=lambda tok: t66.FakeHub(self.store), clock=lambda: self.now[0])
        c2.set_config(enabled=True, auto_restore=True)
        self.assertEqual(c2.restore_library(), 1)
        self.assertEqual([x['name'] for x in lib.Library(fresh).list()], ['Hall'])
        self.assertEqual(c2.restore_library(), 0, 'only onto an instance without a library')


if __name__ == '__main__':
    unittest.main()
