"""V0.9.47 🔒 stay in the opening frame: every shot inside the opening picture's view of the room."""
import sys, unittest
from pathlib import Path
HERE = Path(__file__).resolve().parent; sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent))
import test_studio_v090 as v90  # noqa: E402
sv = v90.sv

class StayInTheOpeningFrame(v90.Base):
    OUTLINE = v90.MakeAFilm.OUTLINE; SHOT2 = v90.MakeAFilm.SHOT2
    def opening(self, kind='full', who='Grandpa'):
        return next(x['id'] for x in self.s.start_frames() if x['owner'] == self.ids[who] and x['kind'] == kind)

    def test_the_plate_is_your_opening_picture_with_the_people_taken_out(self):
        sf = self.opening(); lid = self.s.frame_plate(sf); st = self.s.state()
        L = st['locations'][lid]; plate = [st['refs'][r] for r in L['refs']]
        self.assertTrue(L['name'].startswith('Opening frame: ')); self.assertEqual(L['frame_of'], st['refs'][sf]['sha256'])
        self.assertEqual(len(plate), 1); p = plate[0]
        self.assertEqual((p['kind'], p['variant'], p['source_sha256']), ('location', 'frame_plate', st['refs'][sf]['sha256']))
        self.assertTrue(p['provenance'].endswith('_PEOPLE_REMOVED')); self.assertGreater(p['people_removed'], 0.03)
        self.assertTrue((self.s.input_dir / p['input_name']).is_file())
        self.assertNotIn(p['id'], {x['id'] for x in self.s.start_frames()}, 'a processed copy is never offered as an opening picture')
        self.assertEqual(self.s.frame_plate(sf), lid, 'the same picture gives the same place again')
        with self.assertRaisesRegex(sv.StudioError, 'FILM_LOCK_NEEDS_AN_OPENING_PICTURE'): self.s.frame_plate(None)

    def test_the_film_asks_for_an_opening_picture_and_takes_one_angle_from_it(self):
        with self.assertRaisesRegex(sv.StudioError, 'FILM_LOCK_NEEDS_AN_OPENING_PICTURE'):
            self.s.film_request('Maya tells Grandpa she got in.', 20, lock_frame=True)
        r = self.s.film_request('Maya tells Grandpa she got in.', 20, opens_on=self.opening(), lock_frame=True)
        self.assertEqual((r['angle'], r['lock_frame']), ('wide', True)); self.assertIn('ONE CAMERA ANGLE', r['outline']['system'])
        r2 = self.s.film_request('Maya tells Grandpa she got in.', 20, opens_on=self.opening('upper'), lock_frame=True)
        self.assertEqual(r2['angle'], 'medium')

    def test_every_shot_sees_the_room_from_the_opening_picture_and_never_leaves_the_frame(self):
        f = v90.MakeAFilm.film(self); sf = self.opening()
        f['shots'][0]['start_frame'] = sf; f['lock_frame'] = True
        r = self.s.plan_film(f, count=3); self.assertIsNone(r['stopped'], r['stopped'])
        st = self.s.state(); lid = self.s.frame_plate(sf)
        ps = [self.s.plan_record(st, x['shot'], x['take']) for x in r['plans']]
        plate = st['locations'][lid]['refs'][0]
        for p in ps:
            self.assertEqual(p['location'], lid); self.assertEqual(p['refs'][0], plate, 'the room is the opening picture with nobody in it')
            self.assertTrue(p['spec'].get('frame_lock') and p['spec'].get('place_view'))
            self.assertIn('The camera never moves and the frame never changes', p['prompt'])
            self.assertIn('The camera stays static', p['text'])
        self.assertEqual(ps[0]['start_frame'], sf); self.assertIsNone(ps[1]['start_frame'])
        self.assertEqual({x['framing'] for x in r['film']['shots']}, {'wide'}); self.assertEqual(r['film']['angle'], 'wide')


class StayInTheOpeningFrameOfficial(StayInTheOpeningFrame):
    def setUp(self):
        super().setUp(); self.s.setting(prompt_format='official')


if __name__ == '__main__':
    unittest.main()


import studio_media_v080 as media  # noqa: E402
ROOT = HERE.parent

class MeasuredFraming(unittest.TestCase):
    """📐 how a still is framed, measured on real originals."""
    def test_real_photos(self):
        want = {'grandpa_original_full.png': 'wide', 'grandpa_original_upper.png': 'medium', 'grandpa_original_face.png': 'close_up',
                'hallway_original_opening_full.png': 'wide', 'hallway_original_presenter_face.png': 'close_up',
                'hallway_original_presenter_lowerbody_identity.png': 'medium'}
        for n, f in want.items():
            self.assertEqual(media.shot_framing(media.load_image(ROOT / 'originals' / n))['framing'], f, n)

class MatchTheOpeningPicture(v90.Base):
    def test_match_measures_the_opening_picture(self):
        sf = next(x['id'] for x in self.s.start_frames() if x['owner'] == self.ids['Grandpa'] and x['kind'] == 'face')
        self.assertEqual(self.s.picture_framing(sf)['framing'], 'close_up')
        r = self.s.film_request('Grandpa smiles.', 20, opens_on=sf, angle='match'); self.assertEqual(r['angle'], 'close_up', '🎥 V0.9.91 a close-up stays a close-up')
        with self.assertRaisesRegex(sv.StudioError, 'FILM_MATCH_NEEDS_AN_OPENING_PICTURE'): self.s.film_request('Grandpa smiles.', 20, angle='match')

class PositionsInTheSummary(v90.Base):
    def test_start_positions_are_in_h3s_summary_too(self):
        self.s.setting(prompt_format='official')
        pos = {'start': [{'who': 'Maya', 'x': 0.1, 'y': 0.8, 'posture': 'sitting', 'facing': 'camera'}]}
        p = self.s.plan('Maya reads a letter', people=['Maya'], positions=pos)
        summ = p['prompt'].split('summary:')[1].split('retention_analysis:')[0]
        self.assertIn('At the start, <Subject 2> (Maya) sits on the far left of the frame', summ)
        self.assertIn('sits on the far left of the frame', p['prompt'].split('detailed_description:')[1])
