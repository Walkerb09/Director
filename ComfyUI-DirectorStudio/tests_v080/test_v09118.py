"""V0.9.118 🌐 outside videos for 🔁 Replace a person: their own confirmation (not AI-generated, yours to use, everyone agrees),
the same checks refuse generated files, faces always covered, never anyone's reference; and the room can be one of your places."""
import sys, shutil, unittest
from pathlib import Path
import numpy as np
HERE = Path(__file__).resolve().parent; ROOT = HERE.parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(ROOT))
import test_studio_v090 as v90  # noqa: E402
import test_v09114 as t114  # noqa: E402
import studio_v080 as sv  # noqa: E402
import studio_identity_v090 as idn  # noqa: E402


@unittest.skipUnless(idn.available() and (t114.ORIG / 'hallway_original_presenter_face.png').is_file(), 'needs the face models and test pictures')
class OutsideVideo(v90.Base):
    def setUp(self):
        super().setUp()
        A = t114._person('hallway_original_presenter_face.png', 420)
        self.v = Path(self.s.root) / 'from_somewhere.mp4'
        t114.make_video(self.v, lambda t: [(A, 0.5 + 0.03 * np.sin(3 * t), 0.4)], seconds=4.0)

    def test_added_with_its_own_confirmation(self):
        with self.assertRaisesRegex(sv.StudioError, 'CONFIRM_THE_OUTSIDE_VIDEO'): self.s.add_motion(self.v, name='clip', external=True)
        mid = self.s.add_motion(self.v, name='clip', attest=True, external=True)
        src = next(x for x in self.s.pose_sources() if x['id'] == 'mot:' + mid)
        self.assertTrue(src['external']); self.assertIn('🌐 outside video "clip"', src['label'])
        self.assertEqual(self.s.state()['motions'][mid]['provenance'], 'USER_ATTESTED_EXTERNAL_MOTION_ONLY')
        self.assertFalse([r for r in self.s.state()['refs'].values() if r.get('source_sha256') == src['sha256'] and r['kind'] in ('face', 'upper', 'full')],
                         'never anyone\'s reference')

    def test_a_generated_video_is_refused(self):
        p = self.s.plan('Maya waves.', people=['Maya'], mode='next'); out = v90.deliver_take(self.s, p, 'Duo01_take.mp4'); self.s.sync()
        cp = Path(self.s.root) / 'not_mine.mp4'; shutil.copy(out, cp)
        with self.assertRaisesRegex(sv.StudioError, 'REFUSED_FILE'): self.s.add_motion(cp, name='x', attest=True, external=True)

    def test_faces_always_covered_and_your_place(self):
        mid = self.s.add_motion(self.v, name='clip', attest=True, external=True)
        p = self.s.plan('Maya dances.', people=['Maya'], mode='next', pose={'source': f'clip,keep:mot:{mid}', 'start': 0})
        self.assertTrue(self.s.plan_record(self.s.state(), p['shot'], 1)['motion_clip']['faces_covered'], 'keep is ignored for an outside video')
        lid = self.s.add_location('Kitchen', description='a small kitchen')
        before = {L for L, x in self.s.state()['locations'].items() if x.get('frame_of')}
        r = self.s.replace_person(f'mot:{mid}', 'Maya', start=0, seconds=3.0, room=lid)
        q = self.s.plan_record(self.s.state(), r['shots'][0]['shot'], 1)
        self.assertEqual(q['location'], lid); self.assertTrue(q['motion_clip']['faces_covered'])
        self.assertEqual(before, {L for L, x in self.s.state()['locations'].items() if x.get('frame_of')}, 'no room picture made')
        self.assertIn('your place Kitchen', r['notes'][0]); self.assertIn('faces in the outside video are always covered', r['notes'][0])
        with self.assertRaisesRegex(sv.StudioError, 'REPLACE_ROOM_IS_THE_VIDEO_OR_ONE_OF_YOUR_PLACES'):
            self.s.replace_person(f'mot:{mid}', 'Maya', room='loc_nope')


class Wiring(unittest.TestCase):
    def test_route_and_page(self):
        self.assertIn("@routes.post('/director/api/p/{slug}/replace_person/video')", (ROOT / 'studio_replace_v09116.py').read_text())
        h = (ROOT / 'web' / 'index.html').read_text()
        for x in ('id="rpExtFile"', 'id="rpRoom"', "room:$('#rpRoom').value||'video'", '/replace_person/video'): self.assertIn(x, h)


if __name__ == '__main__':
    unittest.main()
