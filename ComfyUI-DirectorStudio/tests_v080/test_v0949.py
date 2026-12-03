"""V0.9.49 lower bodies in the references: the photo's type is measured from how much of the body shows (not the face size
alone), someone lying down is recognised as that pose (not a turned photo, not a face photo), the cut-out is cropped head to
toe, a full-body reference with the feet out of the frame is flagged, and a lying-down photo goes to a shot where you set them lying."""
import json, os, sys, tempfile, unittest
from pathlib import Path
import cv2, numpy as np
HERE = Path(__file__).resolve().parent; sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent))
import studio_media_v080 as m
ORIG = HERE.parent / 'originals'


def lying_photo(path):
    """Grandpa's full-body original turned on its side on a wider, bed-coloured canvas: a person lying down."""
    g = m.load_image(ORIG / 'grandpa_original_full.png'); r = cv2.rotate(g, cv2.ROTATE_90_CLOCKWISE)
    H, W = r.shape[:2]; can = np.full((int(H * 1.5), int(W * 1.15), 3), (170, 190, 205), np.uint8)
    can[int(H * 0.25):int(H * 0.25) + H, int(W * 0.07):int(W * 0.07) + W] = r
    cv2.imwrite(str(path), can); return path


class Measured(unittest.TestCase):
    def test_type_from_how_much_body_shows(self):
        for f, want in (('grandpa_original_face.png', 'face'), ('grandpa_original_upper.png', 'upper'),
                        ('grandpa_original_full.png', 'full'), ('hallway_original_opening_full.png', 'full'),
                        ('hallway_original_presenter_face.png', 'upper')):
            im = m.load_image(ORIG / f); s = m.body_shape(im, m.faces(im)[0])
            self.assertEqual((s['kind'], s['pose']), (want, 'upright'), f)

    def test_someone_lying_down_is_a_full_body_photo_in_that_pose(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaisesRegex(ValueError, 'LYING_OR_SIDEWAYS'):        # lying down, or a sideways photo? only you know: asked
                m.person_refs_from_image(lying_photo(Path(d) / 'lying.png'), d, 'ly')
            outs = m.person_refs_from_image(lying_photo(Path(d) / 'lying.png'), d, 'ly', orient='lying')
            self.assertEqual({(o['kind'], o.get('pose')) for o in outs}, {('full', 'lying')})
            raw = next(o for o in outs if o['variant'] == 'raw')
            im = cv2.imread(raw['path']); self.assertGreater(im.shape[1], im.shape[0])     # kept as it is, not turned upright

    def test_lying_on_a_bed_the_cut_out_takes_as_part_of_them(self):
        g = m.load_image(ORIG / 'grandpa_original_full.png'); r = cv2.rotate(g, cv2.ROTATE_90_CLOCKWISE); H, W = r.shape[:2]
        can = np.full((int(H * 2.2), int(W * 1.3), 3), (60, 70, 80), np.uint8); y0, x0 = int(H * 0.6), int(W * 0.05)
        can[y0 - 20:y0 + H + 30, x0 - 10:x0 + W + 25] = (235, 235, 240); can[y0:y0 + H, x0:x0 + W] = r      # a bright bed under him
        s = m.body_shape(can, m.faces(can)[0]); self.assertEqual((s['kind'], s['pose']), ('full', 'lying'))

    def test_the_cut_out_is_cropped_head_to_toe(self):
        with tempfile.TemporaryDirectory() as d:
            outs = m.person_refs_from_image(ORIG / 'hallway_original_opening_full.png', d, 'h', kind='full')
            clean = next(o for o in outs if o['variant'] == 'clean'); raw = next(o for o in outs if o['variant'] == 'raw')
            c, r = cv2.imread(clean['path']), cv2.imread(raw['path'])
            self.assertEqual(r.shape[:2], (1280, 720))                   # your original whole (its background is still used)
            self.assertLess(c.shape[0] * c.shape[1], 0.6 * r.shape[0] * r.shape[1])
            self.assertTrue(clean['feet_in'])
            g = cv2.cvtColor(c, cv2.COLOR_BGR2GRAY); self.assertLess(abs(int(g[2, 2]) - 128), 8)   # still on grey

    def test_feet_out_of_the_frame_are_noticed(self):
        with tempfile.TemporaryDirectory() as d:
            outs = m.person_refs_from_image(ORIG / 'grandpa_original_full.png', d, 'g', kind='full')
            self.assertFalse(next(o for o in outs if o['variant'] == 'clean')['feet_in'])

    def test_the_video_full_body_frame_shows_the_feet(self):
        a = m.load_image(ORIG / 'hallway_original_opening_full.png')
        cut = a[:900]                                                    # the same person, feet out of the frame (and a smaller face)
        cut = cv2.resize(cut, (int(cut.shape[1] * 0.8), int(cut.shape[0] * 0.8)))
        fa, fc = m.faces(a)[0], m.faces(cut)[0]
        ranked = [{'im': a, 'face': fa, 'size': fa['h'] + 0.5}, {'im': cut, 'face': fc, 'size': fc['h']}, {'im': cut, 'face': fc, 'size': fc['h'] + 0.01}]
        self.assertIs(m.full_frame(ranked)['im'], a)


    def test_a_video_of_someone_lying_down_gives_a_lying_full_body_and_no_waist_up_crop(self):
        with tempfile.TemporaryDirectory() as d:
            im = cv2.imread(str(lying_photo(Path(d) / 'l.png')))
            frames = [(i * 0.5, im.copy()) for i in range(6)]
            outs, _ = m.person_refs_from_frames(frames, d, 'v', max_faces=1)
            body = {(o['kind'], o.get('pose')) for o in outs if o['kind'] != 'face'}
            self.assertEqual(body, {('full', 'lying')})


import test_studio_v090 as v90  # noqa: E402

class InTheStudio(v90.Base):
    OUTLINE = v90.MakeAFilm.OUTLINE; SHOT2 = v90.MakeAFilm.SHOT2
    def test_a_lying_down_photo_goes_to_a_shot_where_you_set_them_lying(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaisesRegex(v90.sv.StudioError, 'LYING_OR_SIDEWAYS'):
                self.s.add_media(self.ids['Grandpa'], lying_photo(Path(d) / 'grandpa_on_the_bed.png'), attest_original=True)
            ids = self.s.add_media(self.ids['Grandpa'], lying_photo(Path(d) / 'grandpa_on_the_bed.png'), attest_original=True, kind='lying')
        st = self.s.state(); self.assertTrue(all(st['refs'][r].get('pose') == 'lying' and st['refs'][r]['kind'] == 'full' for r in ids))
        p = self.s.plan('Grandpa rests', people=['Grandpa'], positions={'start': [{'who': 'Grandpa', 'posture': 'lying_back', 'on': 'the bed'}]})
        chosen = [r for r in p['refs'] if r in ids]; self.assertEqual(len(chosen), 1)
        self.assertTrue(any('lying down (the same pose you set)' in w for w in p['ref_choice']))
        q = self.s.plan('Grandpa sits', people=['Grandpa'], mode='next', positions={'start': [{'who': 'Grandpa', 'posture': 'sitting'}]})
        self.assertFalse([r for r in q['refs'] if r in ids])              # lying is not sitting

    def test_adding_a_full_body_photo_without_the_feet_warns(self):
        self.s.add_media(self.ids['Grandpa'], ORIG / 'grandpa_original_full.png', attest_original=True, kind='full', replace=False)
        self.assertTrue(any('feet out of the frame' in w for w in self.s.last_warnings), self.s.last_warnings)


class FromTheText(unittest.TestCase):
    """📍 V0.9.49 the setter starts from what the shot's own text says."""
    def test_posture_place_side_distance_and_facing(self):
        import studio_positions_v0945 as pm
        g = pm.from_text('Maya lies on her stomach on the bed on the left, facing the camera. Grandpa sits in the armchair in the background.', ['Maya', 'Grandpa'])
        m, gp = g['start']
        self.assertEqual((m['posture'], m['on'], m['x'] < 0.4, m['facing']), ('lying_front', 'on the bed', True, 'camera'))
        self.assertEqual((gp['posture'], gp['on'], gp['y'] < 0.4, gp['x'] > 0.6), ('sitting', 'in the armchair', True, True))
        self.assertEqual(g['vague'], [])
        self.assertEqual(pm.clean(g, ['Maya', 'Grandpa'])['start'][0]['posture'], 'lying_front')       # usable as set positions

    def test_each_person_is_read_from_their_own_words(self):
        import studio_positions_v0945 as pm
        g = pm.from_text('Maya stands on the right by the window, her back to the camera, and Grandpa kneels near the camera facing Maya.', ['Maya', 'Grandpa'])
        m, gp = g['start']
        self.assertEqual((m['posture'], m['x'] > 0.6, m['facing'], m['on']), ('standing', True, 'away', 'by the window'))
        self.assertEqual((gp['posture'], gp['x'] < 0.4, gp['y'] > 0.75, gp['facing']), ('kneeling', True, True, 'other'))

    def test_vague_text_is_flagged(self):
        import studio_positions_v0945 as pm
        g = pm.from_text('Grandpa reads a letter.', ['Grandpa'])
        self.assertEqual(g['vague'], ['Grandpa']); self.assertEqual(g['known']['Grandpa'], [])
        self.assertEqual(pm.from_text('The quote "Maya sits on the left" is on the wall. Maya walks in.', ['Maya'])['start'][0]['posture'], 'walking')


import test_studio_v090 as v90  # noqa: E402

class Checked(v90.Base):
    OUTLINE = v90.MakeAFilm.OUTLINE; SHOT2 = v90.MakeAFilm.SHOT2
    def test_guess_route_and_clashes(self):
        r = self.s.positions_guess([{'text': 'Grandpa sits on the bench on the left.', 'people': ['Grandpa', 'Nobody']},
                                    {'text': 'Grandpa stands by the lockers.', 'people': ['Grandpa'],
                                     'positions': {'start': [{'who': 'Grandpa', 'x': 0.5, 'y': 0.6, 'posture': 'sitting'}]}}])
        self.assertEqual(r[0]['positions']['start'][0]['posture'], 'sitting'); self.assertEqual(len(r[0]['positions']['start']), 1)
        self.assertEqual(r[0]['clashes'], []); self.assertTrue(r[1]['clashes'] and 'sitting' in r[1]['clashes'][0])

    def test_a_rewrite_that_disagrees_with_your_positions_is_retried_once(self):
        import asyncio
        from unittest import mock
        from aiohttp import web
        from aiohttp.test_utils import TestServer, TestClient
        import studio_routes_v080 as R, studio_rewrite_v0913 as rw
        pos = {'start': [{'who': 'Grandpa', 'x': 0.2, 'y': 0.7, 'posture': 'sitting', 'on': 'the bench'}]}
        def run(replies):
            asked = []
            def fake(req, qwen_python=None):
                asked.append(req['user']); return json.dumps({'direction': replies[min(len(asked), len(replies)) - 1]}), {}
            async def go():
                rt = web.RouteTableDef(); R.register(rt, projects_root=self.s.root.parent, comfy_root=self.t / 'ComfyUI', port_fn=lambda: 1)
                app = web.Application(); app.add_routes(rt)
                async with TestClient(TestServer(app)) as c:
                    x = await c.post('/director/api/p/proj/rewrite', json={'text': 'Grandpa waits for Maya', 'who': ['Grandpa'], 'mode': 'shot', 'positions': pos})
                    self.assertEqual(x.status, 200, await x.text()); job = (await x.json())['job']
                    for _ in range(200):
                        j = await (await c.get(f'/director/api/jobs/{job}')).json()
                        if j.get('state') in ('DONE', 'FAILED'): return j
                        await asyncio.sleep(0.05)
            with mock.patch.dict(os.environ, {'DIRECTOR_REWRITE_FAKE': '1'}), mock.patch.object(rw, 'run_with_steps', fake):
                return asyncio.run(go()), asked
        j, asked = run(['Grandpa stands on the right of the frame, waiting.', 'Grandpa sits on the bench on the left of the frame, waiting.'])
        self.assertEqual(j['state'], 'DONE', j); res = j['result']
        self.assertEqual(len(asked), 2); self.assertIn("THE DIRECTOR'S POSITIONS WIN", asked[1]); self.assertIn('sitting', asked[1])
        self.assertTrue(res['position_retry']); self.assertNotIn('position_warnings', res); self.assertIn('sits on the bench', res['direction'])
        j, asked = run(['Grandpa stands on the right, waiting.'])           # still wrong after one retry: said, not hidden
        self.assertEqual(len(asked), 2); self.assertTrue(j['result']['position_warnings'])
        j, asked = run(['Grandpa sits on the bench, waiting.'])            # right first time: one call
        self.assertEqual(len(asked), 1); self.assertNotIn('position_retry', j['result'])


class PreFlight(v90.Base):
    OUTLINE = v90.MakeAFilm.OUTLINE; SHOT2 = v90.MakeAFilm.SHOT2
    def test_everything_that_decides_the_takes_in_one_place(self):
        self.s.setting(film_writer='think_plan')
        p = self.s.plan('Grandpa reads a letter', people=['Grandpa'], positions={'start': [{'who': 'Grandpa', 'posture': 'sitting', 'on': 'the bench'}]})
        q = self.s.plan('Maya and Grandpa talk', mode='next')
        before = len(self.s.state()['events'])
        r = self.s.preflight([(p['shot'], p['take']), (q['shot'], q['take'])])
        self.assertEqual(len(self.s.state()['events']), before)                           # read-only
        models = {x['what']: x for x in r['models']}
        self.assertIn('BF16', models['H3']['value']); self.assertIn('LoRAs', models)
        self.assertTrue(models['🎬 Film writer']['look'])                                  # two shots, not thinking through every shot
        people = {x['what']: x for x in r['people']}
        self.assertIn('no full-body reference', people['Grandpa']['value']); self.assertTrue(people['Grandpa']['look'])   # set sitting
        s1, s2 = r['shots']
        self.assertEqual(s1['positions']['value'], 'set'); self.assertFalse(s1['positions']['look'])
        self.assertTrue(s2['positions']['look'])                                          # the text doesn't say where they are
        self.assertGreaterEqual(r['look'], 3)
        self.s.setting(film_writer='think_all')
        self.assertFalse({x['what']: x for x in self.s.preflight([(q['shot'], q['take'])])['models']}['🎬 Film writer']['look'])
        with self.assertRaises(v90.sv.StudioError): self.s.preflight([(99, 1)])


class StalePlans(v90.Base):
    """V0.9.49: a film shot only counts as planned when that plan still exists, came from this film and has the shot's words."""
    OUTLINE = v90.MakeAFilm.OUTLINE; SHOT2 = v90.MakeAFilm.SHOT2; film = v90.MakeAFilm.film
    def test_a_discarded_or_other_films_plan_is_planned_again(self):
        f = self.film(); r = self.s.plan_film(f); f = r['film']; first = list(r['shots'])
        self.s.discard(first[0])                                          # its plan is gone (discarded before it was sent)
        g = json.loads(json.dumps(f)); g['id'] = 'abcabcabc1'              # another film that carries this one's 'planned'
        r2 = self.s.plan_film(g)
        self.assertEqual(sorted(int(n) for n in r2['film']['planned']), [1, 2, 3])
        self.assertTrue(all(sh not in first for sh in r2['shots']), 'every shot planned again as a new shot for the new film')
        self.assertTrue(any('planned again' in w for w in r2['film']['warnings']))
        r3 = self.s.plan_film(r2['film']); self.assertEqual(r3['plans'], [])        # nothing stale now: nothing planned twice
        h = json.loads(json.dumps(r2['film'])); h['shots'][1]['direction'] = 'Grandpa stands up slowly and opens the envelope.'; h['shots'][1]['edited'] = True
        r4 = self.s.plan_film(h); self.assertEqual([x['n'] for x in r4['plans']], [2])  # the shot whose words changed


class BodyOnlyVideo(unittest.TestCase):
    """V0.9.50: a video with no face in it (the legs of someone on a bed) used to fail ("no clear face"); it is asked about,
    then its best frames become body-only references (lying when you say so)."""
    def video(self, d, lying=False):
        import subprocess
        im = m.load_image(ORIG / 'hallway_original_presenter_lowerbody_identity.png')
        if lying:
            r = cv2.rotate(im, cv2.ROTATE_90_CLOCKWISE); H, W = r.shape[:2]
            im = np.full((int(H * 1.6), int(W * 1.2), 3), (170, 190, 205), np.uint8); im[int(H * .3):int(H * .3) + H, int(W * .1):int(W * .1) + W] = r
        im = im[:im.shape[0] // 2 * 2, :im.shape[1] // 2 * 2]
        f = Path(d) / 'still.png'; cv2.imwrite(str(f), im); v = Path(d) / ('legs_lying.mp4' if lying else 'legs.mp4')
        subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-y', '-loop', '1', '-i', str(f), '-t', '3', '-r', '12', '-pix_fmt', 'yuv420p', '-c:v', 'libx264', str(v)], check=True)
        return v
    def test_asked_then_body_only(self):
        with tempfile.TemporaryDirectory() as d:
            v = self.video(d)
            auto = m.extract_person_refs(v, d, 'x')                       # 🦵 V0.9.85+: legs only are recognised, no question
            self.assertTrue(auto and all(o['kind'] == 'lower' and o.get('auto_lower') for o in auto))
            outs = m.extract_person_refs(v, d, 'x', kind='full')
            self.assertTrue(outs and all(o['no_face'] and o['kind'] == 'full' for o in outs))
            self.assertIn('clean', {o['variant'] for o in outs}); self.assertFalse(any(o.get('pose') for o in outs))
    def test_lying_down(self):
        with tempfile.TemporaryDirectory() as d:
            outs = m.extract_person_refs(self.video(d, lying=True), d, 'y', kind='full', orient='lying')
            self.assertTrue(outs and all(o.get('pose') == 'lying' and o['no_face'] for o in outs))


class BodyVideoInTheStudio(v90.Base):
    OUTLINE = v90.MakeAFilm.OUTLINE; SHOT2 = v90.MakeAFilm.SHOT2
    def test_a_body_only_video_gives_stills_and_its_clip_and_h3_is_told(self):
        with tempfile.TemporaryDirectory() as d:
            v = BodyOnlyVideo.video(None, d, lying=True)
            with self.assertRaisesRegex(v90.sv.StudioError, 'NO_CLEAR_FACE_FOUND_IN_VIDEO'):
                self.s.add_media(self.ids['Grandpa'], v, attest_original=True)
            ids = self.s.add_media(self.ids['Grandpa'], v, attest_original=True, kind='lying')
        st = self.s.state(); R = st['refs']
        self.assertTrue(any(R[r]['kind'] == 'ref_clip' and R[r].get('no_face') and R[r].get('pose') == 'lying' for r in ids))
        self.assertTrue(any(R[r]['kind'] == 'full' and R[r].get('no_face') and R[r].get('pose') == 'lying' for r in ids))
        p = self.s.plan('Grandpa rests', people=['Grandpa'], positions={'start': [{'who': 'Grandpa', 'posture': 'lying_back', 'on': 'the bed'}]})
        self.assertTrue(any(r in ids for r in p['refs']))
        self.assertTrue(any(r in ids for r in p['videos']), 'set lying: their lying-down clip')
        if True:
            self.assertIn("only Grandpa's body, without the face, lying down", p['prompt'])


class ContinueFilm(v90.Base):
    """🎬 V0.9.50 ▶ Continue: Qwen writes the next part of a film you made, after its last shot; its settings carry on."""
    OUTLINE = v90.MakeAFilm.OUTLINE; SHOT2 = v90.MakeAFilm.SHOT2; film = v90.MakeAFilm.film
    def test_the_next_part_goes_after_the_last_shot(self):
        f = self.film(); r = self.s.plan_film(f); f = r['film']; first_plans = list(r['shots'])
        shelf = self.s.films(); self.assertEqual([x['id'] for x in shelf], [f['id']]); self.assertEqual(shelf[0]['planned'], 3)
        req = self.s.film_request('Fifteen minutes later Grandpa has fallen asleep and Maya covers him with a blanket.', 20, continue_from=f['id'])
        self.assertEqual(req['continue_from'], f['id']); u = req['outline']['user']
        self.assertIn('THE FILM SO FAR', u); self.assertIn('1. ', u); self.assertIn('3. ', u); self.assertIn('FOR WHAT HAPPENS NEXT', u)
        self.assertLess(u.index('THE FILM SO FAR'), u.index("THE DIRECTOR'S BRIEF"))
        res = {'outline_reply': json.dumps(self.OUTLINE), 'model_id': 'Qwen/Qwen3-VL-8B-Instruct', 'shot_replies': [
            json.dumps({'direction': 'Grandpa dozes on the bench, his chin on his chest. At once Maya tiptoes over with a blanket.'}),
            json.dumps({'direction': self.SHOT2}), json.dumps({'direction': 'Maya tucks the blanket around his shoulders. By the end she smiles and steps back.'})]}
        g = self.s.film_from_reply(req, res)
        self.assertEqual(g['id'], f['id']); self.assertEqual(len(g['shots']), 6); self.assertEqual(len(g['parts']), 2)
        self.assertEqual(g['parts'][1]['from'], 4); self.assertEqual(g['shots'][3]['part'], 2); self.assertEqual(g['shots'][3]['join'], 'cut')
        self.assertEqual(sorted(g['planned']), ['1', '2', '3'])                                       # part 1 stays planned
        r2 = self.s.plan_film(g)
        self.assertEqual([x['n'] for x in r2['plans']], [4, 5, 6]); self.assertTrue(all(sh not in first_plans for sh in r2['shots'][3:]))
        self.assertEqual(self.s.films()[0]['shots'], 6); self.assertEqual(self.s.load_film(f['id'])['parts'][1]['from'], 4)
        with self.assertRaises(v90.sv.StudioError): self.s.load_film('nothere')


class EditPlanned(v90.Base):
    """✎ V0.9.50 a planned (or generated) shot can be changed: it is planned again as a new take of the SAME shot."""
    OUTLINE = v90.MakeAFilm.OUTLINE; SHOT2 = v90.MakeAFilm.SHOT2; film = v90.MakeAFilm.film
    def test_an_edited_film_shot_is_a_new_take_of_the_same_shot(self):
        f = self.film(); r = self.s.plan_film(f); f = r['film']; sh2, tk2 = f['planned']['2']
        self.assertEqual(self.s.plan_film(f)['plans'], [], 'nothing changed: nothing planned again')
        v90.deliver_take(self.s, self.s.plan_record(self.s.state(), sh2, tk2), 'Duo01_take.mp4'); self.s.sync()     # shot 2 was even generated
        g = json.loads(json.dumps(f)); g['shots'][1]['positions'] = {'start': [{'who': 'Grandpa', 'x': 0.8, 'y': 0.6, 'posture': 'sitting', 'on': 'the bench'}]}
        r2 = self.s.plan_film(g)
        self.assertEqual([x['n'] for x in r2['plans']], [2]); self.assertEqual(r2['plans'][0]['shot'], sh2)           # the same shot ...
        self.assertGreater(r2['plans'][0]['take'], tk2); self.assertEqual(r2['film']['planned']['2'], [sh2, r2['plans'][0]['take']])   # ... a new take
        self.assertTrue(any(w.startswith('✎ Shot 2') for w in r2['film']['warnings']))
        self.assertIn((sh2, r2['plans'][0]['take']), self.s.unsent_plans())                     # it goes with "generate in order"
        self.assertEqual(self.s.plan_film(r2['film'])['plans'], [])
        h = json.loads(json.dumps(r2['film'])); h['shots'][0]['direction'] = 'Maya bursts in through the door, waving the envelope.'; h['shots'][0]['edited'] = True
        r3 = self.s.plan_film(h); self.assertEqual([(x['n'], x['shot']) for x in r3['plans']], [(1, f['planned']['1'][0])])

    def test_a_shot_from_the_panel_can_be_planned_again(self):
        p = self.s.plan('Maya waves at the camera'); q = self.s.plan('Grandpa smiles', mode='next')
        x = self.s.plan('Maya waves at the camera and laughs', target_shot=p['shot'], mode='retake')
        self.assertEqual((x['shot'], x['take']), (p['shot'], p['take'] + 1))


import test_v0947 as v47  # noqa: E402

class OneShotMovesTheCamera(v90.Base):
    OUTLINE = v90.MakeAFilm.OUTLINE; SHOT2 = v90.MakeAFilm.SHOT2; opening = v47.StayInTheOpeningFrame.opening
    """🎥 V0.9.50 in a locked film, one shot may pull back (push in, pan): it opens on the film's picture, then moves; the rest stay locked."""
    def test_one_shot_pulls_back(self):
        f = v90.MakeAFilm.film(self); sf = self.opening()
        f['shots'][0]['start_frame'] = sf; f['lock_frame'] = True; f['shots'][1]['camera'] = 'pullback'
        r = self.s.plan_film(f, count=3); self.assertIsNone(r['stopped'], r['stopped'])
        st = self.s.state(); ps = [self.s.plan_record(st, x['shot'], x['take']) for x in r['plans']]
        a, b, c = ps
        for p in (a, c): self.assertTrue(p['spec'].get('frame_lock')); self.assertIn('The camera stays static', p['text'])
        self.assertFalse(b['spec'].get('frame_lock') or b['spec'].get('place_view'))
        self.assertNotIn('The camera stays static', b['text']); self.assertIn('slowly and steadily pulls back', b['text'])
        self.assertNotIn('The camera never moves', b['prompt']); self.assertEqual(b['start_frame'], sf)       # it opens on the picture
        self.assertEqual(b.get('film_camera'), 'pullback'); self.assertEqual(r['film']['shots'][1]['camera'], 'pullback')

    def test_a_picture_that_is_mostly_people_still_locks_the_angle(self):
        from unittest import mock
        f = v90.MakeAFilm.film(self); sf = self.opening(); f['shots'][0]['start_frame'] = sf; f['lock_frame'] = True
        boom = mock.Mock(side_effect=v90.sv.StudioError('OPENING_PICTURE_IS_MOSTLY_PEOPLE: too little of the room shows'))
        with mock.patch.object(self.s, 'frame_plate', boom): r = self.s.plan_film(f, count=2)
        self.assertIsNone(r['stopped'], r['stopped']); self.assertEqual(len(r['plans']), 2)
        self.assertTrue(any(w.startswith('🔒 The opening picture is mostly people') for w in r['film']['warnings']))
        self.assertEqual({x['framing'] for x in r['film']['shots']}, {r['film']['angle']})


class StartAndEndInTheStory(unittest.TestCase):
    """V0.9.53 Qwen is told to start shot 1 in the action and end on the ending (no idle opener or epilogue), and an idle
    first or last shot is pointed out to you (a hint, never a change)."""
    def test_the_rules_and_the_hint(self):
        import studio_film_v0936 as fm, studio_thinking_v0939 as th
        self.assertIn('START IN THE ACTION', fm.OUTLINE_RULES); self.assertIn('END ON THE ENDING', fm.OUTLINE_RULES)
        self.assertIn(fm.VARY_RULE, fm.OUTLINE_RULES); self.assertIn('STARTS IN THE ACTION', th.OUTLINE_CHECK)
        f = {'shots': [{'beat': 'Maya stands still in the hallway, taking in the place.', 'lines': []},
                       {'beat': 'Maya waves the letter and shouts.', 'lines': [{'text': 'I got in!'}]},
                       {'beat': 'They look at each other in silence.', 'lines': []}]}
        w = fm.idle_warnings(f); self.assertEqual(len(w), 2); self.assertTrue(w[0].startswith('Shot 1')); self.assertIn('after the ending', w[1])
        self.assertEqual(fm.idle_warnings({'shots': [{'beat': 'Maya bursts in waving an envelope.'}, {'beat': 'Grandpa hugs her tight.'}]}), [])


class BigActionsTakeTime(unittest.TestCase):
    """V0.9.54 crossing a room, sitting down, a hug...: 2 to 3 real seconds each, in Qwen's rules and in the shot length."""
    def test_length_and_rules(self):
        import studio_film_v0936 as fm, studio_rewrite_v0913 as rw
        self.assertGreaterEqual(fm.estimate_seconds('Maya walks across the room and sits down on the bed. Then she picks up the letter.'), 8.0)
        self.assertEqual(fm.estimate_seconds('Maya smiles. She glances at Grandpa. She laughs.'), 3.0)
        r = rw.build_request('Maya hears the news', mode='shot', cast=[{'name': 'Maya'}], seconds=5)
        self.assertIn('GIVE BIG ACTIONS THEIR REAL TIME', r['system']); self.assertIn('at most 2 of them', r['system'])
        self.assertIn('2 to 3 real seconds', fm.OUTLINE_RULES)

    def test_long_films_need_events_and_a_thin_brief_is_said(self):
        import studio_film_v0936 as fm
        self.assertIn('A LONGER FILM NEEDS MORE STORY', fm.OUTLINE_RULES)
        self.assertIn('PREFER FEWER, LONGER SHOTS', fm.OUTLINE_RULES); self.assertEqual(fm.shot_range(60), (6, 10))
        self.assertIn('make it in parts', fm.thin_brief('Maya tells Grandpa she got into college; he is proud.', 120))
        self.assertEqual(fm.thin_brief('Maya tells Grandpa she got in.', 30), '')
        self.assertEqual(fm.thin_brief(' '.join(['word'] * 60), 120), '')


class StoryState(unittest.TestCase):
    """V0.9.54 continuity for Qwen's shot writer: the plan says what is true when each shot ends; each shot is written knowing
    everything that already happened, what is true as it begins, what must be true when it ends and what is still to come."""
    def test_every_shot_knows_the_story_and_the_state(self):
        import studio_film_v0936 as fm, director_intent_v0739 as di
        beats = ['Maya bursts in waving an envelope.', 'Maya sits on the bed and opens the envelope.', 'Maya reads the letter and gasps.',
                 'Grandpa comes in and Maya shows him the letter.', 'Grandpa hugs Maya.']
        afters = ['Maya stands inside the door holding the envelope, excited.', 'Maya sits on the bed, the open envelope in her lap.',
                  'Maya sits on the bed holding the letter, stunned and happy.', 'Grandpa stands by the bed; Maya holds the letter up to him.', '']
        ol = json.dumps({'title': 'T', 'shots': [{'seconds': 6, 'framing': 'wide', 'people': ['Maya'] + (['Grandpa'] if k > 2 else []), 'beat': b,
                                                  'after': a, **({'join': 'cut'} if k else {})} for k, (b, a) in enumerate(zip(beats, afters))]})
        o = fm.check_outline(ol, names=['Maya', 'Grandpa'], places=[], total=30, forbidden=di.FORBIDDEN_VISUAL_SIMPLE)
        self.assertEqual(o['shots'][1]['after'], afters[1]); self.assertNotIn('after', o['shots'][4])
        reqs = fm.shot_requests(o, cast=[{'name': 'Maya', 'pronoun': 'she'}, {'name': 'Grandpa', 'pronoun': 'he'}])
        u = reqs[3]['user']
        self.assertIn('ALREADY HAPPENED', u); self.assertIn('(1) Maya bursts in waving an envelope.', u); self.assertIn('(2) Maya sits on the bed', u)
        self.assertIn('WHERE THINGS STAND as this shot begins', u); self.assertIn('holding the letter, stunned and happy', u)
        self.assertIn('By the end of this shot this must be true', u); self.assertIn('Grandpa stands by the bed', u)
        self.assertIn('STILL TO COME', reqs[1]['user']); self.assertIn('(5) Grandpa hugs Maya.', reqs[1]['user'])
        self.assertNotIn('ALREADY HAPPENED', reqs[1]['user'])                     # shot 2: only the shot before
        self.assertIn('"after"', fm.OUTLINE_RULES)


class BuiltFirstFrame(v90.Base):
    """🧩 V0.9.55 a shot opens on a first frame built from your dots: the room + each person's cut-out from YOUR photo in that
    posture, where you put them; pinned as frame 0, the paste-up moment cut off by the lead-in."""
    OUTLINE = v90.MakeAFilm.OUTLINE; SHOT2 = v90.MakeAFilm.SHOT2
    def test_built_from_the_dots(self):
        self.s.add_media(self.ids['Grandpa'], ORIG / 'grandpa_original_full.png', attest_original=True, kind='full')
        pos = {'start': [{'who': 'Grandpa', 'x': 0.7, 'y': 0.6, 'posture': 'standing'}]}
        p = self.s.plan('Grandpa waits by the lockers', people=['Grandpa'], positions=pos, compose_start=True)
        st = self.s.state(); r = st['refs'][p['start_frame']]
        self.assertEqual((r['kind'], r['variant']), ('start_composite', 'composed')); self.assertTrue((self.s.input_dir / r['input_name']).is_file())
        self.assertTrue(r['provenance'].startswith('USER_ATTESTED_ORIGINALS')); self.assertEqual(len(r['sources']), 2)
        self.assertEqual(p['spec'].get('lead_in'), 1.5); self.assertTrue(any(w.startswith('🧩') for w in p['ref_choice']))
        self.assertNotIn(p['start_frame'], {x['id'] for x in self.s.start_frames()}, 'never offered as one of your pictures')
        q = self.s.plan('Grandpa waits by the lockers', people=['Grandpa'], positions=pos, compose_start=True, mode='next')
        self.assertEqual(q['start_frame'], p['start_frame'], 'the same dots and photos: the same picture again')
        # V0.9.61 no photo of Grandpa kneeling: he stands in the built frame and H3 brings him down in a longer lead-in
        k = self.s.plan('Grandpa kneels', people=['Grandpa'], mode='next', compose_start=True,
                        positions={'start': [{'who': 'Grandpa', 'x': 0.5, 'y': 0.6, 'posture': 'kneeling'}]})
        self.assertEqual(k['spec']['stand_ins'], [{'who': 'Grandpa', 'posture': 'kneeling'}]); self.assertEqual(k['spec']['lead_in'], 2.5)
        self.assertIn('kneels down in those seconds', k['prompt']); self.assertTrue(any('no photo of Grandpa kneeling' in w for w in k['ref_choice']))
        self.assertEqual(self.s.state()['refs'][k['start_frame']]['variant'], 'composed')
        self.s.setting(prompt_format='official')                          # the default format says it too
        k2 = self.s.plan('Grandpa kneels', people=['Grandpa'], mode='next', compose_start=True,
                         positions={'start': [{'who': 'Grandpa', 'x': 0.5, 'y': 0.6, 'posture': 'kneeling'}]})
        self.assertIn('is standing in that picture and kneels down in those seconds', k2['prompt'], k2['prompt'][-1500:])
        self.s.setting(prompt_format='classic')
        q2 = self.s.plan('Grandpa waits by the lockers', people=['Grandpa'], positions=pos, compose_start=True, mode='next')
        self.assertNotIn('stand_ins', q2['spec']); self.assertEqual(q2['spec']['lead_in'], 1.5)
        R = self.s.state()['refs']                                        # no full-body photo at all: still stops and says so
        for r in [r for r in self.s.state()['characters'][self.ids['Grandpa']]['refs'] if R[r]['kind'] == 'full']: self.s.remove_ref(r)
        with self.assertRaisesRegex(v90.sv.StudioError, 'COMPOSE_NO_PHOTO_IN_THAT_POSTURE.*Grandpa kneeling'):
            self.s.plan('Grandpa kneels', people=['Grandpa'], mode='next', compose_start=True,
                        positions={'start': [{'who': 'Grandpa', 'x': 0.4, 'y': 0.6, 'posture': 'kneeling'}]})

    def test_the_picture_itself(self):
        room = m.load_image(ORIG / 'hallway_original_opening_full.png'); gp = m.load_image(ORIG / 'grandpa_original_full.png')
        hz = m.standing_horizon(room); self.assertTrue(0.2 < hz < 0.45, hz)
        img = m.compose_start(room, [{'who': 'Grandpa', 'image': gp, 'face': m.faces(gp)[0], 'x': 0.7, 'y': 0.6, 'posture': 'standing'}], horizon=hz)
        self.assertEqual(img.shape, room.shape)
        H, W = room.shape[:2]; diff = np.abs(img.astype(int) - room.astype(int)).sum(2) > 30
        ys, xs = np.nonzero(diff); self.assertTrue(0.6 * W < xs.mean() < 0.8 * W, 'he stands where his dot is')
        self.assertLess(ys.max(), 0.62 * H + 4); self.assertGreater(ys.max(), 0.55 * H, 'his feet on the dot')



class StricterCheck(unittest.TestCase):
    """V0.9.55 🔍 "Did it do what you asked?": a yes counts only with a frame of this video and what Qwen saw there."""
    def test_a_yes_needs_a_frame_and_what_is_seen(self):
        import studio_check_v0915 as ck
        pts = ['Maya sits on the bed', 'Grandpa hands her the letter', 'Maya and Grandpa are the only people in the video']
        times = [0.0, 0.7, 1.4, 2.1, 2.8, 3.5]
        r = ck.read_reply(json.dumps({'answers': [
            {'n': 1, 'seen': 'yes', 'at': 1.38, 'evidence': 'she is sitting on the bed edge'},
            {'n': 2, 'seen': 'yes', 'evidence': 'he gives it to her'},                       # no frame named
            {'n': 3, 'seen': 'yes', 'at': None, 'evidence': 'only the two of them'}]}), pts, times=times, need_frame=2)
        self.assertEqual((r[0]['seen'], r[0]['at'], r[0]['evidence']), ('yes', 1.4, 'she is sitting on the bed edge'), 'snapped to the frame')
        self.assertEqual(r[1]['seen'], 'unclear'); self.assertIn('no frame shown', r[1]['evidence']); self.assertIsNone(r[1]['at'])
        self.assertEqual(r[2]['seen'], 'yes', 'a whole-video point (nobody else) needs no single frame')
        r = ck.read_reply(json.dumps({'answers': [{'n': 1, 'seen': 'yes', 'at': 9.0, 'evidence': 'she sits'},
                                                  {'n': 2, 'seen': 'yes', 'at': 2.1}]}), pts[:2], times=times)
        self.assertEqual([x['seen'] for x in r], ['unclear', 'unclear'], 'a time that is no frame of this video / no description')
        r = ck.read_reply(json.dumps({'answers': [{'n': 1, 'seen': 'no', 'evidence': 'she stays standing'}]}), pts[:1], times=times)
        self.assertEqual((r[0]['seen'], r[0]['evidence']), ('no', 'she stays standing'))

    def test_the_prompt_asks_for_notes_first_and_says_be_strict(self):
        import studio_check_v0915 as ck
        q = ck.request([(0.0, 'a.jpg'), (1.0, 'b.jpg'), (2.0, 'c.jpg')], ['Maya waves'], ['Maya'])
        for s in ('note in a few plain words what it really shows', 'When in doubt it is not "yes"', '"evidence"', 'only about to happen'):
            self.assertIn(s, q['prompt'])
        self.assertGreaterEqual(q['max_new_tokens'], 500, 'room for the frame notes before the answers')


class DotsKept(v90.Base):
    """V0.9.56 the page gets the dots each shot was planned with (✎ Edit brings them back instead of a guess from the
    text), and a positions row missing a field still makes its sentence."""
    def test_the_page_gets_each_plans_dots(self):
        pos = {'start': [{'who': 'Grandpa', 'x': 0.82, 'y': 0.6, 'posture': 'sitting', 'on': 'the bench', 'facing': 'camera'}]}
        p = self.s.plan('Grandpa reads a letter', people=['Grandpa'], positions=pos)
        q = self.s.plan('Grandpa waves', people=['Grandpa'], mode='next')
        shots = {s['shot']: s for s in self.s.summary()['shots']}
        got = shots[p['shot']]['plans'][-1].get('positions')
        self.assertTrue(got and got['start'][0]['who'] == 'Grandpa' and abs(got['start'][0]['x'] - 0.82) < 0.01, got)
        self.assertNotIn('positions', shots[q['shot']]['plans'][-1], 'no dots set: none sent')

    def test_a_row_missing_a_field_still_reads(self):
        import studio_positions_v0945 as pm
        a, b = pm.for_h3({'end': [{'who': 'Maya', 'x': 0.6, 'y': 0.7}]})
        self.assertIn('Maya', b); self.assertIn('stands', b)


class GradedLooksLikeTheTake(unittest.TestCase):
    """V0.9.56 🎨 the movie's graded copy keeps the take's colour: read and written with its BT.709 matrix and tagged
    like it, so an unchanged frame looks the same in a player (it used to come out greyer and darker)."""
    def test_an_unchanged_grade_keeps_the_colour(self):
        import subprocess, studio_color_v0933 as sc
        d = Path(tempfile.mkdtemp()); take = d / 'take.mp4'
        subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'testsrc2=size=320x240:rate=24:duration=1', '-c:v', 'libx264',
                        '-pix_fmt', 'yuv420p', '-vf', 'scale=out_color_matrix=bt709', '-color_range', 'tv', '-colorspace', 'bt709',
                        '-color_primaries', 'bt709', '-color_trc', 'bt709', str(take)], check=True)
        same = {'mL': 0, 'kL': 1, 'tL': 0, 'kC': 1, 'ma': 128, 'mb': 128, 'ta': 128, 'tb': 128}
        out = sc.grade_file(take, d / 'graded.mp4', 0, 24, [same])
        self.assertEqual(sc.color_tags(out), ('bt709', 'tv'))
        def frame(f):
            raw = subprocess.run(['ffmpeg', '-v', 'error', '-i', str(f), '-vf', 'select=eq(n\\,12),scale=in_color_matrix=bt709:in_range=tv,format=bgr24',
                                  '-frames:v', '1', '-f', 'rawvideo', '-'], capture_output=True, check=True).stdout
            return np.frombuffer(raw, np.uint8).reshape(240, 320, 3)
        a, b = frame(take), frame(out)
        self.assertLess(float(np.abs(a.astype(int) - b.astype(int)).mean()), 3.5)
        self.assertGreater(sc.lab_stats(b)['C'], 0.97 * sc.lab_stats(a)['C'], 'no colour lost')

    def test_the_grade_never_takes_much_colour_out(self):
        import studio_color_v0933 as sc
        take = [{'L': 120, 'sdL': 40, 'a': 140, 'b': 140, 'C': 30}] * 60
        p = sc.plan(take, 0, 60, target={'L': 120, 'sdL': 40, 'a': 134, 'b': 134, 'C': 12})
        self.assertGreaterEqual(min(x['kC'] for x in p), 0.93)

if __name__ == '__main__':
    unittest.main()


class DotsFromThePicture(v90.Base):
    """V0.9.57 📍 a shot that opens on your picture: the dots start where each person IS in that picture (faces matched to
    their original photos), not on the side the text's word order guesses (that showed people swapped)."""
    def picture(self, left, right):
        import cv2, numpy as np, studio_media_v080 as media
        sfs = self.s.start_frames()
        def im(n): r = next(x for x in sfs if x['who'] == n and x['kind'] == 'full'); a = media.load_image(self.s.input_dir / r['input_name']); return cv2.resize(a, (int(a.shape[1] * 700 / a.shape[0]), 700))
        p = self.t / f'{left}_{right}.png'; cv2.imwrite(str(p), np.hstack([im(left), im(right)]))
        return self.s.add_media(next(iter(self.s.state()['locations'])), p, attest_original=True)[0]

    def test_each_person_starts_where_the_picture_shows_them(self):
        # V0.9.69: these side-by-side pictures are too wide for both people to fit one 9:16 frame; measured as a whole here
        # (with 📐 fitting, whoever is outside the frame is reported missing: test_v0969 and the test below)
        self.s.setting(fit_pictures=False)
        for left, right in (('Grandpa', 'Maya'), ('Maya', 'Grandpa')):
            g = self.s.positions_guess([{'text': 'Maya and Grandpa talk', 'people': ['Maya', 'Grandpa'], 'picture': self.picture(left, right)}])[0]
            at = {r['who']: r for r in g['positions']['start']}
            self.assertLess(at[left]['x'], 0.5, g); self.assertGreater(at[right]['x'], 0.5, g)
            self.assertEqual(at[left].get('from'), 'picture'); self.assertEqual(g['vague'], [], 'found in the picture: not vague')
            self.assertEqual(g['picture']['missing'], [])

    def test_too_wide_for_both_the_one_outside_the_frame_is_not_placed_from_it(self):
        pic = self.picture('Maya', 'Grandpa'); st = self.s.state(); info = self.s._fit_info(st, pic)
        if not info.get('outside'): self.skipTest('both fit on this machine')
        g = self.s.positions_guess([{'text': 'Maya and Grandpa talk', 'people': ['Maya', 'Grandpa'], 'picture': pic}])[0]
        self.assertEqual(len(g['picture']['missing']), 1, g)
        p = self.s.plan('Maya and Grandpa talk', people=['Maya', 'Grandpa'], start_frame=pic)
        self.assertTrue(any("don't fit in a 9:16 frame together" in x for x in p['ref_choice']), p['ref_choice'])

    def test_someone_not_in_the_picture_keeps_the_text_guess(self):
        sf = next(x['id'] for x in self.s.start_frames() if x['who'] == 'Grandpa' and x['kind'] == 'full')
        g = self.s.positions_guess([{'text': 'Grandpa waits on the left. Maya walks in', 'people': ['Maya', 'Grandpa'], 'picture': sf}])[0]
        self.assertEqual(g['picture']['missing'], ['Maya'])
        # 🚪 V0.9.71 she walks in and isn't in the picture: no start spot, she comes in (the Director picks the side)
        self.assertEqual(g['positions']['enters'], [{'who': 'Maya', 'from': 'auto'}])
        self.assertNotIn('Maya', [r['who'] for r in g['positions']['start']])
        self.s.setting(entrances=False)
        g = self.s.positions_guess([{'text': 'Grandpa waits on the left. Maya walks in', 'people': ['Maya', 'Grandpa'], 'picture': sf}])[0]
        maya = next(r for r in g['positions']['start'] if r['who'] == 'Maya'); self.assertNotIn('from', maya)

    def test_no_picture_no_change(self):
        g = self.s.positions_guess([{'text': 'Maya and Grandpa talk', 'people': ['Maya', 'Grandpa']}])[0]
        self.assertNotIn('picture', g); self.assertEqual([r['x'] for r in g['positions']['start']], [0.3, 0.7])


class CarryOnOpensWhereTheLastShotEnded(v90.Base):
    """V0.9.60 🔗 a carry-on film shot opens on a frame BUILT from your own photos with everyone placed where they were when
    the shot before cuts (measured from faces): H3 starts on it, so the shot really picks up where the last one stopped.
    Nothing generated goes to H3 (Clean-Chain); when it can't be told, the shot goes as planned and the run says why."""
    film = v90.MakeAFilm.film; OUTLINE = v90.MakeAFilm.OUTLINE; SHOT2 = v90.MakeAFilm.SHOT2
    def two_shots(self):
        f = v90.carry(self.film()); f['shots'] = f['shots'][:2]; f['shots'][1]['people'] = ['Maya', 'Grandpa']
        r = self.s.plan_film(f); s1, s2 = r['shots'][0], r['shots'][1]
        P = lambda n, t: self.s.plan_record(self.s.state(), n, t)
        v90.deliver_take(self.s, P(s1, 1), 'Duo01_take.mp4'); self.s.sync(); self.s.analyze_pending()
        return s1, s2, P

    def test_the_next_shot_opens_on_a_frame_built_where_the_last_one_cut(self):
        s1, s2, P = self.two_shots()
        at, src = self.s.cut_dots(self.s.state(), s1)
        self.assertEqual(sorted(at), ['Grandpa', 'Maya'], at); self.assertEqual(src[0], s1)
        nt = self.s.carry_frame(s2, 1)
        self.assertEqual(nt, 2, [e['payload'] for e in self.s.state()['events'] if e['kind'] == 'CARRY_FRAME'])
        p = P(s2, 2); st = self.s.state(); ref = st['refs'][p['start_frame']]
        self.assertEqual(ref['variant'], 'composed'); self.assertTrue(str(ref['provenance']).startswith('USER_ATTESTED'), 'only your originals')
        self.assertNotIn(st['shots'][s1]['takes'][0]['sha256'], ref.get('sources') or [], 'never the generated take')
        self.assertEqual(p['carry_frame']['from'][0], s1); self.assertEqual(p['film_join'], 'carry'); self.assertEqual(p['seed'], P(s2, 1)['seed'])
        side = {r['who']: r['x'] for r in p['spec']['positions']['start']}
        self.assertEqual(sorted(side, key=side.get), sorted(at, key=lambda n: at[n]['x']), 'the same sides as where shot 1 cut')
        self.assertIn('opens where shot', ' '.join(p.get('ref_choice') or []))
        self.assertIsNone(self.s.carry_frame(s2, 2), 'built once'); self.assertIsNone(self.s.carry_frame(s2, 1), 'never twice for the same take')

    def test_cannot_tell_who_is_where_goes_as_planned(self):
        s1, s2, P = self.two_shots()
        from unittest import mock
        with mock.patch.object(type(self.s), 'cut_dots', lambda self_, st, shot: ({'Maya': {'x': 0.3, 'y': 0.8}}, (shot, 1))):
            self.assertIsNone(self.s.carry_frame(s2, 1))
        why = [e['payload']['why'] for e in self.s.state()['events'] if e['kind'] == 'CARRY_FRAME']
        self.assertTrue(why and 'Grandpa' in why[-1] and 'H3 makes' in why[-1], why)

    def test_off_and_only_for_carry_on(self):
        s1, s2, P = self.two_shots()
        self.assertIsNone(self.s.carry_frame(s1, 1), 'the first shot has nothing before it')
        self.s.setting(carry_frame=False); self.assertIsNone(self.s.carry_frame(s2, 1))


class OpeningFrameFirst(CarryOnOpensWhereTheLastShotEnded):
    """V0.9.61 👀 look at a carry-on shot's built opening frame BEFORE it goes: 🔗 Show the opening frame builds it and sends nothing;
    ✓ Use it / ✕ Don't use it (the take it was built for goes as planned); the in-order run can wait for that OK (setting carry_ok)."""
    test_the_next_shot_opens_on_a_frame_built_where_the_last_one_cut = test_cannot_tell_who_is_where_goes_as_planned = test_off_and_only_for_carry_on = None
    def chained(self):
        from test_studio_v081 import fake_comfy
        f = v90.carry(self.film()); f['shots'] = f['shots'][:2]; f['shots'][1]['people'] = ['Maya', 'Grandpa']
        r = self.s.plan_film(f); s1, s2 = r['shots'][0], r['shots'][1]
        self.s.start_chain(only=r['shots']); op = fake_comfy(sent=[])
        P = lambda n, t: self.s.plan_record(self.s.state(), n, t)
        return s1, s2, P, op

    def test_show_builds_it_and_sends_nothing(self):
        s1, s2, P = self.two_shots()
        r = self.s.opening_frame(s2)
        self.assertEqual(r['take'], 2); self.assertTrue(r['start_pic']); self.assertTrue(r['new'])
        self.assertEqual(self.s.state()['submissions'], [], 'nothing is sent')
        sh = next(x for x in self.s.summary()['shots'] if x['shot'] == s2)
        p2 = next(q for q in sh['plans'] if q['take'] == 2)
        self.assertEqual(p2['built_for'], 1); self.assertIsNone(p2['frame_ok']); self.assertEqual(p2['film_join'], 'carry')
        again = self.s.opening_frame(s2); self.assertEqual(again['take'], 2); self.assertFalse(again['new'], 'built once')

    def test_not_before_the_shot_before_is_back(self):
        f = v90.carry(self.film()); f['shots'] = f['shots'][:2]; f['shots'][1]['people'] = ['Maya', 'Grandpa']
        r = self.s.plan_film(f)
        with self.assertRaises(v90.sv.StudioError) as e: self.s.opening_frame(r['shots'][1])
        self.assertIn('NOT_YET', str(e.exception))
        with self.assertRaises(v90.sv.StudioError) as e: self.s.opening_frame(r['shots'][0])
        self.assertIn('NOT_A_CARRY_ON_SHOT', str(e.exception))

    def test_dont_use_it_goes_back_to_the_plan(self):
        s1, s2, P = self.two_shots(); self.s.opening_frame(s2)
        self.assertEqual(self.s.frame_choice(s2, 2, False), {'take': 1})
        st = self.s.state(); self.assertIn((s2, 2), st['frame_no']); self.assertIs(P(s2, 2)['frame_ok'], False)
        r = self.s.opening_frame(s2); self.assertIsNone(r['take']); self.assertIn('chose not to use', r['why'])
        self.assertEqual(self.s.frame_choice(s2, 2, True), {'take': 2}, '↩ use it after all')
        self.assertNotIn((s2, 2), self.s.state()['frame_no']); self.assertIs(P(s2, 2)['frame_ok'], True)

    def run_waits_for_ok(self, use):
        from unittest import mock
        s1, s2, P, op = self.chained()
        with mock.patch.object(type(self.s), 'qwen_ready', lambda self_: {'ready': False}):
            self.assertEqual(self.s.chain_step('http://x', opener=op), 'sent')
            v90.deliver_take(self.s, P(s1, 1), 'Duo01_take.mp4'); self.s.sync(); self.s.analyze_pending()
            self.s.setting(carry_ok=True)
            w = self.s.chain_step('http://x', opener=op)
            if w != 'waiting_for_frame': self.skipTest(f'no built frame here ({w}): ' + str([e['payload'].get('why') for e in self.s.state()['events'] if e['kind'] == 'CARRY_FRAME']))
            self.assertEqual(self.s.chain_step('http://x', opener=op), 'waiting_for_frame', 'it keeps waiting for you')
            self.assertFalse(any(x['shot'] == s2 for x in self.s.state()['submissions']))
            self.s.frame_choice(s2, 2, use)
            self.assertEqual(self.s.chain_step('http://x', opener=op), 'sent')
        return [x['take'] for x in self.s.state()['submissions'] if x['shot'] == s2]

    def test_the_run_waits_then_uses_it(self):
        self.assertEqual(self.run_waits_for_ok(True), [2])

    def test_the_run_waits_then_goes_as_planned(self):
        self.assertEqual(self.run_waits_for_ok(False), [1], 'the take it was built for, without the built frame')
        self.assertFalse(any(e['kind'] == 'CARRY_FRAME' and e['payload'].get('take') == 1 and e['payload'].get('new_take') and e['payload']['new_take'] != 2
                             for e in self.s.state()['events']), 'not built again')


class RedrawExperiment(CarryOnOpensWhereTheLastShotEnded):
    """V0.9.60 🧪 (off by default) the built carry-on frame redrawn by Qwen-Image-Edit in the poses of the cut: only stick figures
    come from the generated take (its frame goes ONLY to the pose nodes), faces/clothes/room from the built frame (your
    originals). The redrawn still is marked generated, is used only as frame 0 of that take, and anything that goes wrong
    leaves the shot on the built frame."""
    test_the_next_shot_opens_on_a_frame_built_where_the_last_one_cut = test_cannot_tell_who_is_where_goes_as_planned = test_off_and_only_for_carry_on = None   # run once, above
    def comfy(self, ready=True):
        import studio_redraw_v0960 as rd
        sent = []
        class Resp:
            def __init__(s, b): s.b = b
            def read(s): return s.b
            def __enter__(s): return s
            def __exit__(s, *a): return False
        files = {'UNETLoader': ('unet_name', [rd.MODELS['edit'][1], rd.MODELS['detector'][1]]), 'CLIPLoader': ('clip_name', [rd.MODELS['encoder'][1]]),
                 'VAELoader': ('vae_name', [rd.MODELS['vae'][1]]), 'CheckpointLoaderSimple': ('ckpt_name', [rd.MODELS['sdpose'][1]])}
        def op(req, timeout=0):
            url = req if isinstance(req, str) else req.full_url
            if '/object_info/' in url:
                node = url.rsplit('/', 1)[1]
                if not ready or node not in rd.NODE_INPUTS: return Resp(b'{}')
                inp = {k: ['ANY'] for k in rd.NODE_INPUTS[node]}
                if node in files: inp[files[node][0]] = [files[node][1]]
                return Resp(json.dumps({node: {'input': {'required': inp}}}).encode())
            sent.append(json.loads(req.data)); return Resp(b'{"prompt_id":"r1","node_errors":{}}')
        return op, sent

    def built(self):
        s1, s2, P = self.two_shots(); t = self.s.carry_frame(s2, 1); self.s.setting(carry_redraw=True); return s1, s2, t, P

    def test_off_by_default(self):
        s1, s2, P = self.two_shots(); t = self.s.carry_frame(s2, 1); op, sent = self.comfy()
        self.assertIsNone(self.s.carry_redraw(s2, t, 'http://x', op)); self.assertEqual(sent, [])

    def test_sent_then_used_and_kept_apart(self):
        import cv2
        s1, s2, t, P = self.built(); op, sent = self.comfy()
        self.assertEqual(self.s.carry_redraw(s2, t, 'http://x', op), 'waiting_for_redraw')
        g = sent[-1]['prompt']; st = self.s.state()
        cut = next(k for k, v in g.items() if v['class_type'] == 'LoadImage' and 'pose_only' in v['inputs']['image'])
        users = {v['class_type'] for v in g.values() if any(x == [cut, 0] for x in v['inputs'].values())}
        self.assertEqual(users, {'RTDETR_detect', 'SDPoseKeypointExtractor'}, 'the take frame only ever reaches the pose nodes')
        enc = next(v for v in g.values() if v['class_type'] == 'TextEncodeQwenImageEditPlus' and v['inputs']['prompt'])
        self.assertEqual(g[enc['inputs']['image2'][0]]['class_type'], 'SDPoseDrawKeypoints')
        built_in = g[g[enc['inputs']['image1'][0]]['inputs']['image'][0]]['inputs']['image']
        self.assertEqual(built_in, st['refs'][P(s2, t)['start_frame']]['input_name'], 'picture 1 is the frame built from your originals')
        cut_file = self.s.input_dir / g[cut]['inputs']['image']
        self.assertIn(m.sha256(cut_file), st['generated_sha'], 'the cut frame can never be added as yours')
        self.assertEqual(self.s.carry_redraw(s2, t, 'http://x', op), 'waiting_for_redraw', 'nothing back yet'); self.assertEqual(len(sent), 1, 'sent once')
        rec = self.s.state()['redraws'][f'{s2}:{t}']
        out = self.s.output_dir / (rec['prefix'] + '_00001_.png'); cv2.imwrite(str(out), cv2.imread(str(self.s.input_dir / built_in)))
        nt = self.s.carry_redraw(s2, t, 'http://x', op)
        self.assertEqual(nt, t + 1); p = P(s2, nt); st = self.s.state(); r = st['refs'][p['start_frame']]
        self.assertEqual(r['variant'], 'redrawn'); self.assertIn(r['sha256'], st['generated_sha'])
        self.assertNotIn(p['start_frame'], [x['id'] for x in self.s.start_frames()], 'never one of your originals')
        self.assertNotIn(p['start_frame'], p['refs'], 'frame 0 only, never a reference')
        self.assertEqual(p['film_join'], 'carry'); self.assertEqual(p['seed'], P(s2, t)['seed']); self.assertTrue(any(w.startswith('🧪') for w in p['ref_choice']))
        g2, api2 = self.s.api_prompt(s2, nt)                     # the H3 job checks out: the redrawn still is pinned as frame 0
        self.assertIn(r['input_name'], json.dumps(api2)); self.assertNotIn(cut_file.name, json.dumps(api2), 'the take frame never reaches H3')
        self.assertIsNone(self.s.carry_redraw(s2, nt, 'http://x', op), 'a redrawn frame is never redrawn again')
        self.assertIsNone(self.s.carry_frame(s2, nt), 'and not built again')

    def test_not_ready_goes_on_the_built_frame(self):
        s1, s2, t, P = self.built(); op, sent = self.comfy(ready=False)
        self.assertIsNone(self.s.carry_redraw(s2, t, 'http://x', op)); self.assertEqual(sent, [])
        self.assertIn('no redraw', self.s.state()['redraws'][f'{s2}:{t}']['why'])
        self.assertIsNone(self.s.carry_redraw(s2, t, 'http://x', self.comfy()[0]), 'decided once per take')

    def test_too_slow_goes_on_the_built_frame(self):
        import time as _t, studio_redraw_v0960 as rd
        s1, s2, t, P = self.built(); op, sent = self.comfy()
        self.assertEqual(self.s.carry_redraw(s2, t, 'http://x', op), 'waiting_for_redraw')
        self.assertIsNone(self.s.carry_redraw(s2, t, 'http://x', op, now=_t.time() + rd.WAIT_S + 5))
        self.assertIn('did not come back in time', self.s.state()['redraws'][f'{s2}:{t}']['why'])
        self.assertEqual(P(s2, t)['carry_frame']['from'][0], s1, 'the built frame stays')

    def came_back(self, s2, t, op, image=None):
        import cv2
        self.assertEqual(self.s.carry_redraw(s2, t, 'http://x', op), 'waiting_for_redraw')
        st = self.s.state(); rec = st['redraws'][f'{s2}:{t}']
        built = cv2.imread(str(self.s.input_dir / st['refs'][self.s.plan_record(st, s2, t)['start_frame']]['input_name']))
        cv2.imwrite(str(self.s.output_dir / (rec['prefix'] + '_00001_.png')), built if image is None else image(built))

    def look(self, answers):
        from unittest import mock
        import studio_check_v0915 as ck
        fake = self.t / 'look.json'; fake.write_text(json.dumps({'*': json.dumps({'answers': [{'n': i + 1, 'seen': a, 'evidence': 'x' if a == 'yes' else 'the hands are melted'} for i, a in enumerate(answers)]})}))
        return mock.patch.dict(os.environ, {'DIRECTOR_CHECK_FAKE': str(fake)})

    def test_qwen_looks_before_it_is_used(self):
        import studio_check_v0915 as ck
        s1, s2, t, P = self.built(); op, sent = self.comfy(); self.came_back(s2, t, op)
        with self.look(['yes'] * 5):
            self.assertEqual(self.s.carry_redraw(s2, t, 'http://x', op), 'waiting_for_redraw_look')
            job = self.s.redraw_look_job(); self.assertEqual([x[0] for x in job['request']['frames']][1], 'PICTURE 2 (redrawn)')
            self.assertIn('redrawn', job['request']['frames'][1][1]); self.assertNotIn('pose_only', json.dumps(job['request']), 'Qwen sees the built and redrawn frames, not the take')
            self.assertTrue(self.s.record_redraw_look(job, ck.run([job], qwen_python='x')[job['key']]))
        self.assertEqual(self.s.carry_redraw(s2, t, 'http://x', op), t + 1)

    def test_qwen_saw_a_problem(self):
        import studio_check_v0915 as ck
        s1, s2, t, P = self.built(); op, sent = self.comfy(); self.came_back(s2, t, op)
        with self.look(['yes', 'yes', 'yes', 'yes', 'no']):
            self.assertEqual(self.s.carry_redraw(s2, t, 'http://x', op), 'waiting_for_redraw_look')
            job = self.s.redraw_look_job(); self.assertFalse(self.s.record_redraw_look(job, ck.run([job], qwen_python='x')[job['key']]))
        self.assertIsNone(self.s.carry_redraw(s2, t, 'http://x', op))
        self.assertIn('melted', self.s.state()['redraws'][f'{s2}:{t}']['why']); self.assertEqual(P(s2, t)['carry_frame']['from'][0], s1)

    def test_a_redraw_that_loses_someone_is_not_used(self):
        s1, s2, t, P = self.built(); op, sent = self.comfy()
        room = lambda im: __import__('cv2').GaussianBlur(im, (0, 0), 25)      # nobody recognisable any more
        self.came_back(s2, t, op, image=room)
        self.assertIsNone(self.s.carry_redraw(s2, t, 'http://x', op))
        self.assertIn('not recognisable', self.s.state()['redraws'][f'{s2}:{t}']['why'])


class PinnedPictureGivesWay(CarryOnOpensWhereTheLastShotEnded):
    """V0.9.61 🎞 'every shot opens on the picture' + 🔗 carries on: the frame built from where the shot before ends wins (a picture
    you picked for that one shot still wins); ✕ Don't use it goes back to the picture."""
    test_the_next_shot_opens_on_a_frame_built_where_the_last_one_cut = test_cannot_tell_who_is_where_goes_as_planned = test_off_and_only_for_carry_on = None
    def pinned(self, pin_all=True, lock=False, camera=None):
        self.s.setting(film_zoom_pullback=False)          # V0.9.107's 🔭 auto pull-back would use take 2 (it has its own tests)
        sf = self.s.start_frames()[0]['id']
        req = self.s.film_request('Maya tells Grandpa she got into college; he is speechless, then proud.', 20, opens_on=sf, pin_all=pin_all, lock_frame=lock)
        f = self.s.film_from_reply(req, {'outline_reply': json.dumps(self.OUTLINE), 'model_id': 'Qwen/Qwen3-VL-8B-Instruct',
                                         'shot_replies': [json.dumps({'direction': self.SHOT2})] * 3})
        f = v90.carry(f); f['shots'] = f['shots'][:2]; f['shots'][1]['people'] = ['Maya', 'Grandpa']
        if camera: f['shots'][1]['camera'] = camera
        elif not pin_all: f['shots'][1]['start_frame'] = sf
        r = self.s.plan_film(f); self.assertIsNone(r['stopped'], r['stopped']); s1, s2 = r['shots'][0], r['shots'][1]
        P = lambda n, t: self.s.plan_record(self.s.state(), n, t)
        self.assertEqual(P(s2, 1)['start_frame'], sf)
        v90.deliver_take(self.s, P(s1, 1), 'Duo01_take.mp4'); self.s.sync(); self.s.analyze_pending()
        return s1, s2, P, sf

    def test_the_built_frame_wins_over_the_pinned_picture(self):
        s1, s2, P, sf = self.pinned()
        r = self.s.opening_frame(s2)
        self.assertEqual(r['take'], 2, [e['payload'] for e in self.s.state()['events'] if e['kind'] == 'CARRY_FRAME'])
        p = P(s2, 2); self.assertNotEqual(p['start_frame'], sf); self.assertEqual(self.s.state()['refs'][p['start_frame']]['variant'], 'composed')
        self.assertEqual(self.s.frame_choice(s2, 2, False)['take'], 1)
        self.assertEqual(P(s2, 1)['start_frame'], sf, "✕ Don't use it: back on the picture")

    def test_a_picture_picked_for_that_shot_still_wins(self):
        s1, s2, P, sf = self.pinned(pin_all=False)
        r = self.s.opening_frame(s2)
        self.assertIsNone(r['take']); self.assertIn('picture you picked', r['why'])

    def test_planned_dots_never_stop_a_carry_on_shot(self):
        f = v90.carry(self.film()); f['shots'] = f['shots'][:2]; f['shots'][1]['people'] = ['Maya', 'Grandpa']; f['compose_start'] = True
        f['shots'][1]['positions'] = {'start': [{'who': 'Maya', 'x': 0.3, 'y': 0.7, 'posture': 'kneeling'}, {'who': 'Grandpa', 'x': 0.7, 'y': 0.6, 'posture': 'standing'}]}
        r = self.s.plan_film(f); self.assertIsNone(r['stopped'], r['stopped'])
        s1, s2 = r['shots'][0], r['shots'][1]; P = lambda n, t: self.s.plan_record(self.s.state(), n, t)
        self.assertFalse(P(s2, 1).get('start_frame'), 'built when shot 1 is back, not ahead from the dots')
        v90.deliver_take(self.s, P(s1, 1), 'Duo01_take.mp4'); self.s.sync(); self.s.analyze_pending()
        r2 = self.s.opening_frame(s2)
        self.assertTrue(r2['take'] == 2 or 'kneeling' in (r2.get('why') or '') or 'H3 makes' in (r2.get('why') or ''), r2)

    def test_a_camera_move_in_a_locked_frame_film_gives_way_too(self):
        s1, s2, P, sf = self.pinned(pin_all=False, lock=True, camera='push')
        self.assertTrue(P(s2, 1).get('film_camera'))
        r = self.s.opening_frame(s2)
        self.assertEqual(r['take'], 2, [e['payload'] for e in self.s.state()['events'] if e['kind'] == 'CARRY_FRAME'])
        p = P(s2, 2); self.assertTrue(p.get('film_lock') or p.get('film_camera')); self.assertNotEqual(p['start_frame'], sf)


class YourFilmSettings(CarryOnOpensWhereTheLastShotEnded):
    """V0.9.61 a whole run with every continuity option at once (🔗 carry on, 🎞 every shot on the picture, 🔒 stay in the frame,
    🧩 frames from positions, 👀 OK each frame first), someone kneeling with no kneeling photo: nothing stops, each carry-on
    shot opens on a frame built where the shot before cut, your end dots stay, and nothing goes without your OK."""
    test_the_next_shot_opens_on_a_frame_built_where_the_last_one_cut = test_cannot_tell_who_is_where_goes_as_planned = test_off_and_only_for_carry_on = None
    def test_the_whole_run_with_every_option(self):
        from unittest import mock
        from test_studio_v081 import fake_comfy
        self.s.setting(prompt_format='official')                          # as on your Vast (the default)
        self.s.setting(film_zoom_pullback=False)          # V0.9.107's 🔭 auto pull-back would use take 2 (it has its own tests)
        sf = self.s.start_frames()[0]['id']
        req = self.s.film_request('Maya tells Grandpa she got into college; he is speechless, then proud.', 20, opens_on=sf, pin_all=True, lock_frame=True)
        f = self.s.film_from_reply(req, {'outline_reply': json.dumps(self.OUTLINE), 'model_id': 'Qwen/Qwen3-VL-8B-Instruct',
                                         'shot_replies': [json.dumps({'direction': self.SHOT2})] * 3})
        f = v90.carry(f); f['compose_start'] = True
        for x in f['shots'][1:]: x['people'] = ['Maya', 'Grandpa']
        ends = [{'who': 'Maya', 'x': 0.3, 'y': 0.7, 'posture': 'kneeling'}, {'who': 'Grandpa', 'x': 0.7, 'y': 0.6, 'posture': 'standing'}]
        f['shots'][1]['positions'] = {'start': [dict(e, posture='standing') for e in ends], 'end': ends}
        r = self.s.plan_film(f); self.assertIsNone(r['stopped'], r['stopped'])
        s1, s2 = r['shots'][0], r['shots'][1]
        P = lambda n, t: self.s.plan_record(self.s.state(), n, t)
        self.assertEqual(P(s2, 1)['start_frame'], sf, '🎞 planned on your picture')
        self.s.start_chain(only=r['shots']); op = fake_comfy(sent=[]); self.s.setting(carry_ok=True)
        why = lambda: [e['payload'].get('why') for e in self.s.state()['events'] if e['kind'] == 'CARRY_FRAME']
        with mock.patch.object(type(self.s), 'qwen_ready', lambda self_: {'ready': False}):
            self.assertEqual(self.s.chain_step('http://x', opener=op), 'sent')
            v90.deliver_take(self.s, P(s1, 1), 'Duo01_take.mp4'); self.s.sync(); self.s.analyze_pending()
            self.assertEqual(self.s.chain_step('http://x', opener=op), 'waiting_for_frame', why())
            self.assertFalse(any(x['shot'] == s2 for x in self.s.state()['submissions']), 'nothing goes without your OK')
            o = self.s.opening_frame(s2); self.assertEqual(o['take'], 2); self.assertTrue(o['start_pic']); self.assertFalse(o['new'], 'the run built it already')
            p2 = P(s2, 2); R = self.s.state()['refs']
            self.assertEqual(R[p2['start_frame']]['variant'], 'composed'); self.assertNotEqual(p2['start_frame'], sf)
            self.assertEqual(p2['spec']['positions'].get('end'), p2['spec']['positions']['end'] and P(s2, 1)['spec']['positions']['end'], 'your end dots stay')
            self.assertTrue(p2['spec'].get('lead_in')); self.assertTrue(p2.get('film_lock') or p2.get('film_angle'))
            self.assertIn('first frame', p2['prompt'])
            self.s.frame_choice(s2, 2, True)
            self.assertEqual(self.s.chain_step('http://x', opener=op), 'sent')
            self.assertEqual([x['take'] for x in self.s.state()['submissions'] if x['shot'] == s2], [2])
            card = next(x for x in self.s.summary()['shots'] if x['shot'] == s2)
            self.assertTrue(next(q for q in card['plans'] if q['take'] == 2)['frame_ok'])

    def test_kneeling_at_the_cut_with_no_kneeling_photo(self):
        f = v90.carry(self.film()); f['shots'] = f['shots'][:2]; f['shots'][1]['people'] = ['Maya', 'Grandpa']
        f['shots'][0]['positions'] = {'end': [{'who': 'Maya', 'x': 0.3, 'y': 0.7, 'posture': 'kneeling'}, {'who': 'Grandpa', 'x': 0.7, 'y': 0.6, 'posture': 'standing'}]}
        r = self.s.plan_film(f); self.assertIsNone(r['stopped'], r['stopped']); s1, s2 = r['shots'][0], r['shots'][1]
        P = lambda n, t: self.s.plan_record(self.s.state(), n, t)
        v90.deliver_take(self.s, P(s1, 1), 'Duo01_take.mp4'); self.s.sync(); self.s.analyze_pending()
        o = self.s.opening_frame(s2)
        self.assertEqual(o['take'], 2, [e['payload'].get('why') for e in self.s.state()['events'] if e['kind'] == 'CARRY_FRAME'])
        p = P(s2, 2)
        self.assertIn({'who': 'Maya', 'posture': 'kneeling'}, p['spec']['stand_ins']); self.assertEqual(p['spec']['lead_in'], 2.5)
        self.assertIn('Maya is standing in that first frame and kneels down in those seconds', p['prompt'])


class CutOffPhotos(v90.Base):
    """V0.9.62 a 'full-body' photo that stops above the feet (a phone video frame cut mid-thigh) is sized by the face and fades
    out where the photo ends, never a hard edge mid-air; a photo with shoes right at its edge is whole and keeps its feet."""
    def test_which_photos_are_cut_off(self):
        import studio_media_v080 as m
        st = self.s.state(); R = st['refs']
        g = m.load_image(ORIG / 'grandpa_original_full.png'); gf = m.faces(g)
        self.assertFalse(m.cut_off_at_bottom(g, gf[0]), 'shoes at the edge: whole')
        raw = next(R[r] for r in st['characters'][self.ids['Maya']]['refs'] if R[r]['kind'] == 'full' and R[r].get('variant', 'raw') == 'raw')
        mi = m.load_image(self.s.input_dir / raw['input_name']); mf = m.faces(mi)
        self.assertTrue(m.cut_off_at_bottom(mi, mf[0]), 'cut mid-thigh')
        self.assertTrue(self.s._cut_off(raw))

    def test_the_built_frame_says_so(self):
        self.s.add_media(self.ids['Grandpa'], ORIG / 'grandpa_original_full.png', attest_original=True, kind='full')
        p = self.s.plan('Maya and Grandpa wait', people=['Maya', 'Grandpa'], mode='next', compose_start=True,
                        positions={'start': [{'who': 'Grandpa', 'x': 0.7, 'y': 0.6, 'posture': 'standing'}, {'who': 'Maya', 'x': 0.3, 'y': 0.65, 'posture': 'standing'}]})
        self.assertTrue(any("Maya's full-body photo stops above the feet" in w for w in p['ref_choice']), p['ref_choice'])
        self.assertFalse(any("Grandpa's full-body photo stops" in w for w in p['ref_choice']))


class NotesTeachQwen(v90.Base):
    """V0.9.61 📝 the notes you write when you keep or reject a take go to Qwen (rewrites and the 🎬 film writer) in your own words."""
    def test_your_notes_reach_qwen(self):
        q = self.s.plan('Maya and Grandpa talk on the bench', mode='next'); v90.deliver_take(self.s, q, 'Duo01_take.mp4'); self.s.sync()
        self.s.review(q['shot'], q['take'], 'REJECTED', 'too stiff, they barely move their hands')
        req, _ = self.s.rewrite_request('Maya laughs')
        self.assertIn('HOW THIS DIRECTOR JUDGES TAKES', req['user'])
        self.assertIn('Rejected a take of "Maya and Grandpa talk on the bench": "too stiff, they barely move their hands"', req['user'])
        self.assertLess(req['user'].index('HOW THIS DIRECTOR'), req['user'].index("DIRECTOR'S NOTES:"), 'this shot\'s own notes come last')
        f = self.s.film_request('Maya tells Grandpa a secret.', 12)
        self.assertIn('too stiff, they barely move their hands', f['outline']['user'])
        self.s.setting(learn=False)
        self.assertNotIn('HOW THIS DIRECTOR', self.s.rewrite_request('Maya laughs')[0]['user'])

    def test_a_bare_keep_says_nothing(self):
        q = self.s.plan('Maya and Grandpa talk on the bench', mode='next'); v90.deliver_take(self.s, q, 'Duo01_take.mp4'); self.s.sync()
        self.s.review(q['shot'], q['take'], 'ACCEPTED')
        self.assertEqual(self.s.notes_for_qwen(self.s.state()), [])
        self.assertNotIn('HOW THIS DIRECTOR', self.s.rewrite_request('Maya laughs')[0]['user'])
