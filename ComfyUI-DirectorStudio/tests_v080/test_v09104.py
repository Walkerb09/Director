"""V0.9.104 📋 paste positions (one shot, or a whole film) and 🏠 frame facts (room notes) per place photo or opening picture;
the film planner uses both (the plan, the 📍 automatic positions and their checks)."""
import json, sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_studio_v090 as v90  # noqa: E402
Base, sv = v90.Base, v90.sv
PKG = Path(__file__).resolve().parents[1]
import studio_autoblock_v09100 as ab  # noqa: E402

DEEPSEEK_SHOT = {"shot_id": "s02", "start": [{"who": "Maya", "state": "in_frame", "region": "left", "depth": "mid", "facing": "camera"},
                                            {"who": "Grandpa", "state": "entering", "entry_side": "right", "opening_id": "door_1"}],
                 "end": [{"who": "Maya", "region": "centre", "depth": "foreground", "facing": "camera"}]}
CARD = {"frame_id": "hall", "camera": {"height": "eye"},
        "set": {"walls": [{"id": "w1", "side": "back", "depth": "far"}], "openings": [{"id": "door_1", "type": "door", "side": "right", "depth": "mid"}],
                "furniture": [{"id": "b", "what": "bench", "side": "left", "depth": "foreground"}]},
        "people": [{"id": "p1", "region": "left"}], "negative_space": ["centre", "bottom_right"]}


class PastePositions(unittest.TestCase):
    def test_the_directors_own_format(self):
        p = ab.from_paste('{"start": [{"who": "Maya", "x": 0.25, "y": 0.6, "posture": "sitting", "on": "the bench"}], "enters": [{"who": "Grandpa", "from": "left"}]}', ['Maya', 'Grandpa'])
        self.assertEqual(p['start'], [{'who': 'Maya', 'x': 0.25, 'y': 0.6, 'posture': 'sitting', 'facing': '', 'on': 'the bench'}])
        self.assertEqual(p['enters'], [{'who': 'Grandpa', 'from': 'left'}])

    def test_another_ais_coarse_places_and_a_whole_film(self):
        film = json.dumps({'shots': [dict(DEEPSEEK_SHOT, shot_id='s01'), dict(DEEPSEEK_SHOT, shot_id='s02', end=[])]})
        p = ab.from_paste('```json\n' + film + '\n```', ['Maya', 'Grandpa'], n=1)
        self.assertEqual((p['start'][0]['x'], p['start'][0]['y'], p['start'][0]['facing']), (0.3, 0.5, 'camera'))
        self.assertEqual(p['enters'], [{'who': 'Grandpa', 'from': 'right'}]); self.assertEqual((p['end'][0]['x'], p['end'][0]['y']), (0.5, 0.8))
        self.assertNotIn('end', ab.from_paste(film, ['Maya', 'Grandpa'], n=2))

    def test_what_is_wrong_is_said(self):
        with self.assertRaisesRegex(ValueError, 'PASTE_NAMES:.*p1'): ab.from_paste({'start': [{'id': 'p1', 'region': 'left'}]}, ['Maya'])
        with self.assertRaisesRegex(ValueError, 'PASTE_NOT_JSON'): ab.from_paste('Maya on the left', ['Maya'])
        with self.assertRaisesRegex(ValueError, 'PASTE_NO_SHOT_3'): ab.from_paste({'shots': [{'n': 1, 'start': []}]}, ['Maya'], n=3)
        with self.assertRaisesRegex(ValueError, 'PASTE_EMPTY'): ab.from_paste({'start': []}, ['Maya'])

    def test_a_frame_facts_card_from_another_ai(self):
        f = ab.read_set(CARD)
        self.assertEqual(f['openings'], [{'type': 'door', 'side': 'right', 'depth': 'middle'}])
        self.assertEqual(f['furniture'], [{'what': 'bench', 'side': 'left', 'depth': 'front'}])
        self.assertEqual((f['open'], f['camera']), ('center', {'height': 'eye'}))


class FrameFactsInTheStudio(Base):
    def setUp(self):
        super().setUp()
        rooms = self.s.rooms()
        self.place = next(r for r in rooms if r['kind'] == 'place')
        self.opening = next((r for r in rooms if r['kind'] == 'opening'), None)

    def test_yours_are_kept_and_never_replaced_by_qwens(self):
        self.assertIsNone(self.place['facts'])
        f = self.s.room_save(self.place['id'], json.dumps(CARD))
        self.assertEqual(f['by'], 'you')
        self.s.save_set_facts({self.place['id']: {'openings': [], 'furniture': []}})          # Qwen's look
        got = next(r for r in self.s.rooms() if r['id'] == self.place['id'])
        self.assertEqual((got['by'], got['facts']['openings'][0]['side']), ('you', 'right'))
        with self.assertRaisesRegex(sv.StudioError, 'ROOM_FACTS_NOT_READABLE'): self.s.room_save(self.place['id'], '{"walls": []}')
        with self.assertRaisesRegex(sv.StudioError, 'ROOM_FRAME_NOT_FOUND'): self.s.room_save('nope', json.dumps(CARD))
        self.s.room_save(self.place['id'], clear=True)
        self.assertIsNone(next(r for r in self.s.rooms() if r['id'] == self.place['id'])['facts'])

    def test_the_film_planner_uses_them(self):
        self.s.room_save(self.place['id'], json.dumps(CARD))
        req = self.s.film_request('Maya tells Grandpa she got into college.', 24)
        self.assertIn('THE ROOMS', req['outline']['user']); self.assertIn('a door on the right (halfway back)', req['outline']['user'])
        self.assertEqual(req['blocking']['sets'][self.place['place']]['openings'][0]['side'], 'right')
        if not self.opening: self.skipTest('no opening picture in the fixture')
        self.s.room_save(self.opening['id'], '{"openings": [], "furniture": [{"what": "sofa", "side": "center", "depth": "back"}]}')
        req = self.s.film_request('Maya tells Grandpa she got into college.', 24, opens_on=self.opening['id'], pin_all=True)
        self.assertEqual(req['blocking']['opening_room']['furniture'][0]['what'], 'sofa'); self.assertTrue(req['blocking']['opening_all'])
        self.assertIn("opening picture's room", req['outline']['user'])
        outline = {'title': 'T', 'shots': [{'framing': 'wide', 'people': ['Maya', 'Grandpa'], 'place': self.place['place'], 'beat': 'x', 'lines': []}]}
        r = ab.check_blocking(json.dumps({'shots': [{'n': 1, 'start': [{'who': 'Maya', 'side': 'left'}], 'enters': [{'who': 'Grandpa', 'from': 'back'}]}]}),
                              outline, sets=req['blocking']['sets'], opening_room=req['blocking']['opening_room'])
        self.assertEqual(r['positions'][1]['enters'][0]['from'], 'right', "the opening picture's room has no way in at the back")
        br = ab.block_request(outline, cast=[{'name': 'Maya'}, {'name': 'Grandpa'}], opening_room=req['blocking']['opening_room'], opening_all=True)
        self.assertIn("The OPENING PICTURE's room (every shot is in it)", br['user'])

    def test_pasting_positions_for_a_shot_and_a_film(self):
        p = self.s.paste_positions(json.dumps(DEEPSEEK_SHOT), ['Maya', 'Grandpa'])
        self.assertEqual(p['enters'][0]['who'], 'Grandpa')
        with self.assertRaisesRegex(sv.StudioError, 'PASTE_PICK_WHO'): self.s.paste_positions('{}', [])
        r = self.s.paste_film_positions(json.dumps({'shots': [dict(DEEPSEEK_SHOT, shot_id='s01'), {'n': 2, 'start': [{'who': 'Bob', 'region': 'left'}]}]}),
                                        [{'n': 1, 'people': ['Maya', 'Grandpa']}, {'n': 2, 'people': ['Maya']}, {'n': 3, 'people': ['Maya']}])
        self.assertEqual(list(r['positions']), ['1']); self.assertIn('Bob', r['errors']['2'])
        with self.assertRaisesRegex(sv.StudioError, 'PASTE_FILM_NEEDS_SHOTS'): self.s.paste_film_positions(json.dumps(DEEPSEEK_SHOT), [])

    def test_page_routes_and_worker(self):
        html = (PKG / 'web' / 'index.html').read_text()
        for x in ('📋 Paste positions (JSON)', '📋 Paste positions for the whole film', 'id="roomFrame"', '/rooms`', 'psRef.ps.shot('): self.assertIn(x, html)
        routes = (PKG / 'studio_routes_v080.py').read_text()
        for x in ("positions/paste')", "p/{slug}/rooms')"): self.assertIn(x, routes)
        w = (PKG / 'studio_film_worker_v0936.py').read_text(); self.assertEqual(w.count("opening_room=blk.get('opening_room')"), 2)


if __name__ == '__main__':
    unittest.main()
